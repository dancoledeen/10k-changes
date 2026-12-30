"""Run with:  python3 -m unittest discover tests

These use small made-up numbers, so they work without the internet.
"""

import io
import json
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import compare
import edgar
import report
import search
import website

YEARLY = {  # label: value for year i (1 to 5), for things measured over a whole year
    "Revenues": lambda i: i * 100e6,
    "OperatingIncomeLoss": lambda i: i * 10e6,
    "CostDirectLabor": lambda i: i * 20e6 + (5e6 if i == 5 else 0),
    "NetCashProvidedByUsedInOperatingActivities": lambda i: 10e6,
    "PaymentsForRepurchaseOfCommonStock": lambda i: 30e6,
    "PaymentsToAcquirePropertyPlantAndEquipment": lambda i: 10e6,
}
YEAR_END = {  # things measured on the last day of the year
    "LongTermDebt": lambda i: 0,
    "OperatingLeaseLiability": lambda i: 50e6,
    "CashAndCashEquivalentsAtCarryingValue": lambda i: 20e6,
    "MarketableSecuritiesCurrent": lambda i: 5e6,
    "HeldToMaturitySecuritiesNoncurrent": lambda i: 5e6,
}


def sample(without=()):
    """Five fake years of filings, 2021 to 2025. Each 10-K repeats the year before, like real ones."""
    recent = {k: [] for k in ["form", "accessionNumber", "reportDate", "filingDate", "primaryDocument"]}
    labels = {}
    for i in range(1, 6):
        for key, value in zip(recent, ["10-K", f"1-{i}", f"{2020 + i}-12-31", f"{2021 + i}-02-01", "doc.htm"]):
            recent[key].append(value)
        for label, amount in {**YEARLY, **YEAR_END}.items():
            for j in (i - 1, i):
                if j == 0 or label in without:
                    continue
                entry = {"val": amount(j), "end": f"{2020 + j}-12-31", "accn": f"1-{i}", "fy": 2020 + i, "form": "10-K"}
                if label in YEARLY:
                    entry["start"] = f"{2020 + j}-01-01"
                labels.setdefault(label, {"units": {"USD": []}})["units"]["USD"].append(entry)
    submissions = {"cik": "123", "name": "TEST CO", "sic": "5812", "filings": {"recent": recent, "files": []}}
    return submissions, {"facts": {"us-gaap": labels}}


def page_for(submissions, facts):
    return report.make_page(compare.build("TEST", submissions, facts), compare.percent_change)


class PickingNumbers(unittest.TestCase):
    def test_skips_quarters(self):
        _, facts = sample()
        facts["facts"]["us-gaap"]["Revenues"]["units"]["USD"].append(
            {"val": 1, "start": "2025-10-01", "end": "2025-12-31", "accn": "1-5", "fy": 2025, "form": "10-K"})
        table = edgar.read_filing(facts, {"accession": "1-5"}, "2025-12-31")
        self.assertEqual(table["Revenues"], 500e6)

    def test_first_label_wins(self):
        self.assertEqual(edgar.pick([{"B": 2, "A": 1}], ["A", "B"]), (1, ["A"]))
        self.assertEqual(edgar.pick([{}], ["A"]), (None, []))

    def test_flags_changed_number_and_uses_new_one(self):
        submissions, facts = sample()
        self.assertEqual(compare.build("TEST", submissions, facts)["restatements"], [])
        for entry in facts["facts"]["us-gaap"]["Revenues"]["units"]["USD"]:
            if entry["accn"] == "1-5" and entry["end"] == "2024-12-31":
                entry["val"] = 410e6
        data = compare.build("TEST", submissions, facts)
        self.assertEqual(data["restatements"], [{"name": "revenue", "original": 400e6, "now": 410e6}])
        self.assertEqual(data["history"][-2]["revenue"], 410e6)


