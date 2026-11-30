"""Run the query corpus through Firecrawl, Exa and Parallel (search/answer modes), or through
Claude alone and Claude + each vendor's MCP tools (agent mode).

Examples:
  python3 bench/run.py --mode search --sample 15 --dry-run
  python3 bench/run.py --mode answer --ids bf-001,bf-002 --vendors exa,parallel
  .venv/bin/python bench/run.py --mode agent --sample 100 --budget-per-vendor 40
  .venv/bin/python bench/run.py --mode agent --sample 20 --repeats 3

Summary records append to results/<run>.jsonl. Re-running the same command resumes it:
(arm, query, repeat) combinations that already succeeded are skipped, failed ones retried.
Agent mode also writes the full trajectory log under results/<run>/ (see bench/runlog.py).
"""
import argparse
import collections
import csv
import json
import os
import platform
import random
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import runlog  # noqa: E402
import vendors  # noqa: E402

VENDORS = ("firecrawl", "exa", "parallel")


def load_env(path):
    env = dict(os.environ)
    if os.path.exists(path):
        for line in open(path):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env.setdefault(k.strip(), v.strip())
    return env


def load_rows(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def stratified_sample(rows, n, seed):
    """Proportional by `tool` column, at least one per stratum, deterministic."""
    rng = random.Random(seed)
    groups = collections.defaultdict(list)
    for r in rows:
        groups[r.get("tool") or "unknown"].append(r)
    n = min(n, len(rows))
    alloc = {k: max(1, round(n * len(v) / len(rows))) for k, v in groups.items()}
    while sum(alloc.values()) > n:
        k = max(alloc, key=lambda k: alloc[k])
        alloc[k] -= 1
    picked = []
    for k, v in sorted(groups.items()):
        picked += rng.sample(v, min(alloc[k], len(v)))
    return sorted(picked, key=lambda r: r["id"])


def done_keys(path, mode):
    ok = set()
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if rec.get("ok") and rec.get("mode") == mode:
                ok.add((rec["vendor"], rec["id"], rec.get("repeat", 0)))
    return ok


def firecrawl_balance(key):
    if not key:
        return None
    r = vendors.http("GET", vendors.FC + "/v2/team/credit-usage", {"Authorization": "Bearer " + key}, tries=2)
    d = (r.get("json") or {}).get("data") if r.get("status") == 200 else None
    return {"at": runlog.now_iso(), **d} if d else {"at": runlog.now_iso(), "error": f"HTTP {r.get('status')}"}


class Job:
    __slots__ = ("qi", "row", "repeat", "arm")

    def __init__(self, qi, row, repeat, arm):
        self.qi, self.row, self.repeat, self.arm = qi, row, repeat, arm


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--mode", choices=["search", "answer", "agent"], required=True)
    sel = p.add_mutually_exclusive_group(required=True)
    sel.add_argument("--sample", type=int, help="stratified sample of N queries (by `tool` column)")
    sel.add_argument("--ids", help="comma-separated query ids")
    sel.add_argument("--all", action="store_true")
    p.add_argument("--vendors", help="comma-separated vendors (search/answer) or arms (agent); "
                   "agent arms: claude, claude+websearch, claude+firecrawl, claude+exa, claude+parallel")
    p.add_argument("--repeats", type=int, default=1, help="run every (arm, query) this many times")
    p.add_argument("--run", help="run name; default is derived from mode + selection")
    p.add_argument("--corpus", default=os.path.join(ROOT, "black-friday-pack-queries.csv"))
    p.add_argument("--env", default=os.path.join(ROOT, ".env"))
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--concurrency", type=int, default=4, help="parallel calls per arm")
    p.add_argument("--window", type=int, default=None,
                   help="max queries any arm may run ahead of the slowest arm (default: --concurrency)")
    p.add_argument("--budget-per-vendor", type=float, default=3.0,
                   help="USD cap per arm for this invocation (worst case reserved before each call)")
    p.add_argument("--cap", action="append", default=[], metavar="ARM=USD",
                   help="per-arm override of --budget-per-vendor, e.g. --cap claude+firecrawl=40")
    p.add_argument("--dry-run", action="store_true")
    # search / answer knobs
    p.add_argument("--n-results", type=int, default=10)
    p.add_argument("--exa-search-type", default="auto")
    p.add_argument("--parallel-search-mode", default="advanced")
    p.add_argument("--max-age-hours", type=float, default=None)
    p.add_argument("--exa-answer-model", default="exa")
    p.add_argument("--parallel-effort", default="low")
    p.add_argument("--fc-agent-max-credits", type=int, default=500)
    p.add_argument("--fc-usd-per-credit", type=float, default=0.00099,
                   help="Firecrawl credit price for USD conversion (default: Standard plan)")
    # agent knobs
    p.add_argument("--claude-model", default="claude-sonnet-5-5")
    p.add_argument("--claude-effort", default="high", choices=["low", "medium", "high", "xhigh", "max"])
    p.add_argument("--thinking-display", default="summarized", choices=["summarized", "omitted"])
    p.add_argument("--max-continuations", type=int, default=3)
    p.add_argument("--allow-research-tools", action="store_true",
                   help="also enable each vendor's delegated research agent tool")
    p.add_argument("--web-max-uses", type=int, default=15)
    p.add_argument("--web-tool-version", default="20260318", help="built-in web_search/web_fetch version")
    p.add_argument("--no-cache", action="store_true", help="turn off prompt caching (on by default)")
    p.add_argument("--system-suffix", default=None,
                   help="extra instruction appended to the agent system prompt (intervention tests)")
    a = p.parse_args()
    window = a.window or a.concurrency

    agent = None
    if a.mode == "agent":
        try:
            import agent  # needs the Anthropic SDK
        except ImportError as e:
            sys.exit(f"agent mode needs the Anthropic SDK; run with .venv/bin/python ({e})")

    rows = load_rows(a.corpus)
    if a.ids:
        want = [x.strip() for x in a.ids.split(",") if x.strip()]
        by_id = {r["id"]: r for r in rows}
        missing = [i for i in want if i not in by_id]
        if missing:
            sys.exit(f"unknown ids: {', '.join(missing)}")
        rows, tag = [by_id[i] for i in want], "ids"
    elif a.sample:
        rows, tag = stratified_sample(rows, a.sample, a.seed), f"sample{a.sample}"
    else:
        tag = "all"
    run = a.run or (f"{a.mode}-{tag}" + (f"-x{a.repeats}" if a.repeats > 1 else ""))
    allowed = agent.ARMS if agent else VENDORS
    default = agent.DEFAULT_ARMS if agent else VENDORS
    vlist = [v.strip() for v in (a.vendors or ",".join(default)).split(",") if v.strip()]
    bad = [v for v in vlist if v not in allowed]
    if bad:
        sys.exit(f"unknown vendors/arms: {', '.join(bad)}")

    env = load_env(a.env)
    cfg = vendors.Config(env, n_results=a.n_results, exa_search_type=a.exa_search_type,
                         parallel_search_mode=a.parallel_search_mode, max_age_hours=a.max_age_hours,
                         exa_answer_model=a.exa_answer_model, parallel_effort=a.parallel_effort,
                         fc_agent_max_credits=a.fc_agent_max_credits, fc_usd_per_credit=a.fc_usd_per_credit)
    acfg = None
    if agent:
        acfg = agent.AgentConfig(env, model=a.claude_model, effort=a.claude_effort,
                                 max_continuations=a.max_continuations,
                                 allow_research_tools=a.allow_research_tools, web_max_uses=a.web_max_uses,
                                 fc_usd_per_credit=a.fc_usd_per_credit, cache=not a.no_cache,
                                 thinking_display=a.thinking_display, web_tool_version=a.web_tool_version,
                                 system_suffix=a.system_suffix)
        nokey = sorted({k for v in vlist for k in acfg.missing_keys(v)})
    else:
        keymap = {"firecrawl": cfg.fc_key, "exa": cfg.exa_key, "parallel": cfg.par_key}
        nokey = [v for v in vlist if not keymap[v]]
    if nokey and not a.dry_run:
        sys.exit(f"missing API key for: {', '.join(nokey)} (expected in {a.env})")

    def estimate(v):
        return agent.estimate(acfg, v) if agent else vendors.estimate(cfg, a.mode, v)

    caps = {v: a.budget_per_vendor for v in vlist}
    for c in a.cap:
        v, _, usd = c.partition("=")
        if v not in caps or not usd:
            sys.exit(f"bad --cap {c!r}; use ARM=USD with a selected arm")
        caps[v] = float(usd)
    worst = {v: estimate(v)[1] for v in vlist}
    conc = {v: (min(a.concurrency, 3) if a.mode == "answer" and v == "firecrawl" else a.concurrency)
            for v in vlist}

    os.makedirs(os.path.join(ROOT, "results"), exist_ok=True)
    out = os.path.join(ROOT, "results", f"{run}.jsonl")
    done = done_keys(out, a.mode)
    jobs = [Job(qi, row, r, v) for qi, row in enumerate(rows) for r in range(a.repeats) for v in vlist
            if (v, row["id"], r) not in done]

    strata = collections.Counter(r.get("tool") for r in rows)
    print(f"run {run}  mode={a.mode}  queries={len(rows)}  repeats={a.repeats}  " +
          "  ".join(f"{k}={n}" for k, n in sorted(strata.items())))
    print(f"output {out}")
    for v in vlist:
        typ, w = estimate(v)
        n = sum(1 for j in jobs if j.arm == v)
        n_done = sum(1 for k in done if k[0] == v)
        print(f"  {v:16s} {n:4d} calls ({n_done} already done)  "
              f"est ${typ * n:.3f} typical / ${w * n:.3f} worst case   cap ${caps[v]:.2f}")
    if a.dry_run or not jobs:
        if not jobs:
            print("nothing to do")
        return

    # ---- run log (agent mode) ----
    log, session, session_file = None, None, None
    if agent:
        log = runlog.RunLog(ROOT, run)
        started = runlog.stamp()
        snaps = {}
        for v in vlist:
            vend = agent.vendor_of(v)
            if vend in agent.MCP and vend not in snaps:
                spec = agent.MCP[vend]
                snaps[vend] = log.snapshot_tools(vend, spec["url"], acfg.keys[vend], started)
        acfg.log, acfg.tool_snapshots = log, snaps
        import anthropic
        corpus_rel = os.path.relpath(a.corpus, ROOT)
        session = {
            "run": run, "session": started, "started_at": runlog.now_iso(), "argv": sys.argv,
            "args": vars(a), "mode": a.mode, "arms": vlist, "repeats": a.repeats,
            "queries": [r["id"] for r in rows], "n_queries": len(rows),
            "selection": {"ids": a.ids, "sample": a.sample, "all": a.all, "seed": a.seed},
            "corpus": {"path": corpus_rel, "sha256": runlog.sha256_file(a.corpus)},
            "code_sha256": runlog.code_hash(HERE), "python": sys.version.split()[0],
            "anthropic_sdk": anthropic.__version__, "platform": platform.platform(),
            "agent": {"model": acfg.model, "effort": acfg.effort, "cache": acfg.cache,
                      "thinking": {"type": "adaptive", "display": acfg.thinking_display},
                      "web_tool_version": acfg.web_tool_version, "response_inclusion": acfg.response_inclusion,
                      "max_continuations": acfg.max_continuations, "max_attempts": acfg.max_attempts,
                      "allow_research_tools": acfg.allow_research_tools, "mcp_label": agent.MCP_LABEL,
                      "system_prompt": acfg.system,
                      "tool_allowlists": {k: x["tools"] for k, x in agent.MCP.items()},
                      "request_templates": {v: agent.build_request(acfg, v) for v in vlist}},
            "tool_snapshots": snaps, "scheduling": {"concurrency": conc, "window": window, "caps": caps},
            "jobs_planned": len(jobs),
            "balances_before": {"firecrawl": firecrawl_balance(env.get("FIRECRAWL_API_KEY"))},
        }
        session_file = os.path.join("sessions", f"{started}.json")
        log.write_json(session_file, session)
        log.event("run_start", session=started, jobs=len(jobs), arms=vlist, repeats=a.repeats)

    # ---- scheduler: one queue ordered by (query, repeat, arm) ----
    lock = threading.Lock()
    pending = list(jobs)
    inflight = collections.Counter()
    spent = collections.defaultdict(float)
    reserved = collections.defaultdict(float)
    counts = collections.defaultdict(collections.Counter)
    dropped = set()
    outf = open(out, "a", encoding="utf-8")

    def pick():
        if not pending:
            return "done"
        for v in vlist:  # an arm that cannot afford even one more call stops
            if v not in dropped and spent[v] + worst[v] > caps[v] and any(j.arm == v for j in pending):
                dropped.add(v)
                n = sum(1 for j in pending if j.arm == v)
                pending[:] = [j for j in pending if j.arm != v]
                print(f"  [{v}] budget cap reached (${spent[v]:.3f} spent); {n} calls not made", flush=True)
                if log:
                    log.event("budget_cap_reached", arm=v, spent_usd=round(spent[v], 4), calls_not_made=n)
        if not pending:
            return "done"
        frontier = pending[0].qi
        for k, j in enumerate(pending):
            if j.qi >= frontier + window:
                break
            if inflight[j.arm] >= conc[j.arm]:
                continue
            if spent[j.arm] + reserved[j.arm] + worst[j.arm] > caps[j.arm]:
                continue
            pending.pop(k)
            inflight[j.arm] += 1
            reserved[j.arm] += worst[j.arm]
            return j
        return None

    def run_one(j):
        if agent:
            return agent.run_agent(acfg, j.arm, j.row, j.repeat)
        return vendors.ADAPTERS[(a.mode, j.arm)](cfg, j.row)

    def worker():
        while True:
            with lock:
                j = pick()
            if j == "done":
                return
            if j is None:
                time.sleep(0.5)
                continue
            try:
                rec = run_one(j)
            except Exception as e:  # adapter bug: record it, keep the run going
                rec = vendors.base_record(j.arm, a.mode, j.row, {})
                rec["error"] = f"adapter exception: {type(e).__name__}: {e}"
                if log:
                    log.event("adapter_exception", arm=j.arm, id=j.row["id"], repeat=j.repeat, error=rec["error"])
            rec["run"], rec["repeat"] = run, j.repeat
            with lock:
                if (rec.get("meta") or {}).get("vendor_out_of_credits") and j.arm not in dropped:
                    dropped.add(j.arm)
                    n = sum(1 for x in pending if x.arm == j.arm)
                    pending[:] = [x for x in pending if x.arm != j.arm]
                    print(f"  [{j.arm}] vendor reports out of credits; arm stopped, {n} calls not made "
                          f"(rerun the same command after topping up)", flush=True)
                    if log:
                        log.event("arm_stopped_out_of_credits", arm=j.arm, calls_not_made=n)
                inflight[j.arm] -= 1
                reserved[j.arm] -= worst[j.arm]
                spent[j.arm] += rec["cost_usd"] if rec["cost_usd"] is not None else worst[j.arm]
                counts[j.arm]["ok" if rec["ok"] else "fail"] += 1
                outf.write(json.dumps(rec, ensure_ascii=False) + "\n")
                outf.flush()
                status = "ok " if rec["ok"] else "ERR"
                cost = f"${rec['cost_usd']:.4f}" if rec["cost_usd"] is not None else "$?"
                rep = f" r{j.repeat}" if a.repeats > 1 else ""
                extra = "" if rec["ok"] else f"  {str(rec['error'])[:120]}"
                print(f"  [{j.arm:16s}] {status} {j.row['id']}{rep}  {rec['latency_ms'] or 0:>6}ms  {cost}{extra}",
                      flush=True)

    t0 = time.monotonic()
    threads = [threading.Thread(target=worker, daemon=True) for _ in range(sum(conc.values()))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    outf.close()

    print(f"\nfinished in {time.monotonic() - t0:.0f}s")
    for v in vlist:
        c = counts[v]
        print(f"  {v:16s} ok={c['ok']} fail={c['fail']} spent=${spent[v]:.4f}")
    if log:
        session.update({"ended_at": runlog.now_iso(), "duration_s": round(time.monotonic() - t0, 1),
                        "results": {v: dict(counts[v]) for v in vlist},
                        "spent_usd": {v: round(spent[v], 4) for v in vlist},
                        "balances_after": {"firecrawl": firecrawl_balance(env.get("FIRECRAWL_API_KEY"))}})
        log.write_json(session_file, session)
        log.event("run_end", session=session["session"], results=session["results"], spent_usd=session["spent_usd"])
        log.close()
    print(f"\nreport: python3 bench/report.py --run {run}")


if __name__ == "__main__":
    main()
