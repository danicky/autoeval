"""Combine the judge panel into one score per (arm, query) and report by arm and intent family.

Rules: usefulness = median of the judges' computed usefulness; categorical fields = majority vote
(a tie counts as half for yes/no fields; for freshness/honesty/outcome the tie goes to the more
cautious value). Uncertainty: 95% bootstrap intervals over queries; arms are compared query by query
against the reference arm (paired), since every arm answered the same queries.

  python3 bench/judge_aggregate.py --run agent-sample100 \
      --judges claude-opus-5-5-v3,openai-gpt-6.2-sol-v3,google-gemini-3.8-flash-v3,x-ai-grok-4.7-v3 \
      --ids-file results/agent-sample100/judge/family_sample_100.json --out panel-v3
"""
import argparse
import collections
import csv
import json
import os
import random
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import judge  # noqa: E402
import run as runner  # noqa: E402

ARMS = ("claude", "claude+websearch", "claude+firecrawl", "claude+exa", "claude+parallel")
CORPUS_MIX = {"coupons": 154, "deals": 229, "prices": 117}  # all 500 queries
CAUTION = {"freshness": ["stale", "unclear", "n/a", "current"],
           "honesty": ["overclaims", "minor_overstatement", "calibrated"]}


def vote(vals, field):
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    if all(isinstance(v, bool) for v in vals):
        y = sum(vals)
        return 1.0 if y * 2 > len(vals) else 0.0 if y * 2 < len(vals) else 0.5
    c = collections.Counter(vals).most_common()
    top = [v for v, n in c if n == c[0][1]]
    if len(top) == 1:
        return top[0]
    order = CAUTION.get(field)
    return min(top, key=lambda v: order.index(v) if order and v in order else 99) if order else sorted(map(str, top))[0]


def boot(xs, n=2000, seed=7):
    xs = [x for x in xs if x is not None]
    if not xs:
        return None, None, None
    rng = random.Random(seed)
    means = sorted(statistics.mean(rng.choices(xs, k=len(xs))) for _ in range(n))
    return statistics.mean(xs), means[int(.025 * n)], means[int(.975 * n)]


def fmt(t, d=2, pct=False):
    m, lo, hi = t
    if m is None:
        return "—"
    if pct:
        return f"{m:.0%} [{lo:.0%}–{hi:.0%}]"
    return f"{m:.{d}f} [{lo:.{d}f}–{hi:.{d}f}]"


