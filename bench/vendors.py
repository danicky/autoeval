"""Vendor adapters for the Firecrawl / Exa / Parallel benchmark.

Every adapter takes (cfg, row) and returns one normalized record (a dict), never
raises for API-level failures. Stdlib only.
"""
import json
import math
import random
import ssl
import time
import urllib.error
import urllib.request

# python.org builds of Python on macOS ship without a CA bundle; use the system one.
CTX = ssl.create_default_context(cafile="/etc/ssl/cert.pem")
# Exa's MCP edge (Cloudflare) rejects Python's default UA; send an explicit one everywhere.
UA = "vendor-bench/0.1"
RETRY_STATUS = {429, 500, 502, 503, 504}

FC = "https://api.firecrawl.dev"
EXA = "https://api.exa.ai"
PAR = "https://api.parallel.ai"

# List prices (USD), 2026-11-28. Used only where a vendor does not report cost itself.
EXA_SEARCH_PRICE = {"lite": 0.004, "instant": 0.004, "auto": 0.007, "fast": 0.007,
                    "deep-lite": 0.012, "deep": 0.012, "deep-reasoning": 0.015}
PAR_SEARCH_PRICE = {"turbo": 0.001, "fast": 0.001, "basic": 0.005, "advanced": 0.005}
PAR_RESPONSES_PRICE = {"low": 0.01, "medium": 0.05, "high": 0.25}
EXA_ANSWER_PRICE = 0.005  # documented for /answer; other models may cost more (cost is reported anyway)


class Config:
    def __init__(self, env, **kw):
        self.fc_key = env.get("FIRECRAWL_API_KEY")
        self.exa_key = env.get("EXA_API_KEY")
        self.par_key = env.get("PARALLEL_API_KEY")
        self.n_results = kw.get("n_results", 10)
        self.exa_search_type = kw.get("exa_search_type", "auto")
        self.parallel_search_mode = kw.get("parallel_search_mode", "advanced")
        self.max_age_hours = kw.get("max_age_hours")          # None = vendor default caching
        self.exa_answer_model = kw.get("exa_answer_model", "exa")
        self.parallel_effort = kw.get("parallel_effort", "low")
        self.fc_agent_max_credits = kw.get("fc_agent_max_credits", 500)
        self.fc_usd_per_credit = kw.get("fc_usd_per_credit", 0.00099)  # Standard plan: $99 / 100k
        self.agent_timeout_s = kw.get("agent_timeout_s", 600)
        self.poll_s = kw.get("poll_s", 5)


# ---------------------------------------------------------------- HTTP

def http(method, url, headers, body=None, timeout=90, tries=4):
    """JSON request with retry on 429/5xx/network errors. Returns a dict."""
    data = json.dumps(body).encode() if body is not None else None
    h = {"User-Agent": UA, "Accept": "application/json", **headers}
    if data is not None:
        h["Content-Type"] = "application/json"
    last = None
    for attempt in range(1, tries + 1):
        retry_after = None
        t0 = time.monotonic()
        try:
            req = urllib.request.Request(url, data=data, headers=h, method=method)
            with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
                text, status = r.read().decode("utf-8", "replace"), r.status
        except urllib.error.HTTPError as e:
            text, status = e.read().decode("utf-8", "replace"), e.code
            retry_after = e.headers.get("Retry-After")
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            text, status = f"{type(e).__name__}: {e}", None
        ms = (time.monotonic() - t0) * 1000
        try:
            payload = json.loads(text) if text else None
        except ValueError:
            payload = None
        last = {"status": status, "json": payload, "text": None if payload is not None else text,
                "ms": ms, "attempts": attempt}
        if status is not None and status not in RETRY_STATUS:
            return last
        if attempt < tries:
            wait = float(retry_after) if retry_after and retry_after.isdigit() else min(30, 2 ** attempt)
            time.sleep(wait + random.random())
    return last


# ---------------------------------------------------------------- records

