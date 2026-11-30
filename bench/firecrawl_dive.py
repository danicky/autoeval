"""Firecrawl deep dive: discovery funnel, Alexandria call outcomes, scrape failures. No LLM.

  python3 bench/firecrawl_dive.py --run agent-sample100 --sample-of-run 100
"""
import argparse
import collections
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


def results(t):
    out = {}
    for turn in t["turns"]:
        if turn["author"] != "claude":
            continue
        for b in turn["content"]:
            if b.get("type") == "mcp_tool_result":
                c = b.get("content")
                txt = "".join(x.get("text", "") for x in c) if isinstance(c, list) else str(c)
                out[b["tool_use_id"]] = (txt, bool(b.get("is_error")))
    return out


def jload(txt):
    try:
        return json.loads(txt)
    except (ValueError, TypeError):
        return None


def dom(u):
    try:
        h = urlparse(u).netloc.lower()
    except ValueError:
        return "?"
    return h[4:] if h.startswith("www.") else h


def analyze(t, row):
    res = results(t)
    csv_caps = set((row.get("capabilities_called") or "").split())
    csv_prov = {c.split("/")[0] for c in csv_caps}
    q = {"id": t["id"], "stratum": row.get("tool"), "intent": row.get("intent"), "csv_caps": sorted(csv_caps),
         "searches": 0, "surfaced": [], "first_surfaced_search": None, "hints": [],
         "reads": [], "catalog_cmds": [], "scrapes": [], "read_index": None, "calls": len(t["tool_calls"]),
         "seq": []}
    for i, c in enumerate(t["tool_calls"]):
        txt, err = res.get(c["id"], ("", False))
        d = jload(txt)
        q["seq"].append(c["name"].replace("firecrawl_", "").replace("alexandria_library_", "alex_"))
        if c["name"] == "firecrawl_search":
            q["searches"] += 1
            tools = ((d or {}).get("data") or {}).get("tools") or []
            if tools and q["first_surfaced_search"] is None:
                q["first_surfaced_search"] = q["searches"]
            for tl in tools:
                q["surfaced"].append((tl.get("provider"), tl.get("capability"), q["searches"]))
            for h in (d or {}).get("agent_hints") or []:
                q["hints"].append(h if isinstance(h, str) else json.dumps(h)[:300])
        elif c["name"] == "alexandria_library_read":
            if q["read_index"] is None:
                q["read_index"] = i
            per = ((d or {}).get("data") or {}).get("alexandria") or []
            calls = c.get("alexandria") or []
            for k, call in enumerate(calls):
                r = per[k] if k < len(per) else {}
                recs = r.get("records")
                q["reads"].append({
                    "provider": call.get("provider"), "capability": call.get("capability"),
                    "tool_error": err, "upstream": r.get("upstreamStatus"),
                    "records": recs if isinstance(recs, (int, float)) else (len(recs) if isinstance(recs, list) else None),
                    "has_data": bool(r.get("data")), "next": bool(r.get("nextStep")),
                    "error_text": (txt[:200] if err else (json.dumps(r.get("error"))[:200] if r.get("error") else None)),
                    "in_csv": f"{call.get('provider')}/{call.get('capability')}" in csv_caps,
                    "provider_in_csv": call.get("provider") in csv_prov,
                    "was_surfaced": any(p == call.get("provider") for p, _, _ in q["surfaced"]),
                })
        elif c["name"] == "alexandria_library_search":
            q["catalog_cmds"].append(str((c.get("input") or {}).get("command") if isinstance(c.get("input"), dict) else c.get("input"))[:160])
        elif c["name"] == "firecrawl_scrape":
            inp = c.get("input") if isinstance(c.get("input"), dict) else {}
            u = inp.get("url") or ""
            q["scrapes"].append({"url": u, "domain": dom(u), "error": err, "chars": len(txt),
                                 "error_text": txt[:220] if err else None,
                                 "homepage": urlparse(u).path in ("", "/")})
    surf_prov = {p for p, _, _ in q["surfaced"]}
    surf_caps = {f"{p}/{c}" for p, c, _ in q["surfaced"]}
    q["surfaced_relevant_provider"] = bool(surf_prov & csv_prov)
    q["surfaced_relevant_cap"] = bool(surf_caps & csv_caps)
    q["used"] = bool(q["reads"])
    q["read_ok_with_records"] = any((r["records"] or 0) > 0 and not r["tool_error"] for r in q["reads"])
    return q


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--run", required=True)
    p.add_argument("--sample-of-run", type=int, default=100)
    a = p.parse_args()
    rows = runner.load_rows(os.path.join(ROOT, "black-friday-pack-queries.csv"))
    by_id = {r["id"]: r for r in rows}
    ids = {r["id"] for r in runner.stratified_sample(rows, a.sample_of_run, 42)}
    Q = []
    for pth in sorted(glob.glob(os.path.join(ROOT, "results", a.run, "trajectories", "claude_firecrawl", "*__r0.json"))):
        t = json.load(open(pth, encoding="utf-8"))
        if t["id"] in ids and t.get("ok"):
            Q.append(analyze(t, by_id[t["id"]]))
    out = os.path.join(ROOT, "results", a.run, "analysis")
    json.dump(Q, open(os.path.join(out, "firecrawl_dive.json"), "w"), ensure_ascii=False, indent=1)

    def funnel(qs, label):
        n = len(qs)
        s = [q for q in qs if q["surfaced"]]
        rel = [q for q in s if q["surfaced_relevant_provider"]]
        used = [q for q in qs if q["used"]]
        ok = [q for q in qs if q["read_ok_with_records"]]
        print(f"\n== discovery funnel: {label} ({n} queries) ==")
        print(f"  search offered Alexandria tools ....... {len(s)}/{n}")
        print(f"  ...including a provider the original agent used: {len(rel)}/{n}"
              f"   (same provider+capability: {sum(1 for q in s if q['surfaced_relevant_cap'])})")
        print(f"  Claude called Alexandria .............. {len(used)}/{n}")
        print(f"  ...and got records back ............... {len(ok)}/{n}")
        print(f"  offered but NOT used .................. {sum(1 for q in s if not q['used'])}  "
              f"(of which a relevant provider was offered: {sum(1 for q in rel if not q['used'])})")
        print(f"  used without having been offered ...... {sum(1 for q in used if not q['surfaced'])}")
        print(f"  not offered and not used .............. {sum(1 for q in qs if not q['surfaced'] and not q['used'])}")
    alex = [q for q in Q if q["stratum"] == "alexandria_library_read"]
    other = [q for q in Q if q["stratum"] != "alexandria_library_read"]
    funnel(alex, "queries the original agents answered via Alexandria")
    funnel(other, "queries the original agents answered via web search/scrape")

    print("\n== when discovery happened ==")
    fs = collections.Counter(q["first_surfaced_search"] for q in Q if q["surfaced"])
    print("  first search that offered tools (1 = first search):", dict(sorted(fs.items())))
    pos = [q["read_index"] for q in Q if q["used"]]
    print(f"  position of first Alexandria read: median {statistics.median(pos)}, distribution {dict(sorted(collections.Counter(pos).items()))}")
    print("  tool sequence before first read (most common):")
    pre = collections.Counter(">".join(q["seq"][:q["read_index"]]) for q in Q if q["used"])
    for k, n in pre.most_common(5):
        print(f"    {n:2d}  {k}")
    print(f"  catalog (alexandria_library_search) used in {sum(1 for q in Q if q['catalog_cmds'])}/{len(Q)} queries; "
          f"{sum(1 for q in Q if q['catalog_cmds'] and q['used'])} of those went on to read")

    print("\n== what search offered vs what Claude picked ==")
    nt = [len(q["surfaced"]) for q in Q if q["surfaced"]]
    print(f"  tools offered per query: median {statistics.median(nt)}, max {max(nt)}")
    reads = [r for q in Q for r in q["reads"]]
    print(f"  Alexandria calls: {len(reads)}; provider had been offered by search: {sum(r['was_surfaced'] for r in reads)}; "
          f"provider matches original agent: {sum(r['provider_in_csv'] for r in reads)}; exact capability match: {sum(r['in_csv'] for r in reads)}")
    top_off = collections.Counter(p for q in Q for p, _, _ in q["surfaced"])
    top_used = collections.Counter(r["provider"] for r in reads)
    print("  most offered providers:", ", ".join(f"{k} {v}" for k, v in top_off.most_common(8)))
    print("  most used providers:   ", ", ".join(f"{k} {v}" for k, v in top_used.most_common(8)))

    print("\n== Alexandria call outcomes ==")
    print(f"  tool-level errors: {sum(r['tool_error'] for r in reads)}/{len(reads)}")
    print("  upstream status:", dict(collections.Counter(str(r["upstream"]) for r in reads).most_common(6)))
    rc = [r["records"] for r in reads if r["records"] is not None]
    print(f"  records returned: zero in {sum(1 for x in rc if x == 0)}/{len(rc)} calls; median {statistics.median(rc) if rc else None}")
    zero = collections.Counter(f"{r['provider']}/{r['capability']}" for r in reads if r["records"] == 0)
    print("  zero-record calls by capability:", ", ".join(f"{k} {v}" for k, v in zero.most_common(6)))
    errs = [r["error_text"] for r in reads if r["error_text"]]
    for e_ in errs[:4]:
        print("   error:", e_.replace("\n", " ")[:180])

    print("\n== scraping ==")
    sc = [s for q in Q for s in q["scrapes"]]
    print(f"  scrapes: {len(sc)}; failed {sum(s['error'] for s in sc)}; homepage scrapes {sum(s['homepage'] for s in sc)}")
    fd = collections.Counter(s["domain"] for s in sc if s["error"])
    print("  failing domains:", ", ".join(f"{k} {v}" for k, v in fd.most_common(8)))
    et = collections.Counter(re.sub(r"https?://\S+", "<url>", (s["error_text"] or ""))[:90] for s in sc if s["error"])
    for k, v in et.most_common(4):
        print(f"   {v:2d}x {k}")
    sizes = sorted(s["chars"] for s in sc if not s["error"])
    print(f"  page size (chars): median {statistics.median(sizes):,.0f}, p90 {sizes[int(len(sizes)*.9)]:,}, max {sizes[-1]:,}; "
          f">200k: {sum(1 for x in sizes if x > 200_000)}")
    rep = sum(1 for q in Q for u, n in collections.Counter(s["url"] for s in q["scrapes"]).items() if n > 1)
    print(f"  same URL scraped twice in one query: {rep}")
    print("\n== agent_hints Firecrawl returned (most common) ==")
    for k, v in collections.Counter(h[:160] for q in Q for h in q["hints"]).most_common(4):
        print(f"   {v:3d}x {k}")


if __name__ == "__main__":
    main()
