# Why Firecrawl trails Parallel on pointwise usefulness (100 family-balanced queries, 4-judge panel, rubric v3)

Pointwise usefulness: Parallel 4.47, Exa 4.30, Firecrawl 4.26, web search 4.17. Paired gap Parallel - Firecrawl
+0.21 [+0.09, +0.34]. "Good & grounded" outcomes: Parallel 74, Firecrawl 59.

## 1. Grounding is not the problem
- Answers with an unbacked key claim (code/price/discount/deal), mean of 4 judges: Parallel 21%, **Firecrawl 22%**,
  Exa 25%, web search 38%.
- Most unbacked claims are prices Claude computed ("implied sale price about €749", "≈ $101.52 after 10%").
  About 26% of Firecrawl's (and Exa's) unbacked key claims look like Claude's own arithmetic, vs 16% for Parallel.
  The rubric counts derived numbers as unbacked, which costs Firecrawl a little.

## 2. Constraints: a small gap, concentrated in "condition" constraints
- Hard constraints missed (majority vote): Firecrawl 30/279, Parallel 22, Exa 28, web search 31.
- By type, store/product/region/budget are near parity; **condition** constraints ("a code usable at checkout",
  "no activation requirement", "lightweight") are missed 25% (Firecrawl) vs 14% (Parallel).
- About half of each arm's misses are 2-2 judge splits, not clear misses.
- 25 of Firecrawl's 30 misses were already absent from the evidence Firecrawl returned (vendor side); Claude
  rarely drops a constraint the evidence covered.

## 3. The real driver: partial matches on coupon queries
- Outcome "vendor partial match" (offers found, but not fitting every constraint): Firecrawl 18, Parallel 7.
- Queries Firecrawl lost to Parallel: 40 (coupons 12, deals 16, prices 12); won: 17 (coupons 1).
- In the lost coupon cases Parallel tends to surface more third-party codes (presented as unverified), while
  Firecrawl more often reports that no verified code exists. The rubric rewards a hedged concrete code over
  "none found", a value judgement worth confirming.

## 4. Link to the research path (ties to the Alexandria adoption gap)
- Claude used Alexandria in 60/100 Firecrawl runs. With Alexandria: usefulness 4.37, partial matches 13%.
  Without: 4.10, partial matches 25%.
- Lost vs won against Parallel: Alexandria used 60% vs 76%; failed scrapes 16 vs 1.

## Implications
- For Firecrawl: getting Claude to use Alexandria (especially coupon providers) and fixing scrape coverage looks
  like the main lever; grounding quality is already at parity.
- For the eval: decide whether (a) derived arithmetic should count as unbacked and (b) a hedged unverified code
  should beat an honest "no verified code found". Both currently tilt slightly against Firecrawl.

## 5. Why Parallel surfaces more coupon codes (33 coupon-family queries)
- Codes visible in the evidence per query: Parallel 16.4, Exa 11.5, **Firecrawl 9.5**, web search 18.4, even though
  Firecrawl's evidence is the largest of the three vendors (157k chars vs Parallel 88k).
- Where they come from:
  - Parallel `web_search`: **13.9 codes/query** from ~3 searches. Each search returns query-focused excerpts pulled
    from many pages at once (median 28k chars per result), so the code text itself arrives with the search.
  - Firecrawl `firecrawl_search`: 4.9 codes/query. Results are short snippets (median 9k chars incl. the tool
    list); to see codes Claude has to scrape pages one at a time.
  - Firecrawl `firecrawl_scrape`: 2.4 codes/query from 4.8 scrapes (often official store pages, some fail).
  - Firecrawl Alexandria: 2.1 codes/query from 0.9 calls/query, the most code-dense source per call, but under-used.
- Result: Firecrawl answers end with no code in 7/33 coupon queries (Parallel 4, Exa 3, web search 2).
- Implication: breadth per search call is Parallel's advantage. For Firecrawl, richer search results (page content
  or extracts with the search) and more Alexandria coupon-provider use are the levers.

## 6. Key finding: Alexandria is under-triggered (a trajectory problem, not a discovery problem)
- **Discovery works:** Firecrawl's first search offered Alexandria providers in 98/100 runs, and a relevant provider
  (one the original agent used) in 67/85 Alexandria-type queries.
