# Data schema

`jobs.json` is a UTF-8 JSON array. Optional scalar values use JSON null. The [synthetic example](../examples/sample_jobs.json) illustrates the structure.

| Field | Meaning |
| --- | --- |
| job_id | Deterministic hex digest of provider, source, and original ID or vacancy URL. The winning record's ID represents a duplicate group and can change when available sources change. |
| source_job_id | Original provider identifier, or the Ashby posting identifier in the documented URL. |
| title, company | Source title and company name. Company adapters use the catalog's display name. Company may be unknown on boards. |
| source, source_type, provider | Source key, company or job_board, and adapter name. |
| location, additional_locations | Primary and other locations. Each includes city, state, country and raw_location. Free-form data is retained as text. Structured address values are used when provided, and conservative country matching may recognize full country labels. |
| employment_type | Normalized full_time, part_time, internship, contract, permanent, temporary, volunteer, other, or null. Multiple or unknown labels can remain null. |
| work_modality | remote, hybrid, on_site, or null. Board remote=false can reflect missing evidence and maps to null. |
| date_posted, date_retrieved | ISO 8601 date or zoned timestamp for posting, and UTC retrieval timestamp. Some sources omit dates. Ashby supplies publishedAt, which can reflect republication. |
| salary | minimum, maximum, currency and period from structured JobSpy fields where available. Amounts remain in source units. Company salary mentions remain in the description. |
| description | Full supplied text rendered as readable plain text with paragraph and list breaks where available. |
| description_status | full for populated ATS description bodies, partial when explicitly identified as partial, unknown for board text of unverified completeness, missing when no text is available. |
| job_url, application_url | Provider-supplied vacancy URL and separate direct application URL where available. Use job_url as a fallback. Original parameters and fragments are preserved. |
| job_url_status, application_url_status | null when absent, unverified when unchecked or inconclusive, verified for an optional 2xx HEAD, inaccessible for 401/403/404/429, expired for an explicit 410 Gone. A successful HEAD indicates HTTP reachability and cannot establish vacancy or application status. |
| matched_searches | Sorted union of matching search identifiers. |
| filter_uncertainties | Search IDs mapped to source keys and the filter names whose evidence was insufficient. Stats also count uncertainty on rejected records. |
| additional_sources | Other source/provider IDs, URLs, URL states, retrieval timestamps and discovery search IDs. Different snapshots of the same source can appear here. |

The loader rejects rows without a title or either usable vacancy link. It validates known provider URL patterns and filters common generic URLs in third-party direct links. Arbitrary external URL semantics cannot reliably be inferred from syntax. Optional checks use an exact ATS host allowlist, avoid redirects, and retain records with inaccessible or expired links for inspection.
