const PARAMS = {
    temperature: { label: '温度', unit: '°C', color: '#ef4444' },
    moisture: { label: '水分含量', unit: 'ppm', color: '#3b82f6' },
    ferrous_particles: { label: '铁磁颗粒', unit: 'ppm', color: '#8b5cf6' },
    viscosity: { label: '粘度', unit: 'cSt', color: '#f59e0b' },
    acid_value: { label: '酸值', unit: 'mgKOH/g', color: '#10b981' }
};

function drawHealthGauge(canvasId, score) {
    const canvas = document.getElementById(canvasId);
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

function drawTrendChart(canvasId, trendData) {
    const canvas = document.getElementById(canvasId);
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

function drawHealthChart(canvasId, healthHistory) {
    const canvas = document.getElementById(canvasId);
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

function drawLayoutCanvas(canvasId, fans, onFanClick) {
    const canvas = document.getElementById(canvasId);
    const ctx = canvas.getContext('2d');
    
    const cols = 10;
    const rows = 8;
    const cellWidth = 70;
    const cellHeight = 70;
    const padding = 40;

    canvas.width = cols * cellWidth + padding * 2;
    canvas.height = rows * cellHeight + padding * 2;

    ctx.clearRect(0, 0, canvas.width, canvas.height);

    for (let row = 0; row < rows; row++) {
        for (let col = 0; col < cols; col++) {
            const x = padding + col * cellWidth + cellWidth / 2;
            const y = padding + row * cellHeight + cellHeight / 2;
            
            const fanIndex = row * cols + col;
            const fan = fans[fanIndex];
            
            if (fan) {
                let color;
                if (fan.health_score > 80) {
                    color = '#10b981';
                } else if (fan.health_score >= 50) {
                    color = '#f59e0b';
                } else {
                    color = '#ef4444';
                }

                drawFan(ctx, x, y, 25, color, fan.fan_id, fan.health_score);
            }
        }
    }

    canvas.onclick = (e) => {
        const rect = canvas.getBoundingClientRect();
        const scaleX = canvas.width / rect.width;
        const scaleY = canvas.height / rect.height;
        const x = (e.clientX - rect.left) * scaleX;
        const y = (e.clientY - rect.top) * scaleY;

        for (let row = 0; row < rows; row++) {
            for (let col = 0; col < cols; col++) {
                const fanX = padding + col * cellWidth + cellWidth / 2;
                const fanY = padding + row * cellHeight + cellHeight / 2;
                const dist = Math.sqrt((x - fanX) ** 2 + (y - fanY) ** 2);
                
                if (dist < 30) {
                    const fanIndex = row * cols + col;
                    if (fans[fanIndex] && onFanClick) {
                        onFanClick(fans[fanIndex].fan_id);
                    }
                    return;
                }
            }
        }
    };
}

function drawFan(ctx, x, y, size, color, label, score) {
    const triangleSize = size * 0.7;
    
    ctx.beginPath();
    ctx.moveTo(x, y - triangleSize);
    ctx.lineTo(x - triangleSize * 0.866, y + triangleSize * 0.5);
    ctx.lineTo(x + triangleSize * 0.866, y + triangleSize * 0.5);
    ctx.closePath();

    const gradient = ctx.createRadialGradient(x, y, 0, x, y, triangleSize);
    gradient.addColorStop(0, color);
    gradient.addColorStop(1, shadeColor(color, -30));
    
    ctx.fillStyle = gradient;
    ctx.fill();
    
    ctx.strokeStyle = 'rgba(255, 255, 255, 0.3)';
    ctx.lineWidth = 2;
    ctx.stroke();

    ctx.beginPath();
    ctx.arc(x, y, triangleSize * 0.15, 0, 2 * Math.PI);
    ctx.fillStyle = 'rgba(255, 255, 255, 0.8)';
    ctx.fill();

    ctx.fillStyle = '#fff';
    ctx.font = 'bold 9px sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(label.replace('FAN-', ''), x, y + triangleSize * 0.8);
    
    ctx.font = '8px sans-serif';
    ctx.fillStyle = 'rgba(255, 255, 255, 0.8)';
    ctx.fillText(score.toFixed(0) + '%', x, y + triangleSize + 10);
}

function drawHeatmapCanvas(canvasId, fans) {
    const canvas = document.getElementById(canvasId);
    const ctx = canvas.getContext('2d');
    
    const cols = 10;
    const rows = 8;
    const cellWidth = 70;
    const cellHeight = 70;
    const padding = 40;

    canvas.width = cols * cellWidth + padding * 2;
    canvas.height = rows * cellHeight + padding * 2;

    ctx.clearRect(0, 0, canvas.width, canvas.height);

    for (let row = 0; row < rows; row++) {
        for (let col = 0; col < cols; col++) {
            const x = padding + col * cellWidth;
            const y = padding + row * cellHeight;
            
            const fanIndex = row * cols + col;
            const fan = fans[fanIndex];
            
            if (fan) {
                const score = fan.health_score;
                const color = getHeatmapColor(score);
                
                ctx.fillStyle = color;
                ctx.fillRect(x + 5, y + 5, cellWidth - 10, cellHeight - 10);
                
                ctx.fillStyle = '#fff';
                ctx.font = 'bold 10px sans-serif';
                ctx.textAlign = 'center';
                ctx.fillText(fan.fan_id.replace('FAN-', ''), x + cellWidth / 2, y + cellHeight / 2 - 5);
                
                ctx.font = '9px sans-serif';
                ctx.fillStyle = 'rgba(255, 255, 255, 0.9)';
                ctx.fillText(score.toFixed(0) + '%', x + cellWidth / 2, y + cellHeight / 2 + 10);
            }
        }
    }

    drawHeatmapLegend('heatmapLegend');
}

function getHeatmapColor(score) {
    if (score >= 90) return '#10b981';
    if (score >= 80) return '#34d399';
    if (score >= 70) return '#84cc16';
    if (score >= 60) return '#eab308';
    if (score >= 50) return '#f59e0b';
    if (score >= 40) return '#f97316';
    return '#ef4444';
}

function drawHeatmapLegend(canvasId) {
    const canvas = document.getElementById(canvasId);
    const ctx = canvas.getContext('2d');
    const width = 200;
    const height = 20;
    
    canvas.width = width;
    canvas.height = height;

    const gradient = ctx.createLinearGradient(0, 0, width, 0);
    gradient.addColorStop(0, '#ef4444');
    gradient.addColorStop(0.3, '#f97316');
    gradient.addColorStop(0.5, '#eab308');
    gradient.addColorStop(0.7, '#84cc16');
    gradient.addColorStop(1, '#10b981');

    ctx.fillStyle = gradient;
    ctx.fillRect(0, 0, width, height);

    ctx.fillStyle = '#fff';
    ctx.font = '9px sans-serif';
    ctx.textAlign = 'left';
    ctx.fillText('0%', 2, height - 3);
    ctx.textAlign = 'center';
    ctx.fillText('50%', width / 2, height - 3);
    ctx.textAlign = 'right';
    ctx.fillText('100%', width - 2, height - 3);
}

function shadeColor(color, percent) {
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
