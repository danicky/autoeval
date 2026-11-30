# AutoEval - A Case Study on Black Friday Deals

Setup: Claude Sonnet 5.5 as the agent, each arm differing only in its tools (vendor MCP primitives, or Claude's
built-in web search). 500 Black Friday queries. Evidence below comes from: head-to-head SxS on all 500 (3 judges),
pointwise rubric v3 on 100 (4 judges), trajectory logs for all 2,500 runs, and loss mining on 150 high-confidence
losses + 150 matched wins. Correlations from trajectories are observational.

## Summary

Firecrawl outperformed all of its competitors with a statistically significant margin. It wins on **freshness**
because it verifies offers on live pages, giving users more confidence in the prices, stock and codes. Its weak link is
**search**: Exa and Parallel make more diverse queries, and each query tends to return more relevant results. Firecrawl's
**structured data providers (Alexandria) make up for that when used, but Claude under-triggers them**, which is a trajectory problem.

### Three gaps

| Gap | Root cause | Causal Evidence |
|---|---|---|
| **1. Retrieval** | Competitors surface better results for the same query | Given the competitor's exact search queries, Firecrawl missed the site with the deciding fact in 56% of losses |
| **2. Better queries** | Competitors run more searches and cover more keywords and angles, e.g. separate searches for sale dates, specific models, the brand's own shop | Breadth nudge: **+0.15** [+0.02, +0.28] |
| **3. Under-triggered providers** | Offered providers go unnoticed in 91% of runs that skip them; coupon providers rarely triggered | Coupons nudge: **+0.16** [+0.00, +0.31] |

We tested 5 hypotheses with experiments; the 3 that were invalidated are not shown.

### Nudge experiments

To test gaps 2 and 3, we added one instruction to the user agent's prompt and re-ran the eval.

| Experiment | Instruction to the user agent | Behavior difference | Impact |
| --- | --- | --- | --- |
| **Breadth nudge** | Run one search per part of the request | Searches per query: 2.5 → 5.5 | **+0.15** |
| **Coupon nudge** | Check the store's page *and* coupon/deal providers; report conditions, expiry, source per code | Provider use: 52% → 94% of runs | **+0.16** |

For contrast, Firecrawl's current average lead is +0.11 over Exa, +0.21 over Parallel and +0.46 over Claude web
search.

## Top actions

1. **Trigger coupon and deal providers alongside web results**. Show 1–3 matching providers next to
   the web results, with accurate hints and a ready-to-use call. Do not replace search with providers.
2. **Guide a breadth pass**. Search tool description and responses suggest one search per part of
   the request.
3. **Widen search retrieval** (strong evidence, untested). Index and rank deal threads, terms pages, regional stores
   and coupon sites; confirm with a search-only head-to-head of the three search APIs.

## Scoreboard

| Firecrawl vs | Firecrawl wins / ties / losses (500 queries) | Coupons (wins vs losses) | Deals | Prices | SxS score (±2, 95% CI) | Pointwise usefulness (Firecrawl 4.26) |
|---|---|---|---|---|---|---|
| Exa | **47% / 10% / 43%** | 39% vs 53% | 51% vs 37% | 51% vs 41% | +0.11 [+0.02, +0.20] | 4.30 (level) |
| Parallel | **53% / 10% / 37%** | 47% vs 42% | 54% vs 36% | 60% vs 33% | +0.21 [+0.12, +0.30] | 4.47 (Parallel ahead) |
| Claude web search | **63% / 9% / 28%** | 58% vs 35% | 63% vs 26% | 71% vs 22% | +0.46 [+0.37, +0.54] | 4.17 (level) |

A query counts as a win when the three judges' average (both answer orders) favours Firecrawl by more than 0.25 on
the −2 to +2 SxS scale, a loss when it favours the competitor by more than 0.25, and a tie otherwise. The SxS score
is that average over all queries; it also counts how strongly judges preferred one side.

Shoppers prefer Firecrawl's answers against all three, mostly on deals and prices. Coupons are Firecrawl's weak
family. Pointwise (which asks "is this a reliable, on-target, grounded offer?" and excludes freshness) puts Parallel
first; the two methods measure different things (see pointwise_vs_sxs.md).

## Why the vendors behave differently: two ways of gathering evidence

