"""生物多样性评估：把“从底栖调查核验重叠样方”的规则落到评估流转里。

规则：
1. 评估员挑选样方记录时形成并样确认单；提交评估时后端校验并受理该确认单。
2. 并样先核对归属：调查站点所属海域必须与评估归属海域一致、采样时段必须一致，
   过滤其他海域的样方——即使调查工具型号和物种名相同。
3. 同一采样点同一时段只能采用一份覆盖面积；确属不同深度的两个样方各占一份。
4. 只有覆盖范围已核清（无重复范围、无待确认更正影响）的组合才能正式完成复核。
5. 已复核评估冻结当时的确认面积与种数；未通过的评估收到更正时给出当次影响。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.benthos_survey import (
    benthos_entry,
    pending_correction_for,
    record_area,
    record_range,
    sample_evidence,
)
from app.store import store

def _norm(value: Any) -> str:
    return str(value or "").strip()


def _as_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _ids(value: Any) -> list[str]:
    if isinstance(value, (list, tuple)):
        raw = value
    else:
        raw = str(value or "").replace("，", ",").replace("、", ",").split(",")
    # 只接收形如样方记录编号的取值，其他自由文本不当作样方。
    return [str(item).strip() for item in raw if str(item).strip().isdigit()]


def _selected_ids(entry: dict[str, Any], values: dict[str, Any] | None = None) -> list[str]:
    values = values or {}
    return _ids(values.get("样方记录")) or _ids(entry.get("样方记录"))


class BiodiversityIndexService(BaseModuleService):
    MODULE = "biodiversity_index"
    ENTITY = "评估记录"
    OPERATION_TERM = "提交评估"
    LIST_FIELDS = [
        "评估区域", "归属海域", "采样时段", "Shannon指数", "Simpson指数",
        "物种丰富度", "均匀度指数", "并样确认单号", "确认覆盖面积", "确认物种数",
        "样方记录", "评估人", "评估日期", "备注说明",
    ]
    REQUIRED_FIELDS = ["评估区域", "Shannon指数", "Simpson指数"]
    STATUS_ORDER = ["待评估", "已评估", "已复核", "需重算"]
    ACTION_RULES = {
        "提交评估": "已评估",
        "复核通过": "已复核",
        "申请重算": "需重算",
        "重开复核": "已评估",
        "重选并复核": "已评估",
        # 并样复核只生成回执，不改状态；回执可被值班员暂扣。
        "并样复核": "",
    }
    NEGATIVE_ACTIONS = []

    # ---------- 查询：冻结值 + 影响提示 ----------
    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        entry = super().get_entry(entry_id)
        if entry is None:
            return None
        review = self._latest_acceptance(entry_id)
        selected = _selected_ids(entry)
        impact = self._correction_impact(entry)
        frozen = entry.get("status") == "已复核" and bool(entry.get("复核冻结"))
        missing = self._missing_quadrats(entry, impact)
        return {
            **entry,
            "样方记录": selected,
            "复核受理": review,
            "原组合已受理": bool(review),
            "取样证据": sample_evidence(selected, as_reviewed=frozen) if selected else None,
            "更正影响": impact,
            # 已复核评估保留当时确认的面积与种数，不要求当下补样方；
            # 若确要更正，先申请重算，再按“重算需补样方”补录。
            "待补样方": [] if frozen else missing,
            "重算需补样方": missing if frozen else [],
            "复核冻结": frozen,
        }

    # ---------- 登记 ----------
    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super().create_entry(values)
        if entry is None:
            return None, missing
        entry["样方记录"] = _ids(values.get("样方记录"))
        return entry, []

    # ---------- 动作 ----------
    def run_action(
        self, entry_id: int, action: str, values: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        values = values or {}

        if action in ("形成确认单", "形成并样确认单"):
            return self.form_slip(entry, values)
        if action == "提交评估":
            return self._submit(entry, values)
        if action == "复核通过":
            return self._approve(entry)
        if action == "申请重算":
            entry["status"] = "需重算"
            entry["pending"] = True
            entry["abnormal"] = True
            return entry, "评估记录已申请重算，可直接重新挑选样方并复核"
        if action == "重开复核":
            return self._reopen(entry, values)
        if action == "重选并复核":
            return self._reselect(entry, values)
        if action == "并样复核":
            return self._combine_review(entry, values)

        message = f"动作「{action}」不属于{self.MODULE}可执行范围"
        return None, message

    # ---------- 提交评估：校验并受理并样确认单 ----------
    def _submit(
        self, entry: dict[str, Any], values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        if entry.get("status") == "已复核":
            return None, "已复核评估已冻结当时确认的面积与种数，如需更正请先申请重算"

        # 更正已在途：原组合保持不变，“提交评估”只做校验，不因待确认更正而阻断或改号。
        if _norm(entry.get("并样确认单号")) and entry.get("更正影响"):
            return entry, (
                f"已沿用并样确认单 {entry.get('并样确认单号')}：更正待确认期间不改动原组合，"
                f"覆盖范围核清前不能正式完成复核"
            )

        selected = _selected_ids(entry, values)
        if not selected:
            return None, "提交评估需要先挑选样方记录并形成并样确认单"

        area = _norm(values.get("归属海域")) or _norm(entry.get("归属海域"))
        period = _norm(values.get("采样时段")) or _norm(entry.get("采样时段"))
        if not area:
            return None, "并样确认单缺少评估归属海域，无法核对样方归属"

        attribution, rejected = self._check_attribution(selected, area, period)
        if rejected:
            detail = "；".join(
                f"样方{item['样方记录']}（{item['调查站点']}）归属{item['所属海域'] or '未知海域'}"
                for item in rejected
            )
            return None, f"并样核对未通过：{detail}，不能计入{area}本时段的覆盖范围"

        overlap_reasons = sorted({
            item["overlap_reason"]
            for item in attribution
            if item["is_duplicate"] and item.get("overlap_reason")
        })
        if overlap_reasons:
            return None, "；".join(overlap_reasons)

        # 评估员挑选样方时已形成的确认单，提交时直接受理，不再重复建单。
        slip = self._draft_slip(entry)
        if slip is not None and slip.get("样方记录") != [item["样方记录"] for item in attribution]:
            slip = None
        if slip is None:
            slip = self._create_slip(entry, attribution, area, period)
        else:
            slip["status"] = "已受理"
            slip["归属海域"] = area
            slip["采样时段"] = period
        # 并样确认单随提交评估一并受理，形成受理单，便于后续查询“原组合是否已被受理”。
        self._record_acceptance(entry, slip, "提交受理")
        entry.update({
            "归属海域": area,
            "采样时段": period,
            "样方记录": [item["样方记录"] for item in attribution],
            "并样确认单号": slip["确认单号"],
            "状态说明": "已提交（并样确认单待复核）",
            # 提交评估只“受理”并样确认单，复核通过才进入已复核；详见并样复核工作台。
            "status": "已评估",
            "pending": True,
            "abnormal": bool(overlap_reasons),
        })
        if "物种丰富度" in values:
            entry["物种丰富度"] = values.get("物种丰富度")
        if "Shannon指数" in values:
            entry["Shannon指数"] = values.get("Shannon指数")
        if "Simpson指数" in values:
            entry["Simpson指数"] = values.get("Simpson指数")
        return entry, (
            f"并样确认单 {slip['确认单号']} 已随提交评估受理，"
            f"覆盖面积 {slip['合计覆盖面积']} ㎡、物种数 {slip['合并物种数']}，可继续复核"
        )

    # ---------- 复核通过：只有已核清覆盖范围的组合可以正式完成 ----------
    def _approve(self, entry: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        if entry.get("status") == "已复核":
            return None, "该评估已复核，冻结的确认面积与种数不再变动"
        impact = self._correction_impact(entry)
        if impact and impact.get("影响本次评估"):
            return None, (
                f"底栖记录{impact['底栖记录']}的更正尚未确认，覆盖范围未核清，不能正式完成复核；"
                f"待补样方：{'、'.join(self._missing_quadrats(entry, impact))}"
            )
        slip = self._accepted_slip(entry)
        if slip is None:
            slip = self._create_slip_from_entry(entry)
            if slip is None:
                return None, "尚未受理并样确认单，不能正式完成复核"

        blocked = self._coverage_blockers(entry, slip)
        if blocked:
            return None, "覆盖范围未核清，不能正式完成复核：" + "；".join(blocked)

        evidence = sample_evidence(slip["样方记录"])
        if not evidence["restorable"]:
            return None, "取样证据无法还原为范围互不重复的一组样方：" + "；".join(evidence["conflicts"])

        # 每个成功复核的物种数都由这组样方证据还原：确认物种数取样方物种数累加值，
        # 每次成功复核都能逐样方还原，且与覆盖面积同一组证据。
        species_total = int(_as_float(slip.get("合并物种容量")))
        if species_total <= 0:
            species_total = int(_as_float(slip.get("合并物种数")))

        # 已复核：冻结当时确认的面积与种数
        entry.update({
            "并样确认单号": slip["确认单号"],
            "确认覆盖面积": slip["合计覆盖面积"],
            "确认物种数": species_total,
            "物种丰富度": species_total,
            "样方记录": slip["样方记录"],
            "status": "已复核",
            "pending": False,
            "abnormal": False,
            "复核冻结": True,
        })
        self._record_acceptance(entry, slip, "复核受理")
        return entry, (
            f"复核通过：冻结确认覆盖面积 {slip['合计覆盖面积']} ㎡、物种数 {species_total}，"
            f"由 {len(slip['样方记录'])} 个范围互不重复的样方还原"
        )

    # ---------- 重开复核：补样方 / 处理更正 ----------
    def _reopen(
        self, entry: dict[str, Any], values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        if entry.get("status") == "已复核":
            return None, "已复核评估冻结了确认面积与种数，不能直接重开；请先申请重算"
        previous = self._latest_acceptance(int(entry["id"]))
        if previous is None:
            return None, "没有找到原并样受理记录，无法重开复核；请先重新提交并样确认单"
        entry["status"] = "已评估"
        entry["pending"] = True
        missing_before = self._missing_quadrats(entry, self._correction_impact(entry))
        extra = _ids(values.get("样方记录"))
        if extra:
            merged = list(dict.fromkeys([*previous.get("样方记录", []), *extra]))
            entry["样方记录"] = merged
        entry["重开依据"] = previous.get("受理单号")
        # 重开时按当前样方重新形成并样确认单并受理，覆盖旧确认单号。
        area = _norm(entry.get("归属海域")) or _norm(entry.get("评估区域"))
        period = _norm(entry.get("采样时段"))
        attribution, rejected = self._check_attribution(_selected_ids(entry), area, period)
        if rejected:
            problem = "；".join(
                f"样方{item['样方记录']}归属{item['所属海域'] or '未知海域'}" for item in rejected
            )
            return entry, (
                f"已按受理单 {previous.get('受理单号')} 重开复核，原组合已受理；"
                f"但所选样方仍不能并样：{problem}，不能计入{area}本时段的覆盖范围"
            )
        duplicates = [item["样方记录"] for item in attribution if item["is_duplicate"]]
        # 补入的新样方本身重叠，说明补样仍不成立；否则按更正剔除旧的重叠样方（明确列出）。
        extra_duplicates = [item for item in duplicates if item in extra]
        if extra_duplicates or (duplicates and not extra):
            problem = "；".join(sorted({
                item["overlap_reason"] for item in attribution
                if item["is_duplicate"] and item["样方记录"] in extra_duplicates
            }))
            return entry, (
                f"已按受理单 {previous.get('受理单号')} 重开复核，原组合已受理；"
                f"所选样方仍不能并样：{problem or '覆盖范围重叠'}。需补样方："
                f"{'、'.join(missing_before) or '改用范围互不重复的不同深度样方'}"
            )
        kept = [item for item in attribution if item["样方记录"] not in duplicates]
        slip = self._create_slip(entry, kept, area, period)
        self._record_acceptance(entry, slip, "重开受理")
        entry["并样确认单号"] = slip["确认单号"]
        entry["样方记录"] = slip["样方记录"]
        entry.pop("更正影响", None)
        dropped = f"剔除重叠样方{'、'.join(duplicates)}；" if duplicates else ""
        remaining = self._missing_quadrats(entry, self._correction_impact(entry))
        return entry, (
            f"已按受理单 {previous.get('受理单号')} 重开复核，原组合已受理；{dropped}"
            f"补入样方{'、'.join(extra) or '无'}后形成并样确认单 {slip['确认单号']}"
            f"（面积 {slip['合计覆盖面积']} ㎡、种数 {slip['合并物种数']}）；"
            f"仍需补样方：{'、'.join(remaining) or '无'}"
        )

    # ---------- 并样复核：生成回执，可被暂扣 ----------
    def _combine_review(
        self, entry: dict[str, Any], values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        slip = self._accepted_slip(entry)
        if slip is None:
            # 缺少记录条目时按评估上已保存的样方还原确认单，形成回执。
            slip = self._create_slip_from_entry(entry)
        if slip is None:
            return None, "原并样确认单尚未受理，无法发起并样复核"
        blocked = self._coverage_blockers(entry, slip)
        hold = bool(values.get("暂扣回执"))
        receipt = {
            "id": store.aux_next_id("combine_receipt"),
            "回执号": f"HZ{store.aux_next_id('combine_receipt'):03d}",
            "评估记录": entry.get("id"),
            "确认单号": slip.get("确认单号"),
            "原组合已受理": True,
            "样方记录": list(slip.get("样方记录", [])),
            "合计覆盖面积": slip.get("合计覆盖面积"),
            "合并物种数": slip.get("合并物种数"),
            "状态": "暂扣" if hold else ("覆盖范围未核清" if blocked else "可复核"),
            "阻塞原因": blocked,
            "待补样方": self._missing_quadrats(entry, self._correction_impact(entry)),
        }
        store.aux_rows("combine_receipt").append(receipt)
        entry["并样复核回执"] = receipt["回执号"]
        if hold:
            entry["回执状态"] = "暂扣"
            return entry, (
                f"并样复核回执 {receipt['回执号']} 已生成并暂扣："
                f"原组合已受理 {receipt['确认单号']}，覆盖范围未核清前不反馈复核结论"
            )
        if blocked:
            entry["回执状态"] = "覆盖范围未核清"
            return entry, (
                f"并样复核回执 {receipt['回执号']}：原组合已受理，但覆盖范围未核清——"
                + "；".join(blocked)
                + f"；待补样方：{'、'.join(receipt['待补样方'])}"
            )
        entry["回执状态"] = "可复核"
        return entry, (
            f"并样复核回执 {receipt['回执号']}：原组合已受理，覆盖范围已核清，可正式复核"
        )

    def receipts_for(self, entry_id: int) -> list[dict[str, Any]]:
        return [
            row for row in store.aux_rows("combine_receipt")
            if row.get("评估记录") == entry_id
        ]

    # ---------- 重选并复核：未复核的更正指出重叠时的入口 ----------
    def _reselect(
        self, entry: dict[str, Any], values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        if entry.get("status") == "已复核":
            return None, "已复核评估冻结了确认面积与种数，不能直接重选；请先申请重算"
        selected = _selected_ids(entry, values)
        if not selected:
            return None, "请先挑选新的样方记录再重选并复核"
        area = _norm(values.get("归属海域")) or _norm(entry.get("归属海域")) or _norm(entry.get("评估区域"))
        period = _norm(values.get("采样时段")) or _norm(entry.get("采样时段"))
        attribution, rejected = self._check_attribution(selected, area, period)
        if rejected:
            detail = "；".join(
                f"样方{item['样方记录']}归属{item['所属海域'] or '未知海域'}" for item in rejected
            )
            return None, f"并样核对未通过：{detail}，不能计入{area}本时段的覆盖范围"
        duplicates = [item for item in attribution if item["is_duplicate"]]
        if duplicates:
            return None, "；".join(sorted({item["overlap_reason"] for item in duplicates}))
        slip = self._create_slip(entry, attribution, area, period)
        self._record_acceptance(entry, slip, "重选受理")
        entry.update({
            "归属海域": area,
            "采样时段": period,
            "样方记录": slip["样方记录"],
            "并样确认单号": slip["确认单号"],
            "status": "已评估",
            "pending": True,
            "abnormal": False,
            "状态说明": "已重选样方并受理新的并样确认单",
        })
        entry.pop("更正影响", None)
        entry["回执状态"] = ""
        return entry, (
            f"已重选样方并受理新的并样确认单 {slip['确认单号']}："
            f"覆盖面积 {slip['合计覆盖面积']} ㎡、物种数 {slip['合并物种数']}，可继续复核"
        )

    # ---------- 形成并样确认单（挑选样方时） ----------
    def form_slip(
        self, entry: dict[str, Any], values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, str]:
        if entry.get("status") == "已复核":
            return None, "已复核评估已冻结，如需重新并样请先申请重算"
        selected = _selected_ids(entry, values)
        if not selected:
            return None, "请先挑选至少一份底栖样方记录"
        area = _norm(values.get("归属海域")) or _norm(entry.get("归属海域")) or _norm(entry.get("评估区域"))
        period = _norm(values.get("采样时段")) or _norm(entry.get("采样时段"))
        if not area:
            return None, "缺少评估归属海域，无法核对样方归属"
        attribution, rejected = self._check_attribution(selected, area, period)
        if rejected:
            detail = "；".join(
                f"样方{item['样方记录']}（{item['调查站点']}）归属{item['所属海域'] or '未知海域'}"
                for item in rejected
            )
            return None, f"并样核对未通过：{detail}，不能计入{area}本时段的覆盖范围"
        duplicates = sorted({
            item["overlap_reason"] for item in attribution
            if item["is_duplicate"] and item.get("overlap_reason")
        })
        if duplicates:
            return None, "；".join(duplicates)
        existing = self._draft_slip(entry)
        if existing is not None and existing.get("样方记录") == [i["样方记录"] for i in attribution]:
            return existing, f"沿用并样确认单 {existing['确认单号']}（待提交受理）"
        slip = self._create_slip(entry, attribution, area, period)
        slip["status"] = "待提交"
        entry["并样确认单号"] = slip["确认单号"]
        entry["样方记录"] = slip["样方记录"]
        entry["归属海域"] = area
        entry["采样时段"] = period
        return slip, (
            f"并样确认单 {slip['确认单号']} 已形成：覆盖面积 {slip['合计覆盖面积']} ㎡、"
            f"物种数 {slip['合并物种数']}，提交评估时一并受理"
        )

    def _draft_slip(self, entry: dict[str, Any]) -> dict[str, Any] | None:
        number = _norm(entry.get("并样确认单号"))
        if not number:
            return None
        for slip in store.aux_rows("combine_confirmation"):
            if slip.get("确认单号") == number and slip.get("status") in ("待提交", "已受理"):
                return slip
        return None

    # ---------- 归属核对 ----------
    def _check_attribution(
        self, selected: list[str], area: str, period: str
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        attribution: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []
        for entry_id in selected:
            entry = benthos_entry(entry_id)
            if entry is None:
                continue
            item = {
                "样方记录": str(entry.get("id")),
                "调查站点": entry.get("调查站点"),
                "所属海域": _norm(entry.get("所属海域")),
                "采样时段": _norm(entry.get("采样时段")),
                "采样深度": _norm(entry.get("采样深度")),
                # 并样按记录上已受理的底质范围核对；待确认的更正另行阻断复核。
                "底质范围": record_range(entry),
                "覆盖面积": record_area(entry),
                "物种数": int(_as_float(entry.get("物种数"))),
                "is_duplicate": False,
                "overlap_reason": "",
            }
            # 归属优先：海域不同或时段不同直接过滤，不因工具型号/物种名相同而放行
            if item["所属海域"] and item["所属海域"] != area:
                rejected.append(item)
                continue
            if period and item["采样时段"] and item["采样时段"] != period:
                rejected.append(item)
                continue
            attribution.append(item)

        # 同一采样点同一时段同一底质范围只能采用一份覆盖面积；确属不同深度的两个样方各占一份。
        # 范围相同、深度也相同的两份记录，本质上是一段范围被数了两遍，不能并样。
        groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
        for item in attribution:
            key = (item["调查站点"], item["采样时段"], item["底质范围"])
            groups.setdefault(key, []).append(item)
        for (station, period_value, range_value), items in groups.items():
            depths = {item["采样深度"] for item in items}
            distinct_depth = "" not in depths and len(depths) == len(items)
            if distinct_depth:
                continue  # 每个样方深度都不同，可以各占一份
            # 同组内深度重复的样方：保留第一个，其余标为重叠，需重选。
            seen_depths: set[str] = set()
            for item in items:
                if item["采样深度"] not in seen_depths:
                    seen_depths.add(item["采样深度"])
                    continue
                item["is_duplicate"] = True
                item["overlap_reason"] = (
                    f"样方{item['样方记录']}在同一采样点{station}{period_value}的{range_value}"
                    f"同一深度{item['采样深度'] or '未注明'}上重复计一份覆盖面积；"
                    f"只有确属不同深度才能各占一份，请重选不同深度样方"
                )
        return attribution, rejected

    # ---------- 并样确认单 / 受理单 ----------
    def _next_slip_no(self) -> str:
        seq = len(store.aux_rows("combine_confirmation")) + 1
        return f"BZ-{entry_year()}-{seq:03d}"

    def _create_slip(
        self,
        entry: dict[str, Any],
        attribution: list[dict[str, Any]],
        area: str,
        period: str,
    ) -> dict[str, Any]:
        rows: list[dict[str, Any]] = []
        species = set()
        total_area = 0.0
        total_species = 0
        for item in attribution:
            entry_row = benthos_entry(item["样方记录"]) or {}
            species.update(_species(entry_row.get("物种组成")))
            total_species += int(_as_float(entry_row.get("物种数")))
            total_area += item["覆盖面积"]
            rows.append(item)
        slip = {
            "id": store.aux_next_id("combine_confirmation"),
            "确认单号": self._next_slip_no(),
            "评估记录": entry.get("id"),
            "评估区域": entry.get("评估区域"),
            "归属海域": area,
            "采样时段": period,
            "样方记录": [item["样方记录"] for item in rows],
            "样方明细": rows,
            "合计覆盖面积": round(total_area, 4),
            # 物种数按样方证据逐项累加，范围互不重复的样方各贡献一次，复核后可逐样方还原。
            "合并物种数": total_species,
            "合并物种容量": total_species,
            "物种名称": sorted(species),
            "status": "已受理",
            "受理时间": entry_year(),
        }
        store.aux_rows("combine_confirmation").append(slip)
        return slip

    def _create_slip_from_entry(self, entry: dict[str, Any]) -> dict[str, Any] | None:
        selected = _selected_ids(entry)
        if not selected:
            return None
        area = _norm(entry.get("归属海域")) or _norm(entry.get("评估区域"))
        period = _norm(entry.get("采样时段"))
        attribution, rejected = self._check_attribution(selected, area, period)
        valid = [item for item in attribution if not item["is_duplicate"]]
        if not valid:
            return None
        return self._create_slip(entry, valid, area, period)

    def _accepted_slip(self, entry: dict[str, Any]) -> dict[str, Any] | None:
        number = _norm(entry.get("并样确认单号"))
        if not number:
            return None
        for slip in store.aux_rows("combine_confirmation"):
            if slip.get("确认单号") == number and slip.get("status") == "已受理":
                # 回填一次受理单，便于“原组合是否已被受理”的查询
                self._record_acceptance(entry, slip, "复核受理")
                return slip
        return None

    def _record_acceptance(
        self, entry: dict[str, Any], slip: dict[str, Any], kind: str
    ) -> None:
        acceptances = store.aux_rows("combine_acceptance")
        for row in acceptances:
            if (
                row.get("评估记录") == entry.get("id")
                and row.get("确认单号") == slip.get("确认单号")
                and row.get("受理类型") == kind
            ):
                return
        acceptances.append({
            "id": store.aux_next_id("combine_acceptance"),
            "受理单号": f"SL-{entry.get('id')}-{len(acceptances) + 1:02d}",
            "评估记录": entry.get("id"),
            "评估区域": entry.get("评估区域"),
            "确认单号": slip.get("确认单号"),
            "受理类型": kind,
            "样方记录": list(slip.get("样方记录", [])),
            "合计覆盖面积": slip.get("合计覆盖面积"),
            "合并物种数": slip.get("合并物种数"),
            "归属海域": slip.get("归属海域"),
            "采样时段": slip.get("采样时段"),
            "status": "已受理",
        })

    def _latest_acceptance(self, entry_id: int) -> dict[str, Any] | None:
        found = [
            row for row in store.aux_rows("combine_acceptance")
            if row.get("评估记录") == entry_id and row.get("status") == "已受理"
        ]
        if found:
            return found[-1]
        # 兼容既有受理编号（种子/历史数据）：确认单号已存在即视为原组合已被受理。
        entry = store.find(self.MODULE, entry_id)
        if entry and _norm(entry.get("并样确认单号")):
            return {
                "受理单号": f"SL-{entry_id}-LEGACY",
                "评估记录": entry_id,
                "确认单号": entry.get("并样确认单号"),
                "样方记录": _selected_ids(entry),
                "合计覆盖面积": entry.get("确认覆盖面积"),
                "合并物种数": entry.get("确认物种数"),
                "归属海域": entry.get("归属海域"),
                "采样时段": entry.get("采样时段"),
                "受理类型": "既有受理",
                "status": "已受理",
            }
        return None

    # ---------- 更正影响 ----------
    def _correction_impact(self, entry: dict[str, Any]) -> dict[str, Any] | None:
        selected = _selected_ids(entry)
        frozen = entry.get("status") == "已复核"
        for entry_id in selected:
            correction = self._correction_for(entry_id)
            if correction is None:
                continue
            detail = {
                "底栖记录": entry_id,
                "更正单号": correction.get("id"),
                "状态": correction.get("status"),
                "更正前范围": correction.get("原底质范围"),
                "更正后范围": correction.get("更正后底质范围"),
                "更正前面积": correction.get("原覆盖面积"),
                "更正后面积": correction.get("更正后覆盖面积"),
                "影响本次评估": not frozen,
                "说明": (
                    "该评估已复核，冻结当时确认的面积与种数，更正不改变已复核结果"
                    if frozen else
                    "该评估尚未复核通过，更正将影响本次并样：需按更正后范围补样方并重新复核"
                ),
                "可重新挑选样方": not frozen,
            }
            return detail
        return None

    def _correction_for(self, entry_id: Any) -> dict[str, Any] | None:
        """本次评估所选样方上的更正；待确认优先，已确认也保留供回溯。"""
        rows = [
            row for row in store.aux_rows("benthos_correction")
            if str(row.get("底栖记录")) == str(entry_id)
        ]
        if not rows:
            return None
        pending = [row for row in rows if row.get("status") != "已确认"]
        return (pending or rows)[-1]

    # ---------- 覆盖范围核清 & 待补样方 ----------
    def _coverage_blockers(self, entry: dict[str, Any], slip: dict[str, Any]) -> list[str]:
        blockers: list[str] = []
        ranges: list[str] = []
        for entry_id in slip.get("样方记录", []):
            record = benthos_entry(entry_id)
            if record is None:
                blockers.append(f"样方{entry_id}已不存在")
                continue
            correction = pending_correction_for(entry_id)
            if correction is not None:
                blockers.append(
                    f"样方{entry_id}底质范围更正待确认（{correction.get('原底质范围')}"
                    f"→{correction.get('更正后底质范围')}）"
                )
            ranges.append(record_range(record))
        dupes = sorted({name for name in ranges if ranges.count(name) > 1})
        if dupes:
            blockers.append(f"覆盖范围重复：{'、'.join(dupes)}，需补不同深度或不同范围的样方")
        return blockers

    def _missing_quadrats(
        self, entry: dict[str, Any], impact: dict[str, Any] | None
    ) -> list[str]:
        missing: list[str] = []
        if not impact or not impact.get("影响本次评估"):
            return missing
        target = _norm(impact.get("更正后范围"))
        corrected = _norm(impact.get("底栖记录"))
        missing.append(f"更正后范围 {target} 的补采样方")
        # 更正确认后，同一站点同一时段同一深度的另一方已与更正记录覆盖同段范围，需重选。
        corrected_row = benthos_entry(corrected) or {}
        for entry_id in _selected_ids(entry):
            if entry_id == corrected:
                continue
            other = benthos_entry(entry_id) or {}
            if (
                other.get("调查站点") == corrected_row.get("调查站点")
                and other.get("采样时段") == corrected_row.get("采样时段")
                and _norm(other.get("底质范围")) == target
                and _norm(other.get("采样深度")) == _norm(corrected_row.get("采样深度"))
            ):
                missing.append(f"重选样方 {entry_id}（与更正后记录同段同深度，改用不同深度样方）")
        return missing


# ---------- 模块级辅助 ----------
def _species(value: Any) -> set[str]:
    text = str(value or "").replace("，", "+").replace("、", "+").replace(",", "+")
    return {part.strip() for part in text.split("+") if part.strip()}


def entry_year() -> str:
    rows = store.rows("biodiversity_index")
    dates = sorted(_norm(row.get("评估日期")) for row in rows if _norm(row.get("评估日期")))
    return dates[-1][:7] if dates else "2026-11"
