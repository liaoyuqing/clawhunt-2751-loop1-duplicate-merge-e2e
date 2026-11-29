"""Loop-1 API assertions: duplicate checks, the real merge, list/detail visibility, audit."""
from __future__ import annotations

import pytest

from tests.conftest import record
from tests.fixtures.predata import (
    COMPANY_CREDIT,
    COMPANY_NAME,
    OTHER_CREDIT,
    SIMILAR_NAME,
    attach_interactions,
    attach_signups,
    attach_tags,
    counts_via_api,
    make_company,
    make_contact,
    seed_merge_pair,
)

pytestmark = pytest.mark.api


def test_check_endpoint_blocks_on_the_same_credit_code(api, org_id):
    make_company(api)
    result = api.get("/api/crm/companies/check", params={"credit_code": COMPANY_CREDIT}).json()
    assert result["level"] == "blocking"
    assert len(result["matches"]) == 1
    assert result["matches"][0]["href"].startswith("/crm/companies/")
    assert "已存在" in result["message"]
    record("check_blocking_level", result["level"])


def test_check_endpoint_flags_a_similar_name_without_blocking(api, org_id):
    make_company(api)
    result = api.get("/api/crm/companies/check", params={"name": SIMILAR_NAME, "credit_code": OTHER_CREDIT}).json()
    assert result["level"] == "suspected"
    assert len(result["matches"]) == 1
    assert "疑似重复" in result["message"]
    record("check_suspected_level", result["level"])


def test_check_endpoint_is_quiet_for_a_genuinely_new_company(api, org_id):
    make_company(api)
    result = api.get(
        "/api/crm/companies/check",
        params={"name": "示例乙贸易有限公司", "credit_code": "91340000MA2XDEMO3C"},
    ).json()
    assert result["level"] == "none"
    assert result["matches"] == []
    record("check_none_level", result["level"])


def test_create_company_rejects_duplicate_credit_code_with_409(api, org_id):
    seeded = make_company(api)
    response = api.post("/api/crm/companies", json={"name": "示例丙有限公司", "credit_code": COMPANY_CREDIT})
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "duplicate_credit_code"
    assert detail["existing"]["id"] == seeded["id"]
    assert detail["existing"]["href"] == f"/crm/companies/{seeded['id']}"
    listed = api.get("/api/crm/companies").json()
    assert len(listed) == 1
    record("create_duplicate_status", response.status_code)


def test_create_company_accepts_similar_name_with_a_new_code(api, org_id):
    make_company(api)
    response = api.post("/api/crm/companies", json={"name": SIMILAR_NAME, "credit_code": OTHER_CREDIT})
    assert response.status_code == 201
    assert len(api.get("/api/crm/companies").json()) == 2
    record("create_similar_status", response.status_code)


def test_similar_name_match_ignores_the_limited_liability_suffix(api, org_id):
    make_company(api, name="示例丁发展有限公司")
    for variant in ("示例丁发展", "示例丁发展公司", "示例丁发展有限责任公司"):
        result = api.get("/api/crm/companies/check", params={"name": variant}).json()
        assert result["level"] == "suspected", variant
    untouched = api.get("/api/crm/companies/check", params={"name": "示例戊发展有限公司"}).json()
    assert untouched["level"] == "none"
    record("suffix_variants_suspected", 3)


def test_duplicate_phone_lookup_returns_live_candidates_only(api, org_id):
    pair = seed_merge_pair(api, org_id)
    found = api.get("/api/crm/contacts/duplicates", params={"phone": pair["keep"]["phone"]}).json()
    assert {row["id"] for row in found} == {pair["keep"]["id"], pair["loser"]["id"]}
    empty = api.get("/api/crm/contacts/duplicates", params={"phone": "13800000099"}).json()
    assert empty == []
    record("duplicate_phone_candidates", len(found))


