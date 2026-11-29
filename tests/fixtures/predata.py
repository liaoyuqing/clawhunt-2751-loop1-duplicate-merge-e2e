"""Fictional seed data for loop 1 (companies, contacts, interactions, tags, signups).

Everything here is invented: names end with 「示例」, credit codes start with `91340000`,
phone numbers use the unassigned 138-0000-xxxx block, and no value refers to a real person,
company or tenant.
"""
from __future__ import annotations

from sqlalchemy import select

from backend.db import session_factory
from backend.models import ActivitySignup, Company, Contact, ContactTag, Interaction, Tag

COMPANY_NAME = "示例甲科技有限公司"
COMPANY_CREDIT = "91340000MA2XDEMO1A"
SIMILAR_NAME = "示例甲科技公司"
OTHER_CREDIT = "91340000MA2XDEMO2B"

KEEP_PHONE = "13800000021"
LOSER_PHONE = "13800000021"
PLAIN_PHONE = "13800000031"

TAG_NAMES = ("示例标签甲", "示例标签乙")


def make_company(client, name: str = COMPANY_NAME, credit_code: str = COMPANY_CREDIT, **extra) -> dict:
    response = client.post("/api/crm/companies", json={"name": name, "credit_code": credit_code, **extra})
    assert response.status_code == 201, response.text
    return response.json()


def make_contact(client, name: str, phone: str, company_id: str | None = None) -> dict:
    payload = {"name": name, "phone": phone}
    if company_id:
        payload["company_id"] = company_id
    response = client.post("/api/crm/contacts", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _session():
    return session_factory()()


def attach_interactions(contact_id: str, summaries: list[str], org_id: str) -> int:
    """Loop-1 has no UI for interactions yet, so they are seeded at the service layer."""
    with _session() as db:
        for index, text in enumerate(summaries, start=1):
            db.add(
                Interaction(
                    org_id=org_id,
                    contact_id=contact_id,
                    channel="call" if index % 2 else "visit",
                    summary=text,
                    created_by="seed",
                )
            )
        db.commit()
    return len(summaries)


def attach_tags(contact_id: str, names: tuple[str, ...], org_id: str) -> list[str]:
    created: list[str] = []
    with _session() as db:
        for name in names:
            tag = db.scalars(select(Tag).where(Tag.org_id == org_id, Tag.name == name)).first()
            if tag is None:
                tag = Tag(org_id=org_id, name=name, created_by="seed")
                db.add(tag)
                db.flush()
            db.add(ContactTag(org_id=org_id, contact_id=contact_id, tag_id=tag.id))
            created.append(name)
        db.commit()
    return created


def attach_signups(contact_id: str, activity_names: list[str], org_id: str) -> int:
    with _session() as db:
        for name in activity_names:
            db.add(
                ActivitySignup(
                    org_id=org_id,
                    contact_id=contact_id,
                    activity_name=name,
                    status="registered",
                    created_by="seed",
                )
            )
        db.commit()
    return len(activity_names)


def seed_step_one_and_two(client, org_id: str) -> dict:
    """The prerequisite of steps 1 and 2: one company with a contact, 3 interactions, 2 tags."""
    company = make_company(client)
    contact = make_contact(client, "示例联系人甲", "13800000011", company["id"])
    attach_interactions(contact["id"], ["首次电话沟通", "上门拜访", "资料补全"], org_id)
    attach_tags(contact["id"], TAG_NAMES, org_id)
    return {"company": company, "contact": contact}


def seed_merge_pair(client, org_id: str) -> dict:
    """Step 3 prerequisite: two contacts sharing a phone number.

    The kept contact carries 3 interactions / 2 tags / 1 signup, the losing one carries
    2 interactions / 1 tag / 1 signup, so the merge sums are 5 / 3 / 2.
    """
    keep = make_contact(client, "示例联系人甲", KEEP_PHONE)
    loser = make_contact(client, "示例联系人乙", LOSER_PHONE)
    plain = make_contact(client, "示例联系人丙", PLAIN_PHONE)
    attach_interactions(keep["id"], ["保留方通话一", "保留方拜访二", "保留方通话三"], org_id)
    attach_interactions(loser["id"], ["被合并方通话一", "被合并方拜访二"], org_id)
    attach_tags(keep["id"], TAG_NAMES, org_id)
    attach_tags(loser["id"], ("示例标签丙",), org_id)
    attach_signups(keep["id"], ["示例活动甲"], org_id)
    attach_signups(loser["id"], ["示例活动乙"], org_id)
    return {"keep": keep, "loser": loser, "plain": plain}


def counts_via_api(client, contact_id: str) -> dict:
    """Read the live counts back through the HTTP surface (not the ORM)."""
    timeline = client.get(f"/api/crm/contacts/{contact_id}/timeline").json()
    return {
        "interactions": len(timeline["interactions"]),
        "activity_signups": len(timeline["activity_signups"]),
        "tags": len(timeline["tags"]),
    }
