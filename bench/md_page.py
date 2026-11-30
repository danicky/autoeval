"""Render results/agent-sample100/analysis/competitor_analysis.md as a styled HTML page.

Handles the markdown subset the write-ups use (headings, paragraphs, tables, numbered items with nested bullets,
bullets, bold/italic/code). Re-run after editing the .md:  python3 bench/md_page.py
"""
import html, re, sys

SRC = "results/agent-sample100/analysis/competitor_analysis.md"
OUT = "results/agent-sample100/analysis/autoeval_black_friday_case_study.html"

# Nudge effects vs comparison run (SxS, ±2 scale, 100 queries): label, mean, lo, hi, verdict
NUDGES = [
    ("Coupon nudge", 0.16, 0.00, 0.31, "pos"),
    ("Breadth nudge", 0.15, 0.02, 0.28, "pos"),
]
# SxS over 500 queries: wins, ties, losses for Firecrawl (per-query judge mean beyond ±0.25), then mean score
LEADS = [("Exa", 236, 49, 215, "+0.11"), ("Parallel", 266, 48, 186, "+0.21"),
         ("Claude web search", 316, 44, 140, "+0.46")]
# SxS average score per competitor with 95% bootstrap CI (500 queries)
SCORES = [("Exa", 0.11, 0.02, 0.20), ("Parallel", 0.21, 0.12, 0.30), ("Claude web search", 0.46, 0.37, 0.54)]


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40]


def inline(s):
    s = html.escape(s, quote=False)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", s)
    s = re.sub(r"(\+\d\.\d\d)", r'<span class="num pos">\1</span>', s)
    s = re.sub(r"(−\d\.\d\d)", r'<span class="num neg">\1</span>', s)
    return s


