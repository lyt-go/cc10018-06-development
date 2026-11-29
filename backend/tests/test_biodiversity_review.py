"""并样复核规则的端到端测试。

覆盖：归属过滤、同段范围冲突、并样确认单随提交评估受理、复核冻结、
更正确认对已复核/未复核评估的影响、重开复核与取样证据还原。
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import seed
from app.main import app
from app.store import store

client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_store():
    """每个用例都从种子数据重建内存表，避免动作流转互相影响。"""
    store._tables = {name: [dict(row) for row in rows] for name, rows in seed.SEED_ROWS.items()}
    store._aux = {name: [dict(row) for row in rows] for name, rows in seed.AUX_ROWS.items()}
    yield


def action(entry_id: int, name: str, values: dict | None = None) -> dict:
    resp = client.post(
        f"/api/biodiversity_index/{entry_id}/actions",
        json={"action": name, "values": values or {}},
    )
    assert resp.status_code == 200
    return resp.json()


def test_attribution_filters_other_sea_even_with_same_tool_and_species():
    """东海样方2与黄海样方工具型号、物种名相同，也不能并入黄海评估。"""
    result = action(3, "提交评估", {
        "归属海域": "黄海", "采样时段": "2026-09", "样方记录": ["1", "2"],
    })
    assert result["ok"] is False
    assert "并样核对未通过" in result["message"]
    assert "归属东海" in result["message"]


def test_submit_accepts_combine_slip_and_blocks_overlap():
    """提交评估受理确认单；同段同深度的两份记录不能各占一份面积。"""
    accepted = action(3, "提交评估", {
        "归属海域": "黄海", "采样时段": "2026-09", "样方记录": ["1", "5"],
    })
    assert accepted["ok"] is True
    assert "并样确认单" in accepted["message"]
    assert accepted["entry"]["并样确认单号"].startswith("BZ-")

    status = client.get("/api/biodiversity_index/3/review-status").json()
    assert status["原组合已受理"] is True

    # 记录6与更正后的记录7同段同深度，不能同时并样。
    client.post("/api/biodiversity_index/6/corrections/1/confirm")
    overlap = action(3, "提交评估", {
        "归属海域": "黄海", "采样时段": "2026-10", "样方记录": ["6", "7"],
    })
    assert overlap["ok"] is False
    assert "只有确属不同深度才能各占一份" in overlap["message"]


def test_different_depth_quadrats_each_take_one_area():
    """覆盖范围相同但深度不同的两个样方可以各占一份覆盖面积。"""
    # 记录8与记录6、7同站同时段；先让6与7重叠，再用6+8（深度10与20）并样。
    client.post("/api/biodiversity_index/6/corrections/1/confirm")
    result = action(3, "提交评估", {
        "归属海域": "黄海", "采样时段": "2026-10", "样方记录": ["6", "8"],
    })
    assert result["ok"] is True
    evidence = client.get("/api/biodiversity_index/3/review-status").json()["取样证据"]
    assert evidence["total_area"] == pytest.approx(0.2)
    assert evidence["restorable"] is True
    assert len(set(evidence["ranges"])) == 2


def test_reviewed_assessment_freezes_area_and_species():
    """已复核评估保留当时确认的面积与种数，更正不改变已复核结果。"""
    before = client.get("/api/biodiversity_index/6").json()
    assert before["status"] == "已复核"
    assert before["确认覆盖面积"] == "0.2"
    assert before["确认物种数"] == "42"
    assert before["复核冻结"] is True

    client.post("/api/biodiversity_index/6/corrections/1/confirm")
    after = client.get("/api/biodiversity_index/6").json()
    assert after["status"] == "已复核"
    assert after["确认覆盖面积"] == "0.2"
    assert after["确认物种数"] == "42"
    assert after["待补样方"] == []
    assert after["更正影响"]["影响本次评估"] is False
    assert "冻结" in after["更正影响"]["说明"]


def test_pending_assessment_reports_correction_impact():
    """尚未复核通过的评估收到更正时提示当次影响与需补/需重选的样方。"""
    record = client.get("/api/benthos_survey/7").json()
    assert record["当前底质范围"] == "黄海湾D段"
    assert record["更正后底质范围"] == "黄海湾C段"
    assert record["更正记录"][0]["更正前面积"] == "0.1"

    # 评估7：先受理 6+7，此时7更正待确认，覆盖范围未核清。
    entry_id = 7
    submitted = action(entry_id, "提交评估", {
        "归属海域": "黄海", "采样时段": "2026-10", "样方记录": ["6", "7"],
    })
    assert submitted["ok"] is True

    blocked = action(entry_id, "复核通过")
    assert blocked["ok"] is False
    assert "更正尚未确认" in blocked["message"]
    assert "重选样方 6" in blocked["message"]

    status = client.get(f"/api/biodiversity_index/{entry_id}/review-status").json()
    assert status["更正影响"]["影响本次评估"] is True
    assert status["原组合已受理"] is True
    assert any("补采" in item for item in status["待补样方"])


def test_confirm_correction_makes_records_overlap_and_reopen_works():
    """黄海湾两份0.1㎡独立样方：确认更正为同段范围后，重开复核补不同深度样方。"""
    # 值班主任暂扣记录7的回执，随后确认更正：两份记录覆盖同一段范围。
    entry_id = 7
    action(entry_id, "提交评估", {
        "归属海域": "黄海", "采样时段": "2026-10", "样方记录": ["6", "7"],
    })
    confirmed = client.post(f"/api/biodiversity_index/{entry_id}/corrections/1/confirm")
    assert confirmed.status_code == 200
    body = confirmed.json()
    assert body["ok"] is True
    assert "7" in body["更正"]["overlap_records"] or "6" in body["更正"]["overlap_records"]

    # 更正确认后，原组合仍可查到已受理；当前应提示重选重叠样方。
    status = client.get(f"/api/biodiversity_index/{entry_id}/review-status").json()
    assert status["原组合已受理"] is True
    assert any("重选样方" in item or "补采" in item for item in status["待补样方"])

    # 重开复核并补一次不同深度样方8。
    reopened = action(entry_id, "重开复核", {"样方记录": ["8"]})
    assert reopened["ok"] is True
    assert reopened["entry"]["status"] == "已评估"

    approved = action(entry_id, "复核通过")
    assert approved["ok"] is True
    assert approved["entry"]["status"] == "已复核"
    assert approved["entry"]["样方记录"] == ["6", "8"]

    # 第一次组合已受理，最终面积由两份不同深度样方各 0.1㎡ 组成。
    final = client.get(f"/api/biodiversity_index/{entry_id}").json()
    assert final["原组合已受理"] is True
    assert final["确认覆盖面积"] == 0.2
    evidence = final["取样证据"]
    assert evidence["restorable"] is True
    assert len(set(evidence["ranges"])) == 2


def test_every_reviewed_species_count_restorable_from_evidence():
    """每个成功复核的物种数都能由范围互不重复的取样证据还原。"""
    action(3, "提交评估", {"归属海域": "黄海", "采样时段": "2026-09", "样方记录": ["1", "5"]})
    approved = action(3, "复核通过")
    assert approved["ok"] is True

    detail = client.get("/api/biodiversity_index/3").json()
    evidence = detail["取样证据"]
    assert evidence["restorable"] is True
    assert detail["确认物种数"] == sum(item["物种数"] for item in evidence["evidence"])
    assert detail["确认覆盖面积"] == pytest.approx(evidence["total_area"])


def test_benthos_detail_links_back_to_review():
    """从底栖记录详情能回到关联评估，并看到原组合是否已受理。"""
    action(3, "提交评估", {"归属海域": "黄海", "采样时段": "2026-09", "样方记录": ["1", "5"]})
    detail = client.get("/api/benthos_survey/1").json()
    related = [item for item in detail["关联评估"] if item["评估记录"] == 3]
    assert related, "底栖记录应关联到评估3"
    assert related[0]["原组合已受理"] is True
    assert related[0]["并样确认单号"].startswith("BZ-")


def test_quadrat_options_expose_filtered_and_pending():
    """候选样方接口同时给出可并样方、被过滤样方与更正待确认标记。"""
    data = client.get("/api/biodiversity_index/6/quadrat-options").json()
    candidate_ids = {item["样方记录"] for item in data["候选样方"]}
    filtered_ids = {item["样方记录"] for item in data["已过滤样方"]}
    assert {"6", "7", "8"} <= candidate_ids
    assert "2" in filtered_ids  # 东海样方
    assert all("不可并原因" in item for item in data["已过滤样方"])


def test_combine_review_receipt_can_be_held():
    """值班员点并样复核：回执暂扣，仍能查到原组合已受理与当前需补样方。"""
    entry_id = 7
    action(entry_id, "提交评估", {"归属海域": "黄海", "采样时段": "2026-10", "样方记录": ["6", "7"]})
    held = action(entry_id, "并样复核", {"暂扣回执": True})
    assert held["ok"] is True
    assert "暂扣" in held["message"]

    status = client.get(f"/api/biodiversity_index/{entry_id}/review-status").json()
    assert status["回执"][-1]["状态"] == "暂扣"
    assert status["回执"][-1]["原组合已受理"] is True
    assert status["回执"][-1]["待补样方"], "回执应提示当前要补哪份样方"


def test_confirmed_correction_from_benthos_detail_back_to_review():
    """从底栖记录详情读到更正前后面积，再回到评估工作台处理影响。"""
    entry_id = 7
    action(entry_id, "提交评估", {"归属海域": "黄海", "采样时段": "2026-10", "样方记录": ["6", "7"]})
    client.post(f"/api/biodiversity_index/{entry_id}/corrections/1/confirm")

    record = client.get("/api/benthos_survey/7").json()
    assert record["当前底质范围"] == "黄海湾C段"
    assert record["更正记录"][0]["更正前面积"] == "0.1"
    assert record["更正记录"][0]["更正后面积"] == "0.1"
    related = [item for item in record["关联评估"] if item["评估记录"] == entry_id]
    assert related and related[0]["原组合已受理"] is True

    # 回到评估：重开复核补不同深度样方8，最终面积 0.2㎡。
    assert action(entry_id, "重开复核", {"样方记录": ["8"]})["ok"] is True
    approved = action(entry_id, "复核通过")
    assert approved["ok"] is True
    final = client.get(f"/api/biodiversity_index/{entry_id}").json()
    assert final["确认覆盖面积"] == 0.2
    assert final["确认物种数"] == 34


def test_reselect_entry_for_pending_correction_overlap():
    """未复核的更正指出重叠时，评估员可从“重选并复核”入口继续。"""
    entry_id = 7
    status = client.get(f"/api/biodiversity_index/{entry_id}/review-status").json()
    assert status["可继续重选并复核"] is True

    reselected = action(entry_id, "重选并复核", {"样方记录": ["6", "8"]})
    assert reselected["ok"] is True
    assert reselected["entry"]["样方记录"] == ["6", "8"]
    assert reselected["entry"]["并样确认单号"].startswith("BZ-")

    approved = action(entry_id, "复核通过")
    assert approved["ok"] is True
    final = client.get(f"/api/biodiversity_index/{entry_id}").json()
    assert final["确认覆盖面积"] == 0.2
    assert final["取样证据"]["restorable"] is True


def test_different_depth_after_correction_needs_supplement_not_second_area():
    """更正确认后同段范围只算一份面积；补不同深度样方才各占一份。"""
    entry_id = 7
    action(entry_id, "提交评估", {"归属海域": "黄海", "采样时段": "2026-10", "样方记录": ["6", "7"]})
    client.post(f"/api/biodiversity_index/{entry_id}/corrections/1/confirm")

    # 更正后 6 与 7 同段同深度：复核必须被挡住，不能悄悄算成 0.2㎡。
    blocked = action(entry_id, "复核通过")
    assert blocked["ok"] is False

    # 用不同深度样方 8 重选后，最终面积才由两份互不重复的范围组成。
    assert action(entry_id, "重选并复核", {"样方记录": ["6", "8"]})["ok"] is True
    assert action(entry_id, "复核通过")["ok"] is True
    detail = client.get(f"/api/biodiversity_index/{entry_id}").json()
    assert detail["确认覆盖面积"] == 0.2
    assert detail["取样证据"]["ranges"] == ["黄海湾C段", "黄海湾E段"]
    assert detail["取样证据"]["restorable"] is True


def test_reopen_with_reselecting_actually_drops_duplicate_and_keeps_receipt():
    """重开时补一次不同深度样方：剔除重叠样方7，第一次组合仍可查到已受理。"""
    entry_id = 7
    action(entry_id, "提交评估", {"归属海域": "黄海", "采样时段": "2026-10", "样方记录": ["6", "7"]})
    action(entry_id, "并样复核", {"暂扣回执": True})
    client.post(f"/api/biodiversity_index/{entry_id}/corrections/1/confirm")

    reopened = action(entry_id, "重开复核", {"样方记录": ["8"]})
    assert reopened["ok"] is True
    assert "原组合已受理" in reopened["message"]
    assert "剔除重叠样方7" in reopened["message"]
    assert "补入样方8" in reopened["message"]

    status = client.get(f"/api/biodiversity_index/{entry_id}/review-status").json()
    assert status["原组合已受理"] is True
    assert status["回执"][-1]["状态"] == "暂扣"
    assert status["取样证据"]["restorable"] is True

    approved = action(entry_id, "复核通过")
    assert approved["ok"] is True
    final = client.get(f"/api/biodiversity_index/{entry_id}").json()
    assert final["样方记录"] == ["6", "8"]
    assert final["确认覆盖面积"] == 0.2


def test_reselect_rejects_quadrats_from_other_sea():
    """重选入口同样先核对归属，不能借机把其他海域样方带进来。"""
    entry_id = 3
    rejected = action(entry_id, "重选并复核", {"归属海域": "黄海", "采样时段": "2026-09", "样方记录": ["2"]})
    assert rejected["ok"] is False
    assert "归属东海" in rejected["message"]


def test_frozen_seed_evidence_restores_original_ranges():
    """已复核种子评估6按复核当时范围还原，不受之后更正的干扰。"""
    detail = client.get("/api/biodiversity_index/6").json()
    evidence = detail["取样证据"]
    assert evidence["restorable"] is True
    assert evidence["ranges"] == ["黄海湾C段", "黄海湾D段"]
    assert float(detail["确认覆盖面积"]) == pytest.approx(0.2)
    assert int(detail["确认物种数"]) == 42


def test_form_slip_then_submit_accepts_same_slip():
    """挑选样方形成确认单后，提交评估受理同一份确认单，不重复建单。"""
    formed = client.post("/api/biodiversity_index/3/combine-slip", json={
        "归属海域": "黄海", "采样时段": "2026-09", "样方记录": ["1", "5"],
    }).json()
    assert formed["ok"] is True
    number = formed["slip"]["确认单号"]
    assert formed["slip"]["status"] == "待提交"

    submitted = action(3, "提交评估", {})
    assert submitted["ok"] is True
    assert submitted["entry"]["并样确认单号"] == number
    assert submitted["entry"]["status"] == "已评估"

    status = client.get("/api/biodiversity_index/3/review-status").json()
    assert status["原组合已受理"] is True
    assert status["受理记录"][0]["确认单号"] == number


def test_form_slip_filters_other_sea():
    """形成确认单时同样先核对归属，东海样方不能进黄海确认单。"""
    formed = client.post("/api/biodiversity_index/3/combine-slip", json={
        "归属海域": "黄海", "采样时段": "2026-09", "样方记录": ["1", "2"],
    }).json()
    assert formed["ok"] is False
    assert "归属东海" in formed["message"]
