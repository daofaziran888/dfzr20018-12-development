"""采购订单领域服务：校验仓储批次已确认，下达订单时消费采购溯源查验单。

下达订单必须与查验单消费在同一事务里完成：订单一旦下达，本单绑定的
查验单即标记为已消费，不能再被重复使用；同时拒绝夹带未经检验的同品种箱。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.trace_inspection import split_boxes
from app.store import store


class PurchaseService(BaseModuleService):
    MODULE = "purchase"
    ENTITY = "订单"
    OPERATION_TERM = "下达订单"
    LIST_FIELDS = ["采购商", "药材品种", "订购数量", "交货日期", "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["采购商", "药材品种", "订购数量"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"下达订单": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
    ACTION_HOLD = None
    TRANSACTION_MODULES = ["trace_inspection"]
    EXTRA_FIELDS = ["关联溯源查验单", "纳入箱号"]

    def _find_inspection(self, entry: dict[str, Any]) -> dict[str, Any] | None:
        """只找本订单自己的查验单；绝不消费其他订单绑定的查验单。"""
        reg = str(entry.get("关联溯源查验单") or "").strip()
        if reg:
            inspection = store.find_by_field("trace_inspection", "查验单号", reg)
            if inspection is not None and str(inspection.get("关联订单") or "") == str(
                entry.get("登记编号") or ""
            ):
                return inspection
            return None
        # 未显式绑定查验单时，按订单号找该订单的有效查验单。
        order_reg = str(entry.get("登记编号") or "").strip()
        if not order_reg:
            return None
        candidates = [
            row for row in store.rows("trace_inspection")
            if row.get("关联订单") == order_reg and row.get("status") != "已撤回"
        ]
        if candidates:
            return sorted(candidates, key=lambda row: int(row.get("id", 0)))[-1]
        return None

    def _uninspected_overlap(self, inspection: dict[str, Any], entry: dict[str, Any]) -> list[str]:
        uninspected = {str(box) for box in split_boxes(inspection.get("未验箱号"))}
        included = {str(box) for box in split_boxes(entry.get("纳入箱号"))}
        return sorted(uninspected & included)

    def _validate_entry(self, values: dict[str, Any]) -> list[str]:
        errors = []
        warehouse_id = values.get("关联仓储批次")
        if warehouse_id:
            wh = store.find_by_field("warehouse", "登记编号", warehouse_id)
            if wh is None:
                errors.append(f"仓储批次 {warehouse_id} 不存在")
            elif wh.get("status") != "已确认":
                errors.append(f"仓储批次 {warehouse_id} 状态为 {wh.get('status')}，需先确认入库")
        # 指定查验单时必须属于同一订单和同一批次。
        inspection_reg = str(values.get("关联溯源查验单") or "").strip()
        if inspection_reg:
            inspection = store.find_by_field("trace_inspection", "查验单号", inspection_reg)
            if inspection is None:
                errors.append(f"查验单 {inspection_reg} 不存在")
            else:
                if str(inspection.get("关联订单") or "") != str(values.get("登记编号") or ""):
                    errors.append(
                        f"查验单 {inspection_reg} 绑定订单 {inspection.get('关联订单')}，"
                        f"不能用于订单 {values.get('登记编号')}"
                    )
                if warehouse_id and str(inspection.get("关联批次") or "") != str(warehouse_id):
                    errors.append(
                        f"查验单 {inspection_reg} 绑定批次 {inspection.get('关联批次')}，"
                        f"不能用于批次 {warehouse_id}"
                    )
        return errors

    def _validate_action(self, entry: dict[str, Any], action: str) -> str | None:
        if action in ("下达订单", "提交确认"):
            warehouse_id = entry.get("关联仓储批次")
            if warehouse_id:
                wh = store.find_by_field("warehouse", "登记编号", warehouse_id)
                if wh and wh.get("status") != "已确认":
                    return f"仓储批次 {warehouse_id} 未确认，无法{action}"

        if action == "下达订单":
            inspection = self._find_inspection(entry)
            if inspection is not None:
                if inspection.get("status") == "已消费":
                    return (
                        f"查验单 {inspection.get('查验单号')} 已被订单 "
                        f"{inspection.get('消费订单') or ''} 消费，不能重复使用"
                    )
                if inspection.get("授权状态") != "完整有效":
                    return (
                        f"查验单 {inspection.get('查验单号')} 授权状态为 "
                        f"{inspection.get('授权状态')}，下单前需重新签验"
                    )
                # 未经检验的同品种箱不能随本次下达。
                overlap = self._uninspected_overlap(inspection, entry)
                if overlap:
                    return (
                        "本次下达包含未经检验的同品种箱："
                        + "、".join(overlap)
                        + "，请剔除或先行补检"
                    )
        return None

    def _after_action(self, entry: dict[str, Any], action: str) -> str | None:
        if action != "下达订单":
            return None
        inspection = self._find_inspection(entry)
        if inspection is None:
            # 历史订单可能早于查验制度建立，没有查验单时不阻断既有流程。
            return None
        if inspection.get("status") == "已消费":
            return (
                f"查验单 {inspection.get('查验单号')} 已被订单 "
                f"{inspection.get('消费订单') or ''} 消费，不能重复使用"
            )
        overlap = self._uninspected_overlap(inspection, entry)
        if overlap:
            return (
                "本次下达包含未经检验的同品种箱："
                + "、".join(overlap)
                + "，请剔除或先行补检"
            )
        inspection["status"] = "已消费"
        inspection["pending"] = False
        inspection["消费订单"] = entry.get("登记编号")
        inspection["消费时间"] = entry.get("交货日期")
        inspection["授权状态"] = "已消费"
        entry["关联溯源查验单"] = inspection.get("查验单号")
        return None
