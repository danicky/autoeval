"""SxS pilot report: sanity, order consistency, judge agreement, Firecrawl win/tie/loss by competitor,
aspects, coverage, agreement with pointwise usefulness, and answers-vs-evidence variants.

  python3 bench/sxs_report.py --run agent-sample100 --judges claude-opus-5-5,openai-gpt-6.2-sol,google-gemini-3.8-flash
"""
import argparse
import collections
import csv
import itertools
import json
import os
import statistics

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
COMPETITORS = ("claude+exa", "claude+parallel", "claude+websearch")
ASPECTS = ("constraint_fit", "deal_quality", "freshness", "trust", "completeness")
PRICE = {"claude-opus-5-5": (4, 20, 0.2)}


def load(run, model, variant):
    p = os.path.join(ROOT, "results", run, "sxs", f"{model.replace('/', '-')}-{variant}", "judgments.jsonl")
    if not os.path.exists(p):
        return []
    recs = {}
    for line in open(p, encoding="utf-8"):
        r = json.loads(line)
        k = (r["id"], r["competitor"], r["ref_is_a"], r.get("sanity"))
        if r.get("ok") or k not in recs:
            recs[k] = r
    return list(recs.values())


def cost(recs, model):
    c = 0.0
    for r in recs:
        u = r.get("usage") or {}
        if "cost" in u:
            c += u.get("cost") or 0
        elif model in PRICE:
            i, o, cr = PRICE[model]
            c += ((u.get("input_tokens") or 0) * i + (u.get("output_tokens") or 0) * o
                  + (u.get("cache_read_input_tokens") or 0) * cr + (u.get("cache_creation_input_tokens") or 0) * i * 1.25) / 1e6
    return c


def sign(x):
    return (x > 0) - (x < 0)


