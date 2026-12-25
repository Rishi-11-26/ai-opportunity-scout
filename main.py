#!/usr/bin/env python3
"""AI Opportunity Scout and Technology Intelligence Agent.

Standard library only. Tested on Python 3.12.

    python main.py             normal run (needs TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID)
    python main.py --dry-run   fetch and print, send nothing, save nothing
    python main.py --force     send again even if today's briefing already went out
    python main.py --weekly    also send the weekly review now
The same modes can be chosen with the SCOUT_MODE environment variable.

Layout: config, utilities, HTTP, state, discovery adapters, screening and ranking,
technology intelligence, reminders, Telegram, main.

Source types used in this file
  company   the employer's own public job board (ATS or career-site JSON)
  platform  public listing data from a hackathon / internship platform
  lead      a news report found through Google News search (never treated as verified)
  watch     an official programme page, checked only for text changes
Everything else is reference-only and is NOT monitored.
"""

from __future__ import annotations

import gzip
import hashlib
import html
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo

# ===========================================================================
# CONFIGURATION
# ===========================================================================

BASE_DIR = Path(__file__).resolve().parent
PROFILE_FILE = BASE_DIR / "profile.json"
STATE_FILE = BASE_DIR / "seen.json"
IST = ZoneInfo("Asia/Kolkata")

BOT_NAME = "opportunityscout"
USER_AGENT = ("Mozilla/5.0 (compatible; OpportunityScout/2.0; "
              "+https://github.com/Rishi-11-26/ai-opportunity-scout)")
HTTP_TIMEOUT = 20
HTTP_ATTEMPTS = 2
HOST_DELAY_SECONDS = 1.0
MAX_RESPONSE_BYTES = 15_000_000
RUN_BUDGET_SECONDS = 15 * 60          # stop starting new sources after this
TELEGRAM_LIMIT = 3800                 # Telegram's hard limit is 4096
MAX_DETAIL_FETCHES = 15               # per company board
MAX_PER_SOURCE = 3                    # per daily briefing
MAX_EVENTS = 3                        # hackathons + competitions per briefing
MAX_LEADS = 2
MIN_SCORE = 35
TECH_MAX_AGE_DAYS = 4
STAGES = {"3d": (2, 3), "1d": (0, 1)}  # reminder stage -> days-left window

# --- Company boards: (name, kind, board settings) --------------------------
# If a board ID stops working the run keeps going and section D reports it.
COMPANY_BOARDS: list[tuple[str, str, dict]] = [
    ("Anthropic", "greenhouse", {"token": "anthropic"}),
    ("Postman", "greenhouse", {"token": "postman"}),
    ("PhonePe", "greenhouse", {"token": "phonepe"}),
    ("Groww", "greenhouse", {"token": "groww", "eu": True}),
    ("Paytm", "lever", {"token": "paytm"}),
    ("Meesho", "lever", {"token": "meesho"}),
    ("OpenAI", "ashby", {"token": "openai"}),
    ("Freshworks", "smartrecruiters", {"token": "Freshworks"}),
    ("Visa", "smartrecruiters", {"token": "Visa"}),
    ("NVIDIA", "workday", {"host": "nvidia.wd5", "tenant": "nvidia",
                           "site": "NVIDIAExternalCareerSite"}),
    ("Adobe (university)", "workday", {"host": "adobe.wd5", "tenant": "adobe",
                                       "site": "external_university"}),
    ("Adobe", "workday", {"host": "adobe.wd5", "tenant": "adobe",
                          "site": "external_experienced"}),
    ("Salesforce", "workday", {"host": "salesforce.wd12", "tenant": "salesforce",
                               "site": "External_Career_Site"}),
    ("Intel", "workday", {"host": "intel.wd1", "tenant": "intel", "site": "External"}),
    ("Mastercard", "workday", {"host": "mastercard.wd1", "tenant": "mastercard",
                               "site": "CorporateCareers"}),
    ("Walmart Global Tech", "workday", {"host": "walmart.wd504", "tenant": "walmart",
                                        "site": "WalmartExternal"}),
    ("Amazon", "amazon", {}),
]

# --- Official programme pages (change detection only) ----------------------
PROGRAMME_PAGES = {
    "Google Summer of Code": "https://developers.google.com/open-source/gsoc/timeline",
    "Outreachy": "https://www.outreachy.org/apply/",
    "LFX Mentorship": "https://mentorship.lfx.linuxfoundation.org/",
    "MLH Fellowship": "https://fellowship.mlh.io/",
    "Infosys InStep": "https://www.infosys.com/instep/",
    "Code for GovTech": "https://codeforgovtech.in/",
    "AICTE Internship Portal": "https://internship.aicte-india.org/",
}

# --- Search-indexed news leads (Google News only indexes news articles) ----
LEAD_QUERIES = [
    "students internship India applications open software OR AI",
    "undergraduate fellowship India applications open technology",
    "MeitY OR AICTE OR NITI Aayog internship students apply",
    "Google Summer of Code OR Outreachy OR LFX mentorship applications open",
]

# --- Reference only: NOT monitored. Listed in the weekly review ------------
REFERENCE_LINKS = {
    "Internshala": "https://internshala.com/internships/",
    "Naukri": "https://www.naukri.com/",
    "Indeed": "https://in.indeed.com/",
    "LinkedIn": "https://www.linkedin.com/jobs/",
    "Work at a Startup": "https://www.workatastartup.com/",
    "Cutshort": "https://cutshort.io/",
    "Wellfound": "https://wellfound.com/",
    "Instahyre": "https://www.instahyre.com/",
    "Foundit": "https://www.foundit.in/",
    "Freshersworld": "https://www.freshersworld.com/",
    "Hirist": "https://www.hirist.tech/",
    "SWAYAM Plus": "https://swayam-plus.swayam2.ac.in/",
    "Forage": "https://www.theforage.com/",
    "HackIndia": "https://hackindia.xyz/",
    "Hack2Skill": "https://hack2skill.com/",
    "HackerEarth": "https://www.hackerearth.com/challenges/",
    "FutureSkills Prime": "https://www.futureskillsprime.in/",
    "India Science & Technology": "https://www.indiascienceandtechnology.gov.in/",
    "NITI Aayog": "https://www.niti.gov.in/",
    "MeitY": "https://www.meity.gov.in/",
    "NICSI": "https://www.nicsi.com/",
    "C2S": "https://c2s.gov.in/",
    "Kaggle": "https://www.kaggle.com/competitions",
    "AIcrowd": "https://www.aicrowd.com/",
    "Zindi": "https://zindi.africa/",
    "DrivenData": "https://www.drivendata.org/competitions/",
    "Google": "https://www.google.com/about/careers/applications/",
    "Microsoft": "https://careers.microsoft.com/",
    "Meta": "https://www.metacareers.com/",
    "Apple": "https://jobs.apple.com/",
    "IBM": "https://www.ibm.com/careers",
    "AMD": "https://careers.amd.com/",
    "Qualcomm": "https://careers.qualcomm.com/",
    "Cisco": "https://careers.cisco.com/",
    "Oracle": "https://careers.oracle.com/",
    "SAP": "https://jobs.sap.com/",
    "Dell": "https://jobs.dell.com/",
    "HP": "https://jobs.hp.com/",
    "Atlassian": "https://www.atlassian.com/company/careers",
    "Intuit": "https://www.intuit.com/careers/",
    "Infosys": "https://www.infosys.com/careers.html",
    "Infosys Springboard": "https://infyspringboard.onwingspan.com/",
    "TCS": "https://www.tcs.com/careers",
    "Wipro": "https://careers.wipro.com/",
    "HCLTech": "https://www.hcltech.com/careers",
    "Tech Mahindra": "https://careers.techmahindra.com/",
    "Accenture": "https://www.accenture.com/in-en/careers",
    "Cognizant": "https://careers.cognizant.com/",
    "Capgemini": "https://www.capgemini.com/careers/",
    "LTIMindtree": "https://www.ltimindtree.com/careers/",
    "Persistent": "https://www.persistent.com/careers/",
    "Mphasis": "https://careers.mphasis.com/",
    "Hexaware": "https://hexaware.com/careers/",
    "Zoho": "https://www.zoho.com/careers/",
    "Virtusa": "https://www.virtusa.com/careers",
    "Flipkart": "https://www.flipkartcareers.com/",
    "Razorpay": "https://razorpay.com/jobs/",
    "Swiggy": "https://careers.swiggy.com/",
    "BrowserStack": "https://www.browserstack.com/careers",
    "Chargebee": "https://www.chargebee.com/careers/",
    "Juspay": "https://juspay.io/careers",
    "JPMorgan Chase": "https://careers.jpmorgan.com/global/en/students",
    "Goldman Sachs": "https://www.goldmansachs.com/careers/",
    "Morgan Stanley": "https://www.morganstanley.com/careers",
    "Barclays": "https://search.jobs.barclays/",
}

# --- Technology feeds: (name, category, url) -------------------------------
TECH_FEEDS = [
    ("OpenAI", "models", "https://openai.com/news/rss.xml"),
    ("Google DeepMind", "models", "https://deepmind.google/blog/rss.xml"),
    ("Google Research", "research", "https://research.google/blog/rss/"),
    ("arXiv cs.LG", "paper", "https://export.arxiv.org/rss/cs.LG"),
    ("arXiv cs.AI", "paper", "https://export.arxiv.org/rss/cs.AI"),
    ("Hugging Face", "tools", "https://huggingface.co/blog/feed.xml"),
    ("GitHub Blog", "tools", "https://github.blog/feed/"),
    ("NVIDIA Developer", "tools", "https://developer.nvidia.com/blog/feed/"),
    ("Python Insider", "language", "https://blog.python.org/rss.xml"),
    ("Inside Java", "language", "https://inside.java/feed.xml"),
    ("Spring", "language", "https://spring.io/blog.atom"),
    ("PyTorch release", "release", "https://github.com/pytorch/pytorch/releases.atom"),
    ("Transformers release", "release", "https://github.com/huggingface/transformers/releases.atom"),
    ("scikit-learn release", "release", "https://github.com/scikit-learn/scikit-learn/releases.atom"),
    ("FastAPI release", "release", "https://github.com/fastapi/fastapi/releases.atom"),
    ("vLLM release", "release", "https://github.com/vllm-project/vllm/releases.atom"),
]

