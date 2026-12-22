/* Chart.js initialization and live update helpers */

const chartInstances = {
    status: null,
    trends: null,
    categories: null,
    performance: null,
};

Chart.defaults.color = "#94a3b8";
Chart.defaults.borderColor = "#1f2937";

function renderDashboardCharts(analytics) {
    if (!analytics) return;

    const statusDist = analytics.status_distribution || {};
    const trends = analytics.trends_over_time || { labels: [], success: [], failure: [] };
    const categories = analytics.failure_categories || {};
    const perf = analytics.performance_trends || { labels: [], durations: [] };

    // 1. Success vs Failure Doughnut
    const statusCtx = document.getElementById("statusChart");
    if (statusCtx) {
        const data = [statusDist.success || 0, statusDist.failure || 0, statusDist.other || 0];
        if (!chartInstances.status) {
            chartInstances.status = new Chart(statusCtx, {
                type: "doughnut",
                data: {
                    labels: ["Success", "Failure", "Other"],
                    datasets: [{
                        data,
                        backgroundColor: ["#10b981", "#ef4444", "#f59e0b"],
                        borderWidth: 0,
                    }],
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: { legend: { position: "bottom" } },
                    cutout: "65%",
                },
            });
        } else {
            chartInstances.status.data.datasets[0].data = data;
            chartInstances.status.update("none");
        }
    }

    // 2. Pipeline Trends Over Time
    const trendsCtx = document.getElementById("trendsChart");
    if (trendsCtx) {
        if (!chartInstances.trends) {
            chartInstances.trends = new Chart(trendsCtx, {
                type: "bar",
                data: {
                    labels: trends.labels,
                    datasets: [
                        {
                            label: "Success",
                            data: trends.success,
                            backgroundColor: "rgba(16, 185, 129, 0.8)",
                            borderRadius: 4,
                        },
                        {
                            label: "Failure",
                            data: trends.failure,
                            backgroundColor: "rgba(239, 68, 68, 0.85)",
                            borderRadius: 4,
                        },
                    ],
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    scales: {
                        y: { beginAtZero: true, ticks: { precision: 0 } },
                    },
                    plugins: { legend: { position: "bottom" } },
                },
            });
        } else {
            chartInstances.trends.data.labels = trends.labels;
            chartInstances.trends.data.datasets[0].data = trends.success;
            chartInstances.trends.data.datasets[1].data = trends.failure;
            chartInstances.trends.update("none");
        }
    }

    // 3. Failure Categories
    const catCtx = document.getElementById("categoriesChart");
    if (catCtx) {
        const catLabels = Object.keys(categories);
        const catValues = Object.values(categories);
        if (!chartInstances.categories) {
            chartInstances.categories = new Chart(catCtx, {
                type: "bar",
                data: {
                    labels: catLabels.length ? catLabels : ["No Failures"],
                    datasets: [{
                        label: "Occurrences",
                        data: catValues.length ? catValues : [0],
                        backgroundColor: "#38bdf8",
                        borderRadius: 5,
                    }],
                },
                options: {
                    indexAxis: "y",
                    responsive: true,
                    maintainAspectRatio: false,
                    scales: { x: { beginAtZero: true, ticks: { precision: 0 } } },
                    plugins: { legend: { display: false } },
                },
            });
        } else {
            chartInstances.categories.data.labels = catLabels.length ? catLabels : ["No Failures"];
            chartInstances.categories.data.datasets[0].data = catValues.length ? catValues : [0];
            chartInstances.categories.update("none");
        }
    }

    // 4. Build Performance Trends
    const perfCtx = document.getElementById("performanceChart");
    if (perfCtx) {
        if (!chartInstances.performance) {
            chartInstances.performance = new Chart(perfCtx, {
                type: "line",
                data: {
                    labels: perf.labels,
                    datasets: [{
                        label: "Duration (seconds)",
                        data: perf.durations,
                        borderColor: "#38bdf8",
                        backgroundColor: "rgba(56, 189, 248, 0.15)",
                        fill: true,
                        tension: 0.3,
                        pointRadius: 4,
                    }],
                },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    scales: { y: { beginAtZero: true } },
                    plugins: { legend: { position: "bottom" } },
                },
            });
        } else {
            chartInstances.performance.data.labels = perf.labels;
            chartInstances.performance.data.datasets[0].data = perf.durations;
            chartInstances.performance.update("none");
        }
    }
}
