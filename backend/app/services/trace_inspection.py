"""采购溯源查验单：按采购订单 + 批次限定明细查阅范围的受控共享凭证。

溯源码只承担一般公开查阅（对外产地、品种）。需要按采购单核对样本、
抽样覆盖和脱敏查验结果时，由验货员签发本查验单；明细查阅只对单内
指定的采购员、订单和批次生效，不能跨采购员或跨批次复用。

三类信息的可见边界：
- 匿名扫码：只看对外产地与品种，看不到供应单位联系人、原始结果、
  也看不到采购方内部复核结果；
- 授权采购员：可核对样本编号、查验人、抽样覆盖、换码关系与已签发的
  脱敏查验结果，但永远看不到完整报告和采购方内部复核结果；
- 验货员：仅在完整查阅权限有效时可看到完整报告与内部复核。

临时报告权限与查验单本身分离：临时二维码撤收后，采购员仍可凭自己的
订单核回样本编号、查验人和换码关系，但从旧二维码不能再取报告；
已签发的脱敏查验结果作为证据继续留在单内。
"""
from __future__ import annotations

import re
from typing import Any

from app.services.base import BaseModuleService
from app.store import store


def split_boxes(value: Any) -> list[str]:
    """把「箱号」字段统一解析成列表，兼容逗号串、顿号和真正的列表。"""
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value if str(item).strip()]
    return [item for item in re.split(r"[,，、;；\s]+", str(value)) if item]


class InspectionScopeError(Exception):
    """查阅范围不匹配：调用方身份、订单或批次越出了查验单授权。"""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


# ---------------------------------------------------------------------------
# 公开信息投影
# ---------------------------------------------------------------------------

def batch_public_info(batch_reg: str) -> dict[str, str]:
    """沿仓储 → 检测 → 加工 → 采收 → 种源回溯出对外的产地与品种。

    只返回匿名扫码可见的产地和品种，绝不带出供应单位、联系人、
    检测原始结果或采购方内部复核。
    """
    wh = store.find_by_field("warehouse", "登记编号", str(batch_reg))
    qual = None
    if wh:
        qual = store.find_by_field("quality_test", "登记编号", str(wh.get("关联检测报告") or ""))
    proc = None
    if qual:
        proc = store.find_by_field("processing", "登记编号", str(qual.get("关联加工批次") or ""))
    harvest = None
    if proc:
        harvest = store.find_by_field("harvest", "登记编号", str(proc.get("关联采收批次") or ""))
    seed = None
    if harvest:
        seed = store.find_by_field("seed_source", "登记编号", str(harvest.get("种源编号") or ""))
    return {
        "品种名称": str(seed.get("品种名称") or "") if seed else "",
        "种源产地": str(seed.get("种源产地") or "") if seed else "",
    }


def _replacement_for_inspection(inspection: dict[str, Any]) -> dict[str, Any] | None:
    return store.find_by_field(
        "trace_replacement", "关联查验单", str(inspection.get("查验单号") or "")
    )


def replacement_summary(inspection: dict[str, Any]) -> dict[str, Any] | None:
    """换码关系：采购员可凭自己的订单核回，但不含任何内部复核。"""
    repl = _replacement_for_inspection(inspection)
    if repl is None:
        return None
    return {
        "换码单号": repl.get("换码单号"),
        "原溯源码": repl.get("原溯源码"),
        "新溯源码": repl.get("新溯源码"),
        "核证结论": repl.get("核证结论"),
        "换码日期": repl.get("换码日期"),
        "操作人": repl.get("操作人"),
        "状态": repl.get("status"),
    }


def inspection_public(inspection: dict[str, Any]) -> dict[str, Any]:
    """匿名扫码/非授权视野：只给对外产地与品种。"""
    info = batch_public_info(str(inspection.get("关联批次") or ""))
    reachable = inspection.get("status") not in ("已撤回",)
    return {
        "品种名称": info["品种名称"],
        "种源产地": info["种源产地"],
        "查阅范围": "仅公开产地与品种",
        "溯源码有效": reachable,
        "说明": "公开溯源信息，如需明细请通过采购订单办理查验",
    }