| | Firecrawl | Exa | Parallel | Claude web search |
|---|---|---|---|---|
| What a search returns | ranked links with ~150-char highlights **plus a catalogue of structured providers (Alexandria)** | links with query highlights | objective-driven **excerpts, ~2,200 chars per result** | results consumed inside code; pages fetched separately |
| How Claude gathers facts | **depth**: ~2.5 searches, ~4.8 page scrapes, ~0.8 structured calls | **breadth, lean**: ~3.7 searches, ~1.4 fetches | **breadth in one call**: ~3 searches carrying ~4.5 queries, ~1 fetch | **breadth, heavy**: ~7.6 searches, ~4.6 fetches, ~8.7 code steps |
| Median time per query | 44 s | 27 s | 29 s | 44 s |
| Structured data | Alexandria providers (Amazon, Newegg, Slickdeals, Woot, coupon sites...) | none via primitives | `products.search` vertical | none |

Web-search vendors put the facts into the search result itself, so one call covers many pages. Firecrawl's search
mostly points at pages; facts arrive when Claude scrapes them (live) or calls an Alexandria provider (structured).
That single design difference explains most of what follows.

## Firecrawl's strengths (what wins)

1. **Live verification and freshness.** In Firecrawl's wins, live verification is cited in 97–98% of cases (all
   three competitors). Freshness votes: Firecrawl 45–55% vs 9–13% for competitors. Scrapes with `maxAge: 0`, render
   waits and location settings reach current, dynamic, localized pages.
   - bf-431 vs Exa (coupons, +2.0): a rendered scrape of KaBuM's dynamic coupon page gave dozens of official codes
     (BLACKDASBLACKS, GUS20...) with conditions; Exa's fetch missed them.
   - bf-337 vs Parallel (deals, +2.0): Portuguese search with a Brazil location, then live scrapes confirmed R$599,99
     and sizes; Parallel relied on cached pages.
2. **Structured data, when it is used.** Runs where Alexandria returned records: SxS **+0.42** [+0.32, +0.52]
   (deals +0.50, prices +0.52), versus +0.08 when a relevant provider was offered but ignored.
   - bf-418 vs Exa (prices, +2.0): Amazon prices/offer capabilities verified five ASINs with prices and delivery costs.
   - bf-151 vs web search (deals, +2.0): Woot, Slickdeals and DealSea providers returned live offers after page
     scrapes of those sites failed.
3. **Trust and caveats.** Trust votes 34–42% vs 14–18%; clearer caveats cited in 87–92% of wins.

## Firecrawl's weaknesses (what loses)

1. **Breadth and completeness.** Completeness votes go to the competitor (40–45% vs 19–22% against Exa and
   Parallel); competitors list ~1 more exclusive offer per comparison. In losses, the competitor had more actionable
   detail (87–94%) and more codes or offers (69–84%). In 84% of losses the deciding fact never appeared in Firecrawl's
   evidence: a coverage problem, not Claude misreading what it had.
   - bf-430 vs Parallel and web search (coupons): Firecrawl found COS UK's 20% headline live but, after one search,
     never reached the terms page with the 25–30 Nov dates or the BF20 code.
   - bf-137 vs Parallel (coupons): Firecrawl priced the items separately (~€330); Parallel found the €302 bundle.
   - Claude's own reasoning notes show it settles for a known-partial answer in 66% of Firecrawl runs; those runs score
     +0.08 vs +0.58 when it had enough evidence.
   - **Tested causally:** telling the agent to "run a targeted search for each part of the request before reading
     pages" raised Firecrawl's overall score by **+0.15** [+0.02, +0.28] on 100 queries (deals +0.33), with 5.5 instead
     of 2.5 searches, ~4 s and 22% more cost per query.
