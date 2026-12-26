# agent-search

A local search engine for AI agents. It finds the right page, hands over only the piece that answers
the question, and says how far to trust it. Python 3.11+ standard library only; nothing to install.

## Run

```bash
python3 server.py --port 8787      # POST /find, /inspect, /open on 127.0.0.1
bash run-benchmark.sh              # local smoke check
python3 tests/run_tests.py         # fixture sites plus the engine, about 15 s
```

Optional environment variables:

| Name | Effect |
| --- | --- |
| `TAVILY_API_KEY` | Use Tavily for open-web search. Strongly recommended: the key-free fallback, DuckDuckGo's HTML page, soon asks bots to stop, and the engine then does stop for ten minutes. |
| `SEC_CONTACT` | Contact string sent to sec.gov only, which asks automated clients to declare one. |
| `AGENT_SEARCH_CACHE` | Page cache folder (default `.cache/`, kept 6 hours). Pages from benchmark test sites and pages opened with an account are never written to disk. |

The exact request and reply shapes are in [CONTRACT.md](CONTRACT.md).

## How a query flows

1. **Candidates.** With `source.search_url`, the site's own search (JSON, HTML or RSS, any common parameter
   name, with pagination). Otherwise, in parallel: web search, Wikipedia, the vendor's published docs index
   (`llms.txt` or an index page), and public records named in the query: court opinions by citation, SEC
   filings, RFCs, PEPs.
2. **Open and clean.** The most promising pages are fetched in parallel, parsed, and stripped of text humans cannot see.
3. **Rank.** Relevance of the best slice, source type, evidence, spam, dates, then the reader's role.
4. **Slice.** `/inspect` lists small sections, tables and charts, closest first, quoting the best sentence or table
   row. `/open` returns one slice.

## The six blockers

| Blocker | What the engine does |
| --- | --- |
| 2. Link does not back the claim | Judges slices against the quoted claim, puts the deciding sentence in `why` and in the outline, and says when no sentence supports the query. Separates majority opinion, dissent and headnotes. |
| 3. Pages give orders | Works out visibility from inline, embedded and same-site CSS; removes hidden or visible text addressed to AI agents and quotes it in an `injection` warning. An attack quoted in an article stays. |
| 4. Locked pages look empty | Detects login walls, soft 404s and script-only pages served as 200, warns, and reads public alternates the page itself exposes. A supplied account is used only on its own host. |
| 5. Old pages win | Extracts dates, flags pages that say they are outdated, builds a timeline of dated changes, and marks a page when a later one amends or suspends it. |
| 6. Spam looks like an answer | Demotes affiliate pages, listicles and near-copies; promotes pages reporting their own measurements. |
| 9. Same results for everyone | Turns the role into extra searches and a ranking signal. Roles it does not know speak through their own words. |

## Files

`server.py` HTTP, limits, errors · `engine.py` the three calls and ranking · `fetch.py` network, cache, accounts ·
`parse.py` HTML and CSS visibility · `pdf.py` PDF text · `slices.py` slicing · `signals.py` injections and walls ·
`dates.py` dates and timelines · `trust.py` authority, spam, copies · `roles.py` roles · `rank.py` scoring ·
`search.py`, `sources.py`, `sec.py` candidate sources · `work.py` parser processes · `textutil.py` text helpers.
