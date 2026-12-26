"""Candidate sources for /find."""
import concurrent.futures as cf
import html
import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request

import fetch
import parse
from textutil import clip, condense

# Two pools: a source running in OUTER may wait for lookups in INNER, never for its own pool.
OUTER = cf.ThreadPoolExecutor(96, thread_name_prefix="source")
INNER = cf.ThreadPoolExecutor(96, thread_name_prefix="lookup")


def _strip(s):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", s or "")).split())


def cand(url, title="", snippet="", date=None, via=""):
    return {"url": url, "title": clip(title, 200), "snippet": clip(snippet, 600), "date": date, "via": via}


_ddg_lock, _ddg = threading.Lock(), {"next": 0.0, "off": 0.0}


def ddg(query):
    """One request at a time, spaced out. A bot challenge means stop asking for a while, not try harder."""
    if time.time() < _ddg["off"]:
        return []
    if not _ddg_lock.acquire(timeout=4):
        return []
    try:
        wait = _ddg["next"] - time.time()
        if wait > 0:
            time.sleep(min(wait, 2))
        page = fetch.get("https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": clip(query, 380)}), timeout=6)
        if time.time() - page.at < 5:
            _ddg["next"] = time.time() + 1.2
        if page.status != 200 or "anomaly-modal" in page.text:
            _ddg["off"] = time.time() + 600
            return []
    finally:
        _ddg_lock.release()
    out = []
    for chunk in re.split(r'<div class="result results_links', page.text)[1:]:
        if chunk.startswith("_ad") or "result--ad" in chunk[:200]:
            continue
        m = re.search(r'(?s)class="result__a" href="([^"]+)"[^>]*>(.*?)</a>', chunk)
        if not m:
            continue
        href = html.unescape(m.group(1))
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(href).query)
        url = q.get("uddg", [href])[0]
        sn = re.search(r'(?s)class="result__snippet"[^>]*>(.*?)</a>', chunk)
        if url.startswith("http") and "duckduckgo.com/y.js" not in url:
            out.append(cand(url, _strip(m.group(2)), _strip(sn.group(1)) if sn else "", via="web"))
    return out


def tavily(query):
    key = os.environ.get("TAVILY_API_KEY")
    if not key:
        return []
    req = urllib.request.Request("https://api.tavily.com/search", method="POST",
                                 data=json.dumps({"query": clip(query, 380), "max_results": 10}).encode(),
                                 headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=7) as r:
        data = json.load(r)
    return [cand(x["url"], x.get("title"), x.get("content"), via="web") for x in data.get("results", []) if x.get("url")]


def wikipedia(query):
    ask = condense(query)
    while True:                                         # every word must match there, so drop words until something does
        page = fetch.get("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
            {"action": "query", "list": "search", "srsearch": clip(ask, 280), "format": "json", "srlimit": 6}), timeout=4)
        if json.loads(page.text).get("query", {}).get("search") or len(ask.split()) <= 2:
            break
        ask = " ".join(ask.split()[:-2]) if len(ask.split()) > 3 else " ".join(ask.split()[:2])
    return [cand("https://en.wikipedia.org/wiki/" + urllib.parse.quote(x["title"].replace(" ", "_"), safe="(),:'!/"),
                 x["title"] + " - Wikipedia", _strip(x.get("snippet")), via="wikipedia")
            for x in json.loads(page.text).get("query", {}).get("search", [])]


def safe(fn, *a):
    """A failing source contributes nothing; it never breaks the search."""
    try:
        return fn(*a) or []
    except Exception:
        return []


def web(query):
    if os.environ.get("TAVILY_API_KEY"):
        got = safe(tavily, query)
        if got:
            return got
    return safe(ddg, query)


def gather(jobs, timeout, enough=None, soft=None, pool=None):
    """Run [(fn, args...)] in parallel and keep what finishes in time, in job order.
    After `soft` seconds, stop waiting as soon as `enough` items are in."""
    fs = [(pool or INNER).submit(safe, *j) for j in jobs]
    end = time.monotonic() + timeout
    left = set(fs)
    if soft:
        _, left = cf.wait(fs, timeout=soft)
        while left and time.monotonic() < end and sum(len(f.result()) for f in fs if f.done()) < enough:
            _, left = cf.wait(left, timeout=min(0.5, max(0.01, end - time.monotonic())), return_when=cf.FIRST_COMPLETED)
    else:
        cf.wait(fs, timeout=timeout)
    return [f.result() if f.done() else [] for f in fs]
