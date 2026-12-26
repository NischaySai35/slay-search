# Notes

## What was tried and what it showed

- **Practice tasks.** The benchmark page lists 55 prompts, most of them open-web lookups; the brief expected 8 on test sites.
  That is why the engine has public-record sources as well as site search.
- **Dependencies.** `python3 -m venv` fails on this machine (no ensurepip), so everything is standard library, PDF reader included.
- **Web search without a key.** One request to each engine from this machine (26 Dec 2026): Mojeek, Brave, Ecosia and Startpage
  answered with a bot check, so they are not used. Bing answered normally but with YouTube help pages for a catering query, which
  is worse than an error; hence the rule that a result must share words with the query. DuckDuckGo works until it is asked too
  often. Exa's docs open their hosted MCP endpoint to keyless use at a free rate limit. Marginalia's docs offer a shared `public`
  key, which was over its limit each time we tried. Mwmbl has an open API and a small index.
- **Tavily.** A `tvly login` stores a sign-in, not an API key, so the engine runs `tvly search --json`. A search takes about 2 s, also
  with six at once. All 55 practice prompts and 9 role searches gave results, with a median of about 3 s for `/find`. The slowest took
  14 s: an SEC filing, with nine searches and the test suite running at once. Tavily often returns copies of Wikipedia tables, so
  an article whose title is named in the question now ranks above them.
- **Load on search engines.** Sending all 55 practice prompts through three servers at once made DuckDuckGo, Exa and Wikipedia
  all ask us to slow down, and a few searches came back empty. Requests are now spaced per engine, Wikipedia gets a second try,
  an empty search is repeated with fewer words, and answers from backup engines are reused for five minutes only.
- **Dissents.** Building the demo showed that a dissent repeating the claim word for word came first. Parts of an opinion that are
  not the ruling now count half, unless the question asks about them, and are not quoted as the reason in `/find`.
- **What questions say to avoid.** "..., not a release note" used to add "release note" to the wanted words. Such parts are now left out.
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

None yet: no practice run has been made. Hand-in is due 27 December 2026, 10:00 IST.
