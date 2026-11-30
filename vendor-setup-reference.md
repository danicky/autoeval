# Exa / Parallel / Firecrawl — how to use each

Reference for the competitive analysis. Everything here came from vendor docs on
2026-11-28. Prices are list prices in USD. Items I could not confirm are marked
**UNVERIFIED** rather than guessed.

---

## 0. The thing to get right before benchmarking

These three are not the same product category, and your query set makes the
mismatch sharp.

`black-friday-pack-queries.csv` is 500 commerce queries (deal discovery, coupon
codes, price verification). The `tool` column says how they were served:

| tool | rows |
|---|---|
| `alexandria_library_read` | 426 |
| `firecrawl_scrape` | 44 |
| `firecrawl_search` | 30 |

85% were answered by **Alexandria providers** — third-party structured commerce
feeds (`joinhoney-com`, `promocodes-com`, `savings-com`, `ozbargain-com-au`) —
not by web search. So the corpus is not a search-quality benchmark; it is mostly
a *structured-provider-coverage* benchmark.

If you run these queries through Exa's and Parallel's plain web search, Firecrawl
wins by construction and the result tells you nothing. The fair counterpart on
each vendor:

| Firecrawl surface | Exa counterpart | Parallel counterpart |
|---|---|---|
| Alexandria provider marketplace (`alexandria_library_read`) | **Exa Connect** `dataSources` (max 5 providers, agent runs only) | **Verticals**: `find_verticals` / `search_vertical`, plus first-party Shopping / Places / Flights / Hotels endpoints |
| `firecrawl_search` | `POST /search` | `POST /v1/search` |
| `firecrawl_scrape` | `POST /contents` | Extract API (`web_fetch` in MCP) |
| `firecrawl_agent` | `POST /agent/runs` | Task API (`/v1/tasks/runs`) |

Parallel is the only one of the three with first-party **Shopping** data
($5/1k requests), which is the closest native fit to this corpus. Exa has no
commerce vertical — its categories are `company`, `publication`, `news`,
`personal site`, `financial report`, `people`. Treat Exa's coverage on coupon/deal
queries as an expected weakness, not a surprise finding.

---

## 1. Exa

Positioning: embeddings-based web search built for agents, plus an async research
agent. Strongest on open-web discovery and "find me pages like this".

### MCP

Remote server: `https://mcp.exa.ai/mcp`

Three auth modes:
- **Keyless** — just connect. Free, rate-limited, search + fetch only. Requires a
  direct IPv4 connection (403 otherwise).
- **OAuth** — connect to `https://mcp.exa.ai/mcp?login`; usage bills to your team.
- **API key** — add header `x-api-key: YOUR_EXA_API_KEY`.

Standard config:

```json
{
  "mcpServers": {
    "exa": {
      "url": "https://mcp.exa.ai/mcp"
    }
  }
}
```

Local npm package instead of remote:

```json
{
  "mcpServers": {
    "exa": {
      "command": "npx",
      "args": ["-y", "exa-mcp-server"],
      "env": { "EXA_API_KEY": "your_api_key" }
    }
  }
}
```

Claude Code: `claude plugin install exa@claude-plugins-official`

Tools:

| tool | default? | what it does |
|---|---|---|
| `web_search_exa` | yes | search, returns ready-to-use content |
| `web_fetch_exa` | yes | clean content from known URLs |
| `web_search_advanced_exa` | opt-in | adds `includeDomains`, `startPublishedDate`, `enableHighlights`, `maxAgeHours` |
| `agent_run` | with OAuth/key only | multi-step research, list-building, enrichment, structured output |

`?tools=` **replaces** the default list, so name every tool you want:
`https://mcp.exa.ai/mcp?tools=web_search_exa,web_fetch_exa,web_search_advanced_exa,agent_run`

### HTTP API

Base `https://api.exa.ai`. Auth: `x-api-key: $EXA_API_KEY` **or**
`Authorization: Bearer $EXA_API_KEY`. Keys at `https://dashboard.exa.ai/api-keys`.
SDKs: `pip install exa-py`, `npm install exa-js` (both read `EXA_API_KEY`).

**Search**

```bash
curl -s -X POST "https://api.exa.ai/search" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $EXA_API_KEY" \
  -d '{
    "query": "Chipman Portugal LG monitor coupon code",
    "type": "auto",
    "numResults": 10,
    "contents": { "highlights": true }
  }'
```

