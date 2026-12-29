"""Get filings and numbers from the SEC, and pick out the ones we need.

Companies put a label on every number they file, but they don't all use the
same label for the same thing. So for each number we keep a list of labels to
try, best one first. If none of them is there, the number is None, and the
report says "Not found". We never guess.
"""

import json
import os
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

# The SEC asks scripts to say who they are. The generic name works for the
# pages we use. If it ever stops working, set SEC_USER_AGENT to "name email".
USER_AGENT = os.environ.get("SEC_USER_AGENT", "10k-changes research tool")
TICKER_FILE = Path(__file__).parent / "data" / "tickers.json"

LABELS = {
    "revenue": [
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueNet",
    ],
    "operating_income": ["OperatingIncomeLoss"],
    "cash": [
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
    ],
}

# These two only cover things that are easy to sell. Stakes in other companies are left out.
SHORT_INVESTMENTS = [
    "MarketableSecuritiesCurrent",
    "ShortTermInvestments",
    "OtherShortTermInvestments",
    "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
    "DebtSecuritiesAvailableForSaleExcludingAccruedInterestCurrent",
    "HeldToMaturitySecuritiesCurrent",
]
LONG_INVESTMENTS = [
    "MarketableSecuritiesNoncurrent",
    "HeldToMaturitySecuritiesNoncurrent",
    "AvailableForSaleSecuritiesDebtSecuritiesNoncurrent",
    "DebtSecuritiesAvailableForSaleExcludingAccruedInterestNoncurrent",
]

# For the "Why it changed" section. Costs are shown as a share of revenue.
COSTS = {
    "cost of sales": ["CostOfRevenue", "CostOfGoodsAndServicesSold"],
    "food and packaging": ["CostDirectMaterial"],
    "labor": ["CostDirectLabor", "LaborAndRelatedExpense"],
    "rent and occupancy": ["OccupancyNet"],
    "other operating costs": ["OtherCostAndExpenseOperating", "OtherSellingGeneralAndAdministrativeExpense"],
    "selling and overhead costs": ["SellingGeneralAndAdministrativeExpense"],
    "corporate overhead": ["GeneralAndAdministrativeExpense"],
    "research and development": ["ResearchAndDevelopmentExpense"],
}
CASH_FLOWS = {
    "operations": [
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    ],
    "buybacks": ["PaymentsForRepurchaseOfCommonStock"],
    "dividends": ["PaymentsOfDividends", "PaymentsOfDividendsCommonStock", "PaymentsOfOrdinaryDividends"],
    "building": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
}
PRETAX_PROFIT = [
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
]
INTEREST = ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt"]
DUE_SOON = "LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths"


class CannotCompare(Exception):
    """We can't make a report for this company. The message says why."""


# ---- Getting data ----

def download(url):
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise CannotCompare("The SEC has no numbers on file for this company.") from error
        raise CannotCompare(f"The SEC refused the download (error {error.code}). Try again in a few minutes. "
                            "If it keeps happening, see SEC_USER_AGENT in the README.") from error
    except urllib.error.URLError as error:
        raise CannotCompare(f"Couldn't reach the SEC: {error.reason}") from error


def load_tickers():
    """{ticker: [SEC ID, company name]}, with the biggest companies first."""
    return json.loads(TICKER_FILE.read_text(encoding="utf-8"))


def search(text, limit=8):
    """Companies that match a ticker or part of a name, as (ticker, name) pairs."""
    tickers = load_tickers()
    wanted = text.strip().lower()
    exact = wanted.upper().replace(".", "-")
    starts, contains = [], []
    for ticker, (_, name) in tickers.items():
        if name.lower().startswith(wanted):
            starts.append(ticker)
        elif " " + wanted in name.lower():
            contains.append(ticker)
    found, seen = [], set()
    for ticker in ([exact] if exact in tickers else []) + starts + contains:
        cik, name = tickers[ticker]
        if cik not in seen:  # some companies have several tickers, like GOOGL and GOOG
            seen.add(cik)
            found.append((ticker, name))
    return found[:limit]


def find_cik(company):
    """Turn a ticker into the company's SEC ID number. The ID itself works too."""
    if company.isdigit():
        return int(company)
    tickers = load_tickers()
    ticker = company.upper().replace(".", "-")
    if ticker not in tickers:
        raise CannotCompare(f"{ticker} isn't in the ticker list. If it's a new listing, look up the "
                            "company's CIK number on sec.gov and use that instead.")
    return tickers[ticker][0]


