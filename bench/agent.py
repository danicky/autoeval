"""Agent arms: Claude alone, and Claude with web search or one vendor's MCP server.

Requires the Anthropic SDK (`.venv/bin/python`). Each arm gets the same model, system
prompt, and query; only the tools differ. Vendor MCP servers are reached through
Anthropic's MCP connector, so Anthropic's servers make the MCP calls.
"""
import json
import random
import re
import time

import anthropic

import runlog
import vendors

ARMS = ("claude", "claude+websearch", "claude+firecrawl", "claude+exa", "claude+parallel")
DEFAULT_ARMS = ("claude", "claude+firecrawl", "claude+exa", "claude+parallel")

# Every vendor's MCP connection gets the same neutral label, so arms differ only in their
# tools. (A label of "parallel" coincided with Sonnet 5.5 inventing `parallel_fetch_placeholder`.)
MCP_LABEL = "webdata"

# Read-only retrieval tools per vendor. Delegated-research tools (a vendor's own agent)
# are opt-in via --allow-research-tools. Tools with side effects (monitors, skills,
# crawl jobs, browser sessions, feedback) are never enabled.
MCP = {
    "firecrawl": {
        "url": "https://mcp.firecrawl.dev/v2/mcp", "key": "FIRECRAWL_API_KEY",
        "tools": ["firecrawl_search", "firecrawl_scrape", "firecrawl_map",
                  "alexandria_library_search", "alexandria_library_read",
                  "firecrawl_provider_directory", "firecrawl_recommended_providers"],
        "research_tools": ["firecrawl_agent", "firecrawl_agent_status"],
    },
    "exa": {
        "url": "https://mcp.exa.ai/mcp?tools=web_search_exa,web_fetch_exa,web_search_advanced_exa,agent_run",
        "key": "EXA_API_KEY",
        "tools": ["web_search_exa", "web_fetch_exa", "web_search_advanced_exa"],
        "research_tools": ["agent_run"],
    },
    "parallel": {
        "url": "https://mcp.parallel.ai/mcp", "key": "PARALLEL_API_KEY",
        "tools": ["web_search", "web_fetch", "find_verticals", "search_vertical"],
        "research_tools": ["web_research"],
    },
}

# USD per million tokens: (input, output, cache read). Cache writes assumed 1.25x input.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00, 0.20),
    "claude-sonnet-5-5": (2.00, 10.00, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.01),  # prompts <=100K tokens; above that $0.50/$2.50
    "claude-opus-5": (5.00, 25.00, 0.50),
    "claude-sonnet-5": (2.00, 10.00, 0.20),
}
FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5"}  # server-side refusal fallbacks
WEB_SEARCH_USD = 0.01  # Anthropic web search, assumed $10 / 1k searches; web fetch: tokens only

# List-price estimates per vendor tool call, used when the tool result carries no cost.
# Firecrawl values are credits; None means unpriced (counted, not estimated).
FC_CREDITS = {"firecrawl_search": 2, "firecrawl_scrape": 1, "firecrawl_map": 1,
              "alexandria_library_search": 0, "firecrawl_provider_directory": 0,
              "firecrawl_recommended_providers": 0, "alexandria_library_read": None,
              "firecrawl_agent": None, "firecrawl_agent_status": 0}
EXA_USD = {"web_search_exa": 0.007, "web_search_advanced_exa": 0.007, "web_fetch_exa": 0.001,
           "agent_run": None}
PAR_USD = {"web_search": 0.001, "web_fetch": 0.001, "find_verticals": 0.0, "search_vertical": None,
           "web_research": None}

SYSTEM = (
    "Today is {today}. You are helping a shopper with a Black Friday request. "
    "Answer as accurately as you can: name specific stores, prices, discount codes and "
    "conditions where you can, and give the source URL for each one. If you cannot confirm "
    "that a deal or code is currently valid, say so plainly instead of guessing."
)


