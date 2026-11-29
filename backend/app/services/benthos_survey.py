"""底栖生物调查：在通用登记/动作骨架之上补“样方归属与覆盖范围”规则。

核心约束：
1. 归属先核对：只有调查站点所属海域与评估区域一致、且采样时段一致的样方才能进入并样；
   调查工具型号和物种名相同也不能把其他海域的样方带进来。
2. 同一采样点同一时段只能采用一份覆盖面积；两个样方各占一份的唯一理由是采样深度不同。
3. 覆盖范围已核清的样方组合，物种数按并集计算，且能由一组范围互不重复的样方证据还原。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store

# 覆盖范围互不重复的判定：同一调查站点、同一采样时段内，底质范围不能与其他已选样方相同。
# 两个样方深度确实不同时允许各占一份覆盖面积（0.1㎡），总覆盖面积按样方数累加。


def _as_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _normalise(value: Any) -> str:
    return str(value or "").strip()


def benthos_entry(entry_id: Any) -> dict[str, Any] | None:
    try:
        numeric = int(entry_id)
    except (TypeError, ValueError):
        return None
    return store.find("benthos_survey", numeric)


def record_range(entry: dict[str, Any]) -> str:
    """样方记录上已受理的底质范围（更正未确认前仍按原范围计）。"""
    return _normalise(entry.get("底质范围"))


def record_area(entry: dict[str, Any]) -> float:
    """样方记录上已受理的覆盖面积（更正未确认前仍按原面积计）。"""
    return _as_float(entry.get("覆盖面积"))


def pending_correction_for(entry_id: Any) -> dict[str, Any] | None:
    """返回尚未确认、仍处于“更正待确认”的底栖记录更正。"""
    for row in store.aux_rows("benthos_correction"):
        if str(row.get("底栖记录")) == str(entry_id) and row.get("status") != "已确认":
            return row
    return None


def effective_range(entry: dict[str, Any]) -> str:
    """更正待确认时的目标范围（供提示“补哪份样方”），不是已受理范围。"""
    correction = pending_correction_for(entry.get("id"))
    if correction is not None:
        return _normalise(correction.get("更正后底质范围"))
    return record_range(entry)


def correction_timeline(entry_id: Any) -> list[dict[str, Any]]:
    """列出某条底栖记录的更正前后面积/范围，供“提交失败后从详情找回原复核”。"""
    timeline: list[dict[str, Any]] = []
    entry = benthos_entry(entry_id)
    if entry is None:
        return timeline
    for row in store.aux_rows("benthos_correction"):
        if str(row.get("底栖记录")) != str(entry_id):
            continue
        timeline.append({
            "更正单号": row.get("id"),
            "状态": row.get("status"),
            "更正前面积": row.get("原覆盖面积"),
            "更正后面积": row.get("更正后覆盖面积"),
            "更正前范围": row.get("原底质范围"),
            "更正后范围": row.get("更正后底质范围"),
            "更正日期": row.get("更正日期"),
        })
    return timeline


def related_assessments(entry_id: Any) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for entry in store.rows("biodiversity_index"):
        selected = [str(item) for item in entry.get("样方记录") or []]
        if str(entry_id) not in selected:
            continue
        accepted = any(
            row.get("评估记录") == entry.get("id") and row.get("status") == "已受理"
            for row in store.aux_rows("combine_acceptance")
        )
        rows.append({
            "评估记录": entry.get("id"),
            "评估区域": entry.get("评估区域"),
            "状态": entry.get("status"),
            "并样确认单号": entry.get("并样确认单号"),
            "原组合已受理": accepted or bool(entry.get("并样确认单号") and entry.get("status") in ("已评估", "已复核")),
        })
    return rows


def sample_evidence(entry_ids: list[Any], as_reviewed: bool = False) -> dict[str, Any]:
    """由一组样方还原取样证据：逐样方列出范围、面积、物种数，并给出并集物种数与总面积。

    `restorable` 只有在每个样方的覆盖范围互不重复、且覆盖范围已核清（无待确认更正影响）
    时才为 True；只有可还原的组合才允许正式完成复核。
    `as_reviewed=True` 用于已复核评估：按复核当时的记录范围还原，忽略之后才出现的更正。
    """
    entries = [benthos_entry(item) for item in entry_ids]
    entries = [entry for entry in entries if entry is not None]
    evidence: list[dict[str, Any]] = []
    ranges: list[str] = []
    total_area = 0.0
    species: set[str] = set()
    conflicts: list[str] = []

    unsettled: list[str] = []
    for entry in entries:
        range_value = record_range(entry)
        area = record_area(entry)
        pending = None if as_reviewed else pending_correction_for(entry.get("id"))
        ranges.append(range_value)
        total_area += area
        species.update(_split_species(entry.get("物种组成")))
        if pending is not None:
            unsettled.append(str(entry.get("id")))
        evidence.append({
            "样方记录": entry.get("id"),
            "调查站点": entry.get("调查站点"),
            "采样时段": entry.get("采样时段"),
            "采样深度": entry.get("采样深度"),
            "底质范围": range_value,
            "覆盖面积": area,
            "物种数": int(_as_float(entry.get("物种数"))),
            "物种": sorted(_split_species(entry.get("物种组成"))),
            "更正待确认": pending is not None,
            "更正后范围": pending.get("更正后底质范围") if pending else "",
        })

    dupes = sorted({name for name in ranges if ranges.count(name) > 1})
    if dupes:
        conflicts.append(f"覆盖范围重复：{'、'.join(dupes)}")
    if unsettled:
        conflicts.append(f"样方{'、'.join(unsettled)}底质范围更正待确认，覆盖范围未核清")

    restorable = bool(entries) and not conflicts
    return {
        "evidence": evidence,
        "ranges": ranges,
        "total_area": round(total_area, 4),
        "distinct_species": len(_union_species(entries)),
        "restorable": restorable,
        "conflicts": conflicts,
        "unsettled": unsettled,
    }


def _split_species(value: Any) -> set[str]:
    text = str(value or "").replace("，", "+").replace("、", "+").replace(",", "+")
    return {part.strip() for part in text.split("+") if part.strip()}


def _union_species(entries: list[dict[str, Any]]) -> set[str]:
    species: set[str] = set()
    for entry in entries:
        species.update(_split_species(entry.get("物种组成")))
    return species


class BenthosSurveyService(BaseModuleService):
    MODULE = "benthos_survey"
    ENTITY = "底栖生物记录"
    OPERATION_TERM = "开始调查"
    LIST_FIELDS = [
        "调查站点", "所属海域", "底质类型", "底质范围", "采样工具", "物种组成",
        "物种数", "覆盖面积", "采样时段", "采样深度", "生物量", "调查人",
        "调查日期", "备注说明",
    ]
    REQUIRED_FIELDS = ["调查站点", "底质类型", "采样工具"]
    STATUS_ORDER = ["待调查", "已调查", "已鉴定", "已分析"]
    ACTION_RULES = {"开始调查": "已调查", "提交报告": "已鉴定", "鉴定分析": "已分析"}
    NEGATIVE_ACTIONS = []

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        entry = super().get_entry(entry_id)
        if entry is None:
            return None
        correction = pending_correction_for(entry_id)
        return {
            **entry,
            "当前底质范围": record_range(entry),
            "更正后底质范围": effective_range(entry) if correction else "",
            "更正记录": correction_timeline(entry_id),
            "待确认更正": correction,
            "回执状态": entry.get("回执状态", "已回执"),
            # 关联评估与“原组合是否已被受理”，方便从底栖详情回到评估工作台。
            "关联评估": related_assessments(entry_id),
        }

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry, message = super().run_action(entry_id, action)
        if entry is None:
            return None, message
        correction = pending_correction_for(entry_id)
        if correction is not None:
            entry["abnormal"] = True
            entry["备注说明"] = (
                f"{entry.get('备注说明', '')}｜底质范围更正（{correction.get('原底质范围')}"
                f"→{correction.get('更正后底质范围')}）待确认"
            )
        return entry, message
