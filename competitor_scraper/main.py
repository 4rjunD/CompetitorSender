#!/usr/bin/env python3
"""
Competitor Complaint Scraper — CLI entry point.

Scrapes negative reviews about engineering intelligence competitors
from G2, Capterra, and Reddit. Finds reviewer emails and sends
targeted switch-pitch emails.

Usage:
    python main.py scrape --source g2
    python main.py scrape --source capterra --competitor jellyfish
    python main.py scrape --source reddit
    python main.py find-emails
    python main.py score
    python main.py leads --min-score 30 --limit 20
    python main.py push --min-score 30
    python main.py push --min-score 30 --dry-run
    python main.py export --format csv --output leads.csv
    python main.py run-all
    python main.py stats
"""
import argparse
import sys
import os

# Add the script directory to path so imports work regardless of cwd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import ANTHROPIC_API_KEY, COMPETITORS, GMAIL_ADDRESS, MIN_LEAD_SCORE
from connector import export_leads, push_leads
from db import (
    get_all_leads,
    get_leads,
    get_leads_without_emails,
    get_stats,
    init_db,
    record_scrape_run,
    update_lead_email,
)
from email_finder import find_email
from lead_processor import process_raw_leads, rescore_all_leads
from scraper import scrape_source


def cmd_scrape(args):
    """Scrape reviews from a source."""
    source = args.source
    competitor = args.competitor

    if competitor and competitor not in COMPETITORS:
        print(f"Unknown competitor: {competitor}")
        print(f"Available: {', '.join(COMPETITORS.keys())}")
        return

    print(f"\nScraping {source.upper()}...")
    raw_leads = scrape_source(source, competitor)
    print(f"\nRaw leads scraped: {len(raw_leads)}")

    if raw_leads:
        stored, qualified = process_raw_leads(raw_leads)
        comp_label = competitor or "all"
        record_scrape_run(source, comp_label, stored, qualified)
        print(f"Stored: {stored} | Qualified (score >= {MIN_LEAD_SCORE}): {qualified}")
    else:
        print("No leads found.")


def cmd_find_emails(args):
    """Find emails for leads missing them."""
    leads = get_leads_without_emails()
    if not leads:
        print("No leads need email lookup.")
        return

    print(f"\nFinding emails for {len(leads)} leads...")
    found = 0
    verified = 0

    for i, lead in enumerate(leads, 1):
        first = lead.get("first_name", "")
        last = lead.get("last_name", "")
        company = lead.get("company_name", "")

        if not first or not company:
            continue

        print(f"  [{i}/{len(leads)}] {first} {last} @ {company}...", end=" ")
        result = find_email(first, last, company)

        if result["email"]:
            update_lead_email(lead["id"], result["email"], result["verified"])
            found += 1
            if result["verified"]:
                verified += 1
            print(f"-> {result['email']} ({result['method']})")
        else:
            print(f"-> not found ({result['method']})")

    print(f"\nEmails found: {found} | Verified: {verified}")


def cmd_score(args):
    """Re-score all leads."""
    print("Re-scoring all leads...")
    updated = rescore_all_leads()
    print(f"Updated {updated} lead scores.")


def cmd_leads(args):
    """Show leads sorted by score."""
    min_score = args.min_score
    limit = args.limit

    leads = get_leads(min_score=min_score, limit=limit)
    if not leads:
        print(f"No leads with score >= {min_score}")
        return

    print(f"\n{'#':>3} {'Score':>5} {'Stars':>5} {'Name':<25} {'Company':<20} "
          f"{'Title':<25} {'Email':<30} {'Source':<8}")
    print("-" * 145)

    for i, lead in enumerate(leads, 1):
        name = f"{lead.get('first_name', '')} {lead.get('last_name', '')}".strip()
        print(f"{i:>3} {lead.get('lead_score', 0):>5} "
              f"{lead.get('star_rating', 0):>5}* "
              f"{name:<25.25} {(lead.get('company_name') or ''):<20.20} "
              f"{(lead.get('job_title') or ''):<25.25} "
              f"{(lead.get('email') or 'N/A'):<30.30} "
              f"{(lead.get('source') or ''):<8}")

    print(f"\nShowing {len(leads)} leads (min score: {min_score})")


def cmd_push(args):
    """Push qualified leads to emailer."""
    min_score = args.min_score
    dry_run = args.dry_run

    if not GMAIL_ADDRESS and not os.environ.get("CORE_EMAILER_DB"):
        print("No email sender configured.")
        print("Set GMAIL_ADDRESS + GMAIL_APP_PASSWORD for direct send,")
        print("or CORE_EMAILER_DB for core emailer integration.")
        print("Use --dry-run to preview what would be sent.")
        if not dry_run:
            return

    push_leads(min_score=min_score, dry_run=dry_run)


def cmd_export(args):
    """Export leads to CSV or JSON."""
    fmt = args.format
    output = args.output
    min_score = args.min_score

    leads = get_leads(min_score=min_score)
    if not leads:
        print(f"No leads with score >= {min_score}")
        return

    export_leads(leads, fmt=fmt, output_path=output)


