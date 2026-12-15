// Activities page: per-type tiles, weekly mix chart, activity list and the detail dialog.
function renderActivities() {
  const cut = cutoffDate();
  const A = (DATA.activities || []).filter(a => a.date >= cut);
  const keys = [...Object.keys(TYPES), ...new Set(A.map(a => a.type))].filter((k, i, all) => all.indexOf(k) === i && A.some(a => a.type === k));

  // per-type tiles
  $("#act-tiles").innerHTML = keys.map(k => {
    const xs = A.filter(a => a.type === k), min = xs.reduce((t, a) => t + a.min, 0);
    const km = xs.reduce((t, a) => t + (a.km || 0), 0), est = xs.reduce((t, a) => t + (a.km ? 0 : a.km_est || 0), 0);
    const dist = km >= 0.5 ? ` · ${km.toFixed(k === "swim" ? 1 : 0)} km` : est >= 0.5 ? ` · <span title="Estimated: no GPS for these sessions">≈${est.toFixed(0)} km</span>` : "";
    return `<div class="card act-tile${HIGHLIGHT === k ? " selected" : ""}${HIGHLIGHT && HIGHLIGHT !== k ? " faded" : ""}" data-type="${k}" role="button" tabindex="0" aria-pressed="${HIGHLIGHT === k}" title="Highlight in the weekly chart" style="--c:var(${T(k).color})">${icon(k)}<div><div class="label">${T(k).label}</div><div class="value">${xs.length}<span class="unit"> sessions</span></div>
      <div class="delta">${fmtDur(min)}${dist}</div></div></div>`;
  }).join("") || '<p class="empty">No activities in this range</p>';

  // weekly hours by type (stacked), only shown types
  const weekOf = ds => { const d = new Date(ds + "T00:00"); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return ymd(d); };
  const weeks = [];
  const todayS = ymd(new Date());
  for (let w = weekOf(cut); w <= todayS; w = addDays(w, 7)) weeks.push(w);
  const mixKeys = Object.keys(TYPES).filter(k => SHOWN.has(k) && keys.includes(k));
  const hours = Object.fromEntries(mixKeys.map(k => [k, weeks.map(w => +(A.filter(a => a.type === k && weekOf(a.date) === w).reduce((t, a) => t + a.min, 0) / 60).toFixed(2))]));
  chart($("#c-mix"), {
    x: weeks, yFmt: v => v + "h",
    series: mixKeys.map(k => ({ name: T(k).label, values: hours[k], color: T(k).color, kind: "stack", dim: HIGHLIGHT && HIGHLIGHT !== k })),
    tip: i => `<b>Week of ${fmtDate(weeks[i])}</b><br>` + (mixKeys.filter(k => hours[k][i]).map(k => `${T(k).label}: ${fmtDur(hours[k][i] * 60)}`).join("<br>") || "No activities"),
    table: { cols: ["Week", ...mixKeys.map(k => T(k).label + " (h)")], rows: weeks.map((w, i) => [w, ...mixKeys.map(k => hours[k][i] || null)]) },
  });

  // filter chips
  $("#chips").innerHTML = keys.map(k => `<button data-type="${k}" style="--c:var(${T(k).color})" aria-pressed="${SHOWN.has(k)}"><i></i>${T(k).label}</button>`).join("");
  $("#chips").querySelectorAll("button").forEach(b => b.onclick = () => { SHOWN.has(b.dataset.type) ? SHOWN.delete(b.dataset.type) : SHOWN.add(b.dataset.type); renderActivities(); });

  document.querySelectorAll("#act-tiles .act-tile").forEach(t => {
    const toggle = () => {
      HIGHLIGHT = HIGHLIGHT === t.dataset.type ? null : t.dataset.type;
      if (HIGHLIGHT) SHOWN.add(HIGHLIGHT);           // make sure the highlighted type is in the chart
      renderActivities();
    };
    t.onclick = toggle;
    t.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggle(); } };
  });
  renderActivityList();
}
let HIGHLIGHT = null;   // activity type highlighted in the weekly chart (click a sport card)

// Recent activities: the current month first; "+" loads one more month back each click.
// Independent of the time-range buttons (it covers the full history), filtered by the type chips.
let MONTHS_SHOWN = 1;
const monthKey = ds => ds.slice(0, 7);
const monthLabel = key => new Date(key + "-01T00:00").toLocaleDateString(undefined, { month: "long", year: "numeric" });
function monthsBack(n) { const d = new Date(); d.setDate(1); d.setMonth(d.getMonth() - n); return ymd(d).slice(0, 7); }

