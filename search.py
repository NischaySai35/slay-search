"""Candidate sources for /find."""
import concurrent.futures as cf
import html
import json
import os
import re
import urllib.parse
import urllib.request

import fetch
import parse
from textutil import clip

POOL = cf.ThreadPoolExecutor(24, thread_name_prefix="search")


def _strip(s):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", s or "")).split())


def cand(url, title="", snippet="", date=None, via=""):
    return {"url": url, "title": clip(title, 200), "snippet": clip(snippet, 600), "date": date, "via": via}


def ddg(query):
    page = fetch.get("https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": clip(query, 380)}), timeout=6)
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
    page = fetch.get("https://en.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
        {"action": "query", "list": "search", "srsearch": clip(query, 280), "format": "json", "srlimit": 5}), timeout=5)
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


def gather(jobs, timeout):
    """Run [(fn, args...)] in parallel and keep what finishes in time, in job order."""
    fs = [POOL.submit(safe, *j) for j in jobs]
    cf.wait(fs, timeout=timeout)
    return [f.result() if f.done() else [] for f in fs]
