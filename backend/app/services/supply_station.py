"""物资储备领域服务：站点维护通用骨架，盘点动作改由盘点交割单流程承接。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService


class SupplyStationService(BaseModuleService):
    MODULE = "supply_station"
    ENTITY = "储备站"
    OPERATION_TERM = "审批启用"
    LIST_FIELDS = ["站点名称", "站点位置", "物资品类", "现存数量", "管理人员", "启用日期", "站点状态", "备注说明"]
    REQUIRED_FIELDS = ["站点名称", "站点位置", "物资品类"]
    STATUS_ORDER = ["草稿", "待审批", "已启用", "已封存"]
    # 物资盘点不再把站点打回草稿：盘点数量登记在独立的盘点交割单里，
    # 结盘确认后才回写现存数量，保证站点状态不被一次未办结的盘点打断。
    ACTION_RULES = {"审批启用": "已启用", "关闭封存": "已封存"}
    NEGATIVE_ACTIONS = []

    def run_action(
        self,
        entry_id: int,
        action: str,
        context: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        if action == "物资盘点":
            entry = self.get_entry(entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            return entry, (
                "请在「盘点交割单」面板选择物资并登记盘点数量开盘；"
                "站点状态与现存数量在交割单结盘确认后才更新"
            )
        return super().run_action(entry_id, action, context)
