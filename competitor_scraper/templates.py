"""
Competitor-specific email templates.
"""
from config import PAIN_TRANSLATIONS


TEMPLATE_DIRECT_SWITCH = {
    "subject": "Quick question about {competitor}",
    "body": """Hey {first_name},

Saw you've used {competitor} at {company} — curious if you're still running it.

A lot of eng leaders we talk to say the same thing: great for basic engineering metrics, but doesn't connect to what's actually happening across teams. PRs are one thing, but knowing that marketing scheduled a launch while your sprint is behind — that's what actually prevents fires.

We built NexFlow to close that gap. Same engineering signals you're used to, plus cross-functional correlation across GitHub, Jira, Slack, and Calendar. And instead of another dashboard, it's a Slack bot your team actually uses.

Worth a 15-minute look? When works this week?

{sender_name}""",
}

TEMPLATE_PAIN_SPECIFIC = {
    "subject": "{pain_point} — heard this a lot",
    "body": """Hey {first_name},

I came across your take on {competitor} — specifically the point about {specific_pain_from_review}.

We hear that constantly. {competitor} was built for engineering metrics in isolation. But when your team's real problem is {translated_pain}, a code-metrics dashboard doesn't cut it.

We built NexFlow specifically for that — it connects GitHub + Jira + Slack + Calendar and tells you what's actually at risk, what's blocked, and what to do about it. No dashboard to check. It lives in Slack where your team already works.

Would it be worth a quick look? Happy to show you in 15 minutes.

{sender_name}""",
}

TEMPLATE_FOLLOW_UP = {
    "subject": "Re: Quick question about {competitor}",
    "body": """Hey {first_name},

Just bumping this — wanted to see if you'd be open to a quick look at what we're building.

The short version: NexFlow gives you the engineering intelligence you wanted from {competitor}, plus cross-team correlation and a Slack bot instead of a dashboard. Most teams see value in the first 5 minutes.

If the timing's off, no worries at all. Just don't want you to miss it if {competitor} is still frustrating your team.

{sender_name}""",
}


def extract_top_pain(review_text: str) -> str:
    if not review_text:
        return "engineering metrics frustration"
    text_lower = review_text.lower()
    for keyword in PAIN_TRANSLATIONS:
        if keyword in text_lower:
            return keyword
    return "engineering metrics frustration"


def translate_pain(review_text: str) -> str:
    if not review_text:
        return "getting real operational intelligence that connects to how your team actually works"
    text_lower = review_text.lower()
    for keyword, translation in PAIN_TRANSLATIONS.items():
        if keyword in text_lower:
            return translation
    return "getting real operational intelligence that connects to how your team actually works"


def select_template(review_text: str) -> str:
    if not review_text:
        return "direct_switch"
    text_lower = review_text.lower()
    for keyword in PAIN_TRANSLATIONS:
        if keyword in text_lower:
            return "pain_specific"
    return "direct_switch"


def render_template(template_name: str, variables: dict) -> tuple[str, str]:
    if template_name == "pain_specific":
        template = TEMPLATE_PAIN_SPECIFIC
    elif template_name == "follow_up":
        template = TEMPLATE_FOLLOW_UP
    else:
        template = TEMPLATE_DIRECT_SWITCH

    # Ensure all template keys have at least empty string values
    defaults = {
        "first_name": "", "last_name": "", "company": "", "competitor": "",
        "pain_point": "", "specific_pain_from_review": "", "translated_pain": "",
        "sender_name": "",
    }
    merged = {**defaults, **variables}
    subject = template["subject"].format(**merged)
    body = template["body"].format(**merged)
    return subject, body
