class WindfarmMap {
    constructor(canvasId, options = {}) {
        this.canvasId = canvasId;
        this.canvas = document.getElementById(canvasId);
        this.ctx = this.canvas.getContext('2d');
        this.fans = [];
        this.onFanClick = options.onFanClick || null;
        
        this.cols = options.cols || 10;
        this.rows = options.rows || 8;
        this.cellWidth = options.cellWidth || 70;
        this.cellHeight = options.cellHeight || 70;
        this.padding = options.padding || 40;
        
        this.geoJsonData = options.geoJson || null;
        this.useGeoCoordinates = options.useGeoCoordinates || false;
        
        this._initCanvas();
    }
    
    _initCanvas() {
        this.canvas.width = this.cols * this.cellWidth + this.padding * 2;
        this.canvas.height = this.rows * this.cellHeight + this.padding * 2;
        
        this.canvas.addEventListener('click', (e) => this._handleClick(e));
    }
    
    setGeoJson(geoJson) {
        this.geoJsonData = geoJson;
        this.useGeoCoordinates = true;
        this._updateCanvasSize();
    }
    
    _updateCanvasSize() {
        if (this.useGeoCoordinates && this.geoJsonData) {
            const bounds = this._getGeoBounds();
            const aspectRatio = (bounds.maxLng - bounds.minLng) / (bounds.maxLat - bounds.minLat);
            this.canvas.width = 800;
            this.canvas.height = 800 / aspectRatio;
        }
    }
    
    _getGeoBounds() {
        let minLat = Infinity, maxLat = -Infinity;
        let minLng = Infinity, maxLng = -Infinity;
        
        this.geoJsonData.features.forEach(feature => {
            const [lng, lat] = feature.geometry.coordinates;
            minLat = Math.min(minLat, lat);
            maxLat = Math.max(maxLat, lat);
            minLng = Math.min(minLng, lng);
            maxLng = Math.max(maxLng, lng);
        });
        
        return { minLat, maxLat, minLng, maxLng };
    }
    
    _geoToPixel(lat, lng) {
        if (!this.geoJsonData) return null;
        
        const bounds = this._getGeoBounds();
        const width = this.canvas.width - this.padding * 2;
        const height = this.canvas.height - this.padding * 2;
        
        const x = this.padding + ((lng - bounds.minLng) / (bounds.maxLng - bounds.minLng)) * width;
        const y = this.padding + ((bounds.maxLat - lat) / (bounds.maxLat - bounds.minLat)) * height;
        
        return { x, y };
    }
    
    setFans(fansData) {
        this.fans = fansData;
        this.render();
    }
    
    updateFan(fanData) {
        const index = this.fans.findIndex(f => f.fan_id === fanData.fan_id);
        if (index !== -1) {
            this.fans[index] = { ...this.fans[index], ...fanData };
            this.render();
        }
    }
    
    _getHealthColor(score) {
        if (score > 80) return '#10b981';
        if (score >= 50) return '#f59e0b';
        return '#ef4444';
    }
    
    _getFanPosition(fan, index) {
        if (this.useGeoCoordinates && fan.position?.lat && fan.position?.lng) {
            return this._geoToPixel(fan.position.lat, fan.position.lng);
        }
        
        const row = Math.floor(index / this.cols);
        const col = index % this.cols;
        return {
            x: this.padding + col * this.cellWidth + this.cellWidth / 2,
            y: this.padding + row * this.cellHeight + this.cellHeight / 2
        };
    }
    
    render() {
        this.ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
        
        this.fans.forEach((fan, index) => {
            const pos = this._getFanPosition(fan, index);
            if (!pos) return;
            
            const color = this._getHealthColor(fan.health_score);
            this._drawFan(pos.x, pos.y, 25, color, fan.fan_id, fan.health_score);
        });
    }
    
    _drawFan(x, y, size, color, label, score) {
        const triangleSize = size * 0.7;
        
        this.ctx.beginPath();
        this.ctx.moveTo(x, y - triangleSize);
        this.ctx.lineTo(x - triangleSize * 0.866, y + triangleSize * 0.5);
        this.ctx.lineTo(x + triangleSize * 0.866, y + triangleSize * 0.5);
        this.ctx.closePath();
        
        const gradient = this.ctx.createRadialGradient(x, y, 0, x, y, triangleSize);
        gradient.addColorStop(0, color);
        gradient.addColorStop(1, this._shadeColor(color, -30));
        
        this.ctx.fillStyle = gradient;
        this.ctx.fill();
        
        this.ctx.strokeStyle = 'rgba(255, 255, 255, 0.3)';
        this.ctx.lineWidth = 2;
        this.ctx.stroke();
        
        this.ctx.beginPath();
        this.ctx.arc(x, y, triangleSize * 0.15, 0, 2 * Math.PI);
        this.ctx.fillStyle = 'rgba(255, 255, 255, 0.8)';
        this.ctx.fill();
        
        this.ctx.fillStyle = '#fff';
        this.ctx.font = 'bold 9px sans-serif';
        this.ctx.textAlign = 'center';
        this.ctx.fillText(label.replace('FAN-', ''), x, y + triangleSize * 0.8);
        
        this.ctx.font = '8px sans-serif';
        this.ctx.fillStyle = 'rgba(255, 255, 255, 0.8)';
        this.ctx.fillText(score.toFixed(0) + '%', x, y + triangleSize + 10);
    }
    
