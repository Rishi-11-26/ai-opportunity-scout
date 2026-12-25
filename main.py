import os
import re
import json
import html
import hashlib
import urllib.request
import urllib.parse
import urllib.error
import xml.etree.ElementTree as ET

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime


# ============================================================
# AI OPPORTUNITY SCOUT
# Free version: Python standard library + RSS + Telegram
# ============================================================

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

SEEN_FILE = "seen.json"
PROFILE_FILE = "profile.json"

GOOGLE_NEWS_URL = "https://news.google.com/rss/search?"


# ============================================================
# LOAD YOUR PROFILE AND SETTINGS
# ============================================================

def load_profile():
    try:
        with open(PROFILE_FILE, "r", encoding="utf-8") as file:
            return json.load(file)
    except (FileNotFoundError, json.JSONDecodeError):
        print("profile.json not found or invalid. Using defaults.")
        return {}


PROFILE = load_profile()

LIMITS = PROFILE.get("limits", {})

MAX_OPPORTUNITIES = int(
    LIMITS.get("max_opportunities_per_day", 8)
)

MAX_TECH_UPDATES = int(
    LIMITS.get("max_technology_updates_per_day", 5)
)


# ============================================================
# SOURCE CONFIGURATION
#
# Important:
# - Google News RSS searches target the named portals.
# - Direct RSS feeds are used where public feeds are available.
# - We do not bypass logins, CAPTCHAs or anti-bot restrictions.
# - A portal search does not guarantee every listing is indexed.
# ============================================================

SEARCHES = [

    # --------------------------------------------------------
    # INTERNSHIPS: JOB PORTALS
    # --------------------------------------------------------

    (
        "Internships",
        "Indeed",
        'site:in.indeed.com AI ML data science software internship India'
    ),
    (
        "Internships",
        "Naukri",
        'site:naukri.com AI ML data science software internship'
    ),
    (
        "Internships",
        "Internshala",
        'site:internshala.com internship AI ML data science Python'
    ),
    (
        "Internships",
        "LinkedIn",
        'site:linkedin.com/jobs/view AI ML data science software internship India'
    ),
    (
        "Internships",
        "Y Combinator",
        'site:ycombinator.com/jobs internship software engineering AI'
    ),
    (
        "Internships",
        "Y Combinator",
        'site:workatastartup.com internship engineering machine learning'
    ),
    (
        "Internships",
        "Cutshort",
        'site:cutshort.io internship software developer AI ML India'
    ),

    # --------------------------------------------------------
    # INTERNSHIPS: AICTE, UNSTOP AND FORAGE
    # --------------------------------------------------------

    (
        "Internships",
        "AICTE",
        'site:internship.aicte-india.org internship computer science AI data science'
    ),
    (
        "Internships",
        "AICTE",
        'site:aicte-india.org internship students engineering technology'
    ),
    (
        "Internships",
        "Unstop",
        'site:unstop.com/internships AI ML data science software internship'
    ),
    (
        "Internships",
        "Unstop",
        'site:unstop.com internship engineering computer science students'
    ),
    (
        "Internships",
        "Forage",
        'site:theforage.com virtual experience program software engineering data science AI'
    ),

    # --------------------------------------------------------
    # HACKATHONS AND COMPETITIONS
    # --------------------------------------------------------

    (
        "Hackathons",
        "Unstop",
        'site:unstop.com hackathon coding competition technology students'
    ),
    (
        "Hackathons",
        "Devfolio",
        'site:devfolio.co hackathon AI ML blockchain students'
    ),
    (
        "Hackathons",
        "Devpost",
        'site:devpost.com/hackathons AI machine learning software'
    ),
    (
        "Hackathons",
        "HackIndia",
        'HackIndia hackathon students software AI'
    ),
    (
        "Hackathons",
        "Hack2Skill",
        'site:hack2skill.com hackathon AI technology students'
    ),
    (
        "Hackathons",
        "HackerEarth",
        'site:hackerearth.com/challenges hackathon machine learning students'
    ),

    # --------------------------------------------------------
    # AICTE AND SWAYAM PLUS: STUDENT PROGRAMMES
    # --------------------------------------------------------

    (
        "Student Programs",
        "AICTE",
        'site:aicte-india.org student programs innovation competitions'
    ),
    (
        "Student Programs",
        "AICTE",
        'site:internship.aicte-india.org student internship programme'
    ),
    (
        "Student Programs",
        "SWAYAM Plus",
        'site:swayam-plus.swayam2.ac.in industry courses technology students'
    ),
    (
        "Student Programs",
        "SWAYAM Plus",
        'SWAYAM Plus AI machine learning data science industry programme'
    ),
    (
        "Student Programs",
        "Forage",
        'Forage virtual job simulation technology students'
    ),

    # --------------------------------------------------------
    # OTHER OPPORTUNITIES AND OPEN-SOURCE PROGRAMMES
    # --------------------------------------------------------

    (
        "Student Programs",
        "Google Summer of Code",
        'Google Summer of Code 2027 student applications'
    ),
    (
        "Student Programs",
        "Outreachy",
        'Outreachy internship applications open'
    ),
    (
        "Student Programs",
        "LFX Mentorship",
        'LFX mentorship program applications open'
    ),
    (
        "Student Programs",
        "MLH Fellowship",
        'MLH fellowship applications software engineering'
    ),

    # --------------------------------------------------------
    # GENERAL INDIA / GLOBAL REMOTE OPPORTUNITIES
    # --------------------------------------------------------

    (
        "Internships",
        "Google News",
        '"AI ML internship" India undergraduate students remote'
    ),
    (
        "Internships",
        "Google News",
        '"data science internship" India students stipend'
    ),
    (
        "Internships",
        "Google News",
        '"software engineering internship" India students'
    ),
    (
        "Internships",
        "Google News",
        '"backend developer internship" India students remote'
    ),
    (
        "Internships",
        "Google News",
        '"machine learning intern" remote undergraduate'
    ),
    (
        "Hackathons",
        "Google News",
        'AI ML hackathon 2027 students India online'
    ),
    (
        "Student Programs",
        "Google News",
        'student developer program fellowship India technology'
    ),
    (
        "Student Programs",
        "Google News",
        'open source mentorship program students applications'
    ),
]


