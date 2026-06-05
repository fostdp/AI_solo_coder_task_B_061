const API_BASE = 'http://localhost:8000/api';
const WS_BASE = 'ws://localhost:8000/ws';

class ApiClient {
    constructor() {
        this.ws = null;
        this.wsHandlers = [];
    }

    async getFans() {
        const response = await fetch(`${API_BASE}/fans`);
        return response.json();
    }

    async getFanDetail(fanId) {
        const response = await fetch(`${API_BASE}/fans/${fanId}`);
        return response.json();
    }

    async getAlerts(active = true) {
        const response = await fetch(`${API_BASE}/alerts?active=${active}`);
        return response.json();
    }

    async acknowledgeAlert(alertId) {
        const response = await fetch(`${API_BASE}/alerts/${alertId}/acknowledge`, {
            method: 'POST'
        });
        return response.json();
    }

    async getMaintenanceOrders() {
        const response = await fetch(`${API_BASE}/maintenance`);
        return response.json();
    }

    async completeMaintenance(orderId) {
        const response = await fetch(`${API_BASE}/maintenance/${orderId}/complete`, {
            method: 'POST'
        });
        return response.json();
    }

    connectWebSocket() {
        this.ws = new WebSocket(WS_BASE);
        
        this.ws.onopen = () => {
            console.log('WebSocket连接成功');
        };

        this.ws.onmessage = (event) => {
            const data = JSON.parse(event.data);
            this.wsHandlers.forEach(handler => handler(data));
        };

        this.ws.onclose = () => {
            console.log('WebSocket连接关闭，5秒后重连...');
            setTimeout(() => this.connectWebSocket(), 5000);
        };

        this.ws.onerror = (error) => {
            console.error('WebSocket错误:', error);
        };
    }

    addWebSocketHandler(handler) {
        this.wsHandlers.push(handler);
    }
}

const api = new ApiClient();
