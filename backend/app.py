"""ASGI entry point for the loop-1 stub (CRM + AUDIT)."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse

from backend import db
from backend.routers import audit as audit_router
from backend.routers import companies as company_router
from backend.routers import contacts as contact_router

UI = Path(__file__).resolve().parent / "web" / "index.html"


def create_app(with_ui: bool = True) -> FastAPI:
    application = FastAPI(
        title="Loop 1 duplicate detection & contact merge (stub)",
        version="1.0.0",
        description="Stand-in for S2-CRM and S2-AUDIT endpoints used by the end-to-end suite.",
    )
    application.include_router(company_router.router)
    application.include_router(contact_router.router)
    application.include_router(audit_router.router)

    @application.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok", "database": db.database_url().split(":")[0]}

    @application.get("/crm/companies/new", response_class=HTMLResponse)
    @application.get("/crm/companies/{company_id}", response_class=HTMLResponse)
    def company_page(company_id: str = "") -> HTMLResponse:
        """The enterprise detail page the duplicate dialog links to."""
        return HTMLResponse(UI.read_text(encoding="utf-8"))

    @application.get("/crm/contacts", response_class=HTMLResponse)
    def contact_page() -> HTMLResponse:
        return HTMLResponse(UI.read_text(encoding="utf-8"))

    return application


app = create_app()
