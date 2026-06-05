class WindfarmMap {
    constructor(containerId, tooltipId, onTurbineClick) {
        this.container = document.getElementById(containerId);
        this.canvas = document.createElement('canvas');
        this.canvas.id = 'farmCanvas';
        this.canvas.style.width = '100%';
        this.canvas.style.height = '100%';
        this.canvas.style.cursor = 'pointer';
        this.container.appendChild(this.canvas);

        this.tooltip = document.getElementById(tooltipId);
        this.ctx = this.canvas.getContext('2d');
        this.turbines = [];
        this.positions = [];
        this.hoveredIdx = null;
        this.onTurbineClick = onTurbineClick;

        this._bindEvents();
        this.resize();
        window.addEventListener('resize', () => this.resize());
    }

    resize() {
        this.canvas.width = this.container.clientWidth;
        this.canvas.height = this.container.clientHeight;
        this._calcPositions();
        this.draw();
    }

    _calcPositions() {
        this.positions = [];
        const w = this.canvas.width;
        const h = this.canvas.height;
        const cols = 10, rows = 8;
        const padX = w * 0.06, padY = h * 0.06;
        const cellW = (w - 2 * padX) / cols;
        const cellH = (h - 2 * padY) / rows;
        for (let i = 0; i < 80; i++) {
            const row = Math.floor(i / cols);
            const col = i % cols;
            const offset = row % 2 === 0 ? 0 : cellW * 0.5;
            this.positions.push({
                x: padX + col * cellW + cellW / 2 + offset,
                y: padY + row * cellH + cellH / 2,
                size: Math.min(cellW, cellH) * 0.32
            });
        }
    }

    _drawTriangle(cx, cy, size, color, strokeColor) {
        const ctx = this.ctx;
        ctx.beginPath();
        ctx.moveTo(cx, cy - size);
        ctx.lineTo(cx - size * 0.866, cy + size * 0.5);
        ctx.lineTo(cx + size * 0.866, cy + size * 0.5);
        ctx.closePath();
        ctx.fillStyle = color;
        ctx.fill();
        if (strokeColor) {
            ctx.strokeStyle = strokeColor;
            ctx.lineWidth = 2;
            ctx.stroke();
        }
    }

    draw() {
        const ctx = this.ctx;
        const cw = this.canvas.width, ch = this.canvas.height;
        ctx.clearRect(0, 0, cw, ch);
        ctx.fillStyle = '#0f172a';
        ctx.fillRect(0, 0, cw, ch);

        ctx.strokeStyle = 'rgba(51,65,85,0.3)';
        ctx.lineWidth = 0.5;
        for (let x = 0; x < cw; x += 60) {
            ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, ch); ctx.stroke();
        }
        for (let y = 0; y < ch; y += 60) {
            ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(cw, y); ctx.stroke();
        }

        for (let i = 0; i < 80; i++) {
            const pos = this.positions[i];
            if (!pos) continue;
            const t = this.turbines[i] || { health_score: 100, status: 'healthy', color: '#22c55e' };
            const hovered = this.hoveredIdx === i;
            const size = hovered ? pos.size * 1.3 : pos.size;
            const stroke = hovered ? '#ffffff' : null;

            if (t.status === 'critical') {
                ctx.shadowColor = '#ef4444'; ctx.shadowBlur = hovered ? 20 : 10;
            } else if (t.status === 'warning') {
                ctx.shadowColor = '#eab308'; ctx.shadowBlur = hovered ? 15 : 6;
            } else {
                ctx.shadowColor = 'transparent'; ctx.shadowBlur = 0;
            }

            this._drawTriangle(pos.x, pos.y, size, t.color, stroke);
            ctx.shadowBlur = 0;

            ctx.fillStyle = '#e2e8f0';
            ctx.font = `${Math.max(9, pos.size * 0.5)}px 'Microsoft YaHei', sans-serif`;
            ctx.textAlign = 'center';
            ctx.fillText(`T${String(i + 1).padStart(3, '0')}`, pos.x, pos.y + pos.size + 14);

            if (t.health_score !== undefined && t.health_score !== 100) {
                ctx.fillStyle = t.color;
                ctx.font = `bold ${Math.max(8, pos.size * 0.45)}px sans-serif`;
                ctx.fillText(t.health_score.toFixed(0), pos.x, pos.y + 4);
            }
        }
    }

    _getIdxAt(mx, my) {
        for (let i = 0; i < this.positions.length; i++) {
            const p = this.positions[i];
            const dx = mx - p.x, dy = my - p.y;
            if (Math.sqrt(dx * dx + dy * dy) < p.size * 1.2) return i;
        }
        return -1;
    }

    _bindEvents() {
        let rafId = null;
        this.canvas.addEventListener('mousemove', (e) => {
            const rect = this.canvas.getBoundingClientRect();
            const mx = (e.clientX - rect.left) * (this.canvas.width / rect.width);
            const my = (e.clientY - rect.top) * (this.canvas.height / rect.height);
            const idx = this._getIdxAt(mx, my);
            if (idx !== this.hoveredIdx) {
                this.hoveredIdx = idx;
                if (rafId) cancelAnimationFrame(rafId);
                rafId = requestAnimationFrame(() => this.draw());
            }
            if (idx >= 0) {
                this.canvas.style.cursor = 'pointer';
                const t = this.turbines[idx] || {};
                this.tooltip.style.display = 'block';
                this.tooltip.style.left = (e.clientX + 12) + 'px';
                this.tooltip.style.top = (e.clientY - 30) + 'px';
                this.tooltip.innerHTML = `<strong>T${String(idx+1).padStart(3,'0')}</strong> 健康度: ${(t.health_score||100).toFixed(1)}`;
            } else {
                this.canvas.style.cursor = 'default';
                this.tooltip.style.display = 'none';
            }
        });

        this.canvas.addEventListener('click', (e) => {
            const rect = this.canvas.getBoundingClientRect();
            const mx = (e.clientX - rect.left) * (this.canvas.width / rect.width);
            const my = (e.clientY - rect.top) * (this.canvas.height / rect.height);
            const idx = this._getIdxAt(mx, my);
            if (idx >= 0 && this.onTurbineClick) {
                this.onTurbineClick(idx);
            }
        });

        this.canvas.addEventListener('mouseleave', () => {
            this.tooltip.style.display = 'none';
            if (this.hoveredIdx !== null) {
                this.hoveredIdx = null;
                this.draw();
            }
        });
    }

    updateTurbines(turbines) {
        this.turbines = turbines;
        this.draw();
    }
}