class AgentConfig:
    def __init__(self, env, **kw):
        self.anthropic_key = env.get("ANTHROPIC_API_KEY")
        self.keys = {v: env.get(spec["key"]) for v, spec in MCP.items()}
        self.model = kw.get("model", "claude-sonnet-5-5")
        self.effort = kw.get("effort", "high")
        self.max_tokens = kw.get("max_tokens", 16000)
        self.max_continuations = kw.get("max_continuations", 3)
        self.allow_research_tools = kw.get("allow_research_tools", False)
        self.web_max_uses = kw.get("web_max_uses", 15)
        self.cache = kw.get("cache", True)
        self.thinking_display = kw.get("thinking_display", "summarized")
        self.web_tool_version = kw.get("web_tool_version", "20260318")
        self.response_inclusion = kw.get("response_inclusion", "full")
        self.max_attempts = kw.get("max_attempts", 6)
        self.log = None             # runlog.RunLog, set by the runner
        self.tool_snapshots = {}    # vendor -> snapshot summary, set by the runner
        self.fc_usd_per_credit = kw.get("fc_usd_per_credit", 0.00099)
        self.today = kw.get("today") or time.strftime("%Y-%m-%d")
        self.system_suffix = kw.get("system_suffix") or ""
        self.system = SYSTEM.format(today=self.today) + (("\n\n" + self.system_suffix) if self.system_suffix else "")

    def missing_keys(self, arm):
        out = [] if self.anthropic_key else ["ANTHROPIC_API_KEY"]
        v = vendor_of(arm)
        if v in MCP and not self.keys[v]:
            out.append(MCP[v]["key"])
        return out


_client = None


def client(acfg):
    global _client
    if _client is None:
        # Retries are done by the harness (not the SDK) so every attempt is logged.
        _client = anthropic.Anthropic(api_key=acfg.anthropic_key, max_retries=0, timeout=600)
    return _client


def vendor_of(arm):
    return arm.split("+", 1)[1] if "+" in arm else None


def build_request(acfg, arm):
    kw = {"model": acfg.model, "max_tokens": acfg.max_tokens, "system": acfg.system,
          "output_config": {"effort": acfg.effort},
          # Adaptive is the default on Sonnet 5.5; `display` only changes what is returned
          # (reasoning summaries + progress notes), not behaviour or billing.
          "thinking": {"type": "adaptive", "display": acfg.thinking_display}}
    if acfg.cache:
        # Explicit breakpoint at the end of the static prefix (tools + system), shared by every
        # query in an arm, plus automatic caching for the growing conversation / tool loop.
        kw["system"] = [{"type": "text", "text": acfg.system, "cache_control": {"type": "ephemeral"}}]
        kw["cache_control"] = {"type": "ephemeral"}
    betas, tools, servers = [], [], []
    v = vendor_of(arm)
    if v == "websearch":
        ver = acfg.web_tool_version
        ws = {"type": f"web_search_{ver}", "name": "web_search", "max_uses": acfg.web_max_uses}
        wf = {"type": f"web_fetch_{ver}", "name": "web_fetch", "max_uses": acfg.web_max_uses}
        if ver >= "20260318":  # return searches/fetches made inside code execution too
            ws["response_inclusion"] = wf["response_inclusion"] = acfg.response_inclusion
        tools += [ws, wf]
    elif v:
        spec = MCP[v]
        enabled = spec["tools"] + (spec["research_tools"] if acfg.allow_research_tools else [])
        servers.append({"type": "url", "url": spec["url"], "name": MCP_LABEL,
                        "authorization_token": acfg.keys[v]})
        tools.append({"type": "mcp_toolset", "mcp_server_name": MCP_LABEL,
                      "default_config": {"enabled": False},
                      "configs": {t: {"enabled": True} for t in enabled}})
        betas.append("mcp-client-2025-11-20")
    if acfg.model in FALLBACK_MODELS:
        betas.append("server-side-fallback-2026-07-01")
        kw["fallbacks"] = "default"
    if tools:
        kw["tools"] = tools
    if servers:
        kw["mcp_servers"] = servers
    if betas:
        kw["betas"] = betas
    return kw


def settings_for(acfg, arm):
    v = vendor_of(arm)
    s = {"model": acfg.model, "effort": acfg.effort, "max_continuations": acfg.max_continuations,
         "cache": acfg.cache, "thinking": {"type": "adaptive", "display": acfg.thinking_display},
         "mcp_label": MCP_LABEL if vendor_of(arm) in MCP else None}
    if vendor_of(arm) == "websearch":
        s["web_tool_version"] = acfg.web_tool_version
        s["response_inclusion"] = acfg.response_inclusion
    if v == "websearch":
        s["tools"] = ["web_search", "web_fetch"]
    elif v:
        s["tools"] = MCP[v]["tools"] + (MCP[v]["research_tools"] if acfg.allow_research_tools else [])
    else:
        s["tools"] = []
    return s


