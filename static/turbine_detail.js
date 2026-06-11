class TurbineDetail {
    constructor(panelId, overlayId, apiBase) {
        this.panel = document.getElementById(panelId);
        this.overlay = document.getElementById(overlayId);
        this.apiBase = apiBase;
        this.turbines = [];
        this._lifeTimer = null;

        document.getElementById('closeDetail').addEventListener('click', () => this.close());
        this.overlay.addEventListener('click', () => this.close());
    }

    setTurbines(turbines) {
        this.turbines = turbines;
    }

    open(idx) {
        const tid = `T${String(idx + 1).padStart(3, '0')}`;
        const t = this.turbines[idx] || { health_score: 100, status: 'healthy' };
        document.getElementById('detailTitle').textContent = `风机 ${tid} 详情`;

        const badge = document.createElement('span');
        badge.className = `health-badge ${t.status}`;
        const statusText = t.status === 'healthy' ? '健康' : (t.status === 'warning' ? '告警' : '严重');
        let badgeText = `${statusText} | 健康度: ${(t.health_score || 100).toFixed(1)}`;
        if (t.model) badgeText += ` | 机型: ${t.model}`;
        badge.textContent = badgeText;

        document.getElementById('detailHealth').innerHTML = '';
        document.getElementById('detailHealth').appendChild(badge);
        this.panel.classList.add('open');
        this.overlay.style.display = 'block';

        this._loadLifePrediction(tid);
        this._loadSensorHistory(tid);
        this._loadHealthHistory(tid);
        this._loadVibrationSpectrum(tid);
    }

    close() {
        this.panel.classList.remove('open');
        this.overlay.style.display = 'none';
        if (this._lifeTimer) {
            clearInterval(this._lifeTimer);
            this._lifeTimer = null;
        }
    }

    async _loadLifePrediction(tid) {
        try {
            const res = await fetch(`${this.apiBase}/api/turbines/${tid}/life-prediction?days=30`);
            const data = await res.json();
            this._drawLifeCountdown(data);
        } catch (e) { console.error(e); }
    }

    _drawLifeCountdown(data) {
        const container = document.getElementById('lifeCountdown');
        if (!container) return;
        container.innerHTML = '';

        if (!data.remaining_days && data.remaining_days !== 0) {
            container.innerHTML = '<div class="no-data" style="padding:8px;font-size:12px;">数据不足，无法预测</div>';
            return;
        }

        const remaining = data.remaining_days;
        const suggested = data.suggested_oil_change_date || '-';
        const confidence = data.confidence || 'low';
        const confidenceText = { high: '高', medium: '中', low: '低', insufficient_data: '不足' }[confidence] || '低';
        const confidenceColor = { high: '#22c55e', medium: '#eab308', low: '#f97316', insufficient_data: '#ef4444' }[confidence] || '#64748b';

        const urgentClass = remaining < 30 ? 'urgent' : (remaining < 90 ? 'warning' : 'normal');

        let ciText = '';
        if (data.remaining_days_lower != null && data.remaining_days_upper != null) {
            ciText = `<div class="countdown-confidence" style="color:#94a3b8">95%置信区间: ${Math.round(data.remaining_days_lower)} ~ ${Math.round(data.remaining_days_upper)} 天</div>`;
        }

        const countdownDiv = document.createElement('div');
        countdownDiv.className = `life-countdown ${urgentClass}`;
        countdownDiv.innerHTML = `
            <div class="countdown-number">${Math.round(remaining)}</div>
            <div class="countdown-label">天</div>
            <div class="countdown-sub">建议换油: ${suggested}</div>
            <div class="countdown-confidence" style="color:${confidenceColor}">置信度: ${confidenceText}${data.smoothed ? ' (已平滑)' : ''}</div>
            ${ciText}
        `;
        container.appendChild(countdownDiv);

        if (data.viscosity_remaining_days !== null) {
            const detailDiv = document.createElement('div');
            detailDiv.className = 'life-detail';
            detailDiv.innerHTML = `
                <div>粘度寿命: ${Math.round(data.viscosity_remaining_days || 0)}天 ${data.viscosity_trend_coeff ? '(趋势: ' + data.viscosity_trend_coeff.toFixed(4) + ')' : ''}</div>
                <div>酸值寿命: ${Math.round(data.acid_remaining_days || 0)}天 ${data.acid_trend_coeff ? '(趋势: ' + data.acid_trend_coeff.toFixed(4) + ')' : ''}</div>
            `;
            container.appendChild(detailDiv);
        }

        if (this._lifeTimer) clearInterval(this._lifeTimer);
        this._lifeTimer = setInterval(() => this._loadLifePrediction(data.turbine_id), 60000);
    }

    async _loadSensorHistory(tid) {
        try {
            const res = await fetch(`${this.apiBase}/api/turbines/${tid}/sensor-history?days=7`);
            const data = await res.json();
            this._drawSensorChart(data.data || []);
        } catch (e) { console.error(e); }
    }

    async _loadHealthHistory(tid) {
        try {
            const res = await fetch(`${this.apiBase}/api/turbines/${tid}/health-history?days=7`);
            const data = await res.json();
            this._drawHealthChart(data.data || []);
        } catch (e) { console.error(e); }
    }

    async _loadVibrationSpectrum(tid) {
        try {
            const res = await fetch(`${this.apiBase}/api/turbines/${tid}/vibration-spectrum`);
            const data = await res.json();
            this._drawSpectrumChart(data);
        } catch (e) { console.error(e); }
    }

    _drawSensorChart(data) {
        const canvas = document.getElementById('sensorChart');
        const c = canvas.getContext('2d');
        canvas.width = canvas.parentElement.clientWidth;
        canvas.height = 200;
        c.clearRect(0, 0, canvas.width, canvas.height);
        c.fillStyle = '#0f172a';
        c.fillRect(0, 0, canvas.width, canvas.height);

        if (!data.length) {
            c.fillStyle = '#64748b'; c.font = '14px sans-serif'; c.textAlign = 'center';
            c.fillText('暂无数据', canvas.width / 2, 100);
            return;
        }

        const metrics = [
            { key: 'oil_temperature', label: '油温(°C)', color: '#f97316' },
            { key: 'moisture_content', label: '水分(ppm)', color: '#3b82f6' },
            { key: 'ferromagnetic_particles', label: '铁磁颗粒', color: '#a855f7' },
            { key: 'viscosity', label: '粘度', color: '#22c55e' },
            { key: 'acid_value', label: '酸值', color: '#ef4444' },
        ];

        const pad = { top: 30, right: 16, bottom: 30, left: 50 };
        const chartW = canvas.width - pad.left - pad.right;
        const chartH = canvas.height - pad.top - pad.bottom;
        const maxPoints = 200;
        const sampled = data.length > maxPoints ? data.filter((_, i) => i % Math.ceil(data.length / maxPoints) === 0) : data;

        c.font = '10px sans-serif'; c.fillStyle = '#64748b';
        c.textAlign = 'right';
        c.fillText(sampled[0] && sampled[0].time ? sampled[0].time.slice(5, 16) : '', pad.left, canvas.height - 8);
        c.textAlign = 'left';
        c.fillText(sampled.length > 1 && sampled[sampled.length-1].time ? sampled[sampled.length-1].time.slice(5, 16) : '', canvas.width - pad.right - 60, canvas.height - 8);

        let legendX = pad.left;
        metrics.forEach(m => {
            const values = sampled.map(d => d[m.key]).filter(v => v != null);
            if (!values.length) return;
            const min = Math.min(...values), max = Math.max(...values);
            const range = max - min || 1;

            c.beginPath(); c.strokeStyle = m.color; c.lineWidth = 1.5;
            sampled.forEach((d, i) => {
                const v = d[m.key];
                if (v == null) return;
                const x = pad.left + i * (chartW / Math.max(sampled.length - 1, 1));
                const y = pad.top + chartH - ((v - min) / range) * chartH;
                if (i === 0) c.moveTo(x, y); else c.lineTo(x, y);
            });
            c.stroke();

            c.fillStyle = m.color; c.font = '10px sans-serif'; c.textAlign = 'left';
            c.fillText(m.label, legendX, 16);
            legendX += c.measureText(m.label).width + 16;
        });
    }

    _drawHealthChart(data) {
        const canvas = document.getElementById('healthChart');
        const c = canvas.getContext('2d');
        canvas.width = canvas.parentElement.clientWidth;
        canvas.height = 200;
        c.clearRect(0, 0, canvas.width, canvas.height);
        c.fillStyle = '#0f172a';
        c.fillRect(0, 0, canvas.width, canvas.height);

        if (!data.length) {
            c.fillStyle = '#64748b'; c.font = '14px sans-serif'; c.textAlign = 'center';
            c.fillText('暂无数据', canvas.width / 2, 100);
            return;
        }

        const pad = { top: 30, right: 16, bottom: 30, left: 50 };
        const chartW = canvas.width - pad.left - pad.right;
        const chartH = canvas.height - pad.top - pad.bottom;
        const maxPoints = 200;
        const sampled = data.length > maxPoints ? data.filter((_, i) => i % Math.ceil(data.length / maxPoints) === 0) : data;

        const th60Y = pad.top + chartH - (60 / 100) * chartH;
        c.setLineDash([4, 4]); c.strokeStyle = 'rgba(239,68,68,0.5)'; c.lineWidth = 1;
        c.beginPath(); c.moveTo(pad.left, th60Y); c.lineTo(pad.left + chartW, th60Y); c.stroke();
        c.setLineDash([]); c.fillStyle = '#ef4444'; c.font = '10px sans-serif'; c.textAlign = 'left';
        c.fillText('60分阈值', pad.left + 4, th60Y - 4);

        const th80Y = pad.top + chartH - (80 / 100) * chartH;
        c.setLineDash([4, 4]); c.strokeStyle = 'rgba(234,179,8,0.5)';
        c.beginPath(); c.moveTo(pad.left, th80Y); c.lineTo(pad.left + chartW, th80Y); c.stroke();
        c.setLineDash([]); c.fillStyle = '#eab308';
        c.fillText('80分阈值', pad.left + 4, th80Y - 4);

        c.beginPath();
        const grad = c.createLinearGradient(0, pad.top, 0, pad.top + chartH);
        grad.addColorStop(0, 'rgba(96,165,250,0.3)'); grad.addColorStop(1, 'rgba(96,165,250,0.0)');
        sampled.forEach((d, i) => {
            const x = pad.left + i * (chartW / Math.max(sampled.length - 1, 1));
            const y = pad.top + chartH - ((d.score || 0) / 100) * chartH;
            if (i === 0) c.moveTo(x, y); else c.lineTo(x, y);
        });
        const lastX = pad.left + (sampled.length - 1) * (chartW / Math.max(sampled.length - 1, 1));
        c.lineTo(lastX, pad.top + chartH); c.lineTo(pad.left, pad.top + chartH); c.closePath();
        c.fillStyle = grad; c.fill();

        c.beginPath(); c.strokeStyle = '#60a5fa'; c.lineWidth = 2;
        sampled.forEach((d, i) => {
            const x = pad.left + i * (chartW / Math.max(sampled.length - 1, 1));
            const y = pad.top + chartH - ((d.score || 0) / 100) * chartH;
            if (i === 0) c.moveTo(x, y); else c.lineTo(x, y);
        });
        c.stroke();

        c.fillStyle = '#94a3b8'; c.font = '10px sans-serif'; c.textAlign = 'right';
        c.fillText('100', pad.left - 6, pad.top + 4);
        c.fillText('0', pad.left - 6, pad.top + chartH + 4);

        c.textAlign = 'right'; c.fillStyle = '#64748b';
        c.fillText(sampled[0] && sampled[0].time ? sampled[0].time.slice(5, 16) : '', pad.left + 60, canvas.height - 8);
        c.textAlign = 'left';
        c.fillText(sampled.length > 1 && sampled[sampled.length-1].time ? sampled[sampled.length-1].time.slice(5, 16) : '', canvas.width - pad.right - 60, canvas.height - 8);
    }

    _drawSpectrumChart(data) {
        const canvas = document.getElementById('spectrumChart');
        if (!canvas) return;
        const c = canvas.getContext('2d');
        canvas.width = canvas.parentElement.clientWidth;
        canvas.height = 240;
        c.clearRect(0, 0, canvas.width, canvas.height);
        c.fillStyle = '#0f172a';
        c.fillRect(0, 0, canvas.width, canvas.height);

        if (!data.frequencies || !data.frequencies.length) {
            c.fillStyle = '#64748b'; c.font = '14px sans-serif'; c.textAlign = 'center';
            c.fillText('暂无振动数据', canvas.width / 2, 120);
            return;
        }

        const freqs = data.frequencies;
        const amps = data.amplitudes;
        const pad = { top: 30, right: 16, bottom: 40, left: 50 };
        const chartW = canvas.width - pad.left - pad.right;
        const chartH = canvas.height - pad.top - pad.bottom;

        const maxFreq = Math.min(500, Math.max(...freqs));
        const maxAmp = Math.max(...amps) * 1.1 || 1;

        c.beginPath(); c.strokeStyle = '#60a5fa'; c.lineWidth = 1.5;
        for (let i = 0; i < freqs.length; i++) {
            const x = pad.left + (freqs[i] / maxFreq) * chartW;
            const y = pad.top + chartH - (amps[i] / maxAmp) * chartH;
            if (i === 0) c.moveTo(x, y); else c.lineTo(x, y);
        }
        c.stroke();

        const grad = c.createLinearGradient(0, pad.top, 0, pad.top + chartH);
        grad.addColorStop(0, 'rgba(96,165,250,0.15)'); grad.addColorStop(1, 'rgba(96,165,250,0.0)');
        c.beginPath();
        c.moveTo(pad.left, pad.top + chartH);
        for (let i = 0; i < freqs.length; i++) {
            const x = pad.left + (freqs[i] / maxFreq) * chartW;
            const y = pad.top + chartH - (amps[i] / maxAmp) * chartH;
            c.lineTo(x, y);
        }
        c.lineTo(pad.left + chartW, pad.top + chartH);
        c.closePath();
        c.fillStyle = grad; c.fill();

        const features = data.fault_features || [];
        features.forEach(f => {
            const x = pad.left + (f.actual_freq / maxFreq) * chartW;
            if (x < pad.left || x > pad.left + chartW) return;
            c.setLineDash([3, 3]);
            c.strokeStyle = f.severity === 'severe' ? '#ef4444' : (f.severity === 'warning' ? '#eab308' : '#64748b');
            c.lineWidth = 1;
            c.beginPath(); c.moveTo(x, pad.top); c.lineTo(x, pad.top + chartH); c.stroke();
            c.setLineDash([]);

            c.save();
            c.translate(x, pad.top - 2);
            c.rotate(-Math.PI / 4);
            c.fillStyle = f.severity === 'severe' ? '#ef4444' : (f.severity === 'warning' ? '#eab308' : '#94a3b8');
            c.font = '9px sans-serif'; c.textAlign = 'right';
            c.fillText(f.label, 0, 0);
            c.restore();
        });

        c.fillStyle = '#94a3b8'; c.font = '10px sans-serif'; c.textAlign = 'center';
        c.fillText('频率 (Hz)', pad.left + chartW / 2, canvas.height - 4);
        c.textAlign = 'right';
        c.fillText('幅值', pad.left - 6, pad.top + 4);

        c.fillStyle = '#64748b'; c.font = '9px sans-serif'; c.textAlign = 'center';
        for (let f = 0; f <= maxFreq; f += 100) {
            const x = pad.left + (f / maxFreq) * chartW;
            c.fillText(f + '', x, pad.top + chartH + 14);
        }

        if (data.order_spectrum && data.order_spectrum.orders) {
            this._drawOrderSpectrumOverlay(c, canvas, data.order_spectrum, pad, chartW, chartH, maxAmp);
        }
    }

    _drawOrderSpectrumOverlay(c, canvas, orderData, pad, chartW, chartH, maxAmp) {
        const orders = orderData.orders;
        const amps = orderData.amplitudes;
        if (!orders || !orders.length) return;

        const maxOrder = 15.0;
        const maxAmp2 = Math.max(...amps) * 1.1 || 1;
        const offsetY = pad.top + chartH + 30;
        const miniH = 40;

        c.fillStyle = 'rgba(15,23,42,0.9)';
        c.fillRect(pad.left, offsetY, chartW, miniH);

        c.beginPath(); c.strokeStyle = '#f97316'; c.lineWidth = 1;
        for (let i = 0; i < orders.length; i++) {
            const x = pad.left + (orders[i] / maxOrder) * chartW;
            const y = offsetY + miniH - (amps[i] / maxAmp2) * miniH;
            if (i === 0) c.moveTo(x, y); else c.lineTo(x, y);
        }
        c.stroke();

        if (orderData.shaft_order) {
            const sx = pad.left + (orderData.shaft_order / maxOrder) * chartW;
            if (sx > pad.left && sx < pad.left + chartW) {
                c.setLineDash([2, 2]); c.strokeStyle = '#ef4444'; c.lineWidth = 1;
                c.beginPath(); c.moveTo(sx, offsetY); c.lineTo(sx, offsetY + miniH); c.stroke();
                c.setLineDash([]);
                c.fillStyle = '#ef4444'; c.font = '8px sans-serif'; c.textAlign = 'center';
                c.fillText('GM×1', sx, offsetY - 2);
            }
        }

        c.fillStyle = '#94a3b8'; c.font = '8px sans-serif'; c.textAlign = 'center';
        c.fillText('阶次谱 (Order)', pad.left + chartW / 2, offsetY + miniH + 10);
    }
}
