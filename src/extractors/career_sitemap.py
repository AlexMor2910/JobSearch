"""Read Workday and SAP career sitemaps and public vacancy metadata."""
import json
import re
import time
from datetime import UTC, datetime
from urllib.parse import unquote, urljoin, urlsplit
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree

import requests
from bs4 import BeautifulSoup

from ..transform import country_key, fold, inactive_reason

USER_AGENT = "JobSearchPortfolio"
SITEMAP_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
SAP_SITEMAP_NS = "{http://www.google.com/schemas/sitemap/0.9}"
RSS_JOB_NS = "{http://base.google.com/ns/1.0}"


def vacancy_url(url, host, board=None):
    parts = urlsplit(url)
    pattern = (rf"/{re.escape(board)}/job/(?:[^/]+/)*[^/]+_[A-Za-z0-9-]+"
               if board else r"/job/[^/]+/\d+/?")
    return parts.scheme == "https" and parts.netloc == host and bool(re.fullmatch(pattern, parts.path))


def fetch_public(session, url):
    response = session.get(url, timeout=(5, 15), allow_redirects=False)
    if response.status_code != 200:
        raise requests.HTTPError(f"HTTP {response.status_code} for {url}", response=response)
    return response


def crawler_policy(response):
    """Evaluate the tenant's robots policy before following advertised routes."""
    lines = response.content.decode("utf-8-sig").splitlines()
    # The supported tenants use literal prefix rules. Fail closed if
    # future policy uses patterns this parser does not fully implement.
    for line in lines:
        key, _, rule = line.partition(":")
        rule = rule.split("#", 1)[0]
        if key.strip().lower() in {"allow", "disallow"} and ("*" in rule or "$" in rule):
            raise ValueError("robots.txt uses unsupported crawl patterns")
    parser = RobotFileParser()
    parser.parse(lines)
    # RFC 9309 requires the longest matching rule to take precedence.
    for entry in [*parser.entries, parser.default_entry]:
        if entry is not None:
            entry.rulelines.sort(key=lambda rule: (len(rule.path), rule.allowance), reverse=True)
    return parser


def sitemap_urls(root):
    for namespace in (SITEMAP_NS, SAP_SITEMAP_NS):
        if root.tag == namespace + "urlset":
            return [node.text for node in root.findall(f"{namespace}url/{namespace}loc") if node.text]
    raise ValueError("Expected an XML sitemap URL set")


def rss_jobs(root, host, policy, limit):
    channel = root.find("channel")
    if channel is None:
        raise ValueError("RSS sitemap is missing a channel")
    items = channel.findall("item")
    jobs = []
    for item in items[:limit]:
        url = item.findtext("link", default="")
        if not vacancy_url(url, host) or not policy.can_fetch(USER_AGENT, url):
            continue
        jobs.append({"job_url": url, "title": item.findtext("title"), "id": item.findtext("guid"),
                     "description": item.findtext("description"), "description_status": "unknown",
                     "location": item.findtext(RSS_JOB_NS + "location"), "published": item.findtext("pubDate"),
                     "validThrough": item.findtext(RSS_JOB_NS + "expiration_date")})
    if items and not jobs:
        raise ValueError("RSS sitemap has no eligible vacancy URLs")
    return {"jobs": jobs, "sitemap_urls": [item.findtext("link") for item in items],
            "coverage": {"advertised_urls": sum(bool(item.findtext("link")) for item in items),
                         "structured_records": len(items), "records_considered": min(len(items), limit),
                         "eligible_urls": len(jobs), "format": "rss",
                         "limits_reached": ["max_discovered_urls"] if len(items) > limit else []}}


