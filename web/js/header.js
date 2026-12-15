// Header (every page): heart-rate zones, Strava profile, personal bests.
function renderZones() {
  const Z = DATA.zones;
  if (!Z) { $("#zones-card").hidden = true; return; }
  $("#zones-sub").textContent = `Heart-rate zones · max ${Z.hr_max}, resting ${Math.round(Z.hr_rest)} bpm` +
    (Z.has_pace ? ` · paces from your last ${Z.runs_used} runs` : " · not enough runs with heart rate for paces");
  $("#zones").innerHTML = Z.zones.map((z, i) => `<div class="zone" style="--zc:${ZONE_COLORS[i]}">
    <div class="zt"><b>${z.zone}</b>${z.name}</div>
    <div class="zb">${z.bpm[0]}–${z.bpm[1]} <span class="unit">bpm</span></div>
    <div class="zp">${z.pace[0] && z.pace[1] ? `${z.pace[1]}–${z.pace[0]} /km${z.extrapolated ? ' <span title="Outside the heart-rate range of your recent runs, so less certain">≈</span>' : ""}` : "–"}</div></div>`).join("");
}

function renderHeader() {
  renderZones();
  const A = DATA.athlete || {};
  if (A.url) {
    const a = $("#athlete"); a.href = A.url; a.hidden = false;
    a.innerHTML = `${A.image ? `<img src="${A.image}" alt="" referrerpolicy="no-referrer">` : ""}<div><b>${A.name || "Strava profile"}</b><span>View on Strava</span></div>`;
  }
  const B = DATA.bests || [];
  if (B.length) {
    const b = $("#bests"); b.hidden = false;
    b.innerHTML = B.map(x => `<div><dt>${x.label}</dt><dd class="${x.time ? "" : "none"}" title="${x.source === "auto" ? "Detected from a Mi Fitness run" + (x.date ? " on " + x.date : "") : x.time ? "Entered in athlete.json" : "Add it in athlete.json"}">${x.time || "–"}</dd></div>`).join("");
  }
}
