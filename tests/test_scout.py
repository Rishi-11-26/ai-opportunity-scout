import io
import json
import sys
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import main as scout  # noqa: E402


def make_profile(grad_year: int = 2029) -> dict:
    return {
        "graduation_year": grad_year,
        "interests": ["artificial intelligence", "machine learning", "data science", "python", "java", "backend development"],
        "opportunities": {
            "internships": True,
            "hackathons": True,
            "competitions": True,
            "unpaid_allowed": True,
        },
        "max_opportunities": 8,
        "max_tech": 5,
        "weekly": True,
    }


def make_now() -> datetime:
    return datetime(2026, 12, 26, 8, 5, tzinfo=scout.IST)


class TestRemoteEligibility(unittest.TestCase):
    def test_nvidia_yerevan_armenia_remote_is_rejected(self):
        item = scout.Opportunity(
            title="Software Engineering Intern",
            org="NVIDIA",
            url="https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite/job/Yerevan/SWE-Intern",
            source="NVIDIA",
            source_type="company",
            location="Yerevan, Armenia",
            work_mode="Remote",
            description="Great internship opportunity.",
        )
        result = scout.screen(item, make_profile(), make_now())
        self.assertIsNone(result, "Country-restricted remote role in Armenia must not pass India eligibility.")

    def test_worldwide_remote_passes_and_is_labeled_worldwide(self):
        item = scout.Opportunity(
            title="Machine Learning Intern",
            org="OpenOrg",
            url="https://example.com/jobs/ml-intern",
            source="OpenOrg",
            source_type="company",
            location="Remote",
            work_mode="Remote",
            description="This role is worldwide remote and open to all countries. Batch 2029 students welcome.",
        )
        result = scout.screen(item, make_profile(), make_now())
        self.assertIsNotNone(result)
        self.assertEqual(result.work_mode, "Worldwide remote")
        self.assertEqual(result.eligibility_confidence, "explicitly_eligible")

    def test_remote_undisclosed_is_not_assumed_worldwide(self):
        item = scout.Opportunity(
            title="Software Engineering Intern",
            org="Acme",
            url="https://example.com/jobs/swe-undisclosed",
            source="Acme",
            source_type="company",
            location="Remote",
            work_mode="Remote",
            description="Build backend services in Python.",
        )
        result = scout.screen(item, make_profile(), make_now())
        self.assertIsNotNone(result)
        self.assertEqual(result.work_mode, "Remote (eligible countries undisclosed)")
        self.assertNotEqual(result.eligibility_confidence, "explicitly_eligible")

    def test_remote_india_included_is_country_restricted_and_eligible(self):
        item = scout.Opportunity(
            title="AI Engineer Intern",
            org="TechCo",
            url="https://example.com/jobs/ai-india-remote",
            source="TechCo",
            source_type="company",
            location="Bengaluru, India (Remote)",
            work_mode="Remote",
            description="Open to B.Tech undergraduates in India, class of 2029.",
        )
        result = scout.screen(item, make_profile(), make_now())
        self.assertIsNotNone(result)
        self.assertEqual(result.work_mode, "Country-restricted remote")
        self.assertEqual(result.eligibility_confidence, "explicitly_eligible")

    def test_us_state_remote_is_rejected(self):
        item = scout.Opportunity(
            title="Backend Intern",
            org="USCorp",
            url="https://example.com/jobs/us-remote",
            source="USCorp",
            source_type="company",
            location="San Francisco, CA",
            work_mode="Remote",
            description="Remote role based in California.",
        )
        self.assertIsNone(scout.screen(item, make_profile(), make_now()))

    def test_remote_with_us_only_clause_in_description_is_rejected(self):
        item = scout.Opportunity(
            title="Data Science Intern",
            org="RestrictCo",
            url="https://example.com/jobs/us-only",
            source="RestrictCo",
            source_type="company",
            location="Remote",
            work_mode="Remote",
            description="Candidates must be authorized to work in the United States.",
        )
        self.assertIsNone(scout.screen(item, make_profile(), make_now()))

    def test_hybrid_india_passes_non_india_rejected(self):
        india = scout.Opportunity(
            title="Software Intern", org="CoA", url="https://example.com/a",
            source="CoA", source_type="company", location="Hyderabad, India",
            work_mode="Hybrid", description="Python backend role.",
        )
        non_india = scout.Opportunity(
            title="Software Intern", org="CoB", url="https://example.com/b",
            source="CoB", source_type="company", location="London, UK",
            work_mode="Hybrid", description="Python backend role.",
        )
        self.assertEqual(scout.screen(india, make_profile(), make_now()).work_mode, "Hybrid")
        self.assertIsNone(scout.screen(non_india, make_profile(), make_now()))

    def test_onsite_india_passes_non_india_rejected(self):
        india = scout.Opportunity(
            title="ML Intern", org="CoA", url="https://example.com/c",
            source="CoA", source_type="company", location="Pune, India",
            work_mode="On-site", description="Machine learning intern.",
        )
        non_india = scout.Opportunity(
            title="ML Intern", org="CoB", url="https://example.com/d",
            source="CoB", source_type="company", location="Berlin, Germany",
            work_mode="On-site", description="Machine learning intern.",
        )
        self.assertEqual(scout.screen(india, make_profile(), make_now()).work_mode, "On-site")
        self.assertIsNone(scout.screen(non_india, make_profile(), make_now()))

    def test_bare_global_in_name_does_not_claim_worldwide_remote(self):
        item = scout.Opportunity(
            title="AI/ML Engineer Internship",
            org="InLighnX Global Pvt. Ltd.",
            url="https://unstop.com/internships/aiml-test",
            source="Unstop",
            source_type="platform",
            location="",
            work_mode="Remote",
            description="Work with our global engineering team on ML models.",
        )
        result = scout.screen(item, make_profile(), make_now())
        self.assertIsNotNone(result)
        self.assertEqual(result.work_mode, "Remote (eligible countries undisclosed)")

    def test_campus_ambassador_internship_is_rejected(self):
        item = scout.Opportunity(
            title="Campus Ambassador Internship",
            org="Wellness Co",
            url="https://unstop.com/internships/campus-ambassador",
            source="Unstop",
            source_type="platform",
            kind="Student program",
            location="Mumbai, India",
            work_mode="Hybrid",
            description="Promote brand on campus.",
        )
        self.assertIsNone(scout.screen(item, make_profile(), make_now()))

    def test_worldwide_remote_outranks_undisclosed_remote(self):
        ww = scout.Opportunity(
            title="Software Intern", org="A", url="https://example.com/ww",
            source="A", source_type="company", location="Remote", work_mode="Remote",
            description="Worldwide remote internship in Python.",
        )
        und = scout.Opportunity(
            title="Software Intern", org="B", url="https://example.com/und",
            source="B", source_type="company", location="Remote", work_mode="Remote",
            description="Remote internship in Python.",
        )
        s_ww = scout.screen(ww, make_profile(), make_now())
        s_und = scout.screen(und, make_profile(), make_now())
        self.assertGreater(s_ww.score, s_und.score)


