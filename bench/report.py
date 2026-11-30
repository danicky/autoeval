"""Summarize a benchmark run.

  python3 bench/report.py --run search-sample15

Writes results/<run>-report.md (summary) and results/<run>-review.html
(side-by-side output for reading / judging). These are operational metrics:
coverage, latency, cost, overlap. They are not a quality score.
"""
import argparse
import collections
import html
import itertools
import json
import os
import sys
from urllib.parse import urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ORDER = ("claude", "claude+websearch", "claude+firecrawl", "claude+exa", "claude+parallel",
         "firecrawl", "exa", "parallel")


def load(path):
    best = {}
    for line in open(path, encoding="utf-8"):
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r["vendor"] == "firecrawl" and r["mode"] == "answer" and "agent_credits" not in r["meta"]:
            d = r.get("raw") if isinstance(r.get("raw"), dict) else {}
            c, alex = d.get("creditsUsed"), ((d.get("exchange") or {}).get("creditsUsed") or 0)
            r["meta"]["agent_credits"] = None if c is None else max(0, c - alex)
            r["meta"]["free_run"] = c is None or r["meta"]["agent_credits"] == 0
        k = (r["vendor"], r["id"], r.get("repeat", 0))
        # latest successful record wins; otherwise latest attempt
        if k not in best or r.get("ok") or not best[k].get("ok"):
            best[k] = r
    return list(best.values())


def pct(xs, q):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    return xs[min(len(xs) - 1, max(0, round(q / 100 * len(xs) + 0.5) - 1))]


def dom(u):
    try:
        h = urlparse(u).netloc.lower()
    except ValueError:
        return None
    return h[4:] if h.startswith("www.") else h or None


def norm_url(u):
    try:
        p = urlparse(u)
    except ValueError:
        return u
    return (dom(u) or "") + p.path.rstrip("/")


def links(r):
    return [x["url"] for x in (r["results"] or r["citations"] or []) if x.get("url")]


def jacc(a, b):
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if (a | b) else None


def secs(ms):
    return "—" if ms is None else (f"{ms / 1000:.1f}s" if ms >= 1000 else f"{ms}ms")


def money(x):
    return "—" if x is None else f"${x:.4f}" if x < 1 else f"${x:.2f}"


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    out += ["| " + " | ".join(str(c) for c in row) + " |" for row in rows]
    return "\n".join(out)