def check_supported(submissions):
    code = int(submissions.get("sic") or 0)
    if 6000 <= code <= 6499:
        raise CannotCompare(f"{submissions['name']} is a bank, broker or insurer. They report their "
                            "results differently, so this tool doesn't cover them.")


def find_10ks(submissions, how_many, get=download):
    """The company's 10-Ks, newest first."""
    cik = int(submissions["cik"])
    pages = [submissions["filings"]["recent"]]
    older = [f["name"] for f in submissions["filings"].get("files", [])]
    filings = {}
    while pages:
        page = pages.pop()
        for i, form in enumerate(page["form"]):
            if form == "10-K":
                accession = page["accessionNumber"][i]
                filings.setdefault(page["reportDate"][i], {
                    "accession": accession,
                    "year_end": page["reportDate"][i],
                    "filed": page["filingDate"][i],
                    "url": "https://www.sec.gov/Archives/edgar/data/"
                           f"{cik}/{accession.replace('-', '')}/{page['primaryDocument'][i]}",
                })
        if len(filings) < how_many and older:  # big companies' lists are split into pages
            pages.append(get(f"https://data.sec.gov/submissions/{older.pop(0)}"))
    if len(filings) < 2:
        raise CannotCompare(f"{submissions['name']} has {len(filings)} 10-K filings, and we need two. "
                            "Many foreign companies file a different form.")
    return [filings[end] for end in sorted(filings, reverse=True)][:how_many]


# ---- Picking numbers ----

def days_between(start, end):
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def read_filing(facts, filing, year_end):
    """Every number in one 10-K for the year that ended on year_end: {label: value}."""
    found = {}
    for label, details in facts["facts"].get("us-gaap", {}).items():
        for entry in details["units"].get("USD", []):
            if entry["accn"] != filing["accession"] or abs(days_between(entry["end"], year_end)) > 7:
                continue
            if "start" in entry and not 350 <= days_between(entry["start"], entry["end"]) <= 380:
                continue  # a quarter, not a full year
            found[label] = entry["val"]
    return found


def pick(tables, labels):
    """The first label that is there. Tables are in order too, best one first."""
    for table in tables:
        for label in labels:
            if label in table:
                return table[label], [label]
    return None, []


def find_debt(table):
    """Add up what a company has borrowed. Returns (amount, labels used, warning)."""
    def total(*labels):
        used = [label for label in labels if label in table]
        return sum(table[label] for label in used), used

    if "DebtLongtermAndShorttermCombinedAmount" in table:  # the company did the adding for us
        return *total("DebtLongtermAndShorttermCombinedAmount"), ""

    noncurrent = next((label for label in ["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations"]
                       if label in table), None)
    short = (["ShortTermBorrowings"] if "ShortTermBorrowings" in table
             else ["CommercialPaper", "OtherShortTermBorrowings"])
    warning = ""

    due_this_year = ["DebtCurrent", "LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent", "LongTermDebt"]
    if noncurrent and not any(label in table for label in due_this_year):
        # Is some of the long-term debt due this year, but not labeled? Then our total would be too low.
        due = table.get(DUE_SOON)
        if due is None:
            warning = "No label was found for debt due within a year, so debt could be higher than shown."
        elif due > table.get("ShortTermBorrowings", 0) * 1.05:
            return None, [], ""

    if noncurrent and "DebtCurrent" in table:  # DebtCurrent is everything due within a year
        amount, used = total("DebtCurrent", noncurrent)
    elif noncurrent == "LongTermDebtNoncurrent":
        due_soon = table.get("LongTermDebtCurrent") or table.get("CommercialPaper")
        if table.get("LongTermDebt") == table[noncurrent] and due_soon and "ShortTermBorrowings" not in table:
            # The long-term total seems to cover debt due soon already. McDonald's does this.
            amount, used = total("LongTermDebt")
            warning = "Debt due within a year may already be inside the long-term number, so check debt in the filing."
        else:
            amount, used = total("LongTermDebtCurrent", noncurrent, *short)
    elif noncurrent:
        amount, used = total("LongTermDebtAndCapitalLeaseObligationsCurrent", noncurrent, *short)
    elif "LongTermDebt" in table:
        amount, used = total("LongTermDebt", *short)
    else:
        return None, [], ""
    if noncurrent == "LongTermDebtAndCapitalLeaseObligations":
        warning = "Debt includes finance leases, because the company reports them together."
    return amount, used, warning


