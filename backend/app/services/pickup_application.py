"""提货申请：换码、临时权限撤收与提货冲突时，告知能否凭原查验办理。

提货申请按查验单绑定订单和批次，核验时即时判定：
- 仍可凭原查验办理（已签发的脱敏结果在 + 换码核为同一只已验箱）；
- 已进入重新签验（换码未核证、无脱敏结果、查验单重签或夹带未验箱）。
已经开始的原申请继续可查，不会因为下单消费了查验单就被抹掉。
"""
from __future__ import annotations

import re
from typing import Any

from app.services.base import BaseModuleService
from app.services.trace_inspection import resolve_pickup, _replacement_for_inspection
from app.store import store


def split_boxes(value: Any) -> list[str]:
    """把「已验箱号/未验箱号/纳入箱号」统一解析成列表。"""
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value if str(item).strip()]
    return [item for item in re.split(r"[,，、;；\s]+", str(value)) if item]


class PickupApplicationService(BaseModuleService):
    MODULE = "pickup_application"
    ENTITY = "提货申请"
    LIST_FIELDS = [
        "提货单号", "关联查验单", "关联订单", "关联批次", "提货日期",
        "纳入箱号", "核验结论", "办理状态", "登记编号", "负责人",
        "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["提货单号", "关联查验单", "提货日期"]
    STATUS_ORDER = ["草稿", "待核验", "可凭原查验办理", "已转重新签验", "已撤回"]
    ACTION_RULES = {"核验提货": "可凭原查验办理", "转重新签验": "已转重新签验", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
    ACTION_HOLD = None
    SKIP_CASCADE = True
    # 转重新签验会回写查验单的重签标记，必须与申请状态同事务提交。
    TRANSACTION_MODULES = ["trace_inspection"]
    EXTRA_FIELDS = ["纳入箱号", "核验结论", "核验原因", "可凭原查验证据"]

    def _inspection(self, reg: str) -> dict[str, Any] | None:
        return store.find_by_field("trace_inspection", "查验单号", str(reg or "").strip())

    def _validate_entry(self, values: dict[str, Any]) -> list[str]:
        inspection_no = str(values.get("关联查验单") or "").strip()
        inspection = self._inspection(inspection_no)
        if inspection is None:
            return [f"查验单 {inspection_no} 不存在，提货申请无法绑定查验"]

        # 提货必须落在查验单授权的订单/批次上。
        order_reg = str(values.get("关联订单") or inspection.get("关联订单") or "").strip()
        batch_reg = str(values.get("关联批次") or inspection.get("关联批次") or "").strip()
        if order_reg and order_reg != str(inspection.get("关联订单") or ""):
            return [
                f"提货申请订单 {order_reg} 与查验单 {inspection_no} 的订单 "
                f"{inspection.get('关联订单')} 不一致"
            ]
        if batch_reg and batch_reg != str(inspection.get("关联批次") or ""):
            return [
                f"提货申请批次 {batch_reg} 与查验单 {inspection_no} 的批次 "
                f"{inspection.get('关联批次')} 不一致"
            ]

        # 同一天的同一查验单只允许一张未撤回的提货申请，避免重复提货。
        for row in store.rows(self.MODULE):
            if (
                row.get("关联查验单") == inspection_no
                and row.get("提货日期") == values.get("提货日期")
                and row.get("status") != "已撤回"
            ):
                return [
                    f"查验单 {inspection_no} 在 {values.get('提货日期')} 已有提货申请 "
                    f"{row.get('提货单号')}"
                ]
        return []

    def _application_boxes(self, entry: dict[str, Any]) -> dict[str, Any]:
        entry = dict(entry)
        entry["纳入箱号"] = split_boxes(entry.get("纳入箱号"))
        return entry

    def evaluate(self, entry: dict[str, Any]) -> dict[str, Any]:
        inspection = self._inspection(str(entry.get("关联查验单") or ""))
        replacement = _replacement_for_inspection(inspection) if inspection else None
        return resolve_pickup(inspection, replacement, self._application_boxes(entry))

    def _validate_action(self, entry: dict[str, Any], action: str) -> str | None:
        if action == "核验提货":
            result = self.evaluate(entry)
            if result["code"] != "ORIGINAL_INSPECTION":
                return (
                    f"提货申请核验为「{result['decision']}」：{result['reason']}；"
                    f"请改走重新签验后再提货"
                )
        if action == "转重新签验":
            inspection = self._inspection(str(entry.get("关联查验单") or ""))
            if inspection is None:
                return f"查验单 {entry.get('关联查验单')} 不存在"
            if str(inspection.get("授权状态") or "") == "已撤回":
                return f"查验单 {inspection.get('查验单号')} 已撤回，无法转重新签验"
        return None

    def _after_action(self, entry: dict[str, Any], action: str) -> str | None:
        if action == "核验提货":
            result = self.evaluate(entry)
            entry["核验结论"] = result["decision"]
            entry["核验原因"] = result["reason"]
            entry["办理状态"] = result["decision"]
            result = {**result, "evidence": result.get("evidence", {})}
            entry["可凭原查验证据"] = result["evidence"]
        elif action == "转重新签验":
            entry["办理状态"] = "已转重新签验"
            inspection = self._inspection(str(entry.get("关联查验单") or ""))
            if inspection is not None:
                inspection["核查状态"] = "已转重新签验"
                inspection["重签标记"] = True
        elif action == "撤回记录":
            entry["办理状态"] = "已撤回"
        return None