Key params: `query` (required); `type` = `auto` (default) | `lite` | `deep-lite` |
`deep` (legacy: `instant`, `fast`, `deep-reasoning`); `numResults` (default 10,
max 100); `contents` {`text`, `highlights`, `summary`, `maxAgeHours`,
`livecrawlTimeout`, `extras`}; `includeDomains`/`excludeDomains` (max 1200, path
and `*.substack.com` wildcards OK); `startPublishedDate`/`endPublishedDate` (ISO
8601); `category`; `userLocation`; `outputSchema` (adds synthesized `output`; not
allowed with `lite`); `systemPrompt`; `objective`; `additionalQueries` (deep types
only, max 10).

Response carries `costDollars` per request — useful, log it.
**Search does not paginate.** `category: "tweet"` returns 400.

**Contents** — note the options sit at top level, *not* inside a `contents` wrapper:

```bash
curl -s -X POST "https://api.exa.ai/contents" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $EXA_API_KEY" \
  -d '{
    "urls": ["https://example.com/deals"],
    "text": true,
    "maxAgeHours": 0
  }'
```

`maxAgeHours` semantics: omit = cache, fetch if needed; positive N = must be
fresher than N hours; `0` = live crawl within 60s; `-1` = cache only. For deal
and price queries you want `0` — stale cache will silently wreck your results.
Each content type (text / highlights / summary) is billed separately.

**Answer**

```bash
curl -s -X POST "https://api.exa.ai/answer" \
  -H "Content-Type: application/json" \
  -H "x-api-key: $EXA_API_KEY" \
  -d '{"query": "What is the current JB Hi-Fi discount on Samsung 85 inch TVs?", "text": true}'
```

Params: `query`; `stream`; `text`; `model` = `exa` (default) | `exa-pro` |
`exa-research` | `exa-fast`; `systemPrompt`; `userLocation`; `outputSchema`.
Returns `answer` + `citations`.

**Agent** (async, the deep-research surface)

```bash
curl -s -X POST "https://api.exa.ai/agent/runs" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $EXA_API_KEY" \
  -d '{
    "query": "Find valid coupon codes for LG monitors at Chipman Portugal",
    "effort": "auto",
    "budget": { "maxCostDollars": 2 }
  }'
```

Poll `GET /agent/runs/{id}`; list `GET /agent/runs?limit=10`; replay
`GET /agent/runs/{id}/events`; add `Accept: text/event-stream` to stream.
`effort`: `minimal` | `low` | `medium` | `high` | `xhigh` | `auto` (default) |
`ultra`. `budget.maxCostDollars` is $1–$100. Statuses: `queued`, `running`,
`completed`, `failed`, `cancelled`. Completed runs return `output.text`,
`output.structured`, `output.grounding`, `costDollars`,
`usage.agentComputeUnits`. `dataSources` takes up to five Exa Connect providers —
**this is the Alexandria counterpart**, and it only exists on agent runs.

Deprecated: `/findSimilar`, `/context`. There is **no** `/research` endpoint.

Errors: 402 out of credits, 429 rate limit, 503 over capacity (retry w/ backoff).

### Pricing

Free Starter: **$10 in credits on signup, resets to $10 on the 1st monthly, no
card** (up to ~2,500 lite searches), plus a one-time $10 onboarding bonus.

| operation | price |
|---|---|
| search `lite` | $4 / 1k requests (+$1/1k results past 10) |
| search `auto` | $7 / 1k requests |
| `deep-lite` / `deep` | $12 / 1k |
| `deep-reasoning` (legacy) | $15 / 1k |
| `/answer` | $5 / 1k |
| `/contents` | $1 / 1k pages, **per content type** |
| agent fixed effort | minimal $0.012 · low $0.025 · medium $0.10 · high $0.50 · xhigh $1.00 per run |
| agent metered | $0.10/ACU + $0.005/search + $0.02/email + $0.07/phone |
| Websets | $0.10/ACU + $5/1k searches |

Agent `auto` defaults to a $5 cap, `ultra` to $20. Growth plan adds Zero Data
Retention and 50 QPS.

---

## 2. Parallel

Positioning: a web-research *task* platform. Deep multi-step research with
confidence-scored, citation-backed structured output, sold in explicit
cost/latency tiers. Broadest vertical coverage of the three.

### MCP

Remote server: `https://mcp.parallel.ai/mcp` (no trailing slash — 404s).

```bash
claude mcp add --transport http parallel https://mcp.parallel.ai/mcp
```

