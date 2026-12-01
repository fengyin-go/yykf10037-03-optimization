"""盘点交割单 HTTP 集成测试。

不引入 httpx 依赖：用标准库 urllib 向临时启动的 uvicorn 发真实请求，
验证路由注册顺序、请求/响应契约与端到端值班场景在 HTTP 层同样成立。
"""
from __future__ import annotations

import json
import socket
import subprocess
import sys
import time
import unittest
import urllib.request
import urllib.error
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _request(base: str, method: str, path: str, payload: dict | None = None) -> tuple[int, dict]:
    data = None
    headers = {"Content-Type": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


class StocktakeHttpTest(unittest.TestCase):
    server: subprocess.Popen | None = None
    base = ""

    @classmethod
    def setUpClass(cls) -> None:
        port = _free_port()
        cls.base = f"http://127.0.0.1:{port}"
        cls.server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app",
             "--host", "127.0.0.1", "--port", str(port)],
            cwd=BACKEND_DIR,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                status, _ = _request(cls.base, "GET", "/api/health")
                if status == 200:
                    break
            except (urllib.error.URLError, ConnectionRefusedError, OSError):
                time.sleep(0.3)
        else:
            raise RuntimeError("测试后端未能在限定时间内启动")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls.server is not None:
            cls.server.terminate()
            try:
                cls.server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                cls.server.kill()

    def _post(self, path: str, payload: dict) -> tuple[int, dict]:
        return _request(self.base, "POST", path, payload)

    def _get(self, path: str) -> tuple[int, dict]:
        return _request(self.base, "GET", path)

    def _create_station(self, name: str) -> int:
        status, body = self._post("/api/supply_station", {"values": {
            "站点名称": name, "站点位置": "HTTP测试路", "物资品类": "帐篷",
            "现存数量": "100", "管理人员": "测试员", "启用日期": "2026-12-01",
            "站点状态": "已启用", "备注说明": "HTTP 集成测试",
        }})
        self.assertEqual(status, 200, body)
        station_id = int(body["entry"]["id"])
        self._post(f"/api/supply_station/{station_id}/actions", {"action": "审批启用"})
        return station_id

    def _create_alloc(self, station: str, quantity: str, status: str) -> int:
        _, body = self._post("/api/material_alloc", {"values": {
            "物资名称": "帐篷", "调配数量": quantity, "来源站点": station,
            "目标地点": "HTTP安置点", "调配时间": "2026-12-01 08:00",
            "接收单位": "应急办", "调配状态": "草稿",
        }})
        alloc_id = int(body["entry"]["id"])
        # 新调配单是草稿，先经追加调拨进入待审批，才能审批调配。
        self._post(f"/api/material_alloc/{alloc_id}/actions", {"action": "追加调拨"})
        if status == "运输中":
            ok, approve = self._post(
                f"/api/material_alloc/{alloc_id}/actions",
                {"action": "审批调配", "operator": "值班员甲"})
            self.assertTrue(approve["ok"], approve)
        return alloc_id

    def test_http_full_handover(self):
        station = f"HTTP交割站_{id(self)}"
        station_id = self._create_station(station)
        alloc_a = self._create_alloc(station, "22", "运输中")
        alloc_b = self._create_alloc(station, "79", "待审批")

        # 开盘 100。
        status, body = self._post("/api/stocktake/sheets/open", {
            "supply_station_id": station_id, "material": "帐篷",
            "counted_quantity": 100, "crew": "甲班", "operator": "储备员"})
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        sheet1 = int(body["entry"]["id"])
        self.assertEqual(body["entry"]["counted_quantity"], 100)

        # 22 顶回执先到，计入结盘期。
        status, body = self._post("/api/stocktake/receipts", {
            "material_alloc_id": alloc_a, "crew": "甲班"})
        self.assertTrue(body["ok"])
        self.assertEqual(body["entry"]["phase"], "结盘期间办成")

        # 盘点未确认时审批依据是完整账面 100，未确认读数不拼接。
        status, info = self._get(
            f"/api/stocktake/availability?supply_station_id={station_id}&material=%E5%B8%90%E7%AF%B7")
        self.assertEqual(status, 200)
        self.assertEqual(info["available_quantity"], 100)
        self.assertEqual(info["open_stocktake_id"], sheet1)

        # 结盘：确认可用量 78。
        status, body = self._post(f"/api/stocktake/sheets/{sheet1}/close", {"crew": "甲班"})
        self.assertTrue(body["ok"])
        self.assertEqual(body["entry"]["confirmed_available_quantity"], 78)

        # 79 顶审批被驳回（短缺 1），且仓储页回写依据。
        status, body = self._post(
            f"/api/material_alloc/{alloc_b}/actions",
            {"action": "审批调配", "operator": "值班员乙"})
        self.assertFalse(body["ok"])
        self.assertIn("短缺 1", body["message"])
        status, station_row = self._get(f"/api/supply_station/{station_id}")
        self.assertEqual(station_row["现存数量"], 78)
        self.assertEqual(station_row["last_stocktake_id"], sheet1)

        # 第二张交割单：22 顶归开盘时已办结。
        status, body = self._post("/api/stocktake/sheets/open", {
            "supply_station_id": station_id, "material": "帐篷",
            "counted_quantity": 78, "crew": "乙班"})
        sheet2 = int(body["entry"]["id"])
        self.assertEqual(
            body["entry"]["before_open_receipts"][0]["material_alloc_id"], alloc_a)
        self._post(f"/api/stocktake/sheets/{sheet2}/close", {"crew": "乙班"})

        # 重复提交签收：幂等，归属仍是第一张单。
        status, body = self._post("/api/stocktake/receipts", {
            "material_alloc_id": alloc_a, "crew": "乙班"})
        self.assertEqual(body["entry"]["submit_count"], 2)
        self.assertEqual(body["entry"]["stocktake_id"], sheet1)
        self.assertEqual(body["entry"]["phase"], "结盘期间办成")

        # 两张交割单详情读数与归属保持冻结。
        _, d1 = self._get(f"/api/stocktake/sheets/{sheet1}")
        _, d2 = self._get(f"/api/stocktake/sheets/{sheet2}")
        self.assertEqual(d1["counted_quantity"], 100)
        self.assertEqual(d1["confirmed_available_quantity"], 78)
        self.assertEqual(d1["during_receipts"][0]["submit_count"], 2)
        self.assertEqual(d2["counted_quantity"], 78)
        self.assertEqual(d2["before_open_receipts"][0]["归属阶段"], "开盘时已办结")

        # 签收台账可按调配单反查归属。
        _, ledger = self._get(
            f"/api/stocktake/receipts?material_alloc_id={alloc_a}")
        self.assertEqual(ledger["total"], 1)
        self.assertEqual(ledger["items"][0]["stocktake_id"], sheet1)

    def test_http_route_ordering_keeps_cross_module(self):
        """具体前缀路由不能被通用 /api/{module} 抢占。"""
        status, body = self._get(
            "/api/cross-module/stock-check?material_name=%E5%B8%90%E7%AF%B7&quantity=1")
        self.assertEqual(status, 200)
        self.assertIn("可用储量", body)
        status, body = self._get("/api/stocktake/sheets")
        self.assertEqual(status, 200)
        self.assertIn("items", body)

    def test_http_open_validation(self):
        """不存在的储备站开盘应返回失败而不是 500。"""
        status, body = self._post("/api/stocktake/sheets/open", {
            "supply_station_id": 999999, "material": "帐篷", "counted_quantity": 10})
        self.assertEqual(status, 200)
        self.assertFalse(body["ok"])
        self.assertIn("不存在", body["message"])


if __name__ == "__main__":
    unittest.main()
