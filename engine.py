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
import signals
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
        self.date, self.warnings, self.state = None, [], None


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


def _stylesheets(p, page):
    """Same-site stylesheets: text can be hidden by a class whose rule lives there."""
    host = fetch.host_of(page.final_url)
    urls = [urllib.parse.urljoin(page.final_url, h) for h in p.css_links]
    urls = [u for u in urls if fetch.host_of(u) == host][:4]
    fs = [PAGES.submit(fetch.get, u, None, 2.5) for u in urls]
    cf.wait(fs, timeout=3)
    got = [f.result() for f in fs if f.done() and not f.exception()]
    return "\n".join(g.text for g in got if g.status == 200 and len(g.body) < 800_000)


def _finish(page, p, account=None, depth=0):
    """Detectors run on the parsed page before slicing, so removed text can never reach a slice."""
    warns, collapsed = signals.clean(p)
    state, w = signals.page_state(p, page)
    if w:
        warns.insert(0, w)
    warns += signals.official_claims(p)
    sl = slicer.build(p)
    room = 6000
    for i, t in enumerate(collapsed[:12]):
        if room <= 0:
            break
        sl.append(slicer.Slice(f"hidden-{i + 1}", "section", "Collapsed text not shown on the rendered page: " + clip(t, 60), t[:room], boiler=True))
        room -= len(t)
    if depth == 0 and (state in ("login", "empty") or state == "partial" and len(signals.main_text(p)) < 4000):
        have = signals.main_text(p)
        for i, t in enumerate(x for x in p.noscript if len(x) > 40 and x[:60] not in have):
            sl.append(slicer.Slice(f"noscript-{i + 1}", "section", "No-script version: " + clip(t, 60), t[:7000]))
        for i, data in enumerate(p.state):
            q = parse.Parsed()
            q.blocks = list(_json_blocks(data))
            signals.clean(q)
            for s in slicer.build(q)[:40]:
                s.id, s.title = f"data{i + 1}-{s.id}", "Data embedded in the page: " + s.title
                sl.append(s)
        urls = signals.public_alternates(p, page)
        fs = {PAGES.submit(_alternate, u, account): (i, u) for i, u in enumerate(urls)}
        done, _ = cf.wait(fs, timeout=6)
        found = []
        for f in sorted(done, key=lambda f: fs[f][0]):
            sub = None if f.exception() else f.result()
            if sub is None or sub.state in ("login", "missing", "empty"):
                continue
            i, u = fs[f]
            new = [s for s in sub.slices if s.content[:200] not in have and s.tokens > 3]
            if new:
                found.append(u)
                warns += [x for x in sub.warnings if x["code"] == "injection"]
            for s in new[:60]:
                s.id = f"alt{i + 1}-{s.id}"
                s.title = clip(f"From {urllib.parse.urlsplit(u).path}: {s.title}", 180)
                sl.append(s)
        if found:
            warns.insert(1, signals._warn("other", "Read from public pages this page links to: " + ", ".join(found)))
    doc = Doc(page, p, sl)
    doc.warnings, doc.state = warns, state
    return doc


def _alternate(url, account):
    page = fetch.get(url, account=account, timeout=5)
    return build_doc(page, account, depth=1) if page.status == 200 else None


def build_doc(page, account=None, depth=0, full=True):
    text, ct = page.text, page.ctype
    if "json" in ct or text[:1] in "{[" and not ct.startswith("text/html"):
        try:
            data = json.loads(text)
            p = parse.Parsed()
            p.blocks = list(_json_blocks(data))
            p.title = str(data.get("title") or data.get("name") or "") if isinstance(data, dict) else ""
            return _finish(page, p, account, 1)
        except ValueError:
            pass
    if ct in ("text/plain", "text/markdown") or ct.startswith("text/") and "<" not in text[:2000]:
        p = _text_doc(text)
    else:
        p = parse.parse(text)
        if full and p.css_links and len(text) < 3_000_000:
            css = _stylesheets(p, page)
            if css:
                p = parse.parse(text, css)
    return _finish(page, p, account, depth)


def load(url, account=None, timeout=fetch.TOTAL_TIMEOUT, full=True):
    page = fetch.get(url, account=account, timeout=timeout)
    if page.status in (404, 410):
        raise EngineError("not_found", f"The site answers HTTP {page.status} for this page.")
    if page.status >= 400 and page.status != 401:
        raise EngineError("blocked", f"The site answers HTTP {page.status} for this page.")
    key = (id(page), full)
    with _lock:
        hit = _docs.get(key)
        if hit and hit.page is page:
            return hit
    doc = build_doc(page, account, full=full)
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
