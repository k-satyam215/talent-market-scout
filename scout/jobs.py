from html import unescape
import math
import re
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


class Jobicy:
    name = "Jobicy public API (remote jobs, seven-day feed)"
    max_days = 7
    geography = {"us": "usa", "gb": "uk", "ca": "canada", "au": "australia", "in": "apac"}

    def __init__(self, client: httpx.Client, sleep: Callable[[float], None] = time.sleep):
        self.client = client
        self.cache = {}
        self.sleep = sleep

    def search(self, request: Request, title: str, days: int, page: int):
        cache_key = request.country, title, page
        if cache_key in self.cache:
            return self.cache[cache_key][0]
        params = {"count": 25, "tag": title, "order": "match",
                  "geo": self.geography[request.country] + ",anywhere"}
        if page > 1:
            previous = self.cache.get((request.country, title, page - 1))
            if previous is None or not previous[1]:
                return []
            params["cursor"] = previous[1]
        response = self.fetch_page(params)
        try:
            payload = response.json()
            rows = payload["jobs"]
            if not isinstance(rows, list) or payload.get("success") is False:
                raise TypeError
        except (ValueError, KeyError, TypeError):
            raise JobsUnavailable("Jobicy returned an invalid response.") from None

        postings = [normalize_jobicy(row) for row in rows
                    if isinstance(row, dict) and row.get("id") and row.get("jobTitle")]
        cursor = payload.get("nextCursor")
        self.cache[cache_key] = postings, cursor if isinstance(cursor, str) else None
        return postings


    def fetch_page(self, params):
        for attempt in range(3):
            delay = 0.5 * 2**attempt
            try:
                response = self.client.get("https://jobicy.com/api/jobs", params=params, timeout=15)
            except httpx.RequestError:
                reason = "network error or timeout"
            else:
                if response.status_code == 200:
                    return response
                status = response.status_code
                reason = f"HTTP {status}"
                if status != 429 and not 500 <= status < 600:
                    break
                retry_after = amount(response.headers.get("Retry-After"))
                if retry_after is not None:
                    if retry_after > 5:
                        break
                    delay = retry_after
            if attempt < 2:
                self.sleep(delay)
        raise JobsUnavailable(f"Jobicy search failed ({reason}).") from None


def normalize_jobicy(row):
    period = {"yearly": "year", "monthly": "month", "hourly": "hour"}.get(
        str(row.get("salaryPeriod", "")).lower(), "unknown"
    )
    currency = row.get("salaryCurrency")
    excerpt = str(row.get("jobExcerpt") or row.get("jobDescription") or "")
    readable = " ".join(unescape(re.sub(r"<[^>]+>", " ", excerpt)).split())
    job_types = row.get("jobTypeSlugs")
    return Posting(
        id=str(row["id"]), title=str(row["jobTitle"])[:200],
        employer=str(row.get("companyName") or "")[:160],
        location=str(row.get("jobGeo") or "")[:160],
        description=f"Remote listing. {readable}"[:1600], created=str(row.get("pubDate") or "")[:40],
        url=str(row.get("url") or ""), salary_min=amount(row.get("salaryMin")),
        salary_max=amount(row.get("salaryMax")), salary_period=period,
        salary_currency=currency.upper() if isinstance(currency, str) else "unknown",
        predicted=False, full_time=isinstance(job_types, list) and "full-time" in job_types,
    )
