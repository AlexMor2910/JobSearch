# Search configuration and coverage

Use config/search_normal.json for the unified nine-employer profile. The legacy config/search_config.json and config/search_coverage.json remain reproducible validation profiles. An omitted mode means validation.

## Select searches and sources

Set mode to normal or validation. Each entry in searches has a unique search_id. Set enabled to false to keep an example without running it. Use companies and company_groups as global switches. A search can further narrow its employers with enabled_companies. The company catalog must also enable the employer. Use job_boards and enabled_job_boards for board selection. LinkedIn, Indeed and Glassdoor additionally require the corresponding authorized_job_boards flag after applicable authorization has been established.

Search terms are profession-agnostic. For example, use Financial Analyst with country Mexico, Atención with include_keywords containing cliente, or Registered Nurse with employment_type full_time and work_modality on_site. Choose location for a more specific geography, and exclude_keywords for unwanted phrases. Use an empty or omitted search_term for a broad search. The included normal profile has four active searches and a disabled nursing example.

Company title tokens and keyword phrases are compared after case and accent folding. Search terms are conjunctive title tokens. Inclusion and exclusion keywords use whole-token phrases in the title and description. Spanish and English are accepted as written, without translation or stemming. Geography is exact where explicit structured data and aliases support it, heuristic for vendor free text, and uncertain when fields are absent. Employment and modality rely on reported fields except explicit internship titles on sitemap detail pages. Unknown active filters default to exclusion. Set unknown_filters to include to admit uncertain matches while retaining their uncertainty annotations. JobSpy applies its own keyword search before local criteria.

## Retrieval and output limits

| Setting | Applies to | Behavior |
| --- | --- | --- |
| retrieval.max_discovered_urls | Sitemap and RSS per employer | Cap the pool of eligible unique URL candidates in sitemap order, or RSS items in feed order, before subsequent work. The document is downloaded once and the advertised count is still reported. |
| retrieval.max_detail_pages | URL-only sitemap per employer | Cap detail inspections shared by all searches. |
| retrieval.max_requests | Sitemap per employer | Cap HTTP attempts, including one robots request and one sitemap request. RSS typically uses only these two. |
| retrieval.prioritize_urls | URL-only sitemap per employer | Reorder using URL title, location, keyword and internship hints. Searches take turns nominating URLs. Unknown slugs remain eligible. False uses sitemap order. |
| employer_retrieval | Sitemap overrides keyed by company | Merge on top of profile retrieval settings. |
| results_per_source | Search per source | Cap matched vacancy candidates contributed by a source. Default 30. |
| max_results | Optional search-wide export selection | Cap unique results independently selected for a search after source limits and deduplication. The final file is the union. A job selected by another search may also retain provenance for a capped search. |

Normal mode defaults to 40 details and 42 requests per sitemap employer. The checked-in unified profile uses 12 details and 14 requests for a bounded live run. Validation inherits each existing company's small catalog detail_limit. Profile settings override mode defaults. Employer settings override profile settings. Each HTTP request retains existing network timeouts and sitemap pacing. Structured API feeds are read once per employer, with their existing retry behavior. JobSpy manages its own paging and does not expose the same request controls.

A sitemap URL may encode location and title, but slugs can be abbreviated, stale or opaque. URL prioritization is heuristic and only changes order. The discovery cap truncates the pool before prioritization. Final matches use retrieved posting data. No persistent cache is used. Within a run, each exact eligible sitemap URL is inspected at most once across searches.

## Reading statistics

An advertised URL is an entry in the sitemap or RSS. A structured record is a feed item received, including items later rejected by provider constraints or local filters. Detail selection counts distinct candidates planned for inspection. Attempts count actual detail requests, downloads count HTTP 200 detail responses and usable details count parsed postings after detail-level inactivity checks. Detail errors contain HTTP status where available and distinguish blocked requests from unparseable responses. A failed request and a publisher-confirmed inactive position are separate outcomes.

An attempt's filter_counts counts input records once. matched_any_search counts normalized rows accepted by at least one search before output caps. Per-search matched counts repeat when the same row matches multiple searches. Candidates entering deduplication are search occurrences surviving each source limit. Duplicates removed count collapsed occurrences. The final unique count is after optional link expiration and global export caps. Raw postings is retained as a compatibility subtotal and combines parsed details and processed feed records. Use retrieval_totals and per-attempt breakdowns for comparisons. Provider times aggregate attempts and the total runtime also includes normalization and export.

limits_reached reports caps that truncated candidate inspection. Compare eligible_urls against attempted_details for URL-only sitemaps, and records_considered against structured_records for RSS. Download or parsing failures, policy restrictions, publisher sitemap scope and stale entries further limit coverage. The true number of relevant vacancies is usually unknown.

Publisher closure notices, HTTP 410 on detail requests and elapsed validThrough dates are recorded as inactive. Date-only expiry stays valid through the stated UTC day. Missing or ambiguous expiry dates, HTTP 401/403/404/429 and network failures do not establish expiration. A parsed HTTP 200 detail still cannot establish current availability at application time. Existing vacancy and direct-application URL fields are preserved.
