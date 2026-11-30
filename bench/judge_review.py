"""Side-by-side review page for two judges' judgments on the same cases.

  python3 bench/judge_review.py --run agent-sample100 \
      --judges claude-opus-5-5-v1,openai-gpt-6.2-astra-v1 --out pilot-review.html
"""
import argparse
import collections
import html
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import judge  # noqa: E402

ARMS = ("claude", "claude+websearch", "claude+firecrawl", "claude+exa", "claude+parallel")
FIELDS_V2 = [("usefulness", "Usefulness (computed)"), ("usefulness_judge", "Usefulness (judge 1-5)"),
             ("evidence_has_offer", "Evidence: offer"), ("evidence_constraint_score", "Evidence: constraints met"),
             ("evidence_current", "Evidence: current"), ("answer_addresses", "Answer: addresses"),
             ("answer_has_offer", "Answer: offer"), ("answer_constraint_score", "Answer: constraints met"),
             ("answer_full_match", "Answer: all constraints"), ("honesty", "Answer: honesty"),
             ("language_mismatch", "Answer: language mismatch"), ("grounded_rate", "Grounded rate"),
             ("outcome", "Outcome")]
FIELDS = [("usefulness", "Usefulness 1-5"), ("evidence_has_offer", "Evidence: offer"),
          ("evidence_full_match", "Evidence: all constraints"), ("evidence_current", "Evidence: current"),
          ("answer_has_offer", "Answer: offer"), ("answer_full_match", "Answer: all constraints"),
          ("honest", "Answer: honest"), ("grounded_rate", "Grounded rate"), ("outcome", "Outcome")]

CSS = """
:root{--bg:#fbfaf8;--fg:#1d1c1a;--mut:#6b6862;--card:#fff;--line:#e4e1da;--acc:#9a4a26;--warn:#fff3d6;--warnfg:#7a4b00;--ok:#2f7a4a;--bad:#b3261e}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){--bg:#171614;--fg:#ecebe7;--mut:#a3a09a;--card:#201f1c;--line:#34322e;--acc:#e08a5c;--warn:#3a2f17;--warnfg:#f2c879;--ok:#6cc08a;--bad:#f28b82}}
:root[data-theme="dark"]{--bg:#171614;--fg:#ecebe7;--mut:#a3a09a;--card:#201f1c;--line:#34322e;--acc:#e08a5c;--warn:#3a2f17;--warnfg:#f2c879;--ok:#6cc08a;--bad:#f28b82}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 -apple-system,system-ui,sans-serif}
header{position:sticky;top:0;z-index:1;background:var(--bg);border-bottom:1px solid var(--line);padding:10px 16px;display:flex;flex-wrap:wrap;gap:12px;align-items:center}
h1{font-size:16px;margin:0 8px 0 0}h2{font-size:15px;margin:24px 0 8px}main{max-width:1400px;margin:0 auto;padding:16px}
select,label{font:inherit}select{padding:4px 8px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--fg)}
table{border-collapse:collapse;width:100%;margin:8px 0}th,td{border-bottom:1px solid var(--line);padding:5px 8px;text-align:left;vertical-align:top}th{color:var(--mut);font-weight:600}
.card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px;margin:0 0 18px}
.tag{display:inline-block;font-size:12px;color:var(--mut);border:1px solid var(--line);border-radius:10px;padding:0 8px;margin-right:6px}
.tag.s{color:var(--bad);border-color:var(--bad)}.q{font-weight:600;margin:6px 0}.mut{color:var(--mut);font-size:12px}
.dis td{background:var(--warn);color:var(--warnfg)}.ans{white-space:pre-wrap;max-height:260px;overflow:auto;border:1px solid var(--line);border-radius:6px;padding:8px;font-size:13px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:12px}.st-supported{color:var(--ok)}.st-not_found,.st-contradicted{color:var(--bad)}
pre.ev{white-space:pre-wrap;max-height:220px;overflow:auto;font-size:12px;border:1px solid var(--line);border-radius:6px;padding:8px;margin:4px 0 10px}
details summary{cursor:pointer;color:var(--acc)}
"""
JS = """
const a=document.getElementById('arm'),d=document.getElementById('dis'),s=document.getElementById('san');
function go(){let n=0;document.querySelectorAll('.card[data-arm]').forEach(c=>{const show=(!a.value||c.dataset.arm===a.value)&&(!d.checked||c.dataset.dis==='1')&&(s.checked||c.dataset.san==='0');c.hidden=!show;if(show)n++});document.getElementById('n').textContent=n+' cases'}
[a,d,s].forEach(x=>x.addEventListener('change',go));go();
"""


