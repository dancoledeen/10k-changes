# 10-K changes

Compares a company's latest 10-K with the previous one and writes a one-page web report. It covers revenue, operating margin, debt, leases, cash and investments, and links to both filings.

You need Python 3 and nothing else. Give it a stock ticker:

```bash
python3 compare.py CMG
```

Then open `reports/CMG.html` in a browser. Printing it gives you one page.

## The website

```bash
python3 website.py
```

Open http://localhost:8000 and type a ticker, a company name or a brand. Spelling mistakes are fine. Only your computer can open that address. Press Ctrl+C in the terminal to stop it.

To put it online, use a host that runs Python, with `python3 website.py` as the start command. The site uses the `PORT` setting that hosts provide.

## How it works

1. `compare.py` looks up the ticker and runs everything.
2. `edgar.py` gets the company's 10-K list and its numbers from the SEC. Companies label every figure they report, and the tool looks for those labels.
3. `search.py` works out which company you meant. Brands and their owners are in `data/brands.json`, so you can add more.
4. `website.py` is the search page and serves reports in the browser.
5. `report.py` writes the page. The sentences are templates filled in with the math.

Companies use different labels for the same thing, so `edgar.py` has a list of labels to try for each number. If none of them is there, the report says "Not found". The bottom of each report shows which labels were used, so you can check them.

When a later 10-K changes an older number, the report uses the later one and says so.

## What it doesn't cover

- Banks, brokers and insurers. They report their results differently.
- Foreign companies that file a 20-F or 40-F.
- Companies with fewer than two 10-Ks.
- Operating margin for companies that don't report operating income, such as Nike and Exxon.
- Debt for companies that only report it by division, such as Ford, or leave part of it unlabeled, such as Caterpillar.

A small "Check" note under the table means a number needs a second look. For example, Disney uses the operating income label for the combined profit of its divisions.

Check important numbers against the filing before you rely on them. Debt is the hardest one, because companies split it up in many ways.

## Management's reasons

The report works out cost shares and cash flows by itself. It can't work out management's reasons, so it links to the 10-K, where they are in Item 7.

You can add your own summary of them in `notes/`. See `notes/CMG.json` for an example. Notes are tied to one filing by its accession number (the ID in the filing's SEC link), so they disappear from the page when a new 10-K comes out.

## Good to know

- `data/tickers.json` is a copy of the SEC's ticker list from December 2026. For a newer listing, use the company's CIK number from sec.gov instead of the ticker.
- The SEC asks scripts to identify themselves. If it ever refuses the download, set `SEC_USER_AGENT` to your name and email.

## Tests

```bash
python3 -m unittest discover tests
```
