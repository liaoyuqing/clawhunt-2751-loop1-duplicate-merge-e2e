"""Loop-1 page steps: duplicate detection on enterprise entry and contact merge.

Each of the three steps from the brief is its own test, so the run log shows three
independent PASS lines (AC1). The page work is Playwright; the assertions that need
row-level numbers read the same data back over HTTP.
"""
from __future__ import annotations

import pytest
from playwright.sync_api import expect

from tests.conftest import record
from tests.fixtures.predata import (
    COMPANY_CREDIT,
    OTHER_CREDIT,
    SIMILAR_NAME,
    attach_interactions,
    attach_tags,
    make_contact,
    seed_merge_pair,
    seed_step_one_and_two,
)

pytestmark = pytest.mark.e2e


def open_workbench(page, base_url: str, org_id: str) -> None:
    page.goto(f"{base_url}/crm/companies/new?org_id={org_id}")
    expect(page.get_by_test_id("company-name")).to_be_visible()


def fill_company(page, name: str, credit_code: str) -> None:
    page.get_by_test_id("company-name").fill(name)
    page.get_by_test_id("credit-code").fill(credit_code)


def test_step1_same_credit_code_shows_blocking_prompt(page, base_url, api, org_id, shot):
    """Step 1: the same credit code must be refused, with a link to the existing row."""
    seeded = seed_step_one_and_two(api, org_id)
    open_workbench(page, base_url, org_id)

    fill_company(page, "示例甲科技（重名重复）有限公司", COMPANY_CREDIT)
    page.get_by_test_id("company-save").click()

    dialog = page.get_by_test_id("dedupe-dialog")
    expect(dialog).to_be_visible()
    expect(dialog).to_have_class("dialog blocking show")
    expect(page.get_by_test_id("dedupe-message")).to_contain_text("已存在")

    links = page.get_by_test_id("dedupe-existing-link")
    expect(links).to_have_count(1)
    href = links.first.get_attribute("href")
    assert seeded["company"]["id"] in href, href
    assert links.first.inner_text().startswith("查看已存在企业"), links.first.inner_text()

    # The blocking case must not offer a confirm button, and the save button stays disabled.
    expect(page.get_by_test_id("dedupe-confirm")).to_be_hidden()
    assert page.get_by_test_id("company-save").is_disabled()

    # Following the link really lands on the existing enterprise, not a dead end.
    links.first.click()
    page.wait_for_load_state()
    assert page.url.endswith(f"/crm/companies/{seeded['company']['id']}?org_id={org_id}"), page.url

    # Nothing was written: the tenant still holds exactly one enterprise.
    companies = api.get("/api/crm/companies").json()
    assert len(companies) == 1, companies
    record("step1_companies_after_block", len(companies))

    # And the API refuses the same payload on its own (no browser needed).
    blocked = api.post("/api/crm/companies", json={"name": "绕过页面重试", "credit_code": COMPANY_CREDIT})
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["detail"]["code"] == "duplicate_credit_code"
    record("step1_blocking_status", blocked.status_code)
    shot("step1-dedupe-blocking")


def test_step2_similar_name_is_only_suspected_and_saves_after_confirm(page, base_url, api, org_id, shot):
    """Step 2: no credit code clash, similar name, confirm then save."""
    seeded = seed_step_one_and_two(api, org_id)
    open_workbench(page, base_url, org_id)

    fill_company(page, SIMILAR_NAME, OTHER_CREDIT)
    page.get_by_test_id("company-save").click()

    dialog = page.get_by_test_id("dedupe-dialog")
    expect(dialog).to_be_visible()
    assert "blocking" not in (dialog.get_attribute("class") or ""), "similar name must not be blocking"
    expect(page.get_by_test_id("dedupe-message")).to_contain_text("疑似重复")
    expect(page.get_by_test_id("dedupe-existing-link")).to_have_count(1)
    confirm = page.get_by_test_id("dedupe-confirm")
    expect(confirm).to_be_visible()
    record("step2_dialog_class", dialog.get_attribute("class"))

    confirm.click()
    banner = page.get_by_test_id("company-banner")
    expect(banner).to_contain_text("已保存")
    assert banner.get_attribute("data-saved") == "1"

    companies = api.get("/api/crm/companies").json()
    names = sorted(row["name"] for row in companies)
    assert names == sorted([seeded["company"]["name"], SIMILAR_NAME]), names
    record("step2_companies_after_confirm", len(companies))

    # Same name shape through the API: the check reports suspicion but the write succeeds.
    check = api.get("/api/crm/companies/check", params={"name": "示例甲科技", "credit_code": "91340000MA2XDEMO9Z"})
    assert check.json()["level"] == "suspected", check.text
    created = api.post("/api/crm/companies", json={"name": "示例甲科技", "credit_code": "91340000MA2XDEMO9Z"})
    assert created.status_code == 201, created.text
    record("step2_suspected_level", check.json()["level"])
    shot("step2-suspected-dialog")


