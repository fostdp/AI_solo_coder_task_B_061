class ComparisonView {
    constructor(modalId, apiBase) {
        this.modal = document.getElementById(modalId);
        this.apiBase = apiBase;
        this.turbines = [];
        this.selectedIds = new Set();
        this.groupBy = 'none';
        this._offscreen = document.createElement('canvas');
        this._offscreenCtx = this._offscreen.getContext('2d');
        this._bindEvents();
    }

    setTurbines(turbines) {
        this.turbines = turbines || [];
        this._renderSelector();
    }

    _bindEvents() {
        document.getElementById('comparisonClose')?.addEventListener('click', () => this.close());
        document.getElementById('comparisonOverlay')?.addEventListener('click', () => this.close());
        document.getElementById('comparisonRun')?.addEventListener('click', () => this._runComparison());
        document.getElementById('comparisonGroupBy')?.addEventListener('change', (e) => {
            this.groupBy = e.target.value;
            this._renderSelector();
        });
        document.getElementById('comparisonSelectAll')?.addEventListener('click', () => this._selectAll());
        document.getElementById('comparisonClearAll')?.addEventListener('click', () => this._clearAll());
    }

    open() {
        this.modal.style.display = 'flex';
        this._renderSelector();
    }

    close() {
        this.modal.style.display = 'none';
    }

    _renderSelector() {
        const container = document.getElementById('comparisonSelector');
        if (!container) return;
        container.innerHTML = '';

        const grouped = this._groupTurbines();
        const colors = ['#60a5fa', '#f97316', '#22c55e', '#a855f7', '#ef4444', '#eab308', '#06b6d4', '#ec4899', '#84cc16', '#f43f5e'];

        for (const [groupName, tids] of Object.entries(grouped)) {
            const groupDiv = document.createElement('div');
            groupDiv.className = 'comparison-group';

            const groupLabel = document.createElement('div');
            groupLabel.className = 'comparison-group-label';
            groupLabel.textContent = groupName;
            groupDiv.appendChild(groupLabel);

            const chips = document.createElement('div');
            chips.className = 'comparison-chips';
            tids.forEach((tid, idx) => {
                const chip = document.createElement('span');
                chip.className = `comparison-chip ${this.selectedIds.has(tid) ? 'selected' : ''}`;
                const t = this.turbines.find(t => t.turbine_id === tid);
                const score = t ? (t.health_score || 100).toFixed(0) : '100';
                const colorIdx = idx % colors.length;
                chip.innerHTML = `<span class="chip-dot" style="background:${colors[colorIdx]}"></span>${tid} (${score})`;
                chip.addEventListener('click', () => {
                    if (this.selectedIds.has(tid)) {
                        this.selectedIds.delete(tid);
                        chip.classList.remove('selected');
                    } else if (this.selectedIds.size < 10) {
                        this.selectedIds.add(tid);
                        chip.classList.add('selected');
                    }
                });
                chips.appendChild(chip);
            });

            groupDiv.appendChild(chips);
            container.appendChild(groupDiv);
        }
    }

    _groupTurbines() {
        const groups = {};
        if (this.groupBy === 'model') {
            this.turbines.forEach(t => {
                const model = t.model || 'default';
                if (!groups[model]) groups[model] = [];
                groups[model].push(t.turbine_id);
            });
        } else if (this.groupBy === 'status') {
            this.turbines.forEach(t => {
                const status = t.status || 'healthy';
                if (!groups[status]) groups[status] = [];
                groups[status].push(t.turbine_id);
            });
        } else {
            groups['全部风机'] = this.turbines.map(t => t.turbine_id);
        }
        return groups;
    }

    _selectAll() {
        this.selectedIds.clear();
        this.turbines.slice(0, 10).forEach(t => this.selectedIds.add(t.turbine_id));
        this._renderSelector();
    }

    _clearAll() {
        this.selectedIds.clear();
        this._renderSelector();
    }

    _downsample(arr, maxPoints) {
        if (!arr || arr.length <= maxPoints) return arr;
        const step = Math.ceil(arr.length / maxPoints);
        const result = [];
        for (let i = 0; i < arr.length; i += step) {
            result.push(arr[i]);
        }
        return result;
    }

    _getMaxPoints(numTurbines) {
        const budget = 6000;
        return Math.max(30, Math.floor(budget / Math.max(numTurbines, 1)));
    }

    async _runComparison() {
        if (this.selectedIds.size < 2) {
            alert('请至少选择2台风机进行对比');
            return;
        }

        const ids = Array.from(this.selectedIds).join(',');
        try {
            const res = await fetch(`${this.apiBase}/api/turbines/comparison?turbine_ids=${ids}&days=7&group_by=${this.groupBy}`);
            const data = await res.json();
            this._drawComparisonCharts(data);
        } catch (e) {
            console.error(e);
        }
    }

    _drawComparisonCharts(data) {
        this._drawHealthComparison(data);
        this._drawParamComparison(data, 'viscosity', '粘度');
        this._drawParamComparison(data, 'acid_value', '酸值');
        this._drawParamComparison(data, 'ferromagnetic_particles', '铁磁颗粒');
    }

    _renderOffscreen(width, height, drawFn) {
        this._offscreen.width = width;
        this._offscreen.height = height;
        const oc = this._offscreenCtx;
        oc.clearRect(0, 0, width, height);
        drawFn(oc, width, height);
        return this._offscreen;
    }

    _drawHealthComparison(data) {
        const canvas = document.getElementById('comparisonHealthChart');
        if (!canvas) return;
        const width = canvas.parentElement.clientWidth;
        const height = 280;

        const offscreenResult = this._renderOffscreen(width, height, (c, cw, ch) => {
            c.fillStyle = '#0f172a';
            c.fillRect(0, 0, cw, ch);

            const colors = ['#60a5fa', '#f97316', '#22c55e', '#a855f7', '#ef4444', '#eab308', '#06b6d4', '#ec4899', '#84cc16', '#f43f5e'];
            const pad = { top: 30, right: 20, bottom: 30, left: 50 };
            const chartW = cw - pad.left - pad.right;
            const chartH = ch - pad.top - pad.bottom;

            const th80Y = pad.top + chartH - (80 / 100) * chartH;
            c.setLineDash([4, 4]); c.strokeStyle = 'rgba(234,179,8,0.3)'; c.lineWidth = 1;
            c.beginPath(); c.moveTo(pad.left, th80Y); c.lineTo(pad.left + chartW, th80Y); c.stroke();
            c.setLineDash([]);

            const th60Y = pad.top + chartH - (60 / 100) * chartH;
            c.setLineDash([4, 4]); c.strokeStyle = 'rgba(239,68,68,0.3)';
            c.beginPath(); c.moveTo(pad.left, th60Y); c.lineTo(pad.left + chartW, th60Y); c.stroke();
            c.setLineDash([]);

            const numTurbines = (data.turbines || []).length;
            const maxPoints = this._getMaxPoints(numTurbines);

            let legendX = pad.left;
            (data.turbines || []).forEach((turbine, idx) => {
                const history = turbine.health_history || [];
                if (!history.length) return;
                const sampled = this._downsample(history, maxPoints);
                const color = colors[idx % colors.length];

                c.beginPath(); c.strokeStyle = color; c.lineWidth = 2;
                sampled.forEach((d, i) => {
                    const x = pad.left + i * (chartW / Math.max(sampled.length - 1, 1));
                    const y = pad.top + chartH - ((d.score || 0) / 100) * chartH;
                    if (i === 0) c.moveTo(x, y); else c.lineTo(x, y);
                });
                c.stroke();

                c.fillStyle = color; c.font = '10px sans-serif'; c.textAlign = 'left';
                c.fillText(turbine.turbine_id, legendX, 16);
                legendX += c.measureText(turbine.turbine_id).width + 20;
            });

            c.fillStyle = '#94a3b8'; c.font = '10px sans-serif'; c.textAlign = 'right';
            c.fillText('100', pad.left - 6, pad.top + 4);
            c.fillText('0', pad.left - 6, pad.top + chartH + 4);
        });

        const c = canvas.getContext('2d');
        canvas.width = width;
        canvas.height = height;
        c.drawImage(offscreenResult, 0, 0);
    }

    _drawParamComparison(data, paramKey, paramLabel) {
        const canvas = document.getElementById(`comparison${paramKey}Chart`);
        if (!canvas) return;
        const width = canvas.parentElement.clientWidth;
        const height = 200;

        const offscreenResult = this._renderOffscreen(width, height, (c, cw, ch) => {
            c.fillStyle = '#0f172a';
            c.fillRect(0, 0, cw, ch);

            const colors = ['#60a5fa', '#f97316', '#22c55e', '#a855f7', '#ef4444', '#eab308', '#06b6d4', '#ec4899', '#84cc16', '#f43f5e'];
            const pad = { top: 30, right: 20, bottom: 30, left: 50 };
            const chartW = cw - pad.left - pad.right;
            const chartH = ch - pad.top - pad.bottom;

            let globalMin = Infinity, globalMax = -Infinity;
            (data.turbines || []).forEach(turbine => {
                const history = turbine.sensor_history || [];
                history.forEach(d => {
                    const v = d[paramKey];
                    if (v != null) {
                        globalMin = Math.min(globalMin, v);
                        globalMax = Math.max(globalMax, v);
                    }
                });
            });
            if (globalMin === Infinity) { globalMin = 0; globalMax = 1; }
            const range = globalMax - globalMin || 1;

            const numTurbines = (data.turbines || []).length;
            const maxPoints = this._getMaxPoints(numTurbines);

            let legendX = pad.left;
            (data.turbines || []).forEach((turbine, idx) => {
                const history = turbine.sensor_history || [];
                if (!history.length) return;
                const sampled = this._downsample(history, maxPoints);
                const color = colors[idx % colors.length];

                c.beginPath(); c.strokeStyle = color; c.lineWidth = 1.5;
                sampled.forEach((d, i) => {
                    const v = d[paramKey];
                    if (v == null) return;
                    const x = pad.left + i * (chartW / Math.max(sampled.length - 1, 1));
                    const y = pad.top + chartH - ((v - globalMin) / range) * chartH;
                    if (i === 0) c.moveTo(x, y); else c.lineTo(x, y);
                });
                c.stroke();

                c.fillStyle = color; c.font = '10px sans-serif'; c.textAlign = 'left';
                c.fillText(turbine.turbine_id, legendX, 16);
                legendX += c.measureText(turbine.turbine_id).width + 20;
            });

            c.fillStyle = '#94a3b8'; c.font = '10px sans-serif'; c.textAlign = 'center';
            c.fillText(`${paramLabel} 对比`, cw / 2, ch - 4);
        });

        const c = canvas.getContext('2d');
        canvas.width = width;
        canvas.height = height;
        c.drawImage(offscreenResult, 0, 0);
    }
}
