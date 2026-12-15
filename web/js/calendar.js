// Calendar page: year grid with activities, planned sessions and races; race list.
function fitCalendar() {
  const v = $("#view-calendar");
  v.classList.remove("fit"); v.style.height = "";
  if (innerWidth < 1100) return;                 // stacked layout: let the page scroll
  const top = v.getBoundingClientRect().top + scrollY;
  const h = Math.floor(innerHeight - top - 12);
  // Fit only if every week row can still be >= 26 px (day number + planned km); otherwise scroll normally
  const grid = $("#cal-grid"), cols = getComputedStyle(grid).gridTemplateColumns.split(" ").length;
  const rows = Math.ceil(12 / cols), card = grid.closest(".card");
  const chrome = grid.getBoundingClientRect().top - card.getBoundingClientRect().top + 16;
  const perMonth = (h - chrome - (rows - 1) * 10) / rows;    // month = title (~22) + weekday row (~16) + 6 week rows
  if (perMonth - 40 < 6 * 26 + 5 * 3) return;
  v.style.height = h + "px"; v.classList.add("fit");
}

// Planned sessions (DATA.training_plan.days): colour per session kind; matches the zone colours
const PLAN_KIND = {
  easy: { label: "Easy run", c: "#0aac23" }, strides: { label: "Easy + strides", c: "#0aac23" },
  long: { label: "Long run", c: "#257de0" }, tempo: { label: "Tempo", c: "#f2a600" },
  intervals: { label: "Intervals", c: "#f47230" }, race_pace: { label: "Race-pace session", c: "#f2a600" },
  sharpen: { label: "Sharpening", c: "#f47230" }, race: { label: "Race", c: "#ec4647" },
};
const PHASE_LABEL = { base: "Base", build: "Build", peak: "Peak", taper: "Taper", race: "Race week", recovery: "Recovery",
  maintain: "Maintenance", current: "This week" };
function openPlanned(ds) {
  const tp = DATA.training_plan || {}, p = (tp.days || []).find(d => d.date === ds);
  if (!p) return;
  const wk = (tp.weeks || []).filter(w => w.week <= ds).slice(-1)[0];
  AD_LIST = []; $("#act-dialog").classList.remove("paged"); $("#ad-count").textContent = "";
  const k = PLAN_KIND[p.session] || {};
  $("#ad-title").innerHTML = `<div class="t"><span class="icon"><i>🗓️</i></span><div><b>Planned · ${k.label || "Rest from running"}</b><span>${new Date(ds + "T00:00").toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" })}</span></div></div>`;
  let html = `<div class="ad-plan">`;
  if (p.session) html += `<div class="ad-stats">
      <div><div class="l">Session</div><div class="v" style="color:${k.c}">${k.label}</div></div>
      ${p.km ? `<div><div class="l">${p.session === "race" ? "Race distance" : "Distance"}</div><div class="v">${p.km} <small>km</small></div></div>` : ""}
      <div><div class="l">Phase</div><div class="v">${PHASE_LABEL[p.phase] || p.phase}</div></div>
      ${wk && wk.run_km ? `<div><div class="l">Week's running</div><div class="v">${wk.run_km} <small>km${wk.deload ? " · lighter week" : ""}</small></div></div>` : ""}
      ${wk && wk.goal ? `<div><div class="l">Goal race</div><div class="v" style="font-size:16px">${esc(wk.goal)}<small>${wk.weeks_to_goal ? ` · ${wk.weeks_to_goal} wk` : ""}</small></div></div>` : ""}
    </div>`;
  if (p.detail) html += `<section class="card"><h2>What to do</h2><p style="margin:6px 0 0">${esc(p.detail)}</p></section>`;
  if (p.gym) html += `<div class="pg2">${icon("hybrid")}<div><b>Gym</b> · ${esc(p.gym)}</div></div>`;
  if (p.sport) html += `<div class="pg2">${icon(p.sport)}<div><b>${T(p.sport).label}</b> · your usual session</div></div>`;
  html += `<p class="ad-note">Generated from your races and objectives in athlete.json and your recent training; it's rebuilt on every refresh.</p></div>`;
  $("#ad-body").innerHTML = html;
  const dlg = $("#act-dialog"); if (!dlg.open) dlg.showModal();
}

