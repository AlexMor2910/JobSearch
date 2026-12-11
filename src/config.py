"""Load and validate user-editable JSON settings."""
import json
import re
from pathlib import Path

BOARDS = {"linkedin", "indeed", "glassdoor"}
SITEMAP_PROVIDERS = {"workday_sitemap", "successfactors_sitemap"}
PROVIDERS = {"ashby", "greenhouse"} | SITEMAP_PROVIDERS
TYPES = {"full_time", "part_time", "internship", "contract", "permanent", "temporary", "volunteer", "other"}
MODALITIES = {"remote", "hybrid", "on_site"}
RETRIEVAL_DEFAULTS = {
    "validation": {"max_discovered_urls": 10000, "max_detail_pages": 6, "max_requests": 8},
    "normal": {"max_discovered_urls": 10000, "max_detail_pages": 40, "max_requests": 42},
}


def retrieval_settings(config, company, key):
    mode = config.get("mode", "validation")
    defaults = dict(RETRIEVAL_DEFAULTS[mode])
    if mode == "validation":
        limit = company["provider_config"].get("detail_limit", defaults["max_detail_pages"])
        defaults.update(max_detail_pages=limit, max_requests=limit + 2)
    return {"prioritize_urls": True, **defaults, **config.get("retrieval", {}),
            **config.get("employer_retrieval", {}).get(key, {})}


def validate_budget(budget):
    require(isinstance(budget, dict) and budget.keys() <=
            {"max_discovered_urls", "max_detail_pages", "max_requests", "prioritize_urls"},
            "Invalid sitemap retrieval settings")
    for key, value in budget.items():
        require(type(value) is bool if key == "prioritize_urls" else
                type(value) is int and value >= (2 if key == "max_requests" else 1), f"Invalid {key}")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_object(path):
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    require(isinstance(data, dict), f"{path}: expected an object")
    return data


def string_list(value):
    return isinstance(value, list) and all(isinstance(item, str) and item.strip() for item in value)


def choices(settings, field, allowed):
    if field in settings:
        value = settings[field]
        require(string_list(value) and set(value) <= allowed, f"Invalid {field}")


def validate(config, catalog):
    companies = catalog.get("companies")
    require(isinstance(companies, dict) and companies, "Expected companies object")
    for key, company in companies.items():
        require(isinstance(company, dict) and all(isinstance(company.get(field), str) and company[field].strip()
                for field in ("name", "group", "career_url", "integration_status", "provider")), f"Invalid company {key}")
        require(type(company.get("enabled")) is bool, f"Invalid enabled flag for {key}")
        provider = company["provider"]
        if provider in {"ashby", "greenhouse", "workday_sitemap"}:
            board = company.get("provider_config", {})
            require(isinstance(board, dict) and isinstance(board.get("board"), str)
                    and re.fullmatch(r"[A-Za-z0-9_-]+", board["board"]), f"Invalid board slug for {key}")
        if provider in SITEMAP_PROVIDERS:
            settings = company.get("provider_config")
            require(isinstance(settings, dict), f"Invalid sitemap settings for {key}")
            host = settings.get("host")
            pattern = (r"[a-z0-9-]+\.wd[0-9]+\.myworkdayjobs\.com" if provider == "workday_sitemap"
                       else r"[a-z0-9-]+(?:\.[a-z0-9-]+)+")
            require(isinstance(host, str) and re.fullmatch(pattern, host), f"Invalid sitemap host for {key}")
            limit = settings.get("detail_limit", 8)
            require(type(limit) is int and 1 <= limit <= 30, f"Invalid detail_limit for {key}")

    require(config.get("mode", "validation") in ("validation", "normal"), "Invalid search mode")
    validate_budget(config.get("retrieval", {}))
    overrides = config.get("employer_retrieval", {})
    require(isinstance(overrides, dict) and overrides.keys() <= {key for key, item in companies.items()
            if item["provider"] in SITEMAP_PROVIDERS}, "Invalid employer retrieval overrides")
    for budget in overrides.values():
        validate_budget(budget)
    for field, allowed in (("job_boards", BOARDS), ("authorized_job_boards", BOARDS), ("companies", companies.keys()),
                           ("company_groups", {c["group"] for c in companies.values()})):
        switches = config.get(field, {})
        require(isinstance(switches, dict) and switches.keys() <= allowed
                and all(type(v) is bool for v in switches.values()), f"Invalid {field}")

    for field in ("preserve_raw", "fetch_board_descriptions"):
        require(type(config.get(field, False)) is bool, f"Invalid {field}")
    link_check_limit = config.get("link_check_limit", 0)
    require(type(link_check_limit) is int and 0 <= link_check_limit <= 50, "link_check_limit must be 0–50")
    require(isinstance(config.get("output_dir", "data/processed"), str)
            and config.get("output_dir", "data/processed").strip(), "Invalid output_dir")

    searches = config.get("searches")
    require(isinstance(searches, list) and searches, "Expected at least one search")
    identifiers = set()
    for search in searches:
        require(isinstance(search, dict), "Expected a search object")
        search_id = search.get("search_id")
        require(isinstance(search_id, str) and search_id.strip() and search_id not in identifiers,
                "Search IDs must be non-empty and unique")
        identifiers.add(search_id)
        unknown = search.keys() - {"search_id", "search_term", "country", "location", "remote_only", "work_modality",
                                  "employment_type", "hours_old", "results_per_source", "enabled_job_boards",
                                  "enabled_companies", "include_keywords", "exclude_keywords", "unknown_filters",
                                  "enabled", "max_results"}
        require(not unknown, f"{search_id}: unrecognized settings {sorted(unknown)}")
        require(type(search.get("enabled", True)) is bool, f"{search_id}: invalid enabled")
        if "max_results" in search:
            require(type(search["max_results"]) is int and search["max_results"] > 0, f"{search_id}: invalid max_results")
        for key in ("search_term", "country", "location"):
            val = search.get(key)
            require(val is None or isinstance(val, str) and val.strip(), f"{search_id}: invalid {key}")
        for key in ("results_per_source", "hours_old"):
            val = search.get(key, 30 if key == "results_per_source" else None)
            require(type(val) is int and 0 < val <= 876000 or key == "hours_old" and val is None, f"{search_id}: invalid {key}")
        require(type(search.get("remote_only", False)) is bool, f"{search_id}: invalid remote_only")
        require(search.get("employment_type") in (None, *TYPES), f"{search_id}: invalid employment_type")
        require(search.get("work_modality") in (None, *MODALITIES), f"{search_id}: invalid work_modality")
        require(not search.get("remote_only") or search.get("work_modality") in (None, "remote"),
                f"{search_id}: conflicting modality filters")
        require(search.get("unknown_filters", "exclude") in ("exclude", "include"), f"{search_id}: invalid unknown_filters")
        for key in ("include_keywords", "exclude_keywords"):
            require(string_list(search.get(key, [])), f"{search_id}: invalid {key}")
        choices(search, "enabled_job_boards", BOARDS)
        choices(search, "enabled_companies", companies.keys())
    return config, companies
