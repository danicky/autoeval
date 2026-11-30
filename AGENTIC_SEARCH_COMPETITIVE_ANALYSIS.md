# Agentic Search Competitive Analysis: a playbook

**How does our search stack up when an AI agent uses it?** A competitive analysis method for search and data APIs
consumed by agents: hold the agent fixed (same model, prompt and queries), swap only the search product behind it,
and measure what each vendor's results are worth to real user queries. Built and proven on the Black Friday pack
(500 queries; Firecrawl as the reference product vs Exa, Parallel and Claude's built-in web search). This playbook is
how to run it again on another pack (e.g. Company Enrichment) or another reference product.

## What it answers

1. **Who wins, head to head?** Against each competitor, which product's answers would a user rather get (SxS, with confidence intervals, by family).
2. **Who is reliable?** How often the answer is an on-target, grounded, honest result (pointwise rubric).
3. **Why?** Which research behaviours (trajectories) lead to wins and losses, and which are in the vendor's control.
4. **What to fix first?** Failure modes ranked by how often they cause losses to competitors (loss mining), i.e. a
   prioritised product roadmap for the search.

## The pipeline

| # | Stage | What happens | Tool | BF cost / time |
|---|---|---|---|---|
| 0 | **Pack card** | Write the pack-specific inputs (below) | human | 1–2 h |
| 1 | **Probe** | Verify keys, list each vendor's MCP tools, 1-query smoke per arm | `run.py --dry-run`, smoke | ~$1, 15 min |
| 2 | **Agent runs** | Every query x every arm, same agent and prompt; full trajectory logs | `run.py --mode agent` | ~$455, ~3 h for 500 |
| 3 | **Trajectories** | Research shape, discovery, friction, provenance; no LLM | `trajectories.py`, `firecrawl_dive.py` | free, minutes |
| 4 | **Pointwise** | Judge panel scores a family-balanced sample with the pack rubric | `judge.py`, `judge_aggregate.py` | ~$350, ~1.5 h for 100 |
| 5 | **SxS** | Reference vendor vs each competitor, all queries, blind, adaptive orders | `sxs.py`, `sxs_report.py` | ~$150, 40 min for 500 |
| 6 | **Reconcile** | Explain where pointwise and SxS disagree (they measure different things) | analysis | free |
| 7 | **Loss mining** | High-confidence losses + matched wins, evidence judging, failure-mode tags, human review | `lossmine.py` | ~$140, 30 min for 150+150 |
| 8 | **Intervention tests** | Re-run the reference arm with one change (prompt nudge or product change) and SxS it against the saved competitor answers | `run.py --system-suffix`, `sxs.py --ref-run`, plus an unchanged same-day control run | ~$65, ~30 min per variant (100 queries) |
| 9 | **Synthesis** | Competitor strengths/weaknesses, trajectory -> action items, regression benchmark | write-up | free |

Do 1 -> 2 -> 3 first; 4 and 5 can run in parallel; 7 needs 5 (and reuses 4's evidence judgments); 8 tests the
action items that 3 and 7 suggest before they go into the synthesis.

## Design decisions (and why)

| Decision | Why | Evidence from Black Friday |
|---|---|---|
| **Agent mode**: fixed agent (Claude Sonnet 5.5, effort high) + each vendor's MCP; plus a no-tools baseline | Measures what customers get when they plug the vendor into an agent; the baseline shows what tools add | Raw API "search mode" missed the agent's own behaviour (e.g. ignored providers) |
| **Primitives only**, vendor research agents off; read-only tool allowlist; neutral MCP label | Compares evidence, not vendors' own agents; no side effects; no label bias | A `parallel` label shaped invented tool names; renaming proved it wasn't the cause |
| **Anthropic MCP connector**, prompt caching on, harness answers invented tools like a client | Realistic client behaviour; caching cut cost 47–72% on expensive arms | Parallel invented tools in 56% of runs; recovery kept them comparable |
| **Log everything** (blocks, timings, tool snapshots, API calls, harness events) | Trajectory analysis and later questions need it; costs nothing to keep | Every later insight came from these logs |
| **Aligned scheduling**, per-arm budget caps that wait rather than stop | Time-sensitive data (deals) must be fetched at the same time for every arm | |
| **Judge panel from different providers**, never the model under test; pilot with sanity cases first | Different providers outvote each other's habits; sanity cases catch a broken judge | GPT strict, Gemini lenient, Opus/Grok near consensus; Grok later dropped for speed |
| **Shared constraint extraction** per query, judged one by one; objective constraints only | Judges disagreed mainly on *which* constraints counted | "All constraints met" was the loosest field until fixed |
| **Usefulness computed from a ladder**, not a free 1–5 | Judges' scales differ; a ladder of checkable rungs agrees far better | Unanimity 6/25 -> 14/25 |
| **Freshness its own dimension**; honesty derived from claims (certain vs hedged) | Freshness is a different question; honesty thresholds differed per judge | Honesty unanimity was 5/25 when judged directly |
| **Families from intent**, family-balanced judging sample, report reweighted to the corpus | The `tool`/source column describes how the incumbent answered, not the question | Exa margin +0.29 on the balanced 100 vs +0.11 on the real mix |
| **SxS**: aspects first, overall last (5-point), blind A/B, both orders on 20% + where judges split | Search-engine SxS practice; position bias measured and cancelled cheaply | Position bias ~0; order consistency 78–92% |
| **SxS without fact-check markers** | Markers cost ~$480/400 queries and changed nothing in aggregate | Same 100 with/without: differences ≤0.07, n.s. |
| **Evidence judging only where you dig** (loss mining) | Evidence is ~90% of tokens; aggregates don't need it, explanations do | Grounding ablation left the pointwise ranking unchanged |
| **Loss mining with matched wins as control**, then human review | A mode only matters if it's more common in losses; LLM tags can be hindsight | "Stopped early" looked decisive but wasn't visible in step counts; the agent's own reasoning notes later confirmed it |
| **Test trajectory findings with interventions** before recommending them | Trajectory patterns are correlational; the fix can backfire | "Alexandria early: +0.68" reversed when forced (−0.14, coupons −0.39); "search each part first" held (+0.15) |

## Pitfalls we hit

- **Pointwise and SxS disagree for good reasons**: pointwise is pass/fail and near its ceiling (40% ties); SxS
  rewards freshness and detail. Report both, labelled.
- **Comparing different subsets misleads**: "flagged vs unflagged" pairs suggested markers mattered; the direct
  same-queries test showed they didn't.
- **Judges are part of the result**: always run sanity cases, report agreement, and keep one consistent grounder.
- **Hidden context limits**: some judges (Grok, 500k) can't read the largest evidence; skip, never truncate.
- **Tool descriptions steer agents**: Firecrawl's search told agents to avoid full-page results; agents complied
  (3 of 1,257 searches).
- **Correlation is not a roadmap**: a behaviour that goes with winning (early provider use) can reflect easy queries;
  forcing it made results worse. Intervention-test every "do more X" recommendation.
- **Single runs are noisy**: re-runs share ~45% of cited sources; use examples to illustrate, aggregates to conclude.
- **Use a same-day control for intervention runs**: if the judge sees the run date or the live web moves, a day's gap
  alone shifts scores (here +0.17 via freshness for an unchanged arm). Re-run the unchanged arm with each batch.

## The pack card (what a new scenario must supply)

| Input | Black Friday | Notes |
|---|---|---|
| **Corpus** | 500 real agent queries from logs (CSV: id, query, language, intent, ...) | Real usage beats synthetic queries; note whose logs they are (bias) |
| **Families** | coupons / deals / prices (from 7 intents) | 3–4 families, each ≥30 queries in the judged sample |
| **Agent system prompt** | "You are helping a shopper ... give source URLs ... say when you can't confirm" | Same for every arm |
| **Arms and tool allowlists** | Firecrawl (search, scrape, map, Alexandria), Exa (search, fetch, advanced), Parallel (search, fetch, verticals), web search | Read-only primitives per vendor |
| **Constraint types** | store, product, region, budget, condition | Objective, checkable from the result |
| **Concrete result** | a code, or a store+product deal with price/discount | What counts as "answered" |
| **Key claim kinds** | code, price, discount, deal (+ validity, eligibility) | Drives grounding and honesty |
| **Freshness rule** | dated within 2 weeks of the run, "Black Friday 2026", or valid on/after run date | Or "n/a" if the pack isn't time-sensitive |
| **SxS aspects** | constraint fit, deal quality, freshness, trust, completeness | 4–6, each with n/a |
| **Failure taxonomy** | discovery not used/late, wrong provider/args, scrape failed, snippet missed detail, evidence lacked, stale, weak query, stopped early, constraint dropped, over-cautious, context bloat | Keep vendor-neutral modes; add pack-specific ones |
| **Reference vendor** | Firecrawl | The one SxS compares everyone against |

## Example: a Company Enrichment pack (draft)

| Input | Draft |
|---|---|
| Corpus | Real enrichment queries from usage logs, e.g. "Find the CFO of Acme GmbH and their LinkedIn", "Headcount and last funding round for X" |
| Families | **people** (person, title, contact) / **firmographics** (size, industry, location) / **financials** (funding, revenue) / **lists** (find all companies matching ...) |
| Agent prompt | "You are researching companies for a sales team. Give specific values with a source and an as-of date; say when you can't confirm." |
| Arms | Firecrawl (search, scrape, `people_company_search/enrich`), Exa (search with company/people categories), Parallel (search, entity/FindAll verticals), web search |
| Constraint types | entity (the right company/person), attribute requested, region, time window, source requirement |
| Concrete result | a specific attribute value attributed to the right entity, with a source |
| Key claim kinds | name, title, email/phone, headcount, revenue, funding amount/date, location |
| Freshness | as-of date within the last 12 months (stricter for titles and funding) |
| SxS aspects | entity accuracy, attribute coverage, freshness, trust/sourcing, completeness |
| Extra failure modes | **wrong_entity** (homonym company/person), **stale_profile**, **unverifiable_contact**, **partial_list** |
| What's easier | Facts are stable and checkable: build a small gold set (50 queries with verified answers) and add a programmatic correctness check next to the judges |

## Porting checklist (current code touchpoints)

The Black Friday specifics live in these places; a new pack replaces them (or, after a small refactor, they are read
from a pack file):

- Corpus path and sampling column: `bench/run.py:106`, `stratified_sample` (`tool` column), and the CSV path in
  `judge.py`, `sxs.py`, `lossmine.py`, `spotcheck.py`, `trajectories.py`, `firecrawl_dive.py`, `judge_aggregate.py`.
- Agent system prompt and tool allowlists: `bench/agent.py` (`SYSTEM`, `MCP`, `DEFAULT_ARMS`).
- Families: `bench/judge.py` (`FAMILY`).
- Rubric, constraint extractor, key claim kinds: `bench/judge.py` (`SYSTEM_V3`, `CONSTRAINT_SYSTEM_V3`,
  `KEY_KINDS`, `metrics_v3`).
- SxS prompt and aspects: `bench/sxs.py` (`SYSTEM`, `ASPECTS`), `bench/sxs_report.py` (`ASPECTS`).
- Failure taxonomy and tagger prompt: `bench/lossmine.py` (`MODES`, `SYSTEM`).
- Reference-vendor deep dive: `bench/firecrawl_dive.py` (Firecrawl/Alexandria specific).

## Before you trust a number

- [ ] Sanity cases pass for every judge (empty, "I don't know", answer to another query, identical pair).
- [ ] Panel agreement reported; disagreements read, not averaged away.
- [ ] Confidence intervals over queries; paired comparisons for arms on the same queries.
- [ ] Results reported per family and reweighted to the corpus mix.
- [ ] Trajectory claims checked against raw counts; LLM tags spot-checked by a person.
- [ ] Costs and times recorded for the next run.

## Outputs (Black Friday reference run)

`results/agent-sample100/` holds trajectories, judge outputs, SxS judgments, loss-mining tags and review pages;
`results/agent-sample100/analysis/` holds the write-ups (competitor_analysis.md, firecrawl_losses.md,
pointwise_vs_sxs.md, firecrawl_failure_modes.md, trajectories.md).
