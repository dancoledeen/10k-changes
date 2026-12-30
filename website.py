"""The website: type a ticker or company name, get the report.

Run it with:  python3 website.py
Then open http://localhost:8000 in a browser. Press Ctrl+C to stop it.
"""

import os
import threading
import time
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

import compare
import edgar
import search
from report import STYLE

KEEP_FOR = 60 * 60  # remember a finished report for an hour
MOST_KEPT = 200
NOTE_SPOT = "<!-- note -->"

saved = {}  # {ticker: (time it was made, page)}
one_at_a_time = threading.Lock()  # be polite to the SEC, and save memory

OWNER_HINT = "If it's a brand, try the company that owns it. Private companies, like Patagonia, don't file 10-Ks."

LOADING = """<script>
document.querySelectorAll('form').forEach(form => form.addEventListener('submit', () => {
  form.querySelector('button').textContent = 'Loading...';
}));
addEventListener('pageshow', () => document.querySelectorAll('form button').forEach(b => { b.textContent = 'Compare'; }));
</script>"""


def search_form(text=""):
    return (f'<input name="q" value="{escape(text)}" placeholder="Ticker or company name" '
            'aria-label="Ticker or company name" maxlength="60" autocomplete="off" required>'
            "<button>Compare</button>")


def search_bar(text=""):
    return f'<form class="search" action="/search"><a href="/">10-K changes</a>{search_form(text)}</form>{NOTE_SPOT}{LOADING}'


def simple_page(title, body, top=""):
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<style>{STYLE}</style>
</head>
<body>
{top}<main><h1>{escape(title)}</h1>{body}</main>
</body>
</html>
"""


def home_page():
    examples = " ".join(f'<a href="/report?ticker={t}">{name}</a>{end}' for t, name, end in [
        ("CMG", "Chipotle", ","), ("SBUX", "Starbucks", ","), ("AAPL", "Apple", ","), ("WMT", "Walmart", "")])
    return simple_page("See what changed in a company's 10-K", f"""
<p>A 10-K is the yearly report US public companies file with the SEC. Pick a company to compare its latest one with the year before.</p>
<form class="search" style="margin:20px 0" action="/search">{search_form()}</form>
<p>Try {examples}.</p>
<p class="note">A ticker is a company's short code on the stock market. Chipotle's is CMG. Banks, insurers and most foreign companies aren't covered.</p>
{LOADING}""")


def matches_page(text, matches):
    if not matches:
        return simple_page("No match", f"<p>Nothing matched \"{escape(text)}\". {OWNER_HINT}</p>",
                           search_bar(text))
    links = "".join(f'<li><a href="/report?ticker={quote(ticker)}">{escape(name)} ({escape(ticker)})</a></li>'
                    for ticker, name in matches)
    return simple_page("Did you mean one of these?", f'<ul class="matches">{links}</ul><p class="note">Not here? {OWNER_HINT}</p>', search_bar(text))


def add_note(page, typed, ticker):
    """Tell the visitor if we guessed. The note is worked out again here, never taken from the link."""
    found, note, _ = search.find(typed) if typed else (None, "", [])
    if found != ticker or not note:
        return page
    return page.replace(NOTE_SPOT, f'<p class="guess" role="status">{escape(note)} Not right? Search again above.</p>', 1)


def report_page(ticker):
    with one_at_a_time:
        made, page = saved.get(ticker, (0, ""))
        if time.time() - made > KEEP_FOR:
            page = compare.make_report(ticker, search_bar())[1]
            while len(saved) >= MOST_KEPT:
                saved.pop(next(iter(saved)))  # drop the oldest
            saved.pop(ticker, None)
            saved[ticker] = (time.time(), page)
        return page


class Website(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlparse(self.path)
        ticker = typed = ""
        values = {key: value[0][:60] for key, value in parse_qs(url.query).items()}
        try:
            if url.path == "/report":
                ticker = values.get("ticker", "").strip().upper().replace(".", "-")
                typed = values.get("typed", "")
            if url.path == "/":
                self.reply(200, home_page())
            elif url.path == "/search":
                text = values.get("q", "").strip()
                ticker, _, matches = search.find(text)
                if ticker:
                    self.send_response(302)
                    self.send_header("Location", f"/report?ticker={quote(ticker)}&typed={quote(text)}")
                    self.end_headers()
                else:
                    self.reply(200, matches_page(text, matches))
            elif url.path == "/report":
                self.reply(200, add_note(report_page(ticker), typed, ticker))
            else:
                self.reply(404, simple_page("Page not found", "", search_bar()))
        except edgar.CannotCompare as problem:
            page = simple_page("Can't compare this one", f"<p>{escape(str(problem))}</p>", search_bar())
            self.reply(422, add_note(page, typed, ticker))
        except (BrokenPipeError, ConnectionResetError):
            pass  # the visitor left before the page was ready
        except Exception as error:
            self.log_error("Unexpected problem: %r", error)
            self.reply(500, simple_page("Something went wrong", "<p>Try again, or try another company.</p>", search_bar()))

    def reply(self, status, page):
        body = page.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    # Web hosts set PORT and need the site open to visitors. At home, only this computer can open it.
    port = os.environ.get("PORT")
    address = ("0.0.0.0", int(port)) if port else ("127.0.0.1", 8000)
    server = ThreadingHTTPServer(address, Website)
    print(f"Open http://localhost:{address[1]} in your browser. Press Ctrl+C to stop.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
