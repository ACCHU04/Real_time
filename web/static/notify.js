// Public-board alerts: optional browser notification + generated chime, with a visible banner.
// No sound is made until the visitor presses "Enable alerts" (browser autoplay requirement).
const PublicAlerts = (() => {
  const PREFS = "blr-flight-alert-prefs";
  const ICON = { good: "✓", warn: "⚠", bad: "⛔", info: "✈" };
  let enabled = false, sound = true, audio = null;
  let baseline = null, baselineIndex = new Map(), lastFired = new Map();
  let posPrimed = false, posSeen = new Set();

  try {
    const saved = JSON.parse(localStorage.getItem(PREFS) || "{}");
    if (typeof saved.sound === "boolean") sound = saved.sound;
  } catch (e) { /* ignore unavailable storage */ }

  function save() {
    try { localStorage.setItem(PREFS, JSON.stringify({ sound })); } catch (e) { /* ignore */ }
  }

  function syncButtons() {
    document.querySelectorAll("[data-alert]").forEach((b) => {
      const on = b.dataset.alert === "enable" ? enabled : sound;
      b.setAttribute("aria-pressed", String(on));
      b.textContent = b.dataset.alert === "enable" ? (enabled ? "Alerts on" : "Enable alerts") : (sound ? "Sound on" : "Sound off");
    });
  }

  function armAudio() {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return;
    if (!audio) audio = new Ctx();
    if (audio.state === "suspended") audio.resume();
  }

  function chime(severity) {
    if (!sound || !audio || audio.state !== "running") return;
    const now = audio.currentTime;
    const notes = severity === "bad" ? [392, 294] : severity === "warn" ? [659, 523] : [880, 1175];
    notes.forEach((freq, i) => {
      const osc = audio.createOscillator(), gain = audio.createGain();
      osc.type = "sine";
      osc.frequency.value = freq;
      const at = now + i * 0.17;
      gain.gain.setValueAtTime(0.0001, at);
      gain.gain.exponentialRampToValueAtTime(0.13, at + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, at + 0.34);
      osc.connect(gain).connect(audio.destination);
      osc.start(at);
      osc.stop(at + 0.36);
    });
  }

  function toast(title, body, severity) {
    const host = $("alert-host");
    if (!host) return;
    const el = document.createElement("div");
    el.className = `toast ${severity || "info"}`;
    const icon = document.createElement("span");
    icon.className = "toast-icon";
    icon.textContent = ICON[severity] || ICON.info;
    const text = document.createElement("div");
    const h = document.createElement("div");
    h.className = "toast-title";
    h.textContent = title;
    const p = document.createElement("div");
    p.className = "toast-body";
    p.textContent = body;
    text.append(h, p);
    const close = document.createElement("button");
    close.className = "toast-close";
    close.type = "button";
    close.setAttribute("aria-label", "Dismiss alert");
    close.textContent = "×";
    close.addEventListener("click", () => el.remove());
    el.append(icon, text, close);
    host.prepend(el);
    setTimeout(() => el.remove(), 9000);
  }

  function fresh(key, seconds = 60) {
    const now = Date.now();
    if (now - (lastFired.get(key) || 0) < seconds * 1000) return false;
    lastFired.set(key, now);
    return true;
  }

  function announce(title, body, severity, key) {
    if (!enabled || !fresh(key)) return;
    toast(title, body, severity);
    chime(severity);
    if ("Notification" in window && Notification.permission === "granted") {
      try { new Notification(title, { body, tag: key }); } catch (e) { /* toast is enough */ }
    }
  }

  function keyOf(f) {
    return `${f.flight || f.flight_iata || "?"}|${f.movement || f.direction || ""}|${f.sched_time || ""}`;
  }

  function indexFlights(d) {
    const m = new Map();
    for (const f of [...(d.arrivals || []), ...(d.departures || [])]) m.set(keyOf(f), f);
    return m;
  }

  function observe(d) {
    const current = indexFlights(d);
    if (baseline) {
      for (const [key, f] of current) {
        const before = baselineIndex.get(key);
        if (!before) continue;
        const flight = f.flight || "A flight";
        if (f.status === "Cancelled" && before.status !== "Cancelled") {
          announce(`${flight} cancelled`, `${f.city || f.direction || "Flight"} · scheduled ${f.sched_time || "–"}`, "bad", `cancel:${key}`);
        } else if ((f.status === "Delayed" && before.status !== "Delayed") || (before.delay_min < 15 && f.delay_min >= 15)) {
          announce(`${flight} delayed`, `${f.city || f.direction || "Flight"} · now expected ${f.expected || "–"}`, "warn", `delay:${key}`);
        } else if (["Landed", "Arrived", "Departed"].includes(f.status) && !["Landed", "Arrived", "Departed"].includes(before.status)) {
          announce(`${flight} ${f.status.toLowerCase()}`, `${f.city || f.direction || "Flight"} · ${f.sched_time || "–"}`, "good", `done:${key}:${f.status}`);
        } else if (f.status !== "Cancelled" && ((f.gate && f.gate !== before.gate) || (f.terminal && f.terminal !== before.terminal))) {
          const where = [f.terminal, f.gate].filter(Boolean).join(" / ");
          announce(`${flight} gate or terminal change`, `Now at ${where || "a new gate"}`, "info", `gate:${key}:${where}`);
        }
      }
      const oldAdv = baseline.weather && baseline.weather.advisory;
      const newAdv = d.weather && d.weather.advisory;
      if (newAdv && newAdv !== oldAdv && !newAdv.startsWith("No weather")) {
        announce("Weather advisory", newAdv, "warn", `weather:${newAdv}`);
      }
    }
    baseline = d;
    baselineIndex = current;
  }

  async function checkPositions() {
    if (!enabled) return;
    try {
      const res = await fetch("/api/positions", { cache: "no-store" });
      if (!res.ok) return;
      const d = await res.json();
      const now = new Set();
      for (const a of d.aircraft || []) {
        const id = a.hex || a.callsign || a.flight_iata;
        if (!id) continue;
        now.add(id);
        if (!posPrimed) continue;
        if (a.phase === "Arriving" && a.minutes_to_land != null && a.minutes_to_land <= 2 && !posSeen.has(id)) {
          const flight = a.flight_iata || a.callsign || id;
          announce(`${flight} on final approach`, `${fmt(a.dist_km)} km out · about ${a.minutes_to_land} min to landing`, "info", `final:${id}`);
        }
      }
      posSeen = now;
      posPrimed = true;
    } catch (e) { /* the map page will show a connection error */ }
  }

  document.querySelectorAll("[data-alert]").forEach((b) => b.addEventListener("click", async () => {
    if (b.dataset.alert === "enable") {
      enabled = !enabled;
      if (enabled) {
        armAudio();
        if ("Notification" in window && Notification.permission === "default") {
          try { await Notification.requestPermission(); } catch (e) { /* in-page banners still work */ }
        }
        baseline = null;
        posPrimed = false;
        posSeen = new Set();
        checkPositions();
        toast("Alerts enabled", "You will be notified about cancellations, delays, gate changes and aircraft on final approach.", "good");
      }
    } else {
      sound = !sound;
      if (sound) armAudio();
      save();
    }
    syncButtons();
  }));

  setInterval(checkPositions, 15000);
  syncButtons();
  return { observe, toast };
})();
