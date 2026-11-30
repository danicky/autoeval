# Firecrawl arm: failure modes (first 100 queries, Claude Sonnet 5.5 + Firecrawl MCP)

Source: `bench/firecrawl_dive.py` over the saved trajectories; no LLM. Per-query data: `firecrawl_dive.json`.

## 1. Discovery works; adoption doesn't (biggest gap)
- Firecrawl's **first** search offered Alexandria providers in 98/100 queries, and a provider the original
  agent used in 67/85 Alexandria-type queries (exact capability: 62).
- Claude used Alexandria in only 48/85 of those (41 with records). In **26** queries a relevant provider was
  offered and ignored.
- Ranking is not the cause: the ignored relevant provider was ranked **#1 in 10/25** cases; median rank 2
  whether used or not. Example bf-023: `firecrawl/coupon-waterfall` ranked #1 (what the original agent
  used); Claude ran 3 searches + 6 scrapes instead.
- When used, Alexandria is mostly a **fallback**: in 39/53 runs it came only after scraping; within the first
  three tools in just 9.

## 2. The offered tool list is noisy
- Median **34 providers offered per search** (max 87). Most offered overall: `youtube-com` (486 times).
  Unrelated entries appear (e.g. `claude-com/product-website/*` on a coupon query).
- All 15 web-type queries were offered providers; none relevant. Likely choice overload.

## 3. Hints point to the wrong provider
- 25 queries got an `agent_hint` naming a provider; **17 named Best Buy**. The hinted provider matched the
  original agent's choice in only 7/25. Claude followed the hint 6 times.

## 4. Alexandria call ergonomics
- 249 calls, 0 tool-level errors, but ~35 per-call errors (14%), 27 of them `invalid_option` /
  `missing_option` (e.g. "coupon-waterfall requires store").
- Reading the provider contract first only helps a little (13% -> 9% argument errors). Claude
  self-corrects: 9 of 11 queries with an argument error later succeeded.
- When the call is right, data is reliable: only 11/186 calls returned zero records.
- Claude favours product-search providers (Amazon, Newegg) over coupon providers: provider matched the
  original agent in 113/249 calls; exact capability in 64.

## 5. Scraping
- 34/454 scrapes failed; 31 with "Firecrawl can't scrape this site because it is currently not supported"
  (mashable, facebook, zdnet, reddit, ign...). The message already suggests Alexandria.
- 11 pages over 200k characters (max 1.19M, slickdeals.net) bloat context; in the 500-query run one
  Firecrawl run exceeded Claude's 1M-token context and crashed (retry succeeded).
- 20 homepage scrapes (low value) and 3 repeat scrapes of the same URL.

## Open question (needs judge results)
Does using Alexandria produce better answers? Join `firecrawl_dive.json` with the judge outcomes.

> See firecrawl_losses.md section 6: Alexandria under-triggering is the key finding.
