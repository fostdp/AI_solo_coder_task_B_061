import pytest
from datetime import datetime
from unittest.mock import patch, MagicMock

import spare_parts_linker
import erp_service


@pytest.fixture(autouse=True)
def reset_state():
    spare_parts_linker._work_order_counter = 0
    erp_service._INVENTORY_DB.clear()
    erp_service._PURCHASE_REQUESTS.clear()
    erp_service._PR_COUNTER = 0
    yield
    spare_parts_linker._work_order_counter = 0
    erp_service._INVENTORY_DB.clear()
    erp_service._PURCHASE_REQUESTS.clear()
    erp_service._PR_COUNTER = 0


class TestCheckInventoryWithTimeout:

    @patch("spare_parts_linker.erp_service")
    def test_returns_inventory_on_success(self, mock_erp):
        mock_erp.check_inventory.return_value = {
            "齿轮油 ISO VG 320 200L": {
                "part_number": "OIL-320-200L",
                "status": "sufficient",
                "stock_quantity": 10,
            }
        }
        result = spare_parts_linker.check_inventory_with_timeout(["齿轮油 ISO VG 320 200L"])
        assert result is not None
        assert "齿轮油 ISO VG 320 200L" in result

    @patch("spare_parts_linker.erp_service")
    def test_returns_none_on_timeout(self, mock_erp):
        from concurrent.futures import TimeoutError as FuturesTimeoutError
        mock_erp.check_inventory.side_effect = FuturesTimeoutError()
        result = spare_parts_linker.check_inventory_with_timeout(["齿轮油 ISO VG 320 200L"])
        assert result is None

    @patch("spare_parts_linker.erp_service")
    def test_returns_none_on_exception(self, mock_erp):
        mock_erp.check_inventory.side_effect = RuntimeError("ERP down")
        result = spare_parts_linker.check_inventory_with_timeout(["齿轮油 ISO VG 320 200L"])
        assert result is None


class TestCreatePurchaseWithTimeout:

    @patch("spare_parts_linker.erp_service")
    def test_returns_purchase_on_success(self, mock_erp):
        mock_erp.create_purchase_requests.return_value = [
            {"request_id": "PR-1", "status": "submitted"}
        ]
        result = spare_parts_linker.create_purchase_with_timeout(
            ["齿轮油 ISO VG 320 200L"], "T001", "WO-1"
        )
        assert len(result) == 1

    @patch("spare_parts_linker.erp_service")
    def test_returns_none_on_timeout(self, mock_erp):
        from concurrent.futures import TimeoutError as FuturesTimeoutError
        mock_erp.create_purchase_requests.side_effect = FuturesTimeoutError()
        result = spare_parts_linker.create_purchase_with_timeout(
            ["齿轮油 ISO VG 320 200L"], "T001", "WO-1"
        )
        assert result is None

    @patch("spare_parts_linker.erp_service")
    def test_returns_none_on_exception(self, mock_erp):
        mock_erp.create_purchase_requests.side_effect = RuntimeError("Purchase failed")
        result = spare_parts_linker.create_purchase_with_timeout(
            ["齿轮油 ISO VG 320 200L"], "T001", "WO-1"
        )
        assert result is None


class TestLinkSpareParts:

    @patch("spare_parts_linker.influx_service")
    @patch("spare_parts_linker.erp_service")
    @patch("spare_parts_linker.health_evaluator")
    @patch("spare_parts_linker.config")
    def test_erp_enabled_sufficient(self, mock_config, mock_health, mock_erp, mock_influx):
        mock_config.ERP_ENABLED.return_value = True
        mock_config.ERP_PURCHASE_ENABLED.return_value = True
        mock_health.recommend_spare_parts.return_value = ["齿轮油 ISO VG 320 200L"]
        mock_erp.check_inventory.return_value = {
            "齿轮油 ISO VG 320 200L": {
                "part_number": "OIL-320-200L",
                "stock_quantity": 10,
                "required_quantity": 1,
                "status": "sufficient",
                "eta_days": None,
                "unit_cost": 5000,
                "part_name": "齿轮油 ISO VG 320 200L",
            }
        }
        mock_erp.create_purchase_requests.return_value = []

        result = spare_parts_linker.link_spare_parts("T001", 50.0, {"acid_value": 2.0}, "WO-1")
        assert result["manual_confirmation_required"] is False
        assert result["inventory_status"] is not None

    @patch("spare_parts_linker.influx_service")
    @patch("spare_parts_linker.erp_service")
    @patch("spare_parts_linker.health_evaluator")
    @patch("spare_parts_linker.config")
    def test_erp_timeout_manual_confirmation(self, mock_config, mock_health, mock_erp, mock_influx):
        mock_config.ERP_ENABLED.return_value = True
        mock_config.ERP_PURCHASE_ENABLED.return_value = True
        mock_health.recommend_spare_parts.return_value = ["齿轮油 ISO VG 320 200L"]
        from concurrent.futures import TimeoutError as FuturesTimeoutError
        mock_erp.check_inventory.side_effect = FuturesTimeoutError()

        result = spare_parts_linker.link_spare_parts("T001", 50.0, {"acid_value": 2.0}, "WO-1")
        assert result["manual_confirmation_required"] is True
        for name, info in result["inventory_status"].items():
            assert info["status"] in ("timeout", "manual_check_required")

    @patch("spare_parts_linker.influx_service")
    @patch("spare_parts_linker.erp_service")
    @patch("spare_parts_linker.health_evaluator")
    @patch("spare_parts_linker.config")
    def test_erp_disabled(self, mock_config, mock_health, mock_erp, mock_influx):
        mock_config.ERP_ENABLED.return_value = False
        mock_health.recommend_spare_parts.return_value = ["齿轮油 ISO VG 320 200L"]

        result = spare_parts_linker.link_spare_parts("T001", 50.0, {"acid_value": 2.0}, "WO-1")
        assert result["inventory_status"] is None
        assert result["purchase_requests"] is None
        assert result["manual_confirmation_required"] is False


