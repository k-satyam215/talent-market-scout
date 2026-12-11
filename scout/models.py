from typing import Literal

from pydantic import BaseModel, Field


class Request(BaseModel):
    role: str = Field(min_length=1, max_length=120)
    location: str = Field(min_length=1, max_length=120)
    country: Literal["us", "gb", "in", "ca", "au"]
    seniority: str = Field(default="", max_length=80)
    workplace: Literal["any", "remote", "hybrid", "on-site"] = "any"
    currency: Literal["USD", "GBP", "INR", "CAD", "AUD"] | None = None


class Intake(BaseModel):
    fields: list[Literal["role", "location"]] = Field(max_length=2)


class Plan(BaseModel):
    titles: list[str] = Field(min_length=1, max_length=4)
    days: int = Field(default=30, ge=7, le=45)
    target: int = Field(default=60, ge=10, le=250)


class Posting(BaseModel):
    id: str
    title: str
    employer: str = ""
    location: str = ""
    description: str = ""
    created: str = ""
    url: str = ""
    salary_min: float | None = None
    salary_max: float | None = None
    salary_period: Literal["year", "month", "hour", "unknown"] = "unknown"
    salary_currency: str | None = None
    predicted: bool = True
    full_time: bool = False


class Finding(BaseModel):
    id: str
    relevant: bool
    skills: list[str] = Field(max_length=15)


class Batch(BaseModel):
    findings: list[Finding]


class Narrative(BaseModel):
    # The model never authors statistics, salary ranges or outlook labels.
    summary_sentences: list[str] = Field(min_length=2, max_length=3)


class Insight(BaseModel):
    finding: str
    confidence: Literal["High", "Medium", "Low"]
    postings: int
    evidence_ids: list[str]


class Brief(BaseModel):
    role: str
    location: str
    source: str
    summary: str
    insights: list[Insight]
    recommendations: dict
    outlook: Literal["Favourable", "Competitive", "Hard to fill"]
    outlook_reason: str
    run_notes: dict
    evidence: list[Posting]
