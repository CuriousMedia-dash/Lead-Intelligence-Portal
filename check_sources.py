"""
Tells you, for every configured feed, whether the blocker is:
  - the site's stated robots.txt policy  (respect it - remove the feed)
  - a server-level block on you          (same wall as MoneyControl)
  - nothing, it just works

    python check_sources.py

Reads robots.txt and the feed itself as separate raw requests, so you can see
which layer is saying no.
"""

from __future__ import annotations

import urllib.robotparser as robotparser
from urllib.parse import urlparse

import requests

from scrapers.base import USER_AGENT
from scrapers.feeds import SOURCES

TIMEOUT = 20


def robots_status(feed_url: str) -> tuple[str, str]:
    """Returns (verdict, detail) for the robots.txt layer."""
    p = urlparse(feed_url)
    base = f"{p.scheme}://{p.netloc}"
    robots_url = f"{base}/robots.txt"

    try:
        resp = requests.get(robots_url, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT)
    except Exception as exc:
        return "UNREACHABLE", f"{type(exc).__name__}: {str(exc)[:50]}"

    if resp.status_code in (401, 403):
        # This is the case RobotFileParser misreads as "disallow all"
        return "BLOCKED", f"robots.txt itself returned {resp.status_code}"
    if resp.status_code >= 400:
        return "NONE", f"robots.txt returned {resp.status_code} (no policy published)"

    rp = robotparser.RobotFileParser()
    rp.parse(resp.text.splitlines())
    allowed = rp.can_fetch(USER_AGENT, feed_url)
    star = rp.can_fetch("*", feed_url)

    if allowed:
        return "ALLOWED", "robots.txt permits this path"
    return "DISALLOWED", f"robots.txt forbids this path (wildcard agent: {'ok' if star else 'also forbidden'})"


def feed_status(feed_url: str) -> tuple[str, str]:
    """Returns (verdict, detail) for the feed request itself."""
    try:
        resp = requests.get(feed_url, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT)
    except Exception as exc:
        return "ERROR", f"{type(exc).__name__}: {str(exc)[:50]}"

    if resp.status_code == 200:
        import feedparser
        n = len(feedparser.parse(resp.content).entries)
        return ("OK", f"{n} entries") if n else ("EMPTY", "200 but no entries")
    return "HTTP", f"{resp.status_code}"


def main() -> None:
    print(f"User-Agent: {USER_AGENT}\n")
    print("=" * 78)

    usable: list[str] = []

    for name, source in SOURCES.items():
        print(f"\n{name}")
        for url in source.start_urls:
            r_verdict, r_detail = robots_status(url)
            f_verdict, f_detail = feed_status(url)

            short = url if len(url) < 62 else url[:59] + "..."
            print(f"  {short}")
            print(f"      robots : {r_verdict:<12} {r_detail}")
            print(f"      feed   : {f_verdict:<12} {f_detail}")

            if r_verdict == "DISALLOWED":
                print("      -> site policy says no. Remove this feed.")
            elif f_verdict == "HTTP":
                print("      -> server is blocking you. Remove this feed.")
            elif f_verdict == "OK":
                print("      -> usable")
                usable.append(url)

    print("\n" + "=" * 78)
    print(f"\n{len(usable)} usable feed(s):\n")
    for url in usable:
        print(f"    {url}")

    if not usable:
        print("    (none)")
        print("\nNothing here is reachable from your network. That usually means")
        print("your ISP or IP range is being filtered rather than your code being")
        print("wrong - try a different network before changing anything.")


if __name__ == "__main__":
    main()