class TestGenerateWorkOrderWithSpareParts:

    @patch("spare_parts_linker.influx_service")
    @patch("spare_parts_linker.erp_service")
    @patch("spare_parts_linker.health_evaluator")
    @patch("spare_parts_linker.config")
    def test_full_work_order_generation(self, mock_config, mock_health, mock_erp, mock_influx):
        mock_config.ERP_ENABLED.return_value = True
        mock_config.ERP_PURCHASE_ENABLED.return_value = True
        mock_config.ALERT_LEVEL_2_THRESHOLD.return_value = 60.0
        mock_health.recommend_spare_parts.return_value = ["齿轮油 ISO VG 320 200L"]
        mock_erp.check_inventory.return_value = {
            "齿轮油 ISO VG 320 200L": {
                "part_number": "OIL-320-200L",
                "stock_quantity": 10,
                "required_quantity": 1,
                "status": "sufficient",
                "eta_days": None,
                "unit_cost": 5000,
                "part_name": "齿轮油 ISO VG 320 200L",
            }
        }
        mock_erp.create_purchase_requests.return_value = []
        mock_influx.write_work_order = MagicMock()

        result = spare_parts_linker.generate_work_order_with_spare_parts("T001", 50.0, {"acid_value": 2.0})
        assert result["order_id"].startswith("WO-")
        assert result["turbine_id"] == "T001"
        assert result["manual_confirmation_required"] is False
        mock_influx.write_work_order.assert_called_once()

    @patch("spare_parts_linker.influx_service")
    @patch("spare_parts_linker.erp_service")
    @patch("spare_parts_linker.health_evaluator")
    @patch("spare_parts_linker.config")
    def test_work_order_counter_increments(self, mock_config, mock_health, mock_erp, mock_influx):
        mock_config.ERP_ENABLED.return_value = False
        mock_config.ALERT_LEVEL_2_THRESHOLD.return_value = 60.0
        mock_health.recommend_spare_parts.return_value = ["齿轮油 ISO VG 320 200L"]
        mock_influx.write_work_order = MagicMock()

        r1 = spare_parts_linker.generate_work_order_with_spare_parts("T001", 50.0, {})
        r2 = spare_parts_linker.generate_work_order_with_spare_parts("T002", 45.0, {})
        assert r1["order_id"] != r2["order_id"]

    @patch("spare_parts_linker.influx_service")
    @patch("spare_parts_linker.erp_service")
    @patch("spare_parts_linker.health_evaluator")
    @patch("spare_parts_linker.config")
    def test_priority_based_on_score(self, mock_config, mock_health, mock_erp, mock_influx):
        mock_config.ERP_ENABLED.return_value = False
        mock_config.ALERT_LEVEL_2_THRESHOLD.return_value = 60.0
        mock_health.recommend_spare_parts.return_value = ["齿轮油 ISO VG 320 200L"]
        mock_influx.write_work_order = MagicMock()

        r_urgent = spare_parts_linker.generate_work_order_with_spare_parts("T001", 35.0, {})
        r_high = spare_parts_linker.generate_work_order_with_spare_parts("T002", 55.0, {})
        assert r_urgent["priority"] == "紧急"
        assert r_high["priority"] == "高"
