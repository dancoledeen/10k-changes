"""Turn the numbers from compare.py into a one-page web report."""

from datetime import date
from html import escape


# ---- Writing numbers the way people read them ----

def money(value):
    size = abs(value)
    if size == 0:
        return "$0"
    if round(size / 1e6) >= 1000:
        text = f"${size / 1e9:.2f}B"
    else:
        text = f"${size / 1e6:.0f}M"
    return "-" + text if value < 0 else text


def signed(value, unit):
    return f"{value:+.1f}{unit}"


def money_change(old, new, percent_change):
    if old == new:
        return "No change"
    pct = percent_change(old, new)
    return "New this year" if pct is None else signed(pct, "%")


def long_date(iso):
    d = date.fromisoformat(iso)
    return f"{d:%B} {d.day}, {d.year}"


# ---- Summary sentences, filled in from the math ----

def moved(old, new, up="rose", down="fell"):
    return up if new > old else down


def summary(history, percent_change):
    before, old, new = history[-3:]
    lines = []

    growth = percent_change(old["revenue"], new["revenue"])
    last_growth = percent_change(before["revenue"], old["revenue"])
    lines.append(
        f"Revenue {moved(old['revenue'], new['revenue'])} {abs(growth):.1f}% to "
        f"{money(new['revenue'])}. The year before, it "
        f"{moved(before['revenue'], old['revenue'])} {abs(last_growth):.1f}%.")

    income = percent_change(old["operating_income"], new["operating_income"])
    lines.append(
        f"Operating margin went from {old['margin']:.1f}% to {new['margin']:.1f}%. "
        f"Operating income {moved(old['operating_income'], new['operating_income'])} "
        f"{abs(income):.1f}%, while revenue {moved(old['revenue'], new['revenue'])} "
        f"{abs(growth):.1f}%.")

    if old["debt"] == new["debt"] == 0:
        debt = "There was no debt in either year."
    else:
        debt = f"Debt went from {money(old['debt'])} to {money(new['debt'])}."
    lease = percent_change(old["leases"], new["leases"])
    lines.append(
        f"{debt} Lease obligations {moved(old['leases'], new['leases'])} "
        f"{abs(lease):.1f}% to {money(new['leases'])}.")

    gap = new["cash_and_investments"] - old["cash_and_investments"]
    lines.append(
        f"Cash and investments together {moved(0, gap)} by {money(abs(gap))} to "
        f"{money(new['cash_and_investments'])}.")
    return lines


def cost_shifts(old, new):
    """The two costs that grew most as a share of revenue, and the one that shrank most."""
    shares = []
    for key, label in [("food", "food and packaging"), ("labor", "labor"), ("occupancy", "rent and occupancy"),
                       ("other_operating", "other operating costs"), ("overhead", "corporate overhead")]:
        before = old[key] / old["revenue"] * 100
        after = new[key] / new["revenue"] * 100
        shares.append((after - before, f"{label} went from {before:.1f}% to {after:.1f}%"))
    shares.sort(reverse=True)
    picked = [text for change, text in shares[:2] if change > 0]
    if shares[-1][0] < 0:
        picked.append(shares[-1][1])
    listed = ", ".join(picked[:-1]) + " and " + picked[-1] if len(picked) > 1 else picked[0]
    return f"As a share of revenue, {listed}."


def cash_flows(old, new):
    text = (
        f"Operations brought in {money(new['cash_from_operations'])}. Chipotle spent "
        f"{money(new['buybacks'])} buying back its own stock, compared with {money(old['buybacks'])} "
        f"the year before, and {money(new['building'])} on restaurants and equipment.")
    gap = new["buybacks"] + new["building"] - new["cash_from_operations"]
    if gap > 0:
        text += f" Together that was {money(gap)} more than operations brought in."
    return text


def reasons(history, notes):
    """The "Why it changed" section: our math plus management's reasons, if we have them."""
    old, new = history[-2:]
    items = [
        ("Revenue", notes.get("revenue", "")),
        ("Operating margin", (cost_shifts(old, new) + " " + notes.get("margin", "")).strip()),
        ("Leases", notes.get("leases", "")),
        ("Cash", cash_flows(old, new)),
    ]
    return [(label, text) for label, text in items if text]


