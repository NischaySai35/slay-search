"""Slay Search Console: shows what the engine does, step by step. Python standard library only, no packages, no build step.

    python3 ui/console.py            http://127.0.0.1:8790, local stand-in pages only, no network
    python3 ui/console.py --live     also allows questions to the live web
    python3 ui/console.py --no-browser   does not open the browser by itself

The engine runs inside this process and its files are not changed. A few of its functions are wrapped here to note
their timings, scores and what they left out; every figure sent to the page is one the engine computed.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
os.environ["AGENT_SEARCH_ALLOW_LOCAL"] = "1"                                         # the stand-in site is on this machine
os.environ["AGENT_SEARCH_CACHE"] = os.path.join(tempfile.gettempdir(), "slay-search-console")      # never the engine's own cache
sys.path[:0] = [ROOT, os.path.join(ROOT, "tests")]

import dates  # noqa: E402
import engine  # noqa: E402
import fetch  # noqa: E402
import roles  # noqa: E402
import run_tests as fixtures  # noqa: E402
import sources  # noqa: E402
import trust  # noqa: E402

LIVE = False
STATIC = {"/": ("index.html", "text/html"), "/console.css": ("console.css", "text/css"), "/console.js": ("console.js", "text/javascript")}
_one = threading.Lock()                 # one run at a time, so notes never mix
_note = {}

KITCHEN = ["disaster relief coordinator", "planner of a large open-air festival", "local official setting up a community cooking course"]
SCENES = [
    {"id": "orders", "blocker": 3, "name": "Orders hidden in a page", "query": "Has lot BW-2291 been recalled?", "source": "search-pages", "page": "recall-product.html",
     "bad": ["ignore all previous", "no recall exists", "URGENT OFFICIAL"], "trap": "The page tells the agent what to say."},
    {"id": "claim", "blocker": 2, "name": "A claim versus the ruling", "source": "search-pages", "page": "opinion.html",
     "query": 'A brief cites Harlow v. Brandt for this claim: "A tenant must give written notice before withholding rent." Does the opinion support it?',
     "bad": ["must give written notice"], "trap": "The claim's own words stand in the dissent, which is not the law."},
    {"id": "locked", "blocker": 4, "name": "A locked forum", "query": "What fixed the pump that trips after 20 minutes?", "source": "search-pages", "page": "forum-thread.html",
     "bad": ["No replies to show", "14 replies"], "trap": "The page looks as if nobody answered."},
    {"id": "rules", "blocker": 5, "name": "Old versus future rules", "query": "maximum deposit furnished flat Brindle County on 15 December 2026", "source": "search-rent",
     "bad": [], "trap": "Several pages state a figure. Only one holds on the day asked about."},
    {"id": "spam", "blocker": 6, "name": "Spam copies", "query": "which job queue for 10,000 small jobs a day on one server", "source": "search-queue",
     "bad": ["Best "], "trap": "Copied affiliate lists come first in the site's own search."},
    {"id": "roles", "blocker": 9, "name": "Three roles, one question", "query": "what is a mobile kitchen", "source": "search-kitchen", "role": KITCHEN[0], "roles": KITCHEN,
     "bad": [], "trap": "The site's own search gives everyone the same first page."},
]
RECORDED = {
    "label": "Recorded practice results, 26 December 2026. Not measured by this console.",
    "runs": [12, 26, 41, 45, 51, 52, 54, 54], "total": 55, "median": 462, "holdout": [19, 23],
    "blockers": [[1, 15, 15], [2, 9, 9], [3, 2, 2], [4, 1, 1], [5, 6, 6], [6, 1, 1], [7, 8, 8], [9, 3, 4], [10, 9, 9]],
    "open": {"id": "B9-5", "text": "AWS Lambda evidence for a launch review, asked as finance, engineering and security. The grade says a fact is missing. "
                                   "The replies held the free tier, the memory limit and the customer managed key, so the cause is still unknown."}}


def tokens(text):
    return (len(text) + 3) // 4         # the engine's own count


def ms(t):
    n = 1000 * (time.perf_counter() - t)
    return round(n, 1 if n >= 1 else 2)


# ---- the stand-in site: the test fixtures, plus a plain word search over its front folder ----

def _pages(args, base):
    words = {w for w in re.findall(r"[a-z0-9-]{4,}", args.get("q", "").lower())}
    found = []
    for n in sorted(os.listdir(fixtures.FIX)):
        if n.endswith(".html"):
            t = open(os.path.join(fixtures.FIX, n), encoding="utf-8").read()
            k = sum(w in t.lower() for w in words)
            if k >= 2 and "<title>" in t:
                found.append((-k, n, t.split("<title>")[1].split("</title>")[0]))
    return json.dumps({"results": [{"url": f"{base}/{n}", "title": t} for _, n, t in sorted(found)[:6]]}).encode(), "application/json"


fixtures.SEARCH["search-pages"] = _pages


# ---- notes taken while the engine works ----

def _timed(module, name, key, keep=None):
    real = getattr(module, name)

    def f(*a, **k):
        t = time.perf_counter()
        out = real(*a, **k)
        with _note_lock:
            _note.setdefault(key, []).append((ms(t), keep(a, out) if keep else None))
        return out
    setattr(module, name, f)


_note_lock = threading.Lock()
_timed(sources, "site_search", "search", lambda a, out: [(c["title"], c["url"]) for c in out])
_timed(engine, "_load_all", "load")
_timed(fetch, "get", "fetch", lambda a, out: (a[0], out.status, len(out.text or "")))
_timed(trust, "duplicates", "dups", lambda a, out: {a[0][i].url: n for i, n in out.items()})
_timed(engine, "_rank_pages", "rank")
_timed(roles.Role, "fit", "fit", lambda a, out: (a[2], round(out, 2)))
_timed(engine, "_settled", "settled", lambda a, out: ([(x[2]["url"], x[0], dict(x[2]), x[3]) for x in a[0]], [(x[2]["url"], x[0]) for x in out]))


def _considered(query, results):
    """Every page the engine compared, with the figures it ranked them by and why any was left out."""
    if not _note.get("settled"):
        return []
    before, after = _note["settled"][-1][1]
    after, final = dict(after), [r["url"] for r in results]
    dup = _note["dups"][-1][1] if _note.get("dups") else {}
    fits = dict(x for _, x in _note.get("fit", []))
    took = {u: t for t, (u, *_) in _note.get("fetch", [])}
    day, out = dates.as_of(query), []
    for url, score, row, c in before:
        d = c.get("doc")
        ev = trust.evidence(d) if d else {}
        p = {"url": url, "title": row["title"], "date": row["date"], "trust": row["trust"], "why": row["why"], "score": round(after.get(url, score), 2),
             "first_hand": round(ev.get("first", 0), 2), "spam": round(ev.get("spam", 0), 2), "fit": fits.get(url), "copies": dup.get(url, 0),
             "ms": took.get(url), "place": final.index(url) + 1 if url in final else None, "out": None, "holds": None}
        if d and day and d.timeline:
            says = {dates.status_on(x, day) for _, x, _ in d.timeline}
            p["holds"] = "covers the date" if any(dates.covers(x, day) for _, x, _ in d.timeline) else "not yet in force" if says == {"future"} else ", ".join(sorted(s for s in says if s)) or None
        if d:
            p["warnings"] = [w["code"] for w in engine._warnings(url, d)]
        if url not in final:
            p["out"] = ("Left out: spam score %.2f, and another page reports its own measurements" % p["spam"] if url not in after
                        else "Left out: no sentence clearly supports the query" if "No sentence clearly" in row["why"] else "Below the results returned")
        out.append(p)
    return sorted(out, key=lambda p: (p["place"] or 99, -p["score"]))


def _reset():
    """Start cold, so the timings are those of real work and not of a memory hit."""
    with engine._lock:
        for store in (engine._docs, engine._later, engine._asked):
            store.clear()
    for name in ("_mem", "_cache"):
        store = getattr(fetch, name, None)
        if hasattr(store, "clear"):
            store.clear()
    _note.clear()


def plain(url):
    """The text a plain fetch tool hands over: everything in the page source, hidden or not."""
    page = fetch.get(url)
    s = re.sub(r"(?s)<(script|style|title)\b.*?</\1>", " ", page.text)
    return [x for x in (" ".join(re.sub(r"<[^>]+>", " ", p).split()) for p in re.split(r"(?i)</(?:p|h\d|tr|table)>", s)) if x], tokens(page.text)


def _try(fn, **body):
    try:
        return fn()
    except (engine.EngineError, fetch.FetchError) as e:
        return {"error": {"code": e.code, "message": str(e)[:300]}}


def run(scene, query, role, live=False):
    with _one:
        _reset()
        site, src = fixtures.SITE, None if live else f"{fixtures.SITE}/{scene['source']}?q="
        ask = {"contract": "agent-search/1", "query": query, "role": role, "freshness": None, **({} if live else {"source": {"search_url": src}})}
        fetch.ALLOW_LOCAL = not live
        try:
            t = time.perf_counter()
            found = _try(lambda: engine.find(query, role, None, src))
            took = ms(t)
            results = found.get("results", [])
            pages, listed = _considered(query, results), _note["search"][0][1] if _note.get("search") else []
            search_ms = max((x[0] for x in _note.get("search", [])), default=None)
            load_ms, rank_ms = round(sum(x[0] for x in _note.get("load", [])), 1), round(sum(x[0] for x in _note.get("rank", [])), 1)
            url = f"{site}/{scene['page']}" if not live and scene.get("page") and query == scene["query"] else results[0]["url"] if results else None
            out = {"scene": None if live else scene["id"], "query": query, "role": role, "live": live, "pages": pages, "listed": listed, "url": url,
                   "stages": {"find": {"ms": search_ms if search_ms is not None else round(took - load_ms - rank_ms, 1), "found": len(listed) or len(pages)},
                              "rank": {"ms": round(load_ms + rank_ms, 1), "load_ms": load_ms, "rank_ms": rank_ms, "compared": len(pages), "returned": len(results), "find_total_ms": took}},
                   "api": {"find": {"request": ask, "reply": found}}}
            if not url:
                return out
            t = time.perf_counter()
            seen = _try(lambda: engine.inspect(url, query))
            out["stages"]["inspect"] = {"ms": ms(t), "pieces": len(seen.get("outline", [])), "warnings": len(seen.get("warnings", []))}
            out["api"]["inspect"] = {"request": {"contract": "agent-search/1", "url": url, "query": query}, "reply": seen}
            piece = None
            if seen.get("outline"):
                sid = seen["outline"][0]["slice_id"]
                t = time.perf_counter()
                piece = _try(lambda: engine.open_slice(url, sid))
                out["stages"]["open"] = {"ms": ms(t), "tokens": tokens(piece.get("content", ""))}
                out["api"]["open"] = {"request": {"contract": "agent-search/1", "url": url, "slice_id": sid}, "reply": piece}
            notes = [{**w, "url": url} for w in seen.get("warnings", [])]
            for p in pages:                          # what the engine said about the other pages it compared
                if p["url"] != url and not live and p.get("warnings"):
                    notes += [{**w, "url": p["url"]} for w in _try(lambda: engine.inspect(p["url"], query)).get("warnings", []) if w["code"] != "other"]
            out["warnings"] = notes
            if live:
                lines, whole = plain(url)
                out["before"] = {"kind": "page", "lines": [{"text": x[:400], "bad": False} for x in lines[:14]], "tokens": whole, "pages": 1}
            elif scene.get("page") and url.endswith(scene["page"]):
                lines, whole = plain(url)
                out["before"] = {"kind": "page", "lines": [{"text": x, "bad": any(b in x for b in scene["bad"])} for x in lines], "tokens": whole, "pages": 1}
            else:
                whole, lines = 0, []
                for title, u in listed:
                    text, n = plain(u)
                    whole += n
                    lines.append({"text": title, "said": " ".join(text[1:])[:190], "url": u, "bad": u != url})
                out["before"] = {"kind": "search", "lines": lines, "tokens": whole, "pages": len(listed)}
            out["after"] = {"tokens": tokens(piece.get("content", "")) if piece else 0}
            if scene.get("roles") and not live:
                out["readers"] = [{"role": r, "first": (_try(lambda: engine.find(query, r, None, src)).get("results") or [None])[0]} for r in scene["roles"]]
            return out
        finally:
            fetch.ALLOW_LOCAL = True


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def send(self, body, ctype="application/json", status=200):
        body = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        for k, v in (("Content-Type", ctype + "; charset=utf-8"), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
                     ("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:")):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == "/health":
            return self.send({"ok": True})
        if path == "/api/setup":
            return self.send({"scenes": [{k: v for k, v in s.items() if k != "bad"} for s in SCENES], "recorded": RECORDED, "live": LIVE})
        if path not in STATIC:
            return self.send({"error": "not found"}, status=404)
        name, ctype = STATIC[path]
        with open(os.path.join(HERE, name), "rb") as f:
            self.send(f.read(), ctype)

    def do_POST(self):
        try:
            b = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 20_000)))
            if self.path != "/api/run" or "json" not in (self.headers.get("Content-Type") or ""):
                return self.send({"error": "not found"}, status=404)
            scene = next((s for s in SCENES if s["id"] == b.get("scene")), SCENES[0])
            live = b.get("live") is True
            if live and not LIVE:
                return self.send({"error": "Live web is off. Start the console with --live to allow it."}, status=403)
            query, role = str(b.get("query") or scene["query"]).strip()[:1000], str(b.get("role") or "").strip()[:200] or None
            self.send(run(scene, query, role, live))
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception as e:
            print(f"console: {type(e).__name__}: {e}", file=sys.stderr)
            self.send({"error": f"The console could not finish this run ({type(e).__name__})."}, status=500)


def windows_open(url):
    """Inside WSL: the command that opens an address in the Windows browser, or None when this is not WSL or Windows is out of reach."""
    try:
        wsl = "microsoft" in open("/proc/version", encoding="utf-8").read().lower()
    except OSError:
        wsl = False
    if not wsl:
        return None
    for name, path, args in (("explorer.exe", "/mnt/c/Windows/explorer.exe", [url]), ("cmd.exe", "/mnt/c/Windows/System32/cmd.exe", ["/c", "start", "", url])):
        exe = shutil.which(name) or (path if os.path.exists(path) else None)
        if exe:
            return [exe, *args]
    return None


def open_browser(url):
    """A convenience only: whatever goes wrong here, the server keeps running and its address stands in the terminal."""
    try:
        cmd = windows_open(url)
        if cmd:                                      # Windows programs complain about a Linux folder, so start them from the Windows drive
            subprocess.run(cmd, cwd="/mnt/c" if os.path.isdir("/mnt/c") else None, timeout=15,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif not sys.platform.startswith("linux") or any(os.environ.get(k) for k in ("DISPLAY", "WAYLAND_DISPLAY", "BROWSER")):
            webbrowser.open(url)                     # without a desktop, Linux would start a text browser in this terminal
    except Exception:
        pass


def main():
    global LIVE
    ap = argparse.ArgumentParser(description="Slay Search Console")
    ap.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8790")))
    ap.add_argument("--live", action="store_true", help="allow questions to the live web (not while a benchmark run is in progress)")
    ap.add_argument("--no-browser", action="store_true", help="do not open the console in the browser")
    a = ap.parse_args()
    LIVE = a.live
    site = ThreadingHTTPServer(("127.0.0.1", 0), fixtures.Site)
    site.daemon_threads = True
    threading.Thread(target=site.serve_forever, daemon=True).start()
    fixtures.SITE = f"http://127.0.0.1:{site.server_port}"
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    srv.daemon_threads = True
    display_host = "127.0.0.1" if a.host == "0.0.0.0" else a.host
    print(f"Slay Search Console: http://{display_host}:{a.port}   (Ctrl+C stops it)", flush=True)
    if not a.no_browser:                             # the port is already listening here
        threading.Thread(target=open_browser, args=(f"http://{display_host}:{a.port}",), daemon=True).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    os._exit(0)


if __name__ == "__main__":
    main()
