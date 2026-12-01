// Shared helpers for the three pages.
const COLORS = { arr: "#2563EB", dep: "#EA7C2B", good: "#10B981", bad: "#E5484D", warn: "#F59E0B", flink: "#0D9488",
                 muted: "#5D6B85", grid: "#E3E9F2", ink: "#101A33", neutral: "#94A3B8", sched: "#94A3B8" };

if (window.Chart) {
  Chart.defaults.color = COLORS.muted;
  Chart.defaults.borderColor = COLORS.grid;
  Chart.defaults.font.family = '"Barlow", "Segoe UI", system-ui, sans-serif';
  Chart.defaults.font.size = 13;
  Chart.defaults.plugins.legend.labels.boxWidth = 10;
  Chart.defaults.plugins.legend.labels.boxHeight = 10;
  Chart.defaults.plugins.legend.labels.usePointStyle = true;
  Chart.defaults.plugins.legend.labels.pointStyle = "circle";
  Chart.defaults.plugins.legend.labels.padding = 16;
  Chart.defaults.plugins.tooltip.backgroundColor = "rgba(16,26,51,.92)";
  Chart.defaults.plugins.tooltip.titleColor = "#FFFFFF";
  Chart.defaults.plugins.tooltip.bodyColor = "#DCE7FF";
  Chart.defaults.plugins.tooltip.padding = 10;
  Chart.defaults.plugins.tooltip.cornerRadius = 10;
  Chart.defaults.animation = false;
}

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const fmt = (v, d = 0) => (v === null || v === undefined ? "–" : Number(v).toLocaleString("en-IN", { maximumFractionDigits: d, minimumFractionDigits: d }));
const hhmm = (iso) => (iso ? iso.slice(11, 16) : "");

// Chart gradients, so the pages read as one designed system rather than separate widgets.
function alpha(hex, amount) {
  if (!/^#/.test(hex)) return hex;
  let h = hex.slice(1);
  if (h.length === 3) h = h.split("").map((c) => c + c).join("");
  const n = parseInt(h, 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${amount})`;
}
function chartArea(ctx) {
  const chart = ctx.chart || {};
  return chart.chartArea || { left: 0, right: chart.width || 320, top: 0, bottom: chart.height || 180 };
}
function canvasContext(ctx) {
  return (ctx.chart && ctx.chart.ctx) || ctx;
}
function fillGradient(ctx, color, top = .18, bottom = .01) {
  const a = chartArea(ctx);
  const g = canvasContext(ctx).createLinearGradient(0, a.top, 0, a.bottom);
  g.addColorStop(0, alpha(color, top));
  g.addColorStop(1, alpha(color, bottom));
  return g;
}
function barGradient(ctx, color) {
  const a = chartArea(ctx);
  const g = canvasContext(ctx).createLinearGradient(0, a.top, 0, a.bottom);
  g.addColorStop(0, color);
  g.addColorStop(1, alpha(color, .55));
  return g;
}

// Flight status as coloured text with a small dot, like an airport board.
function statusText(status) {
  const cls = { Cancelled: "bad", Diverted: "bad", Delayed: "warn", Boarding: "info", "Gate Closed": "info",
                Approaching: "info", Taxiing: "info", Landed: "good", Arrived: "good", Departed: "good" }[status] || "";
  return `<span class="status ${cls}">${esc(status)}</span>`;
}

// Fetch a JSON endpoint now and every `seconds`; call render(data) each time.
function poll(url, seconds, render) {
  const el = $("updated");
  async function tick() {
    try {
      const res = await fetch(url, { cache: "no-store" });
      if (!res.ok) throw new Error(res.status);
      const data = await res.json();
      render(data);
      el.classList.remove("stale");
      el.textContent = `Updated ${new Date(data.generated_at).toLocaleTimeString("en-IN", { hour12: false })}, refreshes every ${seconds} s`;
    } catch (e) {
      el.classList.add("stale");
      el.textContent = "No data: check that web.web_dashboard can reach PostgreSQL";
    }
  }
  tick();
  setInterval(tick, seconds * 1000);
}

// Create a chart once, then only replace its data on later refreshes.
const charts = {};
function drawChart(id, config) {
  if (charts[id]) {
    charts[id].data = config.data;
    charts[id].update();
  } else {
    charts[id] = new Chart($(id), config);
  }
}