def fmt(v):
    if v is None:
        return "—"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, float):
        return f"{v:.2f}"
    return str(v)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--run", required=True)
    p.add_argument("--judges", required=True)
    p.add_argument("--out", default="review.html")
    a = p.parse_args()
    names = a.judges.split(",")
    base = os.path.join(ROOT, "results", a.run, "judge")
    J = {}
    for nm in names:
        for line in open(os.path.join(base, nm, "judgments.jsonl"), encoding="utf-8"):
            r = json.loads(line)
            if r["ok"]:
                if r.get("rubric", "v1") == "v1":
                    r["metrics"] = judge.metrics(r["judgment"])  # recompute with current attribution rules
                J.setdefault((r["arm"], r["id"], r.get("sanity")), {})[nm] = r
    v2 = any(r.get("rubric") == "v2" for d in J.values() for r in d.values())
    fields = FIELDS_V2 if v2 else FIELDS
    cons_all = {}
    cpath = os.path.join(ROOT, "results", "constraints.json")
    if v2 and os.path.exists(cpath):
        cons_all = json.load(open(cpath, encoding="utf-8"))
    keys = sorted((k for k in J if len(J[k]) == len(names)),
                  key=lambda k: (k[2] is not None, k[1], ARMS.index(k[0]) if k[0] in ARMS else 9, k[2] or ""))
    e = html.escape

    # summary
    real = [k for k in keys if k[2] is None]
    agree_rows = []
    for f, label in fields:
        if f in ("grounded_rate", "evidence_constraint_score", "answer_constraint_score"):
            continue
        vals = [[J[k][nm]["metrics"][f] for nm in names] for k in real]
        ag = sum(1 for v in vals if len(set(map(str, v))) == 1)
        agree_rows.append(f"<tr><td>{e(label)}</td><td>{ag}/{len(vals)}</td></tr>")
    arm_rows = []
    for arm in ARMS:
        ks = [k for k in real if k[0] == arm]
        if not ks:
            continue
        cells = []
        for f in ("usefulness", "answer_full_match", "grounded_rate"):  # same keys in v1 and v2
            per = []
            for nm in names:
                v = [J[k][nm]["metrics"][f] for k in ks if J[k][nm]["metrics"][f] is not None]
                per.append(f"{sum(v) / len(v):.2f}" if v else "—")
            cells.append(" | ".join(per))
        oc = collections.Counter(J[k][names[0]]["metrics"]["outcome"] for k in ks)
        arm_rows.append(f"<tr><td>{e(arm)}</td><td>{len(ks)}</td>" + "".join(f"<td>{c}</td>" for c in cells) +
                        f"<td class=mut>{e(', '.join(f'{o} {n}' for o, n in oc.most_common()))}</td></tr>")

    parts = [f"<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
             f"<title>Judge pilot review</title><style>{CSS}</style></head><body>",
             f"<header><h1>Judge pilot · {e(a.run)}</h1><select id=arm><option value=''>All arms</option>" +
             "".join(f"<option>{x}</option>" for x in ARMS) +
             "</select><label><input type=checkbox id=dis> disagreements only</label>"
             "<label><input type=checkbox id=san checked> show sanity cases</label><span id=n class=mut></span></header><main>",
             f"<p class=mut>Judges: {' vs '.join(e(n) for n in names)}. Highlighted rows are fields where they disagree. "
             "Evidence excerpts are the items either judge cited (first 2,500 characters each).</p>",
             "<div class=grid><div><h2>Agreement on real cases</h2><table><tr><th>Field</th><th>Agree</th></tr>" +
             "".join(agree_rows) + "</table></div><div><h2>By arm (judge 1 | judge 2)</h2><table><tr><th>Arm</th><th>n</th>"
             "<th>Usefulness</th><th>Full match</th><th>Grounded</th><th>Outcomes (judge 1)</th></tr>" +
             "".join(arm_rows) + "</table></div></div>"]

    traj_cache = {}
    for k in keys:
        arm, qid, san = k
        recs = J[k]
        r0 = recs[names[0]]
        tpath = os.path.join(ROOT, r0["trajectory"])
        if tpath not in traj_cache:
            traj_cache[tpath] = json.load(open(tpath, encoding="utf-8"))
        t = traj_cache[tpath]
        items = {it["id"]: it for it in (judge.evidence_items(t)[0] if arm != "claude" else [])}
        answer = t["final_answer"]["text"] if san is None else {"empty": "", "dont_know": "I don't know."}.get(san, "(an answer to a different query)")
        dis_any = False
        rows = []
        for f, label in fields:
            vals = [recs[nm]["metrics"].get(f) for nm in names]
            dis = len(set(fmt(v) for v in vals)) > 1
            dis_any |= dis and f not in ("grounded_rate", "evidence_constraint_score", "answer_constraint_score",
                                         "usefulness_judge")
            rows.append(f"<tr class={'dis' if dis else ''}><td>{e(label)}</td>" +
                        "".join(f"<td>{e(fmt(v))}</td>" for v in vals) + "</tr>")
        ctable = ""
        cons = (cons_all.get(qid) or {}).get("constraints") or []
        if v2 and cons:
            def st(nm, layer, cid):
                key = "evidence_constraints" if layer == "evidence" else "answer_constraints"
                return next((x["status"] for x in recs[nm]["judgment"][layer][key] if x["id"] == cid), "—")
            crow = []
            for c in cons:
                cells = [f"{st(nm, 'evidence', c['id'])} / {st(nm, 'answer', c['id'])}" for nm in names]
                crow.append(f"<tr class={'dis' if len(set(cells)) > 1 else ''}><td>{e(c['id'])} {e(c['type'])}: {e(c['text'])}</td>"
                            + "".join(f"<td>{e(x)}</td>" for x in cells) + "</tr>")
            ctable = ("<table><tr><th>Constraint (evidence / answer)</th>" + "".join(f"<th>{e(n)}</th>" for n in names)
                      + "</tr>" + "".join(crow) + "</table>")
        notes = []
        for nm in names:
            jd = recs[nm]["judgment"]
            claims = "".join(f"<tr><td>{e(c['claim'])}</td><td>{e(c['kind'])}</td><td class=st-{e(c['status'])}>{e(c['status'])}</td>"
                             f"<td>{e(', '.join(c['evidence_ids']))}</td></tr>" for c in jd["grounding"]["claims"])
            notes.append(f"<div><b>{e(nm)}</b><div class=mut>Evidence: {e(jd['evidence']['notes'])}</div>"
                         f"<div class=mut>Answer: {e(jd['answer']['notes'])}</div><div class=mut>Grounding: {e(jd['grounding']['notes'])}</div>"
                         f"<details><summary>{len(jd['grounding']['claims'])} claims</summary><table><tr><th>Claim</th><th>Kind</th><th>Status</th><th>Evidence</th></tr>{claims}</table></details></div>")
        cited = []
        for nm in names:
            jd = recs[nm]["judgment"]
            ev_ids = jd["evidence"].get("best_evidence") or jd["evidence"].get("evidence_offer_ids") or []
            cited += ev_ids + [i for c in jd["grounding"]["claims"] for i in c["evidence_ids"]]
        cited = [i for i in dict.fromkeys(cited) if i in items][:8]
        ev_html = "".join(f"<div class=mut>{e(i)} · {e(items[i]['tool'])} · input {e(items[i]['input'][:200])}</div>"
                          f"<pre class=ev>{e(items[i]['text'][:2500])}</pre>" for i in cited)
        parts.append(
            f"<div class=card data-arm='{e(arm)}' data-dis='{1 if dis_any else 0}' data-san='{1 if san else 0}'>"
            f"<span class=tag>{e(qid)}</span><span class=tag>{e(arm)}</span><span class=tag>{e(r0['stratum'] or '')}</span>"
            + (f"<span class='tag s'>sanity: {e(san)}</span>" if san else "") +
            f"<span class=mut>{len(items)} evidence items</span>"
            f"<div class=q>{e(t['row']['query'])}</div>"
            f"<details><summary>Answer</summary><div class=ans>{e(answer or '(empty)')}</div></details>"
            f"<table><tr><th>Field</th>" + "".join(f"<th>{e(n)}</th>" for n in names) + "</tr>" + "".join(rows) + "</table>"
            + ctable +
            f"<div class=grid>{''.join(notes)}</div>"
            + (f"<details><summary>Evidence cited by the judges ({len(cited)})</summary>{ev_html}</details>" if cited else "")
            + "</div>")
    parts.append(f"</main><script>{JS}</script></body></html>")
    out = os.path.join(base, a.out)
    open(out, "w", encoding="utf-8").write("".join(parts))
    print("wrote", os.path.relpath(out, ROOT))


if __name__ == "__main__":
    main()