def base_record(vendor, mode, row, settings):
    return {"vendor": vendor, "mode": mode, "id": row["id"], "query": row["query"],
            "stratum": row.get("tool"), "intent": row.get("intent"), "language": row.get("language"),
            "settings": settings, "ok": False, "http_status": None, "error": None,
            "latency_ms": None, "attempts": None, "cost_usd": None, "cost_basis": None,
            "results": [], "answer": None, "citations": [], "meta": {}, "raw": None,
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z")}


def apply_http(rec, r):
    rec["http_status"] = r["status"]
    rec["latency_ms"] = round(r["ms"])
    rec["attempts"] = r["attempts"]
    rec["raw"] = r["json"] if r["json"] is not None else r["text"]
    if r["status"] != 200:
        rec["error"] = f"HTTP {r['status']}: {str(rec['raw'])[:300]}"
        return False
    return True


def _join(parts, limit=600):
    s = " … ".join(p.strip() for p in parts if p and p.strip())
    return s[:limit] if s else None


# ---------------------------------------------------------------- search mode

def firecrawl_search(cfg, row):
    rec = base_record("firecrawl", "search", row, {"endpoint": "/v2/search", "sources": ["web"]})
    body = {"query": row["query"][:500], "limit": cfg.n_results, "sources": ["web"]}
    r = http("POST", FC + "/v2/search", {"Authorization": "Bearer " + cfg.fc_key}, body)
    if not apply_http(rec, r):
        return rec
    d = r["json"] or {}
    if d.get("success") is False:
        rec["error"] = f"success=false: {str(d)[:300]}"
        return rec
    web = (d.get("data") or {}).get("web") or []
    rec["results"] = [{"rank": i + 1, "url": x.get("url"), "title": x.get("title"),
                       "snippet": x.get("description"), "published": None} for i, x in enumerate(web)]
    credits = d.get("creditsUsed")
    basis = "reported-credits"
    if credits is None:
        credits, basis = 2 * max(1, math.ceil(len(web) / 10)), "computed-credits"
    rec["meta"]["credits"] = credits
    rec["cost_usd"] = round(credits * cfg.fc_usd_per_credit, 6)
    rec["cost_basis"] = basis
    rec["ok"] = True
    return rec


def exa_search(cfg, row):
    settings = {"endpoint": "/search", "type": cfg.exa_search_type, "contents": "highlights",
                "maxAgeHours": cfg.max_age_hours}
    rec = base_record("exa", "search", row, settings)
    body = {"query": row["query"], "type": cfg.exa_search_type, "numResults": cfg.n_results,
            "contents": {"highlights": True}}
    if cfg.max_age_hours is not None:
        body["contents"]["maxAgeHours"] = cfg.max_age_hours
    r = http("POST", EXA + "/search", {"x-api-key": cfg.exa_key}, body)
    if not apply_http(rec, r):
        return rec
    d = r["json"] or {}
    rec["results"] = [{"rank": i + 1, "url": x.get("url"), "title": x.get("title"),
                       "snippet": _join(x.get("highlights") or []) or (x.get("text") or "")[:600] or None,
                       "published": x.get("publishedDate")} for i, x in enumerate(d.get("results") or [])]
    cost = (d.get("costDollars") or {}).get("total")
    rec["cost_usd"], rec["cost_basis"] = (cost, "reported") if cost is not None else (
        EXA_SEARCH_PRICE.get(cfg.exa_search_type), "computed-pricing")
    rec["meta"]["searchTime_ms"] = d.get("searchTime")
    rec["ok"] = True
    return rec


def parallel_search(cfg, row):
    mode = cfg.parallel_search_mode
    settings = {"endpoint": "/v1/search", "mode": mode, "search_queries": "[raw query]",
                "max_age_hours": cfg.max_age_hours}
    rec = base_record("parallel", "search", row, settings)
    # search_queries is required. We pass the raw query unchanged so every vendor gets
    # identical input; an agent would normally rewrite it into 2-3 keyword queries.
    adv = {"max_results": cfg.n_results}
    if cfg.max_age_hours is not None:
        adv["fetch_policy"] = {"max_age_seconds": max(600, int(cfg.max_age_hours * 3600))}
    body = {"objective": row["query"], "search_queries": [row["query"]], "mode": mode,
            "advanced_settings": adv}
    r = http("POST", PAR + "/v1/search", {"x-api-key": cfg.par_key}, body)
    if not apply_http(rec, r):
        return rec
    d = r["json"] or {}
    res = d.get("results") or []
    rec["results"] = [{"rank": i + 1, "url": x.get("url"), "title": x.get("title"),
                       "snippet": _join(x.get("excerpts") or []), "published": x.get("publish_date")}
                      for i, x in enumerate(res)]
    price = PAR_SEARCH_PRICE.get(mode)
    rec["cost_usd"] = None if price is None else round(price + 0.001 * max(0, len(res) - 10), 6)
    rec["cost_basis"] = "computed-pricing"
    rec["meta"].update({"usage": d.get("usage"), "warnings": d.get("warnings"), "search_id": d.get("search_id")})
    rec["ok"] = True
    return rec


# ---------------------------------------------------------------- answer mode

FC_AGENT_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string", "description": "Direct answer to the request"},
        "sources": {"type": "array", "items": {"type": "object", "properties": {
            "url": {"type": "string"}, "title": {"type": "string"}}, "required": ["url"]}},
    },
    "required": ["answer", "sources"],
}


