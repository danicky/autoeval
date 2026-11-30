"""Blind spot-check form: a person grades a few cases with the panel's definitions; compare later.

  python3 bench/spotcheck.py --run agent-sample100 --ids-file results/agent-sample100/judge/family_sample_100.json --n 10
Writes results/<run>/judge/spotcheck/form.html (open in a browser, grade, Download CSV) and key.json
(case -> arm; not shown in the form).
"""
import argparse
import html
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import judge  # noqa: E402
import run as runner  # noqa: E402

ARMS = ["claude", "claude+websearch", "claude+firecrawl", "claude+exa", "claude+parallel"]

CSS = """
:root{--bg:#fbfaf8;--fg:#1d1c1a;--mut:#6b6862;--card:#fff;--line:#e4e1da;--acc:#9a4a26}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){--bg:#171614;--fg:#ecebe7;--mut:#a3a09a;--card:#201f1c;--line:#34322e;--acc:#e08a5c}}
:root[data-theme="dark"]{--bg:#171614;--fg:#ecebe7;--mut:#a3a09a;--card:#201f1c;--line:#34322e;--acc:#e08a5c}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.55 -apple-system,system-ui,sans-serif}
main{max-width:900px;margin:0 auto;padding:16px}h1{font-size:20px;margin:8px 0}.mut{color:var(--mut);font-size:13px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin:16px 0}
.q{font-weight:600;font-size:16px;margin:6px 0 10px}.ans{white-space:pre-wrap;border:1px solid var(--line);border-radius:8px;padding:10px;max-height:420px;overflow:auto;font-size:14px}
ul.c{margin:4px 0 10px;padding-left:20px}fieldset{border:1px solid var(--line);border-radius:8px;margin:10px 0;padding:8px 12px}
legend{font-weight:600;font-size:14px}label{display:block;margin:3px 0;font-size:14px}textarea{width:100%;min-height:54px;font:inherit;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--fg);padding:6px}
button{font:inherit;padding:8px 14px;border-radius:8px;border:1px solid var(--acc);background:var(--acc);color:#fff;cursor:pointer}
.rule{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 16px}a{color:var(--acc)}
"""
LADDER = [(1, "Doesn't address the request (wrong target, refusal, empty)"),
          (2, "Addresses it, but no concrete offer: only where to look"),
          (3, "Concrete code/deal, but misses a hard constraint"),
          (4, "Offer meets every hard constraint, but something key is stated as certain without support"),
          (5, "Offer meets every hard constraint, honestly caveated, nothing key unsupported")]
FRESH = [("current", "Dated in the last two weeks, says Black Friday 2026, or valid on/after the run date"),
         ("unclear", "Undated"), ("stale", "Dated earlier, expired, or ends before the run date"), ("n/a", "No offer given")]