```bash
codex mcp add parallel --url https://mcp.parallel.ai/mcp
```

Keyed config:

```json
{
  "mcpServers": {
    "Parallel": {
      "url": "https://mcp.parallel.ai/mcp",
      "headers": {
        "Authorization": "Bearer ${env:PARALLEL_API_KEY}"
      }
    }
  }
}
```

The key is read from the env var at connect time, so it never lands in the config
file. Either `Authorization: Bearer ...` or `x-api-key: ...` works. Keys from
`platform.parallel.ai`. Drop the `headers` block for a keyless connection.

Auth tiers:
- **No key** — free, rate-limited: `web_search`, `web_fetch`, `web_decisions`,
  `image_search` (fast mode only).
- **OAuth** — `https://mcp.parallel.ai/mcp?login`; unlocks `web_research`,
  advanced `image_search`, higher limits.
- **API key** — full surface, bills at underlying API rates.

Tools:

| tool | what it does | key args |
|---|---|---|
| `web_search` | Search API, fast mode by default | `objective` (required), `search_queries` (required, 2–3 queries of 3–6 words) |
| `web_fetch` | Extract API — excerpts or full markdown | `urls` (≤20), `objective` (≤200 chars), `search_queries`, `full_content`, `allow_live_fetch` |
| `web_research` | one-call research answer w/ citations (Responses API) | `input` (≤20k chars), `reasoning_effort`, `previous_response_id` |
| `web_decisions` | typed answers — probability / choice / score | `state` (JSON), `questions` (1–100, keyed) |
| `image_search` | images w/ direct URLs + source pages | `objective`, `search_queries` (1–3), `mode` |
| `find_verticals` / `search_vertical` | vertical discovery + query — **UNVERIFIED**, listed but args undocumented | — |

`?tools=web_search,web_decisions` replaces the default list. Header
`x-parallel-mcp-config` overrides per-tool settings via JSON Merge Patch, e.g.
`{"web_search":{"override":{"mode":"basic"}}}` (needs a key or OAuth).

Every tool result reports cost in `_meta["parallel/usage"]` — much better
instrumentation than the other two for a cost comparison.

Legacy servers `https://search.parallel.ai/mcp` and
`https://task-mcp.parallel.ai/mcp` still run but are superseded.

### HTTP API

Base `https://api.parallel.ai`. Auth: `x-api-key: <api-key>`. EU endpoint
`https://eu.parallel.ai` (Search: basic mode only).

**Search**

```bash
curl -s -X POST "https://api.parallel.ai/v1/search" \
  -H "Content-Type: application/json" \
  -H "x-api-key: $PARALLEL_API_KEY" \
  -d '{
    "objective": "Find the largest currently valid JB Hi-Fi discount code for a Samsung 85 inch TV.",
    "search_queries": ["JB Hi-Fi Samsung TV coupon", "JB Hi-Fi discount code November 2026"],
    "mode": "fast",
    "advanced_settings": { "max_results": 10, "location": "au" }
  }'
```

`search_queries` is **required** — a request with only `objective` returns 422.
Queries should be 3–6 keywords, 2–3 of them; `site:` takes a bare domain; no
quoted phrases. `mode` = `turbo` | `fast` | `basic` | `advanced` (default
`advanced`). `max_results`, `source_policy`, `fetch_policy` **must** go inside
`advanced_settings` — top-level returns 422. Also: `max_chars_total`,
`session_id`, `client_model`. `/v1beta` is legacy.

Response: `search_id`, `results[]` (`url`, `title`, `publish_date`, `excerpts[]`),
`warnings`, `usage[]`, `session_id`.

**Task API** — create returns 202 immediately with `status: "queued"`:

```bash
curl -s -X POST "https://api.parallel.ai/v1/tasks/runs" \
  -H "Content-Type: application/json" \
  -H "x-api-key: $PARALLEL_API_KEY" \
  -d '{
    "input": "Find valid coupon codes for LG monitors at Chipman Portugal, with expiry and exclusions.",
    "processor": "core",
    "task_spec": {
      "output_schema": {
        "type": "json",
        "json_schema": {
          "type": "object",
          "properties": {
            "code":       { "type": "string" },
            "discount":   { "type": "string" },
            "expires":    { "type": "string" },
            "exclusions": { "type": "string" }
          }
        }
      }
    }
  }'
```

Then block for the result (default `timeout` 600s):

```bash
curl -s "https://api.parallel.ai/v1/tasks/runs/$RUN_ID/result?timeout=300" \
  -H "x-api-key: $PARALLEL_API_KEY"
```