def preference(url, search):
    """Rank crawl candidates using hints only. Filters use JobPosting fields."""
    path = unquote(urlsplit(url).path).strip("/")
    parts = path.split("/")
    place, title = (parts[-2], parts[-1]) if parts[0] != "job" else (parts[1], parts[1])
    title_words = set(fold(title.replace("_", " ")).split())
    place_words = set(fold(place).split())
    keyword_words = set(fold(search.get("search_term")).split())
    includes = set(fold(" ".join(search.get("include_keywords", []))).split())
    excludes = set(fold(" ".join(search.get("exclude_keywords", []))).split())
    region_words = set(fold(search.get("location")).split()) or set(country_key(search.get("country")).split())
    if country_key(search.get("country")) == "mexico":
        region_words |= {"mexico", "mx", "mex", "cdmx"}
    if search.get("employment_type") == "internship":
        keyword_words |= {"intern", "internship", "becario", "becaria", "practicante"}
    return (bool(region_words & place_words), len(keyword_words & title_words),
            len(includes & title_words) - len(excludes & title_words), len(region_words & place_words))


def page_sample(urls, searches, limit):
    ordered = [iter(sorted(urls, key=lambda url: preference(url, search), reverse=True)) for search in searches]
    chosen = {}
    for group in zip(*ordered):
        for url in group:
            chosen[url] = None
            if len(chosen) == limit:
                return list(chosen)
    return list(chosen)


def job_posting(soup):
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            posting = json.loads(script.get_text())
        except ValueError:
            continue
        if isinstance(posting, dict) and posting.get("@type") == "JobPosting" and isinstance(posting.get("title"), str):
            return posting
    raise ValueError("Page has no valid JobPosting markup")


def sap_detail(soup, url, host):
    title = soup.select_one('[itemprop="title"][data-careersite-propertyid="title"]')
    if not title or not title.get_text(strip=True):
        raise ValueError("Page has no SuccessFactors vacancy title")
    requisition = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
    description = soup.select_one('[itemprop="description"][data-careersite-propertyid="description"]')
    posted = soup.select_one('meta[itemprop="datePosted"]')
    date_value = posted.get("content") if posted else None
    if date_value:
        try:
            date_value = datetime.strptime(date_value, "%a %b %d %H:%M:%S UTC %Y").replace(tzinfo=UTC).isoformat()
        except ValueError:
            pass  # Preserve unfamiliar date values for the common normalizer.
    address = {field.get("itemprop"): field.get("content") for field in
               soup.select('[itemprop="jobLocation"] meta[itemprop]')}
    location = soup.select_one('[data-careersite-propertyid="location"]')
    application = None
    for anchor in soup.select('a[href*="/talentcommunity/apply/"]'):
        candidate = urljoin(url, anchor["href"])
        parts = urlsplit(candidate)
        if parts.scheme == "https" and parts.netloc == host and parts.path.rstrip("/") == f"/talentcommunity/apply/{requisition}":
            application = candidate
            break
    return {"title": title.get_text(" ", strip=True), "job_url": url, "application_url": application,
            "raw_location": location.get_text(" ", strip=True) if location else None,
            "job_posting": {"identifier": {"value": requisition}, "jobLocation": {"address": address},
                            "description": description.decode_contents() if description else None,
                            "datePosted": date_value}}


