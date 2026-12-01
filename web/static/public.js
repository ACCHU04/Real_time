// Flights and weather (public board): refreshes every 30 seconds.
function boardRows(rows, departures) {
  if (!rows.length) return `<tr><td colspan="7" class="empty">No flights in this window.</td></tr>`;
  return rows.map((r) => {
    const late = r.status !== "Cancelled" && r.delay_min >= 15;
    const where = departures ? `${esc(r.terminal)}${r.gate ? " / " + esc(r.gate) : ""}` : esc(r.terminal);
    return `<tr>
      <td class="time">${esc(r.sched_time)}</td><td class="flight">${esc(r.flight)}</td><td>${esc(r.city)}</td>
      <td>${esc(r.airline)}</td><td class="${late ? "late" : "ontime"}">${r.status === "Cancelled" ? "–" : esc(r.expected)}</td>
      <td>${statusText(r.status)}</td><td>${where}</td></tr>`;
  }).join("");
}

poll("/api/public", 30, (d) => {
  if (window.PublicAlerts) PublicAlerts.observe(d);
  const s = d.summary, w = d.weather, a = d.airspace || {};
  $("k-arr").textContent = fmt(s.arrivals_next_60);
  $("k-dep").textContent = fmt(s.departures_next_60);
  $("k-otp").textContent = s.on_time_pct_24h == null ? "–" : fmt(s.on_time_pct_24h, 1) + " %";
  $("k-delayed").textContent = fmt(s.delayed_now);
  $("k-cancel").textContent = fmt(s.cancelled);

  $("arrivals").innerHTML = boardRows(d.arrivals, false);
  $("departures").innerHTML = boardRows(d.departures, true);

  $("wx-temp").textContent = w.temp_c == null ? "–" : fmt(w.temp_c) + " °C";
  $("wx-cond").textContent = w.condition || "";
  $("wx-time").textContent = w.observed ? "Observed at " + w.observed : "";
  $("wx-feels").textContent = w.feels_c == null ? "–" : fmt(w.feels_c) + " °C";
  $("wx-rh").textContent = w.rh_pct == null ? "–" : fmt(w.rh_pct) + " %";
  $("wx-wind").textContent = w.wind_kmh == null ? "–" : fmt(w.wind_kmh) + " km/h " + (w.wind_dir || "");
  $("wx-vis").textContent = w.vis_km == null ? "–" : fmt(w.vis_km, 1) + " km";
  const adv = $("wx-adv");
  adv.textContent = w.advisory || "–";
  adv.className = "advisory" + (w.advisory && w.advisory.startsWith("No weather") ? "" : " alert");

  $("air-total").textContent = fmt(a.airborne);
  $("air-arr").textContent = `${fmt(a.arriving)} approaching to land`;
  $("air-dep").textContent = `${fmt(a.departing)} climbing out after take-off`;

  const statusColor = { Scheduled: COLORS.sched, "En Route": "#60A5FA", Approaching: COLORS.arr, Delayed: COLORS.warn,
                         Boarding: "#7C3AED", "Gate Closed": "#A78BFA", Cancelled: COLORS.bad, Taxiing: "#0891B2", Landed: COLORS.good };
  drawChart("c-status", {
    type: "bar",
    data: { labels: d.status.map((r) => r.status),
            datasets: [{ data: d.status.map((r) => r.flights),
                         backgroundColor: (ctx) => barGradient(ctx, statusColor[(d.status[ctx.dataIndex] || {}).status] || COLORS.neutral),
                         borderRadius: 8, barThickness: 16 }] },
    options: { indexAxis: "y", maintainAspectRatio: false, plugins: { legend: { display: false } },
               scales: { x: { beginAtZero: true, ticks: { precision: 0 } }, y: { grid: { display: false } } } },
  });
});