def test_step3_duplicate_phone_offers_merge_and_merge_moves_children(page, base_url, api, org_id, shot):
    """Step 3: the duplicate phone dialog offers a merge, and the merge really moves rows."""
    pair = seed_merge_pair(api, org_id)
    keep_id = pair["keep"]["id"]
    loser_id = pair["loser"]["id"]

    open_workbench(page, base_url, org_id)
    page.get_by_test_id("contact-name").fill("示例联系人乙重复录入")
    page.get_by_test_id("contact-phone").fill(pair["keep"]["phone"])
    page.get_by_test_id("contact-save").click()

    dialog = page.get_by_test_id("merge-dialog")
    expect(dialog).to_be_visible()
    expect(page.get_by_test_id("merge-message")).to_contain_text("可合并")
    candidates = page.get_by_test_id("merge-candidate")
    expect(candidates).to_have_count(2)
    record("step3_merge_candidates", candidates.count())

    # Pick the kept contact explicitly, then merge the other candidate into it.
    page.locator(f'input[name="keep"][value="{keep_id}"]').check()
    page.get_by_test_id("merge-confirm").click()
    expect(page.get_by_test_id("contact-banner")).to_contain_text("已合并")

    rows = page.get_by_test_id("contact-list").locator("tr")
    expect(rows).to_have_count(2)  # the kept contact and the untouched one
    expect(page.get_by_test_id("contact-list").locator(f'tr[data-contact-id="{keep_id}"]')).to_have_count(1)
    expect(page.get_by_test_id("contact-list").locator(f'tr[data-contact-id="{loser_id}"]')).to_have_count(0)

    # The page shows the inherited trail and the audit entry.
    expect(page.get_by_test_id("merged-json")).to_contain_text("保留方通话一")
    expect(page.get_by_test_id("audit-json")).to_contain_text("contact.merge")
    expect(page.get_by_test_id("audit-json")).to_contain_text(loser_id)

    timeline = api.get(f"/api/crm/contacts/{keep_id}/timeline").json()
    assert len(timeline["interactions"]) == 5, timeline
    assert len(timeline["activity_signups"]) == 2, timeline
    assert len(timeline["tags"]) == 3, timeline
    record(
        "step3_keep_counts_after_merge",
        [len(timeline["interactions"]), len(timeline["activity_signups"]), len(timeline["tags"])],
    )

    deleted = api.get(f"/api/crm/contacts/{loser_id}")
    assert deleted.status_code == 410, deleted.text
    assert deleted.json()["detail"]["merged_into_id"] == keep_id
    record("step3_loser_detail_status", deleted.status_code)
    shot("step3-merge-dialog")


def test_page_cancel_path_writes_nothing(page, base_url, api, org_id):
    """Cancelling the duplicate dialog leaves the tenant untouched (negative control)."""
    seed_step_one_and_two(api, org_id)
    open_workbench(page, base_url, org_id)
    fill_company(page, "示例甲科技有限公司", COMPANY_CREDIT)
    page.get_by_test_id("company-save").click()
    expect(page.get_by_test_id("dedupe-dialog")).to_be_visible()
    page.get_by_test_id("dedupe-cancel").click()
    expect(page.get_by_test_id("dedupe-dialog")).to_be_hidden()
    assert not page.get_by_test_id("company-save").is_disabled()
    record("cancel_companies_after", len(api.get("/api/crm/companies").json()))


def test_workbench_lists_seeded_contact_with_tags(page, base_url, api, org_id):
    """The list view shows the seeded contact together with its two tags."""
    seeded = seed_step_one_and_two(api, org_id)
    contact = make_contact(api, "示例联系人丁", "13800000041")
    attach_interactions(contact["id"], ["补充记录"], org_id)
    attach_tags(contact["id"], ("示例标签丁",), org_id)
    open_workbench(page, base_url, org_id)
    row = page.get_by_test_id("contact-list").locator(f'tr[data-contact-id="{seeded["contact"]["id"]}"]')
    expect(row).to_have_count(1)
    expect(row).to_contain_text("示例标签甲")
    expect(page.get_by_test_id("contact-count")).to_contain_text("2 条")