def firecrawl_agent(cfg, row):
    settings = {"endpoint": "/v2/agent", "exchange": True, "maxCredits": cfg.fc_agent_max_credits}
    rec = base_record("firecrawl", "answer", row, settings)
    auth = {"Authorization": "Bearer " + cfg.fc_key}
    t0 = time.monotonic()
    body = {"prompt": row["query"], "maxCredits": cfg.fc_agent_max_credits,
            "exchange": {"enabled": True}, "schema": FC_AGENT_SCHEMA}
    r = http("POST", FC + "/v2/agent", auth, body, tries=3)
    if not apply_http(rec, r):
        return rec
    job = (r["json"] or {}).get("id")
    rec["meta"]["job_id"] = job
    if not job:
        rec["error"] = f"no job id: {str(r['json'])[:300]}"
        return rec
    d = {}
    while True:
        time.sleep(cfg.poll_s)
        g = http("GET", f"{FC}/v2/agent/{job}", auth)
        if g["status"] != 200:
            apply_http(rec, g)
            rec["latency_ms"] = round((time.monotonic() - t0) * 1000)
            return rec
        d = g["json"] or {}
        if d.get("status") != "processing":
            break
        if time.monotonic() - t0 > cfg.agent_timeout_s:
            rec["error"] = f"timeout after {cfg.agent_timeout_s}s (job still processing)"
            rec["latency_ms"] = round((time.monotonic() - t0) * 1000)
            rec["raw"] = d
            return rec
    rec["latency_ms"] = round((time.monotonic() - t0) * 1000)
    rec["raw"] = d
    credits = d.get("creditsUsed")
    if credits is not None:
        rec["meta"]["credits"] = credits
        rec["cost_usd"], rec["cost_basis"] = round(credits * cfg.fc_usd_per_credit, 6), "reported-credits"
    ex = d.get("exchange") or {}
    alex = ex.get("creditsUsed") or 0
    # Firecrawl grants 5 free agent runs per day. On those, creditsUsed is 0 or missing,
    # or equals the Alexandria provider credits alone. agent_credits isolates the agent's own cost.
    agent_credits = None if credits is None else max(0, credits - alex)
    rec["meta"].update({"status": d.get("status"), "stopReason": d.get("stopReason"),
                        "alexandria_paid_calls": ex.get("paidCalls"),
                        "alexandria_credits": ex.get("creditsUsed"),
                        "agent_credits": agent_credits,
                        "free_run": credits is None or agent_credits == 0,
                        "skipped_providers": ex.get("skippedProviders")})
    if d.get("status") != "completed":
        rec["error"] = f"status={d.get('status')} stopReason={d.get('stopReason')} {str(d.get('message'))[:200]}"
        return rec
    data = d.get("data")
    if isinstance(data, dict):
        rec["answer"] = data.get("answer") or d.get("message")
        rec["citations"] = [{"url": s.get("url"), "title": s.get("title")}
                            for s in (data.get("sources") or []) if isinstance(s, dict) and s.get("url")]
    else:
        rec["answer"] = data if isinstance(data, str) else d.get("message")
    rec["ok"] = bool(rec["answer"])
    if not rec["ok"]:
        rec["error"] = "completed without an answer"
    return rec


