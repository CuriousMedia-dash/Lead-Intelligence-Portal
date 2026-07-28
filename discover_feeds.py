"""
Lists MoneyControl's published RSS feeds and checks which ones actually respond.
Run this once, then paste the working URLs into MoneyControlRSS.FEEDS.

    python discover_feeds.py
"""

from __future__ import annotations

import re

import feedparser
import requests
from bs4 import BeautifulSoup

INDEX = "https://www.moneycontrol.com/india/newsarticle/rssfeeds/rssfeeds.php"
UA = {"User-Agent": "Mozilla/5.0 (compatible; LeadIntelBot/1.0; +mailto:you@example.com)"}

# Common paths worth probing even if the index page doesn't list them
GUESSES = [
    "https://www.moneycontrol.com/rss/latestnews.xml",
    "https://www.moneycontrol.com/rss/business.xml",
    "https://www.moneycontrol.com/rss/technology.xml",
    "https://www.moneycontrol.com/rss/marketreports.xml",
    "https://www.moneycontrol.com/rss/economy.xml",
    "https://www.moneycontrol.com/rss/results.xml",
    "https://www.moneycontrol.com/rss/iponews.xml",
]


def from_index() -> list[str]:
    """Scrape the feed directory page for .xml links."""
    try:
        html = requests.get(INDEX, headers=UA, timeout=20).text
    except Exception as exc:
        print(f"  (couldn't load index page: {exc})")
        return []
    soup = BeautifulSoup(html, "lxml")
    found = set()
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if ".xml" in href or "/rss/" in href:
            if href.startswith("/"):
                href = "https://www.moneycontrol.com" + href
            if href.startswith("http"):
                found.add(href)
    # also catch feed URLs sitting in plain text
    for m in re.finditer(r"https?://[^\s\"'<>]+\.xml", html):
        found.add(m.group(0))
    return sorted(found)


def check(url: str) -> tuple[bool, str]:
    try:
        resp = requests.get(url, headers=UA, timeout=20)
        if resp.status_code != 200:
            return False, f"HTTP {resp.status_code}"
        parsed = feedparser.parse(resp.content)
        n = len(parsed.entries)
        if n == 0:
            return False, "0 entries"
        title = parsed.feed.get("title", "?")
        return True, f"{n:>3} entries | {title}"
    except Exception as exc:
        return False, str(exc)[:60]


def main() -> None:
    print("Reading feed directory...\n")
    candidates = sorted(set(from_index()) | set(GUESSES))
    print(f"Testing {len(candidates)} candidate feeds:\n")

    working = []
    for url in candidates:
        ok, note = check(url)
        print(f"  {'OK ' if ok else '-- '} {url}\n      {note}")
        if ok:
            working.append(url)

    print(f"\n{len(working)} working feeds. Paste into MoneyControlRSS.FEEDS:\n")
    print("    FEEDS = [")
    for url in working:
        print(f'        "{url}",')
    print("    ]")


if __name__ == "__main__":
    main()
