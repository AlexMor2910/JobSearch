# Live validation

On 2026-12-10, the CLI ran on Windows x64 with Python 3.13.6 and the checked-in default search configuration. This called each documented ATS feed once and evaluated the three searches locally. All capped searches used 10 results per source. Software Engineer and Finance had no geographic constraint. Analyst constrained geography to Mexico.

| Source | HTTP | Raw records | Request and response time | Error |
| --- | ---: | ---: | ---: | --- |
| OpenAI via Ashby | 200 | 896 | 0.903 s | None |
| Anthropic via Greenhouse, content=true | 200 | 704 | 0.846 s | None |

The end-to-end run took 3.968 seconds and exported 40 unique postings, with 20 from each source. All 40 included description bodies. 20 included a separate application URL. There were zero invalid records and zero duplicate candidate occurrences. Vacancy URLs passed provider-specific syntax checks. This run did not request link liveness checks. The live output stays in the ignored data directory. The job boards were not contacted.

To repeat this smoke test, run `python main.py --config config/search_config.json` with network access. Inspect `statistics.json` for the source outcomes and actual counts. Vacancies and response times change over time.

The final CLI rerun on the same date returned HTTP 200 and the same counts. OpenAI took 0.909 seconds, Anthropic took 0.990 seconds, and the whole run took 4.23 seconds. Neither request reported an error.

## Phase 2 coverage profile

Final run on December 10, 2026, 18:55 to 18:57 Mexico City time (December 11 UTC). Command `python main.py --config config/search_coverage.json`. The profile searched all seven employers for Mexico postings, capped at four exported per employer, and NVIDIA and Intel for internships worldwide, capped at three each. URL-only sitemaps had a six-page detail budget per employer.

| Source | Provider | Feed HTTP | Raw posting records | Mexico matches | Internship matches | Unique exports | Descriptions | Vacancy URLs | Direct apply | Seconds |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| NVIDIA | Workday | 200 | 6 | 0 | 3 | 3 | 3 | 3 | 0 | 11.277 |
| Intel | Workday | 200 | 6 | 1 | 3 | 4 | 4 | 4 | 0 | 10.904 |
| BBVA | Workday | 200 | 6 | 6 | n/a | 4 | 4 | 4 | 0 | 12.079 |
| Santander | Workday | 200 | 6 | 6 | n/a | 4 | 4 | 4 | 0 | 12.607 |
| Banorte | SuccessFactors | 200 | 6 | 6 | n/a | 4 | 4 | 4 | 4 | 9.598 |
| HSBC | SuccessFactors | 200 | 2 | 2 | n/a | 2 | 2 | 2 | 2 | 10.170 |
| Scotiabank | SuccessFactors RSS | 200 | 1,292 | 61 | n/a | 4 | 4 | 4 | 0 | 17.154 |

The run took **96.658 seconds** end to end. It retrieved **1,324 posting records** and exported **25 unique vacancies**, including 19 Mexico matches and six international internship matches. All 25 had a description and a vacancy-specific URL. Six had direct application URLs and zero had structured salary data. There were zero normalization rejections and zero duplicate candidate occurrences. Match counts are before each search's result cap. Raw counts for URL-only sitemaps count successfully parsed detail records. Sitemap URL totals and individual page errors are in the execution statistics.

HSBC was partial. Four of six sampled detail URLs returned HTTP 200 with an explicit position-filled message and were excluded. The other six source attempts completed without detail errors. An earlier run exported the same counts in 105.932 seconds. These are bounded samples. A zero match in the sample does not establish employer-wide absence.

The original profile was rerun in Phase 2. Ashby returned HTTP 200 and 894 records in 1.282 seconds, and Greenhouse returned HTTP 200 and 704 records in 1.590 seconds. It exported 40 unique vacancies in 15.044 seconds, all with descriptions and posting URLs. Twenty had direct application URLs. The three board integrations remained disabled because permission for a live JobSpy run was not established.

## Phase 3 unified normal run

The unified run took place December 10, 2026 at 20:04 to 20:07 Mexico City time (December 11 UTC). Command `python main.py --config config/search_normal.json`. Four enabled searches selected Mexico roles, international internships, financial analysts, and Spanish-language customer service. All nine employers were queried. The disabled nursing search and authorization-gated boards made no requests. All feed and sitemap requests listed below returned HTTP 200.

| Employer | Sitemap or RSS URLs | Structured records received | Detail requests | Usable details | Rows matching any search | Unique exports | Extraction seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| OpenAI | 0 | 901 | 0 | 0 | 0 | 0 | 1.165 |
| Anthropic | 0 | 704 | 0 | 0 | 0 | 0 | 1.084 |
| NVIDIA | 100 | 0 | 12 | 12 | 6 | 6 | 20.247 |
| Intel | 100 | 0 | 12 | 12 | 4 | 4 | 19.606 |
| BBVA | 100 | 0 | 12 | 12 | 8 | 8 | 21.661 |
| Santander | 100 | 0 | 12 | 12 | 7 | 7 | 21.321 |
| Banorte | 463 | 0 | 12 | 12 | 12 | 8 | 17.437 |
| HSBC | 1,426 | 0 | 12 | 9 | 8 | 8 | 18.290 |
| Scotiabank | 1,332 | 1,332 | 0 | 0 | 64 | 10 | 17.340 |
| **Total** | **3,621** | **2,937** | **72** | **69** | **109** | **51** | |

End-to-end runtime was **166.231 seconds**. The six URL-only sitemap employers reached both the 12-detail and 14-request limits, including robots and sitemap requests. The discovery budget did not truncate any source. All 72 details returned HTTP 200. HSBC was partial because three detail pages explicitly reported filled positions. These were excluded, separately from detail failures, which totaled zero. Scotiabank delivered 1,332 structured RSS items, of which 1,294 passed the provider URL and crawl-policy eligibility checks.

Of 2,968 input posting records, 2,859 did not match any enabled search. After per-source result caps, 54 matching occurrences went into deduplication, which collapsed three occurrences. The 51 unique exports all had vacancy links and descriptions. Sixteen had direct application links and zero had structured salary data. No rows reached normalization without a usable vacancy link. The file retained the Phase 2 vacancy schema. Provider extraction times were 1.165 s Ashby, 1.084 s Greenhouse, 82.835 s Workday and 53.067 s SuccessFactors.

The four searches selected 34, 14, five and one vacancies respectively. Those counts overlap. Results describe the inspected pool and feed snapshots. The number of relevant jobs outside the inspection budget is unknown.

The eight-per-employer Mexico export cap deferred four matching Banorte rows and 54 matching Scotiabank rows. The other search and source combinations did not exceed their output caps.

A separate Phase 3 run of the unchanged original validation profile confirmed matching and export for both API feeds. OpenAI returned 901 records and Anthropic returned 704 records, both HTTP 200. The profile exported 40 unique vacancies in 10.34 seconds, with 20 from each employer and no invalid records.
