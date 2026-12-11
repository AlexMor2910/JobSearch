# Architecture and design decisions

`main.py` loads two JSON files and validates them with `src/config.py`. `src/pipeline.py` runs each board search independently and downloads each enabled company's board once. Ashby and Greenhouse deliver complete snapshots through the implemented endpoints, so this path has no pagination cursor. JobSpy manages board pagination itself. Raw ATS data is the original decoded JSON. Raw JobSpy data is the DataFrame result serialized as JSON.

ATS calls use separate connect and read timeouts, retry connection errors and selected 5xx statuses at most twice, and stop on access or rate limits. JobSpy uses its pinned client's transport defaults. Source failures are logged and stored as attempts. Empty company payloads count as successfully queried. Board empties are indeterminate because upstream can suppress failures. Source status totals can overlap across searches. Live extraction and optional link checking are separate from mocked tests.

## Filtering

Use structured fields where supplied. Company keyword search matches title tokens with case and accent normalization. Boards use upstream keyword relevance. Local include/exclude rules search title and description. Geography compares country and place on the same listed location. Country aliases and a small city alias list handle common variants. Free text and ambiguous abbreviations may leave geography unverified. Employment and modality require provider evidence. Date-only postings on the cutoff date are unverified at hourly precision. These cases are counted per search and source. An explicit mismatch always rejects the job. The default unknown policy excludes candidates without enough evidence for an active filter. Set include to retain candidates with uncertainty markers.

## Duplicate detection

The transformer hashes source namespace and original identifier or vacancy URL. Before export, the pipeline links candidates with the same provider/source/original ID or identical vacancy URLs after scheme and host normalization. It preserves path, query and fragment. Transitive matches share a group. Description availability and length, location details, posting date and company provenance determine which record represents a group. Official company application links take precedence when available. Alternative URLs, original identifiers and discovery search IDs survive the merge.

Jobs with the same title and location may be separate requisitions. Title or description similarity alone is insufficient to merge them, so duplicate postings can remain when different providers expose unrelated URLs and IDs. Some functional tracking-link variants also remain separate. Files are replaced atomically one at a time. Run with distinct output directories to keep artifacts from separate runs together.

## Metrics

Raw counts reflect all received records, including records that fail validation or filters. Duplicate counts reflect duplicate candidate occurrences after filtering, including the same vacancy matched by different searches. Primary-source and employer counts reflect exported jobs. Salary availability requires a structured amount. Direct link availability counts records with application_url. Source attempts include equivalent result statuses where HTTP status is unavailable.
