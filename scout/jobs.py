import math
import os
import time
from typing import Callable

import httpx

from .models import Posting, Request

CURRENCIES = {"us": "USD", "gb": "GBP", "in": "INR", "ca": "CAD", "au": "AUD"}


class JobsUnavailable(Exception):
    pass


def amount(value):
    try:
        number = float(value)
        return number if math.isfinite(number) and number > 0 else None
    except (TypeError, ValueError):
        return None


def display_name(value):
    return str(value.get("display_name") or "") if isinstance(value, dict) else ""


class Adzuna:
    name = "Adzuna live API"

    def __init__(self, client: httpx.Client, sleep: Callable = time.sleep):
        self.client = client
        self.sleep = sleep
        self.credentials = {key: os.getenv("ADZUNA_" + key.upper(), "")
                            for key in ("app_id", "app_key")}
        if not all(self.credentials.values()):
            raise ValueError("Set ADZUNA_APP_ID and ADZUNA_APP_KEY in .env.")

    def search(self, request: Request, title: str, days: int, page: int):
        params = {**self.credentials, "what": title, "where": request.location,
                  "results_per_page": 50, "max_days_old": days,
                  "sort_by": "date", "content-type": "application/json"}
        for attempt in range(3):
            try:
                response = self.client.get(
                    f"https://api.adzuna.com/v1/api/jobs/{request.country}/search/{page}",
                    params=params, timeout=12,
                )
            except httpx.RequestError:
                reason = "network error or timeout"
                delay = 0.5 * 2**attempt
            else:
                if response.status_code == 200:
                    try:
                        rows = response.json()["results"]
                        if not isinstance(rows, list):
                            raise TypeError
                    except (ValueError, KeyError, TypeError):
                        raise JobsUnavailable("Adzuna returned an invalid response.") from None
                    return [normalize(row) for row in rows
                            if isinstance(row, dict) and row.get("id") and row.get("title")]
                status = response.status_code
                reason = f"HTTP {status}"
                if status != 429 and not 500 <= status < 600:
                    break
                delay = min(amount(response.headers.get("Retry-After")) or 0.5 * 2**attempt, 5)
            if attempt < 2:
                self.sleep(delay)
        raise JobsUnavailable(f"Adzuna search failed ({reason}).") from None


def normalize(row):
    # Adzuna's normalized listing salary fields are annual local currency.
    return Posting(
        id=str(row["id"]), title=str(row["title"])[:200],
        employer=display_name(row.get("company"))[:160],
        location=display_name(row.get("location"))[:160],
        description=str(row.get("description") or "")[:1600],
        created=str(row.get("created") or "")[:40],
        url=str(row.get("redirect_url") or ""),
        salary_min=amount(row.get("salary_min")), salary_max=amount(row.get("salary_max")),
        salary_period="year", predicted=str(row.get("salary_is_predicted")) != "0",
        full_time=row.get("contract_time") == "full_time",
    )
