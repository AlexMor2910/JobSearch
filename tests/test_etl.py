"""Offline tests for configuration, adapters, transformation, and the CLI pipeline."""
import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import requests

from src.config import read_object, validate
from src.deduplicate import deduplicate
from src.export import export_json
from src.extractors.company import fetch_company
from src.extractors.jobspy_extractor import fetch_board
from src.link_validation import verify_links
from src.pipeline import run
from src.transform import date_posted, match, normalize, plain_text

NOW = datetime(2026, 12, 10, 18, tzinfo=UTC)
ASHBY_URL = "https://jobs.ashbyhq.com/example/12345678-1234-1234-1234-123456789abc"
GREENHOUSE_URL = "https://job-boards.greenhouse.io/example/jobs/73"
ASHBY = {"title": "Software Engineer", "jobUrl": ASHBY_URL, "applyUrl": ASHBY_URL + "/application",
         "location": "Ciudad de México", "address": {"postalAddress": {"addressCountry": "MX"}},
         "descriptionHtml": "<h2>Requirements</h2><ul><li>Python</li><li>SQL</li></ul>",
         "employmentType": "FullTime", "workplaceType": "Hybrid", "publishedAt": "2026-12-10T10:00:00-06:00"}
GREENHOUSE = {"id": 73, "title": "Software Engineer", "absolute_url": GREENHOUSE_URL,
              "updated_at": "2026-12-10T10:00:00Z", "content": "&lt;p&gt;Work with SQL.&lt;/p&gt;"}
ROOT = Path(__file__).resolve().parents[1]


class ConfigTests(unittest.TestCase):
    def test_catalog_and_search_defaults(self):
        config, companies = validate(read_object(ROOT / "config/search_config.json"),
                                     read_object(ROOT / "config/companies.json"))
        self.assertEqual(len(companies), 15)
        self.assertGreater(len(config["searches"]), 1)

    def test_rejects_invalid_settings(self):
        catalog = read_object(ROOT / "config/companies.json")
        for config in [
            {"searches": [{"search_id": "a"}, {"search_id": "a"}]},
            {"searches": [{"search_id": "a", "hours_old": True}]},
            {"searches": [{"search_id": "a", "enabled_companies": ["unknown"]}]},
            {"searches": [{"search_id": "a"}], "job_boards": {"google": True}},
        ]:
            with self.subTest(config=config), self.assertRaises(ValueError):
                validate(config, catalog)


class TransformTests(unittest.TestCase):
    def test_ashby(self):
        job, error = normalize(ASHBY, "example", "ashby", NOW.isoformat(), "Example")
        self.assertIsNone(error)
        self.assertEqual(job.description, "Requirements\n• Python\n• SQL")
        self.assertEqual(job.employment_type, "full_time")
        self.assertEqual(job.work_modality, "hybrid")
        self.assertEqual(job.date_posted, "2026-12-10T16:00:00+00:00")
        self.assertEqual(match(job, {"country": "Mexico", "location": "Mexico City", "hours_old": 3}, NOW), (True, []))

    def test_greenhouse_does_not_use_update_date(self):
        job, _ = normalize(GREENHOUSE, "example", "greenhouse", NOW.isoformat(), "Example")
        self.assertIsNone(job.date_posted)
        self.assertIsNone(job.application_url)
        self.assertEqual(job.description, "Work with SQL.")
        self.assertEqual(match(job, {"hours_old": 2}, NOW), (False, ["posting_age"]))
        self.assertEqual(match(job, {"hours_old": 2, "unknown_filters": "include"}, NOW), (True, ["posting_age"]))

    def test_missing_fields_and_bad_url(self):
        job, _ = normalize({**GREENHOUSE, "content": None}, "example", "greenhouse", NOW.isoformat())
        self.assertEqual(job.description_status, "missing")
        self.assertIsNone(job.company)
        self.assertEqual(normalize({**GREENHOUSE, "absolute_url": "https://example.org/careers"},
                                   "example", "greenhouse", NOW.isoformat()), (None, "no_vacancy_url"))
        self.assertEqual(date_posted("2026-12-10"), "2026-12-10")
        self.assertIsNone(date_posted("yesterday"))
        self.assertEqual(plain_text("<p>Uno &amp; dos</p><script>drop</script><p>Tres</p>"), "Uno & dos\nTres")

    def test_missing_keyword_evidence(self):
        job, _ = normalize({"id": "li-77", "title": "Engineer", "job_url": "https://www.linkedin.com/jobs/view/77"},
                           "linkedin", "jobspy", NOW.isoformat())
        self.assertEqual(match(job, {"exclude_keywords": ["contract"]}, NOW), (False, ["exclude_keywords"]))