URL_RE = re.compile(r"https?://[^\s<>\"'`\)\]\}]+")
ID_KEY_RE = re.compile(r"(?:^id|_id|Id|ID)$")
TEXT_ID_RE = re.compile(r"(?im)^\W*((?:request|search|extract|conversation)[ _-]?id)\W*[:=]\s*([\w.-]+)")
RETRYABLE_STATUS = {408, 409, 429, 500, 502, 503, 504, 529}
# A vendor tool result saying the vendor account is out of credits. Such a query is not scored
# (marked failed, retried on resume) and the runner stops that arm.
OUT_OF_CREDITS_RE = re.compile(
    r"(?i)payment required|insufficient (?:credits?|balance|funds)|out of credits|credits? (?:exhausted|depleted)"
    r"|no (?:remaining )?credits|credit limit (?:reached|exceeded)|quota exceeded|exceeded your (?:quota|credits)"
    r"|add (?:more )?credits|top up your")


class _Fatal(Exception):
    def __init__(self, msg, status=None):
        super().__init__(msg)
        self.status = status


def _urls(text):
    out = []
    for u in URL_RE.findall(text or ""):
        u = u.rstrip(".,;:!?*")
        if u not in out:
            out.append(u)
    return out


def _token_cost(model, u):
    p = PRICES.get(model)
    if not p:
        return None
    inp, out, cread = p
    if model == "claude-haiku-5-5" and (u["input"] + u["cache_read"] + u["cache_write"]) > 100_000:
        inp, out, cread = 0.50, 2.50, 0.05
    return (u["input"] * inp + u["output"] * out + u["cache_read"] * cread
            + u["cache_write"] * inp * 1.25) / 1e6


def _result_text(d):
    """Text of a tool result block (dumped dict)."""
    c = d.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("text"))
    return json.dumps(c, ensure_ascii=False) if c is not None else ""


def _result_is_error(d):
    if d.get("is_error"):
        return True
    c = d.get("content")
    return isinstance(c, dict) and ("error_code" in c or str(c.get("type", "")).endswith("error"))


def _vendor_ids(text):
    """IDs and credit counts a vendor put in its tool result (JSON top level, or text lines)."""
    out = {}
    try:
        d = json.loads(text)
    except (ValueError, TypeError):
        d = None
    if isinstance(d, dict):
        for k, val in d.items():
            if (ID_KEY_RE.search(k) or k in ("creditsUsed", "usage")) and not isinstance(val, dict):
                out[k] = val if not isinstance(val, str) else val[:200]
    else:
        for k, val in TEXT_ID_RE.findall(text or "")[:5]:
            out[k] = val
    return out


def _structured(name, inp):
    """Fields worth grouping by later: Alexandria provider/capability, Parallel verticals."""
    if not isinstance(inp, dict):
        return {}
    if name == "alexandria_library_read":
        return {"alexandria": [{"provider": c.get("provider"), "capability": c.get("capability"),
                                "options": c.get("options")}
                               for c in (inp.get("calls") or []) if isinstance(c, dict)]}
    if name == "alexandria_library_search":
        return {"alexandria_search": inp.get("command") or inp}
    if name == "search_vertical":
        return {"parallel_vertical": {"id": inp.get("id"), "arguments": inp.get("arguments")}}
    if name == "find_verticals":
        return {"parallel_vertical_query": inp.get("objective")}
    return {}