2. **Snippet pinpointing.** Firecrawl's highlights rarely carry the code or price: on coupon queries its evidence
   held 9.5 codes per query vs Parallel's 16.4 (and Parallel's search alone surfaced 13.9). The tool description
   steers agents away from full-page search results (`scrapeOptions` used in 3 of 1,257 searches). Competitors take
   76–89% of the codes and prices in their answers straight from search results; Firecrawl ~50%, needing page reads
   for over a quarter.
   - An agent-side workaround (search with per-result quoted extracts) did not help (−0.10 vs a same-day control;
     coupons −0.30): it replaced live page reads. The fix has to be in default highlights, not extra fetches.
   - **But retrieval matters more than snippets (side check, results/bonus/side_snippets_vs_pages.md).** In the
     126 losses where the deciding fact never reached Firecrawl's evidence, the winning page was in Firecrawl's search
     results only 8% of the time; 74% of the time Firecrawl never returned that page. Replaying the competitors' exact
     queries through Firecrawl search (48 losses): the winning site still didn't come back in 56% (index/ranking);
     the exact page did in 29% (the agent's query wording). Search may be Firecrawl's weak link; based on losses only,
     so a direct search-only head-to-head would confirm it.
3. **Alexandria adoption.** Used in 54% of runs, never as the first tool (median step 5), ignored when a relevant
   provider was offered in 69% of losses vs 51% of wins. Search offers a noisy list (median 34 providers; YouTube the
   most offered), hints often name the wrong provider (17 of 25 said Best Buy), and 14% of calls fail on arguments.
   - bf-250 vs Exa (deals, −2.0): Firecrawl never called the offered Slickdeals provider, the very source Exa used to
     find the deal and code.
   - It is a visibility problem: where offered providers went unused, Claude's notes never mention them in 91% of runs.
   - **But pushing providers harder is not the fix (tested causally):** a "call the matching provider early" nudge
     raised Alexandria use from 60% to 81% and *lowered* Firecrawl's overall score by −0.14 [−0.29, +0.01] (coupons −0.39
     [−0.59, −0.19]) by crowding out searches. The +0.42 association reflects good query-provider fit, not volume.
   - **What works is providers in addition to search (tested):** a nudge to check both the store's own page and
     coupon/deal sources, including matching providers, raised Alexandria use to 94% *without* cutting searches or
     page reads, and raised Firecrawl's overall score by **+0.16** [+0.00, +0.31] against a same-day control (coupons
     +0.24, prices +0.27).
   - **The gain is Alexandria being triggered where it wasn't (strongest evidence it is under-triggered):** on the 42
     queries where only the nudged run called a provider, the score rose **+0.33** [+0.10, +0.57]; where both runs
     already used one, +0.02. Coupon-provider calls went from 15 to 152 (savings.com, promocodes.com, couponfollow,
     Firecrawl's own `coupon-waterfall` 5 -> 23 queries), deal-provider calls 66 -> 124; product providers barely
     changed. Unprompted, Claude uses Alexandria for product lookups and leaves the coupon and deal providers idle.
     Structured data works as a supplement to web search, filling what search misses, not a replacement.
   - bf-315 vs Exa and web search (prices): Firecrawl's own scrape showed a $44.99 filter, but the run skipped the
     offered dealnews/slickdeals providers and missed two more models.
4. **Coupons.** Even with Alexandria records Firecrawl only breaks even on coupons (+0.08). In coupon losses neither
   side usually has a verified code; the competitor wins with more sourced detail (terms, thresholds, expiry), while
   Firecrawl's answer is "more cautious". The tested coupons nudge (above) closed part of this: coupons +0.24.
5. **Scrape coverage and page size.** Failed scrapes go with lower scores (+0.07 vs +0.31); unsupported sites include
   Reddit, Facebook, Mashable and ZDNet. Very large pages (up to 1.19M chars) caused one context overflow.

## Competitor by competitor

**Exa: the closest competitor (+0.11).** Lean and fast (4 tool calls, 27 s), few errors (27 tool errors in 500
runs), date-filtered advanced search in about half the runs. When its highlights alone answer the question, Exa
matches Firecrawl (−0.02); when it has to read pages, Firecrawl leads (+0.14). Exa is weakest on freshness (13% of
votes) and wins on completeness (45% vs 19%) and deal quality (31% vs 22%). Firecrawl's losses to Exa split between
breadth (44%) and evidence Firecrawl never surfaced (34%).

**Parallel: the cleanest answers, a smaller SxS threat (+0.21).** Long, objective-driven excerpts give it breadth in
few calls; pointwise it most often meets every constraint (85%) with grounded claims (74 "good & grounded" of 100).
Its MCP is awkward for agents (rejected `search_queries` strings in 296 runs, invented tools in 280) but that friction
costs time, not outcomes (+0.22 vs +0.20). Its `products.search` vertical made no measurable difference (+0.19 vs
+0.23). It is strongest against Firecrawl when it answers from excerpts alone (+0.12, not significant).

**Claude web search: broad but fragile (+0.46).** Many searches and code steps, but 39% of its fetches fail
(URLs it hasn't "seen", inaccessible pages), it is the least grounded (38% of answers with an unbacked key claim),
and it is slow. Firecrawl's lead doubles when web search has 2+ failed fetches (+0.69 vs +0.30). Where it wins, it
is again breadth and actionable detail (bf-246: it found the Slickdeals report of Costco's iPad mini price that
Firecrawl's blocked scrapes and skipped Flipp provider missed).

## What is in Firecrawl's control (trajectory -> action)

| Trajectory pattern | Evidence | Owner |
|---|---|---|
| Few searches, many scrapes; sub-questions never searched | breadth losses, 84% of deciding facts absent | tool design + guidance |
| Highlights miss codes/prices | 9.5 vs 16.4 codes; 150 vs 2,200 chars | search product |
| Relevant provider offered but ignored; used late | +0.42 vs +0.08; never first | search result + hints |
| Argument errors on Alexandria calls | 14% of calls | provider contracts |
| Unsupported or failed scrapes | +0.07 vs +0.31 | scrape coverage |
| Huge pages | up to 1.19M chars, one overflow | scrape output |

## Action items

1. **Widen and improve search retrieval.** Most deciding pages never appear in Firecrawl's results, even for the
   competitors' own queries: deal threads, dated price pages, regional store pages and coupon sites. Evaluate search
   ranking and coverage directly (same queries to all three search APIs, judged head-to-head).
1b. **Make search results carry the facts (snippet pinpointing).** For deal-type objectives, return longer,
   objective-focused highlights, or extract codes, prices and validity dates into the default result. Not via
   `scrapeOptions`: the agent-side version (quoted extracts per result) tested −0.10 because it replaced live page
   reads. Secondary to item 1: in most losses the page wasn't found at all.
2. **Get Alexandria's coupon and deal providers triggered, as a supplement to web search.** Alexandria is
   under-triggered: the coupons nudge's +0.16 comes almost entirely from the 42 queries where it newly triggered a
   provider (+0.33 [+0.10, +0.57]; +0.02 where both runs already used one), mostly coupon providers (calls 15 -> 152)
   and deal providers (66 -> 124). Surface 1–3 matching coupon/deal providers next to the web results where the agent
   will notice (it misses them 91% of the time today), with accurate hints (not Best Buy by default), ranking by fit
   (not YouTube by default) and a ready-to-use call. Frame them as "check both", never "instead of": the
   "providers early, before scraping" nudge cut searches and lost −0.14 (coupons −0.39).
3. **Simplify Alexandria calls.** Sensible defaults for required options (e.g. infer `store` for coupon
   capabilities), clearer errors, and records that carry dates and validity.
4. **Improve coupon data.** Coupon providers that return verification dates, expiry and terms would turn "no
   verified code" into actionable answers; the coupon family is where Firecrawl does not win yet. Tested by proxy:
   asking for the store page plus coupon sources, with conditions, expiry and source per code, gave coupons +0.24.
5. **Close scrape gaps and cap page output.** Fallbacks for unsupported sites (cached copies or provider routes for
   Reddit/Facebook/news), and trimmed, main-content output to avoid context bloat.
6. **Guide a breadth pass first (tested: +0.15).** In tool descriptions or hints, encourage one targeted search per
   part of the request (store, product, terms/exclusions, dates) before deep scraping. A prompt-level version of this
   raised Firecrawl's overall score significantly (deals +0.33) for ~22% more cost.
7. **Use this harness as a regression benchmark.** Re-run the Firecrawl arm after each change and judge it against
   the saved competitor answers: about $180 and ~1 hour to re-run the arm, plus about $150 and ~40 minutes for SxS
   judging with three judges on 500 queries (a 100-query check costs about a fifth). Track coupons and completeness
   specifically. Always include a same-day re-run of the unchanged arm as the control: a one-day date gap moved
   the unchanged arm by +0.17 through freshness alone.

Caveats: the agent is one model (Claude Sonnet 5.5) and one domain (Black Friday shopping); trajectory effects are
correlational except the five intervention tests (100 queries each, prompt nudges as a stand-in for tool changes);
single agent runs are noisy (re-runs share ~45% of cited sources), so examples illustrate patterns rather than prove
them; loss-mining tags are an LLM's first pass awaiting human review. Details: results/bonus/bonus_trajectory.md.
