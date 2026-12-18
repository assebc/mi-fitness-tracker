// Overview page: tiles, per-run averages, this week's plan, suggestions, charts.
const SESSION = { easy: "Easy run", intervals: "Intervals", tempo: "Tempo run", long: "Long run", race: "🏁 Race" };
function renderPlan() {
  const P = DATA.plan;
  if (!P) return;
  $("#plan-sub").textContent = `Week of ${fmtDate(P.week)} · target ≈${P.target_total} km total: ${P.run_target} km running + ≈${P.sport_est} km from your usual sports. Sized from your last 4 weeks (${P.base_total} km/week), at most +10%.`;
  const names = { mon: "Mon", tue: "Tue", wed: "Wed", thu: "Thu", fri: "Fri", sat: "Sat", sun: "Sun" };
  const status = { done: "✓ Done", missed: "Missed", today: "Today", planned: "" };
  // every activity logged on a day is listed under it; planned sport/gym show until something covers them
  const logged = ds => (DATA.activities || []).filter(a => a.date === ds);
  const dist = a => a.km ? (a.type === "swim" ? Math.round(a.km * 1000) + " m" : a.km.toFixed(1) + " km") : a.km_est ? `≈${a.km_est.toFixed(1)} km` : "";
  $("#plan").innerHTML = P.days.map(d => {
    const acts = logged(d.date), ids = acts.map(a => a.id).join(",");
    const head = `<div class="pd"><span>${names[d.weekday]} ${fmtDate(d.date)}</span>${d.status && status[d.status] ? `<span class="st ${d.status}">${status[d.status]}</span>` : ""}</div>`;
    const sport = d.sport && !d.sport_done ? `<div class="pg">${icon(d.sport, true)}<span><b>${T(d.sport).label}</b> <span class="pp">planned</span></span></div>` : "";
    const gym = d.gym && !d.gym_done ? `<div class="pg">${icon("hybrid", true)}<span><b>Gym</b> ${d.gym} <span class="pp">planned</span></span></div>` : "";
    const done = acts.map(a => `<button class="pg pa" data-id="${a.id}" data-ids="${ids}" title="Show details">${icon(a.type, true)}<span><b>${T(a.type).label}</b>${a.type === "hybrid" && d.gym ? ` ${d.gym}` : ""} <span class="st done">✓</span><span class="pm">${[dist(a), fmtDur(a.min)].filter(Boolean).join(" · ")}</span></span></button>`).join("");
    const extra = sport + gym + done;
    const today = d.date === ymd(new Date()) ? " today" : "";
    if (!d.session) return `<li class="${extra ? "" : "rest"}${today}">${head}<div class="ps">${d.gym || d.sport || acts.length ? "No run" : "Rest"}</div>${extra}</li>`;
    return `<li class="${today}">${head}<div class="ps">${SESSION[d.session] || d.session}</div>
      <div class="pk">${d.km} <span class="unit">km</span></div><div class="px">${d.detail}</div>
      ${d.note ? `<div class="pn">${d.note}</div>` : ""}${extra}</li>`;
  }).join("");
  document.querySelectorAll("#plan .pa").forEach(b => { b.onclick = () => openActivity(b.dataset.id, b.dataset.ids.split(",")); });
}

