"""Candidate sources for /find."""
import concurrent.futures as cf
import html
import itertools
import json
import re
import threading
import time
import urllib.parse

import fetch
from textutil import clip, condense

# Two pools: a source running in OUTER may wait for lookups in INNER, never for its own pool.
OUTER = cf.ThreadPoolExecutor(96, thread_name_prefix="source")
INNER = cf.ThreadPoolExecutor(96, thread_name_prefix="lookup")


def _strip(s):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", s or "")).split())


def cand(url, title="", snippet="", date=None, via=""):
    return {"url": url, "title": clip(title, 200), "snippet": clip(snippet, 600), "date": date, "via": via}


_wiki, _wiki_next = threading.Lock(), [0.0]


def _wiki_search(ask):
    """One request at a time. When asked to slow down, wait once and ask again."""
    url = "https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
        {"action": "query", "list": "search", "srsearch": clip(ask, 280), "format": "json", "srlimit": 6})
    for _ in range(2):
        with _wiki:
            wait = _wiki_next[0] - time.time()
            if wait > 2.5:
                return []
            time.sleep(max(0.0, wait))
            page = fetch.get(url, timeout=4)
            after = page.headers.get("retry-after") or ""
            fresh = time.time() - page.at < 5
            if fresh or page.status != 200:
                _wiki_next[0] = time.time() + (0.25 if page.status == 200 else min(int(after), 60) if after.isdigit() else 2)
        if page.status == 200:
            return json.loads(page.text).get("query", {}).get("search", [])
    return []


def wikipedia(query):
    """Every word must match there, so ask with the main words and again with the names alone, then drop words."""
    asks = list(dict.fromkeys([condense(query, 7), condense(query, 4)]))
    lists = [_wiki_search(a) for a in asks]
    words = asks[-1].split()
    while not any(lists) and len(words) > 1:
        words = words[:-1]
        lists = [_wiki_search(" ".join(words))]
    found = {}
    for row in itertools.zip_longest(*lists):
        for x in row:
            if x:
                found.setdefault(x["title"], x)
    return [cand("https://en.wikipedia.org/wiki/" + urllib.parse.quote(t.replace(" ", "_"), safe="(),:'!/"),
                 t + " - Wikipedia", _strip(x.get("snippet")), via="wikipedia") for t, x in list(found.items())[:9]]


def safe(fn, *a):
    """A failing source contributes nothing; it never breaks the search."""
    try:
        return fn(*a) or []
    except Exception:
        return []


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
