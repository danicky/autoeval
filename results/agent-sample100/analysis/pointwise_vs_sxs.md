# Why pointwise and SxS disagree (100 family-balanced queries)

Pointwise = 4-judge panel, rubric v3, usefulness = median computed ladder (1-5).
SxS = 3 judges x both orders, evidence variant with Opus fact-check markers; score from Firecrawl's side (-2..+2).

| Firecrawl vs | Pointwise usefulness gap | SxS score |
|---|---|---|
| Parallel | Parallel ahead (+0.21, significant) | Firecrawl +0.17 (n.s.) |
| Exa | even (+0.04) | Firecrawl +0.27 (significant) |
| Built-in web search | -0.10 (n.s.) | Firecrawl +0.55 (significant) |

## 1. Pointwise can't separate ~40% of pairs; SxS breaks those ties toward Firecrawl
- Exact pointwise ties: Exa 42, Parallel 43, web search 34 of 100.
- SxS on those ties: Firecrawl preferred 23 vs 13 (Exa), 25 vs 15 (Parallel), 22 vs 9 (web search).
- In tie-breaks favouring Firecrawl, SxS judges cite freshness (61% of votes), trust (56%), deal quality (46%).

## 2. About 1 in 5 pairs get opposite verdicts, mostly "pointwise: competitor, SxS: Firecrawl" (49 pairs)
- Pointwise marked Firecrawl down on honesty/grounding, not constraints: honesty overclaims/minor 13/12 for
  Firecrawl vs 3/5 for the competitor; unbacked key claim 17 vs 6. Both met every constraint in 37 of 49.
  Only ~5% of Firecrawl's flagged claims there are Claude's own arithmetic, so that is not the cause.
  Several of these flags come from a single judge (Sol is strictest), and one flag can drop a rung.
- SxS judges preferred Firecrawl on freshness (73% vs 5% of votes), deal quality (57% vs 6%),
  completeness (60% vs 10%). Their reasons repeatedly cite live verification: "checked Amazon live, per-colour
  stock", "live Newegg prices and 30-day lows", "in-stock listings vs a stale snapshot".
- Example bf-032 (Starlink Mini ~$199, no activation): Firecrawl found live in-stock listings and showed Best Buy
  unavailable; web search relied on a stale Best Buy snapshot. Pointwise: web search 5, Firecrawl 3 (a
  constraint only partly confirmed). SxS: Firecrawl +1.67.

## 3. The reverse cases (competitor preferred by SxS) are about completeness and deals
- Where SxS prefers the competitor (37 ties, 15 opposite), the competitor wins completeness (71-78% of votes)
  and deal quality (46-68%), matching Firecrawl's known weakness on multi-part requests and coupon coverage.

## Why: they measure different things
- Pointwise usefulness is a pass/fail ladder: an on-target offer, meeting every hard constraint, honestly caveated,
  with no unbacked key claim. By design it excludes freshness (its own dimension) and gives no credit for live
  verification, better deals or extra coverage beyond "meets the constraints".
- SxS overall is a shopper's holistic preference informed by five aspects, including freshness, deal quality and
  completeness.
- Firecrawl's strength (scraping pages live: current, verified, in-stock details) is exactly what SxS rewards and
  pointwise usefulness does not. Parallel's strength (clean, on-target, grounded answers that clear every gate) is
  what pointwise rewards.

## How to report it
- Use both, labelled for what they measure: pointwise = "how often the answer is a reliable, on-target, grounded
  offer"; SxS = "which answer a shopper would rather get".
- Show freshness next to usefulness; it explains much of the gap. A combined view (usefulness among fresh answers)
  is a possible addition.
- Pointwise's honesty gate is the most judge-sensitive part (Sol strict, Flash lenient); treat single-rung
  differences with caution.
