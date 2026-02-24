"""
Scrapes G2, Capterra, and Reddit for negative competitor reviews.

Uses requests + BeautifulSoup for HTML scraping with Claude API as fallback
for intelligent extraction when HTML structure is unexpected.
"""
import json
import random
import re
import time
from datetime import datetime, timedelta
from urllib.parse import quote_plus, urljoin

import requests
from bs4 import BeautifulSoup

from config import (
    ANTHROPIC_API_KEY,
    COMPETITORS,
    MAX_REVIEW_AGE_MONTHS,
    PROXY_URL,
    REDDIT_QUERY_TEMPLATES,
    REDDIT_SUBREDDITS,
    REQUEST_TIMEOUT,
    SCRAPE_DELAY_MAX,
    SCRAPE_DELAY_MIN,
    TARGET_TITLES,
    USER_AGENTS,
)


def _get_session():
    session = requests.Session()
    if PROXY_URL:
        session.proxies = {"http": PROXY_URL, "https": PROXY_URL}
    return session


def _random_headers():
    return {
        "User-Agent": random.choice(USER_AGENTS),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
        "Cache-Control": "no-cache",
    }


def _rate_limit():
    delay = random.uniform(SCRAPE_DELAY_MIN, SCRAPE_DELAY_MAX)
    time.sleep(delay)


def _is_target_title(title: str) -> bool:
    if not title:
        return False
    title_lower = title.lower()
    return any(t in title_lower for t in TARGET_TITLES)


def _parse_review_date(date_str: str) -> datetime | None:
    if not date_str:
        return None
    date_str = date_str.strip()
    formats = [
        "%B %d, %Y", "%b %d, %Y", "%Y-%m-%d",
        "%m/%d/%Y", "%d %B %Y", "%d %b %Y",
    ]
    for fmt in formats:
        try:
            return datetime.strptime(date_str, fmt)
        except ValueError:
            continue
    # Try relative dates like "2 months ago"
    match = re.search(r"(\d+)\s+(day|week|month|year)s?\s+ago", date_str, re.I)
    if match:
        num = int(match.group(1))
        unit = match.group(2).lower()
        if unit == "day":
            return datetime.now() - timedelta(days=num)
        elif unit == "week":
            return datetime.now() - timedelta(weeks=num)
        elif unit == "month":
            return datetime.now() - timedelta(days=num * 30)
        elif unit == "year":
            return datetime.now() - timedelta(days=num * 365)
    return None


def _is_recent_review(review_date: datetime | None) -> bool:
    if not review_date:
        return True  # Keep if we can't determine date
    cutoff = datetime.now() - timedelta(days=MAX_REVIEW_AGE_MONTHS * 30)
    return review_date >= cutoff


def _parse_company_size(size_str: str) -> int:
    if not size_str:
        return 0
    # Extract numbers from strings like "51-200 employees", "501-1,000", "1001+"
    size_str = size_str.replace(",", "").lower()
    match = re.search(r"(\d+)\s*[-–]\s*(\d+)", size_str)
    if match:
        return (int(match.group(1)) + int(match.group(2))) // 2
    match = re.search(r"(\d+)\+", size_str)
    if match:
        return int(match.group(1))
    match = re.search(r"(\d+)", size_str)
    if match:
        return int(match.group(1))
    return 0


def _extract_with_claude(html_text: str, competitor: str, source: str) -> list[dict]:
    """Use Claude API to extract review data from HTML when structured parsing fails."""
    if not ANTHROPIC_API_KEY:
        return []

    # Truncate HTML to fit context
    html_text = html_text[:30000]

    prompt = f"""Extract all product reviews from this {source} HTML page for {competitor}.

For each review, extract:
- reviewer_name: The reviewer's full name
- job_title: Their job title/role
- company_name: Their company name
- company_size: Company size as a number (estimate from ranges like "51-200")
- star_rating: Rating as integer 1-5
- review_text: The negative/cons part of the review (the complaint)
- review_date: The date of the review

Only include reviews with 1-3 star ratings.
Return as a JSON array. If no reviews found, return [].

HTML:
{html_text}"""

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
                "max_tokens": 4096,
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=60,
        )
        if resp.status_code == 200:
            content = resp.json()["content"][0]["text"]
            # Extract JSON from response
            json_match = re.search(r"\[.*\]", content, re.DOTALL)
            if json_match:
                return json.loads(json_match.group())
    except Exception as e:
        print(f"  Claude extraction failed: {e}")
    return []


