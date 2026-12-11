"""Normalized structures shared by the ETL stages."""
from dataclasses import dataclass, field


@dataclass
class Location:
    city: str | None = None
    state: str | None = None
    country: str | None = None
    raw_location: str | None = None


@dataclass
class Salary:
    minimum: float | None = None
    maximum: float | None = None
    currency: str | None = None
    period: str | None = None


@dataclass
class Job:
    job_id: str
    source_job_id: str | None
    title: str
    company: str | None
    source: str
    source_type: str
    provider: str
    location: Location
    employment_type: str | None
    work_modality: str | None
    date_posted: str | None
    date_retrieved: str
    salary: Salary
    description: str | None
    description_status: str
    job_url: str | None
    application_url: str | None
    matched_searches: list[str] = field(default_factory=list)
    additional_sources: list[dict] = field(default_factory=list)
    additional_locations: list[Location] = field(default_factory=list)
    filter_uncertainties: dict[str, dict[str, list[str]]] = field(default_factory=dict)
    job_url_status: str | None = None
    application_url_status: str | None = None
