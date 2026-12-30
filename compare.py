"""Compare a company's latest 10-K with the year before.

Run it with a stock ticker:  python3 compare.py SBUX
It writes a one-page web report to reports/SBUX.html.

edgar.py gets the numbers from the SEC, this file puts them together,
and report.py writes the page.
"""

import json
import re
import sys
from pathlib import Path

import edgar
import report

YEARS_IN_CHARTS = 5
FOLDER = Path(__file__).parent


def percent_change(old, new):
    """Change in percent, or None when it wouldn't mean anything."""
    return None if old is None or new is None or old <= 0 else (new - old) / old * 100


def tidy_name(name):
    """Turn "CHIPOTLE MEXICAN GRILL INC" into "Chipotle Mexican Grill"."""
    name = re.sub(r"\s*/.*$", "", name)  # some end in a state, like "/NEW"
    name = re.sub(r"(,?\s+(inc|corp|co|com|ltd|plc|llc)\.?)+$", "", name, flags=re.IGNORECASE)
    name = name.rstrip(" &")
    if name.isupper():
        name = re.sub(r"[A-Z][A-Z']*", lambda word: word[0].capitalize(), name)
        name = re.sub(r"\bMc([a-z])", lambda match: "Mc" + match[1].upper(), name)
    name = re.sub(r"^([A-Z]) ([A-Z])$", r"\1\2", name)  # the SEC writes VF as "V F"
    return name


def load_notes(ticker, filing, folder=FOLDER / "notes"):
    """Management's reasons, but only if they were written for this exact filing."""
    path = folder / f"{ticker}.json"
    if not path.exists():
        return {}
    notes = json.loads(path.read_text(encoding="utf-8"))
    return notes if notes["filing"] == filing["accession"] else {}


def build(ticker, submissions, facts, get=edgar.download):
    edgar.check_supported(submissions)
    filings = edgar.find_10ks(submissions, YEARS_IN_CHARTS, get)
    history = [edgar.numbers_for_year(facts, filing, filings[i - 1] if i else None)
               for i, filing in enumerate(filings)]
    for numbers, year in zip(history, edgar.fiscal_years(facts, filings)):
        numbers["year"] = year
    new, old = history[:2]
    if not new["revenue"] or not old["revenue"]:
        raise edgar.CannotCompare("Couldn't find revenue in the SEC data for both years.")

    cautions = []
    for name in ["revenue", "cash", "debt", "investments"]:
        if old[name] is not None and new[name] is not None and old["labels"][name] != new["labels"][name]:
            cautions.append(f"The company labeled {name} differently in the two years, "
                            "so check that change in the filings.")
    cautions += [text for text in (new["debt_warning"] or old["debt_warning"], new["margin_warning"]) if text]

    return {
        "company": tidy_name(submissions["name"]),
        "latest_filing": filings[0],
        "prior_filing": filings[1],
        "history": history[::-1],  # oldest first, so charts read left to right
        "restatements": edgar.find_restatements(facts, filings[0], filings[1]),
        "cautions": cautions,
        "notes": load_notes(ticker, filings[0]),
    }


def make_report(company, top=""):
    """Do everything for one company. Returns its ticker and the finished page."""
    cik = edgar.find_cik(company)
    submissions = edgar.download(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")
    edgar.check_supported(submissions)
    ticker = company.upper().replace(".", "-")
    if ticker.isdigit() and submissions.get("tickers"):
        ticker = submissions["tickers"][0]
    facts = edgar.download(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json")
    return ticker, report.make_page(build(ticker, submissions, facts), percent_change, top)


def main():
    if len(sys.argv) != 2:
        sys.exit("Give one stock ticker, like this:  python3 compare.py CMG")
    try:
        ticker, page = make_report(sys.argv[1])
    except edgar.CannotCompare as problem:
        sys.exit(str(problem))

    path = FOLDER / "reports" / f"{ticker}.html"
    path.parent.mkdir(exist_ok=True)
    path.write_text(page, encoding="utf-8")
    print(f"Wrote {path}")


if __name__ == "__main__":
    main()
