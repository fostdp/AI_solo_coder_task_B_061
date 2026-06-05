import subprocess
import sys
import os
import time
import signal

processes = []

def signal_handler(sig, frame):
    print("\n正在停止所有服务...")
    for p in processes:
        p.terminate()
    for p in processes:
        p.wait()
    print("所有服务已停止")
    sys.exit(0)

signal.signal(signal.SIGINT, signal_handler)

def run_service(name, cmd, cwd=None):
    print(f"启动 {name}...")
    p = subprocess.Popen(cmd, cwd=cwd, shell=True)
    processes.append(p)
    return p

if __name__ == "__main__":
    print("=" * 60)
    print("  风力发电机齿轮箱润滑油在线监测系统")
    print("  模块化启动脚本")
    print("=" * 60)
    print()
    print("请确保以下服务已启动:")
    print("  1. Redis (localhost:6379)")
    print("  2. InfluxDB (localhost:8086)")
    print("  3. MQTT Broker (localhost:1883)")
    print()
    print("按 Ctrl+C 停止所有服务")
    print()
    
    backend_dir = os.path.join(os.path.dirname(__file__), "backend")
    
    run_service("FastAPI Web 服务", "python -m uvicorn main:app --host 0.0.0.0 --port 8000", cwd=backend_dir)
    time.sleep(2)
    
    run_service("Health Evaluator", "python health_evaluator.py", cwd=backend_dir)
    time.sleep(1)
    
    run_service("Alarm Dispatcher", "python alarm_dispatcher.py", cwd=backend_dir)
    time.sleep(1)
    
    run_service("MQTT Gateway", "python mqtt_gateway.py", cwd=backend_dir)
    time.sleep(1)
    
    print()
    print("=" * 60)
    print("所有后端服务已启动")
    print()
    print("访问地址:")
    print("  API: http://localhost:8000")
    print("  API Docs: http://localhost:8000/docs")
    print("  前端: frontend/index.html")
    print()
    print("如需启动模拟数据: python scripts/mqtt_simulator.py")
    print("=" * 60)
    print()
    
    while True:
        time.sleep(1)
