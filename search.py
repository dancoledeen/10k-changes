"""Work out which company someone means, even with a typo or a brand name.

It tries these in order: the exact ticker, a brand we know, company names
that start with what was typed, and then names that are spelled almost the
same. If it isn't sure, it returns a short list to choose from.
"""

import json
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache

import edgar
from compare import tidy_name

BRAND_FILE = edgar.TICKER_FILE.with_name("brands.json")
CLOSE_ENOUGH = 0.74  # 1 means spelled exactly the same
SURE = 0.80


def simplify(text):
    """Lowercase, with no accents or punctuation, so "Arc'teryx" becomes "arcteryx"."""
    text = unicodedata.normalize("NFKD", text.lower()).replace("&", " and ").replace("-", " ")
    text = " ".join("".join(c for c in text if c.isalnum() or c == " ").split())
    return text.removeprefix("the ")


@lru_cache(maxsize=1)
def companies():
    """(ticker, name, simple name) for each company, biggest first."""
    found, seen = [], set()
    for ticker, (cik, name) in edgar.load_tickers().items():
        if cik not in seen:  # some companies have several tickers, like GOOGL and GOOG
            seen.add(cik)
            found.append((ticker, tidy_name(name), simplify(tidy_name(name))))
    return found


@lru_cache(maxsize=1)
def brands():
    """{simple brand name: (ticker, brand name)}"""
    owners = json.loads(BRAND_FILE.read_text(encoding="utf-8"))
    return {simplify(brand): (ticker, brand) for ticker, names in owners.items() for brand in names}


def company_name(ticker):
    return tidy_name(edgar.load_tickers()[ticker][1])


def likeness(typed, name):
    """How alike two spellings are, from 0 to 1. "lulu lemon" should match "lululemon athletica"."""
    words = name.split()
    count = len(typed.split())
    options = {name, words[0] if words else ""}
    options |= {" ".join(words[i:i + count]) for i in range(len(words) - count + 1)}
    squeezed = typed.replace(" ", "")
    best = 0
    for option in options:
        if abs(len(option) - len(typed)) > 4 and option != name:
            continue
        matcher = SequenceMatcher(None, squeezed, option.replace(" ", ""))
        if matcher.real_quick_ratio() > best and matcher.quick_ratio() > best:
            best = max(best, matcher.ratio())
    return best


def close_spellings(typed):
    """[(score, ticker, brand or "")], best first. Bigger companies win near ties."""
    everyone = companies()
    scored = []
    for place, (ticker, _, name) in enumerate(everyone):
        score = likeness(typed, name)
        if score >= CLOSE_ENOUGH:
            scored.append((score - 0.12 * place / len(everyone), ticker, ""))
    for name, (ticker, brand) in brands().items():
        score = SequenceMatcher(None, typed.replace(" ", ""), name.replace(" ", "")).ratio()
        if score >= CLOSE_ENOUGH:
            scored.append((score, ticker, brand))
    best = {}
    for item in sorted(scored, key=lambda item: -item[0]):
        best.setdefault(item[1], item)  # one entry per company
    return list(best.values())


def find(text):
    """Returns (ticker, note, choices).

    ticker is the company to show, or None if we aren't sure.
    note tells the visitor what we guessed. It's empty for an exact match.
    choices is a list of (ticker, name) to pick from.
    """
    typed = simplify(text)
    if not typed:
        return None, "", []

    exact = text.strip().upper().replace(".", "-")
    is_ticker = exact in edgar.load_tickers()
    same_name = [ticker for ticker, _, name in companies() if name == typed]
    starts = [(place, ticker) for place, (ticker, _, name) in enumerate(companies())
              if (name + " ").startswith(typed + " ")]
    if is_ticker:
        # TEAM is Atlassian's ticker, but there is also a company called Team. Ask in cases like that.
        own_name = simplify(company_name(exact)).startswith(typed)
        others = [ticker for ticker in same_name if ticker != exact]
        if len(typed) < 4 or own_name or not others:
            return exact, "", []
        return None, "", [(ticker, company_name(ticker)) for ticker in [exact] + others]
    if same_name:
        return same_name[0], "", []
    if typed in brands():
        ticker, brand = brands()[typed]
        return ticker, f"{brand} is part of {company_name(ticker)}.", []

    if not starts:  # maybe it's a later word, like Disney in "Walt Disney"
        starts = [(place, ticker) for place, (ticker, _, name) in enumerate(companies())
                  if len(typed) >= 4 and f" {typed} " in f" {name} "]
    if not starts:  # nothing has it as a whole word, so allow part of a word, like "chipot"
        starts = [(place, ticker) for place, (ticker, _, name) in enumerate(companies())
                  if len(typed) >= 3 and name.startswith(typed)]
    if starts:
        first, ticker = starts[0]
        # Go straight there if it's the only one, or far bigger than the rest, like Delta Air Lines.
        if len(starts) == 1 or starts[1][0] >= 8 * (first + 1):
            return ticker, f"Closest match for \"{text.strip()}\": {company_name(ticker)}.", []
        return None, "", [(t, company_name(t)) for _, t in starts[:8]]

    close = close_spellings(typed) if len(typed) >= 4 else []
    if len(typed) == 4:  # short words look like lots of others, so be stricter
        close = [item for item in close if item[0] >= SURE]
    if close:
        score, ticker, brand = close[0]
        if score >= SURE and (len(close) == 1 or score - close[1][0] >= 0.04):
            what = f"{brand}, which is part of {company_name(ticker)}" if brand else company_name(ticker)
            return ticker, f"Closest match for \"{text.strip()}\": {what}.".replace("..", "."), []
        return None, "", [(t, company_name(t)) for _, t, _ in close[:8]]

    return None, "", []
