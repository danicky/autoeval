# AutoEval

**A repeatable pipeline that turns evals into testable product changes**, applied to agentic search:
Firecrawl against Exa, Parallel and Claude's built-in web search.

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="https://danicky.github.io/autoeval/results/agent-sample100/analysis/autoeval_eval_factory.html"><img src="docs/img/eval-factory.jpg" alt="AutoEval - An Eval Factory"></a>
      <h3><a href="https://danicky.github.io/autoeval/results/agent-sample100/analysis/autoeval_eval_factory.html">AutoEval - An Eval Factory →</a></h3>
      The method on one page: the five-step pipeline, the side-by-side eval setup, where humans
      approve, and the caveats.
    </td>
    <td width="50%" valign="top">
      <a href="https://danicky.github.io/autoeval/results/agent-sample100/analysis/autoeval_black_friday_case_study.html"><img src="docs/img/case-study.jpg" alt="AutoEval - A Case Study on Black Friday Deals"></a>
      <h3><a href="https://danicky.github.io/autoeval/results/agent-sample100/analysis/autoeval_black_friday_case_study.html">A Case Study on Black Friday Deals →</a></h3>
      What it found on 500 shopping queries: Firecrawl's win/loss record, three gaps with causal
      evidence, the nudge experiments, and the top product actions.
    </td>
  </tr>
</table>

> Both pages are live on GitHub Pages; click a screenshot or title to open it. The source files are in
> [`results/agent-sample100/analysis/`](results/agent-sample100/analysis/).

---

## Documentation and reproducibility

Everything below is for people who want to understand the method in depth or re-run it.

### How it works

```
Eval  ->  win/loss patterns  ->  hypotheses  ->  intervention experiments  ->  product suggestions
```

1. **Eval.** The same agent (Claude) answers every query once per search product; only the
   tools change. LLM judges compare Firecrawl's answer with each competitor's side by side
   (coverage, freshness, grounding, constraint satisfaction), using three judge models from
   different providers to limit bias.
2. **Win/loss patterns.** Confident losses (all judges agree) are mined for common failure modes.
3. **Hypotheses.** Failure modes are traced back to the agent's trajectory: which tools it
   called, what they returned, and what it never saw.
4. **Intervention experiments.** Each hypothesis is tested by changing one thing (here, one
   instruction in the agent's prompt) and re-running the eval against a same-day control.
5. **Product suggestions.** Only hypotheses that survive the experiments become recommendations.

Humans approve the sample and rubrics, the loss patterns, the hypotheses and the interventions.

### Repository layout

| Path | What it is |
|---|---|
| `results/agent-sample100/analysis/` | The two pages above, plus the detailed write-ups behind them |
| [`AGENTIC_SEARCH_COMPETITIVE_ANALYSIS.md`](AGENTIC_SEARCH_COMPETITIVE_ANALYSIS.md) | Playbook: design decisions, pitfalls, and how to run this for a new scenario |
| [`vendor-setup-reference.md`](vendor-setup-reference.md) | How each vendor's API and MCP server is called, with pricing notes |
| [`bench/`](bench/) | The harness: runner, vendor adapters, agent loop, judges, reports ([bench/README.md](bench/README.md)) |

**Not included:** API keys and data. The query set (`black-friday-pack-queries.csv`) and all
run outputs (trajectories, judgments, logs under `results/`) stay local.

### Setup

Python 3.12. Search and answer modes use only the standard library; agent mode and the
judges need the Anthropic SDK.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env    # then add your own keys
```

Keys used: Firecrawl, Exa, Parallel, Anthropic (agent and Claude judge) and OpenRouter
(the other judge models).

You also need a query file: a CSV with at least `id`, `query` and `intent` columns (`tool` is
used for stratified sampling), saved at the repo root as `black-friday-pack-queries.csv` or
passed with `--corpus`.

### Running it

```bash
# 1. Agent runs: one per query per arm (dry-run first to see the cost estimate)
.venv/bin/python bench/run.py --mode agent --sample 100 --dry-run
.venv/bin/python bench/run.py --mode agent --sample 100 \
  --vendors claude+websearch,claude+firecrawl,claude+exa,claude+parallel --budget-per-vendor 40

# 2. Side-by-side judging, one judge model per call (repeat for each judge)
.venv/bin/python bench/sxs.py --run agent-sample100 --queries 100 --variant nomarkers --orders adaptive

# 3. Intervention: re-run Firecrawl with one extra instruction, judge it against the saved competitor answers
.venv/bin/python bench/run.py --mode agent --sample 100 --vendors claude+firecrawl --run my-nudge \
  --system-suffix "Run a separate targeted search for each part of the request."
.venv/bin/python bench/sxs.py --run agent-sample100 --ref-run my-nudge --queries 100 --variant nomarkers --orders adaptive
```

Runs resume where they stopped, and every vendor has a spending cap. More options and the
pointwise judge are in [bench/README.md](bench/README.md). To rebuild the case study page after
editing `competitor_analysis.md`, run `python3 bench/md_page.py`.

### Caveats

- Results come from one agent model (Claude Sonnet 5.5) and one domain (Black Friday shopping).
- Interventions were prompt nudges standing in for product changes; they need confirming with real changes.
- LLM judges stand in for people; the rubrics should be checked against human ratings.