function renderOverview() {
  const cut = cutoffDate(), cutoff = new Date(cut + "T00:00");
  const S = DATA.series.filter(d => d.date >= cut);
  const R = DATA.runs.filter(r => r.date >= cut);
  const Wk = DATA.weeks.filter(w => w.week >= addDays(cut, -6));
  const goal = (DATA.profile && DATA.profile.step_goal) || 8000;

  // Tiles
  const today = ymd(new Date());
  const all = DATA.series, last7 = all.slice(-7), prev7 = all.slice(-14, -7);
  const runs28 = DATA.runs.filter(r => (new Date(today) - new Date(r.date)) / 864e5 < 28);
  const runs56 = DATA.runs.filter(r => { const a = (new Date(today) - new Date(r.date)) / 864e5; return a >= 28 && a < 56; });
  const thisWeek = DATA.weeks[DATA.weeks.length - 1] || { km: 0, runs: 0, sport_km: 0, total_km: 0 };
  const avg4 = mean(DATA.weeks.slice(-5, -1).map(w => w.total_km ?? w.km));
  const pace = r => { const km = r.reduce((a, x) => a + x.km, 0); return km ? r.reduce((a, x) => a + x.pace * x.km, 0) / km : null; };
  const p28 = pace(runs28), p56 = pace(runs56);
  const rhr7 = mean(last7.map(d => d.rhr)), rhrP = mean(prev7.map(d => d.rhr));
  const st7 = mean(last7.map(d => d.steps));
  const delta = (cur, prev, fmt, betterLower) => {
    if (cur == null || prev == null) return "";
    const diff = cur - prev; if (Math.abs(diff) < 1e-9) return '<div class="delta">same as before</div>';
    const better = betterLower ? diff < 0 : diff > 0;
    return `<div class="delta ${better ? "up" : ""}">${diff > 0 ? "▲" : "▼"} ${fmt(Math.abs(diff))} vs prev.</div>`;
  };
  const tiles = [
    ["This week", (thisWeek.total_km ?? thisWeek.km).toFixed(1), "km", `<div class="delta">${thisWeek.runs} run${thisWeek.runs === 1 ? "" : "s"}${thisWeek.sport_km ? ` + ≈${thisWeek.sport_km.toFixed(1)} km sports & cross-training` : ""}</div>`],
    ["Weekly avg (last 4 wks)", avg4 == null ? "–" : avg4.toFixed(1), "km/wk", `<div class="delta">${DATA.weeks.slice(-5, -1).map(w => Math.round(w.total_km ?? w.km)).join(" · ")} km, incl. sports</div>`],
    ["Avg pace (28 d)", fmtPace(p28), "/km", delta(p28, p56, s => fmtPace(s), true)],
    ["Runs (28 d)", runs28.length, "", `<div class="delta">${runs28.reduce((a, r) => a + r.km, 0).toFixed(0)} km total</div>`],
    ["Resting HR (7 d)", rhr7 == null ? "–" : rhr7.toFixed(0), "bpm", delta(rhr7, rhrP, v => v.toFixed(1), true)],
    ["Steps (7 d)", st7 == null ? "–" : Math.round(st7).toLocaleString(), "/day", `<div class="delta ${st7 >= goal ? "up" : ""}">goal ${goal.toLocaleString()}</div>`],
  ];
  $("#tiles").innerHTML = tiles.map(([l, v, u, d]) => `<div class="card tile"><div class="label">${l}</div><div class="value">${v}<span class="unit">${u}</span></div>${d}</div>`).join("");

  // Per-run averages over the selected range, vs the same-length period before it
  const prevCut = addDays(cut, -DAYS);
  const Rp = DATA.runs.filter(r => r.date >= prevCut && r.date < cut);
  const avgOf = (rs, f) => mean(rs.map(f));
  const cmp = (cur, prev, fmt) => cur == null || prev == null ? "" :
    `<div class="delta">${cur >= prev ? "▲" : "▼"} ${fmt(Math.abs(cur - prev))} vs prev. ${DAYS} d</div>`;
  const kmh = rs => { const km = rs.reduce((a, r) => a + r.km, 0), h = rs.reduce((a, r) => a + r.min, 0) / 60; return h ? km / h : null; };
  const avgTiles = [
    ["Distance", avgOf(R, r => r.km), v => v.toFixed(1), "km"],
    ["Time", avgOf(R, r => r.min), v => fmtDur(v), ""],
    ["Calories", avgOf(R, r => r.kcal), v => Math.round(v).toLocaleString(), "kcal"],
    ["Training load", avgOf(R, r => r.load), v => Math.round(v), ""],
    ["Speed", kmh(R), v => v.toFixed(1), "km/h"],
  ];
  const prevVals = [avgOf(Rp, r => r.km), avgOf(Rp, r => r.min), avgOf(Rp, r => r.kcal), avgOf(Rp, r => r.load), kmh(Rp)];
  $("#avg-sub").textContent = `${R.length} runs in the last ${DAYS} days (road, treadmill and trail)`;
  $("#avg-row").innerHTML = avgTiles.map(([l, v, f, u], i) =>
    `<div><div class="label">${l}</div><div class="value">${v == null ? "–" : f(v)}<span class="unit">${u}</span></div>${v == null ? "" : cmp(v, prevVals[i], f)}</div>`).join("");

  // Suggestions
  const badge = { good: "✓ Go", info: "i Note", warn: "! Caution" };
  $("#suggestions").innerHTML = DATA.suggestions.map(s =>
    `<li><span class="badge ${s.level}">${badge[s.level]}</span><div><b>${s.title}</b><span class="d">${s.detail}</span></div></li>`).join("");

  renderPlan();
  fitCharts("#view-overview .grid");
  // Charts
  chart($("#c-weekly"), {
    x: Wk.map(w => w.week),
    series: [{ name: "Runs", values: Wk.map(w => w.km), color: "--s1", kind: "stack" },
             { name: "Sports & cross-training (est.)", values: Wk.map(w => w.sport_km || 0), color: "--s2", kind: "stack" }],
    tip: i => `<b>Week of ${fmtDate(Wk[i].week)}</b><br>${(Wk[i].total_km ?? Wk[i].km).toFixed(1)} km total<br>Runs: ${Wk[i].km.toFixed(1)} km (${Wk[i].runs}) · longest ${Wk[i].longest.toFixed(1)} km${Wk[i].sport_km ? `<br>Sports & cross-training: ≈${Wk[i].sport_km.toFixed(1)} km` : ""}`,
    table: { cols: ["Week", "Total km", "Run km", "Sports & cross-training km (est.)", "Runs", "Longest"], rows: Wk.map(w => [w.week, (w.total_km ?? w.km).toFixed(1), w.km.toFixed(1), (w.sport_km || 0).toFixed(1), w.runs, w.longest.toFixed(1)]) },
  });
  const pv = R.map(r => r.pace);
  chart($("#c-pace"), {
    x: R.map(r => r.date), invert: true, zero: false, yFmt: fmtPace, tickSteps: [15, 30, 60, 120, 300],
    series: [{ values: pv, color: "--s1", kind: "dot", opacity: 0.55 }, { values: rolling(pv, 5), color: "--s1", kind: "line" }],
    tip: i => `<b>${fmtDate(R[i].date)}</b><br>${fmtPace(R[i].pace)}/km · ${R[i].km.toFixed(1)} km${R[i].hr ? ` · ${R[i].hr} bpm` : ""}`,
    table: { cols: ["Date", "Pace", "km", "Avg HR"], rows: R.map(r => [r.date, fmtPace(r.pace), r.km.toFixed(2), r.hr]) },
  });
  chart($("#c-load"), {
    x: S.map(d => d.date),
    series: [{ name: "7-day", values: S.map(d => d.acute), color: "--s2", kind: "line" },
             { name: "28-day", values: S.map(d => d.chronic), color: "--s1", kind: "line" }],
    tip: i => `<b>${fmtDate(S[i].date)}</b><br>7-day ${S[i].acute} · 28-day ${S[i].chronic}<br>that day: ${S[i].load}`,
    table: { cols: ["Date", "Day load", "7-day", "28-day"], rows: S.map(d => [d.date, d.load, d.acute, d.chronic]) },
  });
  chart($("#c-rhr"), {
    x: S.map(d => d.date), zero: false, ref: { value: DATA.rhr_baseline, label: `baseline ${Math.round(DATA.rhr_baseline)}` },
    series: [{ values: S.map(d => d.rhr), color: "--s1", kind: "line" }],
    tip: i => `<b>${fmtDate(S[i].date)}</b><br>${S[i].rhr ?? "–"} bpm`,
    table: { cols: ["Date", "Resting HR"], rows: S.map(d => [d.date, d.rhr]) },
  });
  chart($("#c-steps"), {
    x: S.map(d => d.date), ref: { value: goal, label: `goal ${goal.toLocaleString()}` }, yFmt: v => v >= 1000 ? v / 1000 + "k" : v,
    series: [{ values: S.map(d => d.steps), color: "--s1", kind: "bar" }],
    tip: i => `<b>${fmtDate(S[i].date)}</b><br>${S[i].steps == null ? "–" : S[i].steps.toLocaleString()} steps`,
    table: { cols: ["Date", "Steps", "Active min"], rows: S.map(d => [d.date, d.steps, d.active_min]) },
  });
}
