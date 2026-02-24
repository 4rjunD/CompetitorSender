"""
Connector to core emailer infrastructure.

Two modes:
1. Direct email send via Gmail SMTP (standalone mode)
2. CSV/JSON export for import into external emailer
"""
import csv
import json
import os
import smtplib
import sqlite3
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from config import (
    COMPETITORS,
    CORE_EMAILER_DB,
    FOLLOW_UP_DAYS,
    GMAIL_ADDRESS,
    GMAIL_APP_PASSWORD,
    MAX_FOLLOW_UPS,
    MIN_LEAD_SCORE,
    SENDER_NAME,
)
from db import get_leads, mark_pushed, record_email_send
from templates import (
    extract_top_pain,
    render_template,
    select_template,
    translate_pain,
)


def push_leads(min_score: int = None, dry_run: bool = False) -> int:
    """Push qualified leads to core emailer or send directly."""
    if min_score is None:
        min_score = MIN_LEAD_SCORE

    leads = get_leads(min_score=min_score, pushed=False)
    leads = [l for l in leads if l.get("email")]

    if not leads:
        print("No qualified leads with emails to push.")
        return 0

    print(f"Found {len(leads)} leads ready to push (min score: {min_score})")

    if CORE_EMAILER_DB and os.path.exists(CORE_EMAILER_DB):
        count = _push_to_core_db(leads, dry_run)
    elif GMAIL_ADDRESS and GMAIL_APP_PASSWORD:
        count = _send_via_gmail(leads, dry_run)
    else:
        print("No emailer configured. Use 'export' command to export leads as CSV/JSON.")
        print("Set GMAIL_ADDRESS + GMAIL_APP_PASSWORD env vars for direct sending,")
        print("or set CORE_EMAILER_DB for core emailer integration.")
        return 0

    return count


def _build_template_vars(lead: dict) -> dict:
    competitor_key = lead.get("competitor", "")
    competitor_info = COMPETITORS.get(competitor_key, {})
    review_text = lead.get("review_text", "")

    return {
        "first_name": lead.get("first_name", ""),
        "last_name": lead.get("last_name", ""),
        "company": lead.get("company_name", ""),
        "competitor": competitor_info.get("display_name", competitor_key),
        "pain_point": extract_top_pain(review_text),
        "specific_pain_from_review": (review_text or "")[:150],
        "translated_pain": translate_pain(review_text),
        "sender_name": SENDER_NAME or "The NexFlow Team",
    }


def _send_via_gmail(leads: list[dict], dry_run: bool = False) -> int:
    """Send emails directly via Gmail SMTP."""
    sent = 0

    if dry_run:
        print("\n--- DRY RUN (no emails will be sent) ---\n")

    for lead in leads:
        template_name = select_template(lead.get("review_text", ""))
        variables = _build_template_vars(lead)
        subject, body = render_template(template_name, variables)

        if dry_run:
            print(f"TO: {lead['email']}")
            print(f"SUBJECT: {subject}")
            print(f"TEMPLATE: {template_name}")
            print(f"SCORE: {lead.get('lead_score', 0)}")
            print(f"BODY:\n{body[:200]}...")
            print("-" * 60)
            sent += 1
            continue

        try:
            msg = MIMEMultipart("alternative")
            msg["From"] = GMAIL_ADDRESS
            msg["To"] = lead["email"]
            msg["Subject"] = subject
            msg.attach(MIMEText(body, "plain"))

            with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
                server.login(GMAIL_ADDRESS, GMAIL_APP_PASSWORD)
                server.send_message(msg)

            record_email_send(lead["id"], template_name, subject)
            mark_pushed(lead["id"])
            sent += 1
            print(f"  Sent to {lead['email']} ({lead.get('company_name', 'unknown')})")

            # Rate limit sends
            import time
            time.sleep(2)

        except Exception as e:
            print(f"  Failed to send to {lead['email']}: {e}")

    print(f"\n{'Would send' if dry_run else 'Sent'} {sent} emails")
    return sent