def table(rows, cls=""):
    cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
    head, body = cells[0], [r for r in cells[1:] if not re.match(r"^:?-+:?$", r[0] or "-")]
    h = "".join(f"<th>{inline(c)}</th>" for c in head)
    b = "".join("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in r) + "</tr>" for r in body)
    return f'<div class="tablewrap"><table class="{cls}"><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table></div>'


def forest():
    """Nudge gains (filled, green) above a divider; current leads (hollow, grey) below, on one shared axis."""
    lo, hi, W, L, R = -0.4, 0.6, 640, 230, 44
    x = lambda v: L + (v - lo) / (hi - lo) * (W - L - R)
    rowh, top, gap = 32, 44, 46
    n1, n2 = len(NUDGES), len(SCORES)
    y_div = top + rowh * n1 + gap / 2
    H = top + rowh * (n1 + n2) + gap + 30
    out = [f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Gain from each nudge, and Firecrawl\'s current lead over each competitor, with 95% intervals">']
    for t in (-0.4, -0.2, 0, 0.2, 0.4, 0.6):
        cls = "axis0" if t == 0 else "grid"
        out.append(f'<line class="{cls}" x1="{x(t):.1f}" x2="{x(t):.1f}" y1="{top - 8}" y2="{H - 26}"/>')
        out.append(f'<text class="tick" x="{x(t):.1f}" y="{H - 10}" text-anchor="middle">{t:+.1f}</text>'.replace("+0.0", "0"))
    out.append(f'<text class="grp" x="0" y="{top - 14}">Gain from nudge</text>')
    out.append(f'<line class="divider" x1="0" x2="{W}" y1="{y_div:.1f}" y2="{y_div:.1f}"/>')
    out.append(f'<text class="grp" x="0" y="{y_div + 18:.1f}">Current lead, no nudge</text>')
    rows = [(lab, m, a_, b_, "pos", False) for lab, m, a_, b_, _ in NUDGES]
    rows += [(f"vs {n}", m, a_, b_, "base", True) for n, m, a_, b_ in SCORES]
    for k, (lab, m, a_, b_, v, base) in enumerate(rows):
        y = top + rowh * k + rowh / 2 + (gap if base else 0)
        out.append(f'<text class="lab" x="0" y="{y + 4:.1f}">{html.escape(lab)}</text>')
        out.append(f'<line class="ci {v}" x1="{x(a_):.1f}" x2="{x(b_):.1f}" y1="{y:.1f}" y2="{y:.1f}"/>')
        out.append(f'<circle class="dot {v}" cx="{x(m):.1f}" cy="{y:.1f}" r="6"/>')
        out.append(f'<text class="val" x="{x(b_) + 8:.1f}" y="{y + 4:.1f}">{m:+.2f}</text>')
    out.append("</svg>")
    return ('<figure class="forest">' + "".join(out) +
            '<figcaption>Top: change in Firecrawl\'s overall score (±2 scale) from each nudge, 100 queries. Bottom: Firecrawl\'s '
            'current average lead over each competitor without any nudge, 500 queries. Bars are 95% bootstrap intervals.'
            '</figcaption></figure>')


def render(md):
    lines = md.split("\n")
    title, body, toc, i = "", [], [], 0
    last_h3 = ""
    while i < len(lines):
        ln = lines[i]
        if not ln.strip():
            i += 1; continue
        if ln.startswith("# "):
            title = ln[2:].strip(); i += 1; continue
        if ln.startswith("## "):
            t = ln[3:].strip(); toc.append((slug(t), t))
            body.append(f'<h2 id="{slug(t)}">{inline(t)}</h2>'); last_h3 = t; i += 1; continue
        if ln.startswith("### "):
            last_h3 = ln[4:].strip(); body.append(f"<h3>{inline(last_h3)}</h3>"); i += 1; continue
        if ln.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append(lines[i]); i += 1
            body.append(table(rows, "nudges" if last_h3 == "Nudge experiments" else ""))
            if last_h3 == "Nudge experiments":
                pass  # chart removed from the page; forest() kept for reuse
            continue
        m = re.match(r"^(\d+b?)\. (.*)", ln)
        if m:
            items = []
            while i < len(lines):
                m = re.match(r"^(\d+b?)\. (.*)", lines[i])
                if not m: break
                num, text, subs = m.group(1), [m.group(2)], []
                i += 1
                while i < len(lines) and lines[i].startswith("   ") and not re.match(r"^(\d+b?)\. ", lines[i]):
                    s = lines[i].strip()
                    if s.startswith("- "): subs.append([s[2:]])
                    elif subs: subs[-1].append(s)
                    else: text.append(s)
                    i += 1
                sub = ("<ul>" + "".join(f"<li>{inline(' '.join(x))}</li>" for x in subs) + "</ul>") if subs else ""
                items.append(f'<li><span class="n">{num}</span><div>{inline(" ".join(text))}{sub}</div></li>')
                while i < len(lines) and not lines[i].strip() and i + 1 < len(lines) and re.match(r"^\d+b?\. ", lines[i + 1]):
                    i += 1
            cls = "items top-actions" if last_h3 == "Top actions" else "items"
            body.append(f'<ol class="{cls}">' + "".join(items) + "</ol>"); continue
        if ln.startswith("- "):
            items = []
            while i < len(lines) and (lines[i].startswith("- ") or lines[i].startswith("  ")):
                if lines[i].startswith("- "): items.append([lines[i][2:]])
                else: items[-1].append(lines[i].strip())
                i += 1
            body.append("<ul>" + "".join(f"<li>{inline(' '.join(x))}</li>" for x in items) + "</ul>"); continue
        para = []
        while i < len(lines) and lines[i].strip() and not re.match(r"^(#|\||- |\d+b?\. )", lines[i]):
            para.append(lines[i].strip()); i += 1
        cls = ' class="lead"' if para and para[0].startswith("Firecrawl outperformed") else ""
        body.append(f"<p{cls}>{inline(' '.join(para))}</p>")
    return title, toc, "\n".join(body)


CSS = """
/* Layout: landing page matching the Eval Factory page. Sticky top bar; centred hero on a fading grid;
   full-width bands with a centred 1040px container framed by hairline side rules; footer linking the two pages. */
:root {
  --bg: #f9f9f9; --surface: #ffffff; --ink: #262626; --muted: #6b6b6b; --rule: #e8e8e8;
  --accent: #fa5d19; --accent-soft: #fff1ea; --pos: #17864f; --neg: #c42b3c; --neu: #8a8a8a;
  --f-display: "Inter Tight", "Inter", "Helvetica Neue", Arial, system-ui, sans-serif;
  --f-body: "Inter", "Helvetica Neue", Arial, system-ui, sans-serif;
  --f-mono: "Geist Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
  color-scheme: light;
}
* { box-sizing: border-box }
html { scroll-behavior: smooth }
@media (prefers-reduced-motion: reduce) { html { scroll-behavior: auto } }
body { background: var(--bg); color: var(--ink); font: 15.5px/1.6 var(--f-body); margin: 0 }
body::before { content: ""; position: fixed; inset: 0 0 auto; height: env(safe-area-inset-top, 0px); z-index: 10; background: rgba(249, 249, 249, .92) }
a { color: inherit }
a:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; border-radius: 4px }
.container { max-width: 1040px; margin: 0 auto; border-inline: 1px solid var(--rule);
  padding-left: max(28px, env(safe-area-inset-left, 0px)); padding-right: max(28px, env(safe-area-inset-right, 0px)) }
@media (max-width: 1080px) { .container { border-inline: 0 } }
@media (max-width: 560px) { .container { padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)) } }
.topbar { position: sticky; top: env(safe-area-inset-top, 0px); z-index: 5; background: rgba(249, 249, 249, .92);
  backdrop-filter: saturate(1.4) blur(8px); -webkit-backdrop-filter: saturate(1.4) blur(8px); border-bottom: 1px solid var(--rule) }
.topbar .container { display: flex; align-items: center; justify-content: space-between; gap: 16px; height: 56px }
.brand { display: inline-flex; align-items: center; gap: 10px; font: 600 15px/1 var(--f-display); letter-spacing: -0.01em; text-decoration: none }
.brand .mark { width: 20px; height: 20px; border-radius: 6px; background: var(--accent); display: grid; place-items: center }
.brand .mark::after { content: ""; width: 8px; height: 8px; border-radius: 2px; background: #fff }
.toplinks { display: flex; gap: 22px; font-size: 14px; color: var(--muted) }
.toplinks a { text-decoration: none } .toplinks a:hover { color: var(--ink) }
.hero { position: relative; border-bottom: 1px solid var(--rule); overflow: hidden }
.hero::before { content: ""; position: absolute; inset: 0; pointer-events: none;
  background-image: linear-gradient(var(--rule) 1px, transparent 1px), linear-gradient(90deg, var(--rule) 1px, transparent 1px);
  background-size: 36px 36px; background-position: center top;
  -webkit-mask-image: radial-gradient(ellipse 70% 80% at 50% 30%, #000 20%, transparent 75%);
  mask-image: radial-gradient(ellipse 70% 80% at 50% 30%, #000 20%, transparent 75%) }
.hero .container { position: relative; padding-block: 64px 52px; text-align: center }
.pill { display: inline-flex; align-items: center; gap: 8px; font: 500 12.5px/1 var(--f-mono); color: var(--ink);
  background: var(--surface); border: 1px solid var(--rule); border-radius: 999px; padding: 8px 14px }
.pill .dot { width: 7px; height: 7px; border-radius: 50%; background: var(--accent) }
h1 { font: 500 clamp(28px, 4.2vw, 44px)/1.08 var(--f-display); letter-spacing: -0.03em; margin: 18px auto 20px; text-wrap: balance }
@media (min-width: 900px) { h1 { white-space: nowrap } }
h1 em { font-style: normal; color: var(--accent) }
.facts { list-style: none; padding: 0; margin: 0; display: flex; flex-wrap: wrap; justify-content: center; gap: 10px }
.facts li { font-size: 14px; color: var(--muted); background: var(--surface); border: 1px solid var(--rule); border-radius: 10px; padding: 8px 14px }
.facts b { font: 600 15px var(--f-mono); color: var(--accent); margin-right: 5px }
section.band { border-bottom: 1px solid var(--rule); scroll-margin-top: 56px }
section.band.alt { background: var(--surface) }
section.band > .container { padding-block: 52px }
section.band.alt .lead-tile, section.band.alt .score-card, section.band.alt .tablewrap, section.band.alt ol.top-actions { background: var(--bg) }
section.band.alt p.lead { background: var(--bg) }
footer .container { padding-block: 22px 32px; display: flex; flex-wrap: wrap; gap: 12px 24px; justify-content: space-between; font-size: 13.5px; color: var(--muted) }
footer a { color: var(--accent); text-decoration: none } footer a:hover { text-decoration: underline }
@media (max-width: 900px) { section.band > .container { padding-block: 44px } }
.meta { color: var(--muted); margin: 0 0 22px; max-width: 72ch }
.leads { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px }
.lead-tile { background: var(--surface); border: 1px solid var(--rule); border-radius: 12px; padding: 16px 18px }
.lead-tile .vs { font: 600 15px/1.3 var(--f-display); color: var(--ink) }
.wl { display: flex; align-items: baseline; flex-wrap: wrap; margin: 2px 0 8px }
.who { display: flex; align-items: baseline; gap: 8px; margin: 2px 0 }
.who .big { font: 600 26px/1.15 var(--f-display); color: var(--pos); font-variant-numeric: tabular-nums; min-width: 2.2em }
.who .big.lose { color: var(--neg) }
.lead-tile .bar { margin-top: 10px }
.wl .big { font: 600 28px/1.1 var(--f-display); color: var(--pos); font-variant-numeric: tabular-nums }
.wl .big.lose { color: var(--neg) }
.wl .pair { white-space: nowrap; margin-right: 12px }
.wl-lab { font-size: 13px; color: var(--muted) }
.bar { display: flex; height: 8px; border-radius: 4px; overflow: hidden; background: var(--rule); margin-bottom: 8px }
.bar span { display: block; height: 100% } .b-w { background: var(--pos) } .b-t { background: var(--neu); opacity: .45 } .b-l { background: var(--neg) }
.lead-tile .ci { font: 12px var(--f-mono); color: var(--muted) }
.leads-note { font-size: 13px; color: var(--muted); margin-top: 10px }
.leads.scores { margin-top: 0 }
.row-label .c-fc { color: var(--pos) } .row-label .c-comp { color: var(--neg) }
.row-label { font: 600 12px/1 var(--f-mono); letter-spacing: .08em; text-transform: uppercase; color: var(--muted); margin: 30px 0 10px }
.results .row-label:first-child { margin-top: 0 }
.score-card { background: var(--surface); border: 1px solid var(--rule); border-radius: 12px; padding: 14px 18px 12px }
.score-card .vs { font: 600 15px/1.3 var(--f-display); color: var(--ink) }
.sc-row { display: flex; align-items: baseline; gap: 8px; flex-wrap: wrap; margin: 4px 0 6px }
.sc-row .sig { align-self: center; margin-left: 4px }
.sc { font: 600 26px/1.15 var(--f-display); color: var(--pos); font-variant-numeric: tabular-nums }
.sc.lose { color: var(--neg) }
.sc-ci { font: 12px var(--f-mono); color: var(--muted) }
.sig { font: 600 11px/1 var(--f-mono); letter-spacing: .04em; text-transform: uppercase; color: var(--pos);
  border: 1px solid var(--pos); border-radius: 999px; padding: 4px 8px }
.sig.no { color: var(--muted); border-color: var(--rule) }
h2 { font: 500 clamp(24px, 3.2vw, 32px)/1.15 var(--f-display); letter-spacing: -0.02em; margin: 0 0 14px; text-wrap: balance }
section.band h3:first-of-type { margin-top: 26px }
h3 { font: 500 18px/1.3 var(--f-display); letter-spacing: -0.01em; margin: 30px 0 10px; color: var(--ink) }
p, li { max-width: 74ch }
p.lead { font-size: 17px; line-height: 1.55; background: var(--surface); border: 1px solid var(--rule); border-left: 3px solid var(--accent); border-radius: 10px; padding: 16px 20px; max-width: none }
strong { font-weight: 600 }
strong.good { color: var(--pos) } strong.bad { color: var(--neg) }
code { font: 13px var(--f-mono); background: var(--accent-soft); padding: 1px 5px; border-radius: 4px; overflow-wrap: anywhere }
.num { font-variant-numeric: tabular-nums; white-space: nowrap }
.num.pos { color: var(--pos) } .num.neg { color: var(--neg) }
.tablewrap { overflow-x: auto; margin: 12px 0 18px; border: 1px solid var(--rule); border-radius: 12px; background: var(--surface) }
table { border-collapse: collapse; width: 100%; font-size: 14px; min-width: 560px }
th, td { text-align: left; vertical-align: top; padding: 9px 12px; border-bottom: 1px solid var(--rule) }
th { font: 600 12px/1.3 var(--f-mono); letter-spacing: .04em; text-transform: uppercase; color: var(--muted); background: var(--bg) }
tr:last-child td { border-bottom: 0 }
table.nudges { table-layout: fixed }
table.nudges th:nth-child(1) { width: 17% } table.nudges th:nth-child(2) { width: 41% } table.nudges th:nth-child(4) { width: 11% }
td:first-child { font-weight: 500 }
ul { padding-left: 20px; margin: 8px 0 14px } ul li { margin: 4px 0 }
ol.items { list-style: none; padding: 0; margin: 10px 0 18px; display: grid; gap: 14px }
ol.items > li { display: grid; grid-template-columns: 34px minmax(0, 1fr); gap: 4px; max-width: none }
ol.items .n { font: 600 14px/1.6 var(--f-mono); color: var(--accent) }
ol.items ul { margin-top: 6px }
ol.top-actions { background: var(--surface); border: 1px solid var(--rule); border-radius: 12px; padding: 18px 20px; gap: 16px }
ol.top-actions > li { grid-template-columns: 30px minmax(0, 1fr) }
ol.top-actions .n { display: inline-grid; place-items: center; width: 24px; height: 24px; border-radius: 50%;
  background: var(--accent); color: #fff; font: 600 13px/1 var(--f-mono); margin-top: 1px }
ol.top-actions strong { font-size: 16px }
figure.forest { margin: 6px 0 22px; background: var(--surface); border: 1px solid var(--rule); border-radius: 12px; padding: 16px }
figure.forest svg { width: 100%; height: auto; display: block }
figcaption { font-size: 13px; color: var(--muted); margin-top: 8px }
svg .grid { stroke: var(--rule); stroke-width: 1 } svg .axis0 { stroke: var(--muted); stroke-width: 1.2 }
svg .tick { fill: var(--muted); font: 11px var(--f-mono) }
svg .lab { fill: var(--ink); font: 13px var(--f-body) }
svg .val { fill: var(--ink); font: 600 12px var(--f-mono) }
svg .ci { stroke-width: 3; stroke-linecap: round } svg .dot { stroke: var(--surface); stroke-width: 2 }
svg .pos { stroke: var(--pos); fill: var(--pos) }
svg .base { stroke: var(--neu) } svg .dot.base { fill: var(--surface); stroke: var(--neu); stroke-width: 2.5 }
svg .grp { fill: var(--muted); font: 600 11px var(--f-mono); letter-spacing: .06em; text-transform: uppercase }
svg .divider { stroke: var(--rule); stroke-width: 1; stroke-dasharray: 4 4 } svg .neg { stroke: var(--neg); fill: var(--neg) } svg .neu { stroke: var(--neu); fill: var(--neu) }
svg .dot.pos, svg .dot.neg, svg .dot.neu { stroke: var(--surface) }
@media (max-width: 520px) { body { font-size: 15px } h2 { font-size: 20px } }
"""


def main():
    md = open(SRC, encoding="utf-8").read()
    # The page shows the summary and top actions only; the scoreboard and detailed sections stay in the .md
    cut = md.find("\n## Scoreboard")
    if cut != -1:
        md = md[:cut] + "\n"
    title, toc, body = render(md)
    # Colour-code the strength (green) and weak link (red) in the summary's lead paragraph
    m = re.search(r'<p class="lead">.*?</p>', body, re.S)
    if m:
        lead = (m.group(0).replace("<strong>freshness</strong>", '<strong class="good">freshness</strong>')
                .replace("<strong>search</strong>", '<strong class="bad">search</strong>'))
        body = body.replace(m.group(0), lead)
    m = re.search(r"<p>(Setup:.*?)</p>", body, re.S)
    setup = m.group(1) if m else ""
    body = body.replace(f"<p>{setup}</p>", "", 1) if setup else body
    def tile(n, w, t, l, sc):
        tot = w + t + l; pw, pt, pl = (round(100 * x / tot) for x in (w, t, l))
        return (f'<div class="lead-tile"><div class="vs">{n}</div>'
                f'<div class="who"><span class="big">{pw}%</span><span class="wl-lab">Firecrawl wins</span></div>'
                f'<div class="who"><span class="big lose">{pl}%</span><span class="wl-lab">Firecrawl loses</span></div>'
                f'<div class="bar" role="img" aria-label="Firecrawl wins {pw}%, ties {pt}%, Firecrawl loses {pl}%">'
                f'<span class="b-w" style="width:{pw}%"></span><span class="b-t" style="width:{pt}%"></span>'
                f'<span class="b-l" style="width:{pl}%"></span></div>'
                f'<div class="ci">{pt}% ties · {tot} queries</div></div>')
    tiles = "".join(tile(*x) for x in LEADS)

    def score_card(n, m, lo, hi):
        sig = lo > 0 or hi < 0
        badge = '<span class="sig">Significant</span>' if sig else '<span class="sig no">Not significant</span>'
        return (f'<div class="score-card"><div class="vs">{n}</div>'
                f'<div class="sc-row"><span class="sc {"" if m >= 0 else "lose"}">{m:+.2f}</span>'
                f'<span class="wl-lab">{"Firecrawl ahead" if m >= 0 else "Firecrawl behind"}</span>{badge}</div>'
                f'<div class="sc-ci">95% CI [{lo:+.2f}, {hi:+.2f}]</div></div>')
    scores = "".join(score_card(*x) for x in SCORES)
    nav = "".join(f'<a href="#{s}">{html.escape(t)}</a>' for s, t in toc)
    # Wrap each h2 section of the body in its own full-width band
    parts = re.split(r'(?=<h2 id=")', body)
    bands = []
    for k, part in enumerate(p for p in parts if p.strip()):
        m = re.match(r'<h2 id="([^"]+)">', part)
        sid = m.group(1) if m else f"s{k}"
        part = re.sub(r'<h2 id="[^"]+">', "<h2>", part, count=1)
        alt = " alt" if k % 2 == 0 else ""
        bands.append(f'<section class="band{alt}" id="{sid}"><div class="container">{part}</div></section>')
    title_html = inline(title).replace("Black Friday Deals", "<em>Black Friday Deals</em>")
    page = f"""<title>AutoEval - A Case Study on Black Friday Deals</title>
<meta name="claude:viewport-fit-sides" content="cover">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Geist+Mono:wght@400;500;600&family=Inter:wght@400;500;600&family=Inter+Tight:wght@500;600&display=swap">
<style>{CSS}</style>

<nav class="topbar" aria-label="Page">
  <div class="container">
    <a class="brand" href="#top"><span class="mark" aria-hidden="true"></span>AutoEval</a>
    <div class="toplinks"><a href="autoeval_eval_factory.html">The method: An Eval Factory →</a></div>
  </div>
</nav>

<header class="hero" id="top">
  <div class="container">
    <span class="pill"><span class="dot"></span>Agentic search · Black Friday · 500 queries</span>
    <h1>{title_html}</h1>
    <ul class="facts" aria-label="At a glance">
      <li><b>500</b> queries</li>
      <li><b>3</b> competitors</li>
      <li><b>3</b> LLM judges</li>
      <li><b>2</b> validated nudges</li>
    </ul>
  </div>
</header>

<section class="band results" id="results">
  <div class="container">
    <div class="row-label">Win/loss ratio</div>
    <div class="leads">{tiles}</div>
    <div class="leads-note">Share of the 500 queries where three LLM judges preferred Firecrawl's answer (wins) or the competitor's (losses); the rest are ties.</div>
    <div class="row-label">Avg score</div>
    <div class="leads scores">{scores}</div>
    <div class="leads-note">Average head-to-head score from Firecrawl's side on a −2 to +2 scale (positive favours Firecrawl), with 95% bootstrap intervals. Significant means the interval is entirely above zero.</div>
  </div>
</section>

{chr(10).join(bands)}

<footer>
  <div class="container">
    <span>AutoEval - A Case Study on Black Friday Deals</span>
    <a href="autoeval_eval_factory.html">The method: AutoEval - An Eval Factory →</a>
  </div>
</footer>
"""
    open(OUT, "w", encoding="utf-8").write(page)
    print("wrote", OUT, len(page), "chars")


if __name__ == "__main__":
    main()
