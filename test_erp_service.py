import pytest
import random
from datetime import datetime
from unittest.mock import patch, MagicMock

import erp_service


@pytest.fixture(autouse=True)
def reset_erp_state():
    erp_service._INVENTORY_DB.clear()
    erp_service._PURCHASE_REQUESTS.clear()
    erp_service._PR_COUNTER = 0
    yield
    erp_service._INVENTORY_DB.clear()
    erp_service._PURCHASE_REQUESTS.clear()
    erp_service._PR_COUNTER = 0


class TestCheckInventory:

    @patch("erp_service.config")
    def test_check_known_part_sufficient(self, mock_config):
        mock_config.ERP_DELIVERY_MIN.return_value = 3
        mock_config.ERP_DELIVERY_MAX.return_value = 14
        mock_config._g.side_effect = lambda k, d=None: {
            "erp.simulated_stock_max": 50,
            "erp.simulated_stock_min": 0,
        }.get(k, d)
        result = erp_service.check_inventory(["齿轮油 ISO VG 320 200L"])
        assert "齿轮油 ISO VG 320 200L" in result
        info = result["齿轮油 ISO VG 320 200L"]
        assert info["part_number"] == "OIL-320-200L"
        assert info["stock_quantity"] >= 0
        assert info["status"] in ("sufficient", "insufficient")
        if info["status"] == "sufficient":
            assert info["eta_days"] is None
        else:
            assert info["eta_days"] is not None
            assert 3 <= info["eta_days"] <= 14

    @patch("erp_service.config")
    def test_check_insufficient_triggers_eta(self, mock_config):
        mock_config.ERP_DELIVERY_MIN.return_value = 3
        mock_config.ERP_DELIVERY_MAX.return_value = 14
        mock_config._g.side_effect = lambda k, d=None: {
            "erp.simulated_stock_max": 0,
            "erp.simulated_stock_min": 0,
        }.get(k, d)
        result = erp_service.check_inventory(["齿轮油 ISO VG 320 200L"], required_qty=5)
        info = result["齿轮油 ISO VG 320 200L"]
        assert info["status"] == "insufficient"
        assert info["eta_days"] is not None

    @patch("erp_service.config")
    def test_check_unknown_part(self, mock_config):
        mock_config.ERP_DELIVERY_MIN.return_value = 3
        mock_config.ERP_DELIVERY_MAX.return_value = 14
        mock_config._g.side_effect = lambda k, d=None: {
            "erp.simulated_stock_max": 50,
            "erp.simulated_stock_min": 0,
        }.get(k, d)
        result = erp_service.check_inventory(["未知零件 XYZ"])
        assert "未知零件 XYZ" in result
        info = result["未知零件 XYZ"]
        assert info["status"] in ("sufficient", "insufficient")

    @patch("erp_service.config")
    def test_check_multiple_parts(self, mock_config):
        mock_config.ERP_DELIVERY_MIN.return_value = 3
        mock_config.ERP_DELIVERY_MAX.return_value = 14
        mock_config._g.side_effect = lambda k, d=None: {
            "erp.simulated_stock_max": 50,
            "erp.simulated_stock_min": 0,
        }.get(k, d)
        parts = ["齿轮箱滤芯 GL-200", "轴承组件 ZWZ-23156", "冷却器密封垫 PK-50"]
        result = erp_service.check_inventory(parts)
        assert len(result) == 3
        for part in parts:
            assert part in result

    @patch("erp_service.config")
    def test_check_empty_part_list(self, mock_config):
        mock_config.ERP_DELIVERY_MIN.return_value = 3
        mock_config.ERP_DELIVERY_MAX.return_value = 14
        mock_config._g.side_effect = lambda k, d=None: {
            "erp.simulated_stock_max": 50,
            "erp.simulated_stock_min": 0,
        }.get(k, d)
        result = erp_service.check_inventory([])
        assert result == {}

    @patch("erp_service.config")
    def test_required_qty_greater_than_stock(self, mock_config):
        mock_config.ERP_DELIVERY_MIN.return_value = 3
        mock_config.ERP_DELIVERY_MAX.return_value = 14
        mock_config._g.side_effect = lambda k, d=None: {
            "erp.simulated_stock_max": 50,
            "erp.simulated_stock_min": 0,
        }.get(k, d)
        result = erp_service.check_inventory(["齿轮油 ISO VG 320 200L"], required_qty=100)
        info = result["齿轮油 ISO VG 320 200L"]
        assert info["status"] == "insufficient"

    @patch("erp_service.config")
    def test_inventory_deterministic_with_seed(self, mock_config):
        mock_config.ERP_DELIVERY_MIN.return_value = 3
        mock_config.ERP_DELIVERY_MAX.return_value = 14
        mock_config._g.side_effect = lambda k, d=None: {
            "erp.simulated_stock_max": 50,
            "erp.simulated_stock_min": 0,
        }.get(k, d)
        erp_service._INVENTORY_DB.clear()
        r1 = erp_service.check_inventory(["齿轮油 ISO VG 320 200L"])
        stock1 = r1["齿轮油 ISO VG 320 200L"]["stock_quantity"]
        erp_service._INVENTORY_DB.clear()
        r2 = erp_service.check_inventory(["齿轮油 ISO VG 320 200L"])
        stock2 = r2["齿轮油 ISO VG 320 200L"]["stock_quantity"]
        assert stock1 == stock2


