"""
Multi-source RSS ingestion for the lead portal.

Two kinds of source:
  1. Publisher feeds   - Inc42, Entrackr, YourStory, VCCircle. Sites that
                         publish RSS for feed readers.
  2. Google News feeds - Google's documented RSS search endpoint. Lets you
                         query by keyword or scope to a publisher, and returns
                         headline + link + date + source name.

Both emit the same `Lead` objects, so sheets.py is unchanged.

Test a single source:
    python -m scrapers.feeds inc42
List all sources:
    python -m scrapers.feeds
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from urllib.parse import quote_plus

import feedparser

from .base import BaseScraper, Lead

FUNDING_RE = re.compile(
    r"(?:\$|Rs\.?\s?|INR\s?)\s?[\d,.]+\s?(?:crore|cr|lakh|million|mn|billion|bn)?",
    re.IGNORECASE,
)
STAGE_RE = re.compile(
    r"\b(pre-seed|seed|pre-series\s?[A-J]|series\s?[A-J]|bridge|angel|debt|IPO)\b",
    re.IGNORECASE,
)
RELEVANT = re.compile(
    r"\b(startup|start-up|funding|funded|raises?|raised|valuation|unicorn|"
    r"venture|VC|seed|series\s?[A-J]|acquire[sd]?|acquisition|IPO|founder)\b",
    re.IGNORECASE,
)


def google_news(query: str, country: str = "IN", lang: str = "en") -> str:
    """Build a Google News RSS search URL."""
    return (
        f"https://news.google.com/rss/search?q={quote_plus(query)}"
        f"&hl={lang}-{country}&gl={country}&ceid={country}:{lang}"
    )


class RSSSource(BaseScraper):
    """One publisher (or one Google News query set)."""

    delay_seconds = 1.5

    def __init__(self, name: str, feeds: list[str], sector: str = "startup",
                 filter_relevant: bool = True):
        super().__init__()
        self.name = name
        self.start_urls = feeds
        self.sector = sector
        self.filter_relevant = filter_relevant

    def parse_list(self, xml: str, page_url: str) -> list[Lead]:
        feed = feedparser.parse(xml)
        leads: list[Lead] = []

        for entry in feed.entries:
            title = (entry.get("title") or "").strip()
            url = (entry.get("link") or "").strip()
            if not title or not url:
                continue

            summary = re.sub(r"<[^>]+>", " ", entry.get("summary", ""))
            summary = re.sub(r"\s+", " ", summary).strip()

            blob = f"{title} {summary}"
            if self.filter_relevant and not RELEVANT.search(blob):
                continue

            amount = FUNDING_RE.search(blob)
            stage = STAGE_RE.search(blob)

            # Google News nests the real publisher in entry.source
            publisher = ""
            src = entry.get("source")
            if src:
                publisher = src.get("title", "") if isinstance(src, dict) else str(src)

            leads.append(
                Lead(
                    source=f"{self.name}:{publisher}" if publisher else self.name,
                    title=title,
                    url=url,
                    published_at=self._iso_date(entry),
                    summary=summary[:500],
                    company=self._guess_company(title),
                    sector=self.sector,
                    funding_stage=stage.group(0).title() if stage else "",
                    funding_amount=amount.group(0).strip() if amount else "",
                    author=entry.get("author", ""),
                    tags=", ".join(t.get("term", "") for t in entry.get("tags", []))[:200],
                )
            )

        return leads

    @staticmethod
    def _iso_date(entry) -> str:
        parsed = entry.get("published_parsed") or entry.get("updated_parsed")
        if parsed:
            return datetime(*parsed[:6], tzinfo=timezone.utc).isoformat(timespec="seconds")
        return entry.get("published", "")

    @staticmethod
    def _guess_company(title: str) -> str:
        cleaned = re.sub(r"\s+-\s+[^-]+$", "", title).strip()   # strip " - Publisher"
        m = re.match(r"^([A-Z][\w&.\-]*(?:\s[A-Z][\w&.\-]*){0,2})\b", cleaned)
        return m.group(1) if m else ""


# ---------------------------------------------------------------------------
# Source definitions
# ---------------------------------------------------------------------------

def build_sources() -> dict[str, RSSSource]:
    """Only feeds verified by check_sources.py / find_feeds.py belong here.

    Google News feeds were removed: its robots.txt disallows /rss/search for
    all user agents. The endpoint responds, but responding is not permission.
    """
    return {
        "inc42": RSSSource("inc42", [
            "https://inc42.com/feed/",
            "https://inc42.com/buzz/feed/",
        ]),
        "yourstory": RSSSource("yourstory", [
            "https://yourstory.com/feed",
        ]),
        # Add more after confirming them with:  python find_feeds.py
    }


SOURCES = build_sources()


if __name__ == "__main__":
    import logging
    import sys

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if len(sys.argv) < 2:
        print("Available sources:\n")
        for key, src in SOURCES.items():
            print(f"  {key:<20} {len(src.start_urls)} feed(s)")
        print("\nUsage: python -m scrapers.feeds <source>")
        sys.exit(0)

    source = SOURCES[sys.argv[1]]
    leads = source.run()
    for lead in leads[:20]:
        print(f"- {lead.title[:90]}")
        print(f"  {lead.published_at} | {lead.company} | {lead.funding_amount}")
    print(f"\n{len(leads)} leads from {sys.argv[1]}")