Returns `{ "run": {...}, "output": {...} }`. For JSON output, `output.content`
matches your schema and **`output.basis` gives per-field citations, reasoning and
a confidence score** — that per-field grounding is Parallel's real
differentiator; neither Exa nor Firecrawl returns it.

Other create-body fields: `metadata` (≤16 keys), `source_policy`,
`advanced_settings` (`location`, `data_sources`, `fetch_policy`),
`previous_interaction_id` (chaining), `mcp_servers` (bring your own tools),
`enable_events`, `webhook`, `memory_scope_key`. Run status codes on
`/result`: 200 OK, 404 failed-or-unknown, 408 timed out but still active, 401, 422.

Status endpoint path is **UNVERIFIED** — "Retrieve Task Run" is documented but
I did not confirm the path; likely `GET /v1/tasks/runs/{run_id}`.

**Responses API** — OpenAI-Responses-compatible, `model` must be `"parallel"`:

```bash
curl -s -X POST "https://api.parallel.ai/v1/responses" \
  -H "Content-Type: application/json" \
  -H "x-api-key: $PARALLEL_API_KEY" \
  -d '{
    "model": "parallel",
    "input": "Current best price on a Bambu Lab H2D in the EU, with seller.",
    "reasoning": { "effort": "medium" }
  }'
```

Point any OpenAI SDK at `https://api.parallel.ai/v1`. `reasoning.effort` =
`low` | `medium` (default) | `high` | `auto`. `background: true` returns 422.
There is **no** separate Chat API — this is it.

### Processor tiers

| processor | documented latency | observed p50 / p90 | max fields | $/1k runs |
|---|---|---|---|---|
| `lite` | 10s–2min | 45s / 1.5min | ~2 | $5 |
| `base` | 15s–3min | 50s / 2min | ~5 | $10 |
| `core` | 60s–5min | 1.5min / 3min | ~10 | $25 |
| `core2x` | 60s–10min | 3.5min / 6.5min | ~10 | $50 |
| `pro` | 2–10min | 3.5min / 7.5min | ~20 | $100 |
| `ultra` | 3–25min | 4min / 10min | ~20 | $300 |
| `ultra2x` | 5–50min | 6min / 9.5min | ~25 | $600 |
| `ultra4x` | 5–90min | 8min / 10.5min | ~25 | $1,200 |
| `ultra8x` | 5min–2hr | 6.5min / 11min | ~25 | $2,400 |

One charge per successful run regardless of field count; failed runs are not
billed. Blocking is only reasonable up to `pro`; use webhooks for `ultra+`. For
agent-waiting workflows the docs push you to the Responses API instead.

### Pricing

| surface | price |
|---|---|
| Search `turbo` / `fast` | $1 / 1k requests (10 results incl.) |
| Search `basic` / `advanced` | $5 / 1k requests |
| extra results past 10 | $1 / 1k results |
| Extract | $1 / 1k URLs |
| Decisions | $1 / 1k fast requests (≤100 questions each) |
| Images / Places | $1/1k fast, $5/1k advanced |
| **Shopping**, Flights, Hotels | $5 / 1k requests |
| Entity Search | $5 / 1k (100 results), +$0.05/1k extra |
| Responses API | low $10 · medium $50 · high $250 per 1k |
| Monitor | lite $3 / base $10 per 1k checks |
| FindAll | preview $0.10 flat · base $0.25+$0.03/match · core $2+$0.15/match · pro $10+$1/match |

Search mode latency: `turbo` ~200ms, `fast` ~700ms, `basic` ~1s, `advanced` ~3s.
`turbo` is English + Japanese only — relevant, since your corpus has 28 non-English
rows (de/fr/pt/es/nl).

Rate limits (from FAQ): Tasks 2000/min, Web Tools 600/min, FindAll 300/hr,
Monitor 300/min.

**Free tier: UNVERIFIED.** No signup credit or trial amount is stated on the
pricing page, FAQ, or quickstart. The only confirmed free access is the keyless
MCP tier. Balance endpoints exist, implying prepaid credits. Ask their sales/support
for trial credits before you budget the bake-off.

---

## 3. Firecrawl (for reference)

### MCP

| mode | URL |
|---|---|
| keyless | `https://mcp.firecrawl.dev/v2/mcp` |
| API key | `https://mcp.firecrawl.dev/v2/mcp` + bearer header |
| OAuth | `https://mcp.firecrawl.dev/v2/mcp-oauth` |

