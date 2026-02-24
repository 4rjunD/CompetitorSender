"""
Email finder module.

Finds email addresses using:
1. Company domain lookup (Google SERP or direct guess)
2. Email pattern generation (first.last@, first@, flast@, etc.)
3. SMTP verification (optional)
4. Claude API for intelligent domain/pattern guessing
"""
import re
import smtplib
import socket
import time
from urllib.parse import quote_plus

import dns.resolver
import requests

from config import ANTHROPIC_API_KEY, SMTP_VERIFY, USER_AGENTS


# Common email patterns ordered by likelihood
EMAIL_PATTERNS = [
    "{first}.{last}@{domain}",
    "{first}@{domain}",
    "{first}{last}@{domain}",
    "{f}{last}@{domain}",
    "{first}.{l}@{domain}",
    "{first}_{last}@{domain}",
    "{last}.{first}@{domain}",
    "{f}.{last}@{domain}",
]

# Common corporate email domains to skip
FREE_EMAIL_DOMAINS = {
    "gmail.com", "yahoo.com", "hotmail.com", "outlook.com",
    "aol.com", "icloud.com", "mail.com", "protonmail.com",
    "zoho.com", "yandex.com", "fastmail.com",
}


def find_email(first_name: str, last_name: str, company_name: str) -> dict:
    """
    Find email for a person at a company.
    Returns {"email": str, "verified": bool, "method": str}
    """
    if not first_name or not company_name:
        return {"email": None, "verified": False, "method": None}

    first = first_name.lower().strip()
    last = (last_name or "").lower().strip()
    company = company_name.strip()

    # Step 1: Find company domain
    domain = _find_company_domain(company)
    if not domain:
        return {"email": None, "verified": False, "method": "no_domain"}

    if domain in FREE_EMAIL_DOMAINS:
        return {"email": None, "verified": False, "method": "free_email_domain"}

    # Step 2: Check if domain has MX records
    if not _has_mx_records(domain):
        return {"email": None, "verified": False, "method": "no_mx"}

    # Step 3: Generate candidate emails
    candidates = _generate_candidates(first, last, domain)

    # Step 4: Verify via SMTP (if enabled)
    if SMTP_VERIFY:
        for email in candidates:
            result = _smtp_verify(email, domain)
            if result == "valid":
                return {"email": email, "verified": True, "method": "smtp_verified"}
            elif result == "catch_all":
                # Domain accepts all — use most likely pattern
                return {"email": candidates[0], "verified": False, "method": "catch_all"}
            time.sleep(1)

    # Step 5: If no SMTP or all failed, try Claude to guess
    if ANTHROPIC_API_KEY:
        claude_email = _claude_guess_email(first_name, last_name, company, domain)
        if claude_email:
            return {"email": claude_email, "verified": False, "method": "claude_guess"}

    # Step 6: Return best-guess pattern
    return {"email": candidates[0], "verified": False, "method": "pattern_guess"}


def _find_company_domain(company: str) -> str | None:
    """Find the company's email domain."""
    # Try common patterns first
    clean = re.sub(r"[^a-zA-Z0-9\s]", "", company).strip().lower()
    guesses = [
        f"{clean.replace(' ', '')}.com",
        f"{clean.replace(' ', '')}.io",
        f"{clean.replace(' ', '-')}.com",
        f"{clean.split()[0]}.com" if clean.split() else None,
    ]
    guesses = [g for g in guesses if g]

    # Check which domains have MX records
    for domain in guesses:
        if _has_mx_records(domain):
            return domain

    # Google search fallback
    domain = _google_domain_search(company)
    if domain:
        return domain

    # Claude fallback
    if ANTHROPIC_API_KEY:
        domain = _claude_find_domain(company)
        if domain and _has_mx_records(domain):
            return domain

    return guesses[0] if guesses else None


