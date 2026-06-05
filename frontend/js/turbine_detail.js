const PARAMS = {
    temperature: { label: '温度', unit: '°C', color: '#ef4444' },
    moisture: { label: '水分含量', unit: 'ppm', color: '#3b82f6' },
    ferrous_particles: { label: '铁磁颗粒', unit: 'ppm', color: '#8b5cf6' },
    viscosity: { label: '粘度', unit: 'cSt', color: '#f59e0b' },
    acid_value: { label: '酸值', unit: 'mgKOH/g', color: '#10b981' }
};

class TurbineDetailPanel {
    constructor(options = {}) {
        this.modalId = options.modalId || 'fanModal';
        this.gaugeCanvasId = options.gaugeCanvasId || 'healthGauge';
        this.trendCanvasId = options.trendCanvasId || 'trendChart';
        this.healthCanvasId = options.healthCanvasId || 'healthChart';
        this.valuesContainerId = options.valuesContainerId || 'currentValues';
        this.fanIdElementId = options.fanIdElementId || 'modalFanId';
        this.statusElementId = options.statusElementId || 'healthStatus';
        this.updateElementId = options.updateElementId || 'lastUpdate';
        this.scoreElementId = options.scoreElementId || 'healthScore';
        
        this.modal = document.getElementById(this.modalId);
        this.currentFanId = null;
        this.currentData = null;
        
        this._initCloseHandlers();
    }
    
