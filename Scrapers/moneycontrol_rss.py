"""
MoneyControl via RSS - the sanctioned route.

RSS is published for machine consumption, so no bot-blocking, no selector
guesswork, and a schema that survives site redesigns. Emits the same `Lead`
objects as the HTML scraper, so sheets.py and main.py are unchanged.

Discover available feeds first:
    python discover_feeds.py
Then paste the ones you want into FEEDS below.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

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

# Keywords that mark an item as startup/funding relevant. RSS feeds are broad,
# so we filter client-side rather than relying on a startup-only feed existing.
RELEVANT = re.compile(
    r"\b(startup|start-up|funding|funded|raises?|raised|valuation|unicorn|"
    r"venture|VC|seed|series\s?[A-J]|acquire[sd]?|acquisition|IPO|founder)\b",
    re.IGNORECASE,
)


class MoneyControlRSS(BaseScraper):
    name = "moneycontrol"
    delay_seconds = 1.0

    # Verify these with discover_feeds.py - feed paths do change.
    FEEDS = [
        "https://www.moneycontrol.com/rss/latestnews.xml",
        "https://www.moneycontrol.com/rss/business.xml",
        "https://www.moneycontrol.com/rss/technology.xml",
    ]

    filter_relevant = True   # set False to ingest everything

    def __init__(self, feeds: list[str] | None = None):
        super().__init__()
        self.start_urls = feeds or self.FEEDS

    def parse_list(self, xml: str, page_url: str) -> list[Lead]:
        feed = feedparser.parse(xml)
        leads: list[Lead] = []

        for entry in feed.entries:
            title = (entry.get("title") or "").strip()
            url = (entry.get("link") or "").strip()
            if not title or not url:
                continue

            summary = re.sub(r"<[^>]+>", "", entry.get("summary", "")).strip()

            blob = f"{title} {summary}"
            if self.filter_relevant and not RELEVANT.search(blob):
                continue

            amount = FUNDING_RE.search(blob)
            stage = STAGE_RE.search(blob)

            leads.append(
                Lead(
                    source=self.name,
                    title=title,
                    url=url,
                    published_at=self._iso_date(entry),
                    summary=summary[:500],
                    company=self._guess_company(title),
                    sector="startup",
                    funding_stage=stage.group(0).title() if stage else "",
                    funding_amount=amount.group(0).strip() if amount else "",
                    author=entry.get("author", ""),
                    tags=", ".join(t.get("term", "") for t in entry.get("tags", []))[:200],
                )
            )

        return leads

    # feedparser gives us a parsed time tuple when the date is well-formed
    @staticmethod
    def _iso_date(entry) -> str:
        parsed = entry.get("published_parsed") or entry.get("updated_parsed")
        if parsed:
            return datetime(*parsed[:6], tzinfo=timezone.utc).isoformat(timespec="seconds")
        return entry.get("published", "")

    @staticmethod
    def _guess_company(title: str) -> str:
        m = re.match(r"^([A-Z][\w&.\-]*(?:\s[A-Z][\w&.\-]*){0,2})\b", title.strip())
        return m.group(1) if m else ""


if __name__ == "__main__":
    import logging

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    for lead in MoneyControlRSS().run()[:15]:
        print(f"- {lead.title}")
        print(f"  {lead.published_at} | {lead.company} | {lead.funding_amount}")
        print(f"  {lead.url}\n")