def find_leases(table):
    if "OperatingLeaseLiability" in table:
        return table["OperatingLeaseLiability"], ["OperatingLeaseLiability"]
    parts = ["OperatingLeaseLiabilityCurrent", "OperatingLeaseLiabilityNoncurrent"]
    if all(part in table for part in parts):
        return sum(table[part] for part in parts), parts
    return None, []


def find_investments(table, cash):
    """Short-term plus long-term investments, without counting anything already in cash."""
    both = "CashCashEquivalentsAndShortTermInvestments"
    if both in table and cash is not None:
        short, short_labels = max(table[both] - cash, 0), [both]
    else:
        short, short_labels = pick([table], SHORT_INVESTMENTS)
    long, long_labels = pick([table], LONG_INVESTMENTS)
    if short is None and long is None:
        return None, []
    return (short or 0) + (long or 0), short_labels + long_labels


def first_found(finder, tables):
    """Use the first table where the finder gets an answer."""
    for table in tables:
        result = finder(table)
        if result[0] is not None:
            return result
    return finder({})


def numbers_for_year(facts, filing, next_filing):
    """One year's numbers.

    Each 10-K also repeats the year before. We look in the next year's 10-K
    first, because it has any corrections, then in the year's own 10-K.
    """
    tables = [read_filing(facts, f, filing["year_end"]) for f in (next_filing, filing) if f]
    n = {"year_end": filing["year_end"], "labels": {}}
    for name, labels in LABELS.items():
        n[name], n["labels"][name] = pick(tables, labels)
    n["leases"], n["labels"]["leases"] = first_found(find_leases, tables)
    due = pick(tables, [DUE_SOON])[0]  # usually only in the year's own 10-K, so share it
    if due is not None:
        tables = [{**table, DUE_SOON: due} for table in tables]
    n["debt"], n["labels"]["debt"], n["debt_warning"] = first_found(find_debt, tables)
    n["investments"], n["labels"]["investments"] = first_found(
        lambda table: find_investments(table, n["cash"]), tables)
    n["costs"] = {name: pick(tables, labels)[0] for name, labels in COSTS.items()}
    n["flows"] = {name: pick(tables, labels)[0] for name, labels in CASH_FLOWS.items()}

    # Some companies use this label for the profit of their divisions, before head office costs.
    pretax, interest = pick(tables, PRETAX_PROFIT)[0], pick(tables, INTEREST)[0]
    n["margin_warning"] = ""
    if n["operating_income"] and pretax is not None:
        if n["operating_income"] > 0 and n["operating_income"] > (pretax + abs(interest or 0)) * 1.15:
            n["margin_warning"] = ("Operating income is a lot higher than profit before tax. It may only add up the "
                                   "company's divisions, or there were big costs below it, so check it in the filing.")

    n["margin"] = None
    if n["revenue"] and n["operating_income"] is not None:
        n["margin"] = n["operating_income"] / n["revenue"] * 100
    n["cash_and_investments"] = None
    if n["cash"] is not None and n["investments"] is not None:
        n["cash_and_investments"] = n["cash"] + n["investments"]
    return n


def find_restatements(facts, latest, prior):
    """Numbers from last year's 10-K that the latest one changed."""
    before = read_filing(facts, prior, prior["year_end"])
    now = read_filing(facts, latest, prior["year_end"])
    changed = []
    for name, labels in {**LABELS, "leases": ["OperatingLeaseLiability"]}.items():
        label = next((x for x in labels if x in before and x in now), None)
        if label and before[label] != now[label]:
            changed.append({"name": name, "original": before[label], "now": now[label]})
    return changed


def fiscal_years(facts, filings):
    """What each company calls its years. Target's year ending January 2026 is "2025"."""
    names = {}
    for details in facts["facts"].get("us-gaap", {}).values():
        for entry in details["units"].get("USD", []):
            names[entry["accn"]] = entry.get("fy")
    years = [names.get(f["accession"]) for f in filings]
    in_order = all(y is not None for y in years) and all(a - b == 1 for a, b in zip(years, years[1:]))
    return years if in_order else [int(f["year_end"][:4]) for f in filings]