    _initCloseHandlers() {
        const closeBtn = this.modal.querySelector('.close-btn');
        if (closeBtn) {
            closeBtn.addEventListener('click', () => this.close());
        }
        
        this.modal.addEventListener('click', (e) => {
            if (e.target === this.modal) {
                this.close();
            }
        });
        
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && this.isOpen()) {
                this.close();
            }
        });
    }
    
    isOpen() {
        return this.modal.classList.contains('active');
    }
    
    open(fanId) {
        this.currentFanId = fanId;
        document.getElementById(this.fanIdElementId).textContent = `${fanId} 详情`;
        this.modal.classList.add('active');
        return this;
    }
    
    close() {
        this.modal.classList.remove('active');
        this.currentFanId = null;
        this.currentData = null;
    }
    
    update(detailData) {
        this.currentData = detailData;
        const score = detailData.health_score || 95;
        
        this._updateHealthScore(score);
        this._updateStatus(score);
        this._updateLastUpdate();
        this._updateCurrentValues(detailData.current_data || {});
        
        setTimeout(() => {
            this._drawTrendChart(detailData.trend_data || {});
            this._drawHealthChart(detailData.health_history || []);
        }, 100);
        
        return this;
    }
    
    _updateHealthScore(score) {
        document.getElementById(this.scoreElementId).textContent = score.toFixed(1);
        this._drawHealthGauge(score);
    }
    
    _drawHealthGauge(score) {
        const canvas = document.getElementById(this.gaugeCanvasId);
        const ctx = canvas.getContext('2d');
        const size = 150;
        canvas.width = size;
        canvas.height = size;
        
        const centerX = size / 2;
        const centerY = size / 2;
        const radius = 60;
        
        ctx.clearRect(0, 0, size, size);
        
        ctx.beginPath();
        ctx.arc(centerX, centerY, radius, 0, 2 * Math.PI);
        ctx.strokeStyle = 'rgba(255, 255, 255, 0.1)';
        ctx.lineWidth = 12;
        ctx.stroke();
        
        const angle = (score / 100) * 2 * Math.PI;
        const gradient = ctx.createLinearGradient(0, 0, size, 0);
        
        if (score > 80) {
            gradient.addColorStop(0, '#10b981');
            gradient.addColorStop(1, '#34d399');
        } else if (score >= 50) {
            gradient.addColorStop(0, '#f59e0b');
            gradient.addColorStop(1, '#fbbf24');
        } else {
            gradient.addColorStop(0, '#ef4444');
            gradient.addColorStop(1, '#f87171');
        }
        
        ctx.beginPath();
        ctx.arc(centerX, centerY, radius, -Math.PI / 2, -Math.PI / 2 + angle);
        ctx.strokeStyle = gradient;
        ctx.lineWidth = 12;
        ctx.lineCap = 'round';
        ctx.stroke();
    }
    
    _updateStatus(score) {
        let status = '健康';
        let statusColor = '#10b981';
        if (score < 50) {
            status = '异常';
            statusColor = '#ef4444';
        } else if (score <= 80) {
            status = '预警';
            statusColor = '#f59e0b';
        }
        
        const statusEl = document.getElementById(this.statusElementId);
        statusEl.textContent = status;
        statusEl.style.color = statusColor;
    }
    
    _updateLastUpdate() {
        document.getElementById(this.updateElementId).textContent = new Date().toLocaleString('zh-CN');
    }
    
    _updateCurrentValues(values) {
        const container = document.getElementById(this.valuesContainerId);
        container.innerHTML = '';
        
        Object.entries(PARAMS).forEach(([key, info]) => {
            const value = values[key] || 0;
            const card = document.createElement('div');
            card.className = 'value-card';
            card.innerHTML = `
                <div class="label">${info.label}</div>
                <div class="value">${value.toFixed(2)} <span class="unit">${info.unit}</span></div>
            `;
            container.appendChild(card);
        });
    }
    
    _drawTrendChart(trendData) {
        const canvas = document.getElementById(this.trendCanvasId);
        const ctx = canvas.getContext('2d');
        const rect = canvas.getBoundingClientRect();
        canvas.width = rect.width * window.devicePixelRatio;
        canvas.height = 250 * window.devicePixelRatio;
        ctx.scale(window.devicePixelRatio, window.devicePixelRatio);
        
        const width = rect.width;
        const height = 250;
        const padding = { top: 20, right: 20, bottom: 30, left: 60 };
        const chartWidth = width - padding.left - padding.right;
        const chartHeight = height - padding.top - padding.bottom;
        
        ctx.clearRect(0, 0, width, height);
        
        const params = Object.keys(PARAMS);
        const colors = params.map(p => PARAMS[p].color);
        
        let allValues = [];
        params.forEach(param => {
            if (trendData[param]) {
                trendData[param].forEach(d => allValues.push(d.value));
            }
        });
        
        if (allValues.length === 0) {
            ctx.fillStyle = '#888';
            ctx.textAlign = 'center';
            ctx.fillText('暂无数据', width / 2, height / 2);
            return;
        }
        
        const maxValue = Math.max(...allValues) * 1.1;
        const minValue = Math.min(...allValues) * 0.9;
        
        ctx.strokeStyle = 'rgba(255, 255, 255, 0.1)';
        ctx.lineWidth = 1;
        for (let i = 0; i <= 5; i++) {
            const y = padding.top + (chartHeight * i / 5);
            ctx.beginPath();
            ctx.moveTo(padding.left, y);
            ctx.lineTo(width - padding.right, y);
            ctx.stroke();
            
            const value = maxValue - (maxValue - minValue) * i / 5;
            ctx.fillStyle = '#888';
            ctx.font = '10px sans-serif';
            ctx.textAlign = 'right';
            ctx.fillText(value.toFixed(1), padding.left - 5, y + 3);
        }
        
        params.forEach((param, paramIndex) => {
            const data = trendData[param] || [];
            if (data.length < 2) return;
            
            ctx.beginPath();
            ctx.strokeStyle = colors[paramIndex];
            ctx.lineWidth = 1.5;
            
            data.forEach((point, i) => {
                const x = padding.left + (chartWidth * i / (data.length - 1));
                const y = padding.top + chartHeight - (chartHeight * (point.value - minValue) / (maxValue - minValue));
                
                if (i === 0) {
                    ctx.moveTo(x, y);
                } else {
                    ctx.lineTo(x, y);
                }
            });
            ctx.stroke();
        });
        
        const legendY = height - 10;
        let legendX = padding.left;
        params.forEach((param, i) => {
            ctx.fillStyle = colors[i];
            ctx.fillRect(legendX, legendY - 8, 12, 12);
            ctx.fillStyle = '#888';
            ctx.font = '10px sans-serif';
            ctx.textAlign = 'left';
            ctx.fillText(PARAMS[param].label, legendX + 16, legendY + 2);
            legendX += ctx.measureText(PARAMS[param].label).width + 40;
        });
    }
    
    _drawHealthChart(healthHistory) {
        const canvas = document.getElementById(this.healthCanvasId);
        const ctx = canvas.getContext('2d');
        const rect = canvas.getBoundingClientRect();
        canvas.width = rect.width * window.devicePixelRatio;
        canvas.height = 250 * window.devicePixelRatio;
        ctx.scale(window.devicePixelRatio, window.devicePixelRatio);
        
        const width = rect.width;
        const height = 250;
        const padding = { top: 20, right: 20, bottom: 30, left: 60 };
        const chartWidth = width - padding.left - padding.right;
        const chartHeight = height - padding.top - padding.bottom;
        
        ctx.clearRect(0, 0, width, height);
        
        if (!healthHistory || healthHistory.length < 2) {
            ctx.fillStyle = '#888';
            ctx.textAlign = 'center';
            ctx.fillText('暂无数据', width / 2, height / 2);
            return;
        }
        
        ctx.strokeStyle = 'rgba(255, 255, 255, 0.1)';
        ctx.lineWidth = 1;
        for (let i = 0; i <= 5; i++) {
            const y = padding.top + (chartHeight * i / 5);
            ctx.beginPath();
            ctx.moveTo(padding.left, y);
            ctx.lineTo(width - padding.right, y);
            ctx.stroke();
            
            const value = 100 - i * 20;
            ctx.fillStyle = '#888';
            ctx.font = '10px sans-serif';
            ctx.textAlign = 'right';
            ctx.fillText(value + '%', padding.left - 5, y + 3);
        }
        
        ctx.strokeStyle = 'rgba(239, 68, 68, 0.3)';
        ctx.setLineDash([5, 5]);
        const thresholdY = padding.top + chartHeight * 0.4;
        ctx.beginPath();
        ctx.moveTo(padding.left, thresholdY);
        ctx.lineTo(width - padding.right, thresholdY);
        ctx.stroke();
        ctx.setLineDash([]);
        
        const gradient = ctx.createLinearGradient(0, padding.top, 0, padding.top + chartHeight);
        gradient.addColorStop(0, '#10b981');
        gradient.addColorStop(0.3, '#f59e0b');
        gradient.addColorStop(1, '#ef4444');
        
        ctx.beginPath();
        ctx.strokeStyle = gradient;
        ctx.lineWidth = 2;
        
        healthHistory.forEach((point, i) => {
            const x = padding.left + (chartWidth * i / (healthHistory.length - 1));
            const y = padding.top + chartHeight - (chartHeight * point.score / 100);
            
            if (i === 0) {
                ctx.moveTo(x, y);
            } else {
                ctx.lineTo(x, y);
            }
        });
        ctx.stroke();
        
        ctx.beginPath();
        ctx.lineTo(padding.left + chartWidth, padding.top + chartHeight);
        ctx.lineTo(padding.left, padding.top + chartHeight);
        ctx.closePath();
        ctx.fillStyle = 'rgba(16, 185, 129, 0.1)';
        ctx.fill();
    }
    
    getFanId() {
        return this.currentFanId;
    }
    
    getData() {
        return this.currentData;
    }
}