def _call(acfg, c, kw, messages, ctx, step):
    """One Messages API request, streamed, with harness-level retries. Every attempt is logged."""
    log = acfg.log
    req = runlog.redact({k: v for k, v in kw.items()})
    msgs_sha = runlog.sha256_json(messages)
    for attempt in range(1, acfg.max_attempts + 1):
        started, t = runlog.now_iso(), time.monotonic()
        times, first_event = {}, None
        try:
            with c.beta.messages.stream(messages=messages, **kw) as s:
                for ev in s:
                    et = getattr(ev, "type", None)
                    if first_event is None:
                        first_event = round(time.monotonic() - t, 3)
                    if et == "content_block_start":
                        times[ev.index] = {"type": ev.content_block.type,
                                           "start_s": round(time.monotonic() - t, 3)}
                    elif et == "content_block_stop":
                        times.setdefault(ev.index, {})["stop_s"] = round(time.monotonic() - t, 3)
                m = s.get_final_message()
        except (anthropic.APIStatusError, anthropic.APIConnectionError) as e:
            status = getattr(e, "status_code", None)
            msg = str(getattr(e, "message", e))[:500]
            retryable = status is None or status in RETRYABLE_STATUS
            if log:
                log.api_call(**ctx, step=step, attempt=attempt, started_at=started,
                             duration_s=round(time.monotonic() - t, 3),
                             request={**req, "n_messages": len(messages), "messages_sha256": msgs_sha},
                             error={"type": type(e).__name__, "status": status, "message": msg,
                                    "partial_blocks": len(times)})
            if retryable and attempt < acfg.max_attempts:
                ra = None
                resp = getattr(e, "response", None)
                if resp is not None:
                    ra = resp.headers.get("retry-after")
                wait = float(ra) if ra and ra.replace(".", "", 1).isdigit() else min(60, 2 ** attempt)
                wait += random.random()
                if log:
                    log.event("api_retry", **ctx, step=step, attempt=attempt, status=status,
                              wait_s=round(wait, 1), partial_blocks=len(times),
                              note="a partial stream may already have triggered tool calls" if times else None)
                time.sleep(wait)
                continue
            raise _Fatal(f"{type(e).__name__} {status}: {msg}", status)
        duration = round(time.monotonic() - t, 3)
        meta = {"id": m.id, "request_id": getattr(m, "_request_id", None), "model": m.model,
                "stop_reason": m.stop_reason, "started_at": started, "duration_s": duration,
                "first_event_s": first_event, "attempts": attempt,
                "usage": m.usage.model_dump(mode="json"),
                "block_times": [{"index": i, **times[i]} for i in sorted(times)]}
        if log:
            log.api_call(**ctx, step=step, attempt=attempt, started_at=started, duration_s=duration,
                         request={**req, "n_messages": len(messages), "messages_sha256": msgs_sha},
                         response={k: meta[k] for k in ("id", "request_id", "model", "stop_reason",
                                                         "first_event_s", "usage")}
                         | {"n_blocks": len(m.content)})
        return m, times, meta
    raise _Fatal("retries exhausted")


