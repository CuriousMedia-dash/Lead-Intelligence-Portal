"""Shared plumbing for every site scraper."""

from __future__ import annotations

import hashlib
import logging
import time
import urllib.robotparser as robotparser
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from urllib.parse import urlparse

import requests
from tenacity import retry, stop_after_attempt, wait_exponential

log = logging.getLogger(__name__)

USER_AGENT = (
    "LeadIntelBot/1.0 (+https://your-domain.example/bot; contact@your-domain.example)"
)


@dataclass
class Lead:
    """One normalised row. Every scraper must emit this shape."""

    source: str                    # "moneycontrol"
    title: str
    url: str
    published_at: str = ""         # ISO-8601 if you can parse it, else raw string
    summary: str = ""
    company: str = ""              # extracted entity, if any
    sector: str = ""
    funding_stage: str = ""
    funding_amount: str = ""
    investors: str = ""
    author: str = ""
    tags: str = ""
    scraped_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds")
    )

    @property
    def dedupe_key(self) -> str:
        """Stable ID so re-runs don't create duplicate rows."""
        return hashlib.sha256(self.url.strip().lower().encode()).hexdigest()[:16]

    def to_row(self, columns: list[str]) -> list[str]:
        d = asdict(self)
        d["dedupe_key"] = self.dedupe_key
        return [str(d.get(c, "")) for c in columns]


# Column order in the sheet. Add fields here and in Lead together.
COLUMNS = [
    "dedupe_key", "source", "title", "url", "published_at", "summary",
    "company", "sector", "funding_stage", "funding_amount", "investors",
    "author", "tags", "scraped_at",
]


class BaseScraper:
    """Subclass this per site. Override `name`, `start_urls`, and `parse_list`."""

    name: str = "base"
    start_urls: list[str] = []
    delay_seconds: float = 2.0     # be polite; don't hammer the origin
    respect_robots: bool = True

    def __init__(self) -> None:
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-IN,en;q=0.9",
            }
        )
        self._robots: dict[str, robotparser.RobotFileParser] = {}

    # ---------- fetching ----------

    def _allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        root = urlparse(url)
        base = f"{root.scheme}://{root.netloc}"
        if base not in self._robots:
            rp = robotparser.RobotFileParser()
            rp.set_url(f"{base}/robots.txt")
            try:
                rp.read()
            except Exception as exc:              # robots unreachable -> assume allowed
                log.warning("robots.txt unreadable for %s: %s", base, exc)
                rp = None
            self._robots[base] = rp
        rp = self._robots[base]
        return True if rp is None else rp.can_fetch(USER_AGENT, url)

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=2, min=2, max=20))
    def fetch(self, url: str) -> str:
        if not self._allowed(url):
            raise PermissionError(f"robots.txt disallows {url}")
        log.info("GET %s", url)
        resp = self.session.get(url, timeout=25)
        resp.raise_for_status()
        time.sleep(self.delay_seconds)
        return resp.text

    # ---------- to be implemented by subclasses ----------

    def parse_list(self, html: str, page_url: str) -> list[Lead]:
        raise NotImplementedError

    def run(self) -> list[Lead]:
        leads: list[Lead] = []
        for url in self.start_urls:
            try:
                leads.extend(self.parse_list(self.fetch(url), url))
            except Exception as exc:
                log.error("scrape failed for %s: %s", url, exc)
        # in-run dedupe
        seen, unique = set(), []
        for lead in leads:
            if lead.dedupe_key not in seen:
                seen.add(lead.dedupe_key)
                unique.append(lead)
        log.info("[%s] %d unique leads", self.name, len(unique))
        return unique
