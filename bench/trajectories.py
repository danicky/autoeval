"""Deterministic trajectory analysis (no LLM): how each arm researched, from the saved logs.

  python3 bench/trajectories.py --run agent-sample100 --sample-of-run 100

Writes results/<run>/analysis/trajectories.md and trajectories.csv (one row per query x arm).
"""
import argparse
import collections
import csv
import glob
import json
import os
import re
import statistics
import sys
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import run as runner  # noqa: E402

ARMS = ("claude", "claude+websearch", "claude+firecrawl", "claude+exa", "claude+parallel")
TOOL_ARMS = ARMS[1:]
URL_RE = re.compile(r"https?://[^\s<>\"'`\)\]\}\\]+")
SEARCH = {"firecrawl_search", "web_search_exa", "web_search_advanced_exa", "web_search"}
FETCH = {"firecrawl_scrape", "web_fetch_exa", "web_fetch"}
STRUCT = {"alexandria_library_read", "search_vertical"}
CATALOG = {"alexandria_library_search", "find_verticals", "firecrawl_provider_directory",
           "firecrawl_recommended_providers"}


def kind(name):
    if name in STRUCT:
        return "structured"
    if name in CATALOG:
        return "catalog"
    if name in SEARCH:
        return "search"
    if name in FETCH:
        return "fetch"
    if name == "code_execution":
        return "code"
    return "other"


def norm(u):
    try:
        p = urlparse(u.rstrip(".,;:!?*"))
    except ValueError:
        return None
    h = p.netloc.lower()
    h = h[4:] if h.startswith("www.") else h
    return (h + p.path.rstrip("/")).lower() if h else None


def dom(u):
    n = norm(u)
    return n.split("/")[0] if n else None


def search_queries(c):
    inp = c.get("input") if isinstance(c.get("input"), dict) else {}
    n = c["name"]
    if n in ("firecrawl_search", "web_search_exa", "web_search_advanced_exa"):
        return [inp.get("query")] if inp.get("query") else []
    if n == "web_search":
        q = inp.get("search_queries") or inp.get("query")
        return q if isinstance(q, list) else ([q] if q else [])
    if n == "search_vertical":
        q = (inp.get("arguments") or {}).get("search_queries")
        return q if isinstance(q, list) else []
    return []


def fetch_urls(c):
    inp = c.get("input") if isinstance(c.get("input"), dict) else {}
    if c["name"] in ("web_fetch_exa", "web_fetch") and isinstance(inp.get("urls"), list):
        return inp["urls"]
    u = inp.get("url")
    return [u] if u else []


def result_texts(traj):
    out = {}
    for t in traj["turns"]:
        if t["author"] != "claude":
            continue
        for b in t["content"]:
            if str(b.get("type", "")).endswith("_tool_result"):
                out[b.get("tool_use_id")] = json.dumps(b.get("content"), ensure_ascii=False)
    return out


def analyze(traj, row):
    calls = traj["tool_calls"]
    res = result_texts(traj)
    kinds = [kind(c["name"]) for c in calls]
    direct = [c for c in calls if not c.get("caller")]
    queries = [q for c in calls for q in search_queries(c) if isinstance(q, str)]
    fetched = [u for c in calls for u in fetch_urls(c) if isinstance(u, str)]
    fetch_calls = [c for c in calls if kind(c["name"]) == "fetch"]
    fetch_err = sum(1 for c in fetch_calls if c.get("is_error"))
    # URLs visible to Claude: anything in tool results or fetched/searched inputs
    seen = set()
    for c in calls:
        for u in fetch_urls(c):
            if isinstance(u, str) and norm(u):
                seen.add(norm(u))
        for u in URL_RE.findall(res.get(c["id"], "")):
            n = norm(u)
            if n:
                seen.add(n)
    cites = [x["url"] for x in traj["final_answer"]["citations"] if x.get("url")]
    cited_n = [norm(u) for u in cites if norm(u)]
    traceable = sum(1 for u in cited_n if u in seen or any(s.startswith(u) or u.startswith(s) for s in seen))
    alex = [a for c in calls for a in (c.get("alexandria") or [])]
    csv_caps = set((row.get("capabilities_called") or "").split())
    claude_caps = {f"{a.get('provider')}/{a.get('capability')}" for a in alex}
    csv_prov = {x.split("/")[0] for x in csv_caps}
    claude_prov = {x.split("/")[0] for x in claude_caps}
    first_struct = next((i for i, k in enumerate(kinds) if k == "structured"), None)
    iters = traj.get("responses") or []
    tok = traj.get("usage_total") or {}
    tool_time = sum(c.get("latency_s") or 0 for c in direct)
    seq = []
    for k in kinds:
        if not seq or seq[-1] != k:
            seq.append(k)
    return {
        "id": traj["id"], "arm": traj["arm"], "stratum": row.get("tool"), "intent": row.get("intent"),
        "language": row.get("language"), "latency_s": traj["latency_s"],
        "steps": sum(1 for r in iters for x in (r.get("usage") or {}).get("iterations") or []) or len(iters),
        "tool_calls": len(calls), "nested_calls": len(calls) - len(direct),
        "n_search": kinds.count("search"), "n_fetch": kinds.count("fetch"), "n_structured": kinds.count("structured"),
        "n_catalog": kinds.count("catalog"), "n_code": kinds.count("code"),
        "first_tool": kinds[0] if kinds else None, "pattern": ">".join(seq[:6]),
        "search_queries": len(queries), "distinct_queries": len(set(q.lower().strip() for q in queries)),
        "query_words": statistics.mean([len(q.split()) for q in queries]) if queries else None,
        "site_operators": sum(1 for q in queries if "site:" in q),
        "non_ascii_queries": sum(1 for q in queries if any(ord(ch) > 127 for ch in q)),
        "urls_fetched": len(fetched), "fetch_domains": len({dom(u) for u in fetched if dom(u)}),
        "fetch_errors": fetch_err, "tool_errors": sum(1 for c in calls if c.get("is_error")),
        "invented_tools": sum(len(x.get("tools") or []) for x in traj.get("harness_interventions") or []
                              if x.get("kind") == "nonexistent_tool_reply"),
        "alexandria_reads": len(alex), "alexandria_used": bool(alex),
        "alexandria_first_index": first_struct,
        "csv_used_alexandria": row.get("tool") == "alexandria_library_read",
        "csv_capability_overlap": len(csv_caps & claude_caps), "csv_provider_overlap": len(csv_prov & claude_prov),
        "csv_providers": len(csv_prov),
        "verticals": sum(1 for c in calls if c["name"] == "search_vertical"),
        "advanced_search": sum(1 for c in calls if c["name"] == "web_search_advanced_exa"),
        "evidence_chars": sum(len(v) for v in res.values()),
        "answer_chars": len(traj["final_answer"]["text"] or ""), "cited_urls": len(cited_n),
        "cited_traceable": traceable, "cited_domains": len({u.split("/")[0] for u in cited_n}),
        "thinking_tokens": tok.get("thinking"), "output_tokens": tok.get("output"),
        "tool_time_s": round(tool_time, 1),
    }