# ============================================================
# DIRECT TECHNOLOGY / RESEARCH FEEDS
# ============================================================

DIRECT_FEEDS = [

    {
        "name": "GitHub Blog",
        "url": "https://github.blog/feed/",
        "category": "Technology",
    },
    {
        "name": "Hugging Face Blog",
        "url": "https://huggingface.co/blog/feed.xml",
        "category": "Technology",
    },
    {
        "name": "Google Research",
        "url": "https://research.google/blog/rss/",
        "category": "Technology",
    },
    {
        "name": "Google DeepMind",
        "url": "https://deepmind.google/blog/rss.xml",
        "category": "Technology",
    },
    {
        "name": "arXiv Machine Learning",
        "url": "https://export.arxiv.org/rss/cs.LG",
        "category": "Research",
    },
    {
        "name": "arXiv Artificial Intelligence",
        "url": "https://export.arxiv.org/rss/cs.AI",
        "category": "Research",
    },
    {
        "name": "NVIDIA Developer Blog",
        "url": "https://developer.nvidia.com/blog/feed/",
        "category": "Technology",
    },
]


# Convert Google News searches into RSS feeds.

FEEDS = []

for category, source, query in SEARCHES:

    params = {
        "q": query,
        "hl": "en-IN",
        "gl": "IN",
        "ceid": "IN:en",
    }

    FEEDS.append({
        "name": source,
        "url": GOOGLE_NEWS_URL + urllib.parse.urlencode(params),
        "category": category,
    })


FEEDS.extend(DIRECT_FEEDS)


# ============================================================
# RELEVANCE KEYWORDS
# ============================================================

INTEREST_KEYWORDS = [
    "artificial intelligence",
    "machine learning",
    "deep learning",
    "data science",
    "data analytics",
    "python",
    "java",
    "generative ai",
    "llm",
    "large language model",
    "natural language processing",
    "computer vision",
    "neural network",
    "open source",
    "developer tools",
    "software engineering",
    "backend",
    "api",
    "github",
    "hackathon",
    "programming",
    "cloud computing",
    "automation",
    "robotics",
]

OPPORTUNITY_KEYWORDS = [
    "internship",
    "intern",
    "hackathon",
    "fellowship",
    "student program",
    "student programme",
    "competition",
    "scholarship",
    "research opportunity",
    "developer program",
    "developer programme",
    "mentorship",
    "virtual experience",
    "job simulation",
    "summer program",
    "summer programme",
    "challenge",
]

POSITIVE_KEYWORDS = [
    "india",
    "indian",
    "undergraduate",
    "students",
    "college",
    "university",
    "remote",
    "online",
    "paid",
    "stipend",
    "free",
    "first year",
    "second year",
    "freshers",
    "early career",
    "global",
]