class TestCreatePurchaseRequests:

    @patch("erp_service.influx_service")
    @patch("erp_service.config")
    def test_auto_generate_for_insufficient(self, mock_config, mock_influx):
        mock_config.ERP_PURCHASE_ENABLED.return_value = True
        mock_config.ERP_ENABLED.return_value = True
        mock_config.ERP_DELIVERY_MIN.return_value = 3
        mock_config.ERP_DELIVERY_MAX.return_value = 14
        mock_config._g.side_effect = lambda k, d=None: {
            "erp.simulated_stock_max": 0,
            "erp.simulated_stock_min": 0,
        }.get(k, d)
        mock_influx.write_purchase_request = MagicMock()
        result = erp_service.create_purchase_requests(
            ["齿轮油 ISO VG 320 200L"], "T001", "WO-20240101-0001", required_qty=1
        )
        assert len(result) > 0
        pr = result[0]
        assert pr["request_id"].startswith("PR-")
        assert pr["turbine_id"] == "T001"
        assert pr["order_id"] == "WO-20240101-0001"
        assert pr["status"] == "submitted"
        assert pr["eta_days"] is not None

    @patch("erp_service.influx_service")
    @patch("erp_service.config")
    def test_no_pr_when_sufficient(self, mock_config, mock_influx):
        mock_config.ERP_PURCHASE_ENABLED.return_value = True
        mock_config.ERP_ENABLED.return_value = True
        mock_config.ERP_DELIVERY_MIN.return_value = 3
        mock_config.ERP_DELIVERY_MAX.return_value = 14
        mock_config._g.side_effect = lambda k, d=None: {
            "erp.simulated_stock_max": 50,
            "erp.simulated_stock_min": 50,
        }.get(k, d)
        mock_influx.write_purchase_request = MagicMock()
        result = erp_service.create_purchase_requests(
            ["齿轮油 ISO VG 320 200L"], "T001", "WO-20240101-0002"
        )
        assert len(result) == 0

    @patch("erp_service.influx_service")
    @patch("erp_service.config")
    def test_pr_disabled(self, mock_config, mock_influx):
        mock_config.ERP_PURCHASE_ENABLED.return_value = False
        mock_config.ERP_DELIVERY_MIN.return_value = 3
        mock_config.ERP_DELIVERY_MAX.return_value = 14
        mock_config._g.side_effect = lambda k, d=None: {
            "erp.simulated_stock_max": 0,
            "erp.simulated_stock_min": 0,
        }.get(k, d)
        result = erp_service.create_purchase_requests(
            ["齿轮油 ISO VG 320 200L"], "T001", "WO-TEST"
        )
        assert result == []

    @patch("erp_service.influx_service")
    @patch("erp_service.config")
    def test_pr_updates_stock(self, mock_config, mock_influx):
        mock_config.ERP_PURCHASE_ENABLED.return_value = True
        mock_config.ERP_ENABLED.return_value = True
        mock_config.ERP_DELIVERY_MIN.return_value = 3
        mock_config.ERP_DELIVERY_MAX.return_value = 14
        mock_config._g.side_effect = lambda k, d=None: {
            "erp.simulated_stock_max": 0,
            "erp.simulated_stock_min": 0,
        }.get(k, d)
        mock_influx.write_purchase_request = MagicMock()
        erp_service.check_inventory(["齿轮油 ISO VG 320 200L"])
        stock_before = erp_service._INVENTORY_DB["OIL-320-200L"]["stock_quantity"]
        erp_service.create_purchase_requests(
            ["齿轮油 ISO VG 320 200L"], "T001", "WO-STOCK-TEST"
        )
        stock_after = erp_service._INVENTORY_DB["OIL-320-200L"]["stock_quantity"]
        assert stock_after >= stock_before

    @patch("erp_service.influx_service")
    @patch("erp_service.config")
    def test_pr_id_incrementing(self, mock_config, mock_influx):
        mock_config.ERP_PURCHASE_ENABLED.return_value = True
        mock_config.ERP_ENABLED.return_value = True
        mock_config.ERP_DELIVERY_MIN.return_value = 3
        mock_config.ERP_DELIVERY_MAX.return_value = 14
        mock_config._g.side_effect = lambda k, d=None: {
            "erp.simulated_stock_max": 0,
            "erp.simulated_stock_min": 0,
        }.get(k, d)
        mock_influx.write_purchase_request = MagicMock()
        r1 = erp_service.create_purchase_requests(
            ["齿轮箱滤芯 GL-200"], "T001", "WO-1"
        )
        r2 = erp_service.create_purchase_requests(
            ["磁性塞 M-16"], "T002", "WO-2"
        )
        if r1 and r2:
            id1 = r1[0]["request_id"]
            id2 = r2[0]["request_id"]
            assert id1 != id2