def test_merge_sums_interactions_tags_and_signups(api, org_id):
    pair = seed_merge_pair(api, org_id)
    keep_id, loser_id = pair["keep"]["id"], pair["loser"]["id"]
    before_keep = counts_via_api(api, keep_id)
    before_loser = counts_via_api(api, loser_id)
    assert before_keep == {"interactions": 3, "activity_signups": 1, "tags": 2}, before_keep
    assert before_loser == {"interactions": 2, "activity_signups": 1, "tags": 1}, before_loser

    response = api.post("/api/crm/contacts/merge", json={"keep_id": keep_id, "merge_id": loser_id})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["keep_id"] == keep_id and body["merged_id"] == loser_id

    after = counts_via_api(api, keep_id)
    assert after["interactions"] == before_keep["interactions"] + before_loser["interactions"]
    assert after["activity_signups"] == before_keep["activity_signups"] + before_loser["activity_signups"]
    assert after["tags"] == before_keep["tags"] + before_loser["tags"]
    record("merge_counts_before", [before_keep["interactions"], before_loser["interactions"]])
    record("merge_counts_after", after)


def test_merge_does_not_double_count_when_both_sides_share_a_tag(api, org_id):
    keep = make_contact(api, "示例联系人戊", "13800000051")
    loser = make_contact(api, "示例联系人己", "13800000051")
    attach_tags(keep["id"], ("示例标签甲", "示例标签乙"), org_id)
    attach_tags(loser["id"], ("示例标签乙", "示例标签丙"), org_id)
    attach_interactions(keep["id"], ["一"], org_id)
    attach_interactions(loser["id"], ["二"], org_id)

    api.post("/api/crm/contacts/merge", json={"keep_id": keep["id"], "merge_id": loser["id"]})
    timeline = api.get(f"/api/crm/contacts/{keep['id']}/timeline").json()
    assert timeline["tags"] == ["示例标签丙", "示例标签乙", "示例标签甲"] or sorted(timeline["tags"]) == [
        "示例标签丙",
        "示例标签甲",
        "示例标签乙",
    ], timeline["tags"]
    assert len(timeline["tags"]) == len(set(timeline["tags"])) == 3
    record("merge_shared_tag_total", len(timeline["tags"]))


def test_merged_contact_is_absent_from_the_list_but_the_kept_one_stays(api, org_id):
    pair = seed_merge_pair(api, org_id)
    api.post("/api/crm/contacts/merge", json={"keep_id": pair["keep"]["id"], "merge_id": pair["loser"]["id"]})
    listed = api.get("/api/crm/contacts").json()
    ids = {row["id"] for row in listed}
    assert pair["loser"]["id"] not in ids
    assert pair["keep"]["id"] in ids
    assert pair["plain"]["id"] in ids  # negative control: an untouched contact is still there
    record("list_ids_after_merge", sorted(ids))


def test_merged_contact_detail_reports_a_soft_delete_tombstone(api, org_id):
    pair = seed_merge_pair(api, org_id)
    api.post("/api/crm/contacts/merge", json={"keep_id": pair["keep"]["id"], "merge_id": pair["loser"]["id"]})
    detail = api.get(f"/api/crm/contacts/{pair['loser']['id']}")
    assert detail.status_code == 410, detail.text
    body = detail.json()["detail"]
    assert body["code"] == "contact_deleted"
    assert body["merged_into_id"] == pair["keep"]["id"]
    assert body["deleted_at"]
    record("merged_detail_status", detail.status_code)


def test_untouched_contact_detail_still_answers_200(api, org_id):
    pair = seed_merge_pair(api, org_id)
    api.post("/api/crm/contacts/merge", json={"keep_id": pair["keep"]["id"], "merge_id": pair["loser"]["id"]})
    alive = api.get(f"/api/crm/contacts/{pair['plain']['id']}")
    assert alive.status_code == 200, alive.text
    assert alive.json()["id"] == pair["plain"]["id"]
    missing = api.get("/api/crm/contacts/does-not-exist")
    assert missing.status_code == 404
    record("untouched_detail_status", alive.status_code)


