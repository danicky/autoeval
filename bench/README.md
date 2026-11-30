# Vendor benchmark: Firecrawl / Exa / Parallel

Runs `black-friday-pack-queries.csv` through all three vendors and records
latency, cost, results and answers. Uses only the Python standard library. Keys are read from `../.env`.

## Modes

| mode | Firecrawl | Exa | Parallel |
|---|---|---|---|
| `search` (top 10 results) | `POST /v2/search`, web | `POST /search`, `auto` + highlights | `POST /v1/search`, `advanced` |
| `answer` (answer + citations) | `POST /v2/agent` with Alexandria exchange on | `POST /answer` | `POST /v1/responses`, effort `low` |

| `agent` (Claude answers, with or without tools) | arm `claude+firecrawl`: Firecrawl MCP | arm `claude+exa`: Exa MCP | arm `claude+parallel`: Parallel MCP |

Agent mode also has a **`claude`** baseline (no tools) and an opt-in **`claude+websearch`**
arm (Anthropic's built-in web search + fetch). Every arm gets the same model, system
prompt and query. Only the tools differ.

Every tier is a flag: `--exa-search-type`, `--parallel-search-mode`,
`--exa-answer-model`, `--parallel-effort`, `--fc-agent-max-credits`.

## Usage

```bash
python3 bench/run.py --mode search --sample 15 --dry-run       # plan + cost estimate, no calls
python3 bench/run.py --mode search --sample 15                 # stratified by the `tool` column
python3 bench/run.py --mode answer --ids bf-001,bf-002
python3 bench/run.py --mode search --all --cap exa=4           # per-vendor USD caps
python3 bench/report.py --run search-sample15                  # report + side-by-side review
```

- Output goes to `results/<run>.jsonl`. Running the same command again resumes the
  run: rows that already succeeded are skipped and failed rows are retried.
- Budget guard: before each call, the worst-case cost is set aside against the
  vendor's cap (`--budget-per-vendor`, default $3, or `--cap vendor=usd`). When
  the next call would exceed the cap, that vendor stops.
- `--max-age-hours H` forces fresher content (Exa `contents.maxAgeHours`; Parallel
  `fetch_policy.max_age_seconds`, minimum 600). It added no cost in testing, but
  latency rose roughly 7–17×. Firecrawl search has no equivalent setting without scraping.

## Agent mode

Agent mode needs the Anthropic SDK, which is installed in `.venv`:

```bash
.venv/bin/python bench/run.py --mode agent --sample 20 --dry-run
.venv/bin/python bench/run.py --mode agent --ids bf-002 --vendors claude,claude+websearch
.venv/bin/python bench/run.py --mode agent --sample 100 --vendors claude,claude+websearch,claude+firecrawl,claude+exa,claude+parallel --budget-per-vendor 40
```

- Model `--claude-model` (default `claude-sonnet-5-5`) and `--claude-effort` (default
  `high`, which is also the API's default for Sonnet 5.5). Refusals use the server-side fallback (`fallbacks: "default"`).
  The record logs the model that actually answered and whether a fallback happened.
- Prompt caching is on by default (`--no-cache` turns it off). The static prefix (tools +
  system) is marked, and automatic caching covers the growing tool loop. In testing it cut
  Claude's cost per token 26–61% (more for arms that take more steps), and 47–72% per
  query on the expensive arms.
- If Claude calls a tool that does not exist, the harness returns an error result and lets
  it continue, as a chat client would. These calls are recorded in `meta.invented_tools`.
  Sonnet 5.5 did this with Parallel's toolset in 3 of 6 test runs, always with
  `parallel_fetch_placeholder`.
- Vendor MCP servers are reached through Anthropic's MCP connector, so Anthropic's
  servers make the MCP calls. Only read-only retrieval tools are enabled (the list is in
  `agent.py`). `--allow-research-tools` adds each vendor's own research agent.
- Long tool loops pause (`pause_turn`) and are resumed up to `--max-continuations` times.
- Cost = Claude tokens at list price + an estimate of the vendor's charges from
  tool-call counts. Claude tokens dominate: in testing they were 90–99% of an arm's cost.
- The no-tools baseline's "citations" are homepage URLs from memory, not sources it read.

## Agent-mode logs (`results/<run>/`)

| Path | Contents |
|---|---|
| `sessions/<started>.json` | Run metadata for each invocation: args, arms, queries, repeats, corpus hash, code hash, SDK and Python versions, model/effort/thinking/tool versions, request templates (redacted), tool snapshots, scheduling, spend, Firecrawl balance before/after |
| `tools/<vendor>__<started>.json` | Each vendor's MCP `tools/list` (names, descriptions, schemas) taken at start; its hash is stamped on every query record |
| `events.jsonl` | Harness events only: run start/end, query start/end, retries, resumed paused turns, replies to nonexistent tools, budget stops |
| `api_calls.jsonl` | Every Messages API attempt: redacted request, response id + request id, stop reason, full usage |
| `trajectories/<arm>/<id>__r<k>.json` | Each conversation in full: every block as returned (thinking summaries, tool calls, tool results incl. nested ones), each turn labelled `corpus`/`claude`/`harness`, timings per block, structured tool calls, final answer, citations, cost |

- Tool calls record Alexandria `provider`/`capability`/`options`, Parallel vertical `id`/`arguments`,
  vendor IDs from results (Firecrawl `conversationId`/`creditsUsed`, Parallel `search_id`/`extract_id`/`session_id`,
  Exa `requestId`), and latency for direct calls.
- Thinking: `adaptive` with `display: "summarized"` (`--thinking-display`). Thinking tokens come from
  `usage.output_tokens_details.thinking_tokens`.
- Built-in web tools default to `_20260318` with `response_inclusion: "full"`, so searches and fetches
  made inside code execution are returned. Their own latency can't be measured (they arrive after the code
  finishes). That arm's answers cite URLs in text, not as structured citations.
- `--repeats N` runs each (arm, query) N times. The scheduler starts all arms for a query together and keeps
  any arm from running more than `--window` queries ahead of the slowest one, because deals change over time.
- Secrets are redacted before writing (`authorization_token`).
- Firecrawl's balance before/after did not match the credits its tool results reported (5 vs 22 in testing).
  Use the per-call `creditsUsed`.

## Cost sources

- Exa: `costDollars` from each response.
- Firecrawl: `creditsUsed` from each response, converted at `--fc-usd-per-credit`
  (default $0.00099, the Standard plan; Hobby is about $0.0038).
- Parallel: computed from list prices. Search reports usage SKUs but no dollar
  amounts, and Responses reports neither.

## Known caveats

- **Firecrawl agent: 5 free runs per day.** On those runs `creditsUsed` is 0,
  missing, or only the Alexandria provider credits. The report flags free runs
  and shows the cost of the billed runs separately. Billed runs were about 105–160
  credits each in testing.
- **Answer mode does not force Alexandria.** With `exchange` enabled and no
  `toolkits`, the agent picks its own sources. In testing it called a provider in
  only 1 of 4 Alexandria-stratum queries. So answer mode measures Firecrawl's
  agent, not Alexandria coverage.
- **Parallel search gets the raw query** as its single `search_queries` entry, so
  all three vendors receive identical input. Parallel recommends 2–3 short
  keyword queries, which an agent would normally write.
- **The answer surfaces differ in depth.** Exa `/answer` takes about 1.5s,
  Parallel `low` about 13s, and the Firecrawl agent about 60s. At closer depth,
  the comparisons are Parallel Task `core`/`pro`, Exa agent `medium`, or Exa
  `deep` search. None of those are wired up yet.
- **The reports are operational, not a quality score.** Use
  `results/<run>-review.html` to read the outputs side by side, or add a judging pass.
