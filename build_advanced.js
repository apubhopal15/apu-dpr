import fs from 'fs';

let html = fs.readFileSync('c:/Users/madan/.gemini/antigravity/scratch/apu-dpr-server/productivity.html', 'utf-8');

// 1. Change Title and Header
html = html.replace('<h1>Master Execution Plan (MEP)</h1>', '<h1>Advanced Resource Analytics</h1>');
html = html.replace('Comprehensive daily target calculation', 'High-level Manpower Loading Histogram and Cumulative S-Curve for Directors.');

// 2. Change Nav Links
html = html.replace(
    '<a href="/advanced_planning.html" class="nav-link" style="color: var(--accent); font-weight: 600;">✨ Advanced Analytics</a>',
    '<a href="/productivity.html" class="nav-link" style="color: var(--green); font-weight: 600;">📋 Daily Planner</a>'
);

// 3. Add CSS
html = html.replace(
    '.table-wrap { background: var(--surface);',
    '.chart-container { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 20px; margin-bottom: 24px; display: none; }\n        .chart-wrapper { position: relative; height: 320px; width: 100%; }\n        .table-wrap { background: var(--surface);'
);

// 4. Add Chart HTML
html = html.replace(
    '<div class="table-wrap">',
    `<div class="chart-container" id="mainChartContainer">
            <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 15px;">
                <div>
                    <h3 style="font-size: 15px; font-weight: 600; color: #fff;">Manpower Loading Histogram & Cumulative S-Curve</h3>
                    <p style="font-size: 11px; color: var(--muted); margin-top: 4px;">Dynamic resource levelling generated from Master MEP Productivity Norms</p>
                </div>
                <div class="badge status-received">Analytics Engine Active</div>
            </div>
            <div class="chart-wrapper">
                <canvas id="manpowerChart"></canvas>
            </div>
        </div>

        <div class="table-wrap">`
);

// 5. Add renderChart call and function
const chartFunction = `
            renderChart();
        }

        let manpowerChart = null;
        function renderChart() {
            const chartContainer = document.getElementById('mainChartContainer');
            if (processedItems.length === 0) {
                chartContainer.style.display = 'none';
                return;
            }

            const filterSec = document.getElementById('sectionFilter').value;
            const filterStat = document.getElementById('statusFilter').value;
            
            const validItems = processedItems.filter(item => {
                if (filterSec !== 'ALL' && item.section.toUpperCase() !== filterSec) return false;
                if (filterStat !== 'ALL' && item.matStatus !== filterStat) return false;
                return true;
            });

            if (validItems.length === 0) {
                chartContainer.style.display = 'none';
                return;
            }
            
            chartContainer.style.display = 'block';

            let minDate = new Date('2099-01-01');
            let maxDate = new Date('2000-01-01');

            validItems.forEach(item => {
                const startMatDate = new Date(item.matDate);
                const today = new Date();
                today.setHours(0,0,0,0);
                const effectiveStart = startMatDate > today ? startMatDate : today; 
                const end = new Date(item.endDate);
                
                if (effectiveStart < minDate) minDate = new Date(effectiveStart);
                if (end > maxDate) maxDate = new Date(end);
            });

            const dates = [];
            const labourPerDay = [];
            const cumulativeMandays = [];
            
            let currentDate = new Date(minDate);
            let cumSum = 0;
            const MAX_DAYS = 1000; 
            let dayCount = 0;

            while (currentDate <= maxDate && dayCount < MAX_DAYS) {
                const dateStr = currentDate.toISOString().split('T')[0];
                dates.push(dateStr);
                
                let dayLabour = 0;
                validItems.forEach(item => {
                    const startMatDate = new Date(item.matDate);
                    const today = new Date();
                    today.setHours(0,0,0,0);
                    const effectiveStart = startMatDate > today ? startMatDate : today; 
                    const end = new Date(item.endDate);
                    
                    if (currentDate >= effectiveStart && currentDate <= end) {
                        dayLabour += item.calcLabour;
                    }
                });
                
                labourPerDay.push(dayLabour);
                cumSum += dayLabour;
                cumulativeMandays.push(cumSum);
                
                currentDate.setDate(currentDate.getDate() + 1);
                dayCount++;
            }

            const ctx = document.getElementById('manpowerChart').getContext('2d');
            if (manpowerChart) manpowerChart.destroy();
            
            Chart.defaults.color = '#9ca3af';
            Chart.defaults.font.family = "'Inter', sans-serif";
            
            manpowerChart = new Chart(ctx, {
                type: 'bar',
                data: {
                    labels: dates,
                    datasets: [
                        { label: 'Daily Labour Required', data: labourPerDay, backgroundColor: 'rgba(37, 99, 235, 0.7)', borderColor: '#2563eb', borderWidth: 1, borderRadius: 4, yAxisID: 'y', order: 2 },
                        { label: 'Cumulative Mandays (S-Curve)', data: cumulativeMandays, type: 'line', borderColor: '#10b981', backgroundColor: 'rgba(16, 185, 129, 0.1)', borderWidth: 3, pointRadius: 0, pointHoverRadius: 6, tension: 0.4, fill: true, yAxisID: 'y1', order: 1 }
                    ]
                },
                options: {
                    responsive: true, maintainAspectRatio: false, interaction: { mode: 'index', intersect: false },
                    plugins: { legend: { position: 'top', labels: { usePointStyle: true, boxWidth: 8, font: {size: 12} } }, tooltip: { backgroundColor: 'rgba(17, 17, 17, 0.95)', titleFont: { family: "'JetBrains Mono', monospace", size: 13 }, bodyFont: { family: "'JetBrains Mono', monospace", size: 12 }, borderColor: '#333', borderWidth: 1, padding: 12 } },
                    scales: {
                        x: { grid: { color: 'rgba(255,255,255,0.05)', drawBorder: false }, ticks: { maxTicksLimit: 15, maxRotation: 45, minRotation: 45 } },
                        y: { type: 'linear', display: true, position: 'left', grid: { color: 'rgba(255,255,255,0.05)', drawBorder: false }, title: { display: true, text: 'No. of Workers / Day', font: {size: 11, weight: '600'} }, beginAtZero: true },
                        y1: { type: 'linear', display: true, position: 'right', grid: { drawOnChartArea: false }, title: { display: true, text: 'Cumulative Mandays', font: {size: 11, weight: '600'} }, beginAtZero: true }
                    }
                }
            });
        }

        function updateItemData(index, type, val) {`;

html = html.replace('function updateItemData(index, type, val) {', chartFunction);

fs.writeFileSync('c:/Users/madan/.gemini/antigravity/scratch/apu-dpr-server/advanced_planning.html', html);
console.log("advanced_planning.html generated successfully.");
