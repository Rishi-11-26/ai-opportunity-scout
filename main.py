import os
import re
import json
import html
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

# ==========================================
# AI OPPORTUNITY SCOUT - VERSION 1
# ==========================================

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")

SEEN_FILE = "seen.json"
MAX_RESULTS = 12

# Your interests and opportunity searches
SEARCHES = [
    (
        "Internships",
        '"AI ML" internship India undergraduate OR student',
    ),
    (
        "Internships",
        '"data science internship" India students remote',
    ),
    (
        "Hackathons",
        'AI ML hackathon 2027 students India',
    ),
    (
        "Student Programs",
        'student developer program fellowship India technology',
    ),
    (
        "AI News",
        'new AI models machine learning deep learning',
    ),
    (
        "Developer Tools",
        'new developer tools GitHub open source AI',
    ),
]

GOOGLE_NEWS = (
    "https://news.google.com/rss/search?"
)

FEEDS = [
    {
        "name": "Google News",
        "url": GOOGLE_NEWS + urllib.parse.urlencode({
            "q": query,
            "hl": "en-IN",
            "gl": "IN",
            "ceid": "IN:en",
        }),
        "category": category,
    }
    for category, query in SEARCHES
]

FEEDS.append({
    "name": "GitHub Blog",
    "url": "https://github.blog/feed/",
    "category": "Developer Tools",
})

# ==========================================
# RELEVANCE FILTERING
# ==========================================

INTEREST_KEYWORDS = [
    "artificial intelligence",
    "machine learning",
    "deep learning",
    "data science",
    "python",
    "generative ai",
    "llm",
    "large language model",
    "open source",
    "developer tools",
    "software engineering",
    "github",
    "hackathon",
]

OPPORTUNITY_KEYWORDS = [
    "internship",
    "hackathon",
    "fellowship",
    "student program",
    "competition",
    "scholarship",
    "research opportunity",
    "developer program",
    "early career",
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
]

EXCLUDE_KEYWORDS = [
    "senior manager",
    "10 years experience",
    "director position",
]

# ==========================================
# FETCH RSS FEEDS
# ==========================================

def fetch_feed(feed):
    try:
        request = urllib.request.Request(
            feed["url"],
            headers={"User-Agent": "AIScout/1.0"}
        )

        with urllib.request.urlopen(
            request, timeout=20
        ) as response:
            content = response.read()

        root = ET.fromstring(content)
        items = []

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

        # Support Atom feeds too
        if not items:
            ns = {"a": "http://www.w3.org/2005/Atom"}

            for entry in root.findall("a:entry", ns):
                title = entry.findtext(
                    "a:title", "", ns
                )

                link_element = entry.find(
                    "a:link", ns
                )

                link = (
                    link_element.get("href", "")
                    if link_element is not None
                    else ""
                )

                summary = entry.findtext(
                    "a:summary", "", ns
                )

                updated = entry.findtext(
                    "a:updated", "", ns
                )

                if title and link:
                    items.append({
                        "title": clean_text(title),
                        "link": link,
                        "description": clean_text(summary),
                        "date": updated,
                        "source": feed["name"],
                        "category": feed["category"],
                    })

        print(
            f"Fetched {len(items)} items: "
            f"{feed['name']} / {feed['category']}"
        )

        return items

    except Exception as error:
        print(
            f"Feed error ({feed['name']}): {error}"
        )
        return []


def clean_text(value):
    value = html.unescape(value or "")
    value = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", value).strip()


# ==========================================
# SCORE AND FILTER RESULTS
# ==========================================

def score_item(item):
    text = (
        item["title"] + " " + item["description"]
    ).lower()

    if any(word in text for word in EXCLUDE_KEYWORDS):
        return 0

    interest_score = sum(
        2 for word in INTEREST_KEYWORDS
        if word in text
    )

    opportunity_score = sum(
        3 for word in OPPORTUNITY_KEYWORDS
        if word in text
    )

    positive_score = sum(
        1 for word in POSITIVE_KEYWORDS
        if word in text
    )

    return interest_score + opportunity_score + positive_score


def format_date(value):
    if not value:
        return "Date not provided"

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
            return "Date not provided"


# ==========================================
# DUPLICATE TRACKING
# ==========================================

def load_seen():
    try:
        with open(SEEN_FILE, "r", encoding="utf-8") as file:
            return set(json.load(file))
    except (FileNotFoundError, json.JSONDecodeError):
        return set()


def save_seen(seen):
    # Keep the most recent 500 identifiers
    recent = list(seen)[-500:]

    with open(SEEN_FILE, "w", encoding="utf-8") as file:
        json.dump(recent, file, indent=2)


# ==========================================
# TELEGRAM NOTIFICATIONS
# ==========================================


def send_telegram(message):
    if not BOT_TOKEN or not CHAT_ID:
        raise RuntimeError(
            "Telegram credentials are not configured."
        )

    # Telegram allows a maximum of 4096 characters.
    # Keep a safety margin.
    chunks = []
    current = ""

    for paragraph in message.split("\n\n"):
        candidate = (
            current + "\n\n" + paragraph
            if current else paragraph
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
                request, timeout=20
            ) as response:
                result = json.loads(response.read())

            if not result.get("ok"):
                raise RuntimeError(
                    f"Telegram API error: {result}"
                )

            print("Telegram message sent successfully.")

        except urllib.error.HTTPError as error:
            details = error.read().decode(
                "utf-8", errors="replace"
            )
            raise RuntimeError(
                f"Telegram HTTP {error.code}: {details}"
            ) from error



# ==========================================
# MAIN SCOUT ENGINE
# ==========================================

def main():
    print("Starting AI Opportunity Scout...")

    seen = load_seen()
    collected = []

    for feed in FEEDS:
        collected.extend(fetch_feed(feed))

    unique_items = {}

    for item in collected:
        unique_items[item["link"]] = item

    ranked = []

    for item in unique_items.values():
        score = score_item(item)

        if score >= 3 and item["link"] not in seen:
            item["score"] = score
            ranked.append(item)

    ranked.sort(
        key=lambda item: item["score"],
        reverse=True
    )

    selected = ranked[:MAX_RESULTS]

    today = datetime.now(
        timezone.utc
    ).strftime("%d %B %Y")

    message = (
        "🚀 AI OPPORTUNITY SCOUT\n"
        f"📅 {today}\n\n"
    )

    if not selected:
        message += (
            "No new relevant updates found today.\n"
            "I'll continue monitoring your feeds."
        )
    else:
        message += (
            f"Found {len(selected)} new updates.\n\n"
        )

        for index, item in enumerate(selected, 1):
            message += (
                f"{index}. {item['title']}\n"
                f"📌 {item['category']}\n"
                f"📰 {item['source']}\n"
                f"📅 {format_date(item['date'])}\n"
                f"🔗 {item['link']}\n\n"
            )

    send_telegram(message)

    for item in selected:
        seen.add(item["link"])

    save_seen(seen)

    print(
        f"Finished. New updates: {len(selected)}"
    )


if __name__ == "__main__":
    main()
