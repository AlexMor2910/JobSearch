"""Run independent source attempts and export actionable vacancies."""
import logging
import time
from collections import Counter
from copy import deepcopy
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import requests

from .config import PROVIDERS, SITEMAP_PROVIDERS, retrieval_settings
from .deduplicate import deduplicate, identity
from .export import export_json
from .extractors.career_sitemap import fetch_career_sitemap
from .extractors.company import fetch_company
from .extractors.jobspy_extractor import fetch_board
from .link_validation import verify_links
from .transform import inactive_reason, match, normalize

LOG = logging.getLogger(__name__)


def attempt(source, provider, searches, fetch=None, skip_reason=None):
    started = time.monotonic()
    record = {"source": source, "provider": provider, "searches": searches, "raw_postings": 0, "http_status": None}
    LOG.info("Starting %s for %s", source, [search["search_id"] for search in searches])
    payload, rows = None, []
    try:
        if skip_reason:
            record.update(status="skipped", message=skip_reason)
        elif provider == "jobspy":
            rows, warnings = fetch()
            payload = rows
            record.update(status=("partial" if rows else "indeterminate") if warnings else
                          ("success" if rows else "indeterminate"),
                          warnings=warnings, message="JobSpy does not expose complete HTTP outcome information")
        else:
            payload, record["http_status"] = fetch()
            rows = payload["jobs"]
            record["status"] = "success" if rows else "empty"
            if "coverage" in payload:
                coverage = payload["coverage"]
                record["coverage"] = coverage
                if coverage.get("detail_errors"):
                    record["status"] = "partial" if rows else "failed"
                    LOG.warning("%s: %s detail page errors", source, len(coverage["detail_errors"]))
                if coverage.get("inactive_details") and rows:
                    record["status"] = "partial"
    except Exception as error:
        response = getattr(error, "response", None)
        record.update(status="failed", message=f"{type(error).__name__}: {error}")
        if response is not None:
            record["http_status"] = response.status_code
        LOG.warning("%s: %s", source, record["message"])
    record.update(raw_postings=len(rows), elapsed_seconds=round(time.monotonic() - started, 3),
                  date_retrieved=datetime.now(UTC).isoformat())
    LOG.info("Finished %s (%s, %s records)", source, record["status"], len(rows))
    return record, rows, payload


def process(records, source, provider, company, retrieval, searches, now, candidates, stats):
    normalized = []
    counts = Counter()
    for row in records:
        if provider == "ashby" and isinstance(row, dict) and row.get("isListed") is False:
            stats["excluded_unlisted"] += 1
            counts["unlisted"] += 1
            continue
        if inactive_reason(row, now):
            counts["inactive_records"] += 1
            continue
        try:
            job, reason = normalize(row, source, provider, retrieval, company)
        except (ValueError, OverflowError) as error:
            LOG.warning("%s returned a malformed posting: %s", source, type(error).__name__)
            job, reason = None, "malformed_posting"
        if reason:
            stats["invalid_reasons"][reason] += 1
            counts["invalid"] += 1
            counts["no_vacancy_url"] += reason == "no_vacancy_url"
        else:
            normalized.append(job)
    matched_rows = set()
    for search in searches:
        search_id = search["search_id"]
        seen = set()
        selected = 0
        counters = {"accepted": 0, "matched": 0, "rejected": 0, "over_limit": 0, "unverified_filters": Counter()}
        stats["filters"].setdefault(source, {})[search_id] = counters
        for index, job in enumerate(normalized):
            accepted, uncertainties = match(job, search, now, provider_query=provider == "jobspy")
            counters["unverified_filters"].update(uncertainties)
            if not accepted:
                counters["rejected"] += 1
                continue
            counters["matched"] += 1
            matched_rows.add(index)
            keys = set(identity(job))
            duplicate = bool(seen & keys)
            if not duplicate and selected >= search.get("results_per_source", 30):
                counters["over_limit"] += 1
                continue
            if not duplicate:
                selected += 1
            seen.update(keys)
            candidate = deepcopy(job)
            candidate.matched_searches = [search_id]
            if uncertainties:
                candidate.filter_uncertainties = {search_id: {source: uncertainties}}
            candidates.append(candidate)
            counters["accepted"] += 1
    counts.update(normalized=len(normalized), matched_any_search=len(matched_rows),
                  excluded_by_all_filters=len(normalized) - len(matched_rows))
    return dict(counts)


def apply_search_caps(jobs, searches):
    """Select the union of capped searches while retaining discovery provenance."""
    selected = set()
    coverage = {}
    for search in searches:
        key = search["search_id"]
        matches = [job.job_id for job in jobs if key in job.matched_searches]
        admitted = matches[:search.get("max_results")]
        selected.update(admitted)
        coverage[key] = {"unique_candidates": len(matches), "selected": len(admitted),
                         "omitted_by_global_cap": len(matches) - len(admitted)}
    return [job for job in jobs if job.job_id in selected], coverage