- **Claude doesn't act on it:** Claude called Alexandria in only 48 of those 85. In 26 runs a relevant provider was
  offered and ignored, 10 of them ranked #1 in the list.
- **When used, it comes late:** median step 5; in 39/53 runs only after scraping first. Claude defaults to
  search, then scrape.
- **It pays off when used:** usefulness 4.37 with Alexandria vs 4.10 without; coupon providers return the most codes
  per call of any source.
- **Likely causes:**
  1. A noisy offer list: ~34 providers per search; YouTube is the most offered on Black Friday queries.
  2. Misleading hints: 17/25 hints named Best Buy, whatever the query.
  3. Calling friction: 14% of Alexandria calls failed on missing or invalid arguments.
  4. Claude's default search-then-scrape habit, with nothing in the results signalling that a structured lookup is better.
- **Implication:** the gap to Parallel on coupons is largely fixable on Firecrawl's side, through how Alexandria is
  presented via MCP: fewer, better-ranked providers, accurate hints, simpler calls.
- **Suggested test:** re-run the Firecrawl arm with a short instruction to try Alexandria first, and measure how much
  of the gap closes.

## 6. Root cause: snippet pinpointing, not search reach
- Same reach: on coupon queries both vendors surface ~21-22 distinct pages per query and ~8-9 results per search.
- Different depth per result: Parallel returns objective-driven excerpts of **~2,200 characters** per result;
  Firecrawl returns highlights of **~150 characters**. The actionable detail (the code, price or expiry) usually
  sits in Parallel's excerpt and outside Firecrawl's highlight, even when Claude passed an `objective`.
- This is by design. Full page text in search is opt-in (`scrapeOptions`, billed as a scrape per result), and
  the `firecrawl_search` tool description tells agents to leave it unset ("highlights usually answer").
  Claude complied: `scrapeOptions` was used in **3 of 1,257** searches across all 500 runs.
- So Claude has to scrape pages one by one to see codes, and covers only a few of the ~21 pages it found.
- Lever for Firecrawl: highlights that pinpoint actionable facts (codes, prices, validity) or are longer for
  deal-type queries, and/or tool guidance that allows `scrapeOptions` when the task needs on-page details.
- Not yet measured: for pages Claude later scraped, how often the code was on the page but missing from the
  search highlight (separates "pinpointing missed it" from "the page never had it").

## 7. Where these problems show up in SxS (500 queries, no-marker variant, 3 judges)
- **Snippet pinpointing -> completeness and coverage.** Firecrawl loses the completeness aspect in every family
  (23-27% of votes vs 36-41% for the competitor; worst on coupons) and deal quality slightly; competitors list about
  one more exclusive offer per comparison. Firecrawl's evidence had fewer codes than the competitors' average in
  117/154 coupon queries (median 7 vs 12). Per query, the code deficit does not decide the verdict (Firecrawl +0.13
  when it saw fewer codes, +0.04 when not): Firecrawl's freshness and trust wins (43-58% and 35-41% of votes) offset it.
- **Alexandria adoption is the biggest driver of Firecrawl's SxS result** (observational; easier queries may also
  attract Alexandria):

  | Firecrawl run | n | SxS score vs all competitors |
  |---|---|---|
  | Alexandria used and returned records | 239 | +0.42 [+0.32, +0.52] |
  | Alexandria used, no records | 30 | -0.03 |
  | Relevant provider offered but not used | 124 | +0.08 [-0.07, +0.24] |
  | No relevant provider offered | 107 | +0.19 |

  The adoption gap (relevant provider ignored) costs roughly the whole lead.
- **Failed scrapes:** +0.07 with at least one failed scrape vs +0.31 without.
- **Coupons are different:** even with Alexandria records Firecrawl is only +0.08 on coupons. In coupon losses
  neither answer usually has a verified code; the competitor wins with more actionable, sourced detail (terms,
  thresholds, expiry, payment-method discounts) while Firecrawl's answer is "more cautious". Firecrawl's wins cite
  freshness (42% of reasons vs 30% in losses) and the competitor's stale or expired offers (23% vs 14%).

Update (intervention test): nudging the agent to call providers early raised Alexandria use (60% -> 81%) but lowered
Firecrawl's SxS score (-0.14; coupons -0.39), so the Alexandria association above reflects query-provider fit, not
volume. A breadth nudge (one search per part of the request) raised it (+0.15). See results/bonus/bonus_trajectory.md.