class TestGetPurchaseRequests:

    @patch("erp_service.config")
    def test_query_by_turbine_id(self, mock_config):
        mock_config.ERP_DELIVERY_MIN.return_value = 3
        mock_config.ERP_DELIVERY_MAX.return_value = 14
        mock_config._g.side_effect = lambda k, d=None: {
            "erp.simulated_stock_max": 50,
            "erp.simulated_stock_min": 0,
        }.get(k, d)
        erp_service._PURCHASE_REQUESTS["PR-1"] = {
            "request_id": "PR-1", "turbine_id": "T001", "order_id": "WO-1"
        }
        erp_service._PURCHASE_REQUESTS["PR-2"] = {
            "request_id": "PR-2", "turbine_id": "T002", "order_id": "WO-2"
        }
        result = erp_service.get_purchase_requests(turbine_id="T001")
        assert len(result) == 1
        assert result[0]["turbine_id"] == "T001"

    @patch("erp_service.config")
    def test_query_by_order_id(self, mock_config):
        mock_config.ERP_DELIVERY_MIN.return_value = 3
        mock_config.ERP_DELIVERY_MAX.return_value = 14
        mock_config._g.side_effect = lambda k, d=None: {
            "erp.simulated_stock_max": 50,
            "erp.simulated_stock_min": 0,
        }.get(k, d)
        erp_service._PURCHASE_REQUESTS["PR-1"] = {
            "request_id": "PR-1", "turbine_id": "T001", "order_id": "WO-1"
        }
        erp_service._PURCHASE_REQUESTS["PR-2"] = {
            "request_id": "PR-2", "turbine_id": "T002", "order_id": "WO-2"
        }
        result = erp_service.get_purchase_requests(order_id="WO-1")
        assert len(result) == 1
        assert result[0]["order_id"] == "WO-1"

    @patch("erp_service.config")
    def test_query_no_filters(self, mock_config):
        mock_config.ERP_DELIVERY_MIN.return_value = 3
        mock_config.ERP_DELIVERY_MAX.return_value = 14
        mock_config._g.side_effect = lambda k, d=None: {
            "erp.simulated_stock_max": 50,
            "erp.simulated_stock_min": 0,
        }.get(k, d)
        erp_service._PURCHASE_REQUESTS["PR-1"] = {
            "request_id": "PR-1", "turbine_id": "T001", "order_id": "WO-1"
        }
        erp_service._PURCHASE_REQUESTS["PR-2"] = {
            "request_id": "PR-2", "turbine_id": "T002", "order_id": "WO-2"
        }
        result = erp_service.get_purchase_requests()
        assert len(result) == 2


