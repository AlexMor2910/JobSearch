"""Regression coverage for bounded searches and accounting."""
import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import Mock, patch

from test_career_sitemaps import WD_HOST, WD_JOB, WD_SITEMAP, response, sitemap, WD_HTML

from src.config import retrieval_settings
from src.extractors.career_sitemap import fetch_career_sitemap
from src.pipeline import run
from src.transform import inactive_reason


class SearchReadinessTests(unittest.TestCase):
    def test_normal_budget_ignores_validation_detail_limit(self):
        company = {"provider_config": {"detail_limit": 6}}
        self.assertEqual(retrieval_settings({}, company, "intel")["max_detail_pages"], 6)
        config = {"mode": "normal", "retrieval": {"max_requests": 18},
                  "employer_retrieval": {"intel": {"max_detail_pages": 15}}}
        self.assertEqual(retrieval_settings(config, company, "intel")["max_detail_pages"], 15)
        self.assertEqual(retrieval_settings(config, company, "other")["max_detail_pages"], 40)

    @patch("src.extractors.career_sitemap.time.sleep")
    def test_url_priority_and_request_budget_are_independent_of_exports(self, _):
        opaque = WD_JOB.replace("Operations-Intern", "A12")
        probable = WD_JOB.replace("Operations-Intern", "Atenci%C3%B3n-a-clientes")
        searches = [{"search_term": "ATENCION", "results_per_source": 1}, {"search_term": "Atención"}]
        company = {"provider_config": {"host": WD_HOST, "board": "External"}}
        for prioritize, expected in ((True, probable), (False, opaque)):
            with self.subTest(prioritize=prioritize):
                session = Mock()
                session.get.side_effect = [response(f"Sitemap: {WD_SITEMAP}\nUser-agent: *\nAllow: /External/"),
                                           response(sitemap(opaque, probable, probable, WD_JOB)),
                                           response(WD_HTML), response(WD_HTML)]
                budget = {"max_discovered_urls": 2, "max_detail_pages": 5, "max_requests": 3,
                          "prioritize_urls": prioritize}
                payload, _ = fetch_career_sitemap(company, session, searches, budget)
                self.assertEqual(payload["jobs"][0]["job_url"], expected)
                self.assertEqual(session.get.call_count, 3)
                self.assertEqual(payload["coverage"]["limits_reached"], ["max_discovered_urls", "max_requests"])
                self.assertEqual(payload["coverage"]["attempted_details"], 1)
                self.assertEqual(payload["coverage"]["advertised_urls"], 4)

    def test_publisher_dates_and_ambiguous_values(self):
        now = datetime(2026, 12, 12, 12, tzinfo=UTC)
        self.assertIsNotNone(inactive_reason({"validThrough": "2026-12-11"}, now))
        self.assertIsNotNone(inactive_reason({"job_posting": {"validThrough": "2026-12-12T11:59:00Z"}}, now))
        self.assertIsNone(inactive_reason({"validThrough": "2026-12-12"}, now))
        self.assertIsNone(inactive_reason({"validThrough": "soon"}, now))

    @patch("src.pipeline.fetch_company")
    def test_run_accounting_caps_and_search_provenance(self, fetch):
        def row(number, title):
            return {"id": number, "title": title, "absolute_url": f"https://boards.greenhouse.io/demo/jobs/{number}"}

        fetch.return_value = ({"jobs": [row(1, "Nurse"), row(2, "Nurse"), row(3, "Cook"),
                                       {**row(4, "Nurse"), "validThrough": "2000-01-01"},
                                       {"title": "Nurse"}]}, 200)
        companies = {"source": {"enabled": True, "name": "Example", "group": "testing", "provider": "greenhouse"}}
        config = {"mode": "normal", "searches": [{"search_id": "one", "search_term": "Nurse", "max_results": 1},
                  {"search_id": "two", "search_term": "Nurse", "max_results": 1},
                  {"search_id": "off", "enabled": False}]}
        with tempfile.TemporaryDirectory() as output:
            stats = run(config, companies, output)
            jobs = json.loads((Path(output) / "jobs.json").read_text(encoding="utf-8"))
        self.assertEqual(stats["active_searches"], 2)
        self.assertEqual(stats["retrieval_totals"]["structured_records"], 5)
        self.assertEqual(stats["retrieval_totals"]["inactive"], 1)
        self.assertEqual(stats["attempts"][0]["filter_counts"]["excluded_by_all_filters"], 1)
        self.assertEqual(stats["attempts"][0]["filter_counts"]["matched_any_search"], 2)
        self.assertEqual(stats["duplicates_removed"], 2)
        self.assertEqual(stats["no_vacancy_url"], 1)
        self.assertEqual(stats["excluded_by_search_export_caps"], 1)
        self.assertEqual(stats["unique_postings_exported"], 1)
        self.assertEqual(jobs[0]["matched_searches"], ["one", "two"])
        self.assertEqual(jobs[0]["job_url"], row(1, "Nurse")["absolute_url"])
        fetch.assert_called_once()