def test_merge_writes_exactly_one_audit_row_with_actor_and_both_ids(api, org_id):
    pair = seed_merge_pair(api, org_id)
    before = api.get("/api/audit/logs", params={"action": "contact.merge"}).json()
    merged = api.post(
        "/api/crm/contacts/merge", json={"keep_id": pair["keep"]["id"], "merge_id": pair["loser"]["id"]}
    ).json()
    after = api.get("/api/audit/logs", params={"action": "contact.merge"}).json()
    assert len(after) == len(before) + 1
    row = after[-1]
    assert row["id"] == merged["audit_id"]
    assert row["actor_id"] == "user-sales-1"
    assert row["payload"]["actor_name"]
    assert row["keep_id"] == pair["keep"]["id"]
    assert row["merged_id"] == pair["loser"]["id"]
    record("merge_audit_rows_added", len(after) - len(before))


def test_audit_query_by_merged_id_survives_the_soft_delete(api, org_id):
    pair = seed_merge_pair(api, org_id)
    api.post("/api/crm/contacts/merge", json={"keep_id": pair["keep"]["id"], "merge_id": pair["loser"]["id"]})
    by_merged = api.get(
        "/api/audit/logs", params={"action": "contact.merge", "merged_id": pair["loser"]["id"]}
    ).json()
    by_keep = api.get(
        "/api/audit/logs", params={"action": "contact.merge", "keep_id": pair["keep"]["id"]}
    ).json()
    assert len(by_merged) == 1
    assert len(by_keep) == 1
    assert by_merged[0]["keep_id"] == pair["keep"]["id"]
    record("audit_filter_hits", [len(by_merged), len(by_keep)])


def test_second_merge_of_the_same_loser_is_refused(api, org_id):
    pair = seed_merge_pair(api, org_id)
    first = api.post("/api/crm/contacts/merge", json={"keep_id": pair["keep"]["id"], "merge_id": pair["loser"]["id"]})
    assert first.status_code == 200
    again = api.post("/api/crm/contacts/merge", json={"keep_id": pair["keep"]["id"], "merge_id": pair["loser"]["id"]})
    assert again.status_code == 404
    assert len(api.get("/api/audit/logs", params={"action": "contact.merge"}).json()) == 1
    record("second_merge_status", again.status_code)


def test_merge_into_itself_is_rejected(api, org_id):
    contact = make_contact(api, "示例联系人庚", "13800000061")
    response = api.post("/api/crm/contacts/merge", json={"keep_id": contact["id"], "merge_id": contact["id"]})
    assert response.status_code == 422
    record("merge_self_status", response.status_code)


def test_merge_refuses_a_contact_from_another_tenant(api, base_url, org_id):
    import httpx

    mine = make_contact(api, "示例联系人壬", "13800000071")
    with httpx.Client(base_url=base_url, timeout=20.0, params={"org_id": org_id + "-other"}) as other:
        outsider = make_contact(other, "示例联系人辛", "13800000071")
    response = api.post("/api/crm/contacts/merge", json={"keep_id": mine["id"], "merge_id": outsider["id"]})
    assert response.status_code == 404, response.text
    still_listed = api.get("/api/crm/contacts").json()
    assert mine["id"] in {row["id"] for row in still_listed}
    assert outsider["id"] not in {row["id"] for row in still_listed}
    record("cross_tenant_merge_status", response.status_code)


def test_merge_result_reports_what_moved(api, org_id):
    pair = seed_merge_pair(api, org_id)
    body = api.post(
        "/api/crm/contacts/merge", json={"keep_id": pair["keep"]["id"], "merge_id": pair["loser"]["id"]}
    ).json()
    assert body["movements"] == {"interactions": 2, "activity_signups": 1, "tags": 1}, body["movements"]
    record("merge_movements", body["movements"])