class TestClassification(unittest.TestCase):
    def test_unstop_classification_variants(self):
        cases = [
            ("AI Quiz Challenge 2027", "", "competitions", "Quiz"),
            ("National Coding Test & Assessment", "", "competitions", "Coding test"),
            ("DV Python Debugging Test", "", "hackathons", "Coding test"),
            ("Backend Debug Challenge", "", "hackathons", "Coding test"),
            ("Bug Bash 2027", "", "competitions", "Coding test"),
            ("Women in AI Scholarship 2027", "", "competitions", "Scholarship"),
            ("Open Source Mentorship Program", "", "competitions", "Mentorship"),
            ("Google Student Ambassador Program", "", "competitions", "Student program"),
            ("Buildathon for GenAI", "", "hackathons", "Hackathon"),
            ("Algorithm Case Competition", "", "competitions", "Competition"),
            ("Software Developer Intern", "", "internships", "Internship"),
            ("General Tech Opportunity", "", "other", "Other"),
        ]
        for title, desc, default_kind, expected in cases:
            with self.subTest(title=title):
                self.assertEqual(scout.classify_opportunity(title, desc, default_kind), expected)


class TestEligibilityFeesAndRanking(unittest.TestCase):
    def test_platform_lists_all_is_not_explicitly_eligible(self):
        item = scout.Opportunity(
            title="Python Backend Hackathon 2027",
            org="OrgX",
            url="https://unstop.com/hackathons/python-backend",
            source="Unstop",
            source_type="platform",
            kind="Hackathon",
            location="Online",
            work_mode="Online",
            eligibility="Platform lists: All",
            description="Coding hackathon.",
        )
        result = scout.screen(item, make_profile(), make_now())
        self.assertIsNotNone(result)
        self.assertEqual(result.eligibility_confidence, "partially_confirmed")
        self.assertIn("not proof of Indian 1st/2nd-year eligibility", result.eligibility)

    def test_early_year_mention_gets_bonus_case_insensitive_fix(self):
        early = scout.Opportunity(
            title="Software Engineer Intern",
            org="OrgE",
            url="https://example.com/early",
            source="OrgE",
            source_type="company",
            location="Bengaluru, India",
            description="Open to first- and second-year undergraduate students.",
        )
        plain = scout.Opportunity(
            title="Software Engineer Intern",
            org="OrgP",
            url="https://example.com/plain",
            source="OrgP",
            source_type="company",
            location="Bengaluru, India",
            description="Build scalable Python services.",
        )
        s_early = scout.screen(early, make_profile(), make_now())
        s_plain = scout.screen(plain, make_profile(), make_now())
        self.assertEqual(s_early.eligibility_confidence, "explicitly_eligible")
        self.assertGreater(s_early.score, s_plain.score)
        self.assertIn("mentions your year or batch", s_early.reasons)

    def test_unstop_ispaid_false_stays_unconfirmed(self):
        fake_resp = {
            "data": {
                "data": [{
                    "title": "AI Coding Challenge",
                    "seo_url": "https://unstop.com/hackathons/ai-coding",
                    "organisation": {"name": "TestOrg"},
                    "isPaid": False,
                    "region": "online",
                    "filters": [{"type": "eligible", "name": "Engineering Students"}],
                    "details": "Coding contest for students.",
                    "regnRequirements": {"end_regn_dt": "2027-01-10T23:59:00+05:30"},
                }]
            }
        }
        with mock.patch.object(scout, "fetch_json", return_value=fake_resp):
            items, total = scout.unstop("competitions")
        self.assertEqual(total, 1)
        self.assertEqual(items[0].fee, "Fee status not confirmed")
        self.assertEqual(items[0].kind, "Coding test")

    def test_devpost_generic_ai_tag_does_not_inflate_score(self):
        fake_resp = {
            "hackathons": [
                {
                    "title": "Community Buildathon",
                    "organization_name": "Builders",
                    "url": "https://community-build.devpost.com/",
                    "displayed_location": {"location": "Online"},
                    "themes": [{"name": "AI"}, {"name": "Machine Learning"}],
                    "prize_amount": "$100,000",
                    "submission_period_dates": "Dec 20, 2026 - Jan 15, 2027",
                }
            ]
        }
        with mock.patch.object(scout, "fetch_json", return_value=fake_resp):
            items, total = scout.devpost()
        self.assertEqual(total, 2)  # called for page 1 and page 2
        item = items[0]
        self.assertEqual(item.description, "")
        self.assertIn("AI", item.tags)
        # Generic AI tag & $100k prize pool must NOT push an otherwise generic buildathon past MIN_SCORE.
        self.assertIsNone(scout.screen(item, make_profile(), make_now()))
        # With an explicit AI title, it passes cleanly.
        ai_titled = scout.Opportunity(
            title="AI Agent Buildathon",
            org="Builders",
            url="https://ai-agent-build.devpost.com/",
            source="Devpost",
            source_type="platform",
            kind="Hackathon",
            location="Online",
            work_mode="Online",
            description="",
            tags="AI, Machine Learning",
            compensation="Prize pool $100,000 (not a stipend)",
            deadline="2027-01-15",
        )
        screened = scout.screen(ai_titled, make_profile(), make_now())
        self.assertIsNotNone(screened)
        self.assertNotIn("stipend stated", screened.reasons)
        self.assertIn("AI/ML or data focus", screened.reasons)

    def test_unknown_stipend_stays_not_stated(self):
        item = scout.Opportunity(
            title="ML Intern", org="CoX", url="https://example.com/ml",
            source="CoX", source_type="company", location="Hyderabad, India",
            description="Machine learning internship.",
        )
        result = scout.screen(item, make_profile(), make_now())
        self.assertEqual(result.compensation, "Not stated")

    def test_google_news_lead_stays_unverified(self):
        rss = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel>
          <item>
            <title>AICTE AI Internship applications open for students</title>
            <link>https://news.google.com/rss/articles/ABC123?oc=5</link>
            <pubDate>Sat, 26 Dec 2026 02:00:00 GMT</pubDate>
            <description>Report about internship applications.</description>
          </item>
        </channel></rss>"""
        with mock.patch.object(scout, "fetch", return_value=rss):
            items, _ = scout.news_leads(make_now().date())
        self.assertTrue(items)
        self.assertEqual(items[0].source_type, "lead")
        self.assertIn("needs verification", items[0].status.lower())


class TestDeadlinesAndDedup(unittest.TestCase):
    def test_expired_rejected_and_urgent_flagged(self):
        now = make_now()
        expired = scout.Opportunity(
            title="SWE Intern", org="A", url="https://example.com/exp",
            source="A", source_type="company", location="India",
            deadline=(now.date() - timedelta(days=1)).isoformat(),
            deadline_at=(now - timedelta(hours=2)).isoformat(),
        )
        urgent = scout.Opportunity(
            title="SWE Intern", org="B", url="https://example.com/urg",
            source="B", source_type="company", location="India",
            deadline=(now.date() + timedelta(days=1)).isoformat(),
            deadline_at=(now + timedelta(hours=20)).isoformat(),
        )
        later = scout.Opportunity(
            title="SWE Intern", org="C", url="https://example.com/later",
            source="C", source_type="company", location="India",
            deadline=(now.date() + timedelta(days=10)).isoformat(),
            deadline_at=(now + timedelta(days=10)).isoformat(),
        )
        self.assertIsNone(scout.screen(expired, make_profile(), now))
        s_urgent = scout.screen(urgent, make_profile(), now)
        s_later = scout.screen(later, make_profile(), now)
        self.assertTrue(s_urgent.urgent)
        self.assertFalse(s_later.urgent)
        self.assertIn("URGENT (≤48h)", scout.opportunity_block(1, s_urgent))

    def test_deduplicate_canonical_url_and_keeps_stronger(self):
        a = scout.Opportunity(
            title="ML Intern", org="Org", url="https://example.com/job/1?utm_source=x&ref=y",
            source="Org", source_type="company", location="India", score=60,
            eligibility_confidence="partially_confirmed",
        )
        b = scout.Opportunity(
            title="ML Intern", org="Org", url="https://example.com/job/1?gh_src=abc",
            source="Org", source_type="company", location="India", score=75,
            eligibility_confidence="explicitly_eligible",
        )
        self.assertEqual(a.key, b.key)
        deduped = scout.deduplicate([a, b])
        self.assertEqual(len(deduped), 1)
        self.assertEqual(deduped[0].score, 75)


class TestRobotsAndSecurity(unittest.TestCase):
    def test_robots_429_does_not_retry_aggressively(self):
        scout._robots_cache.clear()
        err = urllib.error.HTTPError(
            "https://nvidia.wd5.myworkdayjobs.com/robots.txt", 429, "Too Many Requests", {}, None
        )
        with mock.patch.object(scout.urllib.request, "urlopen", side_effect=err) as mock_open:
            with self.assertRaises(scout.Blocked):
                scout.check_robots("https://nvidia.wd5.myworkdayjobs.com/wday/cxs/nvidia/site/jobs")
            self.assertEqual(mock_open.call_count, 1)

    def test_log_redacts_telegram_token(self):
        buf = io.StringIO()
        with mock.patch.dict("os.environ", {"TELEGRAM_BOT_TOKEN": "SECRET123TOKEN"}):
            with mock.patch("sys.stdout", buf):
                scout.log("Error calling bot SECRET123TOKEN failed")
        self.assertNotIn("SECRET123TOKEN", buf.getvalue())
        self.assertIn("***", buf.getvalue())

    def test_telegram_html_escaping_and_chunking(self):
        item = scout.Opportunity(
            title="<AI> & ML Intern", org="O&G", url="https://example.com/a?x=1&y=2",
            source="O&G", source_type="company", location="Hyderabad, India",
            work_mode="On-site", eligibility_confidence="explicitly_eligible",
        )
        block_text = scout.opportunity_block(1, item)
        self.assertIn("&lt;AI&gt; &amp; ML Intern", block_text)
        blocks = [scout.Block("x" * 2000), scout.Block("y" * 2000)]
        packed = scout.pack(blocks, limit=3800)
        self.assertEqual(len(packed), 2)


class TestMaterialUpdatesStateAndWorkflow(unittest.TestCase):
    def test_material_updates_deadline_change_and_closure(self):
        state = scout.empty_state()
        today = make_now().date()
        state["items"]["https://example.com/j1"] = {
            "title": "AI Intern", "org": "Acme", "url": "https://example.com/j1",
            "source": "Acme", "deadline": "2027-01-05", "closed": False, "legacy": False,
        }
        state["items"]["https://example.com/j2"] = {
            "title": "SWE Intern", "org": "Acme", "url": "https://example.com/j2",
            "source": "Acme", "deadline": "2027-01-10", "closed": False, "legacy": False,
        }
        monitor = scout.Monitor()
        monitor.complete_boards.add("Acme")
        live = scout.Opportunity(
            title="AI Intern", org="Acme", url="https://example.com/j1",
            source="Acme", source_type="company", deadline="2027-01-12",
            deadline_at="2027-01-12T23:59:00+05:30",
        )
        updates = scout.refresh_tracked(state, [live], monitor, today)
        changes = {u["change"] for u in updates}
        self.assertIn("deadline_changed", changes)
        self.assertIn("closed", changes)

    def test_state_migration_preserves_legacy_list(self):
        migrated = scout.migrate_state(["hash1", "https://example.com/old"])
        self.assertEqual(migrated["version"], 2)
        self.assertIn("hash1", migrated["legacy_seen"])
        self.assertIn("https://example.com/old", migrated["legacy_seen"])

    def test_status_report_and_mode_cli(self):
        state = scout.empty_state()
        state["runs"] = {"first_run": "2026-12-26", "last_daily": "2026-12-26"}
        state["health"] = {"Devpost": {"fails": 0, "detail": "20 listings"}}
        report = scout.status_report(state, make_now())
        self.assertIn("AI Opportunity Scout — Status", report)
        self.assertIn("1/1 ok", report)

    def test_workflow_has_both_ist_schedules_and_concurrency(self):
        wf = (ROOT / ".github" / "workflows" / "scout.yml").read_text(encoding="utf-8")
        self.assertIn("pull_request:", wf)
        self.assertIn("github.event_name != 'pull_request'", wf)
        self.assertIn('cron: "35 2 * * *"', wf)
        self.assertIn('cron: "35 3 * * *"', wf)
        self.assertIn("concurrency:", wf)
        self.assertIn("SCOUT_TRIGGER", wf)
        self.assertIn("python -m unittest discover -s tests -v", wf)
        self.assertNotIn("git pull --rebase --autostash origin main || true", wf)
        self.assertNotIn("|| true\n", wf.split("git pull", 1)[1].split("\n", 1)[0] + "\n")
        test_job = wf.split("  test:", 1)[1].split("  scout:", 1)[0]
        self.assertNotIn("TELEGRAM_BOT_TOKEN", test_job)
        self.assertNotIn("TELEGRAM_CHAT_ID", test_job)


class TestFinalCorrectionPass(unittest.TestCase):
    def test_undisclosed_remote_goes_to_verification_section_below_india_eligible(self):
        undisclosed = scout.Opportunity(
            title="AI/ML Engineer Internship",
            org="InLighnX Global Pvt. Ltd.",
            url="https://unstop.com/internships/aiml-undisclosed",
            source="Unstop",
            source_type="platform",
            location="",
            work_mode="Remote",
            description="Work with Python and machine learning models.",
        )
        india = scout.Opportunity(
            title="Software Engineer Intern",
            org="IndiaCorp",
            url="https://example.com/india-swe",
            source="IndiaCorp",
            source_type="company",
            location="Hyderabad, India",
            work_mode="On-site",
            description="Python backend internship for B.Tech 2029 batch.",
        )
        s_und = scout.screen(undisclosed, make_profile(), make_now())
        s_ind = scout.screen(india, make_profile(), make_now())
        self.assertIsNotNone(s_und)
        self.assertIsNotNone(s_ind)
        self.assertTrue(s_und.needs_verification)
        self.assertFalse(s_ind.needs_verification)
        chosen, _ = scout.select([s_und, s_ind], scout.empty_state(), limit=5)
        self.assertEqual(chosen[0].url, s_ind.url)
        blocks = scout.daily_blocks(chosen, [], [], [], scout.Monitor(), scout.empty_state(), make_now())
        rendered = "\n".join(b.text for b in blocks)
        self.assertIn("Eligibility needs verification", rendered)
        self.assertLess(rendered.index("Software Engineer Intern"), rendered.index("Eligibility needs verification"))

    def test_age_restricted_teens_in_ai_flagged_for_verification(self):
        teens = scout.Opportunity(
            title="Teens in AI Global Challenge 2027",
            org="Teens in AI",
            url="https://teens-in-ai.devpost.com/",
            source="Devpost",
            source_type="platform",
            kind="Hackathon",
            location="Online",
            work_mode="Online",
            description="AI challenge for young innovators.",
            deadline="2027-02-15",
        )
        result = scout.screen(teens, make_profile(), make_now())
        self.assertIsNotNone(result)
        self.assertTrue(result.needs_verification)
        self.assertEqual(result.eligibility_confidence, "unknown")
        self.assertIn("age restriction", result.eligibility.lower())

    def test_cinesynth_creative_event_demoted_vs_unusual_technical_event(self):
        cinesynth = scout.Opportunity(
            title="CineSynth (AI Wizarding Film Challenge)",
            org="BVDU",
            url="https://unstop.com/hackathons/cinesynth-test",
            source="Unstop",
            source_type="platform",
            kind="Competition",
            location="Navi Mumbai Maharashtra",
            work_mode="On-site",
            eligibility="Platform lists: Engineering Students",
            description="Create a magical short film and poster using video editing storytelling.",
            deadline="2027-01-09",
        )
        unusual_tech = scout.Opportunity(
            title="Project Phoenix: Midnight Quest",
            org="TechClub",
            url="https://unstop.com/hackathons/phoenix-test",
            source="Unstop",
            source_type="platform",
            kind="Hackathon",
            location="Online",
            work_mode="Online",
            eligibility="Platform lists: Engineering Students",
            description="Build and deploy a Python backend API with a machine learning model and RAG pipeline on GitHub.",
            deadline="2027-01-09",
        )
        s_cine = scout.screen(cinesynth, make_profile(), make_now())
        s_tech = scout.screen(unusual_tech, make_profile(), make_now())
        self.assertIsNone(s_cine, "Creative-only film challenge without technical requirements should score below threshold.")
        self.assertIsNotNone(s_tech, "Unusually-titled event with real ML/backend build requirements must still pass.")
        self.assertIn("AI/ML engineering requirements in description", s_tech.reasons)


class TestEligibilityAndFeeFalsePositives(unittest.TestCase):
    def _screen(self, description: str, now: datetime | None = None, grad_year: int = 2029):
        item = scout.Opportunity(
            title="Software Engineering Intern",
            org="TestCo",
            url="https://example.com/jobs/swe-intern",
            source="TestCo",
            source_type="company",
            location="Bengaluru",
            description=description,
        )
        return scout.screen(item, make_profile(grad_year=grad_year), now or make_now())

    def _assert_reject(self, description: str):
        self.assertIsNone(self._screen(description), f"Expected REJECT for: {description!r}")

    def _assert_show(self, description: str):
        result = self._screen(description)
        self.assertIsNotNone(result, f"Expected SHOW (not None) for: {description!r}")
        self.assertFalse(result.needs_verification, f"Expected needs_verification=False for: {description!r}")

    def _assert_check(self, description: str, expected_snippet: str):
        result = self._screen(description)
        self.assertIsNotNone(result, f"Expected CHECK (not None) for: {description!r}")
        self.assertTrue(result.needs_verification, f"Expected needs_verification=True for: {description!r}")
        self.assertEqual(result.eligibility_confidence, "unknown", f"Expected unknown confidence for: {description!r}")
        self.assertIn(expected_snippet, result.eligibility, f"Expected source sentence in eligibility for: {description!r}")

    def _assert_not_reject(self, description: str):
        self.assertIsNotNone(self._screen(description), f"Expected NOT REJECT for: {description!r}")

    # Study year calculation
    def test_study_year_calculation(self):
        self.assertEqual(scout.current_study_year(2029, datetime(2026, 12, 26, tzinfo=scout.IST).date()), 2)
        self.assertEqual(scout.current_study_year(2029, datetime(2027, 7, 1, tzinfo=scout.IST).date()), 3)

    # FEES
    def test_f1_reject_not_refundable_registration_fee(self):
        self._assert_reject("The registration fee of Rs 499 is not refundable.")

    def test_f2_reject_no_app_fee_but_security_deposit(self):
        self._assert_reject("No application fee, but a security deposit of Rs 2000 is required.")

    def test_f3_reject_training_fee_with_unrelated_negation(self):
        self._assert_reject("A training fee applies. No prior experience needed.")

    def test_f4_show_no_registration_fee(self):
        self._assert_show("There is no registration fee.")

    def test_f5_show_never_charge_application_fee(self):
        self._assert_show("We never charge any application fee.")

    def test_f6_show_registration_fee_nil(self):
        self._assert_show("Registration fee: Nil.")

    def test_f7_show_registration_fee_not_required(self):
        self._assert_show("A registration fee is not required.")

    def test_f8_show_no_application_or_registration_fee(self):
        self._assert_show("There is no application or registration fee.")

    def test_f9_show_markdown_bold_registration_fee_free(self):
        self._assert_show("- **Registration Fee:** Free")

    # YEAR OF STUDY
    def test_y1_reject_only_3rd_year(self):
        self._assert_check("Only 3rd year students can apply.", "Only 3rd year students can apply")

    def test_y2_check_open_to_prefinal_year(self):
        self._assert_check("Open to pre-final year students.", "Open to pre-final year students")

    def test_y3_show_open_to_2nd_and_3rd_year(self):
        self._assert_show("Open to 2nd and 3rd year students.")

    def test_y4_show_program_in_3rd_year(self):
        self._assert_show("Our open source program is in its 3rd year.")

    def test_y5_show_1st_to_5th_year_exclusively(self):
        self._assert_show("*Open exclusively to students of SRM IST SEAD (1st to 5th Year).*")

    # DEGREE
    def test_d1_reject_masters_or_phd(self):
        self._assert_check(
            "Must be enrolled in a Master's or PhD programme.",
            "Must be enrolled in a Master's or PhD programme",
        )

    def test_d2_show_bachelors_or_masters(self):
        self._assert_show("Open to students pursuing a Bachelor's or Master's degree.")

    def test_d3_show_masters_preferred_not_required(self):
        self._assert_show("A Master's degree is preferred but not required.")

    # BATCH
    def test_b1_reject_27_batch(self):
        self._assert_reject("Only for students from the '27 batch.")

    def test_b2_show_29_batch(self):
        self._assert_show("Open to the '29 batch.")

    # EXPERIENCE
    def test_e1_reject_requires_2_plus_years(self):
        self._assert_check(
            "Requires 2+ years of professional experience.",
            "Requires 2+ years of professional experience",
        )

    def test_e2_show_team_brings_20_plus_years(self):
        self._assert_show("Our team brings 20+ years of experience to mentor you.")

    def test_e3_show_2_plus_years_preferred(self):
        self._assert_show("2+ years of experience is preferred, not required.")

    def test_e4_show_requires_0_to_1_years(self):
        self._assert_show("Requires 0-1 years of experience.")

    # TASK 1b: Core rule (REJECT / CHECK / SHOW)
    def test_1b_show_we_do_not_charge_reg_fee(self):
        self._assert_show("We do not charge a registration fee.")

    def test_1b_show_reg_fee_rupee_zero(self):
        self._assert_show("Registration fee: ₹0")

    def test_1b_check_reg_fee_conditional_women(self):
        self._assert_check(
            "Registration fee: free for women, Rs 500 for others.",
            "Registration fee: free for women, Rs 500 for others",
        )

    def test_1b_check_reg_fee_waived_members_only(self):
        self._assert_check(
            "The registration fee is waived for members only; others pay Rs 300.",
            "The registration fee is waived for members only",
        )

    def test_1b_reject_reg_fee_non_refundable(self):
        self._assert_reject("Registration fee: Rs 500 (non-refundable).")

    def test_1b_show_no_application_or_reg_fee(self):
        self._assert_show("No application or registration fee.")

    def test_1b_show_master_new_tools_quickly(self):
        self._assert_show("Applicants must be willing to master new tools quickly.")

    def test_1b_show_work_with_mba_and_product_teams(self):
        self._assert_show("We are seeking interns to work with our MBA and product teams.")

    def test_1b_reject_phd_students_only(self):
        self._assert_check("PhD students only.", "PhD students only")

    def test_1b_show_final_round_later_this_year(self):
        self._assert_show("Only shortlisted candidates move to the final round later this year.")

    def test_1b_reject_only_prefinal_year(self):
        self._assert_reject("Eligibility: only pre-final year.")

    def test_1b_check_eligibility_3rd_year_students(self):
        self._assert_check("Eligibility: 3rd year students.", "Eligibility: 3rd year students")

    def test_1b_reject_2027_batch_prior_internship_preferred(self):
        self._assert_check(
            "Open only to the 2027 batch, prior internship preferred.",
            "Open only to the 2027 batch, prior internship preferred",
        )

    def test_1b_reject_minimum_2_years_experience(self):
        self._assert_check("Minimum 2 years experience required.", "Minimum 2 years experience required")

    def test_1b_reject_2_plus_years_experience_in_python(self):
        self._assert_check(
            "2+ years experience in Python is required.",
            "2+ years experience in Python is required",
        )

    def test_1b_reject_requires_3_years_aws_plus(self):
        self._assert_check(
            "Requires 3 years of experience, AWS is a plus.",
            "Requires 3 years of experience, AWS is a plus",
        )

    def test_1b_show_do_not_need_2_years_experience(self):
        self._assert_show("You do not need 2 years of experience to apply.")

    def test_1b_show_requires_no_experience_founders_10_years(self):
        self._assert_show("This role requires no experience; our founders have 10 years of experience.")

    def test_1b_reject_only_first_year_students(self):
        self._assert_check("Only first-year students may apply.", "Only first-year students may apply")

    def test_1b_reject_exclusively_final_year_students(self):
        self._assert_check(
            "This is exclusively for final year students.",
            "This is exclusively for final year students",
        )

    def test_1b_show_hackathon_india_2027_recent_graduates(self):
        self._assert_show(
            "Hackathon India 2027 is an online, free-to-enter hackathon for "
            "students, recent graduates and developers across India."
        )

    def test_1b_show_innovation_cohort_year_not_batch(self):
        self._assert_show("2026 | National Innovation Cohort for students and builders.")

    # TASK 1c: Year tied directly to graduates / grads / passouts
    def test_1c_reject_only_2027_graduates(self):
        self._assert_reject("Only 2027 graduates can apply.")

    def test_1c_reject_hiring_2027_graduates(self):
        self._assert_reject("Hiring 2027 graduates.")

    def test_1c_reject_open_to_2027_passouts(self):
        self._assert_reject("Open to 2027 passouts.")

    def test_1c_reject_eligibility_2027_pass_out_students(self):
        self._assert_reject("Eligibility: 2027 pass out students.")

    def test_1c_show_open_to_2029_graduates(self):
        self._assert_show("Open to 2029 graduates.")

    # TASK 1d: New policy (comma lists, free for all, CHECK instead of REJECT on new detectors)
    def test_1d_show_2nd_comma_3rd_year_only(self):
        self._assert_show("For 2nd, 3rd year students only.")

    def test_1d_show_only_2nd_3rd_and_4th_year(self):
        self._assert_show("Only 2nd, 3rd and 4th year students can apply.")

    def test_1d_show_open_to_2nd_3rd_and_4th_year(self):
        self._assert_show("Open to 2nd, 3rd and 4th year students.")

    def test_1d_show_graduating_2028_2029_or_2030(self):
        self._assert_show("Graduating in 2028, 2029 or 2030.")

    def test_1d_show_batch_2027_2028_and_2029(self):
        self._assert_show("Batch: 2027, 2028 and 2029.")

    def test_1d_show_open_to_2029_2030_graduates(self):
        self._assert_show("Open to 2029, 2030 graduates.")

    def test_1d_show_free_for_all_students(self):
        self._assert_show("Registration fee: free for all students.")

    def test_1d_not_reject_pursuing_projects_with_phd_researchers(self):
        self._assert_not_reject("You will be pursuing projects with our PhD researchers.")

    def test_1d_not_reject_first_year_students_can_apply_only_online(self):
        self._assert_not_reject("This is the first year students can apply only online.")

    def test_1d_check_experience_required_3_plus_years(self):
        self._assert_check("Experience required: 3+ years.", "Experience required: 3+ years")

    def test_1d_check_master_of_technology_students_only(self):
        self._assert_check("Master of Technology students only.", "Master of Technology students only")

    def test_1d_check_only_4th_year_students_may_apply(self):
        self._assert_check("Only 4th year students may apply.", "Only 4th year students may apply")

    def test_1d_reject_only_2027_and_2028_graduates(self):
        self._assert_reject("Only 2027 and 2028 graduates.")

    # TASK 1e: Negated fee fallback -> CHECK; whole-sentence batch years
    def test_1e_show_hiring_2027_graduates_and_graduating_2029(self):
        self._assert_show("Hiring 2027 graduates and students graduating in 2029.")

    def test_1e_check_registration_fee_no(self):
        self._assert_check("Registration fee: No.", "Registration fee: No")

    def test_1e_check_students_dont_have_to_pay_reg_fee(self):
        self._assert_check(
            "Students don't have to pay any registration fee.",
            "Students don't have to pay any registration fee",
        )

    def test_1e_check_not_required_to_pay_reg_fee(self):
        self._assert_check(
            "You are not required to pay a registration fee.",
            "You are not required to pay a registration fee",
        )

    def test_1e_check_no_participant_will_be_charged_reg_fee(self):
        self._assert_check(
            "No participant will be charged a registration fee.",
            "No participant will be charged a registration fee",
        )


if __name__ == "__main__":
    unittest.main()