def build_md(run, recs):
    mode = recs[0]["mode"]
    vend = [v for v in ORDER if any(r["vendor"] == v for r in recs)]
    byv = {v: [r for r in recs if r["vendor"] == v] for v in vend}
    ids = sorted({r["id"] for r in recs})
    reps = sorted({r.get("repeat", 0) for r in recs})
    L = [f"# Benchmark report: `{run}`", "",
         f"Mode **{mode}**, {len(ids)} queries × {len(reps)} repeat(s), arms: {', '.join(vend)}.", "",
         "> Operational metrics only (coverage, latency, cost, overlap). Not a quality score: "
         f"read `{run}-review.html` or run a judging pass for that.", ""]

    L += ["## Settings", ""]
    for v in vend:
        L.append(f"- **{v}**: `{json.dumps(byv[v][0].get('settings'))}`")
    L.append("")

    unit = "results" if mode == "search" else "citations"
    rows = []
    for v in vend:
        rs = byv[v]
        ok = [r for r in rs if r["ok"]]
        lat = [r["latency_ms"] for r in ok]
        costs = [r["cost_usd"] for r in rs if r["cost_usd"] is not None]
        n_links = [len(links(r)) for r in ok]
        basis = sorted({r["cost_basis"] for r in rs if r.get("cost_basis")})
        rows.append([v, f"{len(ok)}/{len(rs)}", secs(pct(lat, 50)), secs(pct(lat, 90)),
                     money(sum(costs)) if costs else "—",
                     money(sum(costs) / len(costs)) if costs else "—",
                     f"{mean(n_links):.1f}" if n_links else "—",
                     f"{sum(1 for n in n_links if n) / len(ok):.0%}" if ok else "—",
                     ", ".join(basis)])
    L += ["## By vendor", "",
          table(["vendor", "ok", "p50", "p90", "total cost", "cost/query", f"avg {unit}",
                 f"≥1 {unit[:-1]}", "cost basis"], rows), ""]
    if any("firecrawl" in r["vendor"] for r in recs):
        L.append("Firecrawl USD is converted from credits at the `--fc-usd-per-credit` rate "
                 "(default $0.00099, Standard plan). On Hobby it is ~3.8× higher.")
        L.append("")

    if mode == "answer":
        rows = []
        for v in vend:
            ok = [r for r in byv[v] if r["ok"]]
            alen = mean([len(r["answer"] or "") for r in ok])
            extra = ""
            if v == "firecrawl":
                used = [r for r in ok if (r["meta"].get("alexandria_paid_calls") or 0) > 0]
                extra = f"{len(used)}/{len(ok)} runs used Alexandria providers"
                billed = [r["meta"]["agent_credits"] for r in ok
                          if not r["meta"].get("free_run") and r["meta"].get("agent_credits")]
                free = sum(1 for r in ok if r["meta"].get("free_run"))
                alex = mean([r["meta"].get("alexandria_credits") or 0 for r in ok]) or 0
                if free:
                    extra += f"; {free} free daily runs (cost understated)"
                if billed:
                    per_run = mean(billed) + alex
                    rate = next((r["cost_usd"] / r["meta"]["credits"] for r in ok
                                 if r["meta"].get("credits") and r["cost_usd"] is not None), None)
                    extra += (f"; billed runs avg {mean(billed):.0f} agent credits + {alex:.1f} Alexandria"
                              f" ≈ {per_run:.0f} credits/query" +
                              (f" (~{money(per_run * rate)})" if rate else ""))
                skipped = {p for r in ok for p in (r["meta"].get("skipped_providers") or [])}
                if skipped:
                    extra += f"; skipped providers: {', '.join(sorted(map(str, skipped)))}"
            elif v == "parallel":
                extra = f"avg {mean([r['meta'].get('web_search_calls') for r in ok]) or 0:.1f} web searches/answer"
            rows.append([v, f"{alen:.0f}" if alen else "—", extra])
        L += ["## Answer shape", "", table(["vendor", "avg answer chars", "notes"], rows), ""]

    if mode == "agent":
        rows = []
        for v in vend:
            ok = [r for r in byv[v] if r["ok"]]
            if not ok:
                rows.append([v] + ["—"] * 9)
                continue
            m = [r["meta"] for r in ok]
            tok = lambda k: mean([x["tokens"].get(k, 0) for x in m])
            cache_share = mean([x["tokens"]["cache_read"] / max(1, x["tokens"]["input"] + x["tokens"]["cache_read"]
                                + x["tokens"]["cache_write"]) for x in m])
            lat = [c["latency_s"] for x in m for c in x["tool_calls"]
                   if c.get("latency_s") is not None and not c.get("caller")]
            rows.append([
                v, f"{mean([len(x['tool_calls']) for x in m]):.1f}",
                sum(x["tool_errors"] for x in m), sum(x.get("nested_calls", 0) for x in m),
                secs(round(pct(lat, 50) * 1000)) if lat else "—",
                f"{(tok('input') + tok('cache_read') + tok('cache_write')) / 1000:.0f}k",
                f"{cache_share:.0%}" if cache_share is not None else "—",
                f"{tok('output') / 1000:.1f}k", f"{tok('thinking') / 1000:.1f}k",
                money(mean([x["claude_usd"] for x in m])), money(mean([x["vendor_usd_est"] for x in m])),
                sum(x["vendor_unpriced_calls"] for x in m),
                sum(len(x.get("harness_interventions") or []) for x in m),
                sum(1 for x in m if x["fallback"]), sum(1 for x in m if x.get("truncated"))])
        L += ["## Agent behaviour (per successful query)", "",
              "Claude cost is computed from token usage at list price. Vendor cost is an estimate from "
              "tool-call counts at list price (Firecrawl uses reported credits where the tool result "
              "includes them); unpriced calls are counted but not costed. Tool latency is measured "
              "from the stream (tool call finished → result started) for direct calls only; calls nested "
              "inside code execution (built-in web search) are timed as part of that call. Harness interventions are "
              "resumed paused turns and replies to calls of tools that do not exist.", "",
              table(["arm", "tool calls", "tool errors", "nested", "tool latency p50", "tokens read",
                     "cached", "output tok", "thinking tok", "Claude $", "vendor $ (est)",
                     "unpriced calls", "interventions", "fallbacks", "truncated"], rows), ""]
        for v in vend:
            c = collections.Counter(n for r in byv[v] if r["ok"] for n in
                                    (x["name"] for x in r["meta"]["tool_calls"]))
            if c:
                L.append(f"- **{v}** tools used: " + ", ".join(f"{n} ({k})" for n, k in c.most_common()))
            okv = [r for r in byv[v] if r["ok"]]
            if v == "claude+firecrawl":
                used = sum(1 for r in okv if any(x["name"] == "alexandria_library_read"
                                                 for x in r["meta"]["tool_calls"]))
                L.append(f"  - {used}/{len(okv)} queries called `alexandria_library_read` (Alexandria providers)")
                prov = collections.Counter(f"{a.get('provider')}/{a.get('capability')}" for r in okv
                                           for x in r["meta"]["tool_calls"] for a in (x.get("alexandria") or []))
                if prov:
                    L.append("  - provider/capability: " + ", ".join(f"`{k}` ({n})" for k, n in prov.most_common(12)))
            if v == "claude+parallel":
                vert = collections.Counter(str((x.get("parallel_vertical") or {}).get("id")) for r in okv
                                           for x in r["meta"]["tool_calls"] if x.get("parallel_vertical"))
                if vert:
                    L.append("  - verticals: " + ", ".join(f"`{k}` ({n})" for k, n in vert.most_common(12)))
            inv = collections.Counter(t for r in okv for t in (r["meta"].get("invented_tools") or []))
            if inv:
                L.append("  - invented (nonexistent) tools: " + ", ".join(f"`{k}` ({n})" for k, n in inv.most_common()))
        L.append("")

    strata = sorted({r["stratum"] for r in recs})
    rows = []
    for s in strata:
        for v in vend:
            rs = [r for r in byv[v] if r["stratum"] == s]
            ok = [r for r in rs if r["ok"]]
            if not rs:
                continue
            rows.append([s, v, f"{len(ok)}/{len(rs)}", secs(pct([r["latency_ms"] for r in ok], 50)),
                         f"{mean([len(links(r)) for r in ok]):.1f}" if ok else "—"])
    L += ["## By stratum (`tool` column)", "",
          "`alexandria_library_read` rows were originally answered by structured commerce providers; "
          "compare those separately from the web search/scrape rows.", "",
          table(["stratum", "vendor", "ok", "p50", f"avg {unit}"], rows), ""]

    if len(vend) > 1:
        byq = collections.defaultdict(dict)
        for r in recs:
            if r["ok"]:
                byq[(r["id"], r.get("repeat", 0))][r["vendor"]] = r
        rows = []
        for a, b in itertools.combinations(vend, 2):
            both = [q for q in byq.values() if a in q and b in q]
            ju = mean([jacc(map(norm_url, links(q[a])), map(norm_url, links(q[b]))) for q in both])
            jd = mean([jacc(filter(None, map(dom, links(q[a]))), filter(None, map(dom, links(q[b]))))
                       for q in both])
            rows.append([f"{a} ↔ {b}", len(both), "—" if ju is None else f"{ju:.2f}",
                         "—" if jd is None else f"{jd:.2f}"])
        L += [f"## Overlap of {unit} (mean Jaccard per query)", "",
              "Low overlap means the vendors are surfacing different sources, which is where the "
              "quality review should focus.", "",
              table(["pair", "queries", "URL overlap", "domain overlap"], rows), ""]

    L += [f"## Top domains in {unit}", ""]
    for v in vend:
        c = collections.Counter(d for r in byv[v] if r["ok"] for d in map(dom, links(r)) if d)
        L.append(f"- **{v}** ({len(c)} distinct): " +
                 ", ".join(f"{d} ({n})" for d, n in c.most_common(8)))
    L.append("")

    errs = [r for r in recs if not r["ok"]]
    if errs:
        L += ["## Failures", "", table(["vendor", "id", "error"],
              [[r["vendor"], r["id"], (r["error"] or "").replace("|", "\\|")[:160]] for r in errs[:40]]), ""]
    return "\n".join(L)