# --- G2 Scraper ---

def scrape_g2(competitor_key: str) -> list[dict]:
    competitor = COMPETITORS[competitor_key]
    slug = competitor["g2_slug"]
    max_stars = competitor["max_stars"]
    display_name = competitor["display_name"]
    base_url = f"https://www.g2.com/products/{slug}/reviews"

    print(f"  Scraping G2 for {display_name} (slug: {slug})...")
    session = _get_session()
    all_reviews = []
    page = 1

    while page <= 10:  # Max 10 pages
        params = {
            "page": page,
            "order": "most_recent",
        }
        # Filter by star rating — G2 supports star filters
        star_params = "&".join(f"filters[stars][]={s}" for s in range(1, max_stars + 1))
        url = f"{base_url}?{star_params}&page={page}&order=most_recent"

        try:
            _rate_limit()
            resp = session.get(url, headers=_random_headers(), timeout=REQUEST_TIMEOUT)

            if resp.status_code == 403 or resp.status_code == 429:
                print(f"  G2 blocked (HTTP {resp.status_code}), falling back to Google search...")
                return _scrape_g2_via_google(competitor_key)

            if resp.status_code != 200:
                print(f"  G2 returned HTTP {resp.status_code} for page {page}")
                break

            soup = BeautifulSoup(resp.text, "lxml")
            reviews = _parse_g2_reviews(soup, competitor_key, max_stars)

            if not reviews:
                # Try Claude extraction as fallback
                reviews = _extract_with_claude(resp.text, display_name, "G2")
                for r in reviews:
                    r["source"] = "g2"
                    r["competitor"] = competitor_key
                    r["company_size"] = _parse_company_size(str(r.get("company_size", "")))

            if not reviews:
                print(f"  No more reviews found on page {page}")
                break

            all_reviews.extend(reviews)
            print(f"  Page {page}: found {len(reviews)} reviews")
            page += 1

        except requests.RequestException as e:
            print(f"  Request error on page {page}: {e}")
            if page == 1:
                return _scrape_g2_via_google(competitor_key)
            break

    return all_reviews


def _parse_g2_reviews(soup: BeautifulSoup, competitor_key: str, max_stars: int) -> list[dict]:
    reviews = []
    review_divs = soup.select("div[itemprop='review'], div.nested-ajax-loading")
    if not review_divs:
        review_divs = soup.select("[data-equalizer-watch]")
    if not review_divs:
        review_divs = soup.find_all("div", class_=re.compile(r"review|paper"))

    for div in review_divs:
        try:
            # Star rating
            stars_el = div.select_one("[class*='stars'] [class*='fill'], meta[itemprop='ratingValue']")
            if stars_el:
                if stars_el.get("content"):
                    stars = int(float(stars_el["content"]))
                else:
                    filled = div.select("[class*='star'][class*='fill']")
                    stars = len(filled) if filled else 0
            else:
                star_text = div.get_text()
                star_match = re.search(r"(\d)\s*(?:out of|/)\s*5", star_text)
                stars = int(star_match.group(1)) if star_match else 0

            if stars == 0 or stars > max_stars:
                continue

            # Reviewer name
            name_el = (
                div.select_one("[itemprop='author'], span[class*='name'], a[class*='reviewer']")
            )
            name = name_el.get_text(strip=True) if name_el else ""

            # Job title
            title_el = div.select_one("[class*='title'], [class*='role'], [class*='job']")
            title = title_el.get_text(strip=True) if title_el else ""

            # Company
            company_el = div.select_one("[class*='company'], [class*='org']")
            company = company_el.get_text(strip=True) if company_el else ""

            # Company size
            size_el = div.select_one("[class*='size'], [class*='employee']")
            size_str = size_el.get_text(strip=True) if size_el else ""
            company_size = _parse_company_size(size_str)

            # Review text — get the cons/dislike section
            cons_el = div.select_one(
                "[class*='dislike'], [class*='cons'], [data-testid*='cons']"
            )
            if not cons_el:
                cons_el = div.select_one("div:has(> h3:-soup-contains('Dislike'))")
            review_text = cons_el.get_text(strip=True) if cons_el else ""
            if not review_text:
                # Fall back to full review text
                text_el = div.select_one("[itemprop='reviewBody'], [class*='review-body']")
                review_text = text_el.get_text(strip=True) if text_el else ""

            # Date
            date_el = div.select_one(
                "time, [itemprop='datePublished'], [class*='date']"
            )
            date_str = ""
            if date_el:
                date_str = date_el.get("datetime") or date_el.get("content") or date_el.get_text(strip=True)

            review_date = _parse_review_date(date_str)

            if not name and not company:
                continue

            reviews.append({
                "source": "g2",
                "competitor": competitor_key,
                "reviewer_name": name,
                "job_title": title,
                "company_name": company,
                "company_size": company_size,
                "star_rating": stars,
                "review_text": review_text,
                "review_date": review_date.isoformat() if review_date else "",
                "review_url": "",
            })
        except Exception as e:
            continue

    return reviews


