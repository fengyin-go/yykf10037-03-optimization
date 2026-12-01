"""盘点交割单领域测试：完整复现「100 顶帐篷、22 顶在途、79 顶申请」值班场景。

场景时间线：
1. 储备站盘点登记 100 顶帐篷，此时一车 22 顶（调配单A）正在送往安置点，
   盘点尚未办结先收到签收回执。
2. 另一值班员打开下一笔 79 顶（调配单B）审批：盘点未确认时只能按完整依据办。
3. 结盘确认：22 顶计入「结盘期间办成」，确认可用量 = 100 - 22 = 78。
4. 79 顶申请因短缺 1 顶被驳回。
5. 接班后再开第二张交割单：22 顶属于「开盘时已办结」，不重复扣减，读数为 78。
6. 车组补传同一签收：幂等，只记一次，原条目与归属不被另一班覆盖。
"""
from __future__ import annotations

import unittest

from app.services import material_alloc as alloc_service_module
from app.services import stocktake as st
from app.store import store


# 测试专用标识，避免与种子数据互相干扰。
TEST_STATION = "盘点测试储备站"
TEST_MATERIAL = "测试帐篷"


class StocktakeTestCase(unittest.TestCase):
    def setUp(self) -> None:
        # 每张用例都从干净的内部表开始。
        store.rows("stocktake").clear()
        store.rows("stock_receipt").clear()
        self._station_seq = self._add_station()
        self.station_id = int(store.rows("supply_station")[-1]["id"])
        # 调配单A：22 顶，先处于运输中；调配单B：79 顶，待审批。
        self.alloc_a = self._add_alloc(22, "运输中", pending=False)
        self.alloc_b = self._add_alloc(79, "待审批", pending=True)

    def tearDown(self) -> None:
        store.rows("supply_station")[:] = [
            row for row in store.rows("supply_station")
            if row.get("站点名称") != TEST_STATION
        ]
        store.rows("material_alloc")[:] = [
            row for row in store.rows("material_alloc")
            if row.get("来源站点") != TEST_STATION
        ]
        store.rows("stocktake").clear()
        store.rows("stock_receipt").clear()

    def _add_station(self) -> int:
        rows = store.rows("supply_station")
        next_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
        rows.append({
            "id": next_id,
            "status": "已启用",
            "pending": False,
            "abnormal": False,
            "站点名称": TEST_STATION,
            "站点位置": "测试路1号",
            "物资品类": "测试帐篷",
            "现存数量": 100,
            "管理人员": "测试储备员",
            "启用日期": "2026-11-01",
            "站点状态": "已启用",
            "备注说明": "盘点自动化测试专用",
        })
        return next_id

    def _add_alloc(self, quantity: int, status: str, pending: bool) -> dict:
        rows = store.rows("material_alloc")
        next_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
        row = {
            "id": next_id,
            "status": status,
            "pending": pending,
            "abnormal": False,
            "supply_station_id": self.station_id,
            "物资名称": TEST_MATERIAL,
            "调配数量": quantity,
            "来源站点": TEST_STATION,
            "目标地点": "测试安置点",
            "调配时间": "2026-12-01 08:00",
            "接收单位": "测试应急办",
            "调配状态": status,
            "备注说明": "盘点测试调配单",
        }
        rows.append(row)
        return row

    def _service(self):
        return alloc_service_module.MaterialAllocService()

    # ------------------------------------------------------------------
    # 主流程：两张交割单、两次审批、重复回执
    # ------------------------------------------------------------------
    def test_full_handover_scenario(self):
        service = self._service()

        # 1. 储备员开盘登记 100 顶，盘点读数冻结。
        sheet1, msg = st.open_stocktake(
            supply_station_id=self.station_id,
            material=TEST_MATERIAL,
            counted_quantity=100,
            crew="甲班",
            operator="储备员小赵",
        )
        self.assertIsNotNone(sheet1)
        self.assertEqual(sheet1["counted_quantity"], 100)
        self.assertEqual(sheet1["status"], st.STOCKTAKE_STATUS_OPEN)

        # 同站同物资不允许同时开两盘，避免读数互相覆盖。
        duplicate, dup_msg = st.open_stocktake(
            supply_station_id=self.station_id,
            material=TEST_MATERIAL,
            counted_quantity=999,
        )
        self.assertIsNone(duplicate)
        self.assertIn("未确认", dup_msg)

        # 2. 盘点未办结，22 顶签收回执先到：计入「结盘期间办成」。
        receipt, r_msg = st.register_receipt(
            material_alloc_id=int(self.alloc_a["id"]), crew="甲班", operator="车组老钱")
        self.assertIsNotNone(receipt)
        self.assertEqual(receipt["phase"], st.RECEIPT_PHASE_DURING)
        self.assertEqual(receipt["stocktake_id"], sheet1["id"])
        self.assertIn("结盘期间办成", r_msg)
        self.assertEqual(sheet1["during_signed_quantity"], 22)
        # 盘点数量快照不被签收改动。
        self.assertEqual(sheet1["counted_quantity"], 100)

        # 3. 另一值班员此时审批 79 顶：盘点未确认，只能按完整账面依据 100 办。
        info_before_close = st.evaluate_approval(self.alloc_b)
        self.assertTrue(info_before_close["has_complete_basis"])
        self.assertEqual(info_before_close["available_quantity"], 100)
        self.assertIsNotNone(info_before_close["open_stocktake_id"])
        # 未确认盘点读数只是提示，绝不能拼进可用量。
        self.assertNotIn("counted", str(info_before_close["available_quantity"]))

        # 4. 结盘确认：100 - 22 = 78，两类签收区分清楚。
        closed, close_msg = st.close_stocktake(int(sheet1["id"]), operator="值班员小孙", crew="甲班")
        self.assertIsNotNone(closed)
        self.assertEqual(closed["confirmed_available_quantity"], 78)
        self.assertEqual(len(closed["during_receipts"]), 1)
        self.assertEqual(closed["during_receipts"][0]["material_alloc_id"], int(self.alloc_a["id"]))
        self.assertEqual(closed["during_receipts"][0]["归属阶段"], st.RECEIPT_PHASE_DURING)
        # 仓储页回写确认可用量并留下依据。
        station = store.find("supply_station", self.station_id)
        self.assertEqual(station["现存数量"], 78)
        self.assertEqual(station["last_stocktake_id"], sheet1["id"])
        self.assertIn("盘点100", station["last_stocktake_basis"])

        # 5. 刷新后从调配审批入口读到已确认可用量：78。
        info_after_close = st.evaluate_approval(self.alloc_b)
        self.assertEqual(info_after_close["available_quantity"], 78)
        self.assertEqual(info_after_close["basis_stocktake_id"], sheet1["id"])
        self.assertFalse(info_after_close["sufficient"])
        self.assertEqual(info_after_close["shortage_quantity"], 1)

        # 6. 79 顶申请审批被驳回，调配单仍停留待审批。
        result_entry, result_msg = service.run_action(
            int(self.alloc_b["id"]), "审批调配", {"operator": "值班员小李"})
        self.assertIsNone(result_entry)
        self.assertIn("短缺 1", result_msg)
        self.assertEqual(store.find("material_alloc", int(self.alloc_b["id"]))["status"], "待审批")

        # 7. 接班后开第二张交割单：22 顶已是「开盘时已办结」，读数 78。
        sheet2, _ = st.open_stocktake(
            supply_station_id=self.station_id,
            material=TEST_MATERIAL,
            counted_quantity=78,
            crew="乙班",
            operator="接班储备员小周",
        )
        self.assertIsNotNone(sheet2)
        self.assertEqual(sheet2["counted_quantity"], 78)
        self.assertEqual(len(sheet2["before_open_receipts"]), 1)
        before = sheet2["before_open_receipts"][0]
        self.assertEqual(before["material_alloc_id"], int(self.alloc_a["id"]))
        self.assertEqual(before["归属阶段"], st.RECEIPT_PHASE_BEFORE_OPEN)
        # 开盘前签收不参与本次扣减：结盘期签收为 0。
        self.assertEqual(sheet2["during_signed_quantity"], 0)

        closed2, _ = st.close_stocktake(int(sheet2["id"]), operator="值班员小吴", crew="乙班")
        self.assertEqual(closed2["confirmed_available_quantity"], 78)

        # 8. 车组补传同一签收（重复提交）：只记一次，原归属仍是第一张单的结盘期。
        again, again_msg = st.register_receipt(
            material_alloc_id=int(self.alloc_a["id"]), crew="乙班", operator="补传车组")
        self.assertEqual(again["submit_count"], 2)
        self.assertEqual(again["stocktake_id"], sheet1["id"])
        self.assertEqual(again["phase"], st.RECEIPT_PHASE_DURING)
        self.assertEqual(again["crew"], "甲班")  # 原班组不被另一班覆盖
        self.assertIn("第 2 次提交", again_msg)
        # 台账只有这一条签收。
        receipts = st.list_receipts(material_alloc_id=int(self.alloc_a["id"]))
        self.assertEqual(len(receipts), 1)
        # 两张交割单的读数与归属都没有被补传回执改动。
        detail1 = st.get_stocktake(int(sheet1["id"]))
        detail2 = st.get_stocktake(int(sheet2["id"]))
        self.assertEqual(detail1["counted_quantity"], 100)
        self.assertEqual(detail1["confirmed_available_quantity"], 78)
        self.assertEqual(detail1["during_receipts"][0]["submit_count"], 2)
        self.assertEqual(detail2["counted_quantity"], 78)
        self.assertEqual(detail2["before_open_receipts"][0]["submit_count"], 2)
        self.assertEqual(detail2["confirmed_available_quantity"], 78)

    def test_approval_uses_single_complete_basis_while_pending(self):
        """盘点未确认时不能把上一轮总量与未确认差额拼成承诺。"""
        # 先做一张已确认交割单，确认可用量 70（盘点 90 - 结盘期 20）。
        alloc_old = self._add_alloc(20, "运输中", pending=False)
        sheet, _ = st.open_stocktake(
            supply_station_id=self.station_id,
            material=TEST_MATERIAL, counted_quantity=90, crew="甲班")
        st.register_receipt(material_alloc_id=int(alloc_old["id"]), crew="甲班")
        st.close_stocktake(int(sheet["id"]), crew="甲班")
        self.assertEqual(store.find("supply_station", self.station_id)["现存数量"], 70)

        # 再开一张未确认盘点，登记读数 65（与账面不一致也不许参与拼接）。
        pending_sheet, _ = st.open_stocktake(
            supply_station_id=self.station_id,
            material=TEST_MATERIAL, counted_quantity=65, crew="乙班")

        info = st.evaluate_approval(self.alloc_b)  # 申请 79
        # 只能沿用上一份完整依据 70，而不是 70+（65-70）之类的组合数。
        self.assertEqual(info["available_quantity"], 70)
        self.assertEqual(info["basis_stocktake_id"], sheet["id"])
        self.assertEqual(info["open_stocktake_id"], pending_sheet["id"])
        self.assertFalse(info["sufficient"])
        self.assertEqual(info["shortage_quantity"], 9)

        service = self._service()
        entry, message = service.run_action(
            int(self.alloc_b["id"]), "审批调配", {"operator": "值班员"})
        self.assertIsNone(entry)
        self.assertIn("尚未确认", message)

        # 一笔 70 顶整的申请在未确认期间仍可依据完整依据批出，并留存依据。
        alloc_c = self._add_alloc(70, "待审批", pending=True)
        ok_entry, ok_msg = service.run_action(
            int(alloc_c["id"]), "审批调配", {"operator": "值班员"})
        self.assertIsNotNone(ok_entry)
        self.assertEqual(ok_entry["status"], "运输中")
        self.assertEqual(ok_entry["审批时可用量"], 70)
        self.assertEqual(ok_entry["审批依据交割单"], sheet["id"])

    def test_late_receipt_after_close_is_kept_for_next_sheet(self):
        """结盘之后才到达的回执不能改写旧交割单，归到下一单开盘前已办结。"""
        sheet1, _ = st.open_stocktake(
            supply_station_id=self.station_id,
            material=TEST_MATERIAL, counted_quantity=100, crew="甲班")
        st.close_stocktake(int(sheet1["id"]), crew="甲班")

        # 结盘后，22 顶回执才迟到。
        receipt, message = st.register_receipt(
            material_alloc_id=int(self.alloc_a["id"]), crew="乙班", operator="迟到车组")
        self.assertEqual(receipt["phase"], st.RECEIPT_PHASE_BEFORE_OPEN)
        self.assertEqual(receipt["stocktake_id"], sheet1["id"])
        self.assertIn("开盘时已办结", message)

        # 旧交割单读数与确认可用量不变（迟到回执不进结盘期）。
        detail = st.get_stocktake(int(sheet1["id"]))
        self.assertEqual(detail["confirmed_available_quantity"], 100)
        self.assertEqual(len(detail["during_receipts"]), 0)

        # 下一次开盘，该签收出现在开盘前已办结，不重复扣减。
        sheet2, _ = st.open_stocktake(
            supply_station_id=self.station_id,
            material=TEST_MATERIAL, counted_quantity=78, crew="乙班")
        self.assertEqual(len(sheet2["before_open_receipts"]), 1)
        self.assertEqual(sheet2["before_open_receipts"][0]["material_alloc_id"],
                         int(self.alloc_a["id"]))
        closed2, _ = st.close_stocktake(int(sheet2["id"]), crew="乙班")
        self.assertEqual(closed2["confirmed_available_quantity"], 78)

    def test_receipt_idempotent_through_service_action(self):
        """走调配单「确认签收」动作同样幂等，状态流转只发生一次。"""
        service = self._service()
        entry1, msg1 = service.run_action(
            int(self.alloc_a["id"]), "确认签收", {"crew": "甲班"})
        self.assertEqual(entry1["status"], "已签收")
        # 再点一次确认签收（另一班补传），不报错、不新增条目。
        entry2, msg2 = service.run_action(
            int(self.alloc_a["id"]), "确认签收", {"crew": "乙班"})
        self.assertEqual(entry2["status"], "已签收")
        self.assertIn("第 2 次提交", msg2)
        receipts = st.list_receipts(material_alloc_id=int(self.alloc_a["id"]))
        self.assertEqual(len(receipts), 1)
        self.assertEqual(receipts[0]["crew"], "甲班")

    def test_approve_only_from_pending_and_writes_basis(self):
        """审批只对待审批调配单生效，通过后在调配单上留下仓储依据。"""
        service = self._service()
        entry, message = service.run_action(
            int(self.alloc_a["id"]), "审批调配", {})  # 运输中，不可再批
        self.assertIsNone(entry)
        self.assertIn("待审批", message)

        ok, ok_msg = service.run_action(
            int(self.alloc_b["id"]), "审批调配", {"operator": "值班员"})
        self.assertIsNotNone(ok)
        self.assertEqual(ok["status"], "运输中")
        self.assertIn("审批依据", ok)
        self.assertEqual(ok["审批时可用量"], 100)

    def test_close_rejects_when_signed_exceeds_counted(self):
        """结盘期签收超过盘点数量时拒绝结盘，防止出现负可用量。"""
        sheet, _ = st.open_stocktake(
            supply_station_id=self.station_id,
            material=TEST_MATERIAL, counted_quantity=10, crew="甲班")
        st.register_receipt(material_alloc_id=int(self.alloc_a["id"]), crew="甲班")  # 22
        closed, message = st.close_stocktake(int(sheet["id"]), crew="甲班")
        self.assertIsNone(closed)
        self.assertIn("超过盘点数量", message)
        # 交割单仍是盘点中，现场可重新登记。
        self.assertEqual(store.find("stocktake", int(sheet["id"]))["status"],
                         st.STOCKTAKE_STATUS_OPEN)

    def test_material_naming_alias_matches_both_ways(self):
        """盘点物资「帐篷」与调配单「应急帐篷」按双向包含视为同一项。"""
        # 调配单物资名带品类前缀，盘点只登记「帐篷」。
        self.alloc_a["物资名称"] = "应急帐篷"
        sheet, _ = st.open_stocktake(
            supply_station_id=self.station_id,
            material="帐篷", counted_quantity=100, crew="甲班")
        receipt, _ = st.register_receipt(
            material_alloc_id=int(self.alloc_a["id"]), crew="甲班")
        # 22 顶应急帐篷仍应计入本次帐篷盘点的结盘期签收。
        self.assertEqual(receipt["phase"], st.RECEIPT_PHASE_DURING)
        self.assertEqual(sheet["during_signed_quantity"], 22)
        closed, _ = st.close_stocktake(int(sheet["id"]), crew="甲班")
        self.assertEqual(closed["confirmed_available_quantity"], 78)
        # 审批 79 顶应急帐篷读到的也是同一份确认依据。
        self.alloc_b["物资名称"] = "应急帐篷"
        info = st.evaluate_approval(self.alloc_b)
        self.assertEqual(info["available_quantity"], 78)
        self.assertEqual(info["shortage_quantity"], 1)

    def test_sheet_snapshot_immutable_when_re_seen(self):
        """班组回看旧交割单，永远认得当时的盘点数量与签收归属。"""
        sheet1, _ = st.open_stocktake(
            supply_station_id=self.station_id,
            material=TEST_MATERIAL, counted_quantity=100, crew="甲班")
        st.register_receipt(material_alloc_id=int(self.alloc_a["id"]), crew="甲班")
        st.close_stocktake(int(sheet1["id"]), crew="甲班")

        sheet2, _ = st.open_stocktake(
            supply_station_id=self.station_id,
            material=TEST_MATERIAL, counted_quantity=78, crew="乙班")
        st.close_stocktake(int(sheet2["id"]), crew="乙班")

        oldest = st.get_stocktake(int(sheet1["id"]))
        newest = st.get_stocktake(int(sheet2["id"]))
        self.assertEqual(oldest["counted_quantity"], 100)
        self.assertEqual(oldest["during_receipts"][0]["归属阶段"], st.RECEIPT_PHASE_DURING)
        self.assertEqual(newest["counted_quantity"], 78)
        self.assertEqual(newest["before_open_receipts"][0]["归属阶段"],
                         st.RECEIPT_PHASE_BEFORE_OPEN)
        # 列表按新到旧排序，最新交割单在最前。
        sheets = st.list_stocktakes(supply_station_id=self.station_id)
        self.assertEqual([item["id"] for item in sheets],
                         [int(sheet2["id"]), int(sheet1["id"])])


if __name__ == "__main__":
    unittest.main()