def exa_answer(cfg, row):
    rec = base_record("exa", "answer", row, {"endpoint": "/answer", "model": cfg.exa_answer_model})
    body = {"query": row["query"], "model": cfg.exa_answer_model}
    r = http("POST", EXA + "/answer", {"x-api-key": cfg.exa_key}, body, timeout=180)
    if not apply_http(rec, r):
        return rec
    d = r["json"] or {}
    a = d.get("answer")
    rec["answer"] = a if isinstance(a, str) or a is None else json.dumps(a)
    rec["citations"] = [{"url": c.get("url"), "title": c.get("title"), "published": c.get("publishedDate")}
                        for c in (d.get("citations") or []) if c.get("url")]
    cost = (d.get("costDollars") or {}).get("total")
    rec["cost_usd"], rec["cost_basis"] = (cost, "reported") if cost is not None else (EXA_ANSWER_PRICE, "computed-pricing")
    rec["ok"] = bool(rec["answer"])
    if not rec["ok"]:
        rec["error"] = "empty answer"
    return rec


def parallel_responses(cfg, row):
    rec = base_record("parallel", "answer", row, {"endpoint": "/v1/responses", "effort": cfg.parallel_effort})
    body = {"model": "parallel", "input": row["query"], "reasoning": {"effort": cfg.parallel_effort}}
    r = http("POST", PAR + "/v1/responses", {"x-api-key": cfg.par_key}, body, timeout=240)
    if not apply_http(rec, r):
        return rec
    d = r["json"] or {}
    texts, cites, seen, searches = [], [], set(), 0
    for item in d.get("output") or []:
        if item.get("type") == "web_search_call":
            searches += 1
        for c in item.get("content") or []:
            if c.get("type") == "output_text":
                texts.append(c.get("text") or "")
                for a in c.get("annotations") or []:
                    u = a.get("url")
                    if a.get("type") == "url_citation" and u and u not in seen:
                        seen.add(u)
                        cites.append({"url": u, "title": a.get("title")})
    effort = d.get("effort_used") or cfg.parallel_effort
    rec["answer"] = "\n".join(t for t in texts if t) or None
    rec["citations"] = cites
    price = PAR_RESPONSES_PRICE.get(effort)
    rec["cost_usd"], rec["cost_basis"] = price, "computed-pricing"
    rec["meta"].update({"status": d.get("status"), "effort_used": effort, "web_search_calls": searches,
                        "response_id": d.get("id")})
    if d.get("status") != "completed" or d.get("error"):
        rec["error"] = f"status={d.get('status')} error={str(d.get('error'))[:200]}"
        return rec
    rec["ok"] = bool(rec["answer"])
    if not rec["ok"]:
        rec["error"] = "completed without output_text"
    return rec


# ---------------------------------------------------------------- registry

ADAPTERS = {
    ("search", "firecrawl"): firecrawl_search,
    ("search", "exa"): exa_search,
    ("search", "parallel"): parallel_search,
    ("answer", "firecrawl"): firecrawl_agent,
    ("answer", "exa"): exa_answer,
    ("answer", "parallel"): parallel_responses,
}


def estimate(cfg, mode, vendor):
    """(typical, worst_case) USD per call; worst case is what the budget guard reserves."""
    fc = cfg.fc_usd_per_credit
    if mode == "search":
        if vendor == "firecrawl":
            c = 2 * math.ceil(cfg.n_results / 10) * fc
            return c, c
        if vendor == "exa":
            c = EXA_SEARCH_PRICE.get(cfg.exa_search_type, 0.015) + 0.001 * max(0, cfg.n_results - 10)
            return c, c
        c = PAR_SEARCH_PRICE.get(cfg.parallel_search_mode, 0.005) + 0.001 * max(0, cfg.n_results - 10)
        return c, c
    if vendor == "firecrawl":
        # observed: ~105-160 credits per billed agent run (2026-11-28); 5 runs/day are free
        return min(150, cfg.fc_agent_max_credits) * fc, cfg.fc_agent_max_credits * fc
    if vendor == "exa":
        c = EXA_ANSWER_PRICE if cfg.exa_answer_model in ("exa", "exa-fast") else 0.05
        return c, c
    c = PAR_RESPONSES_PRICE.get(cfg.parallel_effort, 0.25)
    return c, c