def _scrape_g2_via_google(competitor_key: str) -> list[dict]:
    """Fallback: scrape G2 reviews via Google search results."""
    competitor = COMPETITORS[competitor_key]
    display_name = competitor["display_name"]
    print(f"  Falling back to Google search for G2 {display_name} reviews...")

    queries = [
        f'site:g2.com "{display_name}" review "engineering" 1 star',
        f'site:g2.com "{display_name}" review "engineering" 2 star',
        f'site:g2.com "{display_name}" review "not worth"',
        f'site:g2.com "{display_name}" review "disappointed"',
    ]

    session = _get_session()
    all_reviews = []

    for query in queries:
        _rate_limit()
        url = f"https://www.google.com/search?q={quote_plus(query)}&num=10"
        try:
            resp = session.get(url, headers=_random_headers(), timeout=REQUEST_TIMEOUT)
            if resp.status_code != 200:
                continue

            soup = BeautifulSoup(resp.text, "lxml")
            # Extract snippets from Google results
            results = soup.select("div.g, div[data-sokoban-container]")
            for result in results:
                snippet = result.get_text(" ", strip=True)
                link_el = result.select_one("a[href*='g2.com']")
                link = link_el["href"] if link_el else ""

                # Try to extract info from snippet with Claude
                if ANTHROPIC_API_KEY and snippet:
                    extracted = _extract_with_claude(
                        snippet, display_name, "G2 Google search result"
                    )
                    for r in extracted:
                        r["source"] = "g2"
                        r["competitor"] = competitor_key
                        r["review_url"] = link
                        r["company_size"] = _parse_company_size(str(r.get("company_size", "")))
                        all_reviews.append(r)

        except requests.RequestException as e:
            print(f"  Google search error: {e}")
            continue

    return all_reviews


# --- Capterra Scraper ---

def scrape_capterra(competitor_key: str) -> list[dict]:
    competitor = COMPETITORS[competitor_key]
    slug = competitor["capterra_slug"]
    display_name = competitor["display_name"]
    base_url = f"https://www.capterra.com/p/{slug}/reviews/"

    print(f"  Scraping Capterra for {display_name} (slug: {slug})...")
    session = _get_session()
    all_reviews = []

    # Capterra URL pattern — try common URL patterns
    urls_to_try = [
        f"https://www.capterra.com/p/{slug}/reviews/",
        f"https://www.capterra.com/reviews/{slug}/",
        f"https://www.capterra.com/software/{slug}/reviews/",
    ]

    for base in urls_to_try:
        for page in range(1, 6):  # Max 5 pages
            url = f"{base}?page={page}" if page > 1 else base
            try:
                _rate_limit()
                resp = session.get(url, headers=_random_headers(), timeout=REQUEST_TIMEOUT)

                if resp.status_code == 403 or resp.status_code == 429:
                    print(f"  Capterra blocked, falling back to Google...")
                    return _scrape_capterra_via_google(competitor_key)

                if resp.status_code == 404:
                    break  # Try next URL pattern

                if resp.status_code != 200:
                    continue

                soup = BeautifulSoup(resp.text, "lxml")
                reviews = _parse_capterra_reviews(soup, competitor_key)

                if not reviews:
                    reviews = _extract_with_claude(resp.text, display_name, "Capterra")
                    for r in reviews:
                        r["source"] = "capterra"
                        r["competitor"] = competitor_key
                        r["company_size"] = _parse_company_size(str(r.get("company_size", "")))

                if not reviews:
                    break

                all_reviews.extend(reviews)
                print(f"  Page {page}: found {len(reviews)} reviews")

            except requests.RequestException as e:
                print(f"  Request error: {e}")
                break

        if all_reviews:
            break  # Found reviews with this URL pattern

    if not all_reviews:
        return _scrape_capterra_via_google(competitor_key)

    return all_reviews