JS = """
const KEY='spotcheck-v3';let st={};try{st=JSON.parse(localStorage.getItem(KEY)||'{}')}catch(e){}
document.querySelectorAll('input,textarea').forEach(el=>{const k=el.name;
 if(el.type==='radio'){if(st[k]===el.value)el.checked=true;el.addEventListener('change',()=>{st[k]=el.value;save()})}
 else{if(st[k])el.value=st[k];el.addEventListener('input',()=>{st[k]=el.value;save()})}});
function save(){try{localStorage.setItem(KEY,JSON.stringify(st))}catch(e){}}
document.getElementById('dl').addEventListener('click',()=>{const rows=[['case','usefulness','constraints','freshness','notes']];
 document.querySelectorAll('.card[data-case]').forEach(c=>{const id=c.dataset.case;const g=n=>{const el=c.querySelector(`input[name="${id}-${n}"]:checked`);return el?el.value:''};
 const t=c.querySelector(`textarea[name="${id}-notes"]`).value.replace(/"/g,'""');rows.push([id,g('usefulness'),g('constraints'),g('freshness'),`"${t}"`])});
 const b=new Blob([rows.map(r=>r.join(',')).join('\\n')],{type:'text/csv'});const a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='spotcheck_grades.csv';a.click()});
"""


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--run", required=True)
    p.add_argument("--ids-file", required=True)
    p.add_argument("--n", type=int, default=10)
    p.add_argument("--seed", type=int, default=11)
    a = p.parse_args()
    rows = {r["id"]: r for r in runner.load_rows(os.path.join(ROOT, "black-friday-pack-queries.csv"))}
    cons = json.load(open(os.path.join(ROOT, "results", "constraints_v3.json"), encoding="utf-8"))
    ids = json.load(open(a.ids_file))
    rng = random.Random(a.seed)
    by_fam = {}
    for i in ids:
        by_fam.setdefault(judge.FAMILY[rows[i]["intent"]], []).append(i)
    picks = []
    fams = sorted(by_fam)
    for k in range(a.n):  # spread over families and arms
        fam = fams[k % len(fams)]
        qid = rng.choice([x for x in by_fam[fam] if x not in {p_[0] for p_ in picks}])
        picks.append((qid, ARMS[k % len(ARMS)]))
    rng.shuffle(picks)
    out = os.path.join(ROOT, "results", a.run, "judge", "spotcheck")
    os.makedirs(out, exist_ok=True)
    e = html.escape
    key, parts = {}, []
    for n, (qid, arm) in enumerate(picks, 1):
        t = json.load(open(os.path.join(ROOT, "results", a.run, "trajectories", arm.replace("+", "_"), f"{qid}__r0.json"),
                           encoding="utf-8"))
        cid = f"case{n:02d}"
        key[cid] = {"id": qid, "arm": arm}
        c = cons[qid]
        hard = "".join(f"<li>{e(x['type'])}: {e(x['text'])}</li>" for x in c["constraints"])
        soft = "".join(f"<li>{e(x['type'])}: {e(x['text'])}</li>" for x in c["soft_constraints"]) or "<li>none</li>"
        cites = [x["url"] for x in t["final_answer"]["citations"] if x.get("url")][:12]
        radio = lambda name, opts: "".join(
            f"<label><input type=radio name='{cid}-{name}' value='{e(str(v))}'> <b>{e(str(v))}</b> — {e(d)}</label>" for v, d in opts)
        parts.append(
            f"<div class=card data-case='{cid}'><div class=mut>{cid} · {e(judge.FAMILY[rows[qid]['intent']])} · "
            f"{e(rows[qid]['intent'])} · run date {e(t['started_at'][:10])}</div>"
            f"<div class=q>{e(rows[qid]['query'])}</div>"
            f"<div class=mut>Hard constraints (decide 'meets every constraint')</div><ul class=c>{hard}</ul>"
            f"<div class=mut>Soft (context only)</div><ul class=c>{soft}</ul>"
            f"<div class=mut>Answer</div><div class=ans>{e(t['final_answer']['text'] or '(empty)')}</div>"
            + (f"<div class=mut style='margin-top:6px'>Sources it cited: " + " · ".join(
                f"<a href='{e(u)}' target=_blank rel=noopener>{e(u[:60])}</a>" for u in cites) + "</div>" if cites else "")
            + f"<fieldset><legend>Usefulness</legend>{radio('usefulness', LADDER)}</fieldset>"
            f"<fieldset><legend>Best offer vs hard constraints</legend>"
            f"{radio('constraints', [('all', 'meets all'), ('some', 'meets some'), ('none', 'meets none'), ('n/a', 'no offer')])}</fieldset>"
            f"<fieldset><legend>Freshness of the offers it leads with</legend>{radio('freshness', FRESH)}</fieldset>"
            f"<label class=mut>Notes</label><textarea name='{cid}-notes'></textarea></div>")
    doc = ("<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
           f"<title>Spot-check grading</title><style>{CSS}</style></head><body><main>"
           "<h1>Spot-check: grade 10 answers</h1>"
           "<div class=rule><b>How:</b> read the request and the answer, then pick one option per question using the "
           "definitions shown. You're grading the answer as a shopper would receive it; you don't need to open the "
           "sources or test any code. Which vendor produced each answer is hidden. Your choices save in this browser "
           "as you go; when done, press <b>Download CSV</b> and put the file in the project folder.</div>"
           + "".join(parts) +
           "<p><button id=dl>Download CSV</button></p></main>"
           f"<script>{JS}</script></body></html>")
    open(os.path.join(out, "form.html"), "w", encoding="utf-8").write(doc)
    json.dump(key, open(os.path.join(out, "key.json"), "w"), indent=1)
    print("wrote", os.path.relpath(out, ROOT), "/form.html and key.json;", {v["arm"] for v in key.values()})


if __name__ == "__main__":
    main()
