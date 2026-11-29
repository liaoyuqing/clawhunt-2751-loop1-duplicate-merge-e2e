"""Audit log query endpoint (S2-AUDIT stub, loop-1 scope)."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db import get_session
from backend.models import AuditLog
from backend.schemas import AuditOut

router = APIRouter(prefix="/api/audit", tags=["audit"])


def _out(row: AuditLog) -> AuditOut:
    return AuditOut(
        id=row.id,
        action=row.action,
        actor_id=row.actor_id,
        keep_id=row.keep_id,
        merged_id=row.merged_id,
        created_at=row.created_at.isoformat(),
        payload={"actor_name": row.actor_name, "detail": json.loads(row.detail or "{}")},
    )


@router.get("/logs", response_model=list[AuditOut])
def list_logs(
    action: str = "",
    org_id: str = "org-demo",
    keep_id: str = "",
    merged_id: str = "",
    db: Session = Depends(get_session),
) -> list[AuditOut]:
    """Audit rows are never filtered by the soft delete of their subject."""
    stmt = select(AuditLog).where(AuditLog.org_id == org_id, AuditLog.is_deleted.is_(False))
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if keep_id:
        stmt = stmt.where(AuditLog.keep_id == keep_id)
    if merged_id:
        stmt = stmt.where(AuditLog.merged_id == merged_id)
    rows = db.scalars(stmt.order_by(AuditLog.created_at)).all()
    return [_out(row) for row in rows]


@router.get("/actions", response_model=list[str])
def list_actions(org_id: str = "org-demo", db: Session = Depends(get_session)) -> list[str]:
    """Distinct action names recorded for the tenant (handy for the regression diff)."""
    rows = db.execute(
        select(AuditLog.action).where(AuditLog.org_id == org_id).distinct().order_by(AuditLog.action)
    ).all()
    return [row[0] for row in rows]


@router.get("/logs/{log_id}", response_model=AuditOut)
def read_log(log_id: str, db: Session = Depends(get_session)):
    row = db.get(AuditLog, log_id)
    if row is None or row.is_deleted:
        raise HTTPException(status_code=404, detail={"code": "audit_not_found"})
    return _out(row)