    _shadeColor(color, percent) {
        const num = parseInt(color.replace('#', ''), 16);
        const amt = Math.round(2.55 * percent);
        const R = (num >> 16) + amt;
        const G = (num >> 8 & 0x00FF) + amt;
        const B = (num & 0x0000FF) + amt;
        return '#' + (0x1000000 +
            (R < 255 ? R < 1 ? 0 : R : 255) * 0x10000 +
            (G < 255 ? G < 1 ? 0 : G : 255) * 0x100 +
            (B < 255 ? B < 1 ? 0 : B : 255)
        ).toString(16).slice(1);
    }
    
    _handleClick(e) {
        const rect = this.canvas.getBoundingClientRect();
        const scaleX = this.canvas.width / rect.width;
        const scaleY = this.canvas.height / rect.height;
        const clickX = (e.clientX - rect.left) * scaleX;
        const clickY = (e.clientY - rect.top) * scaleY;
        
        for (let index = 0; index < this.fans.length; index++) {
            const fan = this.fans[index];
            const pos = this._getFanPosition(fan, index);
            if (!pos) continue;
            
            const dist = Math.sqrt((clickX - pos.x) ** 2 + (clickY - pos.y) ** 2);
            if (dist < 30) {
                if (this.onFanClick) {
                    this.onFanClick(fan.fan_id);
                }
                return;
            }
        }
    }
    
    resize(width, height) {
        this.canvas.width = width;
        this.canvas.height = height;
        this.render();
    }
}

class HeatmapView {
    constructor(canvasId, legendCanvasId) {
        this.canvasId = canvasId;
        this.canvas = document.getElementById(canvasId);
        this.ctx = this.canvas.getContext('2d');
        this.legendCanvas = document.getElementById(legendCanvasId);
        this.legendCtx = this.legendCanvas.getContext('2d');
        this.fans = [];
        
        this.cols = 10;
        this.rows = 8;
        this.cellWidth = 70;
        this.cellHeight = 70;
        this.padding = 40;
        
        this._init();
    }
    
    _init() {
        this.canvas.width = this.cols * this.cellWidth + this.padding * 2;
        this.canvas.height = this.rows * this.cellHeight + this.padding * 2;
        this._drawLegend();
    }
    
    setFans(fansData) {
        this.fans = fansData;
        this.render();
    }
    
    updateFan(fanData) {
        const index = this.fans.findIndex(f => f.fan_id === fanData.fan_id);
        if (index !== -1) {
            this.fans[index] = { ...this.fans[index], ...fanData };
            this.render();
        }
    }
    
    _getHeatmapColor(score) {
        if (score >= 90) return '#10b981';
        if (score >= 80) return '#34d399';
        if (score >= 70) return '#84cc16';
        if (score >= 60) return '#eab308';
        if (score >= 50) return '#f59e0b';
        if (score >= 40) return '#f97316';
        return '#ef4444';
    }
    
    render() {
        this.ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
        
        for (let row = 0; row < this.rows; row++) {
            for (let col = 0; col < this.cols; col++) {
                const index = row * this.cols + col;
                const fan = this.fans[index];
                if (!fan) continue;
                
                const x = this.padding + col * this.cellWidth;
                const y = this.padding + row * this.cellHeight;
                const color = this._getHeatmapColor(fan.health_score);
                
                this.ctx.fillStyle = color;
                this.ctx.fillRect(x + 5, y + 5, this.cellWidth - 10, this.cellHeight - 10);
                
                this.ctx.fillStyle = '#fff';
                this.ctx.font = 'bold 10px sans-serif';
                this.ctx.textAlign = 'center';
                this.ctx.fillText(fan.fan_id.replace('FAN-', ''), x + this.cellWidth / 2, y + this.cellHeight / 2 - 5);
                
                this.ctx.font = '9px sans-serif';
                this.ctx.fillStyle = 'rgba(255, 255, 255, 0.9)';
                this.ctx.fillText(fan.health_score.toFixed(0) + '%', x + this.cellWidth / 2, y + this.cellHeight / 2 + 10);
            }
        }
    }
    
    _drawLegend() {
        const width = 200;
        const height = 20;
        this.legendCanvas.width = width;
        this.legendCanvas.height = height;
        
        const gradient = this.legendCtx.createLinearGradient(0, 0, width, 0);
        gradient.addColorStop(0, '#ef4444');
        gradient.addColorStop(0.3, '#f97316');
        gradient.addColorStop(0.5, '#eab308');
        gradient.addColorStop(0.7, '#84cc16');
        gradient.addColorStop(1, '#10b981');
        
        this.legendCtx.fillStyle = gradient;
        this.legendCtx.fillRect(0, 0, width, height);
        
        this.legendCtx.fillStyle = '#fff';
        this.legendCtx.font = '9px sans-serif';
        this.legendCtx.textAlign = 'left';
        this.legendCtx.fillText('0%', 2, height - 3);
        this.legendCtx.textAlign = 'center';
        this.legendCtx.fillText('50%', width / 2, height - 3);
        this.legendCtx.textAlign = 'right';
        this.legendCtx.fillText('100%', width - 2, height - 3);
    }
}
