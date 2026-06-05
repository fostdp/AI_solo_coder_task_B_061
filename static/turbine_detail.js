class TurbineDetail {
    constructor(panelId, overlayId, apiBase) {
        this.panel = document.getElementById(panelId);
        this.overlay = document.getElementById(overlayId);
        this.apiBase = apiBase;
        this.turbines = [];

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

        this._loadSensorHistory(tid);
        this._loadHealthHistory(tid);
    }

    close() {
        this.panel.classList.remove('open');
        this.overlay.style.display = 'none';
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
}
