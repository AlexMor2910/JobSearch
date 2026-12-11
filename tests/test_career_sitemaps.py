"""Synthetic public sitemap, vacancy and crawl policy fixtures."""
import unittest
from unittest.mock import Mock, patch
from datetime import UTC, datetime

import requests

from src.extractors.career_sitemap import fetch_career_sitemap
from src.transform import match, normalize

WD_HOST = "demo.wd1.myworkdayjobs.com"
WD_SITEMAP = f"https://{WD_HOST}/External/siteMap.xml"
WD_JOB = f"https://{WD_HOST}/External/job/Mexico-Guadalajara/Operations-Intern_JR72"
SAP_HOST = "jobs.example.org"
SAP_JOB = f"https://{SAP_HOST}/job/CDMX-Maintenance-Technician/72/"
AT = "2026-12-10T18:00:00+00:00"
WD_HTML = b'''<script type="application/ld+json">
{"@type":"JobPosting","title":"Operations Intern","identifier":{"value":"JR72"},"employmentType":"FULL_TIME",
"jobLocation":{"address":{"addressLocality":"Guadalajara","addressCountry":"Mexico"}},"description":"<p>Inspect production equipment.</p>"}
</script>'''
SAP_HTML = b'''<span data-careersite-propertyid="title" itemprop="title">Maintenance Technician</span>
<span itemprop="jobLocation"><meta itemprop="addressCountry" content="MX"></span>
<meta itemprop="datePosted" content="Thu Dec 10 00:00:00 UTC 2026">
<span data-careersite-propertyid="description" itemprop="description"><p>Maintain equipment.</p></span>
<a href="/talentcommunity/apply/99/?locale=es_MX">Other posting</a>
<a href="/talentcommunity/apply/72/?locale=es_MX">Apply</a>'''


def response(content, status=200):
    result = requests.Response()
    result.status_code = status
    result._content = content if isinstance(content, bytes) else content.encode("utf-8")
    return result


def sitemap(*urls, sap=False):
    namespace = "http://www.google.com/schemas/sitemap/0.9" if sap else "http://www.sitemaps.org/schemas/sitemap/0.9"
    return '<urlset xmlns="' + namespace + '">' + "".join(f"<url><loc>{url}</loc></url>" for url in urls) + "</urlset>"