EXCLUDE_KEYWORDS = [
    "senior manager",
    "10 years experience",
    "director position",
    "vice president",
    "chief executive officer",
]


# ============================================================
# TEXT CLEANING
# ============================================================

def clean_text(value):

    value = html.unescape(value or "")

    value = re.sub(
        r"<script.*?</script>",
        " ",
        value,
        flags=re.IGNORECASE | re.DOTALL,
    )

    value = re.sub(
        r"<style.*?</style>",
        " ",
        value,
        flags=re.IGNORECASE | re.DOTALL,
    )

    value = re.sub(r"<[^>]+>", " ", value)

    return re.sub(r"\s+", " ", value).strip()


# ============================================================
# FETCH RSS / ATOM FEEDS
# ============================================================

def fetch_feed(feed):

    try:

        request = urllib.request.Request(
            feed["url"],
            headers={
                "User-Agent": (
                    "Mozilla/5.0 "
                    "(compatible; AIOpportunityScout/2.0)"
                )
            },
        )

        with urllib.request.urlopen(
            request,
            timeout=25,
        ) as response:

            content = response.read()

        root = ET.fromstring(content)

        items = []

        # RSS format

        for item in root.findall(".//item"):

            title = item.findtext("title", "")
            link = item.findtext("link", "")
            description = item.findtext("description", "")
            pub_date = item.findtext("pubDate", "")

            if not title or not link:
                continue

            items.append({
                "title": clean_text(title),
                "link": link.strip(),
                "description": clean_text(description),
                "date": pub_date,
                "source": feed["name"],
                "category": feed["category"],
            })

        # Atom format

        if not items:

            namespaces = {
                "a": "http://www.w3.org/2005/Atom"
            }

            for entry in root.findall("a:entry", namespaces):

                title = entry.findtext(
                    "a:title",
                    "",
                    namespaces,
                )

                link_element = entry.find(
                    "a:link",
                    namespaces,
                )

                link = (
                    link_element.get("href", "")
                    if link_element is not None
                    else ""
                )

                summary = entry.findtext(
                    "a:summary",
                    "",
                    namespaces,
                )

                if not summary:
                    summary = entry.findtext(
                        "a:content",
                        "",
                        namespaces,
                    )

                updated = entry.findtext(
                    "a:updated",
                    "",
                    namespaces,
                )

                if title and link:

                    items.append({
                        "title": clean_text(title),
                        "link": link.strip(),
                        "description": clean_text(summary),
                        "date": updated,
                        "source": feed["name"],
                        "category": feed["category"],
                    })

        print(
            f"Fetched {len(items)} items "
            f"from {feed['name']} / {feed['category']}"
        )

        return items

    except Exception as error:

        print(
            f"Feed error ({feed['name']}): {error}"
        )

        return []


# ============================================================
# ITEM CLASSIFICATION
# ============================================================

def item_text(item):

    return (
        item.get("title", "")
        + " "
        + item.get("description", "")
    ).lower()


def is_opportunity(item):

    text = item_text(item)

    return any(
        keyword in text
        for keyword in OPPORTUNITY_KEYWORDS
    )


def classify_opportunity(item):

    text = item_text(item)

    if "intern" in text:
        return "Internship"

    if "hackathon" in text:
        return "Hackathon"

    if "fellowship" in text:
        return "Fellowship"

    if "scholarship" in text:
        return "Scholarship"

    if "mentorship" in text:
        return "Mentorship"

    if "simulation" in text or "virtual experience" in text:
        return "Virtual Experience"

    if "competition" in text or "challenge" in text:
        return "Competition"

    if "research" in text:
        return "Research Opportunity"

    if "student program" in text or "student programme" in text:
        return "Student Program"

    return "Other Opportunity"


# ============================================================
# RELEVANCE SCORING
# ============================================================

def score_item(item):

    text = item_text(item)

    if any(
        keyword in text
        for keyword in EXCLUDE_KEYWORDS
    ):
        return 0

    interest_score = sum(
        2
        for keyword in INTEREST_KEYWORDS
        if keyword in text
    )

    opportunity_score = sum(
        3
        for keyword in OPPORTUNITY_KEYWORDS
        if keyword in text
    )

    positive_score = sum(
        1
        for keyword in POSITIVE_KEYWORDS
        if keyword in text
    )

    return (
        interest_score
        + opportunity_score
        + positive_score
    )