CSS = """
:root{--bg:#fbfaf8;--fg:#1d1c1a;--mut:#6b6862;--card:#ffffff;--line:#e4e1da;--acc:#9a4a26;--ok:#2f7a4a;--err:#b3261e}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){--bg:#171614;--fg:#ecebe7;--mut:#a3a09a;--card:#201f1c;--line:#34322e;--acc:#e08a5c;--ok:#6cc08a;--err:#f28b82}}
:root[data-theme="dark"]{--bg:#171614;--fg:#ecebe7;--mut:#a3a09a;--card:#201f1c;--line:#34322e;--acc:#e08a5c;--ok:#6cc08a;--err:#f28b82}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 -apple-system,system-ui,sans-serif}
header{position:sticky;top:0;background:var(--bg);border-bottom:1px solid var(--line);padding:12px 16px;z-index:1;display:flex;gap:12px;flex-wrap:wrap;align-items:center}
h1{font-size:16px;margin:0 12px 0 0}input,select{font:inherit;padding:5px 8px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--fg)}
main{padding:16px;max-width:1500px;margin:0 auto}.q{margin:0 0 28px}.qh{margin:0 0 8px}.qh b{font-size:15px}
.tag{display:inline-block;font-size:12px;color:var(--mut);border:1px solid var(--line);border-radius:10px;padding:0 8px;margin-right:6px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:12px}
.col{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px;min-width:0}
.col h3{margin:0 0 6px;font-size:13px;text-transform:uppercase;letter-spacing:.04em;color:var(--acc)}
.m{font-size:12px;color:var(--mut);margin-bottom:8px}.err{color:var(--err)}.ans{white-space:pre-wrap;margin:0 0 8px;overflow-wrap:anywhere}
ol{margin:0;padding-left:20px}li{margin:0 0 6px;overflow-wrap:anywhere}a{color:var(--acc)}.sn{color:var(--mut);font-size:12px}
"""