def run_agent(acfg, arm, row, repeat=0):
    log = acfg.log
    v = vendor_of(arm)
    rec = vendors.base_record(arm, "agent", row, settings_for(acfg, arm))
    rec["repeat"] = repeat
    kw = build_request(acfg, arm)
    c = client(acfg)
    ctx = {"arm": arm, "id": row["id"], "repeat": repeat}
    started_at, t0 = runlog.now_iso(), time.monotonic()
    if log:
        log.event("query_start", **ctx)

    # `turns` is the conversation as it happened, each turn labelled with its author:
    # corpus (the query), claude (model + server-side tool blocks), harness (anything we injected).
    turns = [{"role": "user", "author": "corpus", "content": [{"type": "text", "text": row["query"]}]}]
    messages = [{"role": "user", "content": row["query"]}]
    responses = []   # (message, block_times, response_meta)
    invented, interventions = [], []
    error = None
    try:
        for step in range(acfg.max_continuations + 1):
            m, times, meta = _call(acfg, c, kw, messages, ctx, step)
            responses.append((m, times, meta))
            blocks = list(m.content)
            dumped = [b.model_dump(mode="json") for b in blocks]
            if messages[-1]["role"] == "assistant":  # resuming a paused turn: same assistant turn
                messages[-1] = {"role": "assistant", "content": list(messages[-1]["content"]) + blocks}
                turns[-1]["content"] += dumped
                turns[-1]["responses"].append(len(responses) - 1)
            else:
                messages.append({"role": "assistant", "content": blocks})
                turns.append({"role": "assistant", "author": "claude", "responses": [len(responses) - 1],
                              "content": dumped})
            if m.stop_reason == "pause_turn":
                interventions.append({"step": step, "kind": "resume_paused_turn"})
                if log:
                    log.event("resume_paused_turn", **ctx, step=step)
                continue
            # Every real tool here runs server-side, so a client `tool_use` block names a tool
            # that does not exist. Answer it the way a chat client would and let the model go on.
            client_uses = [b for b in blocks if b.type == "tool_use"]
            if m.stop_reason == "tool_use" and not client_uses:
                # Stopped for tool use, but every tool runs server-side and nothing awaits us:
                # resume it like a paused turn (seen with built-in web search + code execution).
                interventions.append({"step": step, "kind": "resume_tool_use_stop"})
                if log:
                    log.event("resume_tool_use_stop", **ctx, step=step)
                continue
            if m.stop_reason == "tool_use" and client_uses:
                names = [b.name for b in client_uses]
                invented += names
                reply = [{"type": "tool_result", "tool_use_id": b.id, "is_error": True,
                          "content": f"Tool '{b.name}' does not exist. Use only the tools you were given."}
                         for b in client_uses]
                messages.append({"role": "user", "content": reply})
                turns.append({"role": "user", "author": "harness", "reason": "nonexistent_tool", "content": reply})
                interventions.append({"step": step, "kind": "nonexistent_tool_reply", "tools": names})
                if log:
                    log.event("harness_reply_nonexistent_tool", **ctx, step=step, tools=names, reply=reply)
                continue
            break
    except _Fatal as e:
        error = str(e)
        rec["http_status"] = e.status
    rec["latency_ms"] = round((time.monotonic() - t0) * 1000)
    rec["attempts"] = sum(r[2]["attempts"] for r in responses)
    if responses:
        rec["http_status"] = rec["http_status"] or 200

    # ---- tool calls, thinking, answer ----
    calls, by_id = [], {}
    fallback = False
    thinking = {"blocks": 0, "summary_chars": 0}
    flat = []  # (response_index, block_index, dumped block) in order, Claude's content only
    for ri, (m, times, _) in enumerate(responses):
        for bi, b in enumerate(m.content):
            d = b.model_dump(mode="json")
            flat.append((ri, bi, d))
            t = d.get("type", "")
            tt = times.get(bi, {})
            if t in ("mcp_tool_use", "server_tool_use"):
                call = {"id": d.get("id"), "name": d.get("name"), "kind": t, "server": d.get("server_name"),
                        "caller": d.get("caller"), "input": d.get("input"), "response_index": ri,
                        "use_start_s": tt.get("start_s"), "use_stop_s": tt.get("stop_s"),
                        "result_type": None, "is_error": None, "result_chars": None, "latency_s": None,
                        "vendor_ids": {}}
                call.update(_structured(d.get("name"), d.get("input")))
                calls.append(call)
                by_id[call["id"]] = call
            elif t.endswith("_tool_result"):
                call = by_id.get(d.get("tool_use_id"))
                if call is None:
                    continue
                txt = _result_text(d)
                call["result_type"] = t
                call["is_error"] = _result_is_error(d)
                call["result_chars"] = len(json.dumps(d.get("content"), ensure_ascii=False))
                # Nested calls (made inside code execution) are streamed only after the code finishes,
                # so their own latency is not observable; it is inside the code_execution call's.
                if (not call["caller"] and call["response_index"] == ri and call["use_stop_s"] is not None
                        and tt.get("start_s") is not None):
                    call["latency_s"] = round(tt["start_s"] - call["use_stop_s"], 3)
                if t == "mcp_tool_result":
                    if call["is_error"] and OUT_OF_CREDITS_RE.search(txt or ""):
                        call["out_of_credits"] = True
                    call["vendor_ids"] = _vendor_ids(txt)
                    cr = call["vendor_ids"].get("creditsUsed")
                    if isinstance(cr, (int, float)):
                        call["credits_reported"] = cr
            elif t == "thinking":
                thinking["blocks"] += 1
                thinking["summary_chars"] += len(d.get("thinking") or "")
            elif t == "fallback":
                fallback = True

    def is_toolish(d):
        t = d.get("type", "")
        return t == "tool_use" or t.endswith("_tool_use") or t.endswith("_tool_result")
    last_tool = max((k for k, (_, _, d) in enumerate(flat) if is_toolish(d)), default=-1)
    texts = [(k, d) for k, (_, _, d) in enumerate(flat) if d.get("type") == "text"]
    answer_blocks = [d for k, d in texts if k > last_tool] or [d for _, d in texts]
    interim = [d.get("text") for k, d in texts if d not in answer_blocks]
    answer = "\n".join(d.get("text") or "" for d in answer_blocks).strip()
    cites = []
    for d in answer_blocks:
        for ci in d.get("citations") or []:
            u = ci.get("url")
            if u is None or all(x.get("url") != u for x in cites):
                cites.append({"url": u, "title": ci.get("title") or ci.get("document_title"),
                              "cited_text": ci.get("cited_text"), "type": ci.get("type"),
                              "source": "api_citation"})
    for u in _urls(answer):
        if all(x.get("url") != u for x in cites):
            cites.append({"url": u, "title": None, "cited_text": None, "type": None, "source": "url_in_text"})
    rec["answer"] = answer or None
    rec["citations"] = cites

    # ---- usage and cost ----
    tok = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "thinking": 0}
    claude_usd, web_searches, web_fetches, iterations = 0.0, 0, 0, []
    for m, _, _ in responses:
        u = m.usage
        for it in getattr(u, "iterations", None) or []:
            iterations.append({"type": it.type, "input": it.input_tokens or 0, "output": it.output_tokens or 0,
                               "cache_read": it.cache_read_input_tokens or 0,
                               "cache_write": it.cache_creation_input_tokens or 0})
        one = {"input": u.input_tokens or 0, "output": u.output_tokens or 0,
               "cache_read": getattr(u, "cache_read_input_tokens", 0) or 0,
               "cache_write": getattr(u, "cache_creation_input_tokens", 0) or 0}
        for k in one:
            tok[k] += one[k]
        otd = getattr(u, "output_tokens_details", None)
        tok["thinking"] += (getattr(otd, "thinking_tokens", 0) or 0) if otd is not None else 0
        cost = _token_cost(m.model, one)
        claude_usd += cost if cost is not None else 0.0
        stu = getattr(u, "server_tool_use", None)
        if stu is not None:
            web_searches += getattr(stu, "web_search_requests", 0) or 0
            web_fetches += getattr(stu, "web_fetch_requests", 0) or 0
    if v == "websearch":
        vendor_usd, unpriced = web_searches * WEB_SEARCH_USD, 0
    elif v:
        vendor_usd, unpriced = _vendor_cost(acfg, v, calls)
    else:
        vendor_usd, unpriced = 0.0, 0
    lat = sorted(x["latency_s"] for x in calls if x["latency_s"] is not None)
    snap = acfg.tool_snapshots.get(v) if v in MCP else None

    final = responses[-1][0] if responses else None
    rec["meta"].update({
        "stop_reason": final.stop_reason if final else None,
        "models_served": sorted({m.model for m, _, _ in responses}), "fallback": fallback,
        "requests": len(responses), "tool_calls": [_light(x) for x in calls],
        "tool_counts": dict(sorted(_count(x["name"] for x in calls).items())),
        "tool_errors": sum(1 for x in calls if x["is_error"]),
        "nested_calls": sum(1 for x in calls if x.get("caller")),
        "tool_latency_median_s": lat[len(lat) // 2] if lat else None,
        "invented_tools": invented, "harness_interventions": interventions,
        "web_searches": web_searches, "web_fetches": web_fetches,
        "tokens": tok, "iterations": iterations, "thinking": thinking,
        "claude_usd": round(claude_usd, 6), "vendor_usd_est": round(vendor_usd, 6),
        "vendor_unpriced_calls": unpriced, "tool_snapshot_sha256": (snap or {}).get("sha256"),
        "interim_text": interim,
    })
    rec["cost_usd"] = round(claude_usd + vendor_usd, 6) if responses else None
    rec["cost_basis"] = "computed-tokens+est-tools" if v else "computed-tokens"
    rec["raw"] = None

    out_of_credits = any(x.get("out_of_credits") for x in calls)
    rec["meta"]["vendor_out_of_credits"] = out_of_credits
    if error:
        rec["error"] = error
    elif out_of_credits:
        rec["error"] = f"vendor out of credits ({v}); not scored, retry after topping up"
        if log:
            log.event("vendor_out_of_credits", **ctx, vendor=v)
    elif final.stop_reason == "refusal":
        sd = getattr(final, "stop_details", None)
        rec["error"] = f"refusal: {getattr(sd, 'category', None)}"
    elif final.stop_reason in ("pause_turn", "tool_use"):
        rec["error"] = (f"unfinished after {len(responses)} requests "
                        f"(stop_reason={final.stop_reason}, invented tools={invented})")
    else:
        rec["meta"]["truncated"] = final.stop_reason == "max_tokens"
        rec["ok"] = bool(answer)
        if not rec["ok"]:
            rec["error"] = f"no answer text (stop_reason={final.stop_reason})"

    if log:
        rec["meta"]["trajectory"] = log.write_trajectory(arm, row["id"], repeat, {
            "run": log.run, "arm": arm, "id": row["id"], "repeat": repeat, "row": row,
            "settings": rec["settings"], "request_template": kw, "tool_snapshot": snap,
            "started_at": started_at, "ended_at": runlog.now_iso(), "latency_s": rec["latency_ms"] / 1000,
            "ok": rec["ok"], "error": rec["error"],
            "turns": turns,
            "responses": [meta for _, _, meta in responses],
            "tool_calls": calls,
            "final_answer": {"text": answer, "citations": cites, "interim_text": interim},
            "usage_total": tok, "cost": {"claude_usd": rec["meta"]["claude_usd"],
                                         "vendor_usd_est": rec["meta"]["vendor_usd_est"],
                                         "vendor_unpriced_calls": unpriced},
            "harness_interventions": interventions,
        })
        log.event("query_end", **ctx, ok=rec["ok"], error=rec["error"], cost_usd=rec["cost_usd"],
                  latency_s=rec["latency_ms"] / 1000, requests=len(responses))
    return rec


def _vendor_cost(acfg, v, calls):
    """Estimated USD for the vendor's own charges. Returns (usd, unpriced_calls).
    Nested calls are counted like direct ones; Firecrawl uses reported credits when present."""
    usd, unpriced = 0.0, 0
    for c in calls:
        name, inp = c["name"], c.get("input") if isinstance(c.get("input"), dict) else {}
        if v == "firecrawl":
            credits = c.get("credits_reported")
            if credits is None:
                credits = FC_CREDITS.get(name)
            if credits is None:
                unpriced += 1
            else:
                usd += credits * acfg.fc_usd_per_credit
            continue
        table = EXA_USD if v == "exa" else PAR_USD
        price = table.get(name)
        if price is None:
            unpriced += 1
            continue
        n = max(1, len(inp.get("urls") or [])) if name in ("web_fetch_exa", "web_fetch") else 1
        usd += price * n
    return usd, unpriced


def _light(call):
    """Tool call summary for the results JSONL: full structured fields, input trimmed."""
    out = dict(call)
    s = json.dumps(call.get("input"), ensure_ascii=False)
    if len(s) > 500:
        out["input"] = s[:500] + "…"
    return out


def _count(names):
    out = {}
    for n in names:
        out[n] = out.get(n, 0) + 1
    return out


# Measured per-query cost (Claude tokens + estimated vendor charges) from 3-query smoke tests
# on 2026-11-28: (typical, worst case). Keyed by (model, effort, cache).
MEASURED = {
    ("claude-sonnet-5-5", "high", True): {
        "claude": (0.011, 0.20), "claude+websearch": (0.17, 1.50), "claude+firecrawl": (0.19, 1.00),
        "claude+exa": (0.10, 1.00), "claude+parallel": (0.10, 1.00)},
    ("claude-sonnet-5-5", "high", False): {
        "claude": (0.011, 0.20), "claude+websearch": (0.45, 1.50), "claude+firecrawl": (0.40, 1.00),
        "claude+exa": (0.14, 1.00), "claude+parallel": (0.10, 1.00)},
    ("claude-opus-5-5", "medium", False): {
        "claude": (0.025, 0.35), "claude+websearch": (1.02, 3.00), "claude+firecrawl": (0.46, 2.00),
        "claude+exa": (0.31, 2.00), "claude+parallel": (0.25, 2.00)},
}


def estimate(acfg, arm):
    """(typical, worst_case) USD per query; the worst case is what the budget guard reserves.
    Unmeasured configurations are scaled from Sonnet 5.5 / high / cached by input price."""
    key = (acfg.model, acfg.effort, acfg.cache)
    if key in MEASURED:
        return MEASURED[key][arm]
    scale = PRICES.get(acfg.model, PRICES["claude-sonnet-5-5"])[0] / 2.0
    typ, worst = MEASURED[("claude-sonnet-5-5", "high", True)][arm]
    return typ * scale, worst * scale


def adapter(arm):
    return lambda acfg, row, repeat=0: run_agent(acfg, arm, row, repeat)
