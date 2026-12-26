"""The three calls: find, inspect, open."""
import concurrent.futures as cf
import json
import re
import threading
import time
import urllib.parse
from collections import OrderedDict

import fetch
import parse
import rank
import search
import slices as slicer
from textutil import clip, tokens

PAGES = cf.ThreadPoolExecutor(24, thread_name_prefix="pages")
_docs, _lock = OrderedDict(), threading.Lock()


class EngineError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


class Doc:
    def __init__(self, page, parsed, slices):
        self.url, self.page, self.parsed, self.slices = page.url, page, parsed, slices
        self.title = parsed.title or parsed.h1 or page.url
        self.date, self.warnings = None, []


def _text_doc(text, title=""):
    p = parse.Parsed()
    for para in re.split(r"\n\s*\n", text.replace("\r", "").replace("\f", "\n\n")):
        raw = para.strip("\n")
        line = " ".join(raw.split())
        if not line:
            continue
        m = re.match(r"(?:#{1,6}\s+|(\d+(?:\.\d+)*)\.?\s+)\S", raw)
        if m and "\n" not in raw.strip() and len(line) < 100 and not re.search(r"\.{4,}|[.;,]$", line):
            lvl = len(m.group(1).split(".")) + 1 if m.group(1) else raw.index(" ")
            p.blocks.append(parse.Block("heading", line.lstrip("# "), level=lvl))
        elif re.search(r"\S {3,}\S.*\n.*\S {3,}\S", raw):
            p.blocks.append(parse.Block("code", raw))
        else:
            p.blocks.append(parse.Block("para", line))
    p.title = title or next((b.text for b in p.blocks), "")[:120]
    return p


def _json_blocks(data, name=""):
    B = parse.Block
    if isinstance(data, list) and data and all(isinstance(x, dict) for x in data):
        cols = list(dict.fromkeys(k for x in data[:50] for k, v in x.items() if not isinstance(v, (dict, list))))[:14]
        if cols:
            rows = [cols] + [[clip(str(x.get(c, "")), 600) for c in cols] for x in data[:3000]]
            yield B("table", rows=rows, head=1, caption=name)
        for i, x in enumerate(data[:300]):
            nest = {k: v for k, v in x.items() if isinstance(v, (dict, list)) and v}
            if nest:
                yield from _json_blocks(nest, f"{name}[{i}]")
        return
    items = data.items() if isinstance(data, dict) else enumerate(data) if isinstance(data, list) else [("", data)]
    lines = []
    for k, v in items:
        if isinstance(v, (dict, list)) and v:
            yield B("heading", str(k), level=min(6, name.count(".") + 2))
            yield from _json_blocks(v, f"{name}.{k}".strip("."))
        elif v not in (None, "", [], {}):
            lines.append(f"{k}: {v}" if k != "" else str(v))
    if lines:
        yield B("para", "\n".join(lines))


def build_doc(page):
    text, ct = page.text, page.ctype
    if "json" in ct or text[:1] in "{[" and not ct.startswith("text/html"):
        try:
            data = json.loads(text)
            p = parse.Parsed()
            p.blocks = list(_json_blocks(data))
            p.title = str(data.get("title") or data.get("name") or "") if isinstance(data, dict) else ""
            return Doc(page, p, slicer.build(p))
        except ValueError:
            pass
    if ct in ("text/plain", "text/markdown") or ct.startswith("text/") and "<" not in text[:2000]:
        p = _text_doc(text)
    else:
        p = parse.parse(text)
    return Doc(page, p, slicer.build(p))


def load(url, account=None, timeout=fetch.TOTAL_TIMEOUT):
    page = fetch.get(url, account=account, timeout=timeout)
    if page.status in (404, 410):
        raise EngineError("not_found", f"The site answers HTTP {page.status} for this page.")
    if page.status >= 400 and page.status != 401:
        raise EngineError("blocked", f"The site answers HTTP {page.status} for this page.")
    key = id(page)
    with _lock:
        hit = _docs.get(key)
        if hit and hit.page is page:
            return hit
    doc = build_doc(page)
    with _lock:
        _docs[key] = doc
        while len(_docs) > 120:
            _docs.popitem(last=False)
    return doc


MAX_OUTLINE = 60


def inspect(url, query, account=None):
    doc = load(url, account, timeout=14)
    ranked, _ = rank.score_slices(rank.Query(query), doc.slices)
    out = [{"slice_id": s.id, "kind": s.kind, "title": s.title, "tokens": s.tokens} for _, s, _ in ranked[:MAX_OUTLINE]]
    return {"outline": out, "warnings": doc.warnings}


def open_slice(url, slice_id, account=None):
    doc = load(url, account, timeout=14)
    for s in doc.slices:
        if s.id == slice_id:
            return {"slice_id": s.id, "kind": s.kind, "content": s.content, "date": doc.date, "warnings": doc.warnings}
    raise EngineError("not_found", "No such slice. Call /inspect for this URL to list valid slice ids.")


def find(query, role=None, freshness=None, source=None, account=None):
    t0 = time.monotonic()
    cands, seen = [], set()
    for group in search.gather([(search.web, query), (search.wikipedia, query)], 7):
        for c in group:
            k = c["url"].split("#")[0].rstrip("/")
            if k not in seen:
                seen.add(k)
                cands.append(c)
    q = rank.Query(query)
    results = []
    for i, c in enumerate(cands[:10]):
        cov = rank.coverage(q, {}, tokens(c["title"] + " " + c["snippet"]))
        results.append((cov + 0.3 / (1 + i), c))
    results.sort(key=lambda x: -x[0])
    return {"results": [{"url": c["url"], "title": c["title"], "date": c["date"], "trust": 0.5,
                         "why": clip(c["snippet"], 300)} for _, c in results]}