JS = """
const f=document.getElementById('f'),s=document.getElementById('s');
function go(){const t=f.value.toLowerCase(),st=s.value;let n=0;document.querySelectorAll('.q').forEach(q=>{
const show=(!st||q.dataset.s===st)&&(!t||q.textContent.toLowerCase().includes(t));q.hidden=!show;if(show)n++});
document.getElementById('n').textContent=n+' shown'}f.oninput=go;s.onchange=go;go();
"""


def build_html(run, recs):
    e = html.escape
    mode = recs[0]["mode"]
    vend = [v for v in ORDER if any(r["vendor"] == v for r in recs)]
    byq = collections.defaultdict(dict)
    for r in recs:
        byq[(r["id"], r.get("repeat", 0))][r["vendor"]] = r
    multi = len({k[1] for k in byq}) > 1
    strata = sorted({r["stratum"] for r in recs})
    parts = [f"<!doctype html><html lang=en><head><meta charset=utf-8>"
             f"<meta name=viewport content='width=device-width,initial-scale=1'>"
             f"<title>Benchmark review</title><style>{CSS}</style></head><body>",
             f"<header><h1>{e(run)} · {e(mode)}</h1><input id=f placeholder='Filter text…'>"
             f"<select id=s><option value=''>All strata</option>" +
             "".join(f"<option>{e(s)}</option>" for s in strata) +
             "</select><span id=n class=m></span></header><main>"]
    for qid, rep in sorted(byq):
        q = byq[(qid, rep)]
        any_r = next(iter(q.values()))
        parts.append(f"<section class=q data-s='{e(any_r['stratum'] or '')}'><div class=qh>"
                     f"<span class=tag>{e(qid)}{f' · r{rep}' if multi else ''}</span><span class=tag>{e(any_r['stratum'] or '')}</span>"
                     f"<span class=tag>{e(any_r['intent'] or '')}</span><span class=tag>{e(any_r['language'] or '')}</span>"
                     f"<br><b>{e(any_r['query'])}</b></div><div class=grid>")
        for v in vend:
            r = q.get(v)
            parts.append(f"<div class=col><h3>{v}</h3>")
            if not r:
                parts.append("<div class=m>not run</div></div>")
                continue
            parts.append(f"<div class=m>{secs(r['latency_ms'])} · {money(r['cost_usd'])}"
                         + (f" · {r['meta'].get('alexandria_paid_calls')} Alexandria calls"
                            if r["meta"].get("alexandria_paid_calls") else "")
                         + (" · free daily run" if r["meta"].get("free_run") else "") + "</div>")
            calls = r["meta"].get("tool_calls") or []
            if r["mode"] == "agent":
                tk = r["meta"].get("tokens") or {}
                parts.append(f"<div class=m>Claude {money(r['meta'].get('claude_usd'))} + vendor "
                             f"{money(r['meta'].get('vendor_usd_est'))} est · "
                             f"{(tk.get('input') or 0) / 1000:.0f}k in / {(tk.get('output') or 0) / 1000:.1f}k out</div>")
            if calls:
                items_html = "".join(
                    f"<li><code>{e(c['name'])}</code>{' <span class=err>error</span>' if c.get('is_error') else ''} "
                    f"<span class=sn>{e(c['input'] if isinstance(c['input'], str) else json.dumps(c['input'], ensure_ascii=False))[:220]}</span></li>"
                    for c in calls)
                parts.append(f"<details class=m><summary>{len(calls)} tool calls</summary><ol>{items_html}</ol></details>")
            if not r["ok"]:
                parts.append(f"<div class=err>{e(r['error'] or 'failed')}</div></div>")
                continue
            if r["answer"]:
                parts.append(f"<p class=ans>{e(r['answer'])}</p>")
            items = r["results"] or r["citations"]
            if items:
                parts.append("<ol>")
                for x in items[:10]:
                    u = x.get("url") or ""
                    safe = u if u.startswith(("http://", "https://")) else "#"
                    meta = " · ".join(filter(None, [dom(u), (x.get("published") or "")[:10]]))
                    sn = f"<div class=sn>{e((x.get('snippet') or '')[:260])}</div>" if x.get("snippet") else ""
                    parts.append(f"<li><a href='{e(safe)}' target=_blank rel=noopener>"
                                 f"{e(x.get('title') or u)}</a> <span class=sn>{e(meta)}</span>{sn}</li>")
                parts.append("</ol>")
            parts.append("</div>")
        parts.append("</div></section>")
    parts.append(f"</main><script>{JS}</script></body></html>")
    return "".join(parts)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run", required=True)
    a = p.parse_args()
    path = os.path.join(ROOT, "results", f"{a.run}.jsonl")
    if not os.path.exists(path):
        sys.exit(f"no results at {path}")
    recs = load(path)
    if not recs:
        sys.exit("no records")
    md = build_md(a.run, recs)
    md_path = os.path.join(ROOT, "results", f"{a.run}-report.md")
    html_path = os.path.join(ROOT, "results", f"{a.run}-review.html")
    open(md_path, "w", encoding="utf-8").write(md + "\n")
    open(html_path, "w", encoding="utf-8").write(build_html(a.run, recs))
    print(md)
    print(f"\nwrote {md_path}\nwrote {html_path}")


if __name__ == "__main__":
    main()