def _push_to_core_db(leads: list[dict], dry_run: bool = False) -> int:
    """Push leads to the core emailer's SQLite database."""
    pushed = 0

    if dry_run:
        print("\n--- DRY RUN (no DB writes) ---\n")

    try:
        conn = sqlite3.connect(CORE_EMAILER_DB)
        for lead in leads:
            template_name = select_template(lead.get("review_text", ""))
            variables = _build_template_vars(lead)
            subject, body = render_template(template_name, variables)

            output = {
                "source": "competitor_scrape",
                "competitor": lead.get("competitor", ""),
                "first_name": lead.get("first_name", ""),
                "last_name": lead.get("last_name", ""),
                "email": lead["email"],
                "company": lead.get("company_name", ""),
                "title": lead.get("job_title", ""),
                "company_size": lead.get("company_size", 0),
                "lead_score": lead.get("lead_score", 0),
                "template": template_name,
                "subject": subject,
                "body": body,
                "follow_up_days": FOLLOW_UP_DAYS,
                "max_follow_ups": MAX_FOLLOW_UPS,
            }

            if dry_run:
                print(f"  Would push: {output['email']} (score: {output['lead_score']})")
                pushed += 1
                continue

            try:
                conn.execute("""
                    INSERT OR IGNORE INTO leads (
                        source, email, first_name, last_name, company,
                        title, subject, body, follow_up_days, max_follow_ups, status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
                """, (
                    output["source"], output["email"], output["first_name"],
                    output["last_name"], output["company"], output["title"],
                    output["subject"], output["body"],
                    output["follow_up_days"], output["max_follow_ups"],
                ))
                mark_pushed(lead["id"])
                pushed += 1
            except sqlite3.Error as e:
                print(f"  DB error for {lead['email']}: {e}")

        conn.commit()
        conn.close()
    except sqlite3.Error as e:
        print(f"Core emailer DB error: {e}")

    print(f"\n{'Would push' if dry_run else 'Pushed'} {pushed} leads to core emailer")
    return pushed


def export_leads(leads: list[dict], fmt: str = "csv", output_path: str = None) -> str:
    """Export leads as CSV or JSON."""
    if not leads:
        print("No leads to export.")
        return ""

    if not output_path:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_path = f"leads_export_{timestamp}.{fmt}"

    if fmt == "json":
        export_data = []
        for lead in leads:
            template_name = select_template(lead.get("review_text", ""))
            variables = _build_template_vars(lead)
            subject, body = render_template(template_name, variables)

            export_data.append({
                "source": "competitor_scrape",
                "competitor": lead.get("competitor", ""),
                "competitor_display": COMPETITORS.get(lead.get("competitor", ""), {}).get("display_name", ""),
                "first_name": lead.get("first_name", ""),
                "last_name": lead.get("last_name", ""),
                "email": lead.get("email", ""),
                "company": lead.get("company_name", ""),
                "title": lead.get("job_title", ""),
                "company_size": lead.get("company_size", 0),
                "star_rating": lead.get("star_rating", 0),
                "lead_score": lead.get("lead_score", 0),
                "review_text": (lead.get("review_text") or "")[:300],
                "template": template_name,
                "subject": subject,
                "follow_up_days": FOLLOW_UP_DAYS,
                "max_follow_ups": MAX_FOLLOW_UPS,
            })

        with open(output_path, "w") as f:
            json.dump(export_data, f, indent=2)

    else:  # CSV
        fieldnames = [
            "source", "competitor", "first_name", "last_name", "email",
            "company", "title", "company_size", "star_rating", "lead_score",
            "review_text_snippet", "template", "subject",
        ]
        with open(output_path, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for lead in leads:
                template_name = select_template(lead.get("review_text", ""))
                variables = _build_template_vars(lead)
                subject, _ = render_template(template_name, variables)

                writer.writerow({
                    "source": lead.get("source", ""),
                    "competitor": lead.get("competitor", ""),
                    "first_name": lead.get("first_name", ""),
                    "last_name": lead.get("last_name", ""),
                    "email": lead.get("email", ""),
                    "company": lead.get("company_name", ""),
                    "title": lead.get("job_title", ""),
                    "company_size": lead.get("company_size", 0),
                    "star_rating": lead.get("star_rating", 0),
                    "lead_score": lead.get("lead_score", 0),
                    "review_text_snippet": (lead.get("review_text") or "")[:200],
                    "template": template_name,
                    "subject": subject,
                })

    print(f"Exported {len(leads)} leads to {output_path}")
    return output_path