def run(config, companies, output_dir):
    started = time.monotonic()
    now = datetime.now(UTC)
    searches = [search for search in config["searches"] if search.get("enabled", True)]
    attempts, raw, candidates = [], [], []
    stats = {"configured_searches": len(config["searches"]), "active_searches": len(searches),
             "mode": config.get("mode", "validation"), "filters": {}, "invalid_reasons": Counter(),
             "excluded_unlisted": 0}

    def consume(source, provider, requested, fetch=None, reason=None, company=None):
        record, rows, payload = attempt(source, provider, requested, fetch, reason)
        attempts.append(record)
        if config.get("preserve_raw") and payload is not None:
            raw.append({"source": source, "date_retrieved": record["date_retrieved"],
                        "search_ids": [search["search_id"] for search in requested], "payload": payload})
        record["filter_counts"] = process(rows, source, provider, company, record["date_retrieved"],
                                          requested, now, candidates, stats)
        coverage = record.get("coverage", {})
        record["retrieval_counts"] = {
            "discovered_urls": coverage.get("advertised_urls", 0),
            "structured_records": coverage.get("structured_records", len(rows) if not coverage else 0),
            "detail_selected": coverage.get("selected_details", 0),
            "detail_attempted": coverage.get("attempted_details", 0),
            "detail_downloaded": coverage.get("downloaded_details", 0),
            "detail_usable": coverage.get("successful_details", 0),
            "detail_failures": len(coverage.get("detail_errors", [])),
            "inactive": len(coverage.get("inactive_details", [])) + record["filter_counts"].get("inactive_records", 0),
        }

    with requests.Session() as session:
        session.headers["User-Agent"] = "JobSearchPortfolio/1.0 (public job postings)"
        for source, enabled in config.get("job_boards", {}).items():
            if not enabled:
                continue
            paused = False
            for search in searches:
                if source not in search.get("enabled_job_boards", [source]):
                    continue
                authorized = config.get("authorized_job_boards", {}).get(source)
                consume(source, "jobspy", [search],
                        lambda: fetch_board(source, search, config.get("fetch_board_descriptions", False)),
                        ("Previous attempt was failed or inconclusive" if paused else
                         None if authorized else "Explicit source authorization required"))
                if authorized and not paused:
                    if attempts[-1]["status"] in {"failed", "indeterminate", "partial"}:
                        LOG.warning("Stopping further searches on %s after an inconclusive or failed result", source)
                        paused = True
                    else:
                        time.sleep(1)
        for source, company in companies.items():
            if (not company["enabled"] or not config.get("companies", {}).get(source, True)
                    or not config.get("company_groups", {}).get(company["group"], True)):
                continue
            requested = [search for search in searches if source in search.get("enabled_companies", [source])]
            if requested:
                provider = company.get("provider")
                reason = None if provider in PROVIDERS else company["integration_status"]
                if provider in SITEMAP_PROVIDERS:
                    budget = retrieval_settings(config, company, source)
                    consume(source, provider, requested, lambda: fetch_career_sitemap(company, session, requested, budget),
                            company=company["name"])
                else:
                    consume(source, provider, requested, lambda: fetch_company(company, session), reason, company["name"])

        jobs = deduplicate(candidates)
        duplicates_removed = len(candidates) - len(jobs)
        if limit := config.get("link_check_limit", 0):
            stats["link_checks"] = verify_links(jobs, session, limit)
        actionable = [job for job in jobs if any(url and status != "expired" for url, status in
                      ((job.job_url, job.job_url_status), (job.application_url, job.application_url_status)))]
        stats["excluded_expired_links"] = len(jobs) - len(actionable)
        jobs, stats["search_selection"] = apply_search_caps(actionable, searches)
        stats["excluded_by_search_export_caps"] = len(actionable) - len(jobs)
    output = Path(output_dir).resolve()
    export_json(output / "jobs.json", [asdict(job) for job in jobs])
    if config.get("preserve_raw"):
        export_json(output / "raw.json", raw)
    sources = {record["source"] for record in attempts}
    status_counts = {status: len({a["source"] for a in attempts if a["status"] == status})
                     for status in ("success", "empty", "partial", "indeterminate", "failed", "skipped")}
    raw_by_source = Counter()
    timings = Counter()
    retrieval_totals = Counter()
    for record in attempts:
        raw_by_source[record["source"]] += record["raw_postings"]
        timings[record["provider"]] += record["elapsed_seconds"]
        retrieval_totals.update(record["retrieval_counts"])
    stats.update(
        enabled_sources=len(sources), sources_successfully_queried=len(
            {a["source"] for a in attempts if a["status"] in {"success", "empty"}}),
        failed_or_skipped_sources=len({a["source"] for a in attempts if a["status"] in {"failed", "skipped"}}),
        sources_by_attempt_status=status_counts, attempts=attempts, raw_postings=sum(raw_by_source.values()),
        raw_postings_per_source=raw_by_source, invalid_records=sum(stats["invalid_reasons"].values()),
        no_vacancy_url=stats["invalid_reasons"]["no_vacancy_url"], candidate_occurrences=len(candidates),
        duplicates_removed=duplicates_removed, unique_postings_exported=len(jobs),
        retrieval_totals=dict(retrieval_totals),
        provider_seconds={key: round(value, 3) for key, value in timings.items()},
        posting_url_available=sum(bool(job.job_url) for job in jobs),
        actionable_url_available=len(jobs),
        postings_per_source=Counter(job.source for job in jobs),
        postings_per_company=Counter(job.company or "(unknown)" for job in jobs),
        description_availability={status: sum(job.description_status == status for job in jobs)
                                  for status in ("full", "partial", "unknown", "missing")},
        salary_available=sum(job.salary.minimum is not None or job.salary.maximum is not None for job in jobs),
        application_url_available=sum(bool(job.application_url) for job in jobs),
        output_file=str(output / "jobs.json"), elapsed_seconds=round(time.monotonic() - started, 3),
    )
    export_json(output / "statistics.json", stats)
    return stats