class CareerSitemapTests(unittest.TestCase):
    @patch("src.extractors.career_sitemap.time.sleep")
    def test_workday_advertised_urls_are_shared_across_searches(self, _):
        company = {"provider_config": {"host": WD_HOST, "board": "External", "detail_limit": 2}}
        session = Mock()
        session.get.side_effect = [response(f"Sitemap: {WD_SITEMAP}\nUser-agent: *\nAllow: /External/"),
                                   response(sitemap(WD_JOB, WD_JOB, "https://example.org/External/job/x_JR5")),
                                   response(WD_HTML)]
        payload, status = fetch_career_sitemap(company, session, [{"country": "Mexico"}, {"employment_type": "internship"}])
        self.assertEqual(status, 200)
        self.assertEqual(payload["coverage"]["advertised_urls"], 3)
        self.assertEqual(session.get.call_count, 3)
        job, error = normalize(payload["jobs"][0], "demo", "workday_sitemap", AT)
        self.assertIsNone(error)
        self.assertEqual(job.source_job_id, "JR72")
        self.assertEqual(job.job_url, WD_JOB)
        self.assertEqual(job.description, "Inspect production equipment.")
        self.assertIsNone(job.application_url)
        self.assertTrue(match(job, {"country": "Mexico", "employment_type": "internship"}, datetime.now(UTC))[0])

    @patch("src.extractors.career_sitemap.time.sleep")
    def test_sap_detail_parses_and_preserves_explicit_apply_link(self, _):
        company = {"provider_config": {"host": SAP_HOST}}
        session = Mock()
        session.get.side_effect = [
            response("User-agent: *\nDisallow: /talentcommunity/"),
            response(sitemap(SAP_JOB, sap=True)),
            response(SAP_HTML),
        ]
        payload, _ = fetch_career_sitemap(company, session, [{}])
        job, error = normalize(payload["jobs"][0], "demo", "successfactors_sitemap", AT)
        self.assertIsNone(error)
        self.assertEqual(job.application_url, f"https://{SAP_HOST}/talentcommunity/apply/72/?locale=es_MX")
        self.assertEqual(job.date_posted, "2026-12-10T00:00:00+00:00")
        self.assertEqual(job.location.country, "MX")
        self.assertEqual(session.get.call_count, 3)

    @patch("src.extractors.career_sitemap.time.sleep")
    def test_sap_rss_requires_no_detail_and_never_uses_expiry_as_post_date(self, _):
        company = {"provider_config": {"host": SAP_HOST}}
        session = Mock()
        rss = f'''<rss version="2.0" xmlns:g="http://base.google.com/ns/1.0"><channel><item>
          <title>Technician</title><description>&lt;p&gt;Maintain equipment.&lt;/p&gt;</description><guid>72</guid>
          <link>{SAP_JOB}</link><g:location>Guadalajara, JAL, MX, 44100</g:location>
          <g:expiration_date>2026-12-20</g:expiration_date></item></channel></rss>'''
        session.get.side_effect = [response("User-agent: *\nDisallow: /services/"), response(rss)]
        payload, _ = fetch_career_sitemap(company, session, [{}])
        self.assertEqual(session.get.call_count, 2)
        job, _ = normalize(payload["jobs"][0], "demo", "successfactors_sitemap", AT)
        self.assertEqual(job.location.country, "MX")
        self.assertEqual(job.description, "Maintain equipment.")
        self.assertIsNone(job.date_posted)
        self.assertIsNone(job.application_url)

    def test_workday_disallow_controls_advertised_sitemap(self):
        company = {"provider_config": {"host": WD_HOST, "board": "External"}}
        session = Mock()
        session.get.return_value = response(f"Sitemap: {WD_SITEMAP}\nUser-agent: *\nAllow: /External/\nDisallow: /External/siteMap.xml")
        with self.assertRaisesRegex(ValueError, "disallows"):
            fetch_career_sitemap(company, session, [{}])
        self.assertEqual(session.get.call_count, 1)

    @patch("src.extractors.career_sitemap.time.sleep")
    def test_http_restriction_stops_detail_crawl(self, _):
        company = {"provider_config": {"host": WD_HOST, "board": "External"}}
        session = Mock()
        session.get.side_effect = [response(f"Sitemap: {WD_SITEMAP}\nUser-agent: *\nAllow: /External/"),
                                   response(sitemap(WD_JOB, WD_JOB + "2")), response("", 429)]
        payload, _ = fetch_career_sitemap(company, session, [{}])
        self.assertEqual(payload["jobs"], [])
        self.assertEqual(payload["coverage"]["detail_errors"][0]["http_status"], 429)
        self.assertEqual(session.get.call_count, 3)

    @patch("src.extractors.career_sitemap.time.sleep")
    def test_sap_http_200_filled_notice_is_not_exported(self, _):
        company = {"provider_config": {"host": SAP_HOST}}
        session = Mock()
        session.get.side_effect = [response("User-agent: *\nDisallow: /services/"),
                                   response(sitemap(SAP_JOB, sap=True)),
                                   response("<div>Sorry, this position has been filled.</div>")]
        payload, _ = fetch_career_sitemap(company, session, [{}])
        self.assertFalse(payload["jobs"])
        self.assertFalse(payload["coverage"]["detail_errors"])
        issue = payload["coverage"]["inactive_details"][0]
        self.assertEqual(issue["http_status"], 200)
        self.assertEqual(issue["error"], "Publisher reports position filled")
