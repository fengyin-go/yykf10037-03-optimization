"""盘点交割单路由：开盘/结盘、签收回执、交割单查询与可用量依据。

这些接口与通用资源路由并列，但路径更具体（/api/stocktake/...），
由盘点领域服务承接，不进入 20 个业务模块的通用 CRUD。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from app.schemas import (
    ActionResult,
    ReceiptPayload,
    StocktakeClosePayload,
    StocktakeOpenPayload,
)
from app.services import stocktake as stock_service

router = APIRouter(prefix="/api/stocktake", tags=["盘点交割单"])


@router.get("/sheets")
def read_sheets(
    supply_station_id: int | None = Query(default=None),
    material: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict:
    """盘点交割单列表，可按储备站、物资、状态过滤。"""
    items = stock_service.list_stocktakes(
        supply_station_id=supply_station_id, material=material, status=status)
    return {"items": items, "total": len(items)}


@router.get("/sheets/{sheet_id}")
def read_sheet(sheet_id: int) -> dict:
    """交割单详情：盘点读数、两类签收归属、确认可用量全部带回。"""
    detail = stock_service.get_stocktake(sheet_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"盘点交割单 {sheet_id} 不存在或已归档")
    return detail


@router.post("/sheets/open", response_model=ActionResult)
def open_sheet(payload: StocktakeOpenPayload) -> ActionResult:
    """储备员登记现场盘点数量并开盘，盘点读数即刻冻结。"""
    sheet, message = stock_service.open_stocktake(
        supply_station_id=payload.supply_station_id,
        material=payload.material,
        counted_quantity=payload.counted_quantity,
        crew=payload.crew or "",
        operator=payload.operator or "",
        remark=payload.remark or "",
    )
    return ActionResult(ok=sheet is not None, message=message, entry=sheet)


@router.post("/sheets/{sheet_id}/close", response_model=ActionResult)
def close_sheet(sheet_id: int, payload: StocktakeClosePayload) -> ActionResult:
    """值班员结盘：区分两类签收，冻结快照，算出确认可用量并回写仓储页。"""
    sheet, message = stock_service.close_stocktake(
        sheet_id, operator=payload.operator or "", crew=payload.crew or "")
    return ActionResult(ok=sheet is not None, message=message, entry=sheet)


@router.post("/receipts", response_model=ActionResult)
def create_receipt(payload: ReceiptPayload) -> ActionResult:
    """登记调配签收（幂等）：同一调配单重复提交只记一次，原归属不被覆盖。"""
    receipt, message = stock_service.register_receipt(
        material_alloc_id=payload.material_alloc_id,
        crew=payload.crew or "",
        operator=payload.operator or "",
        received_at=payload.received_at or "",
        remark=payload.remark or "",
    )
    return ActionResult(ok=receipt is not None, message=message, entry=receipt)


@router.get("/receipts")
def read_receipts(
    supply_station_id: int | None = Query(default=None),
    material_alloc_id: int | None = Query(default=None),
) -> dict:
    """签收台账：可按储备站或调配单反查一车物资算在哪次盘点里。"""
    items = stock_service.list_receipts(
        supply_station_id=supply_station_id, material_alloc_id=material_alloc_id)
    return {"items": items, "total": len(items)}


@router.get("/availability")
def read_availability(
    supply_station_id: int | None = Query(default=None),
    station_name: str | None = Query(default=None),
    material: str = Query(...),
) -> dict:
    """审批调配读取的唯一完整可用量依据（未确认盘点绝不参与拼接）。

    储备站可按 id 传，也可按站点名称传，兼容只记录了来源站点名的调配单。
    """
    return stock_service.available_for_approval(
        supply_station_id=supply_station_id,
        station_name=station_name or "",
        material=material,
    )
