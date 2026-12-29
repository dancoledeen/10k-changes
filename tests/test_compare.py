"""Run with:  python3 -m unittest discover tests

These use small made-up numbers, so they work without the internet.
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import compare
import report


def entry(value, end, accession="A", filed="2026-02-01", start=None, form="10-K"):
    e = {"val": value, "end": end, "accn": accession, "filed": filed, "form": form}
    if start:
        e["start"] = start
    return e


def facts(**tags):
    return {"facts": {"us-gaap": {t: {"units": {"USD": v}} for t, v in tags.items()}}}


def sample():
    """Five fake years of filings, 2021 to 2025, with revenue of 100 to 500."""
    ends = [f"{y}-12-31" for y in range(2021, 2026)]
    recent = {"form": [], "accessionNumber": [], "reportDate": [], "filingDate": [], "primaryDocument": []}
    tags = {t: [] for t in ["Revenues", "OperatingIncomeLoss", "LongTermDebt", "OperatingLeaseLiability",
                            "CashAndCashEquivalentsAtCarryingValue", "MarketableSecuritiesCurrent",
                            "HeldToMaturitySecuritiesNoncurrent"]}
    why = {tags[0]: 10e6 for tags in compare.WHY_TAGS.values()}
    why["PaymentsForRepurchaseOfCommonStock"] = 30e6
    tags.update({t: [] for t in why})
    for i, end in enumerate(ends, 1):
        acc, filed = f"1-{i}", f"{2021 + i}-02-01"
        for key, value in zip(recent, ["10-K", acc, end, filed, "doc.htm"]):
            recent[key].append(value)
        amounts = [i * 100e6, i * 10e6, 0, 50e6, 20e6, 5e6, 5e6, *why.values()]
        for n, (tag, amount) in enumerate(zip(tags, amounts)):
            tags[tag].append(entry(amount, end, acc, filed, f"{end[:4]}-01-01" if n < 2 or tag in why else None))
    return {"filings": {"recent": recent}}, facts(**tags)


class PickingNumbers(unittest.TestCase):
    def test_skips_quarters_and_other_forms(self):
        f = facts(Revenues=[
            entry(25, "2025-12-31", start="2025-10-01"),
            entry(99, "2025-12-31", start="2025-01-01", form="8-K"),
            entry(100, "2025-12-31", start="2025-01-01"),
        ])
        self.assertEqual([v["val"] for v in compare.reported_values(f, "revenue", "2025-12-31")], [100])

    def test_missing_number_stops(self):
        with self.assertRaises(compare.MissingNumber):
            compare.reported_values(facts(), "debt", "2025-12-31")

    def test_uses_second_tag_when_first_is_missing(self):
        f = facts(AvailableForSaleSecuritiesDebtSecuritiesNoncurrent=[entry(7, "2021-12-31")])
        self.assertEqual(compare.reported_values(f, "investments_long", "2021-12-31")[0]["val"], 7)

    def test_flags_restated_number(self):
        submissions, f = sample()
        self.assertEqual(compare.build(submissions, f)["restatements"], [])
        f["facts"]["us-gaap"]["Revenues"]["units"]["USD"].append(
            entry(410e6, "2024-12-31", "1-5", "2026-02-01", "2024-01-01"))
        data = compare.build(submissions, f)
        self.assertEqual(data["restatements"], [{"name": "revenue", "original": 400e6, "now": 410e6}])
        self.assertEqual(data["history"][-2]["revenue"], 410e6)


class Math(unittest.TestCase):
    def test_percent_change(self):
        self.assertAlmostEqual(compare.percent_change(200, 150), -25)
        self.assertIsNone(compare.percent_change(0, 5))

    def test_yearly_math(self):
        latest = compare.build(*sample())["history"][-1]
        self.assertAlmostEqual(latest["margin"], 10)
        self.assertEqual(latest["cash_and_investments"], 30e6)

    def test_money(self):
        self.assertEqual([report.money(v) for v in [0, 748.5e6, 999.7e6, 11.926e9, -5e6]],
                         ["$0", "$748M", "$1.00B", "$11.93B", "-$5M"])


class Page(unittest.TestCase):
    def test_page_has_changes_and_links(self):
        page = report.make_page(compare.build(*sample()), compare.percent_change)
        self.assertIn("+25.0%", page)
        self.assertIn("There was no debt in either year.", page)
        self.assertIn("/1058090/15/doc.htm", page)
        self.assertIn("/1058090/14/doc.htm", page)

    def test_reasons_come_from_the_math(self):
        history = compare.build(*sample())["history"]
        text = dict(report.reasons(history, {}))
        self.assertNotIn("Revenue", text)  # needs management's notes
        self.assertIn("spent $30M buying back", text["Cash"])
        self.assertIn("$30M more than operations brought in", text["Cash"])

    def test_notes_only_used_for_their_own_filing(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "notes.json"
            path.write_text(json.dumps({"filing": "1-5", "revenue": "Reason"}))
            self.assertEqual(compare.load_notes({"accession": "1-5"}, path)["revenue"], "Reason")
            self.assertEqual(compare.load_notes({"accession": "1-6"}, path), {})


if __name__ == "__main__":
    unittest.main()
