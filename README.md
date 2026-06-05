# 风力发电机齿轮箱润滑油在线监测与寿命预测系统

## 系统架构

```
                          ┌─────────────────────────────────────────────────┐
                          │               Docker Compose                     │
                          │                                                  │
 ┌──────────┐   MQTT    ┌─┴──────────┐  Redis PubSub  ┌─────────────────┐  │
 │ Simulator ├─────────►│mqtt_gateway├───────────────►│health_evaluator │  │
 │  (80×10   │  800     │            │  sensor_data   │                 │  │
 │  sensors) │ topics   │  8 Queue   │                │ 3σ + median    │  │
 └──────────┘          │  consumers │                │ weighted window│  │
                       └─────┬──────┘                └────────┬────────┘  │
                             │                                │            │
                             │ InfluxDB write                 │ Redis      │
                             ▼                                │ health_    │
                    ┌────────────────┐                       │ events     │
                    │   InfluxDB 2.x │                       ▼            │
                    │                │              ┌─────────────────┐   │
                    │ sensor_data    │  Redis       │alarm_dispatcher │   │
                    │ health_scores  │  sensor_data │                 │   │
                    │ alerts         │─────────────►│ L1/L2/L3 alerts │   │
                    │ work_orders    │  Redis       │                 │   │
                    │ downsampled    │  health_ev   │ WebSocket ──────┼──┼──► Browser
                    └────────────────┘              │ Email (queue)   │  │
                                                    │ Redis publish   │  │
                                                    └─────────────────┘  │
                          ┌────────────────┐                              │
                          │    Redis 7     │  Pub/Sub + Email Queue       │
                          └────────────────┘                              │
                          └─────────────────────────────────────────────────┘

  Browser ←── WebSocket ─── FastAPI (Gunicorn + Uvicorn Workers)
           ←── REST API ─── Gzip + Cache-Control Middleware
```

## 快速部署

### 前置条件

- Docker >= 20.10
- Docker Compose >= 2.0
- 至少 4GB 可用内存

### 一键启动

```bash
# 克隆项目
git clone <repo-url> && cd wind-monitor

# 启动所有服务
docker-compose up -d --build

# 查看服务状态
docker-compose ps

# 查看后端日志
docker-compose logs -f backend
```

服务启动后访问：
- **前端界面**: http://localhost:8000
- **API 文档**: http://localhost:8000/docs
- **InfluxDB 管理界面**: http://localhost:8086 (admin/admin123456)

### 停止服务

```bash
docker-compose down
# 保留数据卷
docker-compose down -v  # 同时删除数据卷
```

## 服务清单

| 服务 | 端口 | 说明 |
|------|------|------|
| **backend** | 8000 | FastAPI 应用，Gunicorn + Uvicorn workers |
| **influxdb** | 8086 | 时序数据库，存储传感器/健康/告警数据 |
| **redis** | 6379 | 消息中间件（Pub/Sub + 邮件队列） |
| **mosquitto** | 1883 | MQTT Broker，接收风机传感器数据 |
| **simulator** | - | 风机模拟器，80台风机×10传感器 |

## 模拟器配置

### 环境变量

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `MQTT_HOST` | `localhost` | MQTT Broker 地址 |
| `MQTT_PORT` | `1883` | MQTT Broker 端口 |
| `NUM_TURBINES` | `80` | 模拟风机数量 |
| `SENSORS_PER_TURBINE` | `10` | 每台风机传感器数 |
| `REPORT_INTERVAL` | `30` | 上报间隔（秒） |
| `SPEED` | `1` | 模拟加速倍率（10 = 3秒实际间隔模拟30秒） |
| `ANOMALY_TURBINES` | `""` | 注入异常的风机ID，逗号分隔（如 `T001,T002`） |
| `ANOMALY_TYPE` | `""` | 异常类型 |

### 异常类型

