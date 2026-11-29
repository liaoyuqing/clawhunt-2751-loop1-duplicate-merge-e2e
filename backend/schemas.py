"""Request / response models for the stubbed CRM and AUDIT endpoints."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class CompanyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    credit_code: str = Field(min_length=1, max_length=32)
    province: str = ""
    industry: str = ""
    confirmed_duplicate: bool = False


class CompanyOut(BaseModel):
    id: str
    name: str
    credit_code: str
    org_id: str
    deleted_at: str | None = None


class DuplicateSummary(BaseModel):
    id: str
    name: str
    credit_code: str
    href: str


class CheckResult(BaseModel):
    level: Literal["none", "blocking", "suspected"]
    matches: list[DuplicateSummary] = Field(default_factory=list)
    message: str = ""


class ContactCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    phone: str = Field(min_length=5, max_length=32)
    company_id: str | None = None
    title: str = ""


class ContactOut(BaseModel):
    id: str
    name: str
    phone: str
    company_id: str | None = None
    org_id: str
    deleted_at: str | None = None
    merged_into_id: str | None = None
    tags: list[str] = Field(default_factory=list)


class TimelineOut(BaseModel):
    """Everything the kept contact inherited after a merge."""

    contact_id: str
    interactions: list[dict[str, Any]] = Field(default_factory=list)
    activity_signups: list[dict[str, Any]] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class MergeRequest(BaseModel):
    keep_id: str
    merge_id: str


class MergeResult(BaseModel):
    keep_id: str
    merged_id: str
    movements: dict[str, int]
    merged_deleted_at: str
    audit_id: str


class AuditOut(BaseModel):
    id: str
    action: str
    actor_id: str
    keep_id: str | None = None
    merged_id: str | None = None
    created_at: str
    payload: dict[str, Any] = Field(default_factory=dict)
