"""
MoneyControl -> Startup section scraper.

IMPORTANT: news sites redesign their markup regularly. The selectors below are
written defensively (try a specific one, fall back to a generic one), but you
should still verify them with `python -m scrapers.moneycontrol --debug` before
trusting a scheduled run. See README for how to re-derive selectors in 2 minutes.
"""

from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .base import BaseScraper, Lead

# Funding signals worth pulling out of the headline/summary for lead scoring
FUNDING_RE = re.compile(
    r"(?:\$|Rs\.?\s?|INR\s?)\s?[\d,.]+\s?(?:crore|cr|lakh|million|mn|billion|bn)?",
    re.IGNORECASE,
)
STAGE_RE = re.compile(
    r"\b(pre-seed|seed|pre-series\s?[A-J]|series\s?[A-J]|bridge|angel|debt|IPO)\b",
    re.IGNORECASE,
)


class MoneyControlStartups(BaseScraper):
    name = "moneycontrol"
    base = "https://www.moneycontrol.com"
    start_urls = [
        "https://www.moneycontrol.com/news/business/startup/",
        # listing pages are paginated as .../startup/page-2/ etc.
        "https://www.moneycontrol.com/news/business/startup/page-2/",
        "https://www.moneycontrol.com/news/business/startup/page-3/",
    ]

    def parse_list(self, html: str, page_url: str) -> list[Lead]:
        soup = BeautifulSoup(html, "lxml")
        leads: list[Lead] = []

        # MoneyControl has long used <ul id="cagetory"> (yes, misspelled in their
        # own markup) with one <li class="clearfix"> per article. Fall back to a
        # generic "list item that contains an h2 with a link" if that's gone.
        items = soup.select("ul#cagetory li.clearfix")
        if not items:
            items = [li for li in soup.select("li") if li.find(["h2", "h3"]) and li.find("a", href=True)]

        for li in items:
            heading = li.find(["h2", "h3"])
            anchor = heading.find("a", href=True) if heading else li.find("a", href=True)
            if not anchor:
                continue

            url = urljoin(self.base, anchor["href"])
            if "/news/" not in url:
                continue  # skip nav / promo links

            title = (anchor.get("title") or anchor.get_text(strip=True) or "").strip()
            if not title:
                continue

            para = li.find("p")
            summary = para.get_text(" ", strip=True) if para else ""

            span = li.find("span")
            published = span.get_text(" ", strip=True) if span else ""

            blob = f"{title} {summary}"
            amount = FUNDING_RE.search(blob)
            stage = STAGE_RE.search(blob)

            leads.append(
                Lead(
                    source=self.name,
                    title=title,
                    url=url,
                    published_at=published,
                    summary=summary,
                    company=self._guess_company(title),
                    sector="startup",
                    funding_stage=stage.group(0).title() if stage else "",
                    funding_amount=amount.group(0).strip() if amount else "",
                )
            )

        return leads

    # ---------- optional second pass ----------

    def enrich(self, lead: Lead) -> Lead:
        """Open the article page for author + full body. Costs one request per lead,
        so call it selectively (e.g. only on leads that matched FUNDING_RE)."""
        soup = BeautifulSoup(self.fetch(lead.url), "lxml")

        author = soup.select_one(".article_author a, .author_name, [rel=author]")
        if author:
            lead.author = author.get_text(strip=True)

        body = soup.select_one("#contentdata, .content_wrapper, article")
        if body and not lead.summary:
            lead.summary = body.get_text(" ", strip=True)[:500]

        tags = [t.get_text(strip=True) for t in soup.select(".tags_first_line a, .tag_list a")]
        lead.tags = ", ".join(tags[:8])
        return lead

    @staticmethod
    def _guess_company(title: str) -> str:
        """Crude heuristic: startup headlines usually lead with the company name.
        Replace with an NER model or an LLM call when you want real accuracy."""
        m = re.match(r"^([A-Z][\w&.\-]*(?:\s[A-Z][\w&.\-]*){0,2})\b", title.strip())
        return m.group(1) if m else ""


if __name__ == "__main__":
    import logging, sys

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    scraper = MoneyControlStartups()
    scraper.start_urls = scraper.start_urls[:1]  # one page for a smoke test
    for lead in scraper.run()[:10]:
        print(f"- {lead.title}\n  {lead.url}\n  {lead.published_at} | {lead.funding_amount}\n")
    if "--debug" in sys.argv:
        html = scraper.fetch(scraper.start_urls[0])
        open("debug.html", "w", encoding="utf-8").write(html)
        print("Saved debug.html - open it and confirm the selectors.")