def cmd_run_all(args):
    """Full pipeline: scrape all sources → find emails → score → push."""
    dry_run = args.dry_run

    # Step 1: Scrape all sources
    for source in ["g2", "capterra", "reddit"]:
        print(f"\n{'='*60}")
        print(f"SCRAPING {source.upper()}")
        print(f"{'='*60}")
        raw_leads = scrape_source(source)
        if raw_leads:
            stored, qualified = process_raw_leads(raw_leads)
            record_scrape_run(source, "all", stored, qualified)
            print(f"Stored: {stored} | Qualified: {qualified}")

    # Step 2: Find emails
    print(f"\n{'='*60}")
    print("FINDING EMAILS")
    print(f"{'='*60}")
    leads = get_leads_without_emails()
    found = 0
    for lead in leads:
        first = lead.get("first_name", "")
        last = lead.get("last_name", "")
        company = lead.get("company_name", "")
        if not first or not company:
            continue
        result = find_email(first, last, company)
        if result["email"]:
            update_lead_email(lead["id"], result["email"], result["verified"])
            found += 1
    print(f"Emails found: {found}")

    # Step 3: Re-score
    print(f"\n{'='*60}")
    print("SCORING LEADS")
    print(f"{'='*60}")
    rescore_all_leads()

    # Step 4: Push
    print(f"\n{'='*60}")
    print("PUSHING TO EMAILER")
    print(f"{'='*60}")
    push_leads(dry_run=dry_run)

    # Step 5: Stats
    print(f"\n{'='*60}")
    print("FINAL STATS")
    print(f"{'='*60}")
    _print_stats()


def cmd_stats(args):
    """Show statistics."""
    _print_stats()


def _print_stats():
    stats = get_stats()
    print(f"\n{'='*50}")
    print("COMPETITOR SCRAPER STATS")
    print(f"{'='*50}")
    print(f"  Total leads:        {stats['total_leads']}")
    print(f"  Qualified (30+):    {stats['qualified_leads']}")
    print(f"  With email:         {stats['with_email']}")
    print(f"  Verified email:     {stats['verified_email']}")
    print(f"  Pushed to emailer:  {stats['pushed']}")
    print(f"  Needs manual review:{stats['needs_manual']}")

    if stats["by_competitor"]:
        print(f"\n  By Competitor:")
        for row in stats["by_competitor"]:
            print(f"    {row['competitor']:<15} {row['cnt']:>4} leads  "
                  f"(avg score: {row['avg_score']:.0f})")

    if stats["by_source"]:
        print(f"\n  By Source:")
        for row in stats["by_source"]:
            print(f"    {row['source']:<15} {row['cnt']:>4} leads")

    if stats["recent_runs"]:
        print(f"\n  Recent Scrape Runs:")
        for run in stats["recent_runs"][:5]:
            print(f"    {run['run_date'][:19]}  {run['source']:<10} "
                  f"{run['competitor']:<15} found={run['leads_found']} "
                  f"qualified={run['leads_qualified']}")


def main():
    parser = argparse.ArgumentParser(
        description="Competitor Complaint Scraper — scrape negative reviews, find emails, send switch-pitch",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py scrape --source g2
  python main.py scrape --source capterra --competitor jellyfish
  python main.py scrape --source reddit
  python main.py find-emails
  python main.py score
  python main.py leads --min-score 30 --limit 20
  python main.py push --min-score 30 --dry-run
  python main.py export --format csv --output leads.csv
  python main.py run-all --dry-run
  python main.py stats
        """,
    )
    subparsers = parser.add_subparsers(dest="command", help="Command to run")

    # scrape
    p_scrape = subparsers.add_parser("scrape", help="Scrape reviews from a source")
    p_scrape.add_argument("--source", required=True, choices=["g2", "capterra", "reddit"],
                          help="Source to scrape")
    p_scrape.add_argument("--competitor", help="Specific competitor key (e.g., jellyfish)")
    p_scrape.set_defaults(func=cmd_scrape)

    # find-emails
    p_emails = subparsers.add_parser("find-emails", help="Find emails for leads missing them")
    p_emails.set_defaults(func=cmd_find_emails)

    # score
    p_score = subparsers.add_parser("score", help="Re-score all leads")
    p_score.set_defaults(func=cmd_score)

    # leads
    p_leads = subparsers.add_parser("leads", help="View leads sorted by score")
    p_leads.add_argument("--min-score", type=int, default=0, help="Minimum lead score")
    p_leads.add_argument("--limit", type=int, default=50, help="Max leads to show")
    p_leads.set_defaults(func=cmd_leads)

    # push
    p_push = subparsers.add_parser("push", help="Push leads to emailer")
    p_push.add_argument("--min-score", type=int, default=MIN_LEAD_SCORE,
                         help="Minimum score to push")
    p_push.add_argument("--dry-run", action="store_true", help="Preview without sending")
    p_push.set_defaults(func=cmd_push)

    # export
    p_export = subparsers.add_parser("export", help="Export leads to file")
    p_export.add_argument("--format", choices=["csv", "json"], default="csv",
                          help="Export format")
    p_export.add_argument("--output", help="Output file path")
    p_export.add_argument("--min-score", type=int, default=0, help="Minimum lead score")
    p_export.set_defaults(func=cmd_export)

    # run-all
    p_all = subparsers.add_parser("run-all", help="Full pipeline: scrape → emails → score → push")
    p_all.add_argument("--dry-run", action="store_true", help="Preview without sending emails")
    p_all.set_defaults(func=cmd_run_all)

    # stats
    p_stats = subparsers.add_parser("stats", help="Show statistics")
    p_stats.set_defaults(func=cmd_stats)

    args = parser.parse_args()

    if not args.command:
        parser.print_help()
        return

    # Validate config
    if not ANTHROPIC_API_KEY:
        print("WARNING: ANTHROPIC_API_KEY not set. Claude-powered extraction/email guessing disabled.")
        print("Set it with: export ANTHROPIC_API_KEY=your-key\n")

    # Init DB
    init_db()

    # Run command
    args.func(args)


if __name__ == "__main__":
    main()