def med(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def mean(xs):
    xs = [x for x in xs if x is not None]
    return statistics.mean(xs) if xs else None


def f(x, d=1):
    return "—" if x is None else (f"{x:.{d}f}" if isinstance(x, float) else str(x))


def table(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"] +
                     ["| " + " | ".join(str(c) for c in r) + " |" for r in rows])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--run", required=True)
    p.add_argument("--sample-of-run", type=int, default=100)
    p.add_argument("--seed", type=int, default=42)
    a = p.parse_args()
    rows = runner.load_rows(os.path.join(ROOT, "black-friday-pack-queries.csv"))
    by_id = {r["id"]: r for r in rows}
    ids = {r["id"] for r in runner.stratified_sample(rows, a.sample_of_run, a.seed)}
    recs = []
    for pth in glob.glob(os.path.join(ROOT, "results", a.run, "trajectories", "*", "*.json")):
        t = json.load(open(pth, encoding="utf-8"))
        if t["id"] in ids and t["repeat"] == 0 and t.get("ok"):
            recs.append(analyze(t, by_id[t["id"]]))
    out = os.path.join(ROOT, "results", a.run, "analysis")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "trajectories.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(recs[0]))
        w.writeheader()
        w.writerows(sorted(recs, key=lambda r: (r["id"], r["arm"])))
    by = {arm: [r for r in recs if r["arm"] == arm] for arm in ARMS}
    L = [f"# Trajectory analysis: `{a.run}` (first {a.sample_of_run} queries, repeat 0)", "",
         "Counted directly from the logs; no LLM involved. Medians unless noted.", ""]

    L += ["## Research shape", "", table(
        ["arm", "n", "time", "steps", "tool calls", "searches", "fetches", "structured", "catalog", "code", "nested"],
        [[arm, len(rs), f(med([r["latency_s"] for r in rs])) + "s", f(med([r["steps"] for r in rs])),
          f(med([r["tool_calls"] for r in rs])), f(mean([r["n_search"] for r in rs])),
          f(mean([r["n_fetch"] for r in rs])), f(mean([r["n_structured"] for r in rs])),
          f(mean([r["n_catalog"] for r in rs])), f(mean([r["n_code"] for r in rs])),
          f(mean([r["nested_calls"] for r in rs]))] for arm, rs in by.items() if rs]), "",
          "Searches, fetches, structured, catalog and code are means per query.", ""]

    L += ["## Most common research patterns (tool kinds in order, repeats collapsed)", ""]
    for arm in TOOL_ARMS:
        c = collections.Counter(r["pattern"] for r in by[arm])
        first = collections.Counter(r["first_tool"] for r in by[arm])
        L.append(f"- **{arm}** - first tool: " + ", ".join(f"{k} {v}" for k, v in first.most_common()) +
                 "; patterns: " + ", ".join(f"`{k}` ({v})" for k, v in c.most_common(4)))
    L.append("")

    L += ["## How Claude searched", "", table(
        ["arm", "search queries", "distinct", "words/query", "site: operators", "non-ASCII queries",
         "URLs fetched", "fetch domains", "fetch errors"],
        [[arm, f(mean([r["search_queries"] for r in by[arm]])), f(mean([r["distinct_queries"] for r in by[arm]])),
          f(mean([r["query_words"] for r in by[arm]])), sum(r["site_operators"] for r in by[arm]),
          sum(r["non_ascii_queries"] for r in by[arm]), f(mean([r["urls_fetched"] for r in by[arm]])),
          f(mean([r["fetch_domains"] for r in by[arm]])),
          f"{sum(r['fetch_errors'] for r in by[arm])}/{sum(r['n_fetch'] for r in by[arm])}"]
         for arm in TOOL_ARMS]), "", "Per-query means; site:, non-ASCII and fetch errors are totals.", ""]

    fc = by["claude+firecrawl"]
    if fc:
        alex_rows = [r for r in fc if r["csv_used_alexandria"]]
        other = [r for r in fc if not r["csv_used_alexandria"]]
        used = [r for r in fc if r["alexandria_used"]]
        L += ["## Firecrawl: Alexandria in practice", "",
              f"- Claude called Alexandria in **{len(used)}/{len(fc)}** queries "
              f"({sum(1 for r in alex_rows if r['alexandria_used'])}/{len(alex_rows)} of the queries the original agents "
              f"answered via Alexandria; {sum(1 for r in other if r['alexandria_used'])}/{len(other)} of the others).",
              f"- Where it did, it was the first tool in "
              f"{sum(1 for r in used if r['alexandria_first_index'] == 0)}/{len(used)} runs; median position "
              f"{f(med([r['alexandria_first_index'] for r in used]), 0)}.",
              f"- Overlap with the original agents' choices (Alexandria-stratum queries Claude used it on): "
              f"same provider in {sum(1 for r in alex_rows if r['csv_provider_overlap'] > 0 and r['alexandria_used'])}/"
              f"{sum(1 for r in alex_rows if r['alexandria_used'])}, same provider+capability in "
              f"{sum(1 for r in alex_rows if r['csv_capability_overlap'] > 0 and r['alexandria_used'])}.",
              f"- Runs that used Alexandria vs not: median time {f(med([r['latency_s'] for r in used]))}s vs "
              f"{f(med([r['latency_s'] for r in fc if not r['alexandria_used']]))}s, tool calls "
              f"{f(med([r['tool_calls'] for r in used]))} vs {f(med([r['tool_calls'] for r in fc if not r['alexandria_used']]))}, "
              f"fetches {f(mean([r['n_fetch'] for r in used]))} vs {f(mean([r['n_fetch'] for r in fc if not r['alexandria_used']]))}.", ""]
    pr, ex = by["claude+parallel"], by["claude+exa"]
    L += ["## Structured and advanced features elsewhere", "",
          f"- Parallel verticals (`search_vertical`) used in {sum(1 for r in pr if r['verticals'])}/{len(pr)} queries.",
          f"- Exa advanced search used in {sum(1 for r in ex if r['advanced_search'])}/{len(ex)} queries.", ""]

    L += ["## Friction", "", table(
        ["arm", "queries with a tool error", "tool errors", "invented-tool calls", "queries with invented tools"],
        [[arm, sum(1 for r in by[arm] if r["tool_errors"]), sum(r["tool_errors"] for r in by[arm]),
          sum(r["invented_tools"] for r in by[arm]), sum(1 for r in by[arm] if r["invented_tools"])]
         for arm in TOOL_ARMS]), ""]

    L += ["## Evidence and citations", "", table(
        ["arm", "evidence chars", "answer chars", "cited URLs", "cited domains", "cited URLs traceable to evidence"],
        [[arm, f"{int(med([r['evidence_chars'] for r in by[arm]]) or 0):,}", f(med([r["answer_chars"] for r in by[arm]]), 0),
          f(mean([r["cited_urls"] for r in by[arm]])), f(mean([r["cited_domains"] for r in by[arm]])),
          (f"{sum(r['cited_traceable'] for r in by[arm]) / max(1, sum(r['cited_urls'] for r in by[arm])):.0%}")]
         for arm in ARMS if by[arm]]), "",
          "Traceable = the cited URL (or a parent/child path of it) appears in a tool input or result Claude saw. "
          "The no-tools baseline has nothing to trace to, so its citations are from memory.", ""]

    L += ["## By stratum (median tool calls / median time)", "", table(
        ["stratum"] + list(TOOL_ARMS),
        [[s] + [f"{f(med([r['tool_calls'] for r in by[arm] if r['stratum'] == s]))} / "
                f"{f(med([r['latency_s'] for r in by[arm] if r['stratum'] == s]))}s" for arm in TOOL_ARMS]
         for s in sorted({r["stratum"] for r in recs})]), ""]
    md = "\n".join(L)
    open(os.path.join(out, "trajectories.md"), "w", encoding="utf-8").write(md + "\n")
    print(md)
    print(f"\nwrote {os.path.relpath(out, ROOT)}/trajectories.md and trajectories.csv ({len(recs)} rows)")


if __name__ == "__main__":
    main()