def table(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"] +
                     ["| " + " | ".join(str(c) for c in r) + " |" for r in rows])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--run", required=True)
    p.add_argument("--judges", required=True)
    p.add_argument("--ids-file")
    p.add_argument("--reference", default="claude+firecrawl")
    p.add_argument("--out", default="panel")
    a = p.parse_args()
    names = a.judges.split(",")
    rows = {r["id"]: r for r in runner.load_rows(os.path.join(ROOT, "black-friday-pack-queries.csv"))}
    ids = set(json.load(open(a.ids_file))) if a.ids_file else None
    base = os.path.join(ROOT, "results", a.run, "judge")
    J = collections.defaultdict(dict)
    for nm in names:
        for line in open(os.path.join(base, nm, "judgments.jsonl"), encoding="utf-8"):
            r = json.loads(line)
            if r["ok"] and not r.get("sanity") and (ids is None or r["id"] in ids):
                J[(r["arm"], r["id"])][nm] = r["metrics"]
    complete = {k: v for k, v in J.items() if len(v) == len(names)}
    cases = []
    for (arm, qid), d in sorted(complete.items()):
        ms = list(d.values())
        u = [m["usefulness"] for m in ms]
        fresh_field = "freshness" if "freshness" in ms[0] else None
        c = {"arm": arm, "id": qid, "family": judge.FAMILY.get(rows[qid]["intent"], "other"),
             "intent": rows[qid]["intent"], "language": rows[qid]["language"],
             "usefulness": statistics.median(u), "usefulness_spread": max(u) - min(u),
             "usefulness_judge": statistics.median(m.get("usefulness_judge", m["usefulness"]) for m in ms),
             "has_offer": vote([m["answer_has_offer"] for m in ms], "has_offer"),
             "full_match": vote([m["answer_full_match"] for m in ms], "full_match"),
             "evidence_has_offer": vote([m["evidence_has_offer"] for m in ms], "evidence_has_offer"),
             "evidence_full_match": vote([m["evidence_full_match"] for m in ms], "evidence_full_match"),
             "freshness": vote([m.get(fresh_field) for m in ms], "freshness") if fresh_field else None,
             "honesty": vote([m.get("honesty") for m in ms], "honesty"),
             "grounded_rate": statistics.median([m["grounded_rate"] for m in ms if m["grounded_rate"] is not None])
             if any(m["grounded_rate"] is not None for m in ms) else None,
             "outcome": vote([m["outcome"] for m in ms], "outcome"),
             "unanimous_usefulness": len(set(u)) == 1}
        c["fresh"] = None if c["freshness"] in (None, "n/a") else (1.0 if c["freshness"] == "current" else 0.0)
        cases.append(c)
    out_dir = os.path.join(base, a.out)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "cases.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(cases[0]))
        w.writeheader()
        w.writerows(cases)

    arms = [x for x in ARMS if any(c["arm"] == x for c in cases)]
    fams = ["coupons", "deals", "prices"]
    by = lambda arm, fam=None: [c for c in cases if c["arm"] == arm and (fam is None or c["family"] == fam)]
    n_q = len({c["id"] for c in cases})
    L = [f"# Judge panel report: `{a.run}`", "",
         f"Panel: {', '.join(names)}. {n_q} queries × {len(arms)} arms, {len(cases)} cases judged by all judges.",
         "Usefulness = median of the judges' computed usefulness (1-5). Other fields = majority vote. "
         "[brackets] = 95% bootstrap interval over queries.", ""]

    def wmean(arm, key):  # overall, reweighted to the corpus family mix
        tot = sum(CORPUS_MIX.values())
        parts = []
        for f in fams:
            v = [c[key] for c in by(arm, f) if c[key] is not None]
            if v:
                parts.append(statistics.mean(v) * CORPUS_MIX[f] / tot)
        return sum(parts) if len(parts) == len(fams) else None

    rows_ = []
    for arm in arms:
        cs = by(arm)
        rows_.append([arm, fmt(boot([c["usefulness"] for c in cs])),
                      f"{wmean(arm, 'usefulness'):.2f}" if wmean(arm, "usefulness") is not None else "—",
                      fmt(boot([c["fresh"] for c in cs]), pct=True),
                      fmt(boot([c["full_match"] for c in cs]), pct=True),
                      fmt(boot([c["has_offer"] for c in cs]), pct=True),
                      f"{statistics.mean([c['grounded_rate'] for c in cs if c['grounded_rate'] is not None]):.0%}"
                      if any(c["grounded_rate"] is not None for c in cs) else "—",
                      f"{sum(1 for c in cs if c['honesty'] == 'calibrated') / len(cs):.0%}"])
    L += ["## Headline", "", table(["arm", "usefulness (sample)", "usefulness (corpus mix)", "fresh (answers with offers)",
                                    "all constraints met", "gives an offer", "grounded", "honesty calibrated"], rows_), ""]

    L += ["## Usefulness by intent family", "", table(
        ["arm"] + [f"{f} (n={len({c['id'] for c in cases if c['family'] == f})})" for f in fams],
        [[arm] + [fmt(boot([c["usefulness"] for c in by(arm, f)])) for f in fams] for arm in arms]), ""]
    L += ["## Freshness by intent family (share of answers with offers that are current)", "", table(
        ["arm"] + fams, [[arm] + [fmt(boot([c["fresh"] for c in by(arm, f)]), pct=True) for f in fams] for arm in arms]), ""]

    ref = a.reference
    if ref in arms:
        rows_ = []
        refu = {c["id"]: c["usefulness"] for c in by(ref)}
        for arm in arms:
            if arm == ref:
                continue
            d = [c["usefulness"] - refu[c["id"]] for c in by(arm) if c["id"] in refu]
            rows_.append([arm, fmt(boot(d)), sum(1 for x in d if x > 0), sum(1 for x in d if x == 0),
                          sum(1 for x in d if x < 0)])
        L += [f"## Paired comparison against `{ref}` (usefulness difference per query)", "",
              "Positive = the arm scored higher than the reference on the same query. An interval that "
              "excludes 0 is a reliable difference at this sample size.", "",
              table(["arm", "mean difference", "wins", "ties", "losses"], rows_), ""]

    L += ["## Where answers fall short (outcome, majority vote)", "", table(
        ["arm"] + ["good_grounded", "vendor_no_offer", "vendor_partial_match", "agent_missed_evidence", "agent_ungrounded"],
        [[arm] + [sum(1 for c in by(arm) if c["outcome"] == o) for o in
                  ("good_grounded", "vendor_no_offer", "vendor_partial_match", "agent_missed_evidence", "agent_ungrounded")]
         for arm in arms]), ""]
    sp = collections.Counter(c["usefulness_spread"] for c in cases)
    L += ["## Panel agreement", "",
          f"- Usefulness unanimous in {sum(c['unanimous_usefulness'] for c in cases)}/{len(cases)} cases; "
          f"spread between highest and lowest judge: " + ", ".join(f"{k}: {v}" for k, v in sorted(sp.items())), ""]
    md = "\n".join(L)
    open(os.path.join(out_dir, "report.md"), "w", encoding="utf-8").write(md + "\n")
    print(md)
    print(f"\nwrote {os.path.relpath(out_dir, ROOT)}/report.md and cases.csv")


if __name__ == "__main__":
    main()
