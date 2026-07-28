"""
Entry point.

    python main.py --list
    python main.py --source inc42 --dry-run
    python main.py --source all --dry-run
    python main.py --source all
"""

from __future__ import annotations

import argparse
import logging

from dotenv import load_dotenv

from scrapers.feeds import SOURCES

load_dotenv()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="all", help="source name or 'all'")
    ap.add_argument("--list", action="store_true", help="list available sources")
    ap.add_argument("--dry-run", action="store_true", help="print instead of writing")
    ap.add_argument("--all-items", action="store_true", help="skip relevance filter")
    ap.add_argument("--tab", default="leads")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    if args.list:
        for key, src in SOURCES.items():
            print(f"  {key:<20} {len(src.start_urls)} feed(s)")
        return

    names = list(SOURCES) if args.source == "all" else [args.source]
    if args.source != "all" and args.source not in SOURCES:
        raise SystemExit(f"Unknown source {args.source!r}. Try --list")

    all_leads = []
    for name in names:
        src = SOURCES[name]
        if args.all_items:
            src.filter_relevant = False
        all_leads.extend(src.run())

    # cross-source dedupe (same story syndicated in several feeds)
    seen, unique = set(), []
    for lead in all_leads:
        if lead.dedupe_key not in seen:
            seen.add(lead.dedupe_key)
            unique.append(lead)

    print(f"\n{len(unique)} unique leads ({len(all_leads) - len(unique)} cross-source dupes removed)")

    if args.dry_run:
        for lead in unique:
            flag = "$" if lead.funding_amount else " "
            print(f"{flag} {lead.published_at[:10]}  {lead.company:<20} {lead.title[:65]}")
        print("\n(dry run, nothing written)")
        return

    from sheets import SheetSink

    written = SheetSink().push(unique, tab=args.tab)
    print(f"{written} new rows written to Google Sheets")


if __name__ == "__main__":
    main()
