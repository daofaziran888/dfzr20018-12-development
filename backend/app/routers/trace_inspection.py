"""采购溯源查验的受控查阅接口。

这些接口只暴露按角色裁剪后的投影，绝不在匿名或采购员视野里带出
供应单位联系人、原始检测报告或采购方内部复核结果。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.services import service_for
from app.services.trace_inspection import (
    InspectionScopeError,
    resolve_pickup,
    view_inspection,
    _replacement_for_inspection,
)
from app.store import store

router = APIRouter(prefix="/api/trace-inspection", tags=["采购溯源查验"])


def _load(inspection_no: str) -> dict[str, Any]:
    entry = store.find_by_field("trace_inspection", "查验单号", inspection_no)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"查验单 {inspection_no} 不存在")
    return entry


@router.get("/{inspection_no}/view")
def view(
    inspection_no: str,
    role: str = Query(default="anonymous"),
    actor: str | None = Query(default=None),
    order: str | None = Query(default=None),
    batch: str | None = Query(default=None),
    code: str | None = Query(default=None),
) -> dict[str, Any]:
    """按角色查阅查验单：匿名只给对外产地与品种，采购员按其授权范围，验货员看完整报告。"""
    inspection = _load(inspection_no)
    try:
        return view_inspection(
            inspection, role=role, actor=actor, order=order, batch=batch, code=code
        )
    except InspectionScopeError as error:
        raise HTTPException(status_code=403, detail=error.message)


@router.get("/{inspection_no}/pickup-check")
def pickup_check(
    inspection_no: str,
    order: str | None = Query(default=None),
    batch: str | None = Query(default=None),
) -> dict[str, Any]:
    """告知这次提货仍可凭原查验办理，还是已进入重新签验。"""
    inspection = _load(inspection_no)
    if order and order != str(inspection.get("关联订单") or ""):
        raise HTTPException(status_code=403, detail="该查验单不对该订单生效")
    if batch and batch != str(inspection.get("关联批次") or ""):
        raise HTTPException(status_code=403, detail="该查验单不对该批次生效")
    replacement = _replacement_for_inspection(inspection)
    return resolve_pickup(inspection, replacement)


@router.get("/scan/{code}")
def public_scan(code: str) -> dict[str, Any]:
    """匿名扫码：只返回对外产地与品种，绝不外泄供应单位联系人。

    旧二维码（临时报告权限已撤收的查验单）撤回后只提供公开产地和品种，
    不能凭旧二维码重新取报告。
    """
    from app.services.trace_inspection import batch_public_info

    trace = (
        store.find_by_field("trace_code", "溯源码号", code)
        or store.find_by_field("trace_code", "登记编号", code)
    )
    if trace is None:
        raise HTTPException(status_code=404, detail=f"溯源码 {code} 不存在")
    batch_reg = str(trace.get("关联仓储批次") or trace.get("关联批次") or "")
    info = batch_public_info(batch_reg)
    return {
        "溯源码号": trace.get("溯源码号"),
        "品种名称": info["品种名称"],
        "种源产地": info["种源产地"],
        "查阅范围": "仅公开产地与品种",
        "说明": "匿名扫码仅提供对外信息，如需明细请通过采购订单办理受控查验",
    }
