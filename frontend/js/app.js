let fansData = [];

let windfarmMap;
let heatmapView;
let turbineDetail;
let alertToastManager;
let maintenanceOrderList;
let alertList;

document.addEventListener('DOMContentLoaded', () => {
    initComponents();
    initNavigation();
    loadFansData();
    api.connectWebSocket();
    api.addWebSocketHandler(handleWebSocketMessage);
    
    setInterval(loadFansData, 30000);
});

function initComponents() {
    windfarmMap = new WindfarmMap('layoutCanvas', {
        onFanClick: openFanDetail
    });
    
    heatmapView = new HeatmapView('heatmapCanvas', 'heatmapLegend');
    
    turbineDetail = new TurbineDetailPanel();
    
    alertToastManager = new AlertToastManager('toastContainer');
    
    maintenanceOrderList = new MaintenanceOrderList('maintenanceList');
    
    alertList = new AlertList('alertsList', acknowledgeAlert);
}

function initNavigation() {
    const navBtns = document.querySelectorAll('.nav-btn');
    const views = document.querySelectorAll('.view-container');

    navBtns.forEach(btn => {
        btn.addEventListener('click', () => {
            const viewName = btn.dataset.view;
            
            navBtns.forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            
            views.forEach(view => view.classList.remove('active'));
            document.getElementById(`${viewName}View`).classList.add('active');
            
            if (viewName === 'maintenance') {
                loadMaintenanceOrders();
            } else if (viewName === 'alerts') {
                loadAlerts();
            }
        });
    });
}

async function loadFansData() {
    try {
        fansData = await api.getFans();
        updateStats(fansData);
        windfarmMap.setFans(fansData);
        heatmapView.setFans(fansData);
    } catch (error) {
        console.error('加载风机数据失败:', error);
    }
}

function updateStats(fans) {
    const healthy = fans.filter(f => f.health_score > 80).length;
    const warning = fans.filter(f => f.health_score >= 50 && f.health_score <= 80).length;
    const critical = fans.filter(f => f.health_score < 50).length;

    document.getElementById('totalFans').textContent = fans.length;
    document.getElementById('healthyFans').textContent = healthy;
    document.getElementById('warningFans').textContent = warning;
    document.getElementById('criticalFans').textContent = critical;
}

async function openFanDetail(fanId) {
    turbineDetail.open(fanId);

    try {
        const detail = await api.getFanDetail(fanId);
        turbineDetail.update(detail);
    } catch (error) {
        console.error('加载风机详情失败:', error);
    }
}

function handleWebSocketMessage(data) {
    if (data.type === 'alert') {
        alertToastManager.show(data.data);
        updateAlertCount();
    } else if (data.type === 'fan_update') {
        updateFanData(data.data);
    }
}

async function updateAlertCount() {
    try {
        const alerts = await api.getAlerts(true);
        document.getElementById('activeAlerts').textContent = alerts.length;
    } catch (error) {
        console.error('更新告警数量失败:', error);
    }
}

function updateFanData(data) {
    const index = fansData.findIndex(f => f.fan_id === data.fan_id);
    if (index !== -1) {
        fansData[index].health_score = data.health_score;
        fansData[index].data = data.data;
        updateStats(fansData);
        windfarmMap.updateFan(data);
        heatmapView.updateFan(data);
    }
}

async function loadMaintenanceOrders() {
    maintenanceOrderList.showLoading();

    try {
        const orders = await api.getMaintenanceOrders();
        maintenanceOrderList.render(orders);
    } catch (error) {
        console.error('加载维护工单失败:', error);
        maintenanceOrderList.showError();
    }
}

async function loadAlerts() {
    alertList.showLoading();

    try {
        const alerts = await api.getAlerts(true);
        alertList.render(alerts);
    } catch (error) {
        console.error('加载告警失败:', error);
        alertList.showError();
    }
}

async function acknowledgeAlert(alertId, btn) {
    try {
        await api.acknowledgeAlert(alertId);
        btn.outerHTML = '<span style="color: #888;">已确认</span>';
        updateAlertCount();
    } catch (error) {
        console.error('确认告警失败:', error);
    }
}