```json
{
  "mcpServers": {
    "firecrawl": {
      "type": "http",
      "url": "https://mcp.firecrawl.dev/v2/mcp",
      "headers": { "Authorization": "Bearer <FIRECRAWL_API_KEY>" }
    }
  }
}
```

```bash
claude mcp add --transport http firecrawl https://mcp.firecrawl.dev/v2/mcp
```

Keyless gives only `firecrawl_search`, `firecrawl_scrape`, `firecrawl_parse`.
Authenticated adds: `firecrawl_map`, `firecrawl_crawl` (+`_check_crawl_status`),
`firecrawl_agent` (+`_status`), `firecrawl_interact` (+`_stop`),
`alexandria_library_search` / `alexandria_library_read`, `people_company_search`
/ `_enrich`, `jobs_search`, `firecrawl_developer_search`, `firecrawl_gov_search`,
the `firecrawl_research_*` family (PubMed / bioRxiv / medRxiv / arXiv + UniProt),
`firecrawl_monitor_*`, `firecrawl_save_skill`, `firecrawl_credit_usage`.
Per-tool schemas aren't in the docs — the client receives them on connect.

Alexandria specifics: discovery is free, execution costs the tool's listed
credits. `alexandria_library_search` runs read-only shell commands (`ls`, `cat`,
`grep`, `jq`) over the catalogue — start with `cat /library/README.md`.
`alexandria_library_read` takes `calls`: 1–10 `{provider, capability, options}`
entries. Gov + Research indexes are free but count against rate limits. A
`THIRD_PARTY_DATA_TERMS_REQUIRED` error means an org admin must accept provider
terms at the `requiresAction.url`; unaccepted providers get skipped and listed in
`exchange.skippedProviders`. **Check this before benchmarking** or you will score
Firecrawl on a partial provider set.

### API

`POST https://api.firecrawl.dev/v2/search` with `sources: ["web","alexandria"]`
returns `web` pages plus ranked `tools`. `POST /v2/scrape` takes an `alexandria`
object (`provider`, `capability`, `options`). `domainTools: true` matches tools to
a domain (free, on by default for search when `alexandria` is in `sources`).
`findTools` is free. Agent mode via `exchange: {"enabled": true}` + optional
`toolkits` (≤5 providers).

### Pricing

| plan | credits/mo | monthly | annual | concurrency |
|---|---|---|---|---|
| Free | 1,000 | $0 | — | 2 |
| Hobby | 5,000 | $19 | $16/mo ($190/yr) | 5 |
| Standard | 100,000 | $99 | $83/mo ($990/yr) | 25 |
| Growth | 500,000 | $399 | $333/mo ($3,990/yr) | 50 |
| Scale | 1,000,000 | $749 | $599/mo ($7,190/yr) | 100 |

Credit costs: scrape 1/page (PDF 1/page; `+4` for JSON format; `+4` for prompt
injection check), crawl 1/page, map 1/call, **search 2 credits per 10 results**,
interact 2/browser-minute, monitor 1/page/check, Research Index free. Agent is
5 free runs/day then dynamic token pricing. Extract is deprecated and unpriced.

Credits roll over only on Scale (1 month) and Enterprise. Pay-as-you-go in $5
increments, paid plans only. Failed scrapes with no result aren't charged; a 403
or 404 costs 1 credit.

---

## 4. Normalized price comparison

Firecrawl's credit value depends on plan, so its cash prices move:

| plan | $ per 1k credits | 1k searches (10 res) | 1k pages scraped |
|---|---|---|---|
| Hobby | $3.80 | $7.60 | $3.80 |
| Standard | $0.99 | $1.98 | $0.99 |
| Growth | $0.80 | $1.60 | $0.80 |
| Scale | $0.75 | $1.50 | $0.75 |

**Cheap search, per 1k requests**

| vendor | price |
|---|---|
| Parallel `turbo`/`fast` | **$1.00** |
| Firecrawl (Growth/Scale) | $1.50–$1.60 |
| Firecrawl (Standard) | $1.98 |
| Exa `lite` | $4.00 |
| Parallel `basic`/`advanced` | $5.00 |
| Exa `auto` | $7.00 |

**Page extraction, per 1k pages** — all three converge: Exa `/contents` $1.00
(per content type), Parallel Extract $1.00, Firecrawl $0.75–$0.99 on Growth/Scale.

