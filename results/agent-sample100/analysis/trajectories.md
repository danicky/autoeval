# Trajectory analysis: `agent-sample100` (first 500 queries, repeat 0)

Counted directly from the logs; no LLM involved. Medians unless noted.

## Research shape

| arm | n | time | steps | tool calls | searches | fetches | structured | catalog | code | nested |
|---|---|---|---|---|---|---|---|---|---|---|
| claude | 500 | 12.0s | 1.0 | 0.0 | 0 | 0 | 0 | 0 | 0 | 0 |
| claude+websearch | 500 | 43.6s | 8.0 | 18.0 | 7.6 | 4.6 | 0 | 0 | 8.7 | 12.2 |
| claude+firecrawl | 500 | 44.4s | 4.0 | 8.0 | 2.5 | 4.8 | 0.8 | 0.3 | 0 | 0 |
| claude+exa | 500 | 27.0s | 3.0 | 4.0 | 3.7 | 1.4 | 0 | 0 | 0 | 0 |
| claude+parallel | 500 | 28.6s | 4.0 | 5.0 | 3.2 | 1.1 | 0.5 | 0.4 | 0 | 0 |

Searches, fetches, structured, catalog and code are means per query.

## Most common research patterns (tool kinds in order, repeats collapsed)

- **claude+websearch** - first tool: code 498, other 2; patterns: `code>search>code>fetch>code>search` (92), `code>search>code>fetch>code` (89), `code>search>code` (80), `code>search>code>fetch>code>fetch` (74)
- **claude+firecrawl** - first tool: search 476, fetch 22, catalog 2; patterns: `search>fetch` (135), `search>fetch>structured>fetch` (37), `search>fetch>search>fetch` (35), `search>fetch>structured` (26)
- **claude+exa** - first tool: search 494, fetch 6; patterns: `search>fetch>search` (151), `search>fetch` (136), `search` (78), `search>fetch>search>fetch` (49)
- **claude+parallel** - first tool: search 486, catalog 9, fetch 5; patterns: `search` (99), `search>fetch` (91), `search>fetch>search` (49), `search>fetch>search>fetch` (26)

## How Claude searched

| arm | search queries | distinct | words/query | site: operators | non-ASCII queries | URLs fetched | fetch domains | fetch errors |
|---|---|---|---|---|---|---|---|---|
| claude+websearch | 7.6 | 7.6 | 7.5 | 2 | 306 | 4.5 | 3.2 | 810/2281 |
| claude+firecrawl | 2.5 | 2.5 | 8.8 | 12 | 111 | 4.8 | 3.6 | 161/2398 |
| claude+exa | 3.7 | 3.7 | 9.8 | 0 | 194 | 3.3 | 2.5 | 26/707 |
| claude+parallel | 9.0 | 8.6 | 6.1 | 34 | 275 | 2.3 | 1.6 | 1/530 |

Per-query means; site:, non-ASCII and fetch errors are totals.

## Firecrawl: Alexandria in practice

- Claude called Alexandria in **269/500** queries (254/426 of the queries the original agents answered via Alexandria; 15/74 of the others).
- Where it did, it was the first tool in 0/269 runs; median position 5.
- Overlap with the original agents' choices (Alexandria-stratum queries Claude used it on): same provider in 186/254, same provider+capability in 150.
- Runs that used Alexandria vs not: median time 46.3s vs 42.8s, tool calls 8 vs 7, fetches 4.0 vs 5.8.

## Structured and advanced features elsewhere

- Parallel verticals (`search_vertical`) used in 180/500 queries.
- Exa advanced search used in 266/500 queries.

## Friction

| arm | queries with a tool error | tool errors | invented-tool calls | queries with invented tools |
|---|---|---|---|---|
| claude+websearch | 280 | 812 | 2 | 2 |
| claude+firecrawl | 101 | 161 | 2 | 2 |
| claude+exa | 27 | 27 | 3 | 1 |
| claude+parallel | 296 | 487 | 330 | 280 |

## Evidence and citations

| arm | evidence chars | answer chars | cited URLs | cited domains | cited URLs traceable to evidence |
|---|---|---|---|---|---|
| claude | 0 | 2120 | 4.9 | 4.7 | 0% |
| claude+websearch | 344,854 | 4048 | 10.7 | 8.3 | 100% |
| claude+firecrawl | 164,092 | 3804 | 9.6 | 5.6 | 98% |
| claude+exa | 67,702 | 4324 | 12.2 | 9.6 | 100% |
| claude+parallel | 87,641 | 4128 | 11.7 | 8.4 | 99% |

Traceable = the cited URL (or a parent/child path of it) appears in a tool input or result Claude saw. The no-tools baseline has nothing to trace to, so its citations are from memory.

## By stratum (median tool calls / median time)

| stratum | claude+websearch | claude+firecrawl | claude+exa | claude+parallel |
|---|---|---|---|---|
| alexandria_library_read | 17.0 / 41.8s | 8.0 / 43.8s | 4.0 / 27.1s | 5.0 / 28.2s |
| firecrawl_scrape | 22.0 / 51.5s | 7.5 / 43.4s | 5.0 / 26.4s | 5.0 / 29.3s |
| firecrawl_search | 23.0 / 51.4s | 9.5 / 51.0s | 5.0 / 28.9s | 5.0 / 31.0s |