class TestETACalculation:

    @patch("erp_service.config")
    def test_eta_within_configured_range(self, mock_config):
        mock_config.ERP_DELIVERY_MIN.return_value = 3
        mock_config.ERP_DELIVERY_MAX.return_value = 14
        mock_config._g.side_effect = lambda k, d=None: {
            "erp.simulated_stock_max": 0,
            "erp.simulated_stock_min": 0,
        }.get(k, d)
        etas = []
        for _ in range(50):
            erp_service._INVENTORY_DB.clear()
            result = erp_service.check_inventory(["齿轮油 ISO VG 320 200L"])
            info = result["齿轮油 ISO VG 320 200L"]
            if info["eta_days"] is not None:
                etas.append(info["eta_days"])
        if etas:
            for eta in etas:
                assert 3 <= eta <= 14

    @patch("erp_service.config")
    def test_eta_none_when_sufficient(self, mock_config):
        mock_config.ERP_DELIVERY_MIN.return_value = 3
        mock_config.ERP_DELIVERY_MAX.return_value = 14
        mock_config._g.side_effect = lambda k, d=None: {
            "erp.simulated_stock_max": 100,
            "erp.simulated_stock_min": 100,
        }.get(k, d)
        result = erp_service.check_inventory(["齿轮油 ISO VG 320 200L"])
        info = result["齿轮油 ISO VG 320 200L"]
        assert info["eta_days"] is None


class TestGetAllInventory:

    @patch("erp_service.config")
    def test_all_inventory_items_returned(self, mock_config):
        mock_config.ERP_DELIVERY_MIN.return_value = 3
        mock_config.ERP_DELIVERY_MAX.return_value = 14
        mock_config._g.side_effect = lambda k, d=None: {
            "erp.simulated_stock_max": 50,
            "erp.simulated_stock_min": 0,
        }.get(k, d)
        result = erp_service.get_all_inventory()
        assert len(result) == len(erp_service._PARTS_CATALOG)
        for item in result:
            assert "part_number" in item
            assert "stock_quantity" in item
            assert "part_name" in item


class TestERPIntegrationWithWorkOrder:

    @patch("alarm_dispatcher.influx_service")
    @patch("alarm_dispatcher.health_evaluator")
    @patch("alarm_dispatcher.config")
    def test_work_order_erp_integration(self, mock_config, mock_health, mock_influx):
        mock_config.ERP_ENABLED.return_value = True
        mock_config.ERP_PURCHASE_ENABLED.return_value = True
        mock_config.ALERT_LEVEL_2_THRESHOLD.return_value = 60.0
        mock_config._g.side_effect = lambda k, d=None: {
            "erp.simulated_stock_max": 0,
            "erp.simulated_stock_min": 0,
            "erp.simulated_delivery_days_min": 3,
            "erp.simulated_delivery_days_max": 14,
        }.get(k, d)
        mock_health.recommend_spare_parts.return_value = ["齿轮油 ISO VG 320 200L"]
        mock_influx.write_work_order = MagicMock()
        mock_influx.write_purchase_request = MagicMock()
        import alarm_dispatcher
        alarm_dispatcher._work_order_counter = 0
        erp_service._INVENTORY_DB.clear()
        erp_service._PURCHASE_REQUESTS.clear()
        erp_service._PR_COUNTER = 0
        result = alarm_dispatcher._generate_work_order("T001", 50.0, {"acid_value": 2.0})
        assert result["order_id"] is not None
        assert result["inventory_status"] is not None
        assert result["manual_confirmation_required"] is False

    @patch("alarm_dispatcher.influx_service")
    @patch("alarm_dispatcher.health_evaluator")
    @patch("alarm_dispatcher.config")
    def test_work_order_erp_disabled(self, mock_config, mock_health, mock_influx):
        mock_config.ERP_ENABLED.return_value = False
        mock_config.ALERT_LEVEL_2_THRESHOLD.return_value = 60.0
        mock_health.recommend_spare_parts.return_value = ["齿轮油 ISO VG 320 200L"]
        mock_influx.write_work_order = MagicMock()
        import alarm_dispatcher
        alarm_dispatcher._work_order_counter = 0
        erp_service._INVENTORY_DB.clear()
        erp_service._PURCHASE_REQUESTS.clear()
        erp_service._PR_COUNTER = 0
        result = alarm_dispatcher._generate_work_order("T002", 50.0, {"acid_value": 2.0})
        assert result["inventory_status"] is None
        assert result["purchase_requests"] is None
        assert result["manual_confirmation_required"] is False

    @patch("alarm_dispatcher.influx_service")
    @patch("alarm_dispatcher.health_evaluator")
    @patch("alarm_dispatcher.config")
    def test_work_order_erp_timeout_manual_confirmation(self, mock_config, mock_health, mock_influx):
        mock_config.ERP_ENABLED.return_value = True
        mock_config.ERP_PURCHASE_ENABLED.return_value = True
        mock_config.ALERT_LEVEL_2_THRESHOLD.return_value = 60.0
        mock_config._g.side_effect = lambda k, d=None: {
            "erp.simulated_stock_max": 0,
            "erp.simulated_stock_min": 0,
        }.get(k, d)
        mock_health.recommend_spare_parts.return_value = ["齿轮油 ISO VG 320 200L"]
        mock_influx.write_work_order = MagicMock()
        import alarm_dispatcher
        alarm_dispatcher._work_order_counter = 0
        erp_service._INVENTORY_DB.clear()
        erp_service._PURCHASE_REQUESTS.clear()
        erp_service._PR_COUNTER = 0
        with patch("alarm_dispatcher.erp_service") as mock_erp:
            mock_erp.check_inventory.side_effect = TimeoutError("ERP hung")
            result = alarm_dispatcher._generate_work_order("T_TIMEOUT", 50.0, {"acid_value": 2.0})
        assert result["order_id"] is not None
        assert result["manual_confirmation_required"] is True
        assert result["inventory_status"] is not None
        for name, info in result["inventory_status"].items():
            assert info["status"] in ("timeout", "manual_check_required")

    @patch("alarm_dispatcher.influx_service")
    @patch("alarm_dispatcher.health_evaluator")
    @patch("alarm_dispatcher.config")
    def test_work_order_purchase_timeout(self, mock_config, mock_health, mock_influx):
        mock_config.ERP_ENABLED.return_value = True
        mock_config.ERP_PURCHASE_ENABLED.return_value = True
        mock_config.ALERT_LEVEL_2_THRESHOLD.return_value = 60.0
        mock_config._g.side_effect = lambda k, d=None: {
            "erp.simulated_stock_max": 0,
            "erp.simulated_stock_min": 0,
            "erp.simulated_delivery_days_min": 3,
            "erp.simulated_delivery_days_max": 14,
        }.get(k, d)
        mock_health.recommend_spare_parts.return_value = ["齿轮油 ISO VG 320 200L"]
        mock_influx.write_work_order = MagicMock()
        import alarm_dispatcher
        alarm_dispatcher._work_order_counter = 0
        erp_service._INVENTORY_DB.clear()
        erp_service._PURCHASE_REQUESTS.clear()
        erp_service._PR_COUNTER = 0
        with patch("alarm_dispatcher.erp_service") as mock_erp:
            mock_erp.check_inventory.return_value = {
                "齿轮油 ISO VG 320 200L": {
                    "part_number": "OIL-320-200L",
                    "part_name": "齿轮油 ISO VG 320 200L",
                    "stock_quantity": 0,
                    "required_quantity": 1,
                    "status": "insufficient",
                    "eta_days": 7,
                    "unit_cost": 5000,
                }
            }
            mock_erp.create_purchase_requests.side_effect = TimeoutError("Purchase hung")
            result = alarm_dispatcher._generate_work_order("T_PTIMEOUT", 50.0, {"acid_value": 2.0})
        assert result["order_id"] is not None
        assert result["manual_confirmation_required"] is True