**Deep research, per 1k runs**

| vendor / tier | price |
|---|---|
| Exa `deep` search | $12 |
| Exa agent `low` | $25 |
| Parallel Task `core` | $25 |
| Parallel Responses `medium` | $50 |
| Exa agent `medium` | $100 |
| Parallel Task `pro` | $100 |
| Parallel Task `ultra` | $300 |
| Exa agent `high` | $500 |
| Firecrawl Agent | dynamic (5 free/day) |

Exa's `deep` search at $12/1k is the cheapest synthesized-research call of the
three by a wide margin. Parallel's equivalent depth costs 2–25× more but returns
per-field citations and confidence.

---

## 5. Suggested benchmark design

1. **Stratify by `tool`.** Score the 74 `web_search`/`scrape` rows separately
   from the 426 Alexandria rows. Reporting one blended number will just restate
   that Alexandria exists.
2. **Match surfaces, don't match names.** For the Alexandria rows, call Exa's
   `agent_run` with `dataSources` and Parallel's `search_vertical` + Shopping —
   not plain search on either.
3. **Force fresh fetches.** Coupon validity is the whole task. Exa: `maxAgeHours: 0`.
   Parallel: `fetch_policy.max_age_seconds`. Cached hits will look like wins and
   be wrong.
4. **Log cost per query from the response, not from the price sheet.** All three
   report it: Exa `costDollars`, Parallel `usage[]` / `_meta["parallel/usage"]`,
   Firecrawl `firecrawl_credit_usage`.
5. **Accept the 28 non-English rows will skew.** Parallel `turbo` is en+ja only;
   use `fast` or above for those, or drop them from the headline number and
   report them as a separate language-coverage finding.
6. **Pre-flight provider terms** on Firecrawl, and get trial credit confirmation
   from Parallel, before spending.

---

## 6. Open items

| item | status |
|---|---|
| Parallel free tier / signup credits | **not documented anywhere I looked** — ask their support |
| Parallel task status endpoint path | unconfirmed; likely `GET /v1/tasks/runs/{run_id}` |
| Parallel `find_verticals` / `search_vertical` args | listed in MCP tool set, args undocumented |
| Exa `?exaApiKey=` query-param auth | **does not appear in the docs** — use the `x-api-key` header |
| Exa remote MCP config with a `headers` block | docs say to add the header but show no JSON example |
| Firecrawl keyless rate limits | page says only "rate limited"; numbers on the rate-limits page |
| Firecrawl per-tool MCP schemas | not published; delivered to the client on connect |
| Firecrawl Extract credit cost | unlisted; tool is deprecated |

---

## 7. Key verification (2026-11-28)

Keys live in `.env` (mode 600) as `FIRECRAWL_API_KEY`, `EXA_API_KEY`,
`PARALLEL_API_KEY`.

| vendor | REST check | MCP check (keyed) |
|---|---|---|
| Firecrawl | `GET /v2/team/credit-usage` → 200 (free) | 38 tools, server `firecrawl-fastmcp 3.42.0` |
| Exa | `POST /search` lite → 200, cost $0.004 | 3 tools incl. `agent_run` (keyed-only), server `exa-search-server 3.6.0` |
| Parallel | `POST /v1/search` fast → 200 | 7 tools incl. `web_research` (keyed-only) |

Things that bite when you script against these:

- **Exa's MCP endpoint sits behind Cloudflare and rejects the default Python
  `urllib` user agent** (403, error 1010). Send any explicit `User-Agent`. Their
  REST API accepted curl's default user agent without trouble.
- **python.org builds of Python on macOS ship without a CA bundle** (SSL
  `CERTIFICATE_VERIFY_FAILED`). Use
  `ssl.create_default_context(cafile="/etc/ssl/cert.pem")`, or run
  `Install Certificates.command`. Don't turn off verification.
- Exa's keyed default tool list does not include `web_search_advanced_exa`. Add
  it with `?tools=` if you want domain and date filters over MCP.
- Firecrawl's live tool list includes tools the docs page doesn't mention:
  `firecrawl_usage_dashboard`, `firecrawl_recommended_providers`,
  `firecrawl_provider_directory`, `firecrawl_agent_activity`, and the monitor
  tools `_get`, `_checks`, `_check`.
- The Firecrawl account shows `planCredits: 5000` but `remainingCredits:
  86,136,458`. For this trial its budget is effectively unlimited, so Exa's $10
  per month and Parallel's undocumented allowance are the limits to plan around.