def table_rows(history, percent_change):
    old, new = history[-2:]
    rows = []
    for label, note, key in [
        ("Revenue", "", "revenue"),
        ("Operating margin", "operating income / revenue", "margin"),
        ("Debt", "money borrowed", "debt"),
        ("Lease obligations", "future rent owed, in today's dollars", "leases"),
        ("Cash", "", "cash"),
        ("Cash and investments", "adds Treasury and corporate debt securities", "cash_and_investments"),
    ]:
        if key == "margin":
            cells = [f"{old[key]:.1f}%", f"{new[key]:.1f}%", signed(new[key] - old[key], " pts")]
        else:
            cells = [money(old[key]), money(new[key]),
                     money_change(old[key], new[key], percent_change)]
        rows.append((label, note, cells))
    return rows


# ---- Charts, drawn as SVG (shapes the browser can display) ----

WIDTH, HEIGHT, TOP, BASE = 300, 190, 28, 162


def column(x, y, width, height, css_class, rounded):
    """A bar with a flat bottom, and rounded top corners if it is the top piece."""
    r = min(4, height) if rounded else 0
    return (f'<path class="{css_class}" d="M{x:.1f},{y + height:.1f} V{y + r:.1f} '
            f'q0,{-r:.1f} {r:.1f},{-r:.1f} H{x + width - r:.1f} '
            f'q{r:.1f},0 {r:.1f},{r:.1f} V{y + height:.1f} Z"/>')


def chart(title, years, tips, labels, marks):
    slot = WIDTH / len(years)
    parts = [f'<svg viewBox="0 0 {WIDTH} {HEIGHT}" role="group" aria-label="{escape(title)}">',
             f'<line class="axis" x1="0" x2="{WIDTH}" y1="{BASE}" y2="{BASE}"/>', marks]
    for i, (year, tip, (label, y)) in enumerate(zip(years, tips, labels)):
        middle = slot * (i + 0.5)
        parts.append(f'<text class="value" x="{middle:.1f}" y="{y - 8:.1f}">{label}</text>')
        parts.append(f'<text class="year" x="{middle:.1f}" y="{BASE + 18}">{year}</text>')
        parts.append(f'<rect class="hit" x="{slot * i:.1f}" y="0" width="{slot:.1f}" '
                     f'height="{HEIGHT}" tabindex="0" role="img" '
                     f'aria-label="{escape(tip)}" data-tip="{escape(tip)}"/>')
    parts.append("</svg>")
    return "".join(parts)


def bar_chart(title, history, series):
    """Bars by year. With two series, the second is stacked on the first."""
    bar = 24
    slot = WIDTH / len(history)
    totals = [sum(h[key] for key, _ in series) for h in history]
    scale = (BASE - TOP) / max(totals)
    marks, labels, tips = [], [], []
    for i, h in enumerate(history):
        y = BASE
        x = slot * (i + 0.5) - bar / 2
        for n, (key, _) in enumerate(series):
            height = h[key] * scale
            y -= height
            gap = 2 if n else 0  # thin space between stacked pieces
            marks.append(column(x, y, bar, max(height - gap, 0), f"s{n + 1}",
                                n == len(series) - 1))
        labels.append((money(totals[i]), y))
        tip = f"{h['year']}: {money(totals[i])}"
        if len(series) > 1:
            tip += " (" + ", ".join(f"{name.lower()} {money(h[key])}" for key, name in series) + ")"
        tips.append(tip)
    return chart(title, [h["year"] for h in history], tips, labels, "".join(marks))


def line_chart(title, history, key):
    slot = WIDTH / len(history)
    scale = (BASE - TOP) / max(h[key] for h in history)
    points = [(slot * (i + 0.5), BASE - h[key] * scale) for i, h in enumerate(history)]
    path = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    marks = f'<polyline class="line" points="{path}"/>' + "".join(
        f'<circle class="dot" cx="{x:.1f}" cy="{y:.1f}" r="4"/>' for x, y in points)
    labels = [(f"{h[key]:.1f}%", y) for h, (_, y) in zip(history, points)]
    tips = [f"{h['year']}: {h[key]:.1f}%" for h in history]
    return chart(title, [h["year"] for h in history], tips, labels, marks)


# ---- The page ----