class Debt(unittest.TestCase):
    """The shapes are from real filings, in millions."""

    def test_adds_short_and_long_term(self):  # Walmart
        table = {"ShortTermBorrowings": 6596, "LongTermDebtCurrent": 3542, "LongTermDebtNoncurrent": 34624, "LongTermDebt": 38166}
        self.assertEqual(edgar.find_debt(table)[0], 44762)

    def test_debt_current_already_includes_the_rest(self):  # Pfizer
        table = {"DebtCurrent": 3154, "LongTermDebtCurrent": 2997, "OtherShortTermBorrowings": 157, "LongTermDebtNoncurrent": 61641}
        self.assertEqual(edgar.find_debt(table)[0], 64795)

    def test_does_not_count_due_soon_twice(self):  # McDonald's
        table = {"LongTermDebt": 39973, "LongTermDebtNoncurrent": 39973, "LongTermDebtCurrent": 725, "CommercialPaper": 798}
        amount, _, warning = edgar.find_debt(table)
        self.assertEqual(amount, 39973)
        self.assertTrue(warning)

    def test_reported_with_leases(self):  # Target
        table = {"LongTermDebtAndCapitalLeaseObligationsCurrent": 2130, "LongTermDebtAndCapitalLeaseObligations": 14326, "LongTermDebt": 14398}
        amount, _, warning = edgar.find_debt(table)
        self.assertEqual(amount, 16456)
        self.assertIn("finance leases", warning)

    def test_company_gives_a_total(self):  # Oracle
        table = {"DebtLongtermAndShorttermCombinedAmount": 129541, "DebtCurrent": 7199}
        self.assertEqual(edgar.find_debt(table)[0], 129541)

    def test_not_found_when_part_is_missing(self):  # Caterpillar
        table = {"LongTermDebtNoncurrent": 30696, "ShortTermBorrowings": 5514,
                 "LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths": 7000}
        self.assertIsNone(edgar.find_debt(table)[0])

    def test_not_found(self):
        self.assertIsNone(edgar.find_debt({"CommercialPaper": 5})[0])


class Investments(unittest.TestCase):
    def test_not_counted_twice_when_already_in_cash(self):  # Target
        table = {"CashCashEquivalentsAndShortTermInvestments": 5488, "ShortTermInvestments": 4611}
        self.assertEqual(edgar.find_investments(table, 5488)[0], 0)


class Warnings(unittest.TestCase):
    def test_division_profit_labeled_as_operating_income(self):  # Disney
        submissions, facts = sample()
        labels = facts["facts"]["us-gaap"]
        self.assertEqual(compare.build("TEST", submissions, facts)["cautions"], [])
        pretax = [{**e, "val": e["val"] * 0.7} for e in labels["OperatingIncomeLoss"]["units"]["USD"]]
        labels[edgar.PRETAX_PROFIT[0]] = {"units": {"USD": pretax}}
        self.assertIn("divisions", compare.build("TEST", submissions, facts)["cautions"][0])


class TooManyRequests(unittest.TestCase):
    def busy(self, times):
        """A stand-in for the SEC that says "too many requests" a few times first."""
        answers = [urllib.error.HTTPError("url", 429, "busy", {}, None)] * times + [io.BytesIO(b'{"ok": 1}')]
        return mock.patch("urllib.request.urlopen", side_effect=answers)

    def test_waits_and_tries_again(self):
        with self.busy(2), mock.patch("time.sleep"):
            self.assertEqual(edgar.download("https://example.com"), {"ok": 1})

    def test_gives_up_with_a_clear_message(self):
        with self.busy(9), mock.patch("time.sleep"), self.assertRaisesRegex(edgar.CannotCompare, "Wait a minute"):
            edgar.download("https://example.com")


class Refusals(unittest.TestCase):
    def test_banks(self):
        submissions, facts = sample()
        submissions["sic"] = "6021"
        with self.assertRaises(edgar.CannotCompare):
            compare.build("TEST", submissions, facts)

    def test_unknown_ticker(self):
        with self.assertRaises(edgar.CannotCompare):
            edgar.find_cik("NOTATICKER")
        self.assertEqual(edgar.find_cik("brk.b"), edgar.find_cik("BRK-B"))

    def test_no_revenue(self):
        with self.assertRaises(edgar.CannotCompare):
            compare.build("TEST", *sample(without=["Revenues"]))

    def test_too_few_filings(self):
        submissions, facts = sample()
        submissions["filings"]["recent"]["form"][1:] = ["20-F"] * 4
        with self.assertRaises(edgar.CannotCompare):
            compare.build("TEST", submissions, facts)


