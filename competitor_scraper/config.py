"""
Configuration for competitor complaint scraper.

Copy this file or set environment variables to configure.
"""
import os

# --- API Keys ---
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
GMAIL_ADDRESS = os.environ.get("GMAIL_ADDRESS", "")
GMAIL_APP_PASSWORD = os.environ.get("GMAIL_APP_PASSWORD", "")

# --- Sender Info ---
SENDER_NAME = os.environ.get("SENDER_NAME", "")
SENDER_TITLE = os.environ.get("SENDER_TITLE", "")

# --- Database ---
DB_PATH = os.environ.get("COMPETITOR_DB_PATH", "competitor_leads.db")
CORE_EMAILER_DB = os.environ.get("CORE_EMAILER_DB", "")  # Path to core emailer DB, blank = CSV export

# --- Scraping ---
SCRAPE_DELAY_MIN = int(os.environ.get("SCRAPE_DELAY_MIN", "5"))
SCRAPE_DELAY_MAX = int(os.environ.get("SCRAPE_DELAY_MAX", "10"))
REQUEST_TIMEOUT = int(os.environ.get("REQUEST_TIMEOUT", "30"))
MAX_REVIEW_AGE_MONTHS = 18
PROXY_URL = os.environ.get("PROXY_URL", "")  # Optional residential proxy

# --- Lead Scoring ---
MIN_LEAD_SCORE = int(os.environ.get("MIN_LEAD_SCORE", "30"))
SMTP_VERIFY = os.environ.get("SMTP_VERIFY", "true").lower() == "true"

# --- Email ---
FOLLOW_UP_DAYS = 4
MAX_FOLLOW_UPS = 1

# --- User Agent Rotation ---
USER_AGENTS = [
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.1 Safari/605.1.15",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:121.0) Gecko/20100101 Firefox/121.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0",
]

# --- Competitors ---
COMPETITORS = {
    "jellyfish": {
        "display_name": "Jellyfish",
        "g2_slug": "jellyfish-2",
        "capterra_slug": "jellyfish",
        "keywords": ["jellyfish engineering", "jellyfish metrics", "jellyfish platform"],
        "max_stars": 3,
    },
    "swarmia": {
        "display_name": "Swarmia",
        "g2_slug": "swarmia",
        "capterra_slug": "swarmia",
        "keywords": ["swarmia engineering", "swarmia developer"],
        "max_stars": 3,
    },
    "linearb": {
        "display_name": "LinearB",
        "g2_slug": "linearb",
        "capterra_slug": "linearb",
        "keywords": ["linearb", "linear b engineering"],
        "max_stars": 3,
    },
    "hatica": {
        "display_name": "Hatica",
        "g2_slug": "hatica",
        "capterra_slug": "hatica",
        "keywords": ["hatica engineering", "hatica analytics"],
        "max_stars": 3,
    },
    "faros_ai": {
        "display_name": "Faros AI",
        "g2_slug": "faros-ai",
        "capterra_slug": "faros-ai",
        "keywords": ["faros ai", "faros engineering"],
        "max_stars": 3,
    },
    "dx": {
        "display_name": "DX",
        "g2_slug": "dx-devex",
        "capterra_slug": "dx",
        "keywords": ["dx developer experience", "dx platform"],
        "max_stars": 3,
    },
}

# --- Title Filters ---
TARGET_TITLES = [
    "vp engineering", "vp of engineering",
    "director of engineering", "engineering director",
    "head of engineering", "engineering manager",
    "senior engineering manager", "principal engineer",
    "cto", "chief technology officer",
    "vp operations", "director of operations",
    "head of platform", "platform engineering",
    "devops manager", "head of devops",
    "director of developer experience",
]

MIN_COMPANY_SIZE = 50

# --- Pain Keywords ---
PAIN_KEYWORDS = [
    "surveillance", "useless", "waste of money", "cancelled",
    "not worth", "overpriced", "inaccurate", "dashboard nobody uses",
    "developers hate", "switched away", "looking for alternative",
]

PAIN_TRANSLATIONS = {
    "surveillance": "giving your team visibility without making them feel watched",
    "inaccurate": "metrics that actually reflect what's happening, not vanity numbers",
    "overpriced": "getting real operational intelligence without the enterprise price tag",
    "dashboard nobody uses": "putting insights where your team already works instead of another tab to ignore",
    "developers hate": "a tool your engineers actually want to use instead of resent",
    "useless metrics": "signals that predict problems before they happen, not just charts of what already went wrong",
    "useless": "signals that predict problems before they happen, not just charts of what already went wrong",
    "too complex": "getting answers in 10 seconds, not building custom reports for an hour",
    "waste of money": "getting real operational intelligence without the enterprise price tag",
    "not worth": "getting real operational intelligence without the enterprise price tag",
    "cancelled": "a tool your team actually wants to keep using",
    "switched away": "a tool worth switching to — and staying with",
    "looking for alternative": "the alternative eng leaders are actually switching to",
}

# --- Reddit ---
REDDIT_SUBREDDITS = ["devops", "ExperiencedDevs", "sysadmin", "startups", "programming", "softwareengineering"]
REDDIT_QUERY_TEMPLATES = [
    "{competitor} sucks",
    "{competitor} not worth it",
    "{competitor} alternative",
    "switched from {competitor}",
    "{competitor} complaints",
    "{competitor} overpriced",
    "{competitor} review",
]
