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
    elif size >= 1e7:
        text = f"${size / 1e6:.0f}M"
    else:
        text = f"${size / 1e6:.1f}M"
    return "-" + text if value < 0 else text


def percent(value):
    return f"{value:.1f}%"


def show(value, style=money):
    return "Not found" if value is None else style(value)


def long_date(iso):
    d = date.fromisoformat(iso)
    return f"{d:%B} {d.day}, {d.year}"


# ---- Sentences, filled in from the math ----

def change_text(old, new, percent_change):
    """For example: "rose 5.4% to $11.93B"."""
    pct = percent_change(old, new)
    if pct is None or new < 0:
        return f"went from {money(old)} to {money(new)}"
    if abs(pct) < 0.05:
        return f"was flat at {money(new)}"
    return f"{'rose' if pct > 0 else 'fell'} {abs(pct):.1f}% to {money(new)}"


def join_list(parts):
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def summary(history, percent_change):
    old, new = history[-2:]
    lines = [f"Revenue {change_text(old['revenue'], new['revenue'], percent_change)}."]
    if len(history) > 2 and history[-3]["revenue"]:
        last = percent_change(history[-3]["revenue"], old["revenue"])
        lines[0] += f" The year before, it {'rose' if last >= 0 else 'fell'} {abs(last):.1f}%."

    if old["margin"] is None or new["margin"] is None:
        lines.append("Operating margin wasn't found. Some companies don't report operating income.")
    else:
        lines.append(
            f"Operating margin went from {percent(old['margin'])} to {percent(new['margin'])}. Operating income "
            f"{change_text(old['operating_income'], new['operating_income'], percent_change)}.")

    if old["debt"] is None or new["debt"] is None:
        debt = "Debt wasn't found for both years."
    elif old["debt"] == new["debt"] == 0:
        debt = "There was no debt in either year."
    else:
        debt = f"Debt {change_text(old['debt'], new['debt'], percent_change)}."
    if old["leases"] and new["leases"]:
        debt += f" Lease obligations {change_text(old['leases'], new['leases'], percent_change)}."
    lines.append(debt)

    key, label = ("cash_and_investments", "Cash and investments together") if has_investments(history) \
        else ("cash", "Cash")
    if old[key] is not None and new[key] is not None:
        lines.append(f"{label} {change_text(old[key], new[key], percent_change)}.")
    return lines


def has_investments(history):
    old, new = history[-2:]
    found = old["cash_and_investments"] is not None and new["cash_and_investments"] is not None
    return found and bool(old["investments"] or new["investments"])


def cost_shifts(old, new):
    """The two costs that grew most as a share of revenue, and the one that shrank most."""
    shares, explained = [], 0
    for label, now in new["costs"].items():
        if now is None or old["costs"][label] is None:
            continue
        before = old["costs"][label] / old["revenue"] * 100
        after = now / new["revenue"] * 100
        explained += after - before
        if percent(before) != percent(after):
            shares.append((after - before, f"{label} went from {percent(before)} to {percent(after)}"))
    shares.sort(reverse=True)
    picked = [text for change, text in shares[:2] if change > 0]
    if shares and shares[-1][0] < 0:
        picked.append(shares[-1][1])
    text = f"As a share of revenue, {join_list(picked)}." if picked else ""
    if new["margin"] is not None and old["margin"] is not None:
        if abs(new["margin"] - old["margin"] + explained) >= 1:
            text += " The costs we found don't fully explain the margin change, so check the 10-K for others."
    return text.strip()


def cash_flows(old, new):
    before, now = old["flows"], new["flows"]
    if now["operations"] is None:
        return ""
    verb = "brought in" if now["operations"] >= 0 else "used up"
    text = f"Operations {verb} {money(abs(now['operations']))}."
    spent, total = [], 0
    for key, label in [("buybacks", "buying back its own stock"), ("dividends", "on dividends"),
                       ("building", "on property and equipment")]:
        if now[key]:
            compared = f" ({money(before[key])} the year before)" if before[key] is not None else ""
            spent.append(f"{money(now[key])} {label}{compared}")
            total += now[key]
    if spent:
        text += f" The company spent {join_list(spent)}."
    if len(spent) > 1 and total > now["operations"] >= 0:
        text += f" Together that was {money(total - now['operations'])} more than operations brought in."
    return text


def reasons(history, notes):
    """The "Why it changed" section: our math plus management's reasons, if we have them."""
    old, new = history[-2:]
    items = [
        ("Revenue", notes.get("revenue", "")),
        ("Costs", (cost_shifts(old, new) + " " + notes.get("margin", "")).strip()),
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
        ("Cash and investments", "adds investments that are easy to sell", "cash_and_investments"),
    ]:
        if key == "cash_and_investments" and not has_investments(history):
            continue
        before, now = old[key], new[key]
        style = percent if key == "margin" else money
        if before is None or now is None:
            change = ""
        elif key == "margin":
            change = f"{now - before:+.1f} pts"
        elif before == now:
            change = "No change"
        else:
            pct = percent_change(before, now)
            change = "New this year" if pct is None else f"{pct:+.1f}%"
        rows.append((label, note, [show(before, style), show(now, style), change]))
    return rows


