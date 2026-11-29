"""并样复核工作台：评估员/值班员挑选底栖样方、核对归属、查看受理与更正影响。

这些接口不直接推进业务状态，只读与“确认更正”两类操作：
- 候选样方：按评估归属海域与采样时段过滤，标记可并 / 重叠 / 异海域。
- 已受理组合查询：回答“原组合是否已被受理、现在要补哪份样方”。
- 更正确认：值班员把一条底质范围更正确认为“两份记录覆盖同一段范围”。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from app.services.benthos_survey import (
    pending_correction_for,
    record_area,
    record_range,
    sample_evidence,
)
from app.services.biodiversity_index import (
    BiodiversityIndexService,
    _selected_ids,
)
from app.store import store

router = APIRouter(prefix="/api/biodiversity_index", tags=["并样复核"])

bio_service = BiodiversityIndexService()


def _require_assessment(entry_id: int) -> dict[str, Any]:
    entry = store.find("biodiversity_index", entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"评估记录 {entry_id} 不存在或已归档")
    return entry


@router.get("/{entry_id}/quadrat-options")
def quadrat_options(entry_id: int) -> dict[str, Any]:
    """列出可挑样的底栖样方，先按归属（海域+时段）过滤，再标注重叠。"""
    entry = _require_assessment(entry_id)
    area = str(entry.get("归属海域") or "").strip()
    period = str(entry.get("采样时段") or "").strip()
    selected = set(_selected_ids(entry))

    options: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for record in store.rows("benthos_survey"):
        item = {
            "样方记录": str(record.get("id")),
            "调查站点": record.get("调查站点"),
            "所属海域": record.get("所属海域"),
            "采样时段": record.get("采样时段"),
            "采样深度": record.get("采样深度"),
            "底质类型": record.get("底质类型"),
            "底质范围": record_range(record),
            "覆盖面积": record_area(record),
            "更正后底质范围": (
                pending_correction_for(record.get("id")) or {}
            ).get("更正后底质范围", ""),
            "采样工具": record.get("采样工具"),
            "物种组成": record.get("物种组成"),
            "物种数": record.get("物种数"),
            "状态": record.get("status"),
            "已选": str(record.get("id")) in selected,
            "更正待确认": pending_correction_for(record.get("id")) is not None,
        }
        if area and str(record.get("所属海域") or "").strip() != area:
            item["不可并原因"] = f"归属{record.get('所属海域') or '未知海域'}，与评估区域{area}不符"
            rejected.append(item)
            continue
        if period and str(record.get("采样时段") or "").strip() != period:
            item["不可并原因"] = f"采样时段{record.get('采样时段') or '未知'}，与本次{period}不符"
            rejected.append(item)
            continue
        options.append(item)

    # 同一站点同一时段同一底质范围的样方标注重叠；不同深度可各占一份
    for option in options:
        for other in options:
            if option is other:
                continue
            if (
                option["调查站点"] == other["调查站点"]
                and option["采样时段"] == other["采样时段"]
                and option["底质范围"] == other["底质范围"]
                and option["采样深度"] != other["采样深度"]
            ):
                option.setdefault("重叠样方", []).append(other["样方记录"])
            elif (
                option["调查站点"] == other["调查站点"]
                and option["采样时段"] == other["采样时段"]
                and option["底质范围"] == other["底质范围"]
                and option["采样深度"] == other["采样深度"]
            ):
                option.setdefault("完全重复", []).append(other["样方记录"])

    return {
        "评估记录": entry_id,
        "归属海域": area,
        "采样时段": period,
        "候选样方": options,
        "已过滤样方": rejected,
        "已选样方": sorted(selected),
        "证据": sample_evidence(sorted(selected)) if selected else None,
    }


@router.get("/{entry_id}/review-status")
def review_status(entry_id: int) -> dict[str, Any]:
    """查询原组合是否已被受理、当前缺哪份样方、更正对本次的影响。"""
    entry = _require_assessment(entry_id)
    detail = bio_service.get_entry(entry_id) or {}
    acceptances = [
        row for row in store.aux_rows("combine_acceptance")
        if row.get("评估记录") == entry_id
    ]
    accepted = bool(detail.get("原组合已受理"))
    return {
        "评估记录": entry_id,
        "当前状态": entry.get("status"),
        "并样确认单号": entry.get("并样确认单号"),
        "原组合已受理": accepted,
        "受理记录": acceptances or ([detail["复核受理"]] if detail.get("复核受理") else []),
        "冻结": entry.get("status") == "已复核" and bool(entry.get("复核冻结")),
        "冻结确认覆盖面积": entry.get("确认覆盖面积"),
        "冻结确认物种数": entry.get("确认物种数"),
        "待补样方": detail.get("待补样方", []),
        "更正影响": detail.get("更正影响"),
        "取样证据": detail.get("取样证据"),
        "可重开复核": entry.get("status") in ("已评估", "需重算"),
        # 未复核的更正若指出重叠，评估员可从重选入口继续挑样方并复核。
        "可继续重选并复核": (
            entry.get("status") in ("已评估", "需重算")
            and bool((detail.get("更正影响") or {}).get("可重新挑选样方"))
        ) or entry.get("status") == "需重算",
        "回执": bio_service.receipts_for(entry_id),
        "回执状态": entry.get("回执状态", ""),
    }


@router.post("/{entry_id}/combine-slip")
def form_combine_slip(entry_id: int, values: dict[str, Any] | None = None) -> dict[str, Any]:
    """评估员挑选样方记录时形成并样确认单（尚未受理）。"""
    entry = _require_assessment(entry_id)
    slip, message = bio_service.form_slip(entry, values or {})
    return {"ok": slip is not None, "message": message, "slip": slip, "entry": entry}


@router.post("/{entry_id}/corrections/{correction_id}/confirm")
def confirm_correction(entry_id: int, correction_id: int) -> dict[str, Any]:
    """值班员确认一条更正：把两份底栖记录认定为覆盖同一段范围。"""
    entry = _require_assessment(entry_id)
    correction = store.aux_find("benthos_correction", correction_id)
    if correction is None:
        raise HTTPException(status_code=404, detail=f"更正单 {correction_id} 不存在")

    correction["status"] = "已确认"
    record = store.find("benthos_survey", int(correction.get("底栖记录") or 0))
    if record is not None:
        record["底质范围"] = correction.get("更正后底质范围")
        record["覆盖面积"] = correction.get("更正后覆盖面积")
        record["abnormal"] = True

    # 同一站点同一时段、更正后范围相同的样方判定为重叠，可在并样时识别
    overlaps: list[str] = []
    target_range = str(correction.get("更正后底质范围") or "").strip()
    for other in store.rows("benthos_survey"):
        if str(other.get("id")) == str(correction.get("底栖记录")):
            continue
        if (
            other.get("调查站点") == correction.get("调查站点")
            and other.get("采样时段") == correction.get("采样时段")
            and record_range(other) == target_range
        ):
            overlaps.append(str(other.get("id")))
    correction["overlap_records"] = overlaps

    detail = bio_service.get_entry(entry_id) or {}
    return {
        "ok": True,
        "message": (
            f"更正单 {correction_id} 已确认：底栖记录{correction.get('底栖记录')}"
            f"与样方{'、'.join(overlaps) or '（无）'}覆盖同一段范围 {target_range}"
        ),
        "更正": correction,
        "评估影响": detail.get("更正影响"),
        "待补样方": detail.get("待补样方", []),
        "评价状态": entry.get("status"),
    }
