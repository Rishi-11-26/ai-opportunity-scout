# AI Opportunity Scout

Automated, free, stdlib-only Python scout that discovers, verifies, ranks, and delivers daily AI/ML, Data Science, and Software Engineering opportunities plus technology intelligence to Telegram.

Tailored for a first- or second-year B.Tech CSE student in India (configured via [`profile.json`](profile.json)).

## Key Features

- **Zero paid APIs or third-party dependencies** — runs entirely on the Python 3.12+ standard library.
- **Multi-source discovery** across employer ATS boards (Greenhouse, Lever, Ashby, SmartRecruiters, Workday, Amazon), opportunity platforms (Unstop, Devpost, Devfolio), Google News leads (strictly marked *unverified*), official programme pages (change detection), and AI/developer technology feeds & GitHub releases.
- **Strict remote eligibility screening** — distinguishes:
  - `Worldwide remote` (only when explicitly stated)
  - `Country-restricted remote` (rejects non-India countries such as US/UK/EU/Armenia unless India is explicitly included)
  - `Remote (eligible countries undisclosed)` (kept distinct and ranked below verified India/worldwide roles)
  - `Hybrid` / `On-site` / `Online` / `Not stated`
- **Opportunity classification** — distinguishes `Internship`, `Hackathon`, `Competition`, `Quiz`, `Coding test`, `Mentorship`, `Student program`, `Scholarship`, and `Other` (Unstop events are not all lumped into `Hackathon`).
- **Structured eligibility confidence** — `Explicitly eligible`, `Partially confirmed`, `Unknown`, and `Ineligible`. Platform tags like `"All"` are treated as *partially confirmed* with a verification notice, never as proof of Indian 1st/2nd-year eligibility.
- **Honest fees & compensation** — Unstop `isPaid=False` is **not** treated as proof of free participation; unknown fees stay `Fee status not confirmed`, and unknown stipends stay `Not stated`. Generic Devpost AI tags and prize pools do **not** inflate relevance scores.
- **Deadline & expiry handling** — IST timezone-aware expiry filtering, never invents missing deadlines, and flags deadlines within 48 hours as `URGENT (≤48h)`.
- **Deduplication & tracking** — canonical URL + fingerprint deduplication, separate `RAW`, `SCREENED`, and `DEDUPLICATED` log counts, persistent history in [`seen.json`](seen.json), automatic migration of legacy formats, and material-update notifications (deadline changes, closures, reopenings).
- **Telegram reliability** — HTML escaping, safe block chunking (`3800` char limit), 429/5xx retry handling, plain-text fallback on HTML parse errors, and token redaction in logs.
- **Source isolation & politeness** — respects `robots.txt` (HTTP 429 on `robots.txt` fails fast without aggressive retries), per-host rate limiting, and continues healthy sources when individual sources fail.

## Active Automated Sources

### Employer ATS Boards (`company`)
- **Greenhouse:** Anthropic, Postman, PhonePe, Groww
- **Lever:** Paytm, Meesho
- **Ashby:** OpenAI
- **SmartRecruiters:** Freshworks, Visa
- **Workday:** NVIDIA, Adobe (university & experienced), Salesforce, Intel, Mastercard, Walmart Global Tech
- **Custom API:** Amazon Jobs (India intern search)

### Opportunity Platforms (`platform`)
- **Unstop:** internships, hackathons, competitions (reclassified by type)
- **Devpost:** open/upcoming hackathons (theme tags kept separate from relevance scoring)
- **Devfolio:** open hackathons

### News Leads (`lead` — strictly UNVERIFIED)
- **Google News RSS:** India student internship, fellowship, MeitY/AICTE/NITI Aayog, and GSoC/Outreachy/LFX queries

### Official Programme Pages (`watch` — change detection only)
- Google Summer of Code, Outreachy, LFX Mentorship, MLH Fellowship, Infosys InStep, Code for GovTech, AICTE Internship Portal

### Technology Intelligence
- **Feeds:** OpenAI, Google DeepMind, Google Research, arXiv (`cs.LG`, `cs.AI`), Hugging Face, GitHub Blog, NVIDIA Developer, Python Insider, Inside Java, Spring
- **GitHub Releases:** PyTorch, Transformers, scikit-learn, FastAPI, vLLM
- **GitHub Trending New Repos:** topic `llm`, created in last 30 days, >500 stars

### Reference-Only Sources (NOT monitored)
Listed in the Sunday weekly review for manual checking: Internshala, Naukri, Indeed, LinkedIn, Wellfound, Instahyre, Cutshort, Kaggle, AIcrowd, Zindi, DrivenData, Hack2Skill, HackerEarth, SWAYAM Plus, Forage, major IT/product company career portals, and government portals (see `REFERENCE_LINKS` in [`main.py`](main.py)).

## Setup & Secrets

1. Create a Telegram bot via `@BotFather` and copy the bot token.
2. Get your Telegram chat ID (e.g. via `@userinfobot` or `getUpdates`).
3. Add the following **GitHub Actions Repository Secrets**:
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
4. Optionally set `GITHUB_TOKEN` (already provided in Actions if needed) to raise GitHub Search API rate limits.

## CLI Modes

```bash
python main.py             # Normal daily run (sends Telegram & saves seen.json)
python main.py --dry-run   # Fetch, screen, and print briefing; sends nothing, saves nothing
python main.py --force     # Send briefing even if today's already went out
python main.py --weekly    # Also send the weekly review now
python main.py --status    # Print tracking history & source-health summary; sends/saves nothing
python main.py --scheduled # Mark run as scheduled (used by cron to avoid manual suppression)
```

The same modes can be set via `SCOUT_MODE` (`normal`, `dry-run`, `force`, `weekly`, `status`) and `SCOUT_TRIGGER` (`schedule`, `manual`).

## Scheduling (GitHub Actions)

Configured in [`.github/workflows/scout.yml`](.github/workflows/scout.yml):

- **08:05 AM IST** (`35 2 * * *` UTC) — primary scheduled run
- **09:05 AM IST** (`35 3 * * *` UTC) — recovery run (runs only if the primary scheduled run did not succeed today)
- **Concurrency protection** (`cancel-in-progress: false`) prevents overlapping runs from corrupting `seen.json`
- **Manual dispatch safety** — manual `workflow_dispatch` runs accept a `mode` choice (`normal`, `force`, `weekly`, `dry-run`, `status`) and do **not** update `last_scheduled_daily`, so a manual test before 08:05 IST never suppresses the scheduled briefing; tracked items in `seen.json` prevent duplicate notifications.

## Running Tests

```bash
python -m unittest discover -s tests -v
```

No paid APIs, network access, or Telegram secrets are required for unit tests.

## Known Limitations

- Workday career sites (Adobe, Intel, Mastercard, NVIDIA) frequently rate-limit or block `robots.txt` checks from shared CI IPs; those runs gracefully skip the blocked board and report it in status.
- Some ATS tokens (e.g., Postman, PhonePe) may return HTTP 404 if the company migrates its career platform.
- Pages requiring JavaScript (e.g., Code for GovTech) or blocking automated clients (e.g., Infosys InStep HTTP 403) cannot be parsed reliably without a browser.
- Remote roles whose eligible countries are undisclosed pass with low priority and an explicit `Remote (eligible countries undisclosed)` label — always verify location eligibility on the official listing before applying.
- Google News leads are media reports only and must always be verified on the official organiser page.