# ---- Charts, drawn as SVG (shapes the browser can display) ----

WIDTH, HEIGHT, TOP, BASE = 300, 190, 28, 162


def column(x, y, width, height, css_class, rounded):
    """A bar with a flat bottom, and rounded top corners if it is the top piece."""
    r = min(4, height) if rounded else 0
    return (f'<path class="{css_class}" d="M{x:.1f},{y + height:.1f} V{y + r:.1f} '
            f'q0,{-r:.1f} {r:.1f},{-r:.1f} H{x + width - r:.1f} '
            f'q{r:.1f},0 {r:.1f},{r:.1f} V{y + height:.1f} Z"/>')


def years_with(history, keys):
    """The most recent years in a row that have every number the chart needs."""
    kept = []
    for h in reversed(history):
        if any(h[key] is None for key in keys):
            break
        kept.insert(0, h)
    return kept


NO_CHART = '<p class="soft">Not found in the SEC data.</p>'


def chart(title, years, tips, labels, marks, zero=BASE):
    slot = WIDTH / len(years)
    parts = [f'<svg viewBox="0 0 {WIDTH} {HEIGHT}" role="group" aria-label="{escape(title)}">',
             f'<line class="axis" x1="0" x2="{WIDTH}" y1="{zero:.1f}" y2="{zero:.1f}"/>', marks]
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
    history = years_with(history, [key for key, _ in series])
    if len(history) < 2:
        return NO_CHART
    bar = 24
    slot = WIDTH / len(history)
    totals = [sum(h[key] for key, _ in series) for h in history]
    scale = (BASE - TOP) / (max(totals) or 1)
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
    history = years_with(history, [key])
    if len(history) < 2:
        return NO_CHART
    slot = WIDTH / len(history)
    values = [h[key] for h in history]
    low, high = min(0, *values), max(0, *values)  # always include zero, so changes look their real size
    bottom = BASE - 18 if low < 0 else BASE  # leave room for labels under negative points
    scale = (bottom - TOP) / ((high - low) or 1)
    points = [(slot * (i + 0.5), bottom - (v - low) * scale) for i, v in enumerate(values)]
    path = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    marks = f'<polyline class="line" points="{path}"/>' + "".join(
        f'<circle class="dot" cx="{x:.1f}" cy="{y:.1f}" r="4"/>' for x, y in points)
    labels = [(percent(v), y if v >= 0 else y + 25) for v, (_, y) in zip(values, points)]
    tips = [f"{h['year']}: {percent(h[key])}" for h in history]
    return chart(title, [h["year"] for h in history], tips, labels, marks, zero=bottom + low * scale)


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
.guess { max-width:960px; margin:0 auto 12px; }
.matches { list-style:none; padding:0; } .matches a { display:block; padding:10px 0; border-bottom:1px solid var(--rule); }
.dot { fill:var(--s1); stroke:var(--card); stroke-width:2; }
.hit { fill:var(--ink); fill-opacity:0; outline:none; }
.hit:hover, .hit:focus-visible { fill-opacity:.06; }
#tip { position:fixed; padding:5px 9px; border-radius:4px; background:var(--ink); color:var(--card);
  font-size:12px; pointer-events:none; max-width:240px; }
details { margin-top:16px; } .sources td { font-size:12px; white-space:normal; overflow-wrap:anywhere; } summary { cursor:pointer; }
footer { margin-top:24px; font-size:12px; color:var(--soft); }
.search { max-width:960px; margin:0 auto 16px; display:flex; flex-wrap:wrap; align-items:center; gap:8px; }
.search a { font-weight:600; text-decoration:none; margin-right:auto; }
input, button { font:inherit; font-size:16px; height:44px; padding:0 14px; border-radius:6px; }
input { width:260px; max-width:100%; flex:0 1 auto; background:var(--card); color:inherit; border:1px solid var(--soft); }
button { background:var(--ink); color:var(--card); border:0; cursor:pointer; }
@media (max-width:700px) { .search a { width:100%; } .search input { flex:1; min-width:0; } main { padding:20px 16px; } .charts { grid-template-columns:1fr; }
  dl { grid-template-columns:1fr; gap:2px; } dd { margin-bottom:10px; }
  table { font-size:13px; } th, td { padding:7px 4px; } td.change { white-space:normal; } }
