"""Enterprise create / dedupe check endpoints (S2-CRM stub, loop-1 scope)."""
from __future__ import annotations

import json
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db import get_session
from backend.models import AuditLog, Company, utcnow
from backend.schemas import CheckResult, CompanyCreate, CompanyOut, DuplicateSummary

router = APIRouter(prefix="/api/crm", tags=["crm"])

SUFFIXES = ("有限公司", "有限责任公司", "股份有限公司", "公司")


def _norm_name(raw: str) -> str:
    """Strip legal suffixes, punctuation and spacing before comparing names."""
    text = "".join(ch for ch in raw if not ch.isspace())
    for suffix in SUFFIXES:
        if text.endswith(suffix):
            return text[: -len(suffix)]
    return text


def _href(company_id: str) -> str:
    return f"/crm/companies/{company_id}"


def _summary(row: Company) -> DuplicateSummary:
    return DuplicateSummary(id=row.id, name=row.name, credit_code=row.credit_code, href=_href(row.id))


@router.get("/companies/check", response_model=CheckResult)
def check_company(
    credit_code: str = "",
    name: str = "",
    org_id: str = "org-demo",
    db: Session = Depends(get_session),
) -> CheckResult:
    """Two rule tiers: same credit code blocks, a similar name only warns."""
    if credit_code:
        exact = db.scalars(
            select(Company).where(
                Company.org_id == org_id,
                Company.credit_code == credit_code,
                Company.deleted_at.is_(None),
            )
        ).all()
        if exact:
            first = exact[0]
            return CheckResult(
                level="blocking",
                matches=[_summary(row) for row in exact],
                message=(f"该企业已存在：{first.name}（统一社会信用代码相同），不允许重复保存。"),
            )
    if name:
        wanted = _norm_name(name)
        rows = db.scalars(
            select(Company).where(Company.org_id == org_id, Company.deleted_at.is_(None))
        ).all()
        similar = [row for row in rows if _norm_name(row.name) == wanted]
        if similar:
            return CheckResult(
                level="suspected",
                matches=[_summary(row) for row in similar],
                message="疑似重复：名称与已有企业相近，确认后可继续保存。",
            )
    return CheckResult(level="none", matches=[], message="")


@router.post("/companies", response_model=CompanyOut, status_code=201)
def create_company(payload: CompanyCreate, org_id: str = "org-demo", db: Session = Depends(get_session)):
    """Create the enterprise. A blocking duplicate is refused unless confirmed."""
    clash = db.scalars(
        select(Company).where(
            Company.org_id == org_id,
            Company.credit_code == payload.credit_code,
            Company.deleted_at.is_(None),
        )
    ).first()
    if clash is not None and not payload.confirmed_duplicate:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "duplicate_credit_code",
                "message": "该企业已存在，不允许保存。",
                "existing": {"id": clash.id, "name": clash.name, "href": _href(clash.id)},
            },
        )
    row = Company(
        org_id=org_id,
        name=payload.name,
        credit_code=payload.credit_code,
        province=payload.province,
        industry=payload.industry,
    )
    db.add(row)
    db.flush()
    db.add(
        AuditLog(
            org_id=org_id,
            action="company.create",
            actor_id="user-sales-1",
            actor_name="业务员一号",
            target_type="company",
            detail=json.dumps({"name": row.name, "credit_code": row.credit_code}, ensure_ascii=False),
        )
    )
    db.commit()
    return CompanyOut(
        id=row.id,
        name=row.name,
        credit_code=row.credit_code,
        org_id=row.org_id,
        deleted_at=None,
    )


@router.get("/companies", response_model=list[CompanyOut])
def list_companies(org_id: str = "org-demo", db: Session = Depends(get_session)) -> list[CompanyOut]:
    """Every live enterprise in the tenant (used to prove nothing was created)."""
    rows = db.scalars(
        select(Company).where(Company.org_id == org_id, Company.deleted_at.is_(None)).order_by(Company.created_at)
    ).all()
    return [
        CompanyOut(
            id=row.id,
            name=row.name,
            credit_code=row.credit_code,
            org_id=row.org_id,
            deleted_at=_iso(row.deleted_at),
        )
        for row in rows
    ]


@router.get("/companies/{company_id}", response_model=CompanyOut)
def read_company(company_id: str, db: Session = Depends(get_session)):
    row = db.get(Company, company_id)
    if row is None or row.deleted_at is not None:
        raise HTTPException(status_code=404, detail={"code": "company_not_found"})
    return CompanyOut(
        id=row.id,
        name=row.name,
        credit_code=row.credit_code,
        org_id=row.org_id,
        deleted_at=_iso(row.deleted_at),
    )


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()