function renderActivityList() {
  const all = (DATA.activities || []).filter(a => SHOWN.has(a.type));
  const oldest = monthsBack(MONTHS_SHOWN - 1);
  const list = all.filter(a => monthKey(a.date) >= oldest).reverse();
  const older = all.some(a => monthKey(a.date) < oldest);
  const pace = a => !a.km ? "–" : a.type === "swim" ? `${fmtPace(a.min * 60 / (a.km * 10))}/100m` : (a.type === "run" || a.type === "trail" || a.type === "walk") ? `${fmtPace(a.min * 60 / a.km)}/km` : "–";
  const months = [];
  for (let i = 0; i < MONTHS_SHOWN; i++) months.push(monthsBack(i));
  const row = a => `<tr class="clickable" data-id="${a.id}" tabindex="0" title="Show details"><td class="what"><div class="w">${icon(a.type, true)}<div><b>${T(a.type).label}</b><span>${fmtDate(a.date)} · ${a.time}</span></div></div></td>
      <td>${a.km ? (a.type === "swim" ? Math.round(a.km * 1000) + " m" : a.km.toFixed(2) + " km") : a.km_est ? `<span title="Estimated: no GPS for this session">≈${a.km_est.toFixed(1)} km</span>` : "–"}</td><td>${fmtDur(a.min)}</td><td>${pace(a)}</td>
      <td>${a.hr ?? "–"}</td><td>${a.kcal ?? "–"}</td><td>${a.load}</td></tr>`;
  const body = months.map(m => {
    const xs = list.filter(a => monthKey(a.date) === m);
    const km = xs.reduce((t, a) => t + (a.km || a.km_est || 0), 0), min = xs.reduce((t, a) => t + a.min, 0);
    return `<tr class="month"><th colspan="7">${monthLabel(m)}<span>${xs.length} activities · ${fmtDur(min)} · ${km.toFixed(0)} km</span></th></tr>` +
      (xs.length ? xs.map(row).join("") : `<tr><td colspan="7" class="none">No activities</td></tr>`);
  }).join("");
  $("#acts").innerHTML = `<table class="acts"><thead><tr><th>Activity</th><th>Distance</th><th>Time</th><th>Pace</th><th>Avg HR</th><th>kcal</th><th>Load</th></tr></thead><tbody>${body}</tbody></table>
    <div class="more">${older ? `<button id="more-btn" aria-label="Show ${monthLabel(monthsBack(MONTHS_SHOWN))}">＋ Show ${monthLabel(monthsBack(MONTHS_SHOWN))}</button>` : '<span class="sub">No older activities</span>'}</div>`;
  const btn = $("#more-btn");
  if (btn) btn.onclick = () => { MONTHS_SHOWN++; renderActivityList(); };
  document.querySelectorAll("#acts tr.clickable").forEach(tr => {
    tr.onclick = () => openActivity(tr.dataset.id);
    tr.onkeydown = e => { if (e.key === "Enter") openActivity(tr.dataset.id); };
  });
}