def _parse_capterra_reviews(soup: BeautifulSoup, competitor_key: str) -> list[dict]:
    reviews = []
    max_stars = COMPETITORS[competitor_key]["max_stars"]
    review_cards = soup.select("[class*='review-card'], [class*='ReviewCard'], div[itemtype*='Review']")

    for card in review_cards:
        try:
            # Star rating
            rating_el = card.select_one(
                "[class*='rating'], [class*='overall'], [itemprop='ratingValue']"
            )
            if rating_el:
                content = rating_el.get("content") or rating_el.get_text(strip=True)
                try:
                    stars = int(float(content))
                except (ValueError, TypeError):
                    stars_filled = card.select("[class*='star'][class*='fill']")
                    stars = len(stars_filled) if stars_filled else 0
            else:
                stars = 0

            if stars == 0 or stars > max_stars:
                continue

            # Name
            name_el = card.select_one("[class*='reviewer'], [class*='author'], [itemprop='author']")
            name = name_el.get_text(strip=True) if name_el else ""

            # Title
            title_el = card.select_one("[class*='title'], [class*='position'], [class*='role']")
            title = title_el.get_text(strip=True) if title_el else ""

            # Company
            company_el = card.select_one("[class*='company'], [class*='org']")
            company = company_el.get_text(strip=True) if company_el else ""

            # Company size
            size_el = card.select_one("[class*='size'], [class*='employee']")
            size_str = size_el.get_text(strip=True) if size_el else ""
            company_size = _parse_company_size(size_str)

            # Cons/Negative text
            cons_el = card.select_one("[class*='cons'], [class*='Cons'], [class*='negative']")
            review_text = cons_el.get_text(strip=True) if cons_el else ""
            if not review_text:
                text_el = card.select_one("[class*='body'], [class*='text']")
                review_text = text_el.get_text(strip=True) if text_el else ""

            # Date
            date_el = card.select_one("time, [class*='date']")
            date_str = ""
            if date_el:
                date_str = date_el.get("datetime") or date_el.get_text(strip=True)

            review_date = _parse_review_date(date_str)

            if not name and not company:
                continue

            reviews.append({
                "source": "capterra",
                "competitor": competitor_key,
                "reviewer_name": name,
                "job_title": title,
                "company_name": company,
                "company_size": company_size,
                "star_rating": stars,
                "review_text": review_text,
                "review_date": review_date.isoformat() if review_date else "",
                "review_url": "",
            })
        except Exception:
            continue

    return reviews


def _scrape_capterra_via_google(competitor_key: str) -> list[dict]:
    """Fallback: Google search for Capterra reviews."""
    competitor = COMPETITORS[competitor_key]
    display_name = competitor["display_name"]
    print(f"  Falling back to Google search for Capterra {display_name} reviews...")

    session = _get_session()
    query = f'site:capterra.com "{display_name}" review "engineering" ("1" OR "2" OR "3") stars'
    url = f"https://www.google.com/search?q={quote_plus(query)}&num=10"

    try:
        _rate_limit()
        resp = session.get(url, headers=_random_headers(), timeout=REQUEST_TIMEOUT)
        if resp.status_code == 200 and ANTHROPIC_API_KEY:
            return _extract_with_claude(resp.text, display_name, "Capterra Google search results")
    except requests.RequestException as e:
        print(f"  Google search error: {e}")

    return []


# --- Reddit Scraper ---

