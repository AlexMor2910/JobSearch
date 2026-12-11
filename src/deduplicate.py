"""Deterministic deduplication with transitive identity and URL matches."""
from dataclasses import asdict
from urllib.parse import urlsplit, urlunsplit

from .transform import DESCRIPTION_RANK


def url_key(url):
    parts = urlsplit(url)
    # Keep the entire query. Fragments can identify a vacancy on SPA career sites.
    return urlunsplit(("https", parts.netloc.lower(), parts.path, parts.query, parts.fragment))


def identity(job):
    if job.source_job_id:
        yield ("source_id", job.provider, job.source, job.source_job_id)
    for url in (job.job_url, job.application_url):
        if url:
            yield ("url", url_key(url))


def provenance(job):
    return {key: getattr(job, key) for key in (
        "source", "provider", "source_job_id", "job_url", "application_url",
        "job_url_status", "application_url_status", "date_retrieved", "matched_searches",
    )}


def quality(job):
    return (DESCRIPTION_RANK[job.description_status], len(job.description or ""),
            sum(bool(v) for v in asdict(job.location).values()), bool(job.date_posted),
            job.source_type == "company", job.job_id)


def merged(group):
    ranked = sorted(group, key=quality, reverse=True)
    result = ranked[0]
    # A company feed lets us identify official application URLs by provenance.
    apps = sorted((job for job in group if job.application_url),
                  key=lambda job: (job.source_type == "company", quality(job)), reverse=True)
    primary = provenance(result)
    alternatives = []
    for job in ranked[1:]:
        record = provenance(job)
        if record != primary and record not in alternatives:
            alternatives.append(record)
    result.additional_sources = alternatives
    result.matched_searches = sorted({item for job in group for item in job.matched_searches})
    primary_uncertainties = result.filter_uncertainties
    result.filter_uncertainties = {}
    for search_id in result.matched_searches:
        entries = {}
        for job in group:
            if job is ranked[0]:
                entries.update(primary_uncertainties.get(search_id, {}))
            else:
                entries.update(job.filter_uncertainties.get(search_id, {}))
        if entries:
            result.filter_uncertainties[search_id] = entries
    if apps:
        if result.application_url and result.application_url != apps[0].application_url:
            result.additional_sources.append(primary)
        result.application_url = apps[0].application_url
        result.application_url_status = apps[0].application_url_status
    if not result.job_url:
        fallback = next((job for job in ranked if job.job_url), None)
        if fallback:
            result.job_url = fallback.job_url
            result.job_url_status = fallback.job_url_status
    for field in ("company", "employment_type", "work_modality", "date_posted"):
        if getattr(result, field) is None:
            setattr(result, field, next((getattr(job, field) for job in ranked if getattr(job, field) is not None), None))
    if result.salary.minimum is None and result.salary.maximum is None:
        result.salary = next((job.salary for job in ranked if job.salary.minimum is not None
                              or job.salary.maximum is not None), result.salary)
    return result


def deduplicate(jobs):
    """Group by exact provider ID or conservative URL normalization."""
    parents = list(range(len(jobs)))
    seen = {}

    def root(index):
        while index != parents[index]:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    for index, job in enumerate(jobs):
        for key in identity(job):
            other = seen.setdefault(key, index)
            parents[root(index)] = root(other)

    groups = {}
    for index, job in enumerate(jobs):
        groups.setdefault(root(index), []).append(job)
    return [merged(group) for group in groups.values()]