@media print {
  @page { size:letter; margin:12mm; }
  :root, :root[data-theme], :root:not([data-theme]) { color-scheme:light; --page:#fff; --card:#fff; --ink:#191919; --soft:#666; --rule:#e2e2e2;
    --s1:#257de0; --s2:#f47230; }
  * { print-color-adjust:exact; -webkit-print-color-adjust:exact; }
  .search, .guess { display:none; }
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


def make_page(data, percent_change, top=""):
    """The whole page. The website passes its search bar in as "top"."""
    history = data["history"]
    old, new = history[-2:]
    latest, prior = data["latest_filing"], data["prior_filing"]
    name = escape(data["company"])

    bullets = "".join(f"<li>{escape(line)}</li>" for line in summary(history, percent_change))
    rows = "".join(
        f'<tr><th scope="row">{label}' + (f'<span class="note">{note}</span>' if note else "")
        + f'</th><td>{cells[0]}</td><td>{cells[1]}</td><td class="change">{cells[2]}</td></tr>'
        for label, note, cells in table_rows(history, percent_change))

    notes = data["notes"]
    why = "".join(f"<dt>{label}</dt><dd>{escape(text)}</dd>" for label, text in reasons(history, notes))
    filing_link = f'<a href="{escape(latest["url"])}">the {new["year"]} 10-K</a>'
    if notes:
        why_source = (f'Reasons and restaurant counts are from {filing_link}, {escape(notes["source"])}. '
                      "Cost shares and cash flows are worked out from its numbers.")
    else:
        why_source = (f"The reasons above are calculated from the numbers. For management's own reasons, read Item 7 of {filing_link}.")
    why_section = f"<h2>Why it changed</h2><dl>{why}</dl>" if why else ""

    if has_investments(history):
        cash_title, cash_series = "Cash and investments", [("cash", "Cash"), ("investments", "Investments")]
        cash_legend = "".join(f'<span><i style="background:var(--s{i})"></i>{label}</span>'
                              for i, (_, label) in enumerate(cash_series, 1))
        investments_note = "<p>Investments leave out stakes in other companies, so they can be lower than on the balance sheet.</p>"
    else:
        cash_title, cash_series, cash_legend = "Cash", [("cash", "Cash")], "At the end of each fiscal year"
        investments_note = "<p>No separate investments were found in the SEC data, so cash is shown alone.</p>"

    year_heads = "".join(f'<th scope="col">{h["year"]}</th>' for h in history)
    history_rows = "".join(
        f'<tr><th scope="row">{label}</th>' + "".join(f"<td>{show(h[key], style)}</td>" for h in history) + "</tr>"
        for label, key, style in [
            ("Revenue", "revenue", money),
            ("Operating income", "operating_income", money),
            ("Operating margin", "margin", percent),
            ("Debt", "debt", money),
            ("Lease obligations", "leases", money),
            ("Cash", "cash", money),
            ("Investments", "investments", money),
        ])

    restated = "".join(
        f'<p>Note: {escape(r["name"].replace("_", " "))} for {old["year"]} was first reported as '
        f'{money(r["original"])} and later changed to {money(r["now"])}. This page uses the later number.</p>'
        for r in data["restatements"])

    cautions = "".join(f'<p class="note">Check: {escape(text)}</p>' for text in data["cautions"])
    sources = "".join(
        f'<tr><th scope="row">{name.replace("_", " ").capitalize()}</th><td>{" + ".join(labels) or "Not found"}</td></tr>'
        for name, labels in new["labels"].items())

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{name}: what changed in the {new["year"]} 10-K</title>
<meta name="claude:search" content="A one-page report on what changed in {name}'s {new["year"]} 10-K compared with the year before. It has a table, three charts covering revenue, operating margin, debt, leases and cash, with links to both SEC filings.">
<style>{STYLE}</style>
</head>
<body>
{top}<main>
<h1>{name}: what changed in the {new["year"]} 10-K</h1>
<p class="soft">Year ended {long_date(latest["year_end"])}, compared with the year before</p>
<ul>{bullets}</ul>

<h2>The numbers</h2>
<div class="scroll"><table>
<thead><tr><th></th><th scope="col">{old["year"]}</th><th scope="col">{new["year"]}</th><th scope="col">Change</th></tr></thead>
<tbody>{rows}</tbody>
</table></div>
{cautions}

{why_section}

<div class="charts">
<section><h2>Revenue</h2><div class="legend">By fiscal year</div>{bar_chart("Revenue by year", history, [("revenue", "Revenue")])}</section>
<section><h2>Operating margin</h2><div class="legend">Share of revenue left after operating costs</div>{line_chart("Operating margin by year", history, "margin")}</section>
<section><h2>{cash_title}</h2><div class="legend">{cash_legend}</div>{bar_chart(cash_title + " by year", history, cash_series)}</section>
</div>

<details><summary>Show the {len(history)}-year numbers</summary>
<div class="scroll"><table><thead><tr><th></th>{year_heads}</tr></thead><tbody>{history_rows}</tbody></table></div>
</details>
<details><summary>Show the SEC labels behind each {new["year"]} number</summary>
<div class="scroll"><table class="sources"><tbody>{sources}</tbody></table></div>
</details>

<footer>
<p>Filings on SEC EDGAR:
<a href="{escape(latest["url"])}">{new["year"]} 10-K</a> (filed {long_date(latest["filed"])}) and
<a href="{escape(prior["url"])}">{old["year"]} 10-K</a> (filed {long_date(prior["filed"])}).</p>
{restated}
<p>{why_source}</p>
{investments_note}
</footer>
</main>
<div id="tip" role="status" hidden></div>
<script>{SCRIPT}</script>
</body>
</html>
"""
