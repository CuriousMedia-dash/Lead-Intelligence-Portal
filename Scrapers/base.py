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
        """Check robots.txt using the SAME session/User-Agent as real requests.

        RobotFileParser.read() uses urllib with the agent 'Python-urllib/x.y',
        which many WAFs block outright. A 403 on robots.txt makes the parser set
        disallow_all=True, so the check reports a prohibition the site never
        expressed. Fetching it ourselves keeps the check honest in both
        directions: we see the real policy, and we still obey it.
        """
        if not self.respect_robots:
            return True

        p = urlparse(url)
        base = f"{p.scheme}://{p.netloc}"

        if base not in self._robots:
            self._robots[base] = self._load_robots(base)

        rp = self._robots[base]
        if rp is None:          # no readable policy published
            return True
        return rp.can_fetch(USER_AGENT, url)

    def _load_robots(self, base: str):
        """Returns a parser, or None when the site publishes no usable policy."""
        try:
            resp = self.session.get(f"{base}/robots.txt", timeout=15)
        except Exception as exc:
            log.warning("robots.txt unreachable for %s (%s) - proceeding", base, exc)
            return None

        if resp.status_code in (401, 403):
            # The site is refusing us at the server level. Not a robots policy,
            # but it is still a refusal - don't hammer it.
            log.warning("robots.txt returned %s for %s - treating as refusal",
                        resp.status_code, base)
            rp = robotparser.RobotFileParser()
            rp.disallow_all = True
            return rp

        if resp.status_code >= 400:
            log.info("no robots.txt at %s (HTTP %s) - proceeding",
                     base, resp.status_code)
            return None

        rp = robotparser.RobotFileParser()
        rp.parse(resp.text.splitlines())
        return rp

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