"""CRM core objects + the audit table, scoped per tenant (org_id)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.db import Base


def new_id() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class TimestampMixin:
    """The unified business columns required by the platform contract."""

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    org_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    site_id: Mapped[str] = mapped_column(String(36), nullable=False, default="site-default")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, default=None)


class Company(TimestampMixin, Base):
    """A member enterprise. `credit_code` is the social credit identifier."""

    __tablename__ = "companies"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    credit_code: Mapped[str] = mapped_column(String(32), nullable=False)
    province: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    industry: Mapped[str] = mapped_column(String(32), nullable=False, default="")

    __table_args__ = (Index("ix_companies_org_credit", "org_id", "credit_code"),)


class Contact(TimestampMixin, Base):
    """A person, optionally attached to a company. `merged_into_id` marks a loser."""

    __tablename__ = "contacts"

    company_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    merged_into_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    merged_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (Index("ix_contacts_org_phone", "org_id", "phone"),)


class Interaction(TimestampMixin, Base):
    """One touch point (call / visit / message) belonging to a contact."""

    __tablename__ = "interactions"

    contact_id: Mapped[str] = mapped_column(String(36), ForeignKey("contacts.id"), nullable=False)
    company_id: Mapped[str | None] = mapped_column(String(36), nullable=False, default="")
    channel: Mapped[str] = mapped_column(String(24), nullable=False, default="call")
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")

    __table_args__ = (Index("ix_interactions_contact", "contact_id"),)


class Tag(TimestampMixin, Base):
    """A reusable label inside the tenant."""

    __tablename__ = "tags"

    name: Mapped[str] = mapped_column(String(64), nullable=False)
    color: Mapped[str] = mapped_column(String(16), nullable=False, default="#8B8B8B")


class ContactTag(Base):
    """Join row between a contact and a tag (no soft delete: rows are moved)."""

    __tablename__ = "contact_tags"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    org_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    contact_id: Mapped[str] = mapped_column(String(36), ForeignKey("contacts.id"), nullable=False)
    tag_id: Mapped[str] = mapped_column(String(36), ForeignKey("tags.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)

    __table_args__ = (Index("ix_contact_tags_contact", "contact_id"),)


class ActivitySignup(TimestampMixin, Base):
    """An event registration made by a contact."""

    __tablename__ = "activity_signups"

    contact_id: Mapped[str] = mapped_column(String(36), ForeignKey("contacts.id"), nullable=False)
    activity_name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="registered")

    __table_args__ = (Index("ix_activity_signups_contact", "contact_id"),)


class AuditLog(Base):
    """Append-only audit trail. Merge rows carry the actor and both contact ids."""

    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    org_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    site_id: Mapped[str] = mapped_column(String(36), nullable=False, default="site-default")
    action: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_name: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    target_type: Mapped[str] = mapped_column(String(32), nullable=False, default="contact")
    keep_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    merged_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    # Audit rows survive the soft delete of the object they describe.
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, default=None)
    is_deleted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


__all__ = [
    "ActivitySignup",
    "AuditLog",
    "Company",
    "Contact",
    "ContactTag",
    "Interaction",
    "Tag",
    "new_id",
    "utcnow",
]
