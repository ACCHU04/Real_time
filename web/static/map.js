// Live map: aircraft around BLR from /api/positions, with satellite/light/offline layers and
// a lightweight 3D-style view (altitude lift, shadow, corridor ribbons and animated trails).
// Sources: Esri World Imagery / CARTO tiles when online; bundled Natural Earth base map offline.
const PHASE = { Arriving: COLORS.arr, Departing: COLORS.dep, Overflying: "#64748B", "On ground": "#475569" };
const PLANE = "M12 1.5 L13.6 8.2 L22 12.6 L22 14.6 L13.6 12.4 L13.2 18.6 L16.2 20.8 L16.2 22.4 L12 21.2 L7.8 22.4 L7.8 20.8 L10.8 18.6 L10.4 12.4 L2 14.6 L2 12.6 L10.4 8.2 Z";
const RINGS = [5, 15, 30, 60];
let show = "all", last = null, built = false, view3d = false;
let layerName = "light", tileLayer = null, satLabels = null, offline = null;
let tileLoads = 0, tileErrors = 0, anims = [], prevPos = {};

const map = L.map("map", { zoomSnap: 0.25, zoomControl: true, attributionControl: true });
const fixed = L.layerGroup().addTo(map);     // rings, runways, approach/departure corridors
const live = L.layerGroup().addTo(map);      // trails and aircraft, redrawn on each refresh

// ---- base layers ------------------------------------------------------------
const TILES = {
  satellite: L.tileLayer(
    "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 18,
      attribution: "Imagery &copy; <a href='https://www.esri.com/'>Esri</a>, Maxar, Earthstar Geographics",
    }),
  light: L.tileLayer("https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png", {
    maxZoom: 18, subdomains: "abcd",
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors &copy; <a href="https://carto.com/attributions">CARTO</a>',
  }),
};
const SAT_LABELS = L.tileLayer(
  "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}", {
    maxZoom: 18, opacity: 0.85,
  });

for (const key of Object.keys(TILES)) {
  TILES[key].on("tileload", () => { if (layerName === key) tileLoads += 1; });
  TILES[key].on("tileerror", () => {
    if (layerName !== key) return;
    tileErrors += 1;
    if (tileErrors >= 4 && tileLoads === 0) setLayer("offline", false);
  });
}

function note(text) {
  const el = $("mapnote");
  el.hidden = false;
  el.textContent = text;
}
function clearNote() { $("mapnote").hidden = true; }

function buildOffline() {
  if (offline || !window.BLR_BASEMAP) return;
  const b = window.BLR_BASEMAP;
  map.createPane("base").style.zIndex = 250;
  offline = L.layerGroup();
  const opt = { pane: "base", interactive: false };
  L.geoJSON(b.city, { ...opt, style: { color: "#BFC7D0", weight: 1, fillColor: "#E4E8EC", fillOpacity: 1 } }).addTo(offline);
  L.geoJSON(b.lakes, { ...opt, style: { color: "#B5CDE0", weight: 1, fillColor: "#D6E4F0", fillOpacity: 1 } }).addTo(offline);
  L.geoJSON(b.rail, { ...opt, style: { color: "#A3ABB5", weight: 1.2, dashArray: "5 4" } }).addTo(offline);
  L.geoJSON(b.roads, { ...opt, style: (f) => ({ color: "#B4BCC6", weight: f.properties.type === "Major Highway" ? 2.6 : 1.6 }) }).addTo(offline);
  b.places.features.forEach((f) => {
    const [lon, lat] = f.geometry.coordinates;
    L.circleMarker([lat, lon], { ...opt, radius: 3, color: "#6B7785", weight: 1, fillColor: "#fff", fillOpacity: 1 })
      .bindTooltip(f.properties.name, { permanent: true, direction: "right", offset: [6, 0], className: "place-label" }).addTo(offline);
  });
  map.attributionControl.addAttribution("Offline base map: Natural Earth; Bengaluru city limit: DataMeet");
}