STYLE = """
:root { color-scheme: light; --page:#f9f9f9; --card:#fff; --ink:#191919; --soft:#666;
  --rule:#e2e2e2; --s1:#257de0; --s2:#f47230; }
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { color-scheme: dark; --page:#0b0b0b;
  --card:#191919; --ink:#efefef; --soft:#9c9c9c; --rule:#383838; --s1:#338ced; --s2:#e76624; } }
:root[data-theme="dark"] { color-scheme: dark; --page:#0b0b0b;
  --card:#191919; --ink:#efefef; --soft:#9c9c9c; --rule:#383838; --s1:#338ced; --s2:#e76624; }
* { box-sizing: border-box; }
body { margin:0; padding:24px 16px; background:var(--page); color:var(--ink);
  font:15px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; }
main { max-width:960px; margin:auto; padding:32px; background:var(--card); border-radius:8px; }
h1 { margin:0; font-size:26px; line-height:1.25; }
h2 { margin:28px 0 8px; font-size:16px; }
p, ul { margin:6px 0; } ul { padding-left:20px; } li { margin:4px 0; }
.soft, .note { color:var(--soft); } .note { display:block; font-size:12px; }
a { color:inherit; }
dl { display:grid; grid-template-columns:130px 1fr; gap:8px 16px; margin:6px 0; }
dt { font-weight:500; } dd { margin:0; }
.scroll { overflow-x:auto; }
table { width:100%; border-collapse:collapse; font-variant-numeric:tabular-nums; }
th, td { padding:7px 8px; border-bottom:1px solid var(--rule); text-align:right; white-space:nowrap; }
th:first-child { padding-left:0; text-align:left; white-space:normal; }
thead th { color:var(--soft); font-weight:500; font-size:13px; }
tbody th { font-weight:500; } .change { font-weight:600; }
.charts { display:grid; grid-template-columns:repeat(3,1fr); gap:28px; }
.charts h2 { margin-bottom:0; }
.legend { min-height:20px; color:var(--soft); font-size:12px; }
.legend i { display:inline-block; width:10px; height:10px; margin-right:5px; border-radius:2px; }
.legend span { margin-right:12px; }
svg { display:block; width:100%; overflow:visible; }
svg text { text-anchor:middle; font-size:12px; fill:var(--soft); }
svg .value { fill:var(--ink); font-weight:600; }
.axis { stroke:var(--rule); } .s1 { fill:var(--s1); } .s2 { fill:var(--s2); }
.line { fill:none; stroke:var(--s1); stroke-width:2; stroke-linejoin:round; }
.dot { fill:var(--s1); stroke:var(--card); stroke-width:2; }
.hit { fill:var(--ink); fill-opacity:0; outline:none; }
.hit:hover, .hit:focus-visible { fill-opacity:.06; }
#tip { position:fixed; padding:5px 9px; border-radius:4px; background:var(--ink); color:var(--card);
  font-size:12px; pointer-events:none; max-width:240px; }
details { margin-top:24px; } summary { cursor:pointer; }
footer { margin-top:24px; font-size:12px; color:var(--soft); }
@media (max-width:700px) { main { padding:20px 16px; } .charts { grid-template-columns:1fr; }
  dl { grid-template-columns:1fr; gap:2px; } dd { margin-bottom:10px; }
  table { font-size:13px; } th, td { padding:7px 4px; } td.change { white-space:normal; } }
@media print {
  @page { size:letter; margin:12mm; }
  :root, :root[data-theme], :root:not([data-theme]) { color-scheme:light; --page:#fff; --card:#fff; --ink:#191919; --soft:#666; --rule:#e2e2e2;
    --s1:#257de0; --s2:#f47230; }
  * { print-color-adjust:exact; -webkit-print-color-adjust:exact; }
  body { padding:0; font-size:11px; line-height:1.4; } main { padding:0; max-width:none; }
  h1 { font-size:20px; } h2 { margin:14px 0 4px; font-size:13px; } li { margin:1px 0; }
  th, td { padding:3px 6px; } .note { display:inline; margin-left:6px; font-size:10px; }
  dl { gap:4px 12px; grid-template-columns:100px 1fr; } footer { margin-top:10px; font-size:10px; }
  .charts { grid-template-columns:repeat(3,1fr); gap:18px; } details { display:none; }
}
"""

SCRIPT = """
const tip = document.getElementById('tip');
document.querySelectorAll('.hit').forEach(hit => {
  const show = () => {
    const box = hit.getBoundingClientRect();
    tip.textContent = hit.dataset.tip;
    tip.hidden = false;
    const left = box.left + box.width / 2 - tip.offsetWidth / 2;
    tip.style.left = Math.max(8, Math.min(left, innerWidth - tip.offsetWidth - 8)) + 'px';
    tip.style.top = Math.max(8, box.top - tip.offsetHeight - 4) + 'px';
  };
  const hide = () => { tip.hidden = true; };
  hit.addEventListener('pointerenter', show);
  hit.addEventListener('focus', show);
  hit.addEventListener('pointerleave', hide);
  hit.addEventListener('blur', hide);
});
addEventListener('scroll', () => { tip.hidden = true; });
"""


