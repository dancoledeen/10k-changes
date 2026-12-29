# 10-K changes

Compares Chipotle's latest 10-K with the previous one and writes a one-page web report. It covers revenue, operating margin, debt, leases, cash and investments, and explains why they changed. It links to both filings.

You need Python 3 and nothing else. To make the report:

```bash
python3 compare.py
```

Then open `reports/CMG.html` in a browser. Printing it gives you one page.

## How it works

1. `compare.py` asks SEC EDGAR for Chipotle's list of filings and finds the 10-Ks.
2. It gets the numbers from the SEC's data feed, where companies label every figure they report. If a number is missing, it stops with an error.
3. It works out the changes.
4. `report.py` writes the page. The summary sentences are templates filled in with the math.

## The "Why it changed" section

Cost shares and cash flows are calculated from the SEC numbers. Management's reasons can't be calculated, so they are short notes in `notes/CMG.json`, written from Item 7 of the 10-K.

The notes are tied to one filing. When a new 10-K comes out, the old ones disappear from the page and `compare.py` reminds you to write new ones. Read Item 7, update the text, and change `filing` to the new accession number (the ID in the filing's SEC link).

When a later 10-K changes an older number, the report uses the later one and says so at the bottom.

## Good to know

- Chipotle has no debt, so leases get their own row. They are the money it owes on future rent.
- Investments are Treasury and corporate debt securities. Stakes in other companies are left out.
- The labels in `TAGS` were checked for Chipotle only. Other companies use different ones.
- The SEC asks scripts to identify themselves. If it ever refuses the download, set `SEC_USER_AGENT` to your name and email.

## Tests

```bash
python3 -m unittest discover tests
```
