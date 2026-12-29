"""Compare a company's latest 10-K with the year before.

Run it with:  python3 compare.py
It writes a one-page web report to reports/CMG.html.

Steps: ask SEC EDGAR for the filings, pick out the numbers, do the math,
then hand everything to report.py, which writes the page.
"""

import json
import os
import urllib.request
from datetime import date
from pathlib import Path

import report

TICKER = "CMG"
CIK = 1058090  # Chipotle's ID number at the SEC
YEARS_IN_CHARTS = 5

# The SEC asks scripts to say who they are. You can set SEC_USER_AGENT to your
# own "name email" text. The generic name below works for the two pages we use.
USER_AGENT = os.environ.get("SEC_USER_AGENT", "10k-changes research tool")

# Companies label ("tag") each number they file. These are the tags Chipotle
# uses. Where there are two, Chipotle switched tags, so we try them in order.
TAGS = {
    "revenue": ["Revenues"],
    "operating_income": ["OperatingIncomeLoss"],
    "debt": ["LongTermDebt"],
    "leases": ["OperatingLeaseLiability"],
    "cash": ["CashAndCashEquivalentsAtCarryingValue"],
    "investments_short": ["MarketableSecuritiesCurrent"],
    "investments_long": [
        "HeldToMaturitySecuritiesNoncurrent",
        "AvailableForSaleSecuritiesDebtSecuritiesNoncurrent",
    ],
}

# Extra numbers for the "Why it changed" section. We only need two years of these.
WHY_TAGS = {
    "food": ["CostDirectMaterial"],
    "labor": ["CostDirectLabor"],
    "occupancy": ["OccupancyNet"],
    "other_operating": ["OtherCostAndExpenseOperating"],
    "overhead": ["GeneralAndAdministrativeExpense"],
    "cash_from_operations": ["NetCashProvidedByUsedInOperatingActivities"],
    "buybacks": ["PaymentsForRepurchaseOfCommonStock"],
    "building": ["PaymentsToAcquirePropertyPlantAndEquipment"],
}
ALL_TAGS = {**TAGS, **WHY_TAGS}


class MissingNumber(Exception):
    """A number we need isn't in the SEC data. We stop instead of guessing."""


def download(url):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.load(response)


def find_10ks(submissions, cik=CIK):
    """List the company's 10-K filings, newest first."""
    recent = submissions["filings"]["recent"]
    filings = []
    for i, form in enumerate(recent["form"]):
        if form != "10-K":
            continue
        accession = recent["accessionNumber"][i]
        filings.append({
            "accession": accession,
            "year_end": recent["reportDate"][i],
            "filed": recent["filingDate"][i],
            "url": "https://www.sec.gov/Archives/edgar/data/"
                   f"{cik}/{accession.replace('-', '')}/{recent['primaryDocument'][i]}",
        })
    return sorted(filings, key=lambda f: f["year_end"], reverse=True)


def reported_values(facts, name, year_end):
    """Every value 10-Ks gave for one number at one year end, newest filing first."""
    for tag in ALL_TAGS[name]:
        entries = facts["facts"]["us-gaap"].get(tag, {}).get("units", {}).get("USD", [])
        matches = [
            e for e in entries
            if e["form"] == "10-K" and e["end"] == year_end and covers_full_year(e)
        ]
        if matches:
            return sorted(matches, key=lambda e: e["filed"], reverse=True)
    raise MissingNumber(f"No '{name}' for the year ending {year_end} (looked for {ALL_TAGS[name]})")


def covers_full_year(entry):
    """Revenue covers a period, so skip quarters. Cash is a single-day number."""
    if "start" not in entry:
        return True
    days = (date.fromisoformat(entry["end"]) - date.fromisoformat(entry["start"])).days
    return 350 <= days <= 380


def numbers_for_year(facts, year_end, tags=TAGS):
    n = {name: reported_values(facts, name, year_end)[0]["val"] for name in tags}
    n["year"] = int(year_end[:4])
    n["margin"] = n["operating_income"] / n["revenue"] * 100
    n["investments"] = n["investments_short"] + n["investments_long"]
    n["cash_and_investments"] = n["cash"] + n["investments"]
    return n


def find_restatements(facts, prior_filing):
    """Numbers from last year's 10-K that a later 10-K changed."""
    changed = []
    for name in ALL_TAGS:
        values = reported_values(facts, name, prior_filing["year_end"])
        original = [v["val"] for v in values if v["accn"] == prior_filing["accession"]]
        if original and original[0] != values[0]["val"]:
            changed.append({"name": name, "original": original[0], "now": values[0]["val"]})
    return changed


def percent_change(old, new):
    """Change in percent, or None when the old number is zero."""
    return None if old == 0 else (new - old) / abs(old) * 100


def load_notes(filing, path=None):
    """Management's reasons, but only if they were written for this exact filing."""
    path = path or Path(__file__).parent / "notes" / f"{TICKER}.json"
    if not path.exists():
        return {}
    notes = json.loads(path.read_text(encoding="utf-8"))
    return notes if notes["filing"] == filing["accession"] else {}


def build(submissions, facts):
    filings = find_10ks(submissions)
    if len(filings) < YEARS_IN_CHARTS:
        raise MissingNumber(f"Need {YEARS_IN_CHARTS} 10-Ks, found {len(filings)}")
    history = [
        numbers_for_year(facts, f["year_end"], ALL_TAGS if i < 2 else TAGS)
        for i, f in enumerate(filings[:YEARS_IN_CHARTS])
    ]
    history.reverse()  # oldest first, so charts read left to right
    return {
        "company": "Chipotle Mexican Grill",
        "ticker": TICKER,
        "latest_filing": filings[0],
        "prior_filing": filings[1],
        "history": history,
        "restatements": find_restatements(facts, filings[1]),
    }


def main():
    submissions = download(f"https://data.sec.gov/submissions/CIK{CIK:010d}.json")
    facts = download(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{CIK:010d}.json")
    data = build(submissions, facts)
    data["notes"] = load_notes(data["latest_filing"])
    if not data["notes"]:
        print(f"No notes for the latest 10-K yet. Read its Item 7 and update notes/{TICKER}.json.")
    path = Path(__file__).parent / "reports" / f"{TICKER}.html"
    path.parent.mkdir(exist_ok=True)
    path.write_text(report.make_page(data, percent_change), encoding="utf-8")
    print(f"Wrote {path}")


if __name__ == "__main__":
    main()