// Calendar page: a 12-month grid of one year (opens on the current year), with dots for
// the activities trained each day and race days coloured by priority; then the list of planned races.
let CAL_YEAR = null;
const RACE_ICON = { road: "🏃", trail: "⛰️", ultra: "🏔️", hyrox: "🏋️", backyard: "🔁", triathlon: "🏊", other: "🏅" };
function renderCalendar() {
  const races = DATA.races || [];
  if (CAL_YEAR == null) CAL_YEAR = new Date().getFullYear();
  const today = ymd(new Date());
  const byDay = {};
  for (const a of DATA.activities || []) (byDay[a.date] = byDay[a.date] || []).push(a);
  const raceDay = Object.fromEntries(races.map(r => [r.date, r]));
  const planDay = Object.fromEntries(((DATA.training_plan || {}).days || []).map(p => [p.date, p]));
  $("#cal-year").textContent = CAL_YEAR;
  $("#cal-prev").onclick = () => { CAL_YEAR--; renderCalendar(); };
  $("#cal-next").onclick = () => { CAL_YEAR++; renderCalendar(); };
  const types = [...new Set((DATA.activities || []).filter(a => a.date.startsWith(CAL_YEAR)).map(a => a.type))];
  $("#cal-legend").innerHTML = types.map(t => `<span><i style="background:${css(T(t).color)}"></i>${T(t).label}</span>`).join("") +
    `<span style="margin-left:8px">Planned:</span>` + ["easy", "long", "tempo", "intervals"].map(k => `<span><i class="rk pl" style="border-color:${PLAN_KIND[k].c}"></i>${PLAN_KIND[k].label}</span>`).join("") +
    `<span><i class="rk" style="background:#ec4647"></i>A race</span><span><i class="rk" style="background:#f47230"></i>B race</span><span><i class="rk" style="background:#8a8a8a"></i>C race</span>`;
  const dows = ["M", "T", "W", "T", "F", "S", "S"].map(d => `<div class="dow">${d}</div>`).join("");
  let html = "";
  for (let m = 0; m < 12; m++) {
    const first = new Date(CAL_YEAR, m, 1), days = new Date(CAL_YEAR, m + 1, 0).getDate();
    const lead = (first.getDay() + 6) % 7;
    let cells = "<div class='cal-d blank'></div>".repeat(lead), n = 0, km = 0;
    for (let d = 1; d <= days; d++) {
      const ds = ymd(new Date(CAL_YEAR, m, d)), acts = byDay[ds] || [], race = raceDay[ds];
      const pl = ds > today && !race ? planDay[ds] : null;
      if (acts.length) { n += acts.length; km += acts.reduce((t, a) => t + (a.km || a.km_est || 0), 0); }
      const tip = [race ? `🏁 ${race.name}${race.time ? " · " + race.time : ""}${race.distance ? " · " + race.distance : ""}` : "", ...acts.map(a => `${T(a.type).label} ${a.time}${a.km ? " · " + a.km.toFixed(1) + " km" : ""} · ${fmtDur(a.min)}`)].filter(Boolean).join("\n");
      const cls = ["cal-d", acts.length && "on", race && "race " + race.priority, pl && "plan", ds === today && "today"].filter(Boolean).join(" ");
      const pk = pl && PLAN_KIND[pl.session];
      const plTip = pl ? [pk && `Planned: ${pk.label}${pl.km ? " · " + pl.km + " km" : ""}`, pl.gym && "Gym: " + pl.gym, pl.sport && T(pl.sport).label].filter(Boolean).join("\n") : "";
      const dots = acts.length ? `<span class="dots">${[...new Set(acts.map(a => a.type))].slice(0, 3).map(t => `<i style="background:${race ? "#fff" : css(T(t).color)}"></i>`).join("")}</span>` : "";
      const tt = [tip, plTip].filter(Boolean).join("\n");
      const pmark = pl ? (pk ? `<span class="pkm">${pl.km ? Math.round(pl.km) + "k" : ""}</span>` : `<span class="pkm g">${pl.gym ? "gym" : ""}</span>`) : "";
      cells += `<div class="${cls}" data-day="${ds}"${pk ? ` style="--pc:${pk.c}"` : ""}${tt ? ` title="${tt.replace(/"/g, "&quot;")}"` : ""}>${d}${dots}${pmark}</div>`;
    }
    cells += "<div class='cal-d blank'></div>".repeat(42 - lead - days);   // always 6 week rows
    html += `<div class="cal-m"><h3>${first.toLocaleDateString(undefined, { month: "long" })}<span>${n ? `${n} · ${Math.round(km)} km` : ""}</span></h3><div class="cal-g">${dows}${cells}</div></div>`;
  }
  $("#cal-grid").innerHTML = html;
  fitCalendar();
  $("#cal-grid").querySelectorAll(".cal-d.plan").forEach(c => c.onclick = () => openPlanned(c.dataset.day));
  $("#cal-grid").querySelectorAll(".cal-d.on").forEach(c => c.onclick = () => {
    const acts = byDay[c.dataset.day] || [];
    const ids = acts.slice().sort((x, y) => x.time.localeCompare(y.time)).map(a => a.id);
    if (ids.length) openActivity(ids[0], ids);   // in time order; arrows page through
  });

  // race list
  const upcoming = races.filter(r => r.date >= today);
  const days = r => Math.round((new Date(r.date + "T00:00") - new Date(today + "T00:00")) / 864e5);
  $("#races-sub").textContent = races.length
    ? `${upcoming.length} upcoming${upcoming.length ? ` · next: ${upcoming[0].name} in ${days(upcoming[0])} days` : ""}`
    : "No races planned yet";
  $("#races").innerHTML = races.length ? `<div class="race-list">${races.map(r => { const dd = days(r), wk = Math.floor(dd / 7);
      const name = r.url ? `<a href="${encodeURI(r.url)}" target="_blank" rel="noopener">${esc(r.name)}</a>` : esc(r.name);
      const meta = [r.distance && esc(String(r.distance)), r.type, r.location && esc(r.location)].filter(Boolean).join(" · ");
      return `<div class="race ${r.priority}${dd < 0 ? " past" : ""}">
        <div class="rd"><span>${RACE_ICON[r.type] || "🏅"} ${new Date(r.date + "T00:00").toLocaleDateString(undefined, { weekday: "short", day: "numeric", month: "short", year: "numeric" })}${r.time ? " · " + esc(r.time) : ""}</span><span class="pri">${r.priority}</span></div>
        <div class="rn">${name}</div><div class="rm">${meta}</div>
        ${r.goal ? `<div class="rm">Goal: <b>${esc(String(r.goal))}</b></div>` : ""}
        <div class="rc">${dd < 0 ? "Done" : dd === 0 ? "Today!" : `${dd} day${dd === 1 ? "" : "s"}${wk ? ` · ${wk} week${wk === 1 ? "" : "s"}` : ""}`}</div></div>`; }).join("")}</div>`
    : `<p class="races-empty">Add races to <code>athlete.json</code> under <code>"races"</code>, e.g.<br>
       <code>{"date": "2027-04-25", "name": "Porto Half", "distance": "21.1 km", "type": "road", "goal": "1:45:00", "priority": "A"}</code></p>`;
}
