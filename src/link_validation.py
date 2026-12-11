"""Optional, bounded liveness checks for approved public ATS hosts."""
import time
from urllib.parse import urlsplit

import requests

ALLOWED_HOSTS = {"jobs.ashbyhq.com", "job-boards.greenhouse.io", "boards.greenhouse.io"}


def verify_links(jobs, session, limit):
    """Check up to limit distinct ATS URLs without following redirects."""
    outcomes = {}
    for job in jobs:
        for field in ("job_url", "application_url"):
            url = getattr(job, field)
            if not url:
                continue
            parts = urlsplit(url)
            if parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS or parts.port not in (None, 443):
                continue
            if url not in outcomes:
                if len(outcomes) >= limit:
                    continue
                if outcomes:
                    time.sleep(1)
                try:
                    with session.head(url, timeout=(5, 10), allow_redirects=False) as response:
                        status = response.status_code
                        if 200 <= status < 300:
                            result = "verified"
                        elif status == 410:
                            result = "expired"
                        elif status in {401, 403, 404, 429}:
                            result = "inaccessible"
                        else:
                            result = "unverified"
                        outcomes[url] = {"status": result, "http_status": status}
                except requests.RequestException as error:
                    outcomes[url] = {"status": "unverified", "error": str(error)}
            setattr(job, field + "_status", outcomes[url]["status"])
            if outcomes[url].get("http_status") in {401, 403, 429}:
                return outcomes
    return outcomes