WHY_IT_MATTERS = [
    (r"\bagents?\b|agentic|tool use", "Agent systems mix LLMs with backend APIs, a direct AI + SDE skill."),
    (r"\brag\b|retrieval|embedding", "Retrieval is a common part of real AI apps and a good project idea."),
    (r"inference|serving|quantiz|latency|gpu", "Serving models cheaply and fast is core ML engineering work."),
    (r"fine.?tun|training|dataset", "Helps you understand how models are built and improved."),
    (r"benchmark|evaluat", "Knowing how to measure models is asked for in ML roles."),
    (r"security|vulnerab", "Secure coding matters in every backend and SDE role."),
]
WHY_BY_CATEGORY = {
    "models": "Shows where AI products are moving and what you can build with.",
    "research": "Good reading to build ML depth for research and internship interviews.",
    "paper": "A fresh preprint (not peer reviewed). Read the abstract to practise research reading.",
    "tools": "A developer tool or technique you could try in a project.",
    "language": "Keeps your Python/Java and backend knowledge current for SDE roles.",
    "release": "A library you may use in projects; check what changed before upgrading.",
    "repo": "A fast-growing new repository to study or contribute to. Review it before running it.",
}

# --- Screening patterns ----------------------------------------------------
STUDENT_ROLE = re.compile(r"\b(intern|interns|internship|apprentice(ship)?|co-?op|fellow|fellowship|"
                          r"trainee|student)\b", re.I)
TECH_ROLE = re.compile(r"\b(software|sde|swe|developer|development|backend|back[- ]end|full[- ]?stack|"
                       r"front[- ]?end|machine learning|ml|ai|data|deep learning|research|python|java|"
                       r"platform|infrastructure|sre|cloud|devops|computer|engineer(ing)?|nlp|llm|"
                       r"tech(nology)?|programming|coding|web|android|ios)\b", re.I)
AI_TERMS = re.compile(r"\b(machine learning|ml|ai|artificial intelligence|deep learning|data scien\w*|"
                      r"nlp|llm|computer vision|generative)\b", re.I)
SWE_TERMS = re.compile(r"\b(software|sde|swe|developer|backend|back[- ]end|full[- ]?stack|python|java)\b", re.I)
NON_TARGET_ROLE = re.compile(r"\b(hr|human resources|recruit\w*|talent|marketing|martech|sales|finance|"
                             r"accounting|legal|business development|content|graphic|ux|ui designer|"
                             r"customer|policy|communications|tax|procurement|tprm|compliance|audit|"
                             r"asic|vlsi|hardware|mechanical|electrical|analog|silicon|physical design|"
                             r"mba|phd|ph\.d|postdoc\w*|senior|staff|principal|manager|director)\b", re.I)
TECH_EVENT = re.compile(r"(hack|\bcod(e|ing)\b|program|develop|software|machine learning|\bml\b|\bai\b|"
                        r"data|cloud|web|app\b|open.?source|tech|robot|cyber|algorithm)", re.I)
ADVANCED_ONLY = re.compile(r"(currently (pursuing|enrolled in)|must be pursuing|pursuing)\s+(an?\s+)?"
                           r"(ph\.?d|mba|master'?s|m\.?tech)\b(?![^.]{0,60}(bachelor|b\.?tech|undergrad))", re.I)
FINAL_YEAR_ONLY = re.compile(r"\b(only (pre-?)?final[- ]year|(pre-?)?final[- ]year students only|"
                             r"final year students of)\b", re.I)
EARLY_YEAR = re.compile(r"\b(first|1st|second|2nd|sophomore)[- ](and \w+[- ])?year\b|\ball years\b|"
                        r"\bany year\b|\bfreshman\b", re.I)
BATCH_SENTENCE = re.compile(r"[^.;\n]{0,80}\b(batch|graduat\w+|passing out|passouts?|class of)\b[^.;\n]{0,80}", re.I)
ELIGIBILITY_SENTENCE = re.compile(r"[^.;\n]{0,60}\b(pursuing|enrolled|eligib\w+|bachelor'?s|b\.?tech|"
                                  r"undergraduate)\b[^.;\n]{0,90}", re.I)
FEE_SENTENCE = re.compile(r"[^.!?\n]*\b(application fee|registration fee|processing fee|training fee|"
                          r"course fee|enrol?lment fee|certification fee|security deposit|"
                          r"refundable deposit|pay to apply)\b[^.!?\n]*", re.I)
NEGATION = re.compile(r"\b(no|not|never|free|without|zero|don'?t|doesn'?t|won'?t|nil)\b", re.I)
SCAM = re.compile(r"(guaranteed (internship|placement|job)|training[- ]cum[- ]internship|"
                  r"pay(ment)? (required )?(for|to get) (the )?certificate|earn (rs\.?|inr|₹)\s?\d+ "
                  r"(per|a) day|(whatsapp|telegram) (us )?to apply|internship fee)", re.I)
CLOSED = re.compile(r"(applications? (are |is )?(now )?closed|no longer accepting|registrations? "
                    r"(are |is )?closed|position has been filled|deadline for this job posting has passed)", re.I)
INDIA = re.compile(r"\b(india|bengaluru|bangalore|hyderabad|pune|chennai|mumbai|gurgaon|gurugram|noida|"
                   r"delhi|kolkata|ahmedabad|telangana|karnataka|warangal|in[- ](ka|ts|mh|tn))\b|, IND\b", re.I)
REMOTE = re.compile(r"\b(remote|work from home|wfh|virtual|online|anywhere)\b", re.I)
OTHER_REGION = re.compile(r"\b(usa?|u\.s\.?|united states|canada|uk|united kingdom|europe|emea|latam|"
                          r"americas|germany|france|australia|japan|china|singapore|poland|brazil|"
                          r"mexico|ireland|israel|netherlands|spain|africa)\b", re.I)

# ===========================================================================
# UTILITIES
# ===========================================================================


def now_ist() -> datetime:
    return datetime.now(IST)


def log(message: str) -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if token:
        message = message.replace(token, "***")
    print(message, flush=True)


class TextExtractor(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "template"}
    BREAKS = {"p", "li", "br", "div", "tr", "h1", "h2", "h3", "h4"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.depth += 1
        elif tag in self.BREAKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.depth:
            self.depth -= 1
        elif tag in self.BREAKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.depth:
            self.parts.append(data)


def plain_text(value: Any) -> str:
    """HTML (even double-escaped) to readable text. Never raises."""
    text = html.unescape(str(value or ""))
    if "<" in text:
        parser = TextExtractor()
        try:
            parser.feed(text)
            parser.close()
            text = "".join(parser.parts)
        except Exception:
            text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"[ \t\r\f\v\xa0]+", " ", html.unescape(text))
    return re.sub(r"\s*\n\s*", "\n", text).strip()


def one_line(value: Any, limit: int = 0) -> str:
    text = re.sub(r"\s+", " ", plain_text(value)).strip()
    if limit and len(text) > limit:
        text = text[: limit - 1].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return text


def safe_url(url: Any) -> str:
    url = str(url or "").strip()
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https") or not parts.netloc or re.search(r"[\s<>\"]", url):
        return ""
    return url


def canonical_url(url: str) -> str:
    """Stable identity for a URL: drops tracking parameters and fragments."""
    url = safe_url(url)
    if not url:
        return ""
    p = urllib.parse.urlsplit(url)
    drop = {"fbclid", "gclid", "ref", "referrer", "source", "src", "oc", "gh_src", "lever-source"}
    query = sorted((k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True)
                   if k.lower() not in drop and not k.lower().startswith("utm_"))
    return urllib.parse.urlunsplit(("https", p.netloc.lower(), p.path.rstrip("/") or "/",
                                    urllib.parse.urlencode(query), ""))


def sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


