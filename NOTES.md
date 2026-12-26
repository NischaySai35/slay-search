# Notes

## What was tried and what it showed

- **Practice tasks.** The benchmark page lists 55 prompts, most of them open-web lookups; the brief expected 8 on test sites.
  That is why the engine has public-record sources as well as site search.
- **Dependencies.** `python3 -m venv` fails on this machine (no ensurepip), so everything is standard library, PDF reader included.
- **Web search without a key.** DuckDuckGo's HTML page answered about 40 requests, then served a bot challenge. The engine
  spaces its requests, and on a challenge stops asking for ten minutes. Until then only Wikipedia, docs indexes and public
  records answer: "what is a mobile kitchen" for a festival planner then returns Wikipedia's field kitchen page, the same as
  for a cooking-course official. With web search working, the relief role got relief-specific pages. Mojeek shows a captcha; Marginalia timed out.
- **`llms.txt`.** Cloudflare, AWS and others publish page indexes for agents. Matching a query and role against titles there
  found the pricing, limits and security pages directly, better than web search, which favours pricing blogs.
- **False alarms.** The first injection detector passed every fixture and still flagged RFC 9110 ("securing user agent
  processing"), OWASP's menus and code samples in docs. Real pages were then used as controls.
- **CSS.** Splitting selectors at every comma turned `:is(p,table)` into a rule hiding all tables and emptied Wikipedia's medal
  tables. Now covered by a fixture.
- **Boilerplate.** A page wrapper with `sidebar` in its class made all of Cloudflare's docs count as navigation. A block that
  contains the page's `h1` or `main` is no longer treated as boilerplate.
- **SEC.** `www.sec.gov/Archives` sometimes answers 403 without a declared contact. `data.sec.gov` has the tagged figures of
  every 10-K, so those are shown as tables per filing. They use standard tag names, not the printed line names.

- **Parallel calls.** With 12 calls at once, sources waiting on lookups in their own thread pool starved and one `/find` came
  back empty. Nested work now has its own pool. In the same 12-call test, `/find` then took 4 to 13 s; a few at a time take 2 to 7 s.

## Known limits

- Injection and spam detection are rules, so new wording can slip through, and a page can still state false things politely.
- Text hidden by scripts, or by CSS on another host, is not recognised as hidden.
- Scanned PDFs have no text; the engine says so.
- The benchmark's own test sites have not been seen yet. Site search and all six blockers are tested only on local
  fixtures modelled on the task descriptions.

## Benchmark observations

None yet: no practice run has been made.
