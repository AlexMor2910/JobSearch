# AI-Assisted Job Search and CV Generation

A configurable Python ETL pipeline that collects job postings, normalizes them into one JSON dataset and preserves vacancy links and search provenance. It provides reproducible job discovery for people comparing opportunities across professions and geographies. The ranking and CV drafting happen in a separate chatbot session under the candidate's control.

```mermaid
flowchart LR
    C[Search and company JSON] --> E[Extract]
    A[Public ATS feeds] --> E
    B[Authorized JobSpy boards] --> E
    E --> T[Normalize and filter]
    E -. optional .-> R[Local raw JSON]
    T --> D[Deduplicate]
    D --> J[jobs.json and statistics.json]
    J -->|manual upload| L[External chatbot]
    P[Experience CSV and preferences JSON] -->|manual upload| L
    L -->|candidate selects vacancy| X[LaTeX CV draft]
    X --> Y[Local compilation and manual application]
```

## Sources

OpenAI (Ashby) and Anthropic (Greenhouse) are selected by the default profile. The opt-in coverage profile adds NVIDIA, Intel, BBVA and Santander through advertised Workday sitemaps, and Banorte, HSBC and Scotiabank through SuccessFactors sitemap and RSS data. All seven returned vacancies in live testing. HSBC also returned filled-vacancy pages and is recorded as partial. LinkedIn, Indeed and Glassdoor remain authorization-gated. See the [18-source feasibility matrix](docs/source_feasibility.md) and [live measurements](docs/live_validation.md).

## Install and run

Python 3.13 is the project baseline. Windows x64 with Python 3.13.6 and JobSpy 1.5.0 was verified. Use the project virtual environment for the PyCharm interpreter or activate it in a terminal.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
python main.py --config config/search_config.json
python -m unittest discover -s tests -v
```

On Linux or macOS, activate with `source .venv/bin/activate`. Windows users can run `.venv\Scripts\python.exe` directly if activation is unavailable. `--companies` selects an alternative company catalog. Relative CLI input paths are resolved from the terminal's working directory. Relative `output_dir` paths are resolved from the repository root.

Use `python -m pip install -r requirements-lock.txt` to reproduce the exact dependency versions tested on Windows x64 with Python 3.13.

The default run contacts the two documented ATS feeds and writes `data/processed/jobs.json` and `statistics.json`. The jobs file is an array. Statistics include per-attempt search parameters, elapsed time, HTTP status when known, counts and failure details. To opt into raw snapshots, set `preserve_raw` to true. This writes `raw.json` in the same directory and includes all retrieved records before filtering. Repeated runs replace each output artifact individually. Keep each run in a separate output directory when comparing runs. A previous `raw.json` stays on disk when raw capture is later disabled.

## Run a normal search

```powershell
.venv\Scripts\python.exe main.py --config config/search_normal.json
```

The unified profile searches all nine live-validated employers and writes to `data/phase3/`. Edit the independent searches in the JSON to change titles, keywords, employment types, locations and modalities. The profile includes financial analysis, Spanish-language customer service, Mexico opportunities and international internships, plus a disabled nursing example. Set `mode` to `normal` for independently configurable discovery, detail request and export limits. See [Search configuration and coverage](docs/search_configuration.md) for settings and statistics.

## Run the Mexico and international internship validation profile

```powershell
.venv\Scripts\python.exe main.py --config config/search_coverage.json
```

This profile writes to `data/phase2/`. To use an expanded source in another profile, add its company key to the search's `enabled_companies` list and keep the company and its group enabled. Company providers verify the applicable robots policy before accessing sitemap routes. URL-only sitemaps are sampled up to the employer's `provider_config.detail_limit` once per run across all eligible searches. The checked-in profile uses six detail pages per employer. URL slugs prioritize which pages are retrieved. Posting fields determine matches. Scotiabank's RSS includes posting data directly and uses no detail requests. Logs and statistics report sampled coverage and failures.

## Configure searches

Copy the example settings to `config/search.local.json` and edit the `searches` array. Each search requires a unique `search_id`. Choose keywords using `search_term`, geography using `country` and `location`, employment using `employment_type`, and modality using `remote_only` or `work_modality` (`remote`, `hybrid`, `on_site`). `hours_old` and `results_per_source` accept positive integers. Omit optional criteria or use null where supported. `remote_only: false` accepts all modalities. Employment values include `full_time`, `part_time`, `internship`, `contract`, `permanent`, and `temporary`.

Use `enabled_job_boards` and `enabled_companies` within a search to restrict it to specific sources. Omitted lists inherit global eligibility. Empty lists select none. Global eligibility combines board switches and authorization, or company switches and group switches. Banking entries record Mexico as a geographic preference. Use a Mexico search to apply that preference explicitly.

Company feeds are downloaded once per run. Company searches match all normalized search-term words in titles. JobSpy receives the keyword and location, and the project supplies age on LinkedIn and Indeed where supported. The local filters check structured evidence where available. Include keywords require every phrase in the title or description. Any exclusion phrase rejects a candidate. Set `unknown_filters` to `include` to retain uncertain matches with evidence flags. The default is `exclude`. Results are capped per source and search in provider order. See [architecture](docs/architecture.md) for the filter and deduplication details.

Set `link_check_limit` to an integer from 1 through 50 to enable optional, paced HEAD checks for public ATS URLs. Zero disables them. The [schema](docs/data_schema.md) explains link status and the vacancy URL fallback.

## Use the dataset with a chatbot

1. Maintain personal experience and preferences under `data/personal/`. Use [synthetic experience rows](examples/sample_experience.csv), [synthetic preferences](examples/sample_preferences.json), and [synthetic jobs](examples/sample_jobs.json) to try the workflow.
2. Supply only the data you intend to share, plus [general instructions](prompts/instructions.md) and the [editable ranking rubric](prompts/job_evaluation.md).
3. Select a vacancy and supply the [CV drafting instructions](prompts/cv_generation.md) and [LaTeX reference](templates/harvard_reference.tex). Review the evidence and compile the returned document locally with `pdflatex -no-shell-escape your_cv.tex`. Follow the copied application URL to apply manually.

The layout is inspired by Harvard's single-column bullet-point résumé template. [Harvard Mignone Center for Career Success](https://careerservices.fas.harvard.edu/resources/bullet-point-resume-template/).

## Access, privacy and known limits

Enable a JobSpy board only after confirming applicable authorization and terms. Upstream empty results can be inconclusive. Dates and employment or location fields can be incomplete, especially in international searches. Job links can require a candidate account or expire after retrieval. See the source matrix for JobSpy limitations and provider restrictions.

Keep generated files and personal data under the ignored `data/` tree. Use `*.local.json` for private config copies. Keep personal evidence URLs, candidate documents, credentials and real postings out of commits. Check sharing and redistribution rights before sending downloaded descriptions to an external service or publishing them. Public examples are synthetic.

Future work includes employer-approved Mexico feeds, broader structured location coverage, and more provider-specific matching for cross-posted vacancies. The data contract and design details are in [the schema](docs/data_schema.md) and [architecture notes](docs/architecture.md).