| 类型 | 说明 | 触发告警 |
|------|------|---------|
| `ferrous_spike` | 铁磁颗粒突增（80-150ppm），油温升高 | L1 阈值告警 |
| `acid_rise` | 酸值上升（2.5-5.0），粘度下降 | L2 健康评分下降 |
| `moisture_surge` | 水分含量激增（350-600ppm） | L3 水分趋势告警 |
| `viscosity_drop` | 粘度骤降（180-220），酸值升高 | L1+L2 组合告警 |
| `mixed` | 多参数同时异常 | 全级别告警 |

### 命令行运行（不使用 Docker）

```bash
# 正常数据
python simulator.py --broker localhost --turbines 80 --interval 30

# 注入5台异常风机（加速10倍）
python simulator.py --turbines 80 --speed 10 \
  --anomaly-turbines T001,T002,T003,T004,T005 \
  --anomaly-type mixed

# 仅铁磁颗粒异常
python simulator.py --turbines 80 --speed 10 \
  --anomaly-turbines T010,T011 \
  --anomaly-type ferrous_spike
```

## InfluxDB 数据保留策略

| Bucket | 保留期 | 说明 |
|--------|--------|------|
| `sensor_data` | 30 天 | 原始传感器数据 |
| `sensor_data_downsampled` | 5 年 | 5分钟降采样聚合数据 |
| `health_scores` | 5 年 | 健康评分记录 |
| `alerts` | 5 年 | 告警记录 |
| `work_orders` | 5 年 | 维护工单 |

降采样任务在 InfluxDB 初始化时自动创建，每5分钟将 `sensor_data` 聚合写入 `sensor_data_downsampled`。

## 后端模块架构

```
main.py                    ← FastAPI 路由 + 启动编排
├── mqtt_gateway.py        ← MQTT 订阅 → InfluxDB 写入 + Redis 发布
├── health_evaluator.py    ← Redis 订阅 → 健康评分 → Redis 发布
├── alarm_dispatcher.py    ← Redis 订阅 → 告警/工单/邮件队列
├── influx_service.py      ← InfluxDB 读写封装
└── config.py              ← YAML 配置加载 + 环境变量覆盖
```

### Redis 频道

| 频道 | 发布者 | 订阅者 | 数据 |
|------|--------|--------|------|
| `wind:sensor_data` | mqtt_gateway | health_evaluator, alarm_dispatcher | 传感器原始读数 |
| `wind:health_events` | health_evaluator | alarm_dispatcher | 健康评分结果 |
| `wind:alert_events` | alarm_dispatcher | 外部系统 | 告警事件 |

### Redis 队列

| 键 | 用途 |
|----|------|
| `wind:email_queue` | 邮件发送队列（RPUSH/BLPOP），最多重试3次 |

## 前端组件

| 文件 | 说明 |
|------|------|
| `static/index.html` | 主页面框架，WebSocket + 定时轮询 |
| `static/windfarm_map.js` | `WindfarmMap` 类：Canvas 风场布局、三角形风机标记 |
| `static/turbine_detail.js` | `TurbineDetail` 类：风机详情面板、趋势图 |

## 机型配置

编辑 `health_config.yaml` 可为不同风机型号配置差异化的健康评估参数：

```yaml
turbine_models:
  2mw_offshore:
    health_window_size: 25       # 滑动窗口大小
    health_weight_ferrous: 0.65  # 铁磁颗粒权重
    health_weight_acid: 0.35     # 酸值权重
    sigma_threshold: 2.5         # 3σ 异常值过滤阈值
    sensor_thresholds:
      ferromagnetic_particles:
        warning: 40.0
        critical: 80.0
```

修改后通过 API 热加载：`curl -X POST http://localhost:8000/api/reload-config`

## 生产环境部署建议

1. **SMTP 配置**：修改 `health_config.yaml` 中 `smtp` 段为真实邮件服务器
2. **InfluxDB 资源**：生产环境建议分配 4GB+ 内存
3. **Redis 持久化**：当前启用 AOF，生产环境可追加 RDB 快照
4. **TLS**：Mosquitto 和 FastAPI 前建议加 Nginx 反向代理启用 HTTPS
5. **日志**：后端日志写入 `/app/logs/`，可挂载到宿主机做日志收集
