"""溯源码换码核证：损坏外箱换码后，核证新旧码指向同一只已验箱。

换码不改变查验结论，只更新箱上的溯源码。核证必须落到查验单，
否则提货申请无法判断能否沿用原查验。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store


def find_code(code_reg: str) -> dict[str, Any] | None:
    """按溯源码号或登记编号查溯源码记录。"""
    code_reg = str(code_reg or "").strip()
    if not code_reg:
        return None
    return (
        store.find_by_field("trace_code", "溯源码号", code_reg)
        or store.find_by_field("trace_code", "登记编号", code_reg)
    )


def code_batch(code_reg: str) -> str:
    record = find_code(code_reg)
    if record is None:
        return ""
    return str(record.get("关联仓储批次") or record.get("关联批次") or "")


class TraceReplacementService(BaseModuleService):
    MODULE = "trace_replacement"
    ENTITY = "换码核证单"
    LIST_FIELDS = [
        "换码单号", "关联查验单", "关联批次", "原溯源码", "新溯源码",
        "核证结论", "换码日期", "操作人", "登记编号", "负责人",
        "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["换码单号", "关联查验单", "原溯源码", "新溯源码", "核证结论"]
    STATUS_ORDER = ["草稿", "待核证", "已核证", "已作废"]
    ACTION_RULES = {"核证换码": "已核证", "作废换码": "已作废"}
    NEGATIVE_ACTIONS = ["作废换码"]
    ACTION_HOLD = None
    SKIP_CASCADE = True
    EXTRA_FIELDS = ["核证结论"]

    def _validate_entry(self, values: dict[str, Any]) -> list[str]:
        errors: list[str] = []
        inspection_no = str(values.get("关联查验单") or "").strip()
        inspection = store.find_by_field("trace_inspection", "查验单号", inspection_no)
        if inspection is None:
            return [f"查验单 {inspection_no} 不存在，换码无法回指已验箱"]

        old_code = str(values.get("原溯源码") or "").strip()
        new_code = str(values.get("新溯源码") or "").strip()
        batch_reg = str(values.get("关联批次") or inspection.get("关联批次") or "").strip()
        if not batch_reg:
            errors.append("缺少关联批次，无法核证换码")
        elif batch_reg != str(inspection.get("关联批次") or ""):
            errors.append(
                f"批次 {batch_reg} 与查验单 {inspection_no} 的批次 "
                f"{inspection.get('关联批次')} 不一致"
            )

        old_record = find_code(old_code)
        new_record = find_code(new_code)
        if old_record is None:
            errors.append(f"原溯源码 {old_code} 不存在")
        if new_record is None:
            errors.append(f"新溯源码 {new_code} 不存在")

        if old_record and new_record:
            old_batch = str(old_record.get("关联仓储批次") or old_record.get("关联批次") or "")
            new_batch = str(new_record.get("关联仓储批次") or new_record.get("关联批次") or "")
            if old_batch != new_batch:
                errors.append(
                    f"新旧码分别指向批次 {old_batch} / {new_batch}，不是同一只箱"
                )
            if batch_reg and old_batch != batch_reg:
                errors.append(f"原溯源码 {old_code} 不属于批次 {batch_reg}")
            if batch_reg and new_batch != batch_reg:
                errors.append(f"新溯源码 {new_code} 不属于批次 {batch_reg}")

        # 同一查验单只允许一条未作废的换码关系，避免给出互相矛盾的结论。
        for row in store.rows(self.MODULE):
            if (
                row.get("关联查验单") == inspection_no
                and row.get("status") not in ("已作废",)
                and row.get("换码单号") != values.get("换码单号")
            ):
                errors.append(
                    f"查验单 {inspection_no} 已有未作废的换码核证单 {row.get('换码单号')}"
                )
        return errors

    def _validate_action(self, entry: dict[str, Any], action: str) -> str | None:
        if action in ("核证换码", "作废换码"):
            inspection_no = str(entry.get("关联查验单") or "")
            inspection = store.find_by_field("trace_inspection", "查验单号", inspection_no)
            if inspection is None:
                return f"查验单 {inspection_no} 不存在，无法{action}"
            # 换码是仓储现场核证动作，不因订单已下达而失效；
            # 但已重签的查验不能再追加换码结论。
            if inspection.get("核查状态") == "已转重新签验":
                return f"查验单 {inspection_no} 已进入重新签验，不能再{action}"
        if action == "核证换码":
            conclusion = str(entry.get("核证结论") or "")
            if conclusion != "同一只已验箱":
                return (
                    f"核证结论为「{conclusion}」，新旧码未核为同一只已验箱，"
                    f"不能以已核证状态放行"
                )
        return None

    def _after_action(self, entry: dict[str, Any], action: str) -> str | None:
        if action == "核证换码":
            entry["核证结论"] = str(entry.get("核证结论") or "")
        elif action == "作废换码":
            entry["核证结论"] = str(entry.get("核证结论") or "")
        return None
