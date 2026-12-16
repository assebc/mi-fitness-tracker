// Header (every page): heart-rate zones, Strava profile, personal bests.
function renderZones() {
  const Z = DATA.zones;
  if (!Z) { $("#zones-card").hidden = true; return; }
  $("#zones-sub").textContent = `Heart-rate zones · max ${Z.hr_max}, resting ${Math.round(Z.hr_rest)} bpm` +
    (Z.has_pace ? ` · paces from your last ${Z.runs_used} runs` : " · not enough runs with heart rate for paces");
  $("#zones").innerHTML = Z.zones.map((z, i) => `<div class="zone" style="--zc:${ZONE_COLORS[i]}">
    <div class="zt" title="${z.zone} ${z.name}"><b>${z.zone}</b><span class="zn">${z.name}</span></div>
    <div class="zb">${z.bpm[0]}–${z.bpm[1]} <span class="unit">bpm</span></div>
    <div class="zp">${z.pace[0] && z.pace[1] ? `${z.pace[1]}–${z.pace[0]}<span class="u"> /km</span>${z.extrapolated ? ' <span title="Outside the heart-rate range of your recent runs, so less certain">≈</span>' : ""}` : "–"}</div></div>`).join("");
}

// Distance (GPS or estimated, as on the Activities page) and number of activities per calendar year,
// newest first. Shown under the tabs on desktop and above the best marks on phones.
function renderTotals() {
  const acts = DATA.activities || [];
  if (!acts.length) return;
  const first = acts.reduce((m, a) => a.date < m ? a.date : m, acts[0].date);
  const by = {};
  for (const a of acts) {
    const y = a.date.slice(0, 4), t = by[y] || (by[y] = { km: 0, n: 0 });
    t.km += a.km || a.km_est || 0; t.n++;
  }
  const num = x => Math.round(x).toLocaleString("en-US");
  const html = Object.keys(by).sort().reverse().slice(0, 3).map(y => {
    const since = y === first.slice(0, 4) && first.slice(5) > "01-07" ? ` <small>since ${fmtDate(first)}</small>` : "";
    return `<div><dt>${y}${since}</dt><dd>${num(by[y].km)} km</dd></div><div><dt>${y} activities</dt><dd>${num(by[y].n)}</dd></div>`;
  }).join("");
  $("#totals").innerHTML = $("#totals-m").innerHTML = html;
  $("#totals-card").hidden = $("#totals-m").hidden = false;
}

function renderHeader() {
  renderZones();
  renderTotals();
  const A = DATA.athlete || {};
  if (A.url) {
    const a = $("#athlete"); a.href = A.url; a.hidden = false; a.setAttribute("aria-label", `${A.name || "Strava profile"} on Strava`);
    a.innerHTML = `${A.image ? `<img src="${A.image}" alt="" referrerpolicy="no-referrer">` : ""}<div><b>${A.name || "Strava profile"}</b><span>View on Strava</span></div>`;
  }
  const B = DATA.bests || [];
  if (B.length) {
    const b = $("#bests"); b.hidden = false;
    b.innerHTML = B.map(x => `<div><dt>${x.label}</dt><dd class="${x.time ? "" : "none"}" title="${x.source === "auto" ? "Detected from a Mi Fitness run" + (x.date ? " on " + x.date : "") : x.time ? "Entered in athlete.json" : "Add it in athlete.json"}">${x.time || "–"}</dd></div>`).join("");
  }
}
