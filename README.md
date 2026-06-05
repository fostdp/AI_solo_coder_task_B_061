# 风力发电机齿轮箱润滑油在线监测与寿命预测系统

## 系统概述

本系统是一个全栈应用，用于实时监测风电场80台2MW风机齿轮箱的润滑油状态，并基于AI模型预测齿轮箱健康寿命。

## 技术栈

- **后端**: Python FastAPI
- **数据库**: InfluxDB (时序数据)
- **消息队列**: MQTT
- **前端**: HTML5 Canvas + 原生JavaScript
- **实时通信**: WebSocket

## 功能特性

### 数据采集
- 80台风机，每台10个传感器
- 每30秒上报一次数据
- 监测参数：油液温度、水分含量、铁磁颗粒浓度、粘度、酸值

### 健康度评估模型
- 基于铁磁颗粒浓度和酸值变化率
- 加权滑动窗口算法计算综合健康评分
- 健康度分级：
  - 绿色：> 80% (健康)
  - 黄色：50% - 80% (预警)
  - 红色：< 50% (异常)

### 维护工单系统
- 评分低于60分时自动生成维护工单
- 智能推荐备件清单
- 当月维护计划展示

### 三级告警系统
1. **一级告警**：单参数超阈值持续10分钟
2. **二级告警**：健康评分低于60分
3. **三级告警**：水分含量超过500ppm且持续上升

- WebSocket实时推送到前端
- 邮件通知运维团队

### 前端功能
- Canvas风场布局图（三角形标记风机）
- 健康度热力图
- 风机详情面板（近7天趋势曲线）
- 告警中心
- 当月维护计划

## 目录结构

```
.
├── backend/                 # 后端代码
│   ├── main.py             # FastAPI主应用
│   ├── models.py           # 数据模型
│   ├── health_evaluator.py # 健康度评估模型
│   └── alert_manager.py    # 告警管理器
├── frontend/               # 前端代码
│   ├── index.html          # 主页面
│   ├── css/style.css       # 样式文件
│   └── js/                 # JavaScript文件
│       ├── api.js          # API客户端
│       ├── charts.js       # 图表绘制
│       └── app.js          # 主应用逻辑
├── scripts/                # 工具脚本
│   ├── influxdb_init.py    # InfluxDB初始化
│   └── mqtt_simulator.py   # MQTT风机模拟器
├── config/
│   └── config.py           # 配置文件
├── .env.example            # 环境变量示例
├── requirements.txt        # Python依赖
└── README.md
```

## 快速开始

### 1. 环境准备

#### 安装依赖服务
- InfluxDB 2.x
- Mosquitto (MQTT Broker)

#### 安装Python依赖
```bash
pip install -r requirements.txt
```

#### 配置环境变量
```bash
cp .env.example .env
# 编辑 .env 文件，填入实际配置
```

### 2. 初始化数据库
```bash
python scripts/influxdb_init.py
# 如需插入示例数据
python scripts/influxdb_init.py --sample
```

### 3. 启动服务

#### 启动MQTT Broker (Mosquitto)
```bash
mosquitto -p 1883
```

#### 启动后端服务
```bash
cd backend
python main.py
```

#### 启动风机模拟器（新终端）
```bash
python scripts/mqtt_simulator.py
```

#### 访问前端
```
直接在浏览器中打开 frontend/index.html
或使用本地服务器：
cd frontend && python -m http.server 8080
```

## API接口

### REST API

| 方法 | 路径 | 描述 |
|------|------|------|
| GET | `/api/fans` | 获取所有风机状态 |
| GET | `/api/fans/{fan_id}` | 获取风机详情 |
| GET | `/api/alerts` | 获取告警列表 |
| POST | `/api/alerts/{id}/acknowledge` | 确认告警 |
| GET | `/api/maintenance` | 获取维护工单 |
| POST | `/api/maintenance/{id}/complete` | 完成工单 |
| GET | `/api/health` | 系统健康检查 |
| POST | `/api/data` | 接收数据（替代MQTT） |

### WebSocket

- 连接地址：`ws://localhost:8000/ws`
- 实时推送告警和风机状态更新

## MQTT主题

- 数据上报：`windfarm/gearbox/FAN-{id}`
- 消息格式：
```json
{
  "fan_id": "FAN-001",
  "timestamp": "2024-01-01T00:00:00",
  "sensors": {
    "sensor_01": {
      "temperature": 60.5,
      "moisture": 150,
      "ferrous_particles": 25,
      "viscosity": 320,
      "acid_value": 0.8
    }
  }
}
```

## 告警阈值配置

| 参数 | 预警阈值 | 严重阈值 | 单位 |
|------|----------|----------|------|
| 温度 | 75 | 85 | °C |
| 水分 | 300 | 500 | ppm |
| 铁磁颗粒 | 50 | 100 | ppm |
| 粘度 | 350 | 400 | cSt |
| 酸值 | 1.5 | 2.0 | mgKOH/g |

## 注意事项

1. 确保InfluxDB和MQTT Broker正常运行
2. 生产环境请修改默认配置和密码
3. 邮件告警功能需要配置有效的SMTP服务器
4. 模拟器会持续产生数据，测试后请及时停止

## 许可证

MIT License
