"""
Lead processor — extracts names, dedupes, scores, and qualifies leads.
"""
import re
from datetime import datetime

from config import (
    COMPETITORS,
    MIN_COMPANY_SIZE,
    MIN_LEAD_SCORE,
    PAIN_KEYWORDS,
    TARGET_TITLES,
)
from db import get_all_leads, update_lead_score, upsert_lead


def process_raw_leads(raw_leads: list[dict]) -> tuple[int, int]:
    """
    Process raw scraped leads: split names, filter titles, dedup, store in DB.
    Returns (total_found, qualified_count).
    """
    stored = 0
    qualified = 0

    for lead in raw_leads:
        # Split reviewer name into first/last
        name = lead.get("reviewer_name", "").strip()
        first, last = _split_name(name)
        lead["first_name"] = first
        lead["last_name"] = last

        # Parse company size if it's a string
        if isinstance(lead.get("company_size"), str):
            lead["company_size"] = _parse_size(lead["company_size"])

        # Set defaults for reddit
        if not lead.get("needs_manual_review"):
            lead["needs_manual_review"] = False

        # Filter: skip non-target titles (unless no title info available)
        title = lead.get("job_title", "")
        if title and not _is_target_title(title):
            continue

        # Filter: skip small companies (if size known)
        size = lead.get("company_size", 0)
        if size > 0 and size < MIN_COMPANY_SIZE:
            continue

        # Filter: skip old reviews
        review_date = lead.get("review_date", "")
        if review_date and not _is_recent(review_date):
            continue

        # Score the lead
        score = score_lead(lead)
        lead["lead_score"] = score

        # Store in DB (upsert handles dedup via UNIQUE constraint)
        lead_id = upsert_lead(lead)
        if lead_id:
            stored += 1
            if score >= MIN_LEAD_SCORE:
                qualified += 1

    return stored, qualified


def score_lead(lead: dict) -> int:
    """Score a lead based on star rating, title, company size, pain signals, recency."""
    score = 0

    # Star rating — lower = more unhappy = better lead
    stars = lead.get("star_rating", 0)
    if stars == 1:
        score += 30
    elif stars == 2:
        score += 20
    elif stars == 3:
        score += 10

    # Title seniority
    title = (lead.get("job_title") or "").lower()
    if any(t in title for t in ["vp", "director", "head", "cto", "chief"]):
        score += 25
    elif "manager" in title:
        score += 15
    elif any(t in title for t in ["lead", "principal", "senior"]):
        score += 10

    # Company size
    size = lead.get("company_size", 0)
    if size >= 500:
        score += 20
    elif size >= 200:
        score += 15
    elif size >= 50:
        score += 10

    # Pain keywords in review text
    review_text = (lead.get("review_text") or "").lower()
    for kw in PAIN_KEYWORDS:
        if kw in review_text:
            score += 5

    # Recency
    review_date = lead.get("review_date", "")
    if review_date:
        try:
            dt = datetime.fromisoformat(review_date)
            months_old = (datetime.now() - dt).days / 30
            if months_old <= 3:
                score += 15
            elif months_old <= 6:
                score += 10
            elif months_old <= 12:
                score += 5
        except (ValueError, TypeError):
            pass

    # Reddit posts with high upvotes = strong signal
    upvotes = lead.get("upvotes", 0)
    if upvotes and upvotes >= 50:
        score += 15
    elif upvotes and upvotes >= 20:
        score += 10
    elif upvotes and upvotes >= 5:
        score += 5

    return score


def rescore_all_leads():
    """Re-score all leads in the database."""
    leads = get_all_leads()
    updated = 0
    for lead in leads:
        new_score = score_lead(lead)
        if new_score != lead.get("lead_score", 0):
            update_lead_score(lead["id"], new_score)
            updated += 1
    return updated


def _split_name(name: str) -> tuple[str, str]:
    """Split a full name into first and last name."""
    if not name:
        return ("", "")
    parts = name.strip().split()
    if len(parts) == 1:
        return (parts[0], "")
    return (parts[0], " ".join(parts[1:]))


def _is_target_title(title: str) -> bool:
    if not title:
        return True  # Keep if no title info (filter later)
    title_lower = title.lower()
    return any(t in title_lower for t in TARGET_TITLES)


def _is_recent(date_str: str) -> bool:
    try:
        dt = datetime.fromisoformat(date_str)
        from config import MAX_REVIEW_AGE_MONTHS
        from datetime import timedelta
        cutoff = datetime.now() - timedelta(days=MAX_REVIEW_AGE_MONTHS * 30)
        return dt >= cutoff
    except (ValueError, TypeError):
        return True  # Keep if can't parse


def _parse_size(size_str: str) -> int:
    if not size_str:
        return 0
    size_str = size_str.replace(",", "").lower()
    match = re.search(r"(\d+)\s*[-–]\s*(\d+)", size_str)
    if match:
        return (int(match.group(1)) + int(match.group(2))) // 2
    match = re.search(r"(\d+)\+?", size_str)
    if match:
        return int(match.group(1))
    return 0