def table(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"] +
                     ["| " + " | ".join(str(c) for c in r) + " |" for r in rows])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--run", required=True)
    p.add_argument("--judges", required=True)
    p.add_argument("--variants", default="answers,evidence")
    p.add_argument("--pointwise-cases", default=None, help="panel cases.csv from judge_aggregate (for validity)")
    a = p.parse_args()
    judges = a.judges.split(",")
    variants = a.variants.split(",")
    R = {(m, v): load(a.run, m, v) for m in judges for v in variants}
    L = [f"# SxS pilot: `{a.run}`", "", "Scores are from Firecrawl's point of view: +2 Firecrawl much better ... -2 much worse.", ""]

    rows = []
    for (m, v), recs in R.items():
        ok = [r for r in recs if r.get("ok")]
        lat = sorted(r["latency_s"] for r in ok if r.get("latency_s"))
        rows.append([m, v, f"{len(ok)}/{len(recs)}", f"${cost(recs, m):.2f}",
                     f"{statistics.median(lat):.0f}s" if lat else "—",
                     f"{statistics.mean(r['input_chars'] for r in recs) / 1000:.0f}k" if recs else "—"])
    L += ["## Runs", "", table(["judge", "variant", "ok", "cost", "median latency", "input chars"], rows), ""]

    rows = []
    for (m, v), recs in R.items():
        s = [r for r in recs if r.get("sanity") and r.get("ok")]
        ident = [r for r in s if r["sanity"] == "identical"]
        empty = [r for r in s if r["sanity"] == "empty_B"]
        rows.append([m, v, f"{sum(r['judgment']['overall'] == 'same' for r in ident)}/{len(ident)}",
                     f"{sum(r['judgment']['overall'] in ('A_better', 'A_much_better') for r in empty)}/{len(empty)}"])
    L += ["## Sanity", "", table(["judge", "variant", "identical -> same", "empty B -> A wins"], rows), ""]

    def real(recs):
        return [r for r in recs if r.get("ok") and not r.get("sanity")]

    rows = []
    for (m, v), recs in R.items():
        by = collections.defaultdict(dict)
        for r in real(recs):
            by[(r["id"], r["competitor"])][r["ref_is_a"]] = r["ref_score"]
        pairs = [d for d in by.values() if len(d) == 2]
        if not pairs:
            continue
        rows.append([m, v, len(pairs), f"{sum(d[True] == d[False] for d in pairs) / len(pairs):.0%}",
                     f"{sum(sign(d[True]) == sign(d[False]) for d in pairs) / len(pairs):.0%}",
                     f"{statistics.mean(d[True] - d[False] for d in pairs):+.2f}"])
    L += ["## Order consistency (same pair judged in both orders)", "",
          "Position bias = mean (score when Firecrawl shown as A) minus (score when shown as B); 0 is ideal.", "",
          table(["judge", "variant", "pairs", "exact same", "same direction", "position bias"], rows), ""]

    rows = []
    for v in variants:
        sc = {m: {(r["id"], r["competitor"], r["ref_is_a"]): r["ref_score"] for r in real(R[(m, v)])} for m in judges}
        for m1, m2 in itertools.combinations(judges, 2):
            ks = set(sc[m1]) & set(sc[m2])
            if ks:
                rows.append([v, f"{m1.split('/')[-1]} vs {m2.split('/')[-1]}", len(ks),
                             f"{sum(sc[m1][k] == sc[m2][k] for k in ks) / len(ks):.0%}",
                             f"{sum(sign(sc[m1][k]) == sign(sc[m2][k]) for k in ks) / len(ks):.0%}"])
    L += ["## Judge agreement", "", table(["variant", "judges", "comparisons", "exact", "same direction"], rows), ""]

    for v in variants:
        rows = []
        for comp in COMPETITORS:
            per_pair = collections.defaultdict(list)
            asp = {k: collections.Counter() for k in ASPECTS}
            cov = collections.defaultdict(list)
            for m in judges:
                for r in real(R[(m, v)]):
                    if r["competitor"] != comp:
                        continue
                    per_pair[r["id"]].append(r["ref_score"])
                    for k in ASPECTS:
                        asp[k][r["aspects_ref"][k]] += 1
                    cov["only_ref"].append(r["only_ref"]); cov["only_other"].append(r["only_other"]); cov["shared"].append(r["shared"])
            if not per_pair:
                continue
            cons = [statistics.mean(x) for x in per_pair.values()]
            win, tie, loss = sum(x > 0.25 for x in cons), sum(abs(x) <= 0.25 for x in cons), sum(x < -0.25 for x in cons)
            asp_txt = "; ".join(f"{k}: FC {c['ref']}/other {c['other']}/same {c['same']}" for k, c in asp.items())
            rows.append([comp, len(cons), f"{statistics.mean(cons):+.2f}", f"{win}/{tie}/{loss}",
                         f"{statistics.mean(cov['only_ref']):.1f} / {statistics.mean(cov['only_other']):.1f} / {statistics.mean(cov['shared']):.1f}"])
            L.append(f"- `{v}` vs {comp} aspects: {asp_txt}")
        L += ["", f"## Firecrawl vs competitors - variant `{v}` (mean over judges and both orders)", "",
              table(["competitor", "queries", "mean score", "Firecrawl win/tie/loss", "offers only FC / only other / shared"], rows), ""]

    if a.pointwise_cases and os.path.exists(a.pointwise_cases):
        pwu = {}
        for row in csv.DictReader(open(a.pointwise_cases, encoding="utf-8")):
            pwu[(row["arm"], row["id"])] = float(row["usefulness"])
        rows = []
        for v in variants:
            agree = n = 0
            for m in judges:
                for r in real(R[(m, v)]):
                    k1, k2 = ("claude+firecrawl", r["id"]), (r["competitor"], r["id"])
                    if k1 in pwu and k2 in pwu:
                        d = pwu[k1] - pwu[k2]
                        n += 1
                        agree += sign(d) == sign(r["ref_score"]) or (d == 0 and abs(r["ref_score"]) <= 1)
            if n:
                rows.append([v, n, f"{agree / n:.0%}"])
        L += ["## Agreement with pointwise v3 usefulness", "",
              "Share of comparisons where the SxS direction matches the sign of the pointwise usefulness gap "
              "(a pointwise tie counts as agreeing with a mild SxS preference).", "",
              table(["variant", "comparisons", "agree"], rows), ""]
    out = os.path.join(ROOT, "results", a.run, "sxs", "pilot-report.md")
    open(out, "w", encoding="utf-8").write("\n".join(L) + "\n")
    print("\n".join(L))
    print("\nwrote", os.path.relpath(out, ROOT))


if __name__ == "__main__":
    main()