def scrape_reddit(competitor_key: str) -> list[dict]:
    competitor = COMPETITORS[competitor_key]
    display_name = competitor["display_name"]
    keywords = competitor["keywords"]

    print(f"  Scraping Reddit for {display_name} complaints...")
    session = _get_session()
    all_posts = []
    seen_urls = set()

    for subreddit in REDDIT_SUBREDDITS:
        for query_template in REDDIT_QUERY_TEMPLATES:
            for keyword in [display_name] + keywords[:1]:
                query = query_template.format(competitor=keyword)
                url = (
                    f"https://www.reddit.com/r/{subreddit}/search.json"
                    f"?q={quote_plus(query)}&restrict_sr=1&sort=relevance&t=year&limit=25"
                )
                try:
                    _rate_limit()
                    headers = _random_headers()
                    headers["Accept"] = "application/json"
                    resp = session.get(url, headers=headers, timeout=REQUEST_TIMEOUT)

                    if resp.status_code == 429:
                        print(f"  Reddit rate limited, waiting 60s...")
                        time.sleep(60)
                        continue

                    if resp.status_code != 200:
                        continue

                    data = resp.json()
                    posts = data.get("data", {}).get("children", [])

                    for post in posts:
                        post_data = post.get("data", {})
                        permalink = post_data.get("permalink", "")
                        full_url = f"https://www.reddit.com{permalink}"

                        if full_url in seen_urls:
                            continue
                        seen_urls.add(full_url)

                        title = post_data.get("title", "")
                        selftext = post_data.get("selftext", "")
                        combined_text = f"{title} {selftext}".lower()

                        # Check if actually negative/complaint
                        negative_signals = [
                            "sucks", "hate", "terrible", "awful", "waste",
                            "not worth", "overpriced", "disappointing",
                            "switched", "alternative", "looking for",
                            "complaint", "problems", "issues", "frustrated",
                        ]
                        if not any(sig in combined_text for sig in negative_signals):
                            # Also check if competitor is mentioned at all
                            if not any(kw.lower() in combined_text for kw in keywords + [display_name.lower()]):
                                continue

                        created_utc = post_data.get("created_utc", 0)
                        post_date = datetime.fromtimestamp(created_utc) if created_utc else None

                        if post_date and not _is_recent_review(post_date):
                            continue

                        all_posts.append({
                            "source": "reddit",
                            "competitor": competitor_key,
                            "reviewer_name": "",
                            "first_name": "",
                            "last_name": "",
                            "job_title": "",
                            "company_name": "",
                            "company_size": 0,
                            "star_rating": 1,  # Reddit complaints = effective 1 star
                            "review_text": f"{title}\n\n{selftext}"[:2000],
                            "review_date": post_date.isoformat() if post_date else "",
                            "review_url": full_url,
                            "reddit_username": post_data.get("author", ""),
                            "subreddit": subreddit,
                            "upvotes": post_data.get("ups", 0),
                            "needs_manual_review": True,
                        })

                except requests.RequestException as e:
                    print(f"  Reddit error: {e}")
                    continue
                except (json.JSONDecodeError, KeyError):
                    continue

    print(f"  Found {len(all_posts)} Reddit posts about {display_name}")
    return all_posts


def scrape_source(source: str, competitor_key: str | None = None) -> list[dict]:
    """Main entry point for scraping. Returns list of raw lead dicts."""
    competitors_to_scrape = (
        [competitor_key] if competitor_key else list(COMPETITORS.keys())
    )

    all_leads = []
    scrape_fn = {
        "g2": scrape_g2,
        "capterra": scrape_capterra,
        "reddit": scrape_reddit,
    }

    if source not in scrape_fn:
        print(f"Unknown source: {source}. Choose from: g2, capterra, reddit")
        return []

    fn = scrape_fn[source]
    for comp in competitors_to_scrape:
        if comp not in COMPETITORS:
            print(f"Unknown competitor: {comp}")
            continue
        print(f"\n[{source.upper()}] Scraping {COMPETITORS[comp]['display_name']}...")
        leads = fn(comp)
        all_leads.extend(leads)
        print(f"  Total raw leads from {comp}: {len(leads)}")

    return all_leads