MONTHS = {m: i for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
DATE_IN_TEXT = (r"(20\d{2}-\d{2}-\d{2}|\d{1,2}(?:st|nd|rd|th)?[ -][A-Za-z]{3,9},?[ -]20\d{2}|"
                r"[A-Za-z]{3,9}\.? \d{1,2}(?:st|nd|rd|th)?,? 20\d{2})")


def parse_moment(value: Any) -> datetime | None:
    """Parse a date that states its year. Returns an IST datetime, or None.

    A date without a time means the end of that day. Yearless and numeric
    dd/mm dates are rejected because they would have to be guessed.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        seconds = value / 1000 if value > 1e11 else value
        try:
            return datetime.fromtimestamp(seconds, IST) if seconds > 1e9 else None
        except (ValueError, OverflowError, OSError):
            return None
    text = str(value).strip()
    if not text:
        return None
    end_of_day = {"hour": 23, "minute": 59, "second": 0, "microsecond": 0, "tzinfo": IST}
    if re.match(r"^\d{4}-\d{2}-\d{2}", text):
        try:
            if len(text) == 10:
                return datetime.fromisoformat(text).replace(**end_of_day)
            moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
            moment = moment.replace(tzinfo=IST) if moment.tzinfo is None else moment.astimezone(IST)
            return moment
        except ValueError:
            return None
    if re.match(r"^[A-Z][a-z]{2}, \d{1,2} ", text):          # RSS format
        try:
            moment = parsedate_to_datetime(text)
            moment = moment.replace(tzinfo=timezone.utc) if moment.tzinfo is None else moment
            return moment.astimezone(IST)
        except (TypeError, ValueError, IndexError, OverflowError):
            return None
    cleaned = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", text).replace(",", " ").replace(".", " ").replace("-", " ")
    words = cleaned.split()
    if len(words) != 3 or not re.fullmatch(r"20\d{2}", words[2]):
        return None
    day, month = (words[0], words[1]) if words[0].isdigit() else (words[1], words[0])
    number = MONTHS.get(month[:3].lower())
    if not number or not day.isdigit():
        return None
    try:
        return datetime(int(words[2]), number, int(day), **end_of_day)
    except ValueError:
        return None


def deadline_day(moment: datetime) -> date:
    """A deadline of exactly 00:00 really means the end of the day before."""
    if (moment.hour, moment.minute, moment.second) == (0, 0, 0):
        moment -= timedelta(seconds=1)
    return moment.date()


def stated_deadline(text: str) -> datetime | None:
    match = re.search(r"(?:apply by|apply before|application deadline|deadline to apply|"
                      r"applications? (?:will )?close[sd]?|last date (?:to|for) appl\w*|"
                      r"registrations? closes?)[^.\n]{0,40}?" + DATE_IN_TEXT, text, re.I)
    return parse_moment(match.group(1)) if match else None


def devpost_end(period: str) -> datetime | None:
    """'Dec 01, 2026 - Jan 15, 2027' or 'Jan 03 - 05, 2027' -> end date."""
    parts = [p.strip() for p in re.split(r"\s+[-–]\s+", str(period or ""))]
    end = parts[-1]
    if len(parts) == 2 and end[:1].isdigit():
        end = f"{parts[0].split()[0]} {end}"
    return parse_moment(end)


# ===========================================================================
# HTTP (timeouts, retries, politeness, robots.txt)
# ===========================================================================

_last_request: dict[str, float] = {}
_robots_cache: dict[str, list[tuple[str, bool]] | None] = {}


class Blocked(Exception):
    """robots.txt does not allow this request."""


def fetch(url: str, data: bytes | None = None, headers: dict | None = None,
          attempts: int = HTTP_ATTEMPTS) -> str:
    if not safe_url(url):
        raise ValueError("invalid URL")
    host = urllib.parse.urlsplit(url).netloc
    send = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip",
            "Accept": "application/json, application/atom+xml, application/rss+xml, text/html, */*"}
    send.update(headers or {})
    delay = 2.0
    for attempt in range(1, attempts + 1):
        wait = _last_request.get(host, 0) + HOST_DELAY_SECONDS - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last_request[host] = time.monotonic()
        try:
            request = urllib.request.Request(url, data=data, headers=send)
            with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:
                raw = response.read(MAX_RESPONSE_BYTES + 1)
                if response.headers.get("Content-Encoding", "").lower() == "gzip":
                    raw = gzip.decompress(raw)
                if len(raw) > MAX_RESPONSE_BYTES:
                    raise ValueError("response too large")
                charset = response.headers.get_content_charset() or "utf-8"
                try:
                    return raw.decode(charset, errors="replace")
                except LookupError:
                    return raw.decode("utf-8", errors="replace")
        except urllib.error.HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or attempt == attempts:
                raise
            retry_after = (error.headers or {}).get("Retry-After", "")
            delay = min(int(retry_after), 30) if retry_after.isdigit() else delay
        except (urllib.error.URLError, TimeoutError, ConnectionError, OSError, EOFError):
            if attempt == attempts:
                raise
        time.sleep(delay)
        delay *= 2
    raise RuntimeError("unreachable")


def parse_robots(text: str) -> list[tuple[str, bool]]:
    """Rules (pattern, allowed) for our bot, else for '*' (RFC 9309)."""
    groups: dict[str, list[tuple[str, bool]]] = {}
    agents: list[str] = []
    reading_rules = False
    for line in text.splitlines():
        key, sep, value = line.split("#", 1)[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if not sep:
            continue
        if key == "user-agent":
            if reading_rules:
                agents, reading_rules = [], False
            agents.append(value.lower())
            groups.setdefault(value.lower(), [])
        elif key in ("allow", "disallow"):
            reading_rules = True
            if value:
                for agent in agents:
                    groups[agent].append((value, key == "allow"))
    return groups.get(BOT_NAME, groups.get("*", []))


def rules_allow(rules: list[tuple[str, bool]], path: str) -> bool:
    best = (-1, True)
    for pattern, allowed in rules:
        regex = re.escape(pattern).replace(r"\*", ".*")
        if regex.endswith(r"\$"):
            regex = regex[:-2] + "$"
        if re.match(regex, path):
            best = max(best, (len(pattern), allowed))   # longest wins; allow wins ties
    return best[1]


def check_robots(url: str) -> None:
    parts = urllib.parse.urlsplit(url)
    host = parts.netloc
    if host not in _robots_cache:
        try:
            _robots_cache[host] = parse_robots(fetch(f"https://{host}/robots.txt"))
        except urllib.error.HTTPError as error:
            # No robots.txt (4xx) means no restriction; server errors mean wait.
            _robots_cache[host] = [] if 400 <= error.code < 500 and error.code != 429 else None
        except Exception:
            _robots_cache[host] = None
    rules = _robots_cache[host]
    if rules is None:
        raise Blocked("robots.txt could not be checked")
    path = parts.path + (f"?{parts.query}" if parts.query else "")
    if not rules_allow(rules, path or "/"):
        raise Blocked("disallowed by robots.txt")


def fetch_json(url: str, payload: dict | None = None, robots: bool = False,
               headers: dict | None = None) -> Any:
    if robots:
        check_robots(url)
    send = dict(headers or {})
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        send["Content-Type"] = "application/json"
    return json.loads(fetch(url, data=data, headers=send))


def error_label(error: Exception) -> str:
    if isinstance(error, urllib.error.HTTPError):
        return f"HTTP {error.code}"
    if isinstance(error, Blocked):
        return str(error)
    if isinstance(error, (json.JSONDecodeError, ET.ParseError)):
        return "unreadable response"
    if isinstance(error, (urllib.error.URLError, TimeoutError, ConnectionError, OSError)):
        return "network error or timeout"
    return f"{type(error).__name__}"


# ===========================================================================
# STATE (seen.json)
# ===========================================================================

class StateError(RuntimeError):
    pass


def empty_state() -> dict:
    return {"version": 2, "legacy_seen": [], "items": {}, "seen_tech": {}, "tech_log": [],
            "programmes": {}, "health": {}, "runs": {}}


def migrate_state(raw: Any) -> dict:
    """Upgrade any older seen.json without losing history."""
    state = empty_state()
    if isinstance(raw, list):            # original format: list of hashes / URLs
        state["legacy_seen"] = [str(x) for x in raw if x]
        return state
    if not isinstance(raw, dict):
        raise StateError("seen.json is neither a list nor an object")
    if raw.get("version") == 2:
        for key, default in state.items():
            if not isinstance(raw.get(key), type(default)):
                raw[key] = default
        return raw
    # Intermediate dictionary format.
    legacy: list[str] = []
    for name in ("seen_opportunities", "opportunities"):
        if isinstance(raw.get(name), list):
            legacy += [str(x) for x in raw[name]]
    state["legacy_seen"] = list(dict.fromkeys(legacy))
    for name in ("seen_technology", "technology"):
        if isinstance(raw.get(name), list):
            state["seen_tech"].update({str(x): "" for x in raw[name]})
    tracked = raw.get("tracked_opportunities")
    reminders = raw.get("reminders_sent") if isinstance(raw.get("reminders_sent"), dict) else {}
    for key, item in (tracked.items() if isinstance(tracked, dict) else []):
        if not isinstance(item, dict):
            continue
        sent = {}
        done = item.get("reminders_sent") if isinstance(item.get("reminders_sent"), list) else []
        for days, stage in ((3, "3d"), (1, "1d")):
            if days in done or f"{key}|{days}" in reminders:
                sent[stage] = str(reminders.get(f"{key}|{days}", ""))
        state["items"][canonical_url(key) or key] = {
            "title": item.get("title", "Opportunity"), "org": item.get("source", ""),
            "url": item.get("link", key), "deadline": item.get("deadline"),
            "first_seen": item.get("last_seen", ""), "last_seen": item.get("last_seen", ""),
            "reminders": sent, "legacy": True,   # deadline came from old, weaker parsing
        }
    return state


def load_state(path: Path = STATE_FILE) -> dict:
    if not path.exists():
        return empty_state()
    try:
        text = path.read_text(encoding="utf-8-sig").strip()
        return migrate_state(json.loads(text) if text else [])
    except (OSError, ValueError) as error:
        # Never overwrite history we cannot read.
        raise StateError(f"seen.json is unreadable ({error_label(error)}). "
                         "Restore it from git history; it was not changed.") from error


def save_state(state: dict, path: Path = STATE_FILE) -> None:
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".seen-", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump(state, file, ensure_ascii=False, indent=1, sort_keys=True)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def prune_state(state: dict, today: date) -> None:
    cutoff = (today - timedelta(days=180)).isoformat()
    for key, item in list(state["items"].items()):
        if item.get("last_seen", "") < cutoff and (item.get("deadline") or "") < today.isoformat():
            state["legacy_seen"].append(key)
            del state["items"][key]
    state["legacy_seen"] = list(dict.fromkeys(state["legacy_seen"]))[-10000:]
    old = (today - timedelta(days=120)).isoformat()
    state["seen_tech"] = {k: v for k, v in state["seen_tech"].items() if not v or v >= old}
    week = (today - timedelta(days=14)).isoformat()
    state["tech_log"] = [t for t in state["tech_log"] if t.get("date", "") >= week]


# ===========================================================================
# DISCOVERY ADAPTERS
# ===========================================================================

@dataclass
class Opportunity:
    title: str
    org: str
    url: str
    source: str                      # which adapter/board found it
    source_type: str                 # company | platform | lead
    source_url: str = ""
    kind: str = "Internship"
    location: str = ""
    work_mode: str = "Not stated"
    eligibility: str = "Not confirmed"
    compensation: str = "Not stated"
    fee: str = "Fee status not confirmed"
    opens: str = ""
    deadline: str = ""               # ISO date, only if explicitly stated
    deadline_at: str = ""            # ISO datetime, for same-day expiry
    status: str = "Potentially open — needs verification"
    description: str = ""
    score: int = 0
    reasons: list[str] = field(default_factory=list)

    @property
    def key(self) -> str:
        return canonical_url(self.url)

    @property
    def fingerprint(self) -> str:
        text = f"{self.org}|{self.title}|{self.location}|{self.deadline}".lower()
        return re.sub(r"[^a-z0-9|]+", "", text)

    def set_deadline(self, moment: datetime | None) -> None:
        if moment:
            self.deadline = deadline_day(moment).isoformat()
            self.deadline_at = moment.isoformat()


def company_item(org: str, title: str, url: str, location: str, description: str = "",
                 board_url: str = "") -> Opportunity:
    return Opportunity(title=one_line(title, 160), org=org, url=url, source=org, source_type="company",
                       source_url=board_url or url, location=one_line(location, 120),
                       description=plain_text(description)[:20000],
                       status="Verified open (listed on the employer's job board today)")


def role_matches(title: str) -> bool:
    return bool(STUDENT_ROLE.search(title) and TECH_ROLE.search(title) and not NON_TARGET_ROLE.search(title))


def place_possible(location: str) -> bool:
    """Cheap pre-filter before fetching a job's detail page."""
    return (not location or bool(INDIA.search(location) or REMOTE.search(location))
            or bool(re.search(r"\d+ locations", location, re.I)))


def greenhouse(org: str, cfg: dict) -> tuple[list[Opportunity], int]:
    host = "boards-api.greenhouse.io"
    base = f"https://{host}/v1/boards/{cfg['token']}/jobs"
    try:
        jobs = fetch_json(base)["jobs"]
    except urllib.error.HTTPError as error:
        if not (cfg.get("eu") and error.code == 404):
            raise
        base = base.replace(host, "boards-api.eu.greenhouse.io")
        jobs = fetch_json(base)["jobs"]
    found = []
    for job in jobs:
        location = (job.get("location") or {}).get("name", "")
        if not (role_matches(job.get("title", "")) and place_possible(location)):
            continue
        content = ""
        if len(found) < MAX_DETAIL_FETCHES:
            try:
                content = fetch_json(f"{base}/{job['id']}").get("content", "")
            except Exception as error:
                log(f"[WARN] {org} job detail: {error_label(error)}")
        item = company_item(org, job["title"], job.get("absolute_url", ""), location, content,
                            f"https://job-boards.greenhouse.io/{cfg['token']}")
        item.opens = str(job.get("first_published") or "")[:10]
        item.set_deadline(parse_moment(job.get("application_deadline")))
        found.append(item)
    return found, len(jobs)


def lever(org: str, cfg: dict) -> tuple[list[Opportunity], int]:
    jobs = fetch_json(f"https://api.lever.co/v0/postings/{cfg['token']}?mode=json")
    if not isinstance(jobs, list):
        raise ValueError("unexpected response")
    found = []
    for job in jobs:
        cats = job.get("categories") or {}
        title = job.get("text", "")
        if str(cats.get("commitment", "")).lower().startswith("intern") and not STUDENT_ROLE.search(title):
            title += " (Intern)"
        if not role_matches(title):
            continue
        location = ", ".join(cats.get("allLocations") or [cats.get("location") or ""])
        lists = " ".join(f"{x.get('text', '')} {x.get('content', '')}" for x in job.get("lists") or [])
        item = company_item(org, title, job.get("hostedUrl", ""), location,
                            f"{job.get('descriptionPlain', '')}\n{lists}\n{job.get('additionalPlain', '')}",
                            f"https://jobs.lever.co/{cfg['token']}")
        if job.get("workplaceType") in ("remote", "hybrid", "onsite", "on-site"):
            item.work_mode = job["workplaceType"].replace("-", "").title()
        pay = job.get("salaryRange") or {}
        if pay.get("min"):
            item.compensation = (f"{pay.get('currency', '')} {pay['min']}–{pay.get('max', '')} "
                                 f"{pay.get('interval', '')} (stated on listing)").strip()
        posted = parse_moment(job.get("createdAt"))
        item.opens = posted.date().isoformat() if posted else ""
        found.append(item)
    return found, len(jobs)


def ashby(org: str, cfg: dict) -> tuple[list[Opportunity], int]:
    jobs = fetch_json(f"https://api.ashbyhq.com/posting-api/job-board/{cfg['token']}"
                      "?includeCompensation=true")["jobs"]
    found = []
    for job in jobs:
        title = job.get("title", "")
        if job.get("employmentType") == "Intern" and not STUDENT_ROLE.search(title):
            title += " (Intern)"
        if job.get("isListed") is False or not role_matches(title):
            continue
        places = [job.get("location") or ""] + [
            x.get("location", "") for x in job.get("secondaryLocations") or []]
        item = company_item(org, title, job.get("jobUrl", ""), ", ".join(p for p in places if p),
                            job.get("descriptionPlain") or job.get("descriptionHtml"),
                            f"https://jobs.ashbyhq.com/{cfg['token']}")
        if job.get("isRemote"):
            item.work_mode = "Remote"
        summary = (job.get("compensation") or {}).get("compensationTierSummary")
        if summary:
            item.compensation = f"{one_line(summary, 80)} (stated on listing)"
        item.opens = str(job.get("publishedAt") or "")[:10]
        found.append(item)
    return found, len(jobs)


def smartrecruiters(org: str, cfg: dict) -> tuple[list[Opportunity], int]:
    base = f"https://api.smartrecruiters.com/v1/companies/{cfg['token']}/postings"
    data = fetch_json(f"{base}?limit=100&q=intern")
    jobs, found = data["content"], []
    for job in jobs:
        place = job.get("location") or {}
        location = ", ".join(x for x in (place.get("city"), str(place.get("country") or "").upper()) if x)
        if str(place.get("country", "")).lower() == "in":
            location += ", India"
        if place.get("remote"):
            location += " (Remote)"
        if not (role_matches(job.get("name", "")) and place_possible(location))\
                or len(found) >= MAX_DETAIL_FETCHES:
            continue
        detail = fetch_json(f"{base}/{job['id']}")
        sections = (detail.get("jobAd") or {}).get("sections") or {}
        text = "\n".join(str(s.get("text", "")) for s in sections.values() if isinstance(s, dict))
        url = detail.get("postingUrl") or f"https://jobs.smartrecruiters.com/{cfg['token']}/{job['id']}"
        item = company_item(org, job["name"], url, location, text,
                            f"https://careers.smartrecruiters.com/{cfg['token']}")
        item.opens = str(job.get("releasedDate") or "")[:10]
        found.append(item)
    return found, int(data.get("totalFound", len(jobs)) or 0)


def workday(org: str, cfg: dict) -> tuple[list[Opportunity], int]:
    host = f"https://{cfg['host']}.myworkdayjobs.com"
    api = f"{host}/wday/cxs/{cfg['tenant']}/{cfg['site']}"
    postings: dict[str, dict] = {}
    for query in ("intern India", "intern"):
        data = fetch_json(f"{api}/jobs", robots=True, payload={
            "appliedFacets": {}, "limit": 20, "offset": 0, "searchText": query})
        for job in data["jobPostings"]:
            if job.get("externalPath"):
                postings[job["externalPath"]] = job
    found = []
    name = org.replace(" (university)", "")
    for path, job in postings.items():
        title, location = job.get("title", ""), job.get("locationsText", "")
        if not (role_matches(title) and place_possible(location)) or len(found) >= MAX_DETAIL_FETCHES:
            continue
        info = fetch_json(f"{api}{path}", robots=True)["jobPostingInfo"]
        if info.get("canApply") is False:
            continue
        places = [info.get("location", "")] + list(info.get("additionalLocations") or [])
        country = (info.get("country") or {}).get("descriptor", "")
        location = ", ".join(dict.fromkeys(p for p in places + [country] if p))
        item = company_item(name, title, info.get("externalUrl") or f"{host}/{cfg['site']}{path}",
                            location, info.get("jobDescription", ""), f"{host}/{cfg['site']}")
        item.source = org
        item.opens = str(info.get("startDate") or "")[:10]
        item.set_deadline(parse_moment(info.get("endDate")))
        if "remote" in str(info.get("remoteType", "")).lower():
            item.work_mode = "Remote"
        found.append(item)
    return found, len(postings)


def amazon(org: str, cfg: dict) -> tuple[list[Opportunity], int]:
    url = ("https://www.amazon.jobs/en/search.json?base_query=intern&loc_query=India"
           "&result_limit=50&sort=recent")
    jobs = fetch_json(url, robots=True)["jobs"]
    found = []
    for job in jobs:
        if not role_matches(job.get("title", "")):
            continue
        text = f"{job.get('description', '')}\n{job.get('basic_qualifications', '')}"
        item = company_item("Amazon", job["title"], "https://www.amazon.jobs" + job.get("job_path", ""),
                            job.get("normalized_location") or job.get("location", ""), text,
                            "https://www.amazon.jobs/")
        opened = parse_moment(job.get("posted_date"))
        item.opens = opened.date().isoformat() if opened else ""
        found.append(item)
    return found, len(jobs)


def unstop(kind: str) -> tuple[list[Opportunity], int]:
    url = ("https://unstop.com/api/public/opportunity/search-result?"
           f"opportunity={kind}&oppstatus=open&per_page=30&page=1")
    rows = fetch_json(url, robots=True)["data"]["data"]
    found = []
    for row in rows:
        try:
            link = row.get("seo_url") or ""
            if not link and row.get("public_url"):
                link = "https://unstop.com/" + str(row["public_url"]).lstrip("/")
            regn = row.get("regnRequirements") or {}
            job = row.get("jobDetail") or {}
            item = Opportunity(
                title=one_line(row.get("title"), 160),
                org=one_line((row.get("organisation") or {}).get("name"), 80) or "Organiser not stated",
                url=link, source="Unstop", source_type="platform", source_url="https://unstop.com/",
                kind={"hackathons": "Hackathon", "competitions": "Competition"}.get(kind, "Internship"),
                description=plain_text(row.get("details"))[:8000],
                status="Potentially open — needs verification (platform listing)")
            eligible = [str(f.get("name", "")) for f in row.get("filters") or []
                        if isinstance(f, dict) and f.get("type") == "eligible"]
            if eligible:
                item.eligibility = "Platform lists: " + one_line(", ".join(eligible), 140)
            if row.get("isPaid") in (True, 1, "1"):
                item.fee = "PAID"
            elif row.get("isPaid") in (False, 0, "0"):
                item.fee = "Unstop marks it free to register"
            places = job.get("locations") or []
            item.location = one_line(", ".join(map(str, places)), 100)
            if kind == "internships":
                mode = str(job.get("type", "")).lower()
                item.work_mode = {"wfh": "Remote", "remote": "Remote", "hybrid": "Hybrid",
                                  "in_office": "On-site"}.get(mode, "Not stated")
                low, high = job.get("min_salary"), job.get("max_salary")
                if str(job.get("paid_unpaid", "")).lower() == "unpaid":
                    item.compensation = "Unpaid (stated on listing)"
                elif (low or high) and job.get("show_salary") not in (False, 0):
                    item.compensation = (f"{low or '?'}–{high or '?'} {job.get('currency') or ''} "
                                         "(listed on Unstop; check the period)").replace("fa-rupee", "INR")
            else:
                region = str(row.get("region", "")).lower()
                item.work_mode = {"online": "Online", "offline": "In person",
                                  "hybrid": "Hybrid"}.get(region, "Not stated")
                address = row.get("address_with_country_logo") or {}
                item.location = item.location or one_line(
                    f"{address.get('city') or ''} {address.get('state') or ''}", 80)
                if not item.location and item.work_mode != "Online":
                    item.location = "India (Unstop listing)"
            item.opens = str(regn.get("start_regn_dt") or "")[:10]
            item.set_deadline(parse_moment(regn.get("end_regn_dt")))
            found.append(item)
        except (AttributeError, TypeError, KeyError, ValueError) as error:
            log(f"[WARN] Skipped one malformed Unstop row: {error_label(error)}")
    return found, len(rows)


def devpost() -> tuple[list[Opportunity], int]:
    found, total = [], 0
    for page in (1, 2):
        url = ("https://devpost.com/api/hackathons?status%5B%5D=open&status%5B%5D=upcoming"
               f"&page={page}")
        rows = fetch_json(url, robots=True)["hackathons"]
        total += len(rows)
        for row in rows:
            if row.get("invite_only"):
                continue
            place = one_line((row.get("displayed_location") or {}).get("location"), 100)
            themes = ", ".join(str(t.get("name", "")) for t in row.get("themes") or [])
            item = Opportunity(
                title=one_line(row.get("title"), 160),
                org=one_line(row.get("organization_name"), 80) or "Organiser not stated",
                url=row.get("url", ""), source="Devpost", source_type="platform",
                source_url="https://devpost.com/hackathons", kind="Hackathon", location=place,
                work_mode="Online" if place.lower() == "online" else "In person", description=themes,
                status="Potentially open — needs verification (platform listing)")
            prize = one_line(row.get("prize_amount"))
            if re.search(r"[1-9]", prize):
                item.compensation = f"Prize pool {prize} (not a stipend)"
            item.set_deadline(devpost_end(row.get("submission_period_dates")))
            found.append(item)
    return found, total


def devfolio() -> tuple[list[Opportunity], int]:
    data = fetch_json("https://api.devfolio.co/api/hackathons?filter=application_open&page=1",
                      robots=True)
    rows = data["result"] if isinstance(data, dict) else data
    found = []
    for row in rows:
        settings = row.get("hackathon_setting") or {}
        if isinstance(settings, list):
            settings = settings[0] if settings else {}
        slug = settings.get("subdomain") or row.get("slug")
        if not slug or not re.fullmatch(r"[A-Za-z0-9-]+", str(slug)):
            continue
        online = bool(row.get("is_online"))
        item = Opportunity(
            title=one_line(row.get("name"), 160), org="Devfolio organiser",
            url=f"https://{slug}.devfolio.co/", source="Devfolio", source_type="platform",
            source_url="https://devfolio.co/hackathons", kind="Hackathon",
            location="Online" if online else one_line(
                ", ".join(str(x) for x in (row.get("city"), row.get("country")) if x), 100),
            work_mode="Online" if online else "In person",
            description=plain_text(row.get("desc") or row.get("tagline"))[:4000],
            status="Potentially open — needs verification (platform listing)")
        item.set_deadline(parse_moment(settings.get("reg_ends_at")))
        found.append(item)
    return found, len(rows)


def parse_feed(text: str) -> list[dict]:
    """RSS 2.0, RSS 1.0 (arXiv) and Atom. Returns [] for malformed XML."""
    if "<!ENTITY" in text[:5000].upper():
        return []
    try:
        root = ET.fromstring(text.lstrip("\ufeff \r\n\t"))
    except (ET.ParseError, ValueError):
        return []
    items = []
    for node in root.iter():
        if node.tag.rsplit("}", 1)[-1] not in ("item", "entry"):
            continue
        fields: dict[str, str] = {}
        for child in node:
            name = child.tag.rsplit("}", 1)[-1]
            value = "".join(child.itertext()).strip()
            if name == "link":
                href = child.attrib.get("href")
                if href and child.attrib.get("rel", "alternate") != "alternate":
                    continue
                value = href or value
            fields.setdefault(name, value)
        title, link = one_line(fields.get("title"), 200), safe_url(fields.get("link"))
        if title and link:
            body = fields.get("description") or fields.get("summary") or fields.get("content") or ""
            stamp = (fields.get("pubDate") or fields.get("published") or fields.get("updated")
                     or fields.get("date"))
            items.append({"title": title, "link": link, "summary": one_line(body)[:1500],
                          "published": parse_moment(stamp),
                          "announce": fields.get("announce_type", "")})
    return items


def news_leads(today: date) -> tuple[list[Opportunity], int]:
    found, total = [], 0
    for query in LEAD_QUERIES:
        params = urllib.parse.urlencode({"q": f"{query} when:7d", "hl": "en-IN",
                                         "gl": "IN", "ceid": "IN:en"})
        entries = parse_feed(fetch(f"https://news.google.com/rss/search?{params}"))[:20]
        total += len(entries)
        for entry in entries:
            title, published = entry["title"], entry["published"]
            if not published or (today - published.date()).days > 7:
                continue
            if not (re.search(r"intern|fellowship|mentorship|summer of code|hackathon|outreachy", title, re.I)
                    and re.search(r"appl|open|regist|invit|announc", title, re.I)):
                continue
            if CLOSED.search(title) or NON_TARGET_ROLE.search(title) or not TECH_ROLE.search(title):
                continue
            found.append(Opportunity(
                title=one_line(title, 160), org="News report", url=entry["link"],
                source="Google News", source_type="lead", source_url=entry["link"],
                kind="Lead", description=entry["summary"],
                status="Potentially open — needs verification (news report only)"))
    return found, total


class Monitor:
    """Runs every source in isolation and records what really happened."""

    def __init__(self) -> None:
        self.started = time.monotonic()
        self.results: dict[str, tuple[str, str]] = {}   # name -> (status, detail)
        self.complete_boards: set[str] = set()          # boards that return every open job

    def run(self, name: str, task: Callable[[], tuple[list, int]]) -> list:
        if time.monotonic() - self.started > RUN_BUDGET_SECONDS:
            self.results[name] = ("skipped", "run time limit")
            return []
        try:
            found, total = task()
            self.results[name] = (("ok", f"{total} listings") if total
                                  else ("empty", "0 listings returned"))
            return found
        except Blocked as error:
            self.results[name] = ("blocked", str(error))
        except Exception as error:          # one bad source must never stop the run
            self.results[name] = ("failed", error_label(error))
        log(f"[WARN] {name}: {self.results[name][1]}")
        return []


def discover(monitor: Monitor, profile: dict, today: date) -> list[Opportunity]:
    adapters = {"greenhouse": greenhouse, "lever": lever, "ashby": ashby,
                "smartrecruiters": smartrecruiters, "workday": workday, "amazon": amazon}
    wanted = profile["opportunities"]
    found: list[Opportunity] = []
    if wanted.get("internships", True):
        for org, kind, cfg in COMPANY_BOARDS:
            found += monitor.run(org, lambda: adapters[kind](org, cfg))
            if kind in ("greenhouse", "lever", "ashby") and monitor.results[org][0] == "ok":
                monitor.complete_boards.add(org)
        found += monitor.run("Unstop internships", lambda: unstop("internships"))
    if wanted.get("hackathons", True):
        found += monitor.run("Unstop hackathons", lambda: unstop("hackathons"))
        found += monitor.run("Devpost", devpost)
        found += monitor.run("Devfolio", devfolio)
    if wanted.get("competitions", True):
        found += monitor.run("Unstop competitions", lambda: unstop("competitions"))
    found += monitor.run("Google News leads", lambda: news_leads(today))
    return found


def check_programmes(monitor: Monitor, state: dict, today: date) -> None:
    """Notice changes in date/application wording on official programme pages."""
    for name, url in PROGRAMME_PAGES.items():
        def task(name=name, url=url):
            check_robots(url)
            lines = plain_text(fetch(url)).split("\n")
            relevant = sorted({one_line(x) for x in lines if re.search(
                r"deadline|applications? (open|close)|apply by|timeline|20\d{2}", x, re.I)
                and not re.search(r"©|copyright|all rights", x, re.I)})
            if not relevant:
                raise Blocked("no readable dates (page needs JavaScript or has none)")
            digest = sha("\n".join(relevant))
            record = state["programmes"].setdefault(name, {})
            if record.get("hash") and record["hash"] != digest:
                record["changed_on"] = today.isoformat()
            record.update(hash=digest, url=url)
            return [], len(relevant)
        monitor.run(f"{name} page", task)


# ===========================================================================
# SCREENING AND RANKING
# ===========================================================================

def load_profile(path: Path = PROFILE_FILE) -> dict:
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        log("[WARN] profile.json missing or invalid; using defaults.")
        raw = {}
    raw = raw if isinstance(raw, dict) else {}

    def section(name: str) -> dict:
        return raw[name] if isinstance(raw.get(name), dict) else {}

    def number(value: Any, default: int, low: int, high: int) -> int:
        try:
            return min(max(int(value), low), high)
        except (TypeError, ValueError):
            return default

    interests = raw.get("interests") if isinstance(raw.get("interests"), list) else []
    return {
        "graduation_year": number(section("profile").get("graduation_year"), 2029, 2024, 2040),
        "interests": [str(x).lower() for x in interests],
        "opportunities": section("opportunities"),
        "max_opportunities": number(section("limits").get("max_opportunities_per_day"), 8, 1, 15),
        "max_tech": number(section("limits").get("max_technology_updates_per_day"), 5, 0, 10),
        "weekly": section("notifications").get("weekly_review", True) is not False,
    }


def money_statement(text: str) -> str:
    match = re.search(r"\b(stipend|compensation|salary)\b[^.\n]{0,40}?((₹|INR|Rs\.?|\$|USD)\s?[\d,]+[^.\n]{0,40})",
                      text, re.I)
    return f"{one_line(match.group(2), 70)} (stated in listing)" if match else ""


def screen(item: Opportunity, profile: dict, now: datetime) -> Opportunity | None:
    """Return the item with verified details filled in, or None to reject it."""
    today, grad = now.date(), profile["graduation_year"]
    item.url = safe_url(item.url)
    if not item.url or not item.title or not item.key:
        return None
    text = f"{item.title}\n{item.description}"
    if item.deadline:
        if date.fromisoformat(item.deadline) < today:
            return None
        if item.deadline_at and datetime.fromisoformat(item.deadline_at) < now:
            return None
    if CLOSED.search(text) or SCAM.search(text) or item.fee == "PAID":
        return None

    # Fees: any unnegated fee wording rejects the listing.
    for match in FEE_SENTENCE.finditer(text):
        if not NEGATION.search(match.group(0)):
            return None
        if item.fee == "Fee status not confirmed":
            item.fee = "Listing says no fee"

    if not item.deadline and item.source_type == "company":
        moment = stated_deadline(text)
        if moment and moment < now:
            return None
        item.set_deadline(moment)

    # Old cohorts, e.g. "Summer 2025 Intern".
    years = [int(y) for y in re.findall(r"\b20\d{2}\b", item.title)]
    if years and (max(years) < today.year or (
            re.search(rf"summer\s*{today.year}", item.title, re.I) and today.month >= 8)):
        return None

    # Eligibility: reject only explicit conflicts; never claim the user qualifies.
    if ADVANCED_ONLY.search(text) or FINAL_YEAR_ONLY.search(text):
        return None
    batch_note = ""
    for match in BATCH_SENTENCE.finditer(text):
        batches = [int(y) for y in re.findall(r"\b20[2-4]\d\b", match.group(0))]
        if not batches:
            continue
        open_ended = re.search(r"or later|onwards|and beyond|or after", match.group(0), re.I)
        span = re.search(r"between|\bto\b|[-–]", match.group(0)) and len(batches) >= 2
        fits = (grad in batches or (open_ended and min(batches) <= grad)
                or (span and min(batches) <= grad <= max(batches)))
        if not fits:
            return None
        batch_note = f"Listing mentions your batch: “{one_line(match.group(0), 120)}”"
        break
    if batch_note:
        item.eligibility = batch_note
    elif (match := EARLY_YEAR.search(text)):
        start = max(match.start() - 50, 0)
        item.eligibility = f"Mentions early years: “{one_line(text[start:match.end() + 60], 130)}”"
    elif item.eligibility == "Not confirmed" and (match := ELIGIBILITY_SENTENCE.search(item.description)):
        item.eligibility = f"Not confirmed. Listing says: “{one_line(match.group(0), 130)}”"
    if item.eligibility.startswith("Platform lists:") and not re.search(
            r"engineer|undergrad|everyone|all\b|college|b\.?tech|student", item.eligibility, re.I):
        return None

    # Place and work mode.
    where = item.location
    if item.work_mode == "Not stated":
        if REMOTE.search(f"{where} {item.title}"):
            item.work_mode = "Remote"
        elif re.search(r"\bhybrid\b", f"{where} {item.title}", re.I):
            item.work_mode = "Hybrid"
    remote = item.work_mode in ("Remote", "Online")
    if item.source_type != "lead":
        if remote:
            if OTHER_REGION.search(where) and not INDIA.search(where):
                return None
        elif where:
            if not INDIA.search(where):
                return None
        elif item.source_type == "company":
            return None

    # Relevance.
    event = item.kind in ("Hackathon", "Competition")
    if item.kind == "Internship" and item.source_type == "platform":
        if NON_TARGET_ROLE.search(item.title) or not TECH_ROLE.search(item.title):
            return None
    if event and not TECH_EVENT.search(f"{item.title} {item.description[:1500]}"):
        return None

    # Money.
    if item.compensation == "Not stated" and not event:
        item.compensation = money_statement(text) or "Not stated"
        if item.compensation == "Not stated" and re.search(r"\bunpaid\b", text, re.I):
            item.compensation = "Unpaid (stated on listing)"
    unpaid = item.compensation.startswith("Unpaid")
    if unpaid and not (profile["opportunities"].get("unpaid_allowed", True)
                       and re.search(r"mentor|open.?source|research", text, re.I)):
        return None

    opened = parse_moment(item.opens)
    if item.source_type == "company" and opened and (today - opened.date()).days > 120:
        item.status = "Potentially open — needs verification (posted over 120 days ago)"

    score, reasons = 0, []

    def add(points: int, reason: str = "") -> None:
        nonlocal score
        score += points
        if reason:
            reasons.append(reason)

    add(20 if event else 35 if item.source_type == "lead" else 30)
    if AI_TERMS.search(item.title) or (event and AI_TERMS.search(item.description)):
        add(20, "AI/ML or data focus")
    elif SWE_TERMS.search(item.title):
        add(14, "software development focus")
    matched = [i for i in profile["interests"] if len(i) > 3 and i in text.lower()]
    add(min(len(matched) * 3, 12), f"matches {', '.join(matched[:2])}" if matched else "")
    if re.search(r"hyderabad|telangana|warangal", where, re.I):
        add(15, "in Telangana")
    elif INDIA.search(where):
        add(12, "in India")
    if remote:
        add(18, item.work_mode.lower())
    if "mentions" in item.eligibility:
        add(25, "listing mentions your year or batch")
    if item.compensation.startswith("Unpaid"):
        add(-20)
    elif item.compensation != "Not stated":
        add(10, "prize listed" if event else "pay stated")
    if item.source_type == "company":
        add(12, "employer's own job board")
    if item.deadline:
        add(5)
    item.score, item.reasons = score, reasons
    return item if score >= MIN_SCORE else None


def is_known(item: Opportunity, state: dict, fingerprints: set[str]) -> bool:
    legacy = state["_legacy"]
    return (item.key in state["items"] or item.fingerprint in fingerprints
            or any(v in legacy for v in (item.url, item.key, sha(item.url), sha(item.key))))


def refresh_tracked(state: dict, screened: list[Opportunity], monitor: Monitor, today: date) -> None:
    """Keep tracked entries current: extensions, closures and last-seen dates."""
    live = {i.key: i for i in screened}
    for key, record in state["items"].items():
        if key in live:
            item = live[key]
            record.update(last_seen=today.isoformat(), status=item.status, closed=False)
            if item.deadline:
                record.update(deadline=item.deadline, deadline_at=item.deadline_at, legacy=False)
        elif record.get("source") in monitor.complete_boards:
            record["closed"] = True


def select(screened: list[Opportunity], state: dict, limit: int) -> tuple[list, list]:
    state["_legacy"] = set(state["legacy_seen"])
    fingerprints = {r.get("fingerprint") for r in state["items"].values()}
    chosen: list[Opportunity] = []
    leads: list[Opportunity] = []
    per_source: dict[str, int] = {}
    events = 0
    for item in sorted(screened, key=lambda i: (-i.score, i.deadline or "9999", i.title)):
        if is_known(item, state, fingerprints):
            continue
        if item.source_type == "lead":
            if len(leads) < MAX_LEADS:
                leads.append(item)
                fingerprints.add(item.fingerprint)
            continue
        event = item.kind in ("Hackathon", "Competition")
        if len(chosen) >= limit or per_source.get(item.source, 0) >= MAX_PER_SOURCE\
                or (event and events >= MAX_EVENTS):
            continue          # not marked as seen, so it can appear another day
        per_source[item.source] = per_source.get(item.source, 0) + 1
        events += event
        chosen.append(item)
        fingerprints.add(item.fingerprint)
    del state["_legacy"]
    return chosen, leads


def record_item(state: dict, item: Opportunity, today: date) -> None:
    state["items"][item.key] = {
        "title": item.title, "org": item.org, "url": item.url, "source": item.source,
        "type": item.source_type, "kind": item.kind, "deadline": item.deadline or None,
        "deadline_at": item.deadline_at, "status": item.status, "fingerprint": item.fingerprint,
        "first_seen": today.isoformat(), "last_seen": today.isoformat(), "reminders": {},
    }


# ===========================================================================
# DEADLINE REMINDERS
# ===========================================================================

def due_reminders(state: dict, now: datetime) -> list[tuple[str, str, int]]:
    """(item key, stage, days left). A delayed run still catches its stage."""
    due = []
    for key, record in state["items"].items():
        if record.get("closed") or record.get("legacy") or not record.get("deadline"):
            continue
        try:
            days = (date.fromisoformat(record["deadline"]) - now.date()).days
            if record.get("deadline_at") and datetime.fromisoformat(record["deadline_at"]) < now:
                continue
        except (ValueError, TypeError):
            continue
        for stage, (low, high) in STAGES.items():
            if low <= days <= high and stage not in record.setdefault("reminders", {}):
                due.append((key, stage, days))
    return sorted(due, key=lambda d: d[2])


# ===========================================================================
# TECHNOLOGY INTELLIGENCE
# ===========================================================================

PROMOTIONAL = re.compile(r"webinar|sponsor|customer stor|partnership|partners with|funding|raises \$|"
                         r"we.re hiring|meetup|appoint|case study|how .{2,40} uses|newsletter|podcast", re.I)


def tech_wanted(category: str, title: str) -> bool:
    if PROMOTIONAL.search(title):
        return False
    if category == "release":
        if re.search(r"(rc|alpha|beta|nightly|dev|post)[.-]?\d*\b|a\d+$|b\d+$", title, re.I):
            return False
        patch = re.search(r"\b\d+\.\d+\.(\d+)\b", title)
        # FastAPI-style 0.x versions release often; skip them and pure patch releases.
        return not (patch and int(patch.group(1)) > 0)
    return True


def tech_score(category: str, title: str, summary: str) -> int:
    base = {"models": 30, "research": 22, "paper": 14, "tools": 22, "language": 20,
            "release": 24, "repo": 18}[category]
    text = f"{title} {summary}".lower()
    keywords = ("introducing", "release", "open source", "open-source", "model", "agent", "llm",
                "python", "java", "inference", "benchmark", "framework", "api")
    return base + sum(3 for word in keywords if word in text) + (8 if word_in(title) else 0)


def word_in(title: str) -> bool:
    return bool(re.search(r"introducing|announcing|released|now available|\b\d+\.\d+\b", title, re.I))


def github_repos(today: date) -> tuple[list[dict], int]:
    since = (today - timedelta(days=30)).isoformat()
    query = urllib.parse.urlencode({"q": f"created:>{since} stars:>500 topic:llm",
                                    "sort": "stars", "order": "desc", "per_page": 10})
    headers = {"Accept": "application/vnd.github+json"}
    if os.getenv("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    rows = fetch_json(f"https://api.github.com/search/repositories?{query}", headers=headers)["items"]
    return [{"title": f"New repository: {r['full_name']}", "link": r["html_url"],
             "summary": f"{one_line(r.get('description'), 220)} ({r.get('stargazers_count', 0)} stars)",
             "published": None, "source": "GitHub", "category": "repo"}
            for r in rows if r.get("description") and not r.get("fork")], len(rows)


def title_words(title: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", title.lower()) if len(w) > 2}


def technology(monitor: Monitor, state: dict, limit: int, today: date) -> list[dict]:
    candidates: list[dict] = []
    for name, category, url in TECH_FEEDS:
        def task(name=name, category=category, url=url):
            entries = parse_feed(fetch(url))
            if not entries:
                raise ET.ParseError("no entries")
            fresh = []
            for entry in entries[:80]:
                published = entry["published"]
                # Undated or old posts are not "news"; arXiv replacements are not new papers.
                if not published or (today - published.date()).days > TECH_MAX_AGE_DAYS:
                    continue
                if entry["announce"] and entry["announce"] != "new":
                    continue
                if not tech_wanted(category, entry["title"]):
                    continue
                if category == "release":
                    entry["title"] = f"{name.replace(' release', '')} {entry['title']}"
                entry["summary"] = re.sub(r"^arXiv:\S+ Announce Type: \S+ Abstract: ", "", entry["summary"])
                fresh.append({**entry, "source": name, "category": category})
            return fresh, len(entries)
        candidates += monitor.run(name, task)
    candidates += monitor.run("GitHub new repositories", lambda: github_repos(today))

    for c in candidates:
        c["score"] = tech_score(c["category"], c["title"], c["summary"])
    chosen: list[dict] = []
    counts: dict[str, int] = {}
    old_titles = [title_words(t.get("title", "")) for t in state["tech_log"]]
    for c in sorted(candidates, key=lambda x: -x["score"]):
        key = canonical_url(c["link"])
        if len(chosen) >= limit or key in state["seen_tech"] or c["link"] in state["seen_tech"]:
            continue
        cap = 1 if c["category"] in ("paper", "repo") else 2
        words = title_words(c["title"])
        if counts.get(c["category"], 0) >= cap or any(
                words and len(words & other) / len(words | other) > 0.6
                for other in old_titles + [title_words(x["title"]) for x in chosen]):
            continue
        counts[c["category"]] = counts.get(c["category"], 0) + 1
        sentences = re.split(r"(?<=[.!?])\s+", c["summary"])
        c["summary"] = one_line(" ".join(sentences[:2]), 300) or "Open the source for details."
        text = f"{c['title']} {c['summary']}"
        c["why"] = next((why for pattern, why in WHY_IT_MATTERS if re.search(pattern, text, re.I)),
                        WHY_BY_CATEGORY[c["category"]])
        c["key"] = key
        chosen.append(c)
    return chosen


# ===========================================================================
# MESSAGES AND TELEGRAM
# ===========================================================================

@dataclass
class Block:
    """A piece of a message that is never split. on_sent runs after delivery."""
    text: str
    on_sent: Callable[[], None] | None = None


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def link(url: str, label: str) -> str:
    return f'<a href="{esc(url)}">{esc(label)}</a>' if safe_url(url) else esc(label)


def nice_date(value: str) -> str:
    try:
        return date.fromisoformat(value).strftime("%d %b %Y")
    except (ValueError, TypeError):
        return "Deadline unknown"


def opportunity_block(number: int, item: Opportunity) -> str:
    deadline = nice_date(item.deadline) if item.deadline else "Deadline unknown"
    why = ", ".join(item.reasons[:4]) or "matches your target roles"
    source = "" if item.source == item.org else f" · via {item.source}"
    return "\n".join([
        f"<b>{number}. {esc(item.title)}</b>",
        f"🏢 {esc(item.org)} · {esc(item.kind)}{esc(source)}",
        f"✨ Why: {esc(why)}",
        f"📍 {esc(item.location or 'Location not stated')} · {esc(item.work_mode)}",
        f"💰 {esc(item.compensation)}",
        f"🎓 Eligibility: {esc(item.eligibility)}",
        f"⏳ Deadline: {esc(deadline)}",
        f"💳 Fee: {esc(item.fee)}",
        f"🔎 {esc(item.status)}",
        f"🔗 {link(item.url, 'Apply / view listing')}",
    ])


def status_text(monitor: Monitor) -> str:
    counts: dict[str, list[str]] = {}
    for name, (status, detail) in monitor.results.items():
        counts.setdefault(status, []).append(f"{name} ({detail})")
    ok, total = len(counts.get("ok", [])), len(monitor.results)
    verdict = ("Discovery FAILED today. An empty list does not mean there are no openings." if not ok
               else "Discovery was only partly successful." if ok < total * 0.7
               else "Discovery worked for most sources." if ok < total
               else "All sources responded.")
    lines = ["<b>D. MONITORING STATUS</b>", f"{ok} of {total} automated sources returned data. {verdict}"]
    for status, title in (("failed", "Failed"), ("blocked", "Not readable"),
                          ("empty", "Returned nothing"), ("skipped", "Skipped")):
        names = counts.get(status, [])
        if names:
            extra = f" +{len(names) - 8} more" if len(names) > 8 else ""
            lines.append(f"• {title}: {esc('; '.join(names[:8]))}{extra}")
    lines.append("Other portals and career pages are not monitored; see the Sunday review links.")
    return "\n".join(lines)


def daily_blocks(chosen: list[Opportunity], leads: list[Opportunity], tech: list[dict],
                 reminders: list[tuple[str, str, int]], monitor: Monitor, state: dict,
                 now: datetime) -> list[Block]:
    today = now.date()
    blocks = [Block(f"🚀 <b>AI OPPORTUNITY SCOUT</b>\n{esc(now.strftime('%A, %d %B %Y'))} (IST)")]
    blocks.append(Block("<b>A. NEW OPPORTUNITIES</b>" if chosen else
                        "<b>A. NEW OPPORTUNITIES</b>\nNo new relevant opportunities passed the checks today."))
    for number, item in enumerate(chosen, 1):
        blocks.append(Block(opportunity_block(number, item),
                            lambda item=item: record_item(state, item, today)))
    if leads:
        blocks.append(Block("<b>Unverified news leads</b> (find the official page before applying)"))
        for item in leads:
            blocks.append(Block(f"• {esc(item.title)}\n{link(item.url, 'Read report')}",
                                lambda item=item: record_item(state, item, today)))
    if tech:
        blocks.append(Block("<b>B. TECHNOLOGY INTELLIGENCE</b>"))
        for number, entry in enumerate(tech, 1):
            def sent(entry=entry):
                state["seen_tech"][entry["key"]] = today.isoformat()
                state["tech_log"].append({"date": today.isoformat(), "title": entry["title"],
                                          "url": entry["link"], "score": entry["score"]})
            blocks.append(Block(
                f"<b>{number}. {esc(entry['title'])}</b>\n{esc(entry['summary'])}\n"
                f"<i>Why it matters:</i> {esc(entry['why'])}\n"
                f"🔗 {link(entry['link'], 'Source: ' + entry['source'])}", sent))
    if reminders:
        blocks.append(Block("<b>C. DEADLINE REMINDERS</b>"))
        for key, stage, days in reminders:
            record = state["items"][key]
            left = "closes TODAY" if days == 0 else f"{days} day{'s' if days != 1 else ''} left"

            def sent(record=record, stage=stage):
                record.setdefault("reminders", {})[stage] = today.isoformat()
            blocks.append(Block(
                f"⏰ <b>{esc(left)}</b>: {esc(record.get('title', 'Opportunity'))}\n"
                f"{esc(record.get('org', ''))} · {esc(nice_date(record.get('deadline')))}\n"
                f"🔗 {link(record.get('url', ''), 'Open listing and recheck the date')}", sent))
    blocks.append(Block(status_text(monitor)))
    return blocks


def compact_list(records: list[dict], limit: int = 10) -> str:
    lines = [f"• {link(r.get('url', ''), one_line(r.get('title'), 80))} — {esc(one_line(r.get('org'), 40))}"
             + (f" (due {esc(nice_date(r['deadline']))})" if r.get("deadline") else "")
             for r in records[:limit]]
    if len(records) > limit:
        lines.append(f"…and {len(records) - limit} more")
    return "\n".join(lines) or "Nothing to show."


def weekly_blocks(state: dict, monitor: Monitor, now: datetime) -> list[Block]:
    today = now.date()
    week = (today - timedelta(days=6)).isoformat()
    records = [r for r in state["items"].values() if not r.get("legacy")]
    new = [r for r in records if r.get("first_seen", "") >= week]
    live = [r for r in records if not r.get("closed")]
    soon = sorted((r for r in live if r.get("deadline")
                   and today.isoformat() <= r["deadline"] <= (today + timedelta(days=10)).isoformat()),
                  key=lambda r: r["deadline"])
    still = [r for r in live if r.get("first_seen", "") < week and r.get("last_seen", "") >= week
             and r.get("type") != "lead" and (r.get("deadline") or today.isoformat()) >= today.isoformat()]
    header = f"📊 <b>WEEKLY REVIEW</b> — week ending {esc(today.strftime('%d %b %Y'))}"
    blocks = [Block(header),
              Block(f"<b>Found this week: {len(new)}</b>\n{compact_list(new, 8)}"),
              Block(f"<b>Earlier finds still listed: {len(still)}</b>\n{compact_list(still, 6)}"),
              Block(f"<b>Deadlines in the next 10 days</b>\n{compact_list(soon, 8)}")]
    best = sorted((t for t in state["tech_log"] if t.get("date", "") >= week),
                  key=lambda t: -t.get("score", 0))[:4]
    if best:
        blocks.append(Block("<b>Worth revisiting</b>\n" + "\n".join(
            f"• {link(t['url'], one_line(t['title'], 90))}" for t in best)))
    changes = [f"• {link(r.get('url', ''), name)}: dates or application text changed"
               for name, r in state["programmes"].items() if r.get("changed_on", "") >= week]
    broken = [f"• {esc(name)}: failing for {h['fails']} runs ({esc(h.get('detail', ''))})"
              for name, h in state["health"].items()
              if name in monitor.results and h.get("fails", 0) >= 3]
    blocks.append(Block("<b>Source changes</b>\n" + ("\n".join(changes + broken[:12])
                                                     or "No important changes detected.")))
    links = [link(url, name) for name, url in REFERENCE_LINKS.items()]
    for start in range(0, len(links), 22):
        title = "<b>Check by hand (NOT monitored)</b>\n" if start == 0 else ""
        blocks.append(Block(title + " · ".join(links[start:start + 22])))
    return blocks


def pack(blocks: list[Block], limit: int = TELEGRAM_LIMIT) -> list[tuple[str, list[Block]]]:
    """Group whole blocks into messages, so links and HTML tags are never cut."""
    messages: list[tuple[str, list[Block]]] = []
    text, members = "", []
    for block in blocks:
        body = block.text
        if len(body) > limit:          # safety net: plain, escaped and truncated
            body = esc(one_line(body, limit // 6))
        if text and len(text) + len(body) + 2 > limit:
            messages.append((text, members))
            text, members = "", []
        text = f"{text}\n\n{body}" if text else body
        members.append(block)
    if text:
        messages.append((text, members))
    return messages


def send_telegram(text: str) -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = {"chat_id": chat, "text": text, "parse_mode": "HTML",
               "disable_web_page_preview": "true"}
    for attempt in range(1, 4):
        try:
            request = urllib.request.Request(url, data=urllib.parse.urlencode(payload).encode())
            with urllib.request.urlopen(request, timeout=30) as response:
                if not json.loads(response.read().decode("utf-8")).get("ok"):
                    raise RuntimeError("Telegram rejected the message")
            time.sleep(1)
            return
        except urllib.error.HTTPError as error:
            try:
                reply = json.loads(error.read().decode("utf-8", errors="replace"))
            except (ValueError, OSError):
                reply = {}
            description = str(reply.get("description", ""))
            if error.code == 400 and "parse" in description.lower() and "parse_mode" in payload:
                payload.pop("parse_mode")       # fall back to plain text with visible links
                payload["text"] = plain_text(re.sub(r'<a href="([^"]+)">(.*?)</a>', r"\2: \1", text))
                continue
            if error.code in (429, 500, 502, 503, 504) and attempt < 3:
                wait = (reply.get("parameters") or {}).get("retry_after", attempt * 3)
                time.sleep(min(float(wait), 60))
                continue
            raise RuntimeError(f"Telegram HTTP {error.code}: {description}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            # Not retried: the message may have arrived. Unsent state is retried next run.
            raise RuntimeError(f"Telegram network error: {type(error).__name__}") from None
    raise RuntimeError("Telegram delivery failed")


def deliver(blocks: list[Block], state: dict, dry_run: bool,
            send: Callable[[str], None] | None = None) -> None:
    for text, members in pack(blocks):
        if dry_run:
            print("\n----- MESSAGE -----\n" + text)
            continue
        (send or send_telegram)(text)
        for block in members:
            if block.on_sent:
                block.on_sent()
        save_state(state)            # save after every delivered message


# ===========================================================================
# MAIN
# ===========================================================================

def update_health(state: dict, monitor: Monitor, today: date) -> None:
    for name, (status, detail) in monitor.results.items():
        record = state["health"].setdefault(name, {"fails": 0})
        if status == "ok":
            record.update(fails=0, last_ok=today.isoformat(), detail=detail)
        elif status != "skipped":
            record.update(fails=record.get("fails", 0) + 1, detail=detail)


def weekly_due(state: dict, now: datetime) -> bool:
    """Sunday, or Monday if Sunday's run never delivered it."""
    weekday = now.weekday()
    if weekday not in (6, 0):
        return False
    sunday = now.date() - timedelta(days=0 if weekday == 6 else 1)
    last = state["runs"].get("last_weekly", "")
    if weekday == 0 and not state["runs"].get("first_run", "9999") <= sunday.isoformat():
        return False
    return last < sunday.isoformat()


def run(mode: str) -> int:
    dry_run = mode == "dry-run"
    now = now_ist()
    today = now.date()
    if not dry_run and not (os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
                            and os.getenv("TELEGRAM_CHAT_ID", "").strip()):
        log("[FATAL] TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is missing.")
        return 1
    try:
        state = load_state()
    except StateError as error:
        log(f"[FATAL] {error}")
        if not dry_run:
            send_telegram(f"⚠️ Opportunity Scout stopped: {esc(error)}")
        return 1

    daily_done = state["runs"].get("last_daily") == today.isoformat()
    weekly_wanted = mode == "weekly"
    if daily_done and mode == "normal" and not weekly_due(state, now):
        log("[INFO] Today's briefing was already sent. Nothing to do.")
        return 0

    profile = load_profile()
    state["runs"].setdefault("first_run", today.isoformat())
    monitor = Monitor()
    raw = discover(monitor, profile, today)
    screened = []
    for item in raw:
        try:
            if (kept := screen(item, profile, now)):
                screened.append(kept)
        except (ValueError, TypeError, AttributeError) as error:
            log(f"[WARN] Skipped a malformed listing from {item.source}: {error_label(error)}")
    log(f"[INFO] {len(raw)} candidates, {len(screened)} passed screening.")

    refresh_tracked(state, screened, monitor, today)
    send_daily = not daily_done or mode in ("force", "dry-run")
    if send_daily:
        check_programmes(monitor, state, today)
        chosen, leads = select(screened, state, profile["max_opportunities"])
        tech = technology(monitor, state, profile["max_tech"], today)
        update_health(state, monitor, today)
        reminders = due_reminders(state, now)
        deliver(daily_blocks(chosen, leads, tech, reminders, monitor, state, now), state, dry_run)
        state["runs"]["last_daily"] = today.isoformat()
        log(f"[INFO] Daily briefing: {len(chosen)} opportunities, {len(leads)} leads, "
            f"{len(tech)} tech updates, {len(reminders)} reminders.")

    if profile["weekly"] and (weekly_wanted or weekly_due(state, now)):
        deliver(weekly_blocks(state, monitor, now), state, dry_run)
        state["runs"]["last_weekly"] = today.isoformat()

    for name, (status, detail) in monitor.results.items():
        log(f"  {status:8} {name}: {detail}")
    if not dry_run:
        prune_state(state, today)
        save_state(state)
    # Fail the workflow (so GitHub emails you) only if nothing at all could be read.
    return 1 if monitor.results and not any(s == "ok" for s, _ in monitor.results.values()) else 0


def main(argv: list[str]) -> int:
    modes = {"--dry-run": "dry-run", "--force": "force", "--weekly": "weekly"}
    mode = next((modes[a] for a in argv if a in modes),
                os.getenv("SCOUT_MODE", "normal").strip().lower() or "normal")
    if mode not in ("normal", "dry-run", "force", "weekly"):
        mode = "normal"
    try:
        return run(mode)
    except Exception as error:
        log(f"[FATAL] {type(error).__name__}: {error}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
