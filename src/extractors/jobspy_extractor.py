"""Use JobSpy for a single explicitly authorized board and search."""
import json
import logging


class CaptureWarnings(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.messages = []

    def emit(self, record):
        self.messages.append(record.getMessage())


def fetch_board(board, search, descriptions):
    from jobspy import scrape_jobs

    options = {
        "site_name": [board],
        "search_term": search.get("search_term"),
        "location": search.get("location") or search.get("country"),
        "results_wanted": search.get("results_per_source", 30),
        "fetch_description": descriptions,
        "description_format": "html",
        "verbose": 1,
    }
    if board == "linkedin" and search.get("location") and search.get("country"):
        if search["country"].casefold() not in search["location"].casefold():
            options["location"] = f"{search['location']}, {search['country']}"
    if board in {"indeed", "glassdoor"} and search.get("country"):
        options["country_indeed"] = search["country"]
    if board in {"linkedin", "indeed"} and search.get("hours_old") is not None:
        options["hours_old"] = search["hours_old"]
    warning_capture = CaptureWarnings()
    logger = logging.getLogger("jobspy")
    logger.addHandler(warning_capture)
    try:
        frame = scrape_jobs(**options)
        if not frame.empty and not {"id", "title", "job_url"} <= set(frame.columns):
            raise ValueError("JobSpy returned an unexpected posting schema")
        # JSON conversion handles pandas NaN, NaT, and native scalar types.
        rows = json.loads(frame.to_json(orient="records", date_format="iso"))
        return rows, warning_capture.messages
    finally:
        logger.removeHandler(warning_capture)