# ---------------------------------------------------------------------------
# 按角色分级的受控查阅
# ---------------------------------------------------------------------------

def _assert_buyer_scope(
    inspection: dict[str, Any],
    actor: str | None,
    order: str | None,
    batch: str | None,
) -> None:
    if not actor:
        raise InspectionScopeError("缺少采购员身份，无法核对查验单")
    authorized_actor = str(inspection.get("授权采购员") or "")
    if actor != authorized_actor:
        raise InspectionScopeError(
            f"查验单 {inspection.get('查验单号')} 未授权给 {actor}，"
            f"临时查阅只对指定采购员生效"
        )
    authorized_order = str(inspection.get("关联订单") or "")
    if order and order != authorized_order:
        raise InspectionScopeError(
            f"查验单 {inspection.get('查验单号')} 只对订单 {authorized_order} 生效，"
            f"不能用于订单 {order}"
        )
    authorized_batch = str(inspection.get("关联批次") or "")
    if batch and batch != authorized_batch:
        raise InspectionScopeError(
            f"查验单 {inspection.get('查验单号')} 只对批次 {authorized_batch} 生效，"
            f"不能用于批次 {batch}"
        )


def _buyer_metadata(inspection: dict[str, Any]) -> dict[str, Any]:
    """订单维度的受理元数据：样本、查验人、抽样覆盖与换码关系。"""
    return {
        "查验单号": inspection.get("查验单号"),
        "关联订单": inspection.get("关联订单"),
        "关联批次": inspection.get("关联批次"),
        "样本编号": inspection.get("样本编号"),
        "查验人": inspection.get("查验人"),
        "授权采购员": inspection.get("授权采购员"),
        "抽样覆盖": inspection.get("抽样覆盖"),
        "已验箱号": inspection.get("已验箱号"),
        "未验箱号": inspection.get("未验箱号"),
        "核查状态": inspection.get("核查状态"),
        "授权状态": inspection.get("授权状态"),
        "换码关系": replacement_summary(inspection),
    }


def buyer_projection(
    inspection: dict[str, Any], *, via_code: bool = False
) -> dict[str, Any]:
    """授权采购员视野：可核对明细，但无完整报告、无内部复核。

    via_code=True 表示通过二维码取报告；临时报告权限撤收后，这条路径
    只能退回公开产地与品种，不能重新取报告。经自己的订单核对时，
    样本编号、查验人和换码关系仍可核回。
    """
    if via_code and str(inspection.get("临时报告权限") or "") == "已撤收":
        return {
            **inspection_public(inspection),
            "说明": "临时二维码已撤收，旧二维码只能查看公开产地与品种，不能重新取报告",
            "报告可取": False,
        }

    payload = _buyer_metadata(inspection)
    payload["报告可取"] = str(inspection.get("临时报告权限") or "") != "已撤收"
    payload["脱敏查验结果"] = (
        inspection.get("脱敏查验结果")
        if payload["报告可取"]
        else None
    )
    # 不出现「完整查验结果」「内部复核结果」「供应单位联系人」。
    if not payload["报告可取"]:
        payload["说明"] = (
            "临时报告权限已撤收；已签发的脱敏查验结果仍留在查验单内作为后续办理证据，"
            "可通过本订单核对样本、查验人与换码关系，但不能再从二维码取报告"
        )
    else:
        payload["说明"] = "已签发的脱敏查验结果可作为后续办理证据"
    return payload