class DedupTests(unittest.TestCase):
    def test_cross_source_and_search_provenance(self):
        company, _ = normalize(ASHBY, "example", "ashby", NOW.isoformat(), "Example")
        board, _ = normalize({"id": "li-77", "title": company.title, "company": company.company,
                              "job_url": "https://www.linkedin.com/jobs/view/77?trk=x",
                              "job_url_direct": company.application_url}, "linkedin", "jobspy", NOW.isoformat())
        company.matched_searches = ["s1"]
        board.matched_searches = ["s2"]
        [merged] = deduplicate([board, company])
        self.assertEqual(merged.matched_searches, ["s1", "s2"])
        self.assertEqual(merged.application_url, ASHBY_URL + "/application")
        self.assertEqual(merged.additional_sources[0]["source_job_id"], "li-77")
        self.assertIn("?trk=x", merged.additional_sources[0]["job_url"])

    def test_same_title_different_id(self):
        first, _ = normalize(GREENHOUSE, "example", "greenhouse", NOW.isoformat(), "Example")
        second, _ = normalize({**GREENHOUSE, "id": 74, "absolute_url": GREENHOUSE_URL[:-1] + "4"},
                              "example", "greenhouse", NOW.isoformat(), "Example")
        self.assertEqual(len(deduplicate([first, second])), 2)


class AdapterTests(unittest.TestCase):
    def test_company_http_response_and_retry(self):
        session = Mock()
        response = Mock(status_code=200)
        response.json.return_value = {"jobs": [GREENHOUSE]}
        session.get.side_effect = [requests.Timeout("synthetic timeout"), response]
        with patch("src.extractors.company.time.sleep") as sleep:
            payload, status = fetch_company({"provider": "greenhouse", "provider_config": {"board": "example"}}, session)
        self.assertEqual((payload, status), ({"jobs": [GREENHOUSE]}, 200))
        self.assertEqual(session.get.call_args.kwargs["params"], {"content": "true"})
        sleep.assert_called_once_with(1)

    def test_jobspy_calls_one_selected_board(self):
        dataframe = Mock(empty=True)
        dataframe.to_json.return_value = "[]"
        for board in ("linkedin", "indeed", "glassdoor"):
            with self.subTest(board=board), patch("jobspy.scrape_jobs", return_value=dataframe) as scrape:
                rows, warnings = fetch_board(board, {"country": "Mexico", "location": "Monterrey", "hours_old": 24}, False)
                self.assertEqual((rows, warnings), ([], []))
                options = scrape.call_args.kwargs
                self.assertEqual(options["site_name"], [board])
                self.assertEqual(options.get("country_indeed"), None if board == "linkedin" else "Mexico")
                self.assertEqual(options.get("hours_old"), None if board == "glassdoor" else 24)
                self.assertEqual(options["location"], "Monterrey, Mexico" if board == "linkedin" else "Monterrey")

    def test_link_access_restriction_is_not_expiration(self):
        job, _ = normalize(ASHBY, "example", "ashby", NOW.isoformat())
        session = MagicMock()
        response = session.head.return_value.__enter__.return_value
        response.status_code = 403
        self.assertEqual(verify_links([job], session, 2)[ASHBY_URL]["status"], "inaccessible")
        self.assertEqual(job.job_url_status, "inaccessible")
        self.assertEqual(job.application_url_status, "unverified")
        session.head.assert_called_once_with(ASHBY_URL, timeout=(5, 10), allow_redirects=False)


class PipelineTests(unittest.TestCase):
    def test_partial_failure_and_raw_export(self):
        config = {"searches": [{"search_id": "one"}, {"search_id": "two", "search_term": "Engineer"}],
                  "job_boards": {"linkedin": True}, "preserve_raw": True}
        companies = {"openai": {"enabled": True, "group": "technology", "provider": "ashby", "name": "OpenAI"},
                     "anthropic": {"enabled": True, "group": "technology", "provider": "greenhouse", "name": "Anthropic"}}
        with tempfile.TemporaryDirectory(dir=ROOT / "data" if (ROOT / "data").is_dir() else ROOT) as directory:
            with patch("src.pipeline.fetch_company", side_effect=[requests.Timeout("synthetic"), ({"jobs": [GREENHOUSE]}, 200)]) as fetch:
                stats = run(config, companies, directory)
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual(stats["sources_by_attempt_status"]["failed"], 1)
            self.assertEqual(stats["sources_by_attempt_status"]["skipped"], 1)
            self.assertEqual(stats["duplicates_removed"], 1)
            [job] = read_json(Path(directory) / "jobs.json")
            self.assertEqual(job["matched_searches"], ["one", "two"])
            self.assertEqual(len(read_json(Path(directory) / "raw.json")), 1)

    def test_unicode_and_atomic_replacement(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as directory:
            path = Path(directory) / "nested/jobs.json"
            export_json(path, {"city": "México"})
            with self.assertRaises(ValueError):
                export_json(path, {"bad": float("nan")})
            self.assertIn("México", path.read_text(encoding="utf-8"))


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))
