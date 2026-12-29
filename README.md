# 10-K changes

Compares Chipotle's latest 10-K with the previous one and writes a one-page web report. It covers revenue, operating margin, debt, leases, cash and investments, with a link to each filing.

You need Python 3 and nothing else. To make the report:

```bash
python3 compare.py
```

Then open `reports/CMG.html` in a browser. Printing it gives you one page.

## How it works

1. `compare.py` asks SEC EDGAR for Chipotle's list of filings and finds the 10-Ks.
2. It gets the numbers from the SEC's data feed, where companies label every figure they report. If a number is missing, it stops with an error.
3. It works out the changes.
4. `report.py` writes the page. The summary sentences are templates filled in with the math, with no AI involved.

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