class Searching(unittest.TestCase):
    def check(self, pairs):
        for typed, ticker in pairs.items():
            with self.subTest(typed=typed):
                self.assertEqual(search.find(typed)[0], ticker)

    def test_exact(self):
        self.check({"cmg": "CMG", "GE": "GE", "brk.b": "BRK-B", " AAPL ": "AAPL", "chipotle": "CMG", "disney": "DIS",
                    "mcdonald's": "MCD", "coca cola": "KO", "apple": "AAPL", "delta": "DAL"})
        self.assertEqual(search.find("CMG")[1], "")

    def test_typos(self):
        self.check({"starbuks": "SBUX", "chipolte": "CMG", "wallmart": "WMT", "nikee": "NKE", "dinsey": "DIS",
                    "lulu lemon": "LULU", "micosoft": "MSFT", "netflx": "NFLX"})
        self.assertIn("Starbucks", search.find("starbuks")[1])  # it says what it guessed

    def test_brands(self):
        self.check({"arc'teryx": "AS", "arcterix": "AS", "north face": "VFC", "gogle": "GOOGL", "instagram": "META"})
        self.assertIn("Amer Sports", search.find("arcteryx")[1])

    def test_every_brand_has_a_real_owner(self):
        for ticker, _ in search.brands().values():
            self.assertIn(ticker, edgar.load_tickers())

    def test_asks_when_not_sure(self):
        for typed in ["general", "team"]:
            ticker, _, choices = search.find(typed)
            self.assertIsNone(ticker)
            self.assertGreater(len(choices), 1)

    def test_nonsense_finds_nothing(self):
        self.assertEqual(search.find("zzzzqq"), (None, "", []))
        self.assertEqual(search.find("  "), (None, "", []))

    def test_typed_text_cannot_add_code_to_the_page(self):
        self.assertNotIn("<script>bad", website.matches_page("<script>bad", []))
        self.assertNotIn("<b>", website.add_note(website.NOTE_SPOT, "<b>starbuks", "SBUX"))


class Math(unittest.TestCase):
    def test_percent_change(self):
        self.assertAlmostEqual(compare.percent_change(200, 150), -25)
        self.assertIsNone(compare.percent_change(0, 5))
        self.assertIsNone(compare.percent_change(-10, 5))

    def test_yearly_math(self):
        latest = compare.build("TEST", *sample())["history"][-1]
        self.assertAlmostEqual(latest["margin"], 10)
        self.assertEqual(latest["cash_and_investments"], 30e6)

    def test_money(self):
        self.assertEqual([report.money(v) for v in [0, 748.6e6, 999.7e6, 11.926e9, -5e6]],
                         ["$0", "$749M", "$1.00B", "$11.93B", "-$5.0M"])

    def test_names(self):
        self.assertEqual(compare.tidy_name("COSTCO WHOLESALE CORP /NEW"), "Costco Wholesale")
        self.assertEqual(compare.tidy_name("NIKE, Inc."), "Nike")


class Page(unittest.TestCase):
    def test_page_has_changes_and_links(self):
        page = page_for(*sample())
        self.assertIn("+25.0%", page)
        self.assertIn("There was no debt in either year.", page)
        self.assertIn("/123/15/doc.htm", page)
        self.assertIn("/123/14/doc.htm", page)

    def test_missing_numbers_say_not_found(self):
        page = page_for(*sample(without=["OperatingIncomeLoss", "LongTermDebt", "CashAndCashEquivalentsAtCarryingValue"]))
        self.assertIn("Operating margin wasn&#x27;t found", page)
        self.assertIn("Debt wasn&#x27;t found", page)
        self.assertIn("Not found in the SEC data.", page)

    def test_reasons_come_from_the_math(self):
        text = dict(report.reasons(compare.build("TEST", *sample())["history"], {}))
        self.assertNotIn("Revenue", text)  # needs management's notes
        self.assertIn("labor went from 20.0% to 21.0%", text["Costs"])
        self.assertIn("$30M more than operations brought in", text["Cash"])

    def test_notes_only_used_for_their_own_filing(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "CMG.json").write_text(json.dumps({"filing": "1-5", "revenue": "Reason"}))
            self.assertEqual(compare.load_notes("CMG", {"accession": "1-5"}, Path(folder))["revenue"], "Reason")
            self.assertEqual(compare.load_notes("CMG", {"accession": "1-6"}, Path(folder)), {})


if __name__ == "__main__":
    unittest.main()