// Activity detail dialog: summary for every activity; splits, pace/HR curves and time in zones for
// outdoor runs whose per-second record was read (DATA.details, keyed by the workout's start epoch).
// Pager for days with several activities: arrows outside the panel and a 1/N counter (also ← / → keys).
let AD_LIST = [], AD_I = 0;
function adPage(step) {
  if (AD_LIST.length < 2) return;
  AD_I = (AD_I + step + AD_LIST.length) % AD_LIST.length;
  openActivity(AD_LIST[AD_I], AD_LIST);
}
function openActivity(id, list) {
  const a = (DATA.activities || []).find(x => x.id === id);
  if (!a) return;
  AD_LIST = list && list.length ? list : [id];
  AD_I = Math.max(0, AD_LIST.indexOf(id));
  const many = AD_LIST.length > 1;
  $("#act-dialog").classList.toggle("paged", many);
  $("#ad-count").textContent = many ? `${AD_I + 1} / ${AD_LIST.length}` : "";
  const d = (DATA.details || {})[id];
  const km = a.km || a.km_est, run = ["run", "trail", "walk"].includes(a.type);
  const pace = a.km && run ? fmtPace(a.min * 60 / a.km) : null;
  const cad = d && d.cadence ? d.cadence : (a.steps && a.min ? Math.round(a.steps / a.min) : null);
  const stride = a.steps && a.km ? Math.round(a.km * 100000 / a.steps) : null;
  const st = (l, v, u = "") => v == null || v === "" ? "" : `<div><div class="l">${l}</div><div class="v">${v}${u ? ` <small>${u}</small>` : ""}</div></div>`;
  $("#ad-title").innerHTML = `<div class="t">${icon(a.type, true)}<div><b>${T(a.type).label}</b><span>${new Date(a.date + "T00:00").toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" })} · ${a.time}</span></div></div>`;
  let html = `<div class="ad-stats">${[
    st("Distance", a.km ? (a.type === "swim" ? Math.round(a.km * 1000) : a.km.toFixed(2)) : a.km_est ? "≈" + a.km_est.toFixed(1) : null, a.type === "swim" && a.km ? "m" : "km"),
    st("Time", fmtDur(a.min)), st("Avg pace", pace, "/km"), st("Avg HR", a.hr, "bpm"), st("Max HR", a.max_hr, "bpm"),
    st("Calories", a.kcal, "kcal"), st("Training load", a.load), st("Steps", a.steps ? a.steps.toLocaleString() : null),
    st("Cadence", cad, "spm"), st("Stride", run ? stride : null, "cm"),
  ].join("")}</div>`;
  const Z = DATA.zones && DATA.zones.zones;
  if (d && d.zone_s && Z) {
    const tot = d.zone_s.reduce((x, y) => x + y, 0) || 1;
    html += `<section class="card"><h2>Time in heart-rate zones</h2>
      <div class="zbar">${d.zone_s.map((sec, i) => sec ? `<i style="width:${sec / tot * 100}%;background:${ZONE_COLORS[i]}" title="Z${i + 1} ${fmtDur(sec / 60)}"></i>` : "").join("")}</div>
      <div class="zleg">${d.zone_s.map((sec, i) => `<span><i style="background:${ZONE_COLORS[i]}"></i><b>Z${i + 1}</b> ${Z[i].name} · ${fmtDur(sec / 60)} · ${Math.round(sec / tot * 100)}%</span>`).join("")}</div></section>`;
  }
  if (d && d.curve && d.curve.length > 3) html += `<div class="ad-two"><section class="card chart" id="ad-pace"><h2>Pace</h2><div class="sub">min/km over distance (400 m rolling)</div></section>
    <section class="card chart" id="ad-hr"><h2>Heart rate</h2><div class="sub">bpm over distance</div></section></div>`;
  if (d && d.splits && d.splits.length) {
    const full = d.splits.filter(x => !x.partial), best = Math.min(...full.map(x => x.sec)), worst = Math.max(...d.splits.map(x => x.sec / Math.max(.1, x.partial ? x.km % 1 : 1)));
    html += `<section class="card"><h2>Splits</h2><div class="sub">per km${full.length ? ` · fastest ${fmtPace(best)}/km` : ""}</div>
      <table class="splits"><thead><tr><th>Km</th><th></th><th>Pace</th><th>Avg HR</th><th>Cadence</th></tr></thead><tbody>${
      d.splits.map(x => { const len = x.partial ? (x.km % 1) || 1 : 1, p = x.sec / len;
        return `<tr class="${!x.partial && x.sec === best ? "fast" : ""}"><td>${x.partial ? x.km.toFixed(2) : x.km}</td>
        <td class="bar"><i style="width:${Math.max(4, best / p * 100)}%"></i></td><td>${fmtPace(p)}</td><td>${x.hr ?? "–"}</td><td>${x.cad ?? "–"}</td></tr>`; }).join("")}</tbody></table></section>`;
  }
  if (d && d.route && d.route.length > 2) html += `<section class="card"><h2>Route</h2><div id="ad-route"></div></section>`;
  if (!d) html += `<p class="ad-note">${["run", "trail"].includes(a.type) && a.km
      ? "Splits, heart-rate curve and zones appear once this run's per-second record has been read (up to 30 runs per refresh)."
      : "Splits and heart-rate curves are only available for outdoor runs: Mi Fitness doesn't provide a readable per-second record for this activity."}</p>`;
  $("#ad-body").innerHTML = html;
  const dlg = $("#act-dialog");
  if (!dlg.open) dlg.showModal();
  if (d && d.curve && d.curve.length > 3) {
    const C = d.curve, xk = v => v.toFixed(1) + " km";
    chart($("#ad-pace"), { height: 180, x: C.map(c => c[0]), xFmt: xk, invert: true, zero: false, yFmt: fmtPace, tickSteps: [15, 30, 60, 120, 300],
      series: [{ values: C.map(c => c[1]), color: "--s1", kind: "line" }],
      tip: i => `<b>${xk(C[i][0])}</b><br>${fmtPace(C[i][1])}/km`,
      table: { cols: ["Km", "Pace (s/km)"], rows: C.map(c => [c[0], c[1]]) } });
    chart($("#ad-hr"), { height: 180, x: C.map(c => c[0]), xFmt: xk, zero: false,
      series: [{ values: C.map(c => c[2]), color: "--s4", kind: "line" }],
      tip: i => `<b>${xk(C[i][0])}</b><br>${C[i][2] ?? "–"} bpm`,
      table: { cols: ["Km", "HR"], rows: C.map(c => [c[0], c[2]]) } });
  }
  if (d && d.route && d.route.length > 2) {
    const R = d.route, la = R.map(p => p[0]), lo = R.map(p => p[1]);
    const kx = Math.cos((Math.min(...la) + Math.max(...la)) / 2 * Math.PI / 180);
    const x0 = Math.min(...lo), y1 = Math.max(...la), w = (Math.max(...lo) - x0) * kx || 1e-6, h = (y1 - Math.min(...la)) || 1e-6;
    const W = Math.min(1000, $("#ad-route").clientWidth || 600), H = Math.min(360, W * h / w), sc = Math.min((W - 20) / w, (H - 20) / h);
    const pts = R.map(p => `${(10 + (p[1] - x0) * kx * sc).toFixed(1)},${(10 + (y1 - p[0]) * sc).toFixed(1)}`).join(" ");
    $("#ad-route").innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="100%" height="${H}" role="img" aria-label="Route shape"><polyline points="${pts}" fill="none" stroke="${css("--s1")}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/></svg>`;
  }
}
