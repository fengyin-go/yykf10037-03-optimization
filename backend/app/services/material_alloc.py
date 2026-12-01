"""物资调配领域服务：审批与签收接入盘点交割单，保证可用量依据唯一、签收幂等。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.stocktake import evaluate_approval, register_receipt


class MaterialAllocService(BaseModuleService):
    MODULE = "material_alloc"
    ENTITY = "调配单"
    OPERATION_TERM = "审批调配"
    LIST_FIELDS = ["物资名称", "调配数量", "来源站点", "目标地点", "调配时间", "接收单位", "调配状态", "备注说明"]
    REQUIRED_FIELDS = ["物资名称", "调配数量", "来源站点"]
    STATUS_ORDER = ["草稿", "待审批", "运输中", "已签收"]
    ACTION_RULES = {"审批调配": "运输中", "追加调拨": "待审批", "确认签收": "已签收"}
    NEGATIVE_ACTIONS = []

    def run_action(
        self,
        entry_id: int,
        action: str,
        context: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        context = context or {}
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

        if action == "审批调配":
            return self._approve(entry, context)
        if action == "确认签收":
            return self._sign_receipt(entry_id, entry, context)
        return super().run_action(entry_id, action, context)

    def _approve(
        self,
        entry: dict[str, Any],
        context: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str]:
        if entry.get("status") != "待审批":
            return None, f"调配单当前状态为「{entry.get('status')}」，只有待审批调配单可以审批"

        info = evaluate_approval(entry)
        requested = int(info["requested_quantity"])
        available = int(info["available_quantity"])

        # 盘点未确认时这里拿到的仍是一份完整依据；未确认差额只在提示里出现，
        # 绝不与上一轮总量拼成承诺。
        if not info["sufficient"]:
            hint = ""
            if info.get("open_stocktake_id") is not None:
                hint = (
                    f"；盘点交割单 {info['open_stocktake_id']} 尚未确认，"
                    "其盘点读数不能作为可用量拼接，须等结盘后再批"
                )
            return None, (
                f"审批驳回：申请 {requested}，依据「{info['basis']}」仅可批 {available}，"
                f"短缺 {info['shortage_quantity']}{hint}"
            )

        entry["status"] = "运输中"
        entry["调配状态"] = "运输中"
        entry["pending"] = False
        # 在仓储/调配单上留下本次审批所用的依据，便于刷新后回看。
        entry["审批依据"] = info["basis"]
        entry["审批依据交割单"] = info.get("basis_stocktake_id")
        entry["审批时可用量"] = available
        entry["审批人"] = context.get("operator", "")
        return entry, (
            f"审批通过：申请 {requested} 未超过依据可用量 {available}，"
            f"依据已留存（{info['basis']}）"
        )

    def _sign_receipt(
        self,
        entry_id: int,
        entry: dict[str, Any],
        context: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str]:
        if entry.get("status") == "已签收":
            # 已签收仍允许补传回执：走幂等登记，原条目不被覆盖。
            receipt, message = register_receipt(
                material_alloc_id=entry_id,
                crew=str(context.get("crew", "")),
                operator=str(context.get("operator", "")),
                received_at=str(context.get("received_at", "")),
                remark=str(context.get("remark", "")),
            )
            return entry, message
        receipt, message = register_receipt(
            material_alloc_id=entry_id,
            crew=str(context.get("crew", "")),
            operator=str(context.get("operator", "")),
            received_at=str(context.get("received_at", "")),
            remark=str(context.get("remark", "")),
        )
        if receipt is None:
            return None, message
        return entry, message