def inspector_projection(inspection: dict[str, Any]) -> dict[str, Any]:
    """验货员视野：完整查阅权限有效时含完整报告与内部复核。

    验货员的完整查阅权限与采购员临时报告权限是两回事：临时报告权限撤收
    只影响采购员从二维码取脱敏报告，不缩小验货员对完整报告的查阅。
    """
    payload = _buyer_metadata(inspection)
    payload["脱敏查验结果"] = inspection.get("脱敏查验结果")
    full_valid = (
        str(inspection.get("授权状态") or "") == "完整有效"
        and inspection.get("status") not in ("已消费", "已撤回")
    )
    if full_valid:
        payload["完整查验结果"] = inspection.get("完整查验结果")
        payload["内部复核结果"] = inspection.get("内部复核结果")
        payload["完整查阅"] = True
    else:
        payload["完整查验结果"] = None
        payload["内部复核结果"] = None
        payload["完整查阅"] = False
        payload["说明"] = "完整查阅权限已失效，只能查看脱敏范围"
    return payload


def warehouse_projection(inspection: dict[str, Any]) -> dict[str, Any]:
    """仓储视野：只核对批次、换码与箱号覆盖，不接触检测报告。"""
    return {
        "查验单号": inspection.get("查验单号"),
        "关联批次": inspection.get("关联批次"),
        "已验箱号": inspection.get("已验箱号"),
        "未验箱号": inspection.get("未验箱号"),
        "换码关系": replacement_summary(inspection),
        "授权状态": inspection.get("授权状态"),
        "查阅范围": "仓储核证范围",
    }


def view_inspection(
    inspection: dict[str, Any],
    *,
    role: str = "anonymous",
    actor: str | None = None,
    order: str | None = None,
    batch: str | None = None,
    code: str | None = None,
) -> dict[str, Any]:
    """按角色返回受控投影；越权的采购员身份直接拒绝。"""
    role = (role or "anonymous").strip()
    if role in ("anonymous", "public", "scanner"):
        return {"scope": "anonymous", "data": inspection_public(inspection)}

    if role == "buyer":
        order = order or str(inspection.get("关联订单") or "")
        batch = batch or str(inspection.get("关联批次") or "")
        _assert_buyer_scope(inspection, actor, order, batch)
        return {
            "scope": "buyer",
            "data": buyer_projection(inspection, via_code=bool(code)),
        }

    if role == "inspector":
        if actor and actor != str(inspection.get("查验人") or ""):
            raise InspectionScopeError(
                f"查验单 {inspection.get('查验单号')} 的查验人是 "
                f"{inspection.get('查验人')}，{actor} 无权按验货员查阅"
            )
        return {"scope": "inspector", "data": inspector_projection(inspection)}

    if role == "warehouse":
        return {"scope": "warehouse", "data": warehouse_projection(inspection)}

    raise InspectionScopeError(f"未知查阅角色：{role}")


# ---------------------------------------------------------------------------
# 提货核验：换码、权限撤收与提货申请冲突时的判定
# ---------------------------------------------------------------------------

