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
from report import STYLE

KEEP_FOR = 60 * 60  # remember a finished report for an hour
MOST_KEPT = 200

saved = {}  # {ticker: (time it was made, page)}
one_at_a_time = threading.Lock()  # be polite to the SEC, and save memory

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
    return f'<form class="search" action="/search"><a href="/">10-K changes</a>{search_form(text)}</form>{LOADING}'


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
        return simple_page("No match", f"<p>Nothing matched \"{escape(text)}\". Check the spelling, or try the ticker. "
                           "Some brands have a different company name. Google's is Alphabet, for example.</p>",
                           search_bar(text))
    links = "".join(f'<li><a href="/report?ticker={quote(ticker)}">{escape(compare.tidy_name(name))} ({escape(ticker)})</a></li>'
                    for ticker, name in matches)
    return simple_page("Which company?", f'<ul class="matches">{links}</ul>', search_bar(text))


def pick_match(text, matches):
    """The ticker to go straight to, or None if we should ask."""
    if len(matches) == 1:
        return matches[0][0]
    word = text.strip().lower()
    if matches and matches[0][0] == word.upper().replace(".", "-"):
        # TEAM is Atlassian's ticker, but there is also a company called Team. Ask in cases like that.
        ticker, name = matches[0]
        other_name = any(other.lower().split()[0] == word for _, other in matches[1:])
        if len(word) < 4 or name.lower().startswith(word) or not other_name:
            return ticker
    return None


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
        values = {key: value[0][:60] for key, value in parse_qs(url.query).items()}
        try:
            if url.path == "/":
                self.reply(200, home_page())
            elif url.path == "/search":
                text = values.get("q", "").strip()
                matches = edgar.search(text) if text else []
                ticker = pick_match(text, matches)
                if ticker:
                    self.send_response(302)
                    self.send_header("Location", f"/report?ticker={quote(ticker)}")
                    self.end_headers()
                else:
                    self.reply(200, matches_page(text, matches))
            elif url.path == "/report":
                self.reply(200, report_page(values.get("ticker", "").strip().upper().replace(".", "-")))
            else:
                self.reply(404, simple_page("Page not found", "", search_bar()))
        except edgar.CannotCompare as problem:
            self.reply(422, simple_page("Can't compare this one", f"<p>{escape(str(problem))}</p>", search_bar()))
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
