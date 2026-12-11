"""Map provider records, preserve descriptions and evaluate local filters."""
import hashlib
import math
import re
import unicodedata
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup

from .models import Job, Location, Salary

COUNTRY_ALIASES = {
    "mx": "mexico", "us": "united states", "usa": "united states", "uk": "united kingdom",
    "gb": "united kingdom", "ca": "canada", "br": "brazil", "de": "germany", "fr": "france",
    "es": "spain", "jp": "japan", "in": "india", "au": "australia", "sg": "singapore",
    "united states of america": "united states",
}
CITY_ALIASES = {"cdmx": "mexico city", "ciudad de mexico": "mexico city", "nyc": "new york city"}
EMPLOYMENT = {
    "fulltime": "full_time", "parttime": "part_time", "internship": "internship",
    "intern": "internship", "contract": "contract", "contractor": "contract",
    "permanent": "permanent", "temporary": "temporary", "temp": "temporary",
    "volunteer": "volunteer", "other": "other",
}
WORK = {"remote": "remote", "hybrid": "hybrid", "onsite": "on_site"}
DESCRIPTION_RANK = {"missing": 0, "partial": 1, "unknown": 2, "full": 3}


def clean(value):
    return value.strip() or None if isinstance(value, str) else None


def fold(value):
    normalized = unicodedata.normalize("NFKD", (value or "").casefold())
    return " ".join(re.sub(r"[^\w]+", " ", "".join(c for c in normalized if not unicodedata.combining(c))).split())


def plain_text(value):
    if not clean(value):
        return None
    # Greenhouse encodes the entire HTML fragment. Decode it before parsing.
    if re.match(r"\s*&lt;[a-z]", value, re.I):
        value = unescape(value)
    if not re.search(r"</?[a-z][^>]*>", value, re.I):
        return clean(unescape(value))
    soup = BeautifulSoup(value, "html.parser")
    for element in soup(["script", "style", "template"]):
        element.decompose()
    for element in soup(["p", "div", "br", "li", "section", "tr", "h1", "h2", "h3", "h4", "h5", "h6"]):
        element.insert_after("\n")
        if element.name == "li":
            element.insert_before("• ")
    return clean("\n".join(line.strip() for line in soup.get_text().splitlines() if line.strip()))


def date_posted(value):
    if isinstance(value, datetime):
        timestamp = value
    elif isinstance(value, date):
        return value.isoformat()
    elif isinstance(value, str):
        try:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                return date.fromisoformat(value).isoformat()
            timestamp = datetime.fromisoformat(value)
        except ValueError:
            return None
    else:
        return None
    return timestamp.astimezone(UTC).isoformat() if timestamp.tzinfo else timestamp.date().isoformat()


def inactive_reason(row, now):
    if not isinstance(row, dict):
        return None
    posting = row.get("job_posting")
    value = posting.get("validThrough") if isinstance(posting, dict) else row.get("validThrough")
    try:
        expiry = date_posted(value)
    except (ValueError, OverflowError):
        return None
    if expiry:
        passed = (date.fromisoformat(expiry) < now.date() if len(expiry) == 10
                  else datetime.fromisoformat(expiry) <= now)
        if passed:
            return "Publisher validity date has passed"
    return None