# ============================================================
# OPPORTUNITY DETAILS
# Do not assume pay, eligibility, fees or deadlines.
# ============================================================

def opportunity_details(item):

    text = item_text(item)

    if any(
        word in text
        for word in ["stipend", "paid", "salary", "compensation"]
    ):
        compensation = "Payment mentioned — verify details"
    else:
        compensation = "Not confirmed — check official listing"

    if any(
        word in text
        for word in ["remote", "work from home", "online"]
    ):
        work_mode = "Remote/online mentioned — verify"
    elif "hybrid" in text:
        work_mode = "Hybrid mentioned — verify"
    elif "onsite" in text or "on-site" in text:
        work_mode = "On-site mentioned — verify"
    else:
        work_mode = "Not specified in feed"

    if any(
        word in text
        for word in ["application fee", "registration fee", "paid registration"]
    ):
        fee_status = "Fee wording detected — verify before applying"
    else:
        fee_status = "Fee status not verified"

    return (
        f"💰 {compensation}\n"
        f"🌍 {work_mode}\n"
        f"💳 {fee_status}\n"
        f"🎓 Eligibility: Check official listing\n"
        f"⏳ Deadline: Check official listing"
    )


# ============================================================
# DATE FORMATTING
# This is the publication date, NOT the application deadline.
# ============================================================

def format_date(value):

    if not value:
        return "Publication date not provided"

    try:

        parsed = parsedate_to_datetime(value)

        return parsed.strftime("%d %b %Y")

    except Exception:

        try:

            parsed = datetime.fromisoformat(
                value.replace("Z", "+00:00")
            )

            return parsed.strftime("%d %b %Y")

        except Exception:

            return "Publication date not provided"


# ============================================================
# DUPLICATE TRACKING
# ============================================================

def load_seen():

    try:

        with open(
            SEEN_FILE,
            "r",
            encoding="utf-8",
        ) as file:

            return set(json.load(file))

    except (FileNotFoundError, json.JSONDecodeError):

        return set()