def resolve_pickup(
    inspection: dict[str, Any] | None,
    replacement: dict[str, Any] | None,
    application: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """判定这次提货仍可凭原查验办理，还是已进入重新签验。

    已签发的脱敏查验结果不因临时报告权限撤收而失效：只要换码核证
    确为同一只已验箱，原查验仍可作为后续办理证据。反之，换码无法
    核证为同一只、没有脱敏结果、查验单已重签或夹带未验箱时，必须重签。
    """
    if inspection is None:
        return {
            "decision": "已转重新签验",
            "code": "REINSPECTION",
            "reason": "查验单不存在，无法凭原查验提货",
            "reasons": ["查验单不存在"],
        }

    reasons: list[str] = []
    evidence: dict[str, Any] = {}

    has_desensitized = bool(inspection.get("脱敏查验结果"))
    if not has_desensitized:
        reasons.append("未签发脱敏查验结果，不能作为后续办理证据")

    if str(inspection.get("核查状态") or "") == "已转重新签验" or bool(inspection.get("重签标记")):
        reasons.append("查验单已进入重新签验")

    # 已消费只在「换到别的订单/批次」时失效；本订单下达时消费的正是
    # 这张查验单，已开始的原申请仍可凭它继续办理。
    if str(inspection.get("授权状态") or "") == "已消费":
        consumed_by = str(inspection.get("消费订单") or "")
        used_order = str((application or {}).get("关联订单") or "")
        if used_order and consumed_by and used_order != consumed_by:
            reasons.append(
                f"查验单已被订单 {consumed_by} 消费，不能用于订单 {used_order}"
            )

    if replacement is not None:
        if str(replacement.get("status") or "") == "已作废":
            reasons.append("换码核证单已作废，新旧码未核为同一只已验箱")
        elif str(replacement.get("核证结论") or "") != "同一只已验箱":
            reasons.append(
                f"换码核证结论为「{replacement.get('核证结论')}」，新旧码未核为同一只已验箱"
            )
    elif inspection.get("历史溯源码"):
        reasons.append("查验单登记了历史溯源码，但没有换码核证记录")

    uninspected = {str(box) for box in split_boxes(inspection.get("未验箱号"))}
    included = split_boxes(application.get("纳入箱号")) if application else []
    if included:
        overlap = sorted(uninspected & {str(box) for box in included})
        if overlap:
            reasons.append("本次提货包含未经检验的同品种箱：" + "、".join(overlap))

    if reasons:
        return {
            "decision": "已转重新签验",
            "code": "REINSPECTION",
            "reason": "；".join(reasons),
            "reasons": reasons,
        }

    note_parts = ["已签发的脱敏查验结果仍可作为后续办理证据"]
    if str(inspection.get("临时报告权限") or "") == "已撤收":
        note_parts.append("临时报告查阅权限已撤收，但不影响原查验办理")
    if replacement is not None:
        note_parts.append("新旧码已核证为同一只已验箱")
    evidence = {
        "查验单号": inspection.get("查验单号"),
        "样本编号": inspection.get("样本编号"),
        "查验人": inspection.get("查验人"),
        "脱敏查验结果": inspection.get("脱敏查验结果"),
        "换码关系": replacement_summary(inspection) if replacement else None,
    }
    return {
        "decision": "可凭原查验办理",
        "code": "ORIGINAL_INSPECTION",
        "reason": "；".join(note_parts),
        "reasons": note_parts,
        "evidence": evidence,
    }


# ---------------------------------------------------------------------------
# 领域服务
# ---------------------------------------------------------------------------

class TraceInspectionService(BaseModuleService):
    MODULE = "trace_inspection"
    ENTITY = "采购溯源查验单"
    LIST_FIELDS = [
        "查验单号", "关联订单", "关联批次", "样本编号", "查验人",
        "授权采购员", "抽样覆盖", "查阅范围", "授权状态", "临时报告权限",
        "核查状态", "登记编号", "负责人", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["查验单号", "关联订单", "关联批次", "样本编号", "查验人"]
    STATUS_ORDER = ["草稿", "待发放", "已发放", "已消费", "已撤回"]
    ACTION_RULES = {
        "签发查验单": "已发放",
        # 撤收临时报告权限只收窄报告取用，不撤销已签发的查验本身。
        "撤收临时报告权限": "已发放",
        "撤回查验单": "已撤回",
    }
    NEGATIVE_ACTIONS = ["撤回查验单"]
    ACTION_HOLD = None
    SKIP_CASCADE = True
    EXTRA_FIELDS = [
        "关联检测报告", "脱敏查验结果", "完整查验结果", "内部复核结果",
        "已验箱号", "未验箱号", "临时查验码", "历史溯源码",
        "消费订单", "消费时间", "重签标记", "授权采购员",
    ]

    # 这些字段只在按角色裁剪的受控接口里出现；通用工作台列表/详情一律隐藏，
    # 避免绕过验货员视野直接读到完整报告或采购方内部复核。
    _REDACTED = ("完整查验结果", "内部复核结果")

    @classmethod
    def _redact(cls, row: dict[str, Any]) -> dict[str, Any]:
        return {key: value for key, value in row.items() if key not in cls._REDACTED}

    def list_entries(self, **kwargs) -> tuple[list[dict[str, Any]], int]:
        rows, total = super().list_entries(**kwargs)
        return [self._redact(row) for row in rows], total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        entry = super().get_entry(entry_id)
        return self._redact(entry) if entry is not None else None

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry, message = super().run_action(entry_id, action)
        # Return a redacted copy; never mutate the stored row.
        return (self._redact(entry) if entry is not None else None), message

    def _validate_entry(self, values: dict[str, Any]) -> list[str]:
        errors: list[str] = []
        order_reg = str(values.get("关联订单") or "").strip()
        batch_reg = str(values.get("关联批次") or "").strip()
        order = store.find_by_field("purchase", "登记编号", order_reg)
        if order is None:
            errors.append(f"采购订单 {order_reg} 不存在")
        batch = store.find_by_field("warehouse", "登记编号", batch_reg)
        if batch is None:
            errors.append(f"仓储批次 {batch_reg} 不存在")
        if values.get("关联检测报告"):
            qual = store.find_by_field("quality_test", "登记编号", str(values["关联检测报告"]))
            if qual is None:
                errors.append(f"检测报告 {values['关联检测报告']} 不存在")
        if not str(values.get("授权采购员") or "").strip():
            errors.append("缺少授权采购员，查验单无法限定查阅范围")
        # 同一订单不得并存多张未撤回的查验单，避免重复消费。
        for row in store.rows(self.MODULE):
            if row.get("关联订单") == order_reg and row.get("status") != "已撤回":
                errors.append(f"订单 {order_reg} 已有未撤回的查验单 {row.get('查验单号')}")
        return errors

    def _validate_action(self, entry: dict[str, Any], action: str) -> str | None:
        if action == "签发查验单":
            if entry.get("status") == "已消费":
                return "查验单已被采购订单消费，不能重复签发"
            if not str(entry.get("查验人") or "").strip():
                return "缺少查验人，无法签发查验单"
            if not str(entry.get("样本编号") or "").strip():
                return "缺少样本编号，无法签发查验单"
            if not str(entry.get("脱敏查验结果") or "").strip():
                return "缺少脱敏查验结果，无法签发"
            for row in store.rows(self.MODULE):
                if row.get("id") == entry.get("id"):
                    continue
                if (
                    row.get("关联订单") == entry.get("关联订单")
                    and row.get("关联批次") == entry.get("关联批次")
                    and row.get("status") != "已撤回"
                ):
                    return (
                        f"订单 {entry.get('关联订单')} 与批次 {entry.get('关联批次')} "
                        f"已有查验单 {row.get('查验单号')}，不能重复签发"
                    )
        if action == "撤收临时报告权限":
            if entry.get("status") == "已消费":
                return "查验单已被采购订单消费，临时报告权限已随单归档"
            if str(entry.get("临时报告权限") or "") == "已撤收":
                return "临时报告权限已经撤收"
        if action == "撤回查验单":
            if entry.get("status") == "已消费":
                return "查验单已被采购订单消费，不能撤回；须走重新签验"
        return None

    def _after_action(self, entry: dict[str, Any], action: str) -> str | None:
        if action == "签发查验单":
            entry["授权状态"] = "完整有效"
            entry["临时报告权限"] = "有效"
            entry["核查状态"] = "脱敏结果已签发"
            entry["重签标记"] = False
        elif action == "撤收临时报告权限":
            entry["临时报告权限"] = "已撤收"
        elif action == "撤回查验单":
            entry["授权状态"] = "已撤回"
        return None
