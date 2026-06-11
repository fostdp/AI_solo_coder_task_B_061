import random
import hashlib
from datetime import datetime, timedelta
from collections import defaultdict
import config
import influx_service

_PARTS_CATALOG = {
    "齿轮箱滤芯 GL-200": {"part_number": "GL-200", "category": "filter"},
    "磁性塞 M-16": {"part_number": "M-16", "category": "magnetic"},
    "齿轮油 ISO VG 320 200L": {"part_number": "OIL-320-200L", "category": "oil"},
    "轴承组件 ZWZ-23156": {"part_number": "ZWZ-23156", "category": "bearing"},
    "油液再生滤芯 RX-100": {"part_number": "RX-100", "category": "filter"},
    "冷却器密封垫 PK-50": {"part_number": "PK-50", "category": "seal"},
    "油泵总成 OP-320": {"part_number": "OP-320", "category": "pump"},
    "真空脱水器滤芯 VC-80": {"part_number": "VC-80", "category": "filter"},
    "呼吸器干燥剂 DB-5": {"part_number": "DB-5", "category": "desiccant"},
    "冷却器芯体 CC-200": {"part_number": "CC-200", "category": "cooler"},
    "密封件套装 SK-80": {"part_number": "SK-80", "category": "seal"},
}

_INVENTORY_DB = {}
_PURCHASE_REQUESTS = {}
_PR_COUNTER = 0


def _seed_inventory():
    if _INVENTORY_DB:
        return
    rng = random.Random(42)
    stock_min = config.ERP_DELIVERY_MIN()
    stock_max_val = config._g("erp.simulated_stock_max", 50)
    stock_min_val = config._g("erp.simulated_stock_min", 0)
    for part_name, info in _PARTS_CATALOG.items():
        pn = info["part_number"]
        _INVENTORY_DB[pn] = {
            "part_number": pn,
            "part_name": part_name,
            "stock_quantity": rng.randint(stock_min_val, stock_max_val),
            "reorder_point": rng.randint(3, 10),
            "unit_cost": round(rng.uniform(500, 50000), 2),
        }


def check_inventory(part_names: list, required_qty: int = 1) -> dict:
    _seed_inventory()
    result = {}
    for name in part_names:
        pn = _PARTS_CATALOG.get(name, {}).get("part_number", name)
        inv = _INVENTORY_DB.get(pn)
        if inv is None:
            inv = {
                "part_number": pn,
                "part_name": name,
                "stock_quantity": random.randint(0, 20),
                "reorder_point": 5,
                "unit_cost": 0,
            }
            _INVENTORY_DB[pn] = inv
        stock = inv["stock_quantity"]
        status = "sufficient" if stock >= required_qty else "insufficient"
        eta_days = None
        if status == "insufficient":
            eta_days = random.randint(config.ERP_DELIVERY_MIN(), config.ERP_DELIVERY_MAX())
        result[name] = {
            "part_number": pn,
            "part_name": name,
            "stock_quantity": stock,
            "required_quantity": required_qty,
            "status": status,
            "eta_days": eta_days,
            "unit_cost": inv.get("unit_cost", 0),
        }
    return result


def create_purchase_requests(part_names: list, turbine_id: str, order_id: str, required_qty: int = 1) -> list:
    global _PR_COUNTER
    if not config.ERP_PURCHASE_ENABLED():
        return []
    _seed_inventory()
    inventory = check_inventory(part_names, required_qty)
    requests = []
    for name, inv_info in inventory.items():
        if inv_info["status"] == "insufficient":
            _PR_COUNTER += 1
            pr_id = f"PR-{datetime.utcnow().strftime('%Y%m%d')}-{_PR_COUNTER:04d}"
            shortage = inv_info["required_quantity"] - inv_info["stock_quantity"]
            pr = {
                "request_id": pr_id,
                "part_number": inv_info["part_number"],
                "part_name": name,
                "quantity": max(shortage, required_qty),
                "turbine_id": turbine_id,
                "order_id": order_id,
                "status": "submitted",
                "eta_days": inv_info["eta_days"],
                "created_at": datetime.utcnow().isoformat(),
            }
            _PURCHASE_REQUESTS[pr_id] = pr
            requests.append(pr)
            influx_service.write_purchase_request(
                pr_id, inv_info["part_number"], name,
                max(shortage, required_qty), turbine_id, order_id,
                inv_info["eta_days"]
            )
            inv = _INVENTORY_DB.get(inv_info["part_number"])
            if inv:
                inv["stock_quantity"] += max(shortage, required_qty)
    return requests


def get_purchase_requests(turbine_id: str = None, order_id: str = None) -> list:
    _seed_inventory()
    results = list(_PURCHASE_REQUESTS.values())
    if turbine_id:
        results = [r for r in results if r["turbine_id"] == turbine_id]
    if order_id:
        results = [r for r in results if r["order_id"] == order_id]
    return results


def get_all_inventory() -> list:
    _seed_inventory()
    return list(_INVENTORY_DB.values())