def fetch_career_sitemap(company, session, searches, budget=None):
    """Fetch each selected detail once, even if multiple searches prioritize it."""
    settings = company["provider_config"]
    if budget is None:
        limit = settings.get("detail_limit", 8)
        budget = {"max_detail_pages": limit, "max_requests": limit + 2,
                  "max_discovered_urls": 10000, "prioritize_urls": True}
    host, board = settings["host"], settings.get("board")
    origin = f"https://{host}"
    policy_response = fetch_public(session, origin + "/robots.txt")
    policy = crawler_policy(policy_response)
    sitemap = f"{origin}/{board}/siteMap.xml" if board else f"{origin}/sitemap.xml"
    if board and sitemap not in (policy.site_maps() or []):
        raise ValueError("Workday robots.txt does not advertise this sitemap")
    if not policy.can_fetch(USER_AGENT, sitemap):
        raise ValueError("robots.txt disallows the sitemap")
    delay = max(1, policy.crawl_delay(USER_AGENT) or 0)
    if rate := policy.request_rate(USER_AGENT):
        delay = max(delay, rate.seconds / rate.requests)
    time.sleep(delay)
    response = fetch_public(session, sitemap)
    if b"<!DOCTYPE" in response.content.upper() or b"<!ENTITY" in response.content.upper():
        raise ValueError("Unexpected declarations in sitemap")
    root = ElementTree.fromstring(response.content)
    if not board and root.tag == "rss":
        payload = rss_jobs(root, host, policy, budget["max_discovered_urls"])
        payload["coverage"].update(budget=budget, requests_attempted=2)
        payload["rss_xml"] = response.content.decode("utf-8-sig")
        return payload, response.status_code
    advertised = sitemap_urls(root)
    addresses = list(dict.fromkeys(url for url in advertised if vacancy_url(url, host, board)
                                  and policy.can_fetch(USER_AGENT, url)))
    if advertised and not addresses:
        raise ValueError("Sitemap has no eligible vacancy URLs for this career site")
    considered = addresses[:budget["max_discovered_urls"]]
    cap = min(budget["max_detail_pages"], budget["max_requests"] - 2)
    limits = []
    if len(addresses) > len(considered):
        limits.append("max_discovered_urls")
    if len(considered) > cap:
        limits.extend(key for key, value in (("max_detail_pages", budget["max_detail_pages"]),
                      ("max_requests", budget["max_requests"] - 2)) if value == cap)
    sample = (page_sample(considered, searches, cap) if budget["prioritize_urls"]
              else considered[:cap]) if cap else []
    details, errors, inactive = [], [], []
    downloaded = attempted = 0
    for url in sample:
        time.sleep(delay)
        page = None
        attempted += 1
        try:
            page = fetch_public(session, url)
            downloaded += 1
            soup = BeautifulSoup(page.content, "html.parser", from_encoding="utf-8")
            if reason := closure_notice(soup):
                inactive.append({"url": url, "http_status": 200, "error": reason})
                continue
            if board:
                posting = job_posting(soup)
                detail = {"title": posting["title"], "job_url": url, "job_posting": posting}
            else:
                detail = sap_detail(soup, url, host)
        except (requests.RequestException, ValueError) as error:
            http_response = getattr(error, "response", None)
            http_response = http_response if http_response is not None else page
            status = http_response.status_code if http_response is not None else None
            if status == 410:
                inactive.append({"url": url, "http_status": status, "error": "HTTP 410 Gone"})
                continue
            errors.append({"url": url, "http_status": status, "error": str(error)})
            if status in {401, 403, 429}:
                break
        else:
            reason = inactive_reason(detail, datetime.now(UTC))
            if reason:
                inactive.append({"url": url, "http_status": 200, "error": reason})
            else:
                details.append(detail)
    payload = {
        "jobs": details,
        "sitemap_urls": advertised,
        "coverage": {"format": "urlset", "advertised_urls": len(advertised), "eligible_urls": len(addresses),
                     "records_considered": len(considered), "selected_details": len(sample),
                     "attempted_details": attempted, "downloaded_details": downloaded,
                     "successful_details": len(details), "detail_errors": errors, "inactive_details": inactive,
                     "requests_attempted": attempted + 2, "budget": budget, "limits_reached": limits},
    }
    return payload, response.status_code


def closure_notice(soup):
    notices = {
        "sorry this position has been filled", "this position has been filled", "this job has been filled",
        "this vacancy has expired", "this job posting has expired", "this job is no longer available",
        "this job posting is no longer available", "applications are closed",
        "esta vacante ya no esta disponible", "esta oferta de empleo ha expirado",
        "esta vacante ha sido cubierta", "las solicitudes estan cerradas",
    }
    for node in soup.find_all(string=True):
        if len(node.strip()) > 100:
            continue
        notice = fold(node.strip())
        if notice in notices and not node.find_parent(
                ["script", "style", "template", "footer"], recursive=True) and not node.find_parent(itemprop="description"):
            return "Publisher reports position filled" if notice.endswith("has been filled") else "Publisher reports vacancy inactive"
    return None
