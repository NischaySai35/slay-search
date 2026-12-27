# Slay Search

Slay Search is a local search engine made for AI agents: it finds the right page, returns only the piece that answers the question, and says how far to trust it.
It warns the agent when a page is locked, outdated, copied or trying to give it orders, and it runs on the Python 3.11+ standard library with nothing to install.

Built by Team Slay for Hack the Flame 2.0, Track 1 (Produck, Search for Agents).

## The problems it solves

The numbers are the blocker numbers of the track.

| Blocker | What goes wrong | What Slay Search does |
| --- | --- | --- |
| 2. The link does not back the claim | A page repeats the claim's words but decides the other way | Shows the deciding sentence, and puts a court's ruling above a dissent that repeats the claim |
| 3. Pages give orders | Hidden or visible text tells AI agents what to report | Works out what a person could see, removes text addressed to agents, and says so in a warning |
| 4. Locked pages look empty | A login wall answers "200 OK" and "no replies" | Says the content is locked, not missing, and reads a public copy if the page links to one |
| 5. Old pages win | A rule was amended, suspended, or is not in force yet | Builds a timeline of dated changes and works out what holds on the day asked about |
| 6. Spam looks like an answer | Copied affiliate lists fill the results | Leaves the copies out when a page reports its own measurements, and puts that page first |
| 9. Same results for everyone | Different readers get the same page | Uses the reader's role for extra searches and for ranking |

## Quick start

```bash
python3 server.py                  # the engine, on http://127.0.0.1:8787
python3 ui/console.py              # the console, opens http://127.0.0.1:8790 in your browser
bash demo.sh                       # before and after for each blocker, in the terminal, offline
```

Checks:

```bash
python3 tests/run_tests.py         # 51 checks on local fixture sites
bash run-benchmark.sh              # local smoke check; needs Node.js 22+ and port 8787 free
```

No API key is needed. These settings are optional. Put them in the environment or, apart from `REQUEST_LOG`, in a git-ignored `.env` file (`NAME=value` lines):

| Name | Effect |
| --- | --- |
| `TAVILY_API_KEY` | Tavily is asked first for open-web search. Without a key, the `tvly` command is used if it is signed in; otherwise keyless search engines take over. |
| `SEC_CONTACT` | Contact string sent to sec.gov only, which asks automated clients to declare one. |
| `REQUEST_LOG` | Where requests are logged (default `logs/requests.jsonl`, git-ignored; empty turns it off). Account values are never written. |
| `AGENT_SEARCH_CACHE` | Page cache folder (default `.cache/`, pages kept 6 hours). |

`HOST` and `PORT`, or `--host` and `--port`, change where either server listens. `HOST`, `PORT` and `REQUEST_LOG` are read from the environment only, not from `.env`.

## Slay Search Console

`python3 ui/console.py` opens a page that shows the engine at work on six scenarios, one for each problem above:

- the four steps, find, rank, inspect and open, with the measured time of each
- every page compared, with its scores, and why the first one won
- every warning raised
- before and after: what the agent gets without Slay Search, and the piece Slay Search returns, with their token counts
- the raw API replies

It runs the real engine on local stand-in pages, offline and with its own cache. Its last page shows recorded practice results, not new measurements.
`--no-browser` stops it from opening the browser. `--live` also allows questions to the live web; do not use that during a benchmark run.

## Deployment

[DEPLOY.md](DEPLOY.md) covers Render, Railway and Docker. Both servers answer `GET /health`.

**Before you make the engine public:** it has no sign-in and no rate limit. Anyone who finds the address can use `/inspect` and `/open` to fetch public web pages
through your server, and `/find` to spend your Tavily quota. Private network addresses are refused. Put it behind access control, or take it down
when you no longer need it, and then replace the Tavily key.

## The API in brief

Three JSON `POST` calls. Every request carries `"contract": "agent-search/1"`.

| Call | You send | You get |
| --- | --- | --- |
| `/find` | `query`, and optionally `role`, `freshness`, `source` | up to 10 pages, best first, each with `url`, `title`, `date`, `trust` and `why` |
| `/inspect` | `url`, `query` | the pieces that answer, closest first, with token counts, and warnings about the page |
| `/open` | `url`, `slice_id` | the content of that one piece, with its date and warnings |

```bash
curl -s http://127.0.0.1:8787/inspect -H 'Content-Type: application/json' -d '{
  "contract": "agent-search/1",
  "url": "https://www.rfc-editor.org/rfc/rfc8259.html",
  "query": "What encoding must JSON text use between systems, per RFC 8259?"
}'
```

```json
{"outline": [{"slice_id": "s17,s22~6-10", "kind": "section", "title": "8.1. Character Encoding", "tokens": 342}], "warnings": []}
```

Sending that `slice_id` to `/open` returns the passage that says such text "MUST be encoded using UTF-8".
The exact request and reply shapes, limits and error codes are in [CONTRACT.md](CONTRACT.md).

## How it works

1. **Candidates.** If the request names a site's own search, that is used. Otherwise, records named in the question come first: court opinions by citation,
   10-K filings, RFCs, Python proposals, release series and conference proceedings. If there is none, web search, Wikipedia and vendors' own documentation indexes run in parallel.
2. **Open and clean.** The most promising pages are fetched in parallel and stripped of text a person could not see.
3. **Rank.** By how well the best piece answers, the type of source, evidence, spam signals, dates and the reader's role.
4. **Return the piece.** The table rows or sentences that answer, each with an address that can be opened again.

`/find` answers within about 12 seconds. If ranking is not finished by then, it returns the candidates found so far.

## Results

These are **practice results** on the Hack the Flame Produck benchmark, recorded on 26 December 2026. They are not a final score.

| Check | Result |
| --- | --- |
| Best practice result, reached in runs 7 and 8 | **54 of 55** tasks solved |
| Tokens returned per task, run 8 | median **462** |
| All eight practice runs, in order | 12, 26, 41, 45, 51, 52, 54, 54 of 55 |
| Our own hold-out questions, never tuned on | the first piece holds the fact in 19 of 23 |
| Local checks | 51 of 51 pass |

**The one unsolved task** is B9-5: evidence on AWS Lambda for three different readers. No run has solved it. A fix for its likely cause was tested in run 8 and the task
still failed, so the cause is not known.

How each number was measured, and what still fails, is in [NOTES.md](NOTES.md). The longer story is in [WRITEUP.md](WRITEUP.md).

## Project layout

| Path | What it holds |
| --- | --- |
| `server.py` | HTTP, limits and errors |
| `engine.py` | the three calls and the ranking flow |
| `fetch.py`, `work.py`, `env.py` | network, cache and accounts; parser processes; settings |
| `parse.py`, `pdf.py`, `slices.py`, `passages.py`, `textutil.py` | HTML and visibility, PDF text, slicing, the rows and sentences that answer |
| `signals.py`, `dates.py`, `trust.py`, `roles.py`, `rank.py` | injections and login walls, timelines, spam and copies, readers, scoring |
| `web.py`, `search.py`, `sources.py`, `sec.py`, `releases.py`, `nobel.py` | web search engines and direct lookups |
| `ui/` | Slay Search Console |
| `tests/`, `demo.sh`, `run-benchmark.sh` | checks and fixture sites, terminal demo, benchmark script |
| `Dockerfile`, `render.yaml`, `Procfile`, `DEPLOY.md` | deployment |

## Team

**Team Slay**: Nischay Sai and Pallavi M
