"""Contact list / detail / duplicate lookup / merge (S2-CRM stub, loop-1 scope)."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db import get_session
from backend.models import (
    ActivitySignup,
    AuditLog,
    Contact,
    ContactTag,
    Interaction,
    Tag,
    utcnow,
)
from backend.schemas import ContactCreate, ContactOut, MergeRequest, MergeResult, TimelineOut

router = APIRouter(prefix="/api/crm", tags=["crm"])


def _tag_names(db: Session, contact_id: str) -> list[str]:
    rows = db.execute(
        select(Tag.name)
        .join(ContactTag, ContactTag.tag_id == Tag.id)
        .where(ContactTag.contact_id == contact_id)
        .order_by(Tag.name)
    ).all()
    return [row[0] for row in rows]


def _out_row(db: Session, row: Contact) -> ContactOut:
    out = _out(row)
    out.tags = _tag_names(db, row.id)
    return out


def _out(row: Contact) -> ContactOut:
    return ContactOut(
        id=row.id,
        name=row.name,
        phone=row.phone,
        company_id=row.company_id,
        org_id=row.org_id,
        deleted_at=None if row.deleted_at is None else row.deleted_at.isoformat(),
        merged_into_id=row.merged_into_id,
    )


@router.get("/contacts", response_model=list[ContactOut])
def list_contacts(
    org_id: str = "org-demo",
    phone: str = "",
    include_merged: bool = False,
    db: Session = Depends(get_session),
) -> list[ContactOut]:
    """Live contacts only. A merged-away contact never shows up here."""
    stmt = select(Contact).where(Contact.org_id == org_id, Contact.deleted_at.is_(None))
    if not include_merged:
        stmt = stmt.where(Contact.merged_into_id.is_(None))
    if phone:
        stmt = stmt.where(Contact.phone == phone)
    rows = db.scalars(stmt.order_by(Contact.created_at)).all()
    return [_out_row(db, row) for row in rows]


@router.get("/contacts/duplicates", response_model=list[ContactOut])
def duplicate_contacts(
    phone: str,
    org_id: str = "org-demo",
    db: Session = Depends(get_session),
) -> list[ContactOut]:
    """Contacts already holding this phone number (merge candidates)."""
    rows = db.scalars(
        select(Contact).where(
            Contact.org_id == org_id,
            Contact.phone == phone,
            Contact.deleted_at.is_(None),
            Contact.merged_into_id.is_(None),
        )
    ).all()
    return [_out_row(db, row) for row in rows]


@router.post("/contacts", response_model=ContactOut, status_code=201)
def create_contact(payload: ContactCreate, org_id: str = "org-demo", db: Session = Depends(get_session)):
    """Create a contact. A repeated phone number is reported, never silently merged."""
    row = Contact(
        org_id=org_id,
        name=payload.name,
        phone=payload.phone,
        company_id=payload.company_id,
        title=payload.title,
        created_by="user-sales-1",
    )
    db.add(row)
    db.flush()
    duplicates = db.scalars(
        select(Contact).where(
            Contact.org_id == org_id,
            Contact.phone == payload.phone,
            Contact.deleted_at.is_(None),
            Contact.merged_into_id.is_(None),
            Contact.id != row.id,
        )
    ).all()
    db.add(
        AuditLog(
            org_id=org_id,
            action="contact.create",
            actor_id="user-sales-1",
            actor_name="业务员一号",
            keep_id=row.id,
            detail=json.dumps({"duplicates": len(duplicates)}, ensure_ascii=False),
        )
    )
    db.commit()
    return _out_row(db, row)


@router.get("/contacts/{contact_id}/timeline", response_model=TimelineOut)
def contact_timeline(contact_id: str, db: Session = Depends(get_session)) -> TimelineOut:
    """Interactions, activity signups and tags that now hang off this contact."""
    row = db.get(Contact, contact_id)
    if row is None or row.deleted_at is not None:
        raise HTTPException(status_code=404, detail={"code": "contact_not_found"})
    interactions = db.scalars(
        select(Interaction).where(Interaction.contact_id == contact_id).order_by(Interaction.created_at)
    ).all()
    signups = db.scalars(
        select(ActivitySignup).where(ActivitySignup.contact_id == contact_id).order_by(ActivitySignup.created_at)
    ).all()
    return TimelineOut(
        contact_id=contact_id,
        interactions=[
            {"id": item.id, "channel": item.channel, "summary": item.summary} for item in interactions
        ],
        activity_signups=[
            {"id": item.id, "activity_name": item.activity_name, "status": item.status} for item in signups
        ],
        tags=_tag_names(db, contact_id),
    )


@router.get("/contacts/{contact_id}")
def read_contact(contact_id: str, db: Session = Depends(get_session)):
    """A merged-away (soft deleted) contact answers 410 with a tombstone body."""
    row = db.get(Contact, contact_id)
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "contact_not_found"})
    if row.deleted_at is not None:
        raise HTTPException(
            status_code=410,
            detail={
                "code": "contact_deleted",
                "id": row.id,
                "deleted_at": row.deleted_at.isoformat(),
                "merged_into_id": row.merged_into_id,
            },
        )
    return _out_row(db, row)


@router.post("/contacts/merge", response_model=MergeResult)
def merge_contacts(payload: MergeRequest, org_id: str = "org-demo", db: Session = Depends(get_session)):
    """Move every child row from the losing contact to the kept one, then soft delete."""
    if payload.keep_id == payload.merge_id:
        raise HTTPException(status_code=422, detail={"code": "merge_into_itself"})
    keep = db.get(Contact, payload.keep_id)
    loser = db.get(Contact, payload.merge_id)
    if keep is None or keep.deleted_at is not None or keep.org_id != org_id:
        raise HTTPException(status_code=404, detail={"code": "keep_not_found"})
    if loser is None or loser.deleted_at is not None or loser.org_id != org_id:
        raise HTTPException(status_code=404, detail={"code": "merge_not_found"})

    interactions = db.scalars(select(Interaction).where(Interaction.contact_id == loser.id)).all()
    for row in interactions:
        row.contact_id = keep.id

    signups = db.scalars(select(ActivitySignup).where(ActivitySignup.contact_id == loser.id)).all()
    for row in signups:
        row.contact_id = keep.id

    keep_tag_ids = {
        row.tag_id
        for row in db.scalars(select(ContactTag).where(ContactTag.contact_id == keep.id)).all()
    }
    loser_links = db.scalars(select(ContactTag).where(ContactTag.contact_id == loser.id)).all()
    moved_tags = 0
    for link in loser_links:
        if link.tag_id in keep_tag_ids:
            db.delete(link)
        else:
            link.contact_id = keep.id
            keep_tag_ids.add(link.tag_id)
            moved_tags += 1

    loser.deleted_at = utcnow()
    loser.merged_into_id = keep.id
    loser.updated_at = loser.deleted_at

    audit = AuditLog(
        org_id=org_id,
        action="contact.merge",
        actor_id="user-sales-1",
        actor_name="业务员一号",
        target_type="contact",
        keep_id=keep.id,
        merged_id=loser.id,
        detail=json.dumps(
            {
                "interactions_moved": len(interactions),
                "signups_moved": len(signups),
                "tags_moved": moved_tags,
            },
            ensure_ascii=False,
        ),
    )
    db.add(audit)
    db.commit()

    return MergeResult(
        keep_id=keep.id,
        merged_id=loser.id,
        movements={
            "interactions": len(interactions),
            "activity_signups": len(signups),
            "tags": moved_tags,
        },
        merged_deleted_at=loser.deleted_at.isoformat(),
        audit_id=audit.id,
    )