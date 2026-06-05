@echo off
echo ============================================
echo  Wind Turbine Gearbox Monitoring System
echo  Startup Script
echo ============================================
echo.

echo [1/3] Installing Python dependencies...
pip install -r requirements.txt
echo.

echo [2/3] Initializing InfluxDB...
python init_influxdb.py
echo.

echo [3/3] Starting FastAPI backend...
echo Frontend will be available at http://localhost:8000
echo.
start /b python simulator.py --speed 10
python main.py