def make_page(data, percent_change):
    history = data["history"]
    old, new = history[-2:]
    latest, prior = data["latest_filing"], data["prior_filing"]
    name = escape(data["company"])

    bullets = "".join(f"<li>{escape(line)}</li>" for line in summary(history, percent_change))
    rows = "".join(
        f'<tr><th scope="row">{label}' + (f'<span class="note">{note}</span>' if note else "")
        + f'</th><td>{cells[0]}</td><td>{cells[1]}</td><td class="change">{cells[2]}</td></tr>'
        for label, note, cells in table_rows(history, percent_change))

    notes = data.get("notes", {})
    why = "".join(f"<dt>{label}</dt><dd>{escape(text)}</dd>" for label, text in reasons(history, notes))
    if notes:
        why_source = (f'Reasons and restaurant counts are from <a href="{escape(latest["url"])}">the {new["year"]} 10-K</a>, '
                      f'{escape(notes["source"])}. Cost shares and cash flows are worked out from its numbers.')
    else:
        why_source = "Management's own reasons haven't been added for this 10-K yet."

    cash_series = [("cash", "Cash"), ("investments", "Investments")]
    legend = "".join(f'<span><i class="s{i}" style="background:var(--s{i})"></i>{label}</span>'
                     for i, (_, label) in enumerate(cash_series, 1))

    year_heads = "".join(f'<th scope="col">{h["year"]}</th>' for h in history)
    history_rows = "".join(
        f'<tr><th scope="row">{label}</th>' + "".join(f"<td>{show(h[key])}</td>" for h in history) + "</tr>"
        for label, key, show in [
            ("Revenue", "revenue", money),
            ("Operating income", "operating_income", money),
            ("Operating margin", "margin", lambda v: f"{v:.1f}%"),
            ("Debt", "debt", money),
            ("Lease obligations", "leases", money),
            ("Cash", "cash", money),
            ("Investments", "investments", money),
        ])

    restated = "".join(
        f'<p>Note: {escape(r["name"].replace("_", " "))} for {old["year"]} was first reported as '
        f'{money(r["original"])} and later changed to {money(r["now"])}. This page uses the later number.</p>'
        for r in data["restatements"])

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{name}: what changed in the {new["year"]} 10-K</title>
<meta name="claude:search" content="A one-page report on what changed in {name}'s {new["year"]} 10-K compared with the year before. It has a table, three charts and the reasons for changes in revenue, operating margin, debt, leases and cash, with links to both SEC filings.">
<style>{STYLE}</style>
</head>
<body>
<main>
<h1>{name}: what changed in the {new["year"]} 10-K</h1>
<p class="soft">Year ended {long_date(latest["year_end"])}, compared with the year before</p>
<ul>{bullets}</ul>

<h2>The numbers</h2>
<div class="scroll"><table>
<thead><tr><th></th><th scope="col">{old["year"]}</th><th scope="col">{new["year"]}</th><th scope="col">Change</th></tr></thead>
<tbody>{rows}</tbody>
</table></div>

<h2>Why it changed</h2>
<dl>{why}</dl>

<div class="charts">
<section><h2>Revenue</h2><div class="legend">By fiscal year</div>{bar_chart("Revenue by year", history, [("revenue", "Revenue")])}</section>
<section><h2>Operating margin</h2><div class="legend">Share of revenue left after operating costs</div>{line_chart("Operating margin by year", history, "margin")}</section>
<section><h2>Cash and investments</h2><div class="legend">{legend}</div>{bar_chart("Cash and investments by year", history, cash_series)}</section>
</div>

<details><summary>Show the {len(history)}-year numbers</summary>
<div class="scroll"><table><thead><tr><th></th>{year_heads}</tr></thead><tbody>{history_rows}</tbody></table></div>
</details>

<footer>
<p>Filings on SEC EDGAR:
<a href="{escape(latest["url"])}">{new["year"]} 10-K</a> (filed {long_date(latest["filed"])}) and
<a href="{escape(prior["url"])}">{old["year"]} 10-K</a> (filed {long_date(prior["filed"])}).</p>
{restated}
<p>{why_source}</p>
<p>Investments leave out stakes in other companies, so they are lower than the balance sheet's long-term investments line.</p>
</footer>
</main>
<div id="tip" role="status" hidden></div>
<script>{SCRIPT}</script>
</body>
</html>
"""