function setLayer(name, manual = true) {
  layerName = name;
  if (tileLayer) { map.removeLayer(tileLayer); tileLayer = null; }
  if (satLabels) { map.removeLayer(satLabels); satLabels = null; }
  if (offline) map.removeLayer(offline);
  tileLoads = 0;
  tileErrors = 0;

  if (name === "offline") {
    buildOffline();
    if (offline) offline.addTo(map);
    note(manual ? "Offline base map. No internet needed." : "Map tiles could not load, so an offline base map is shown.");
  } else {
    clearNote();
    tileLayer = TILES[name];
    tileLayer.addTo(map);
    if (name === "satellite") { satLabels = SAT_LABELS; satLabels.addTo(map); }
    const chosen = name;
    setTimeout(() => {
      if (layerName === chosen && tileLoads === 0) setLayer("offline", false);
    }, 7000);
  }
  updateToolbar();
  if (last) { buildFixed(last); render(last); }
}

function updateToolbar() {
  document.querySelectorAll("[data-layer]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.layer === layerName)));
  document.querySelectorAll("[data-view]").forEach((b) => b.setAttribute("aria-pressed", String(view3d)));
  $("alt-legend").hidden = !view3d;
  const badge = $("map-badge");
  badge.innerHTML = `<span class="live-dot"></span>Live ADS-B · 5 s refresh · ${view3d ? "Altitude" : "Plan"} · ${layerName}`;
}

// ---- fixed layers: range rings, runways and arrival/departure corridors ------
function km(lat0, lon0, bearingDeg, distKm) {
  const b = bearingDeg * Math.PI / 180, cos = Math.cos(lat0 * Math.PI / 180);
  return [lat0 + (distKm * Math.cos(b)) / 111.2, lon0 + (distKm * Math.sin(b)) / (111.2 * cos)];
}

function corridorLabel(point, text, kind) {
  L.marker(point, {
    icon: L.divIcon({ html: `<span class="corridor-tag ${kind}">${text}</span>`, className: "", iconSize: [78, 18], iconAnchor: [39, 9] }),
    interactive: false, keyboard: false,
  }).addTo(fixed);
}

function buildFixed(d) {
  fixed.clearLayers();
  const satellite = layerName === "satellite";
  map.getContainer().classList.toggle("satellite", satellite);
  const ap = [d.airport.lat, d.airport.lon];
  const ringColor = satellite ? "rgba(255,255,255,.95)" : "#64748B";

  RINGS.forEach((r) => {
    const opt = { radius: r * 1000, color: ringColor, weight: r === 60 ? 1.6 : 1,
                  dashArray: r === 60 ? null : "4 5", fill: false, interactive: false };
    if (satellite) L.circle(ap, { ...opt, color: "rgba(0,0,0,.45)", weight: opt.weight + 2 }).addTo(fixed);
    L.circle(ap, opt).addTo(fixed);
    L.marker(km(ap[0], ap[1], 45, r), { opacity: 0, interactive: false, keyboard: false })
      .bindTooltip(`${r} km`, { permanent: true, direction: "right", offset: [4, 0], className: "ring-label" }).addTo(fixed);
  });

  for (const rw of d.runways) {
    const ends = (d.runway_ends || {})[rw.runway];
    if (!ends) continue;
    const names = Object.keys(ends);
    if (satellite) {
      L.polyline(names.map((n) => ends[n]), { color: "rgba(0,0,0,.7)", weight: 11, lineCap: "butt", interactive: false }).addTo(fixed);
    }
    L.polyline(names.map((n) => ends[n]), { color: satellite ? "#fff" : "#262B33", weight: satellite ? 6 : 6,
                                           lineCap: "butt", interactive: false }).addTo(fixed);
    names.forEach((n, i) => {
      L.marker(ends[n], { opacity: 0, interactive: false, keyboard: false })
        .bindTooltip(n, { permanent: true, direction: i === 0 ? "left" : "right", offset: [i === 0 ? -6 : 6, 0],
                          className: "rwy-label rwy-end" }).addTo(fixed);
    });

    if (!ends[rw.active_direction]) continue;
    const thr = ends[rw.active_direction], other = ends[names.find((n) => n !== rw.active_direction)];
    const dLat = thr[0] - other[0], dLon = thr[1] - other[1], len = Math.hypot(dLat, dLon) || 1;
    const arr = rw.used_for === "ARR";
    const far = arr
      ? [thr[0] + (dLat / len) * (25 / 111.2), thr[1] + (dLon / len) / Math.cos(thr[0] * Math.PI / 180) * (25 / 111.2)]
      : [other[0] - (dLat / len) * (25 / 111.2), other[1] - (dLon / len) / Math.cos(other[0] * Math.PI / 180) * (25 / 111.2)];
    const col = arr ? COLORS.arr : COLORS.dep;
    const path = arr ? [far, thr] : [thr, other, far];
    if (satellite) L.polyline(path, { color: "rgba(0,0,0,.55)", weight: 6, opacity: 0.5, dashArray: "10 8", interactive: false }).addTo(fixed);
    L.polyline(path, { color: satellite ? "#fff" : col, weight: satellite ? 3 : 2, opacity: satellite ? 0.75 : 0.65,
                       dashArray: "10 8", interactive: false }).addTo(fixed);
    corridorLabel(far, arr ? "ARRIVALS →" : "← DEPARTURES", arr ? "arr" : "dep");
  }
}

// ---- aircraft ---------------------------------------------------------------
function planeIcon(a, faded) {
  const col = PHASE[a.phase] || PHASE.Overflying;
  const alt = Math.max(0, Number(a.alt_ft) || 0);
  const norm = Math.min(1, alt / 40000);
  const near = a.phase === "Arriving" && (a.minutes_to_land == null ? false : a.minutes_to_land <= 3);

  if (!view3d) {
    const html = `<svg width="26" height="26" viewBox="0 0 24 24" style="transform:rotate(${a.track ?? 0}deg);opacity:${faded ? 0.3 : 1}">
      <path d="${PLANE}" fill="${col}" stroke="#fff" stroke-width="1.3" stroke-linejoin="round"/></svg>`;
    return L.divIcon({ html, className: "", iconSize: [26, 26], iconAnchor: [13, 13] });
  }

  const lift = 5 + norm * 20;
  const scale = 0.72 + norm * 0.55;
  const shadow = 4 + norm * 5;
  const pulse = near && !faded
    ? `<circle class="ac-pulse" cx="20" cy="32" r="${8 + norm * 5}" fill="none" stroke="${col}" stroke-width="2"/>` : "";
  const html = `<svg class="plane3d${near ? " near" : ""}" width="42" height="42" viewBox="0 0 40 40" style="opacity:${faded ? 0.3 : 1}">
    ${pulse}
    <ellipse cx="20" cy="32" rx="${shadow}" ry="${Math.max(1.5, shadow * 0.32)}" fill="rgba(0,0,0,.22)"/>
    <line x1="20" y1="31" x2="20" y2="${32 - lift}" stroke="${col}" stroke-width="1.4" stroke-dasharray="2 2" opacity=".75"/>
    <g transform="translate(20 ${32 - lift}) rotate(${a.track ?? 0}) scale(${scale}) translate(-12 -12)">
      <path d="${PLANE}" fill="${col}" stroke="#fff" stroke-width="1.5" stroke-linejoin="round"/>
    </g></svg>`;
  return L.divIcon({ html, className: "", iconSize: [42, 42], iconAnchor: [21, 32] });
}

function cancelAnims() { anims.forEach((id) => cancelAnimationFrame(id)); anims = []; }
function animate(marker, from, to) {
  if (!from) return;
  const start = performance.now(), duration = 1100;
  function step(now) {
    const p = Math.min(1, (now - start) / duration), eased = 1 - Math.pow(1 - p, 3);
    marker.setLatLng([from[0] + (to[0] - from[0]) * eased, from[1] + (to[1] - from[1]) * eased]);
    if (p < 1) anims.push(requestAnimationFrame(step));
  }
  anims.push(requestAnimationFrame(step));
}

function render(d) {
  last = d;
  if (!built) {
    buildFixed(d);
    map.fitBounds(L.latLng(d.airport.lat, d.airport.lon).toBounds(2 * 46000), { padding: [8, 8] });
    built = true;
  }
  cancelAnims();
  live.clearLayers();
  const visible = (a) => show === "all" || a.phase === show;

  for (const a of d.aircraft) {
    const t = d.trails[a.hex];
    if (!t || t.length < 2) continue;
    const col = PHASE[a.phase] || PHASE.Overflying;
    if (view3d) {
      L.polyline(t.map(([lat, lon]) => [lat - 0.0035, lon + 0.006]),
        { color: "#536173", weight: 2, opacity: visible(a) ? 0.22 : 0.08, interactive: false }).addTo(live);
    }
    L.polyline(t, { color: col, weight: view3d ? 3 : 2, opacity: visible(a) ? 0.6 : 0.12,
                    dashArray: view3d ? "7 4" : null, interactive: false }).addTo(live);
  }

  // Labels: try a few positions beside each aircraft so they do not cover each other.
  const placed = [], W = 74, H = 30;
  const order = [...d.aircraft].sort((p, q) => (visible(q) - visible(p)) || p.dist_km - q.dist_km);
  for (const a of order) {
    const faded = !visible(a);
    const to = [a.lat, a.lon], from = prevPos[a.hex];
    const m = L.marker(view3d && from ? from : to, { icon: planeIcon(a, faded), keyboard: false,
                                                      zIndexOffset: faded ? 0 : 500, title: a.callsign || a.hex });
    const p = map.latLngToContainerPoint(to);
    const tries = [[16, -4, "right"], [16, 22, "right"], [16, -30, "right"], [-16, -4, "left"], [-16, 22, "left"], [16, 48, "right"], [16, -56, "right"]];
    let pick = tries[0];
    for (const t of tries) {
      const x0 = t[2] === "right" ? p.x + t[0] : p.x + t[0] - W, y0 = p.y + t[1] - H / 2;
      if (!placed.some(([x, y]) => Math.abs(x - x0) < W && Math.abs(y - y0) < H)) { pick = t; break; }
    }
    placed.push([pick[2] === "right" ? p.x + pick[0] : p.x + pick[0] - W, p.y + pick[1] - H / 2]);
    m.bindTooltip(`${esc(a.flight_iata || a.callsign || a.hex)}<small>${fmt(a.alt_ft)} ft</small>`,
      { permanent: true, direction: pick[2], offset: [pick[0], pick[1]], className: "ac-label", opacity: faded ? 0.35 : 1 });
    m.addTo(live);
    if (view3d && from && Math.hypot(to[0] - from[0], to[1] - from[1]) < 0.5) animate(m, from, to);
    prevPos[a.hex] = to;
  }

  const s = d.summary, w = d.weather || {};
  $("m-air").textContent = fmt(s.airborne);
  $("m-arr").textContent = fmt(s.arriving);
  $("m-dep").textContent = fmt(s.departing);
  $("m-rwy").textContent = d.runways.map((r) => r.active_direction).join(" and ");
  $("m-wind").textContent = w.wind_kt == null ? "" : `Wind from ${String(w.wind_dir ?? 0).padStart(3, "0")}° at ${w.wind_kt} kt`;

  const arr = d.aircraft.filter((a) => a.phase === "Arriving");
  const dep = d.aircraft.filter((a) => a.phase === "Departing");
  $("t-arr").innerHTML = arr.map((a) => `<tr><td class="flight">${esc(a.flight_iata || a.callsign)}</td><td>${esc(a.city || "–")}</td>
    <td class="num">${fmt(a.dist_km)} km</td><td class="num">${fmt(a.alt_ft)} ft</td><td class="num">${a.minutes_to_land == null ? "–" : a.minutes_to_land < 1 ? "under 1 min" : fmt(a.minutes_to_land) + " min"}</td></tr>`).join("")
    || `<tr><td colspan="5" class="empty">No arrivals within 60 km.</td></tr>`;
  $("t-dep").innerHTML = dep.map((a) => `<tr><td class="flight">${esc(a.flight_iata || a.callsign)}</td><td>${esc(a.city || "–")}</td>
    <td class="num">${fmt(a.dist_km)} km</td><td class="num">${fmt(a.alt_ft)} ft</td><td class="num">+${fmt(a.vrate_fpm)}</td></tr>`).join("")
    || `<tr><td colspan="5" class="empty">No departures within 60 km.</td></tr>`;
  $("sec-arr").classList.toggle("dim", show === "Departing");
  $("sec-dep").classList.toggle("dim", show === "Arriving");
}

document.querySelectorAll(".filters button").forEach((b) => b.addEventListener("click", () => {
  if (b.dataset.show) {
    show = b.dataset.show;
    document.querySelectorAll("[data-show]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
  } else if (b.dataset.layer) {
    setLayer(b.dataset.layer);
  } else if (b.dataset.view !== undefined) {
    view3d = !view3d;
    updateToolbar();
  }
  if (last) render(last);
}));
// Runway end labels only when zoomed in far enough to read them; the airport name otherwise.
function runwayLabels() { $("map").classList.toggle("zoomed-in", map.getZoom() >= 11.5); }
map.on("zoomend", () => { runwayLabels(); if (last) render(last); });
runwayLabels();

setLayer("light", false);
poll("/api/positions", 5, render);