def _google_domain_search(company: str) -> str | None:
    """Search Google to find company's website domain."""
    try:
        query = f"{company} company website"
        url = f"https://www.google.com/search?q={quote_plus(query)}&num=5"
        headers = {"User-Agent": USER_AGENTS[0]}
        resp = requests.get(url, headers=headers, timeout=10)
        if resp.status_code != 200:
            return None

        # Extract domains from search results
        domains = re.findall(
            r"https?://(?:www\.)?([a-zA-Z0-9-]+\.[a-zA-Z]{2,})", resp.text
        )
        # Filter out search engines and social media
        skip = {
            "google.com", "youtube.com", "facebook.com", "twitter.com",
            "linkedin.com", "wikipedia.org", "crunchbase.com", "glassdoor.com",
            "g2.com", "capterra.com", "reddit.com", "github.com",
        }
        for domain in domains:
            if domain not in skip and _has_mx_records(domain):
                return domain
    except Exception:
        pass
    return None


def _claude_find_domain(company: str) -> str | None:
    """Use Claude to guess company domain."""
    try:
        resp = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": ANTHROPIC_API_KEY,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": "claude-haiku-4-5-20251001",
                "max_tokens": 100,
                "messages": [{
                    "role": "user",
                    "content": (
                        f"What is the primary website domain for the company '{company}'? "
                        "Reply with ONLY the domain (e.g., 'example.com'). "
                        "If you're not sure, reply 'unknown'."
                    ),
                }],
            },
            timeout=15,
        )
        if resp.status_code == 200:
            domain = resp.json()["content"][0]["text"].strip().lower()
            domain = domain.replace("https://", "").replace("http://", "").replace("www.", "").strip("/")
            if "." in domain and "unknown" not in domain and len(domain) < 50:
                return domain
    except Exception:
        pass
    return None


def _has_mx_records(domain: str) -> bool:
    """Check if domain has MX records (can receive email)."""
    try:
        dns.resolver.resolve(domain, "MX")
        return True
    except Exception:
        return False


def _generate_candidates(first: str, last: str, domain: str) -> list[str]:
    """Generate candidate email addresses."""
    candidates = []
    f = first[0] if first else ""
    l = last[0] if last else ""

    for pattern in EMAIL_PATTERNS:
        try:
            email = pattern.format(first=first, last=last, f=f, l=l, domain=domain)
            if last or "{last}" not in pattern:
                candidates.append(email)
        except (KeyError, IndexError):
            continue

    # Deduplicate while preserving order
    seen = set()
    result = []
    for c in candidates:
        if c not in seen and "@" in c:
            seen.add(c)
            result.append(c)
    return result


def _smtp_verify(email: str, domain: str) -> str:
    """
    Verify email via SMTP.
    Returns: "valid", "invalid", "catch_all", or "error"
    """
    try:
        # Get MX server
        mx_records = dns.resolver.resolve(domain, "MX")
        mx_host = str(sorted(mx_records, key=lambda x: x.preference)[0].exchange).rstrip(".")

        # Connect to SMTP
        smtp = smtplib.SMTP(timeout=10)
        smtp.connect(mx_host, 25)
        smtp.helo("verify.check")
        smtp.mail("verify@check.com")
        code, _ = smtp.rcpt(email)
        smtp.quit()

        if code == 250:
            # Check for catch-all by testing a fake address
            try:
                smtp2 = smtplib.SMTP(timeout=10)
                smtp2.connect(mx_host, 25)
                smtp2.helo("verify.check")
                smtp2.mail("verify@check.com")
                fake_code, _ = smtp2.rcpt(f"definitelynotreal9999@{domain}")
                smtp2.quit()
                if fake_code == 250:
                    return "catch_all"
            except Exception:
                pass
            return "valid"
        else:
            return "invalid"

    except (socket.timeout, socket.error):
        return "error"
    except Exception:
        return "error"


def _claude_guess_email(first: str, last: str, company: str, domain: str) -> str | None:
    """Use Claude to guess the most likely email pattern."""
    try:
        resp = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": ANTHROPIC_API_KEY,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": "claude-haiku-4-5-20251001",
                "max_tokens": 100,
                "messages": [{
                    "role": "user",
                    "content": (
                        f"What email format does {company} (domain: {domain}) typically use? "
                        f"For a person named {first} {last}, what would their email be? "
                        "Reply with ONLY the email address. If unsure, reply with "
                        f"'{first}.{last}@{domain}'."
                    ),
                }],
            },
            timeout=15,
        )
        if resp.status_code == 200:
            email = resp.json()["content"][0]["text"].strip().lower()
            if "@" in email and "." in email and len(email) < 100:
                return email
    except Exception:
        pass
    return None