class AlertToastManager {
    constructor(containerId = 'toastContainer') {
        this.container = document.getElementById(containerId);
        this.toastDuration = 5000;
    }
    
    show(alert) {
        const toast = document.createElement('div');
        toast.className = `toast level-${alert.level}`;
        toast.innerHTML = `
            <strong>${alert.level_name} - ${alert.fan_id}</strong>
            <p>${alert.message}</p>
        `;
        this.container.appendChild(toast);
        
        setTimeout(() => {
            toast.remove();
        }, this.toastDuration);
    }
    
    clear() {
        this.container.innerHTML = '';
    }
}

class MaintenanceOrderList {
    constructor(containerId = 'maintenanceList') {
        this.container = document.getElementById(containerId);
    }
    
    render(orders) {
        if (!orders || orders.length === 0) {
            this.container.innerHTML = '<div class="loading">暂无维护工单</div>';
            return;
        }
        
        this.container.innerHTML = '';
        orders.forEach(order => {
            const card = document.createElement('div');
            card.className = `maintenance-card ${order.priority}`;
            
            const partsHtml = (order.recommended_parts || []).map(p => 
                `<li><strong>${p.name}</strong> (${p.quantity}) - ${p.reason}</li>`
            ).join('');
            
            const healthScore = order.health_score !== undefined ? order.health_score.toFixed(1) : 'N/A';
            
            card.innerHTML = `
                <h4>${order.id} - ${order.fan_id}</h4>
                <p><strong>优先级:</strong> ${order.priority}</p>
                <p><strong>描述:</strong> ${order.description}</p>
                <p><strong>健康评分:</strong> ${healthScore}</p>
                <p><strong>计划日期:</strong> ${new Date(order.scheduled_date).toLocaleDateString('zh-CN')}</p>
                <p><strong>状态:</strong> ${order.status}</p>
                ${partsHtml ? `<p><strong>推荐备件:</strong></p><ul class="parts-list">${partsHtml}</ul>` : ''}
            `;
            this.container.appendChild(card);
        });
    }
    
    showLoading() {
        this.container.innerHTML = '<div class="loading">加载中...</div>';
    }
    
    showError() {
        this.container.innerHTML = '<div class="loading">加载失败</div>';
    }
}

class AlertList {
    constructor(containerId = 'alertsList', onAcknowledge = null) {
        this.container = document.getElementById(containerId);
        this.onAcknowledge = onAcknowledge;
    }
    
    render(alerts) {
        if (!alerts || alerts.length === 0) {
            this.container.innerHTML = '<div class="loading">暂无活跃告警</div>';
            return;
        }
        
        this.container.innerHTML = '';
        alerts.forEach(alert => {
            const card = document.createElement('div');
            card.className = `alert-card level-${alert.level}`;
            
            const ackButton = !alert.acknowledged 
                ? `<button class="ack-btn" data-id="${alert.id}">确认</button>`
                : '<span style="color: #888;">已确认</span>';
            
            card.innerHTML = `
                <div class="alert-info">
                    <h5>${alert.level_name} - ${alert.fan_id}</h5>
                    <p>${alert.message}</p>
                    <p><small>${new Date(alert.timestamp).toLocaleString('zh-CN')}</small></p>
                </div>
                ${ackButton}
            `;
            
            const btn = card.querySelector('.ack-btn');
            if (btn && this.onAcknowledge) {
                btn.addEventListener('click', () => {
                    this.onAcknowledge(alert.id, btn);
                });
            }
            
            this.container.appendChild(card);
        });
    }
    
    showLoading() {
        this.container.innerHTML = '<div class="loading">加载中...</div>';
    }
    
    showError() {
        this.container.innerHTML = '<div class="loading">加载失败</div>';
    }
}
