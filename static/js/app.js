/**
 * Email OSINT Dashboard — App JS
 * Alpine.js components and Chart.js initialisation.
 */

// ─── Risk Score Gauge (ApexCharts) ──────────────────────────────────────────
function initRiskGauge(score, color) {
  const colorMap = {
    emerald: '#10b981',
    amber:   '#f59e0b',
    orange:  '#f97316',
    red:     '#ef4444',
  };
  const hex = colorMap[color] || '#6366f1';

  if (typeof ApexCharts === 'undefined') return;

  const options = {
    series: [score],
    chart: {
      type: 'radialBar',
      height: 220,
      background: 'transparent',
      sparkline: { enabled: true },
    },
    plotOptions: {
      radialBar: {
        startAngle: -140,
        endAngle: 140,
        hollow: { size: '55%' },
        track: {
          background: 'rgba(255,255,255,0.05)',
          strokeWidth: '100%',
        },
        dataLabels: {
          name: { show: false },
          value: {
            fontSize: '2.5rem',
            fontWeight: 800,
            color: hex,
            fontFamily: 'Inter, sans-serif',
            offsetY: 10,
            formatter: (v) => Math.round(v),
          },
        },
      },
    },
    fill: {
      type: 'gradient',
      gradient: {
        shade: 'dark',
        type: 'horizontal',
        gradientToColors: [hex],
        stops: [0, 100],
      },
    },
    colors: [hex],
    stroke: { lineCap: 'round' },
    theme: { mode: 'dark' },
  };

  const el = document.querySelector('#risk-gauge');
  if (el) {
    const chart = new ApexCharts(el, options);
    chart.render();
  }
}

// ─── Breach Category Chart (Chart.js) ───────────────────────────────────────
function initBreachChart(breachCount, accountCount, hasDomain, hasGravatar) {
  const el = document.getElementById('exposure-chart');
  if (!el || typeof Chart === 'undefined') return;

  Chart.defaults.color = '#94a3b8';

  new Chart(el, {
    type: 'doughnut',
    data: {
      labels: ['Breaches', 'Accounts', 'Domain Intel', 'Public Profile'],
      datasets: [{
        data: [
          breachCount,
          accountCount,
          hasDomain ? 1 : 0,
          hasGravatar ? 1 : 0,
        ],
        backgroundColor: [
          'rgba(239,68,68,0.7)',
          'rgba(99,102,241,0.7)',
          'rgba(6,182,212,0.7)',
          'rgba(16,185,129,0.7)',
        ],
        borderColor: [
          '#ef4444', '#6366f1', '#06b6d4', '#10b981'
        ],
        borderWidth: 1.5,
        hoverOffset: 8,
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      cutout: '68%',
      plugins: {
        legend: {
          position: 'bottom',
          labels: {
            padding: 16,
            usePointStyle: true,
            pointStyleWidth: 10,
            font: { family: 'Inter', size: 12 },
          },
        },
        tooltip: {
          callbacks: {
            label: (ctx) => ` ${ctx.label}: ${ctx.parsed}`,
          },
        },
      },
    },
  });
}

// ─── Account category bar chart ─────────────────────────────────────────────
function initAccountsChart(categories) {
  const el = document.getElementById('accounts-chart');
  if (!el || typeof Chart === 'undefined' || !categories) return;

  const labels = Object.keys(categories);
  const values = Object.values(categories);
  if (!labels.length) return;

  new Chart(el, {
    type: 'bar',
    data: {
      labels,
      datasets: [{
        label: 'Accounts',
        data: values,
        backgroundColor: 'rgba(99,102,241,0.6)',
        borderColor: '#6366f1',
        borderWidth: 1,
        borderRadius: 6,
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: {
          grid: { color: 'rgba(255,255,255,0.04)' },
          ticks: { color: '#94a3b8', font: { size: 11 } },
        },
        y: {
          grid: { color: 'rgba(255,255,255,0.04)' },
          ticks: { color: '#94a3b8', stepSize: 1 },
          beginAtZero: true,
        },
      },
    },
  });
}

// ─── Copy to clipboard ──────────────────────────────────────────────────────
function copyToClipboard(text) {
  navigator.clipboard.writeText(text).then(() => {
    const toast = document.getElementById('copy-toast');
    if (toast) {
      toast.classList.remove('opacity-0');
      toast.classList.add('opacity-100');
      setTimeout(() => {
        toast.classList.remove('opacity-100');
        toast.classList.add('opacity-0');
      }, 2000);
    }
  });
}

// ─── HTMX events ────────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  initConnectionsPanel(document.querySelector('[data-connections-panel]'));
});

document.addEventListener('htmx:afterSwap', (e) => {
  // Re-run chart init after HTMX swap if needed
  const gaugeEl = e.detail.target?.querySelector?.('#risk-gauge');
  if (gaugeEl && window.__riskData) {
    initRiskGauge(window.__riskData.score, window.__riskData.color);
  }
});

// ─── Grouped connections (dashboard) ────────────────────────────────────────
const CONNECTIONS_DISPLAY_LIMIT = 12;

function initConnectionsPanel(root) {
  if (!root) return;

  const input = root.querySelector('[data-connections-search]');
  const chips = root.querySelectorAll('.connection-chip');
  const expanded = { breaches: false, accounts: false, domain: false };

  const updateGroupCounts = () => {
    root.querySelectorAll('[data-connections-count]').forEach((el) => {
      const group = el.dataset.connectionsCount;
      const visible = root.querySelectorAll(
        `.connection-chip[data-connection-group="${group}"]:not(.connection-chip-hidden)`
      ).length;
      el.textContent = String(visible);
    });
  };

  const applyFilter = () => {
    const q = (input?.value || '').trim().toLowerCase();
    chips.forEach((chip) => {
      const label = (chip.dataset.connectionLabel || chip.textContent || '').trim();
      const group = chip.dataset.connectionGroup;
      const index = Number(chip.dataset.connectionIndex);
      let show = true;
      if (q && !label.toLowerCase().includes(q)) show = false;
      else if (!q && !expanded[group] && index >= CONNECTIONS_DISPLAY_LIMIT) show = false;
      chip.classList.toggle('connection-chip-hidden', !show);
    });
    root.querySelectorAll('[data-connections-empty]').forEach((el) => {
      const group = el.dataset.connectionsEmpty;
      const visible = root.querySelectorAll(
        `.connection-chip[data-connection-group="${group}"]:not(.connection-chip-hidden)`
      ).length;
      el.hidden = !(q && visible === 0);
    });
    root.querySelectorAll('[data-connections-show-all]').forEach((btn) => {
      const group = btn.dataset.connectionsShowAll;
      const total = root.querySelectorAll(`.connection-chip[data-connection-group="${group}"]`).length;
      btn.hidden = !!(q || expanded[group] || total <= CONNECTIONS_DISPLAY_LIMIT);
    });
    updateGroupCounts();
  };

  input?.addEventListener('input', applyFilter);
  root.querySelectorAll('[data-connections-show-all]').forEach((btn) => {
    btn.addEventListener('click', () => {
      expanded[btn.dataset.connectionsShowAll] = true;
      applyFilter();
    });
  });

  applyFilter();
}