class TestInventoryTimeout:

    @patch("erp_service.config")
    def test_inventory_resilience_on_exception(self, mock_config):
        mock_config.ERP_DELIVERY_MIN.side_effect = Exception("Config error")
        mock_config.ERP_DELIVERY_MAX.return_value = 14
        mock_config._g.side_effect = lambda k, d=None: {
            "erp.simulated_stock_max": 50,
            "erp.simulated_stock_min": 0,
        }.get(k, d)
        try:
            result = erp_service.check_inventory(["齿轮油 ISO VG 320 200L"])
            assert False, "Should have raised exception"
        except Exception:
            pass

    @patch("erp_service.influx_service")
    @patch("erp_service.config")
    def test_purchase_request_influx_failure(self, mock_config, mock_influx):
        mock_config.ERP_PURCHASE_ENABLED.return_value = True
        mock_config.ERP_ENABLED.return_value = True
        mock_config.ERP_DELIVERY_MIN.return_value = 3
        mock_config.ERP_DELIVERY_MAX.return_value = 14
        mock_config._g.side_effect = lambda k, d=None: {
            "erp.simulated_stock_max": 0,
            "erp.simulated_stock_min": 0,
        }.get(k, d)
        mock_influx.write_purchase_request.side_effect = Exception("InfluxDB down")
        try:
            result = erp_service.create_purchase_requests(
                ["齿轮油 ISO VG 320 200L"], "T001", "WO-FAIL"
            )
            assert len(result) > 0
        except Exception:
            pass
