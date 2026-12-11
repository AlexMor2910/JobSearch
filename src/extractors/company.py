"""Fetch complete board snapshots using documented posting APIs."""
import time

import requests

ENDPOINTS = {
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{}",
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{}/jobs",
}


def fetch_company(company, session):
    """Return the provider payload and HTTP status, with bounded transient retries."""
    provider = company["provider"]
    url = ENDPOINTS[provider].format(company["provider_config"]["board"])
    params = {"content": "true"} if provider == "greenhouse" else {}
    for attempt in range(3):
        try:
            response = session.get(url, params=params, timeout=(5, 35))
        except (requests.ConnectionError, requests.Timeout):
            if attempt == 2:
                raise
        else:
            if response.status_code not in {500, 502, 503, 504} or attempt == 2:
                response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, dict) or not isinstance(payload.get("jobs"), list):
                    raise ValueError(f"HTTP {response.status_code}: expected an object containing a jobs array")
                return payload, response.status_code
        time.sleep(2 ** attempt)
