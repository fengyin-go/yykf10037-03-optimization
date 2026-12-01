"""盘点交割单领域服务。

把「物资盘点」与同储备站的「调配签收」对齐成可核对的交割单。

设计要点（对应值班场景）：
- 储备员开盘时登记的现场盘点数量是不可变快照，班组回看旧交割单仍认得当时读数。
- 签收分为两类：
  * 开盘时已办结：开盘那一刻已经确认签收的调配单，盘点数量里已不含这些货，
    因此不再扣减本次可用量，只列入交割单供核对。
  * 结盘期间办成：开盘之后、结盘之前到达的签收（含车组迟到、下一班补传），
    这些货在盘点时还在站（盘点数量包含它们），签收后才真正离站，需要扣减。
- 同一张调配单的签收按 material_alloc_id 幂等，重复提交只记一次，
  原签收条目的归属、班组和读数不会被另一班的回执覆盖。
- 确认可用量 = 盘点数量 - 结盘期间办成的签收合计，是一份完整的依据，
  而不是「上一轮总量 + 未确认差额」拼出来的承诺。
- 盘点未确认期间，调配审批只能依据上一份完整可用量（或站点账面现存数量），
  未确认盘点只提示、绝不参与拼接计算。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.store import store

STOCKTAKE_MODULE = "stocktake"
RECEIPT_MODULE = "stock_receipt"

STOCKTAKE_STATUS_OPEN = "盘点中"
STOCKTAKE_STATUS_CLOSED = "已确认"

RECEIPT_PHASE_BEFORE_OPEN = "开盘时已办结"
RECEIPT_PHASE_DURING = "结盘期间办成"
RECEIPT_PHASE_UNASSIGNED = "未归属（开盘前滞留）"


def _now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _next_seq(module: str) -> int:
    rows = store.rows(module)
    return max((int(row.get("seq", 0)) for row in rows), default=0) + 1


def _same_station(station_id: Any, station_name: str, alloc: dict[str, Any]) -> bool:
    """调配单与盘点储备站是否同站：优先按 supply_station_id，其次按站点名称。"""
    alloc_station_id = alloc.get("supply_station_id")
    if station_id is not None and alloc_station_id is not None:
        return int(alloc_station_id) == int(station_id)
    return str(alloc.get("来源站点", "")) == str(station_name)


def _same_material(material: str, alloc: dict[str, Any]) -> bool:
    """物资是否同一项：双向包含，兼容「帐篷」与「应急帐篷」这类命名差异。"""
    target = str(alloc.get("物资名称", ""))
    return material in target or target in material


def _signed_allocs(station_id: Any, station_name: str, material: str) -> list[dict[str, Any]]:
    """同储备站、同物资、且已经确认签收的调配单。"""
    result = []
    for alloc in store.rows("material_alloc"):
        if alloc.get("status") != "已签收":
            continue
        if _same_station(station_id, station_name, alloc) and _same_material(material, alloc):
            result.append(alloc)
    return result


def _receipt_for(alloc_id: int) -> dict[str, Any] | None:
    for receipt in store.rows(RECEIPT_MODULE):
        if int(receipt.get("material_alloc_id", 0)) == alloc_id:
            return receipt
    return None


def open_stocktake(
    *,
    supply_station_id: int,
    material: str,
    counted_quantity: int,
    crew: str = "",
    operator: str = "",
    remark: str = "",
) -> tuple[dict[str, Any] | None, str]:
    """开盘：储备员登记现场盘点数量，生成一份盘点中的交割单。

    盘点数量一旦登记即冻结，后续签收不会改动它。同站同物资同时只允许一份
    未确认的交割单，避免两班各开一盘互相覆盖读数。
    """
    station = store.find("supply_station", supply_station_id)
    if station is None:
        return None, f"储备站 {supply_station_id} 不存在或已归档"
    material = material.strip()
    if not material:
        return None, "盘点物资不能为空"
    if counted_quantity < 0:
        return None, "盘点数量不能为负数"

    for sheet in store.rows(STOCKTAKE_MODULE):
        if (
            int(sheet.get("supply_station_id", 0)) == supply_station_id
            and sheet.get("material") == material
            and sheet.get("status") == STOCKTAKE_STATUS_OPEN
        ):
            return None, "该储备站此项物资已有未确认的盘点交割单，请先结盘确认"

    opened_at = _now_text()
    # 开盘时已经办结的签收：盘点数量里已不含这些货，只做核对，不参与扣减。
    before_open = []
    for alloc in _signed_allocs(supply_station_id, station.get("站点名称", ""), material):
        receipt = _receipt_for(int(alloc["id"]))
        before_open.append({
            "material_alloc_id": int(alloc["id"]),
            "调配数量": int(alloc.get("调配数量", 0)),
            "来源站点": alloc.get("来源站点", ""),
            "目标地点": alloc.get("目标地点", ""),
            "签收时间": (receipt or {}).get("received_at", ""),
            "登记时间": (receipt or {}).get("recorded_at", ""),
            "登记班组": (receipt or {}).get("crew", ""),
            "归属阶段": RECEIPT_PHASE_BEFORE_OPEN,
        })

    seq = _next_seq(STOCKTAKE_MODULE)
    sheet = {
        "id": seq,
        "seq": seq,
        "supply_station_id": supply_station_id,
        "station_name": station.get("站点名称", ""),
        "material": material,
        "counted_quantity": int(counted_quantity),
        "crew": crew or operator,
        "operator": operator,
        "status": STOCKTAKE_STATUS_OPEN,
        "opened_at": opened_at,
        "closed_at": "",
        "closed_by": "",
        "remark": remark,
        # 冻结快照：旧交割单重新打开时，读数与签收归属永远是当时那一版。
        "before_open_receipts": before_open,
        "during_receipts": [],
        "during_signed_quantity": 0,
        "confirmed_available_quantity": None,
        "book_quantity_at_open": int(station.get("现存数量", 0)),
    }
    store.rows(STOCKTAKE_MODULE).append(sheet)
    return sheet, f"盘点交割单已开盘，盘点数量 {counted_quantity} 已登记冻结"


def register_receipt(
    *,
    material_alloc_id: int,
    crew: str = "",
    operator: str = "",
    received_at: str = "",
    remark: str = "",
) -> tuple[dict[str, Any] | None, str]:
    """登记一张调配单的签收回执（幂等）。

    - 同一张调配单重复提交只记一次：只累加提交次数，原条目的签收时间、
      班组、归属交割单和归属阶段都不会被另一班的回执覆盖。
    - 若当前有同站同物资的开盘交割单，签收计入「结盘期间办成」；
      否则归到最近一份已确认交割单的「开盘时已办结」，等待下一盘核对。
    """
    alloc = store.find("material_alloc", material_alloc_id)
    if alloc is None:
        return None, f"调配单 {material_alloc_id} 不存在或已归档"

    recorded_at = _now_text()
    existing = _receipt_for(material_alloc_id)
    if existing is not None:
        existing["submit_count"] = int(existing.get("submit_count", 1)) + 1
        return existing, (
            f"调配单 {material_alloc_id} 的签收已登记过，本次为第 "
            f"{existing['submit_count']} 次提交，原签收条目保持不变"
        )

    station_name = str(alloc.get("来源站点", ""))
    material = str(alloc.get("物资名称", ""))
    quantity = int(alloc.get("调配数量", 0))

    open_sheet = None
    for sheet in store.rows(STOCKTAKE_MODULE):
        if (
            sheet.get("status") == STOCKTAKE_STATUS_OPEN
            and sheet.get("station_name") == station_name
            and _same_material(str(sheet.get("material", "")), alloc)
        ):
            open_sheet = sheet
            break

    seq = _next_seq(RECEIPT_MODULE)
    receipt: dict[str, Any] = {
        "id": seq,
        "seq": seq,
        "material_alloc_id": material_alloc_id,
        "supply_station_id": alloc.get("supply_station_id"),
        "station_name": station_name,
        "material": material,
        "quantity": quantity,
        "received_at": received_at or recorded_at,
        "recorded_at": recorded_at,
        "crew": crew,
        "operator": operator,
        "remark": remark,
        "submit_count": 1,
        "stocktake_id": None,
        "phase": RECEIPT_PHASE_UNASSIGNED,
    }

    if open_sheet is not None:
        receipt["stocktake_id"] = open_sheet["id"]
        receipt["phase"] = RECEIPT_PHASE_DURING
        open_sheet["during_receipts"].append({
            "material_alloc_id": material_alloc_id,
            "调配数量": quantity,
            "来源站点": station_name,
            "目标地点": alloc.get("目标地点", ""),
            "签收时间": receipt["received_at"],
            "登记时间": recorded_at,
            "登记班组": crew,
            "归属阶段": RECEIPT_PHASE_DURING,
        })
        open_sheet["during_signed_quantity"] = int(open_sheet.get("during_signed_quantity", 0)) + quantity
        message = f"签收已计入盘点交割单 {open_sheet['id']} 的「结盘期间办成」"
    else:
        latest_closed = _latest_closed_sheet(station_name, material)
        if latest_closed is not None:
            receipt["stocktake_id"] = latest_closed["id"]
            receipt["phase"] = RECEIPT_PHASE_BEFORE_OPEN
            latest_closed["before_open_receipts"].append({
                "material_alloc_id": material_alloc_id,
                "调配数量": quantity,
                "来源站点": station_name,
                "目标地点": alloc.get("目标地点", ""),
                "签收时间": receipt["received_at"],
                "登记时间": recorded_at,
                "登记班组": crew,
                "归属阶段": RECEIPT_PHASE_BEFORE_OPEN,
            })
            message = (
                f"当前没有未确认盘点，签收归到最近交割单 {latest_closed['id']} "
                "的「开盘时已办结」，下一盘不再重复扣减"
            )
        else:
            message = "签收已登记，暂未归属任何交割单，将在下一次开盘时归入开盘前已办结"

    store.rows(RECEIPT_MODULE).append(receipt)
    # 调配单同步推进到已签收，保证列表与台账一致。
    alloc["status"] = "已签收"
    alloc["调配状态"] = "已签收"
    alloc["pending"] = False
    return receipt, message


def _material_matches(sheet: dict[str, Any], material: str) -> bool:
    """交割单物资与查询物资是否同一项，命名差异按双向包含处理。"""
    target = str(sheet.get("material", ""))
    return material in target or target in material


def _latest_closed_sheet(station_name: str, material: str) -> dict[str, Any] | None:
    candidates = [
        sheet for sheet in store.rows(STOCKTAKE_MODULE)
        if sheet.get("status") == STOCKTAKE_STATUS_CLOSED
        and sheet.get("station_name") == station_name
        and _material_matches(sheet, material)
    ]
    return max(candidates, key=lambda item: int(item.get("id", 0)), default=None)


def _latest_open_sheet(station_id: int, material: str) -> dict[str, Any] | None:
    candidates = [
        sheet for sheet in store.rows(STOCKTAKE_MODULE)
        if sheet.get("status") == STOCKTAKE_STATUS_OPEN
        and int(sheet.get("supply_station_id", 0)) == station_id
        and _material_matches(sheet, material)
    ]
    return max(candidates, key=lambda item: int(item.get("id", 0)), default=None)


def close_stocktake(
    stocktake_id: int,
    *,
    operator: str = "",
    crew: str = "",
) -> tuple[dict[str, Any] | None, str]:
    """结盘：冻结快照并算出一份完整的确认可用量。"""
    sheet = store.find(STOCKTAKE_MODULE, stocktake_id)
    if sheet is None:
        return None, f"盘点交割单 {stocktake_id} 不存在或已归档"
    if sheet.get("status") == STOCKTAKE_STATUS_CLOSED:
        return sheet, f"盘点交割单 {stocktake_id} 已确认，读数与归属不可再改"

    during_quantity = int(sheet.get("during_signed_quantity", 0))
    counted = int(sheet.get("counted_quantity", 0))
    confirmed = counted - during_quantity
    if confirmed < 0:
        return None, (
            f"结盘期签收 {during_quantity} 超过盘点数量 {counted}，"
            "请核对现场读数后重新登记盘点"
        )

    sheet["status"] = STOCKTAKE_STATUS_CLOSED
    sheet["closed_at"] = _now_text()
    sheet["closed_by"] = operator or crew
    sheet["confirmed_available_quantity"] = confirmed

    # 结盘后把站点账面现存数量同步成确认可用量，仓储页留下可用依据。
    station = store.find("supply_station", int(sheet["supply_station_id"]))
    if station is not None:
        station["现存数量"] = confirmed
        station["last_stocktake_id"] = sheet["id"]
        station["last_stocktake_basis"] = (
            f"盘点{counted} - 结盘期签收{during_quantity} = 可用{confirmed}"
        )
    return sheet, (
        f"盘点交割单已确认：盘点 {counted}，结盘期签收 {during_quantity}，"
        f"确认可用量 {confirmed}"
    )


def list_stocktakes(
    *,
    supply_station_id: int | None = None,
    material: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    rows = list(store.rows(STOCKTAKE_MODULE))
    if supply_station_id is not None:
        rows = [row for row in rows if int(row.get("supply_station_id", 0)) == supply_station_id]
    if material:
        rows = [row for row in rows if material in str(row.get("material", ""))]
    if status:
        rows = [row for row in rows if row.get("status") == status]
    return sorted(rows, key=lambda item: int(item.get("id", 0)), reverse=True)


def get_stocktake(stocktake_id: int) -> dict[str, Any] | None:
    sheet = store.find(STOCKTAKE_MODULE, stocktake_id)
    if sheet is None:
        return None
    # 详情页同时给出每条签收当前的提交次数，方便储备员核对重复回执。
    def attach(receipt: dict[str, Any]) -> dict[str, Any]:
        record = _receipt_for(int(receipt["material_alloc_id"]))
        enriched = dict(receipt)
        enriched["submit_count"] = int((record or {}).get("submit_count", 1))
        return enriched

    detail = dict(sheet)
    detail["before_open_receipts"] = [attach(item) for item in sheet.get("before_open_receipts", [])]
    detail["during_receipts"] = [attach(item) for item in sheet.get("during_receipts", [])]
    return detail


def list_receipts(
    *,
    supply_station_id: int | None = None,
    material_alloc_id: int | None = None,
) -> list[dict[str, Any]]:
    rows = list(store.rows(RECEIPT_MODULE))
    if supply_station_id is not None:
        rows = [row for row in rows if int(row.get("supply_station_id") or 0) == supply_station_id]
    if material_alloc_id is not None:
        rows = [row for row in rows if int(row.get("material_alloc_id", 0)) == material_alloc_id]
    return sorted(rows, key=lambda item: int(item.get("id", 0)), reverse=True)


def resolve_station(station_name: str) -> dict[str, Any] | None:
    for station in store.rows("supply_station"):
        if str(station.get("站点名称", "")) == station_name:
            return station
    return None


def available_for_approval(
    *,
    supply_station_id: int | None,
    station_name: str,
    material: str,
) -> dict[str, Any]:
    """审批调配时读取的唯一可用储量依据。

    规则：
    - 盘点未确认时，只能按上一份完整依据（最近已确认交割单的可用量；
      从未盘点过则用站点账面现存数量）办理，未确认盘点的差额只提示、不拼接。
    - 返回的是一份完整数字，绝不返回「上一轮总量 + 未确认差额」的组合承诺。
    """
    station = None
    if supply_station_id is not None:
        station = store.find("supply_station", int(supply_station_id))
    if station is None:
        station = resolve_station(station_name)

    if station is None:
        return {
            "available_quantity": 0,
            "basis": "未匹配到储备站",
            "basis_stocktake_id": None,
            "open_stocktake_id": None,
            "pending_counted_quantity": None,
            "book_quantity": None,
            "has_complete_basis": False,
        }

    station_id = int(station["id"])
    name = str(station.get("站点名称", ""))
    open_sheet = _latest_open_sheet(station_id, material)
    closed_sheet = _latest_closed_sheet(name, material)

    if open_sheet is not None:
        # 盘点未确认：沿用上一份完整依据，绝不把未确认差额拼进可用量。
        if closed_sheet is not None:
            available = int(closed_sheet["confirmed_available_quantity"])
            basis = (
                f"盘点 {open_sheet['id']} 未确认，沿用交割单 {closed_sheet['id']} "
                f"的确认可用量 {available}"
            )
            basis_id = closed_sheet["id"]
        else:
            available = int(station.get("现存数量", 0))
            basis = (
                f"盘点 {open_sheet['id']} 未确认且无历史交割单，"
                f"暂按站点账面现存数量 {available} 办理"
            )
            basis_id = None
        return {
            "available_quantity": available,
            "basis": basis,
            "basis_stocktake_id": basis_id,
            "open_stocktake_id": open_sheet["id"],
            "pending_counted_quantity": int(open_sheet["counted_quantity"]),
            "book_quantity": int(station.get("现存数量", 0)),
            "has_complete_basis": True,
        }

    if closed_sheet is not None:
        available = int(closed_sheet["confirmed_available_quantity"])
        return {
            "available_quantity": available,
            "basis": f"依据最近交割单 {closed_sheet['id']}：确认可用量 {available}",
            "basis_stocktake_id": closed_sheet["id"],
            "open_stocktake_id": None,
            "pending_counted_quantity": None,
            "book_quantity": int(station.get("现存数量", 0)),
            "has_complete_basis": True,
        }

    available = int(station.get("现存数量", 0))
    return {
        "available_quantity": available,
        "basis": f"该站尚未盘点，按账面现存数量 {available} 办理",
        "basis_stocktake_id": None,
        "open_stocktake_id": None,
        "pending_counted_quantity": None,
        "book_quantity": available,
        "has_complete_basis": True,
    }


def evaluate_approval(alloc: dict[str, Any]) -> dict[str, Any]:
    """给调配审批给出可批数量判断，并返回仓储页要留的依据。"""
    info = available_for_approval(
        supply_station_id=alloc.get("supply_station_id"),
        station_name=str(alloc.get("来源站点", "")),
        material=str(alloc.get("物资名称", "")),
    )
    requested = int(alloc.get("调配数量", 0))
    available = int(info["available_quantity"])
    info["requested_quantity"] = requested
    info["approved_quantity_cap"] = min(requested, available)
    info["shortage_quantity"] = max(0, requested - available)
    info["sufficient"] = available >= requested
    return info