def usable_url(value):
    value = clean(value)
    if not value or re.search(r"[\s\\\x00-\x1f\x7f]", value):
        return None
    try:
        parts = urlsplit(value)
        if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username is not None:
            return None
        if parts.port == 0 or not re.fullmatch(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", parts.hostname):
            return None
    except ValueError:
        return None
    path = parts.path.strip("/").casefold()
    query = parse_qs(parts.query)
    vacancy_keys = {"jk", "vjk", "gh_jid", "jobid", "job_id", "joblistingid", "requisitionid"}
    has_vacancy_key = any(key.casefold() in vacancy_keys for key in query)
    generic = {"", "jobs", "careers", "career", "search", "apply", "jobsearch", "viewjob",
               "en", "en-us", "es", "es-mx", "candidate/login"}
    if not has_vacancy_key and (path in generic or path.rsplit("/", 1)[-1] in {"jobs", "careers", "search", "login"}):
        return None
    return value


def source_url(value, provider, source):
    url = usable_url(value)
    if not url:
        return None
    parts = urlsplit(url)
    path = parts.path.strip("/")
    if provider == "ashby":
        return url if parts.hostname == "jobs.ashbyhq.com" and re.fullmatch(
            r"[^/]+/[0-9a-fA-F-]{36}(/application)?", path) else None
    if provider == "greenhouse":
        return url if re.search(r"(?:^|/)jobs/\d+(?:/|$)", path) or parse_qs(parts.query).get("gh_jid") else None
    if provider == "workday_sitemap":
        return url if parts.hostname.endswith(".myworkdayjobs.com") and re.search(r"/job/.+_[A-Za-z0-9-]+$", parts.path) else None
    if provider == "successfactors_sitemap":
        return url if re.fullmatch(r"(?:job/[^/]+|talentcommunity/apply)/\d+", path) else None
    if source == "linkedin":
        return url if re.fullmatch(r"jobs/view/(?:[^/]*-)?\d+", path) else None
    if source == "indeed":
        return url if {"jk", "vjk"} & parse_qs(parts.query).keys() else None
    if source == "glassdoor":
        return url if parse_qs(parts.query).get("jobListingId") or "-JV_" in path else None
    return url


def location(raw, address=None):
    address = address if isinstance(address, dict) else {}
    country = clean(address.get("addressCountry"))
    raw = clean(raw)
    parts = [part.strip() for part in raw.split(",")] if raw else []
    if country is None and parts:
        # A lone two-letter region is ambiguous (e.g. CA).
        tail = fold(parts[-1])
        if tail in COUNTRY_ALIASES.values() or len(parts) >= 3 and tail in COUNTRY_ALIASES:
            country = parts[-1]
    return Location(clean(address.get("addressLocality")), clean(address.get("addressRegion")), country, raw)


def mapped_fields(provider, row):
    if provider in {"workday_sitemap", "successfactors_sitemap"}:
        return sitemap_fields(row)
    if provider == "ashby":
        address = (row.get("address") or {}).get("postalAddress") if isinstance(row.get("address"), dict) else None
        secondary = row.get("secondaryLocations")
        secondary = secondary if isinstance(secondary, list) else []
        return {
            "description": clean(row.get("descriptionPlain")) or plain_text(row.get("descriptionHtml")),
            "employment": row.get("employmentType"), "modality": row.get("workplaceType"),
            "posted": row.get("publishedAt"), "location": location(row.get("location"), address),
            "extra": [location(item.get("location"), (item.get("address") or {}).get("postalAddress")
                       if isinstance(item.get("address"), dict) else None)
                      for item in secondary if isinstance(item, dict)],
            "job_url": row.get("jobUrl"), "application_url": row.get("applyUrl"),
        }
    if provider == "greenhouse":
        raw_location = row.get("location")
        raw_location = raw_location.get("name") if isinstance(raw_location, dict) else None
        return {"description": plain_text(row.get("content")), "location": location(raw_location),
                "job_url": row.get("absolute_url"), "posted": row.get("first_published")}
    return {
        "description": plain_text(row.get("description")), "employment": row.get("job_type"),
        "modality": "remote" if row.get("is_remote") is True else None,
        "posted": row.get("date_posted"), "location": location(row.get("location")),
        "job_url": row.get("job_url"), "application_url": row.get("job_url_direct"),
        "salary": Salary(number(row.get("min_amount")), number(row.get("max_amount")),
                         clean(row.get("currency")), clean(row.get("interval"))),
    }


def sitemap_fields(row):
    if "job_posting" not in row:
        raw = clean(row.get("location"))
        pieces = [part.strip() for part in raw.split(",")] if raw else []
        address = {}
        # SAP RSS locations use "city, region, country code, postal code".
        if len(pieces) >= 4 and re.fullmatch(r"[A-Z]{2}", pieces[-2]):
            address = {"addressLocality": ", ".join(pieces[:-3]), "addressRegion": pieces[-3],
                       "addressCountry": pieces[-2]}
        published = None
        if row.get("published"):
            try:
                published = parsedate_to_datetime(row["published"])
            except (ValueError, TypeError):
                published = row["published"]
        return {"description": plain_text(row.get("description")), "location": location(raw, address),
                "job_url": row["job_url"], "posted": published}

    posting = row["job_posting"]
    places = posting.get("jobLocation")
    places = places if isinstance(places, list) else [places]
    locations = []
    for place in places:
        address = place.get("address") if isinstance(place, dict) else None
        if isinstance(address, dict):
            raw = ", ".join(dict.fromkeys(value for key in ("addressLocality", "addressRegion", "addressCountry")
                                          if (value := clean(address.get(key)))))
            locations.append(location(row.get("raw_location") or raw, address))
    employment = clean(posting.get("employmentType"))
    if not employment or employment.casefold() in {"full_time", "part_time"}:
        if re.search(r"\b(intern|internship|practicante|becari[oa])\b", row["title"], re.IGNORECASE):
            employment = "internship"
    base_salary = posting.get("baseSalary")
    base_salary = base_salary if isinstance(base_salary, dict) else {}
    amount = base_salary.get("value")
    amount = amount if isinstance(amount, dict) else {}
    return {"description": plain_text(posting.get("description")), "job_url": row["job_url"],
            "application_url": row.get("application_url"),
            "posted": posting.get("datePosted"), "employment": employment,
            "modality": "remote" if posting.get("jobLocationType") == "TELECOMMUTE" else None,
            "location": locations[0] if locations else Location(), "extra": locations[1:],
            "salary": Salary(number(amount.get("minValue", amount.get("value"))),
                             number(amount.get("maxValue", amount.get("value"))),
                             clean(base_salary.get("currency")), clean(amount.get("unitText")))}


def number(value):
    return value if type(value) in (int, float) and math.isfinite(value) else None


def normalize(row, source, provider, retrieved, company=None):
    """Return (job, rejection reason). A missing title or missing vacancy URLs is invalid."""
    if not isinstance(row, dict) or not clean(row.get("title")):
        return None, "missing_title_or_invalid_record"
    fields = mapped_fields(provider, row)
    job_url = source_url(fields.get("job_url"), provider, source)
    app_url = (source_url(fields.get("application_url"), provider, source) if provider != "jobspy"
               else usable_url(fields.get("application_url")))
    if app_url == job_url:
        app_url = None
    if not (job_url or app_url):
        return None, "no_vacancy_url"
    original_id = row.get("id")
    if provider in {"workday_sitemap", "successfactors_sitemap"} and "job_posting" in row:
        identifier = row["job_posting"].get("identifier")
        if isinstance(identifier, dict):
            original_id = identifier.get("value")
    source_id = str(original_id) if type(original_id) is int else clean(original_id)
    if not source_id and provider == "ashby":
        source_id = urlsplit(job_url or app_url).path.strip("/").split("/")[1]
    description = fields.get("description")
    status = "missing" if not description else ("unknown" if provider == "jobspy" else "full")
    if description and clean(row.get("description_status")) in {"full", "partial", "unknown"}:
        status = row["description_status"]
    token = f"{provider}:{source}:{source_id or job_url or app_url}"
    return Job(
        job_id=hashlib.sha256(token.encode()).hexdigest()[:24], source_job_id=source_id, title=clean(row["title"]),
        company=company or clean(row.get("company")), source=source, source_type="job_board" if provider == "jobspy" else "company",
        provider=provider, location=fields["location"], employment_type=EMPLOYMENT.get(fold(clean(fields.get("employment"))).replace(" ", "")),
        work_modality=WORK.get(fold(clean(fields.get("modality"))).replace(" ", "")),
        date_posted=date_posted(fields.get("posted")), date_retrieved=retrieved, salary=fields.get("salary", Salary()),
        description=description, description_status=status, job_url=job_url, application_url=app_url,
        additional_locations=fields.get("extra", []),
        job_url_status=("verified" if provider in {"workday_sitemap", "successfactors_sitemap"}
                        and "job_posting" in row else "unverified") if job_url else None,
        application_url_status="unverified" if app_url else None,
    ), None


def contains(text, term):
    return bool(term) and f" {term} " in f" {text} "


def country_key(value):
    key = fold(value)
    return COUNTRY_ALIASES.get(key, key)


def geography(job, country, place):
    """Evaluate country and location together on the same advertised location."""
    if not country and not place:
        return True
    outcomes = []
    for loc in [job.location, *job.additional_locations]:
        raw = fold(loc.raw_location)
        target = fold(place)
        city = CITY_ALIASES.get(target, target)
        candidates = {fold(loc.city), fold(loc.state), raw}
        candidates.update(fold(part) for part in (loc.raw_location or "").split(","))
        candidates.update(CITY_ALIASES.get(candidate, candidate) for candidate in tuple(candidates))
        country_match = not country or country_key(loc.country) == country_key(country)
        # A country name embedded in a city (Mexico City, New Mexico) is insufficient.
        if country and not loc.country:
            country_match = country_key(country) in {country_key(part) for part in (loc.raw_location or "").split(",")
                                                      if fold(part) not in COUNTRY_ALIASES}
            country_match = True if country_match else None
        place_match = not place or city in candidates or contains(raw, city)
        if place and not raw and not loc.city and not loc.state:
            place_match = None
        outcomes.append(False if False in (country_match, place_match) else
                        (None if None in (country_match, place_match) else True))
    return True if True in outcomes else (None if None in outcomes else False)


def match(job, search, now, provider_query=False):
    """Return an acceptance flag and the names of unverifiable filters."""
    if search.get("search_term") and not provider_query:
        terms = fold(search["search_term"]).split()
        if not all(contains(fold(job.title), term) for term in terms):
            return False, []
    checks = {"geography": geography(job, search.get("country"), search.get("location"))}
    if modality := ("remote" if search.get("remote_only") else search.get("work_modality")):
        checks["work_modality"] = job.work_modality == modality if job.work_modality else None
    if employment := search.get("employment_type"):
        checks["employment_type"] = job.employment_type == employment if job.employment_type else None
    if hours := search.get("hours_old"):
        threshold = now - timedelta(hours=hours)
        posted = job.date_posted
        checks["posting_age"] = None
        if posted and len(posted) == 10:
            day = date.fromisoformat(posted)
            checks["posting_age"] = None if day == threshold.date() else day > threshold.date()
        elif posted:
            checks["posting_age"] = datetime.fromisoformat(posted) >= threshold
    text = fold(f"{job.title} {job.description or ''}")
    for key, expected, quantifier in (("include_keywords", True, all), ("exclude_keywords", False, any)):
        if words := search.get(key):
            found = quantifier(contains(text, fold(word)) for word in words)
            checks[key] = found == expected if found or job.description_status == "full" else None
    uncertainties = [key for key, result in checks.items() if result is None]
    return False not in checks.values() and (not uncertainties or search.get("unknown_filters") == "include"), uncertainties
