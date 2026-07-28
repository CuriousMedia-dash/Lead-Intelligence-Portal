"""Entry point: python main.py --source moneycontrol [--dry-run] [--enrich]"""

from __future__ import annotations

import argparse
import logging

from dotenv import load_dotenv

from scrapers.moneycontrol import MoneyControlStartups

load_dotenv()

REGISTRY = {
    "moneycontrol": MoneyControlStartups,
    # "yourstory": YourStoryScraper,
    # "inc42": Inc42Scraper,
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="all", help="scraper name or 'all'")
    ap.add_argument("--dry-run", action="store_true", help="print instead of writing to Sheets")
    ap.add_argument("--enrich", action="store_true", help="open each article for extra fields")
    ap.add_argument("--tab", default="leads")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    names = list(REGISTRY) if args.source == "all" else [args.source]
    all_leads = []

    for name in names:
        scraper = REGISTRY[name]()
        leads = scraper.run()
        if args.enrich and hasattr(scraper, "enrich"):
            # only enrich leads that look like funding events - saves requests
            leads = [scraper.enrich(l) if l.funding_amount else l for l in leads]
        all_leads.extend(leads)

    if args.dry_run:
        for lead in all_leads:
            print(f"{lead.published_at:<28} {lead.title[:80]}")
        print(f"\n{len(all_leads)} leads (dry run, nothing written)")
        return

    from sheets import SheetSink

    written = SheetSink().push(all_leads, tab=args.tab)
    print(f"{written} new rows written to Google Sheets")


if __name__ == "__main__":
    main()
