"""
Finds a site's real RSS feed URL instead of guessing at it.

Every well-built site advertises its feed in the HTML head:
    <link rel="alternate" type="application/rss+xml" href="...">
This reads that tag, falls back to common paths, verifies each candidate
parses as a real feed, and checks robots.txt before reporting anything usable.

    python find_feeds.py                          # check the default publisher list
    python find_feeds.py https://entrackr.com     # check specific sites
"""

from __future__ import annotations

import sys
import urllib.robotparser as robotparser
from urllib.parse import urljoin, urlparse

import feedparser
import requests
from bs4 import BeautifulSoup

from scrapers.base import USER_AGENT

HEADERS = {"User-Agent": USER_AGENT}
TIMEOUT = 20

# Indian startup / business publishers worth checking
PUBLISHERS = [
    "https://entrackr.com",
    "https://www.vccircle.com",
    "https://techcrunch.com",
    "https://www.livemint.com",
    "https://www.business-standard.com",
    "https://economictimes.indiatimes.com",
    "https://techcircle.in",
    "https://www.medianama.com",
]

COMMON_PATHS = [
    "/feed", "/feed/", "/rss", "/rss/", "/rss.xml", "/feed.xml",
    "/atom.xml", "/index.xml", "/rss/feed", "/feeds/posts/default",
]


def robots_allows(url: str) -> bool | None:
    """True / False, or None if no policy could be read."""
    p = urlparse(url)
    try:
        resp = requests.get(f"{p.scheme}://{p.netloc}/robots.txt",
                            headers=HEADERS, timeout=TIMEOUT)
    except Exception:
        return None
    if resp.status_code >= 400:
        return None
    rp = robotparser.RobotFileParser()
    rp.parse(resp.text.splitlines())
    return rp.can_fetch(USER_AGENT, url)


def declared_feeds(site: str) -> list[str]:
    """Read <link rel=alternate> tags from the homepage."""
    try:
        resp = requests.get(site, headers=HEADERS, timeout=TIMEOUT)
        resp.raise_for_status()
    except Exception as exc:
        print(f"    homepage unreachable: {type(exc).__name__}")
        return []

    soup = BeautifulSoup(resp.text, "lxml")
    found = []
    for link in soup.find_all("link", rel=lambda v: v and "alternate" in v):
        if "rss" in (link.get("type") or "") or "atom" in (link.get("type") or ""):
            href = link.get("href")
            if href:
                found.append(urljoin(site, href))
    return found


def verify(url: str) -> int | None:
    """Return entry count if this is a real, non-empty feed."""
    try:
        resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        if resp.status_code != 200:
            return None
        n = len(feedparser.parse(resp.content).entries)
        return n or None
    except Exception:
        return None


def investigate(site: str) -> list[str]:
    print(f"\n{site}")

    candidates = declared_feeds(site)
    if candidates:
        print(f"    declared {len(candidates)} feed(s) in <head>")
    else:
        print("    no <link rel=alternate> tag; trying common paths")
        candidates = [urljoin(site, p) for p in COMMON_PATHS]

    usable = []
    seen = set()
    for url in candidates:
        if url in seen:
            continue
        seen.add(url)

        n = verify(url)
        if n is None:
            continue

        allowed = robots_allows(url)
        if allowed is False:
            print(f"    SKIP  {url}\n          {n} entries, but robots.txt disallows it")
            continue

        note = "" if allowed else "  (no robots policy found)"
        print(f"    OK    {url}\n          {n} entries{note}")
        usable.append(url)

    if not usable:
        print("    nothing usable found")
    return usable


def main() -> None:
    sites = sys.argv[1:] or PUBLISHERS
    print(f"Checking {len(sites)} site(s)\n" + "=" * 70)

    all_usable = []
    for site in sites:
        all_usable.extend(investigate(site))

    print("\n" + "=" * 70)
    print(f"\n{len(all_usable)} usable feed(s). Add to feeds.py:\n")
    for url in all_usable:
        print(f'        "{url}",')


if __name__ == "__main__":
    main()
