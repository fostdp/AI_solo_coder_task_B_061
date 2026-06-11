from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Query
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response
from datetime import datetime, timedelta
import uvicorn
import asyncio
import config
import influx_service
import health_evaluator
import alarm_dispatcher
import mqtt_gateway
import life_predictor
import vibration_analyzer
import multifan_compare
import spare_parts_linker
import erp_service


class CacheControlMiddleware(BaseHTTPMiddleware):
    CACHEABLE = {".js", ".css", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".woff", ".woff2", ".ico"}

    async def dispatch(self, request, call_next):
        response = await call_next(request)
        path = request.url.path.lower()
        if any(path.endswith(ext) for ext in self.CACHEABLE):
            response.headers["Cache-Control"] = "public, max-age=86400, immutable"
        elif path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        return response


app = FastAPI(title="风力发电机齿轮箱润滑油在线监测与寿命预测系统")

app.add_middleware(CacheControlMiddleware)

from starlette.middleware.gzip import GZipMiddleware
app.add_middleware(GZipMiddleware, minimum_size=500)

app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/")
async def index():
    return FileResponse("static/index.html")


@app.websocket("/ws/alerts")
async def ws_alerts(websocket: WebSocket):
    await websocket.accept()
    alarm_dispatcher.register_ws(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        alarm_dispatcher.unregister_ws(websocket)


@app.get("/api/turbines/status")
async def get_turbines_status():
    health_scores = influx_service.query_latest_health_scores()
    latest_readings = influx_service.query_latest_sensor_readings()
    turbines = []
    num = config.NUM_TURBINES()
    for i in range(1, num + 1):
        tid = f"T{i:03d}"
        score = health_scores.get(tid, 100.0)
        status = health_evaluator.get_health_status(score)
        turbines.append({
            "turbine_id": tid,
            "health_score": round(score, 2),
            "status": status,
            "color": health_evaluator.get_health_color(score),
            "last_reading": latest_readings.get(tid),
            "model": config.get_turbine_model(tid),
        })
    return {"turbines": turbines, "total": len(turbines)}


@app.get("/api/turbines/{turbine_id}/sensor-history")
async def get_sensor_history(turbine_id: str, days: int = Query(default=7, ge=1, le=30)):
    data = influx_service.query_sensor_history(turbine_id, days)
    return {"turbine_id": turbine_id, "days": days, "data": data}


@app.get("/api/turbines/{turbine_id}/health-history")
async def get_health_history(turbine_id: str, days: int = Query(default=7, ge=1, le=30)):
    data = influx_service.query_health_history(turbine_id, days)
    return {"turbine_id": turbine_id, "days": days, "data": data}


@app.get("/api/alerts")
async def get_alerts(hours: int = Query(default=24, ge=1, le=168)):
    data = influx_service.query_alerts_recent(hours)
    return {"alerts": data}


@app.get("/api/work-orders")
async def get_work_orders(status: str = Query(default="pending")):
    data = influx_service.query_work_orders(status)
    return {"work_orders": data}


@app.get("/api/health-heatmap")
async def get_health_heatmap():
    health_scores = influx_service.query_latest_health_scores()
    heatmap = []
    num = config.NUM_TURBINES()
    for i in range(1, num + 1):
        tid = f"T{i:03d}"
        score = health_scores.get(tid, 100.0)
        heatmap.append({
            "turbine_id": tid,
            "score": round(score, 2),
            "color": health_evaluator.get_health_color(score),
        })
    return {"heatmap": heatmap}


@app.get("/api/maintenance-plan")
async def get_maintenance_plan():
    work_orders = influx_service.query_work_orders("pending")
    plan = []
    now = datetime.utcnow()
    for idx, wo in enumerate(work_orders):
        planned_date = (now + timedelta(days=idx + 1)).strftime("%Y-%m-%d")
        plan.append({
            "turbine_id": wo["turbine_id"],
            "planned_date": planned_date,
            "work_type": "齿轮箱维护",
            "priority": wo.get("priority", "中"),
            "spare_parts": wo.get("spare_parts", []),
        })

    low_score_turbines = influx_service.query_latest_health_scores()
    for tid, score in low_score_turbines.items():
        if score < 80 and not any(p["turbine_id"] == tid for p in plan):
            planned_date = (now + timedelta(days=len(plan) + 1)).strftime("%Y-%m-%d")
            plan.append({
                "turbine_id": tid,
                "planned_date": planned_date,
                "work_type": "预防性检查",
                "priority": "高" if score < 60 else "中",
                "spare_parts": health_evaluator.SPARE_PARTS_MAP["general"],
            })

    plan.sort(key=lambda x: 0 if x["priority"] == "紧急" else (1 if x["priority"] == "高" else 2))
    return {"plan": plan, "month": now.strftime("%Y-%m")}


@app.get("/api/turbine-models")
async def get_turbine_models():
    cfg = config.get_config()
    return {
        "models": list(cfg.get("turbine_models", {}).keys()),
        "mapping": cfg.get("turbine_model_mapping", {}),
    }


@app.get("/api/turbines/{turbine_id}/life-prediction")
async def get_life_prediction(turbine_id: str, days: int = Query(default=30, ge=7, le=90)):
    result = life_predictor.predict_remaining_life(turbine_id, days)
    return result


@app.get("/api/turbines/{turbine_id}/vibration-spectrum")
async def get_vibration_spectrum(turbine_id: str):
    result = vibration_analyzer.analyze_vibration(turbine_id)
    return result


@app.get("/api/turbines/{turbine_id}/vibration-history")
async def get_vibration_history(turbine_id: str, days: int = Query(default=7, ge=1, le=30)):
    data = influx_service.query_vibration_history(turbine_id, days)
    return {"turbine_id": turbine_id, "days": days, "data": data}


@app.get("/api/turbines/{turbine_id}/metadata")
async def get_turbine_metadata(turbine_id: str):
    metadata = config.get_turbine_metadata(turbine_id)
    model = config.get_turbine_model(turbine_id)
    return {
        "turbine_id": turbine_id,
        "model": model,
        "install_year": metadata.get("install_year", 2020),
        "operating_hours": metadata.get("operating_hours", 20000),
    }


@app.get("/api/turbines/comparison")
async def get_turbines_comparison(
    turbine_ids: str = Query(..., description="Comma-separated turbine IDs"),
    days: int = Query(default=7, ge=1, le=30),
    group_by: str = Query(default="none", description="Group by: model, install_year, status, operating_hours, none")
):
    ids = [tid.strip() for tid in turbine_ids.split(",") if tid.strip()]
    result = multifan_compare.compare_turbines(ids, days)
    if group_by != "none":
        group_stats = multifan_compare.get_grouped_stats(ids, group_by, days)
        result["group_stats"] = group_stats
    return result


@app.get("/api/inventory/check")
async def check_inventory(part_names: str = Query(..., description="Comma-separated part names")):
    names = [n.strip() for n in part_names.split(",") if n.strip()]
    result = erp_service.check_inventory(names)
    return {"inventory": result}


@app.get("/api/inventory/all")
async def get_all_inventory():
    result = erp_service.get_all_inventory()
    return {"inventory": result}


@app.get("/api/purchase-requests")
async def get_purchase_requests(
    turbine_id: str = Query(default=None),
    order_id: str = Query(default=None)
):
    result = erp_service.get_purchase_requests(turbine_id, order_id)
    return {"purchase_requests": result}


@app.get("/api/work-orders/{order_id}/details")
async def get_work_order_details(order_id: str):
    work_orders = influx_service.query_work_orders("pending")
    for wo in work_orders:
        if wo.get("order_id") == order_id:
            spare_parts = wo.get("spare_parts", [])
            inventory = erp_service.check_inventory(spare_parts) if spare_parts else {}
            purchase_reqs = erp_service.get_purchase_requests(order_id=order_id)
            wo["inventory_status"] = inventory
            wo["purchase_requests"] = purchase_reqs
            return wo
    return {"error": "Work order not found"}


@app.get("/api/comparison/cache/refresh")
async def refresh_comparison_cache(
    turbine_ids: str = Query(default=None, description="Comma-separated turbine IDs"),
    days: int = Query(default=7, ge=1, le=30)
):
    ids = None
    if turbine_ids:
        ids = [tid.strip() for tid in turbine_ids.split(",") if tid.strip()]
    result = multifan_compare.refresh_cache_table(ids, days)
    return {"refreshed": len(result), "turbine_ids": list(result.keys())}


@app.get("/api/comparison/grouped-stats")
async def get_grouped_stats(
    turbine_ids: str = Query(..., description="Comma-separated turbine IDs"),
    group_by: str = Query(default="model", description="Group by field"),
    days: int = Query(default=7, ge=1, le=30)
):
    ids = [tid.strip() for tid in turbine_ids.split(",") if tid.strip()]
    result = multifan_compare.get_grouped_stats(ids, group_by, days)
    return result


@app.on_event("startup")
async def startup_event():
    loop = asyncio.get_event_loop()
    config.get_config()

    alarm_dispatcher.init_email_aggregator(loop)

    await mqtt_gateway.start(loop)
    await health_evaluator.start(loop)
    await alarm_dispatcher.start(loop)

    print("[main] Application started - all modules active")


@app.on_event("shutdown")
async def shutdown_event():
    await mqtt_gateway.stop()
    await health_evaluator.stop()
    await alarm_dispatcher.stop()
    print("[main] Application stopped")


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