def save_seen(seen):

    # Keep recent identifiers.
    # Sorting makes the saved file deterministic.

    recent = sorted(seen)[-1500:]

    with open(
        SEEN_FILE,
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(
            recent,
            file,
            indent=2,
        )


def item_id(item):

    # Use the URL as the primary identity.
    # Hashing keeps the stored identifier compact.

    value = item.get("link", "").strip()

    return hashlib.sha256(
        value.encode("utf-8")
    ).hexdigest()


# ============================================================
# TELEGRAM MESSAGE SENDING
# ============================================================

def send_telegram(message):

    if not BOT_TOKEN or not CHAT_ID:

        raise RuntimeError(
            "Telegram credentials are not configured."
        )

    chunks = []

    current = ""

    for paragraph in message.split("\n\n"):

        candidate = (
            current + "\n\n" + paragraph
            if current
            else paragraph
        )

        if len(candidate) <= 3500:

            current = candidate

        else:

            if current:
                chunks.append(current)

            while len(paragraph) > 3500:

                chunks.append(paragraph[:3500])

                paragraph = paragraph[3500:]

            current = paragraph

    if current:
        chunks.append(current)

    url = (
        f"https://api.telegram.org/"
        f"bot{BOT_TOKEN}/sendMessage"
    )

    for chunk in chunks:

        payload = urllib.parse.urlencode({
            "chat_id": CHAT_ID,
            "text": chunk,
            "disable_web_page_preview": "true",
        }).encode()

        request = urllib.request.Request(
            url,
            data=payload,
            headers={
                "Content-Type":
                "application/x-www-form-urlencoded"
            },
            method="POST",
        )

        try:

            with urllib.request.urlopen(
                request,
                timeout=25,
            ) as response:

                result = json.loads(
                    response.read()
                )

            if not result.get("ok"):

                raise RuntimeError(
                    f"Telegram API error: {result}"
                )

            print("Telegram message sent successfully.")

        except urllib.error.HTTPError as error:

            details = error.read().decode(
                "utf-8",
                errors="replace",
            )

            raise RuntimeError(
                f"Telegram HTTP {error.code}: {details}"
            ) from error


# ============================================================
# MESSAGE BUILDERS
# ============================================================

def build_opportunity_message(items):

    today = datetime.now(
        timezone.utc
    ).strftime("%d %B %Y")

    message = (
        "🚀 NEW OPPORTUNITIES\n"
        f"📅 {today}\n\n"
    )

    if not items:

        return (
            message
            + "No new matching opportunities found today.\n"
            + "I'll keep monitoring the sources."
        )

    message += (
        f"Found {len(items)} new opportunities.\n\n"
    )

    for index, item in enumerate(items, 1):

        message += (
            f"{index}. {item['title']}\n"
            f"🏷️ Type: {classify_opportunity(item)}\n"
            f"📌 Category: {item['category']}\n"
            f"🔎 Portal/source: {item['source']}\n"
            f"📅 Published: {format_date(item['date'])}\n"
            f"{opportunity_details(item)}\n"
            f"🔗 {item['link']}\n\n"
        )

    message += (
        "⚠️ Always verify eligibility, fees, "
        "compensation and deadlines on the official listing."
    )

    return message


def build_technology_message(items):

    today = datetime.now(
        timezone.utc
    ).strftime("%d %B %Y")

    message = (
        "🧠 AI & TECHNOLOGY INTELLIGENCE\n"
        f"📅 {today}\n\n"
    )

    if not items:

        return (
            message
            + "No new technology updates found today.\n"
            + "I'll continue monitoring the feeds."
        )

    message += (
        f"Found {len(items)} new updates.\n\n"
    )

    for index, item in enumerate(items, 1):

        message += (
            f"{index}. {item['title']}\n"
            f"📰 Source: {item['source']}\n"
            f"📅 Published: {format_date(item['date'])}\n"
            f"🔗 {item['link']}\n\n"
        )

    return message


# ============================================================
# MAIN SCOUT ENGINE
# ============================================================

def main():

    print("=" * 55)
    print("Starting AI Opportunity Scout...")
    print("=" * 55)

    seen = load_seen()

    collected = []

    # --------------------------------------------------------
    # FETCH ALL CONFIGURED SOURCES
    # --------------------------------------------------------

    for feed in FEEDS:

        collected.extend(
            fetch_feed(feed)
        )

    print(
        f"\nTotal collected before deduplication: "
        f"{len(collected)}"
    )

    # --------------------------------------------------------
    # DEDUPLICATE BY URL
    # --------------------------------------------------------

    unique_items = {}

    for item in collected:

        link = item.get("link", "").strip()

        if not link:
            continue

        if link not in unique_items:

            unique_items[link] = item

    print(
        f"Unique items collected: {len(unique_items)}"
    )

    # --------------------------------------------------------
    # FILTER, SCORE AND SEPARATE CATEGORIES
    # --------------------------------------------------------

    opportunities = []
    technology_updates = []

    for item in unique_items.values():

        identifier = item_id(item)

        if identifier in seen:
            continue

        score = score_item(item)

        if score < 3:
            continue

        item["score"] = score

        if is_opportunity(item):

            opportunities.append(item)

        else:

            technology_updates.append(item)

    # --------------------------------------------------------
    # SORT BY RELEVANCE
    # --------------------------------------------------------

    opportunities.sort(
        key=lambda item: item["score"],
        reverse=True,
    )

    technology_updates.sort(
        key=lambda item: item["score"],
        reverse=True,
    )

    # --------------------------------------------------------
    # SELECT DAILY LIMITS
    # --------------------------------------------------------

    selected_opportunities = opportunities[
        :MAX_OPPORTUNITIES
    ]

    selected_technology = technology_updates[
        :MAX_TECH_UPDATES
    ]

    print(
        f"Selected opportunities: "
        f"{len(selected_opportunities)}"
    )

    print(
        f"Selected technology updates: "
        f"{len(selected_technology)}"
    )

    # --------------------------------------------------------
    # SEND OPPORTUNITY ALERT
    # --------------------------------------------------------

    opportunity_message = build_opportunity_message(
        selected_opportunities
    )

    send_telegram(opportunity_message)

    # --------------------------------------------------------
    # SEND TECHNOLOGY BRIEFING
    # --------------------------------------------------------

    technology_message = build_technology_message(
        selected_technology
    )

    send_telegram(technology_message)

    # --------------------------------------------------------
    # MARK ONLY SENT ITEMS AS SEEN
    # --------------------------------------------------------

    for item in selected_opportunities:

        seen.add(item_id(item))

    for item in selected_technology:

        seen.add(item_id(item))

    save_seen(seen)

    print("\n" + "=" * 55)
    print("AI Opportunity Scout completed successfully.")
    print("=" * 55)


if __name__ == "__main__":

    main()
