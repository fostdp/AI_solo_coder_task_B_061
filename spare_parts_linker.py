from datetime import datetime
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
import config
import erp_service
import health_evaluator
import influx_service

_ERP_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="erp_timeout")
_ERP_TIMEOUT_SECONDS = 5


def check_inventory_with_timeout(spare_parts: list, required_qty: int = 1) -> dict:
    try:
        future = _ERP_EXECUTOR.submit(erp_service.check_inventory, spare_parts, required_qty)
        return future.result(timeout=_ERP_TIMEOUT_SECONDS)
    except FuturesTimeoutError:
        print(f"[spare_parts_linker] ERP inventory check timed out after {_ERP_TIMEOUT_SECONDS}s")
        return None
    except Exception as e:
        print(f"[spare_parts_linker] ERP inventory check failed: {e}")
        return None


def create_purchase_with_timeout(spare_parts: list, turbine_id: str, order_id: str, required_qty: int = 1) -> list:
    try:
        future = _ERP_EXECUTOR.submit(
            erp_service.create_purchase_requests, spare_parts, turbine_id, order_id, required_qty
        )
        return future.result(timeout=_ERP_TIMEOUT_SECONDS)
    except FuturesTimeoutError:
        print(f"[spare_parts_linker] ERP purchase request timed out after {_ERP_TIMEOUT_SECONDS}s")
        return None
    except Exception as e:
        print(f"[spare_parts_linker] ERP purchase request failed: {e}")
        return None


def link_spare_parts(turbine_id: str, score: float, reading: dict, order_id: str) -> dict:
    spare_parts = health_evaluator.recommend_spare_parts(turbine_id, reading)
    inventory_status = None
    purchase_reqs = None
    manual_confirmation_required = False

    if config.ERP_ENABLED():
        inventory_status = check_inventory_with_timeout(spare_parts)
        if inventory_status is None:
            manual_confirmation_required = True
            inventory_status = {_name: {
                "part_number": "UNKNOWN",
                "part_name": _name,
                "stock_quantity": None,
                "required_quantity": 1,
                "status": "timeout",
                "eta_days": None,
                "unit_cost": None,
            } for _name in spare_parts}
        else:
            if config.ERP_PURCHASE_ENABLED():
                purchase_reqs = create_purchase_with_timeout(spare_parts, turbine_id, order_id)
                if purchase_reqs is None:
                    manual_confirmation_required = True

    if manual_confirmation_required:
        for _name in spare_parts:
            if _name not in inventory_status or inventory_status[_name].get("status") == "timeout":
                inventory_status[_name] = inventory_status.get(_name, {
                    "part_number": "UNKNOWN",
                    "part_name": _name,
                    "stock_quantity": None,
                    "required_quantity": 1,
                    "status": "manual_check_required",
                    "eta_days": None,
                    "unit_cost": None,
                })

    return {
        "spare_parts": spare_parts,
        "inventory_status": inventory_status,
        "purchase_requests": purchase_reqs,
        "manual_confirmation_required": manual_confirmation_required,
    }


def generate_work_order_with_spare_parts(turbine_id: str, score: float, reading: dict) -> dict:
    global _work_order_counter
    _work_order_counter += 1
    order_id = f"WO-{datetime.utcnow().strftime('%Y%m%d')}-{_work_order_counter:04d}"
    priority = "紧急" if score < 40 else "高"
    reason = f"健康评分{score}，低于阈值{config.ALERT_LEVEL_2_THRESHOLD()}"

    spare_result = link_spare_parts(turbine_id, score, reading, order_id)

    influx_service.write_work_order(
        turbine_id, order_id, score, reason,
        spare_result["spare_parts"], priority
    )

    return {
        "order_id": order_id,
        "turbine_id": turbine_id,
        "health_score": score,
        "reason": reason,
        "spare_parts": spare_result["spare_parts"],
        "priority": priority,
        "inventory_status": spare_result["inventory_status"],
        "purchase_requests": spare_result["purchase_requests"],
        "manual_confirmation_required": spare_result["manual_confirmation_required"],
    }


_work_order_counter = 0
