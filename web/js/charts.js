// SVG chart used on every page.
function el(tag, attrs = {}, parent) {
  const n = document.createElementNS(NS, tag);
  for (const k in attrs) n.setAttribute(k, attrs[k]);
  if (parent) parent.appendChild(n);
  return n;
}

function niceTicks(lo, hi, n = 4, steps) {
  if (lo === hi) { hi = lo + 1; }
  const step0 = (hi - lo) / n, mag = Math.pow(10, Math.floor(Math.log10(step0)));
  const step = steps ? (steps.find(s => s >= step0) || steps[steps.length - 1])
                     : [1, 2, 2.5, 5, 10].map(m => m * mag).find(s => s >= step0);
  const t = [];
  const a = Math.floor(lo / step + 1e-9), b = Math.ceil(hi / step - 1e-9);
  for (let k = a; k <= b; k++) t.push(+(k * step).toFixed(6));
  return t;
}

/**
 * Generic chart. opts: { x: [labels], series: [{name, values, color, kind:'bar'|'line'|'dot', label}],
 *   yFmt, tip(i) -> html, invert, ref: {value, label}, zero, table: {cols, rows} }
 */
function chart(container, opts) {
  container.querySelectorAll("svg, .tip, .legend, details, .empty").forEach(n => n.remove());
  const n = opts.x.length;
  const stacks = opts.series.filter(s => s.kind === "stack");
  const totals = opts.x.map((_, i) => stacks.reduce((a, s) => a + (s.values[i] || 0), 0));
  const vals = opts.series.filter(s => s.kind !== "stack").flatMap(s => s.values).concat(stacks.length ? totals : []).filter(v => v != null);
  if (!n || !vals.length) {
    const e = document.createElement("div"); e.className = "empty"; e.textContent = "No data in this range";
    container.appendChild(e); return;
  }
  const W = Math.max(260, container.clientWidth - 36), H = opts.height || CHART_H, m = { t: 10, r: 12, b: 24, l: 40 };
  const pw = W - m.l - m.r, ph = H - m.t - m.b;
  let lo = Math.min(...vals), hi = Math.max(...vals);
  if (opts.ref) { lo = Math.min(lo, opts.ref.value); hi = Math.max(hi, opts.ref.value); }
  if (opts.zero !== false) lo = Math.min(0, lo);
  else { const pad = (hi - lo) * 0.1 || 1; lo -= pad; hi += pad; }
  const ticks = niceTicks(lo, hi, 4, opts.tickSteps);
  lo = ticks[0]; hi = ticks[ticks.length - 1];
  const y = v => opts.invert ? m.t + ((v - lo) / (hi - lo)) * ph : m.t + ph - ((v - lo) / (hi - lo)) * ph;
  const band = pw / n, xc = i => m.l + band * (i + 0.5);

  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": container.querySelector("h2").textContent });
  svg.style.height = H + "px";
  for (const t of ticks) {
    el("line", { x1: m.l, x2: W - m.r, y1: y(t), y2: y(t), class: t === 0 ? "baseline" : "gridline" }, svg);
    el("text", { x: m.l - 6, y: y(t) + 4, "text-anchor": "end", class: "tick" }, svg).textContent = (opts.yFmt || String)(t);
  }
  // x labels: ~6 evenly spaced
  const every = Math.max(1, Math.ceil(n / 6));
  for (let i = 0; i < n; i += every)
    el("text", { x: xc(i), y: H - 6, "text-anchor": "middle", class: "tick" }, svg).textContent = (opts.xFmt || fmtDate)(opts.x[i]);

  if (opts.ref) {
    el("line", { x1: m.l, x2: W - m.r, y1: y(opts.ref.value), y2: y(opts.ref.value), stroke: css("--ink2"), "stroke-dasharray": "4 4", "stroke-width": 1 }, svg);
    el("text", { x: W - m.r, y: y(opts.ref.value) - 5, "text-anchor": "end", class: "tick" }, svg).textContent = opts.ref.label;
  }

  for (const s of opts.series) {
    const color = css(s.color);
    if (s.kind === "stack") continue; // drawn below
    if (s.kind === "bar") {
      const bw = Math.max(1, Math.min(18, band - 2));
      s.values.forEach((v, i) => {
        if (v == null || v === 0) return;
        const y0 = y(Math.max(lo, 0)), y1 = y(v), h = Math.abs(y0 - y1), r = Math.min(4, bw / 2, h);
        const x0 = xc(i) - bw / 2, top = Math.min(y0, y1);
        // rounded data-end (top), square at baseline
        el("path", { fill: color, d: `M${x0},${top + h} V${top + r} Q${x0},${top} ${x0 + r},${top} H${x0 + bw - r} Q${x0 + bw},${top} ${x0 + bw},${top + r} V${top + h} Z` }, svg);
      });
    } else if (s.kind === "line") {
      let d = "", pen = false;
      s.values.forEach((v, i) => { if (v == null) { pen = false; return; } d += `${pen ? "L" : "M"}${xc(i)},${y(v)}`; pen = true; });
      el("path", { d, fill: "none", stroke: color, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }, svg);
      // sparse series: lines alone hide isolated readings, so mark every point
      if (s.values.filter(v => v == null).length > 0.3 * s.values.length)
        s.values.forEach((v, i) => { if (v != null) el("circle", { cx: xc(i), cy: y(v), r: 4, fill: color, stroke: css("--surface"), "stroke-width": 2 }, svg); });
      if (s.label) {
        const li = s.values.map((v, i) => v == null ? -1 : i).filter(i => i >= 0).pop();
        if (li != null) el("text", { x: xc(li) - 4, y: y(s.values[li]) - 8, "text-anchor": "end", class: "tick" }, svg).textContent = s.name;
      }
    } else if (s.kind === "dot") {
      s.values.forEach((v, i) => { if (v != null) el("circle", { cx: xc(i), cy: y(v), r: 4, fill: color, stroke: css("--surface"), "stroke-width": 2, opacity: s.opacity || 1 }, svg); });
    }
  }

  if (stacks.length) {
    const bw = Math.max(1, Math.min(22, band - 2));
    opts.x.forEach((_, i) => {
      let cum = 0;
      const segs = stacks.filter(s => s.values[i] > 0);
      segs.forEach((s, k) => {
        const v = s.values[i], top = y(cum + v), bot = y(cum), x0 = xc(i) - bw / 2;
        const gap = k ? 2 : 0;                      // 2px surface gap between segments
        const h = Math.max(0, bot - top - gap);
        if (k === segs.length - 1) {                 // rounded data-end on the top segment
          const r = Math.min(4, bw / 2, h);
          el("path", { fill: css(s.color), "fill-opacity": s.dim ? 0.18 : 1, d: `M${x0},${top + h} V${top + r} Q${x0},${top} ${x0 + r},${top} H${x0 + bw - r} Q${x0 + bw},${top} ${x0 + bw},${top + r} V${top + h} Z` }, svg);
        } else el("rect", { x: x0, y: top, width: bw, height: h, fill: css(s.color), "fill-opacity": s.dim ? 0.18 : 1 }, svg);
        cum += v;
      });
    });
  }

  // hover layer
  const guide = el("line", { y1: m.t, y2: m.t + ph, stroke: css("--axis"), "stroke-width": 1, visibility: "hidden" }, svg);
  // touch-action pan-y: a horizontal finger drag scrubs the tooltip, a vertical one still scrolls the page
  const hit = el("rect", { x: m.l, y: m.t, width: pw, height: ph, fill: "transparent", style: "touch-action: pan-y" }, svg);
  const tip = document.createElement("div"); tip.className = "tip";
  container.appendChild(svg); container.appendChild(tip);
  const move = ev => {
    const r = svg.getBoundingClientRect(), sx = (ev.clientX - r.left) * (W / r.width);
    const i = Math.max(0, Math.min(n - 1, Math.floor((sx - m.l) / band)));
    guide.setAttribute("x1", xc(i)); guide.setAttribute("x2", xc(i)); guide.setAttribute("visibility", "visible");
    tip.innerHTML = opts.tip(i); tip.style.opacity = 1;
    const cr = container.getBoundingClientRect(), px = ev.clientX - cr.left, py = ev.clientY - cr.top;
    tip.style.left = Math.max(4, Math.min(px + 12, cr.width - tip.offsetWidth - 8)) + "px";
    tip.style.top = Math.max(4, py - tip.offsetHeight - (ev.pointerType === "touch" ? 36 : 10)) + "px";   // clear the finger
  };
  const hide = () => { tip.style.opacity = 0; guide.setAttribute("visibility", "hidden"); };
  container._hideTip = hide;
  hit.addEventListener("pointerdown", move);   // a tap shows the tooltip on touch screens
  hit.addEventListener("pointermove", move);
  // Touch fires pointerleave right after lifting the finger: keep the tooltip until the next tap elsewhere
  hit.addEventListener("pointerleave", ev => { if (ev.pointerType !== "touch") hide(); });

  const named = opts.series.filter(s => s.name && !s.hideLegend);
  if (named.length >= 2) {
    const lg = document.createElement("div"); lg.className = "legend";
    lg.innerHTML = named.map(s => `<span style="opacity:${s.dim ? 0.4 : 1}"><i style="background:${css(s.color)}"></i>${s.name}</span>`).join("");
    container.appendChild(lg);
  }
  if (opts.table) {
    const det = document.createElement("details");
    det.innerHTML = `<summary>Show data</summary><table><thead><tr>${opts.table.cols.map(c => `<th>${c}</th>`).join("")}</tr></thead><tbody>${
      opts.table.rows.slice().reverse().map(r => `<tr>${r.map(c => `<td>${c ?? "–"}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
    container.appendChild(det);
    det.addEventListener("toggle", () => syncRow(container, det.open));
  }
}

// Opening "Show data" on one chart opens it on every chart in the same visual row
function syncRow(card, open) {
  const grid = card.parentElement;
  if (!grid || !grid.classList.contains("grid")) return;
  for (const c of grid.children) {
    if (c === card || Math.abs(c.offsetTop - card.offsetTop) > 4) continue;
    const d = c.querySelector("details");
    if (d && d.open !== open) d.open = open;   // equality check stops toggle ping-pong
  }
}

// A tap outside a chart hides its touch tooltip (one listener for every chart and re-render)
document.addEventListener("pointerdown", ev => {
  document.querySelectorAll(".chart").forEach(c => { if (c._hideTip && !c.contains(ev.target)) c._hideTip(); });
});

// Chart height: what's left of the window below the charts' row, so the overview fits one screen
// without scrolling (clamped to 120-220 px). Recomputed on every render and resize.
let CHART_H = 220;
function fitCharts(gridSel) {
  const grid = $(gridSel);
  if (!grid || !grid.offsetParent) return;
  if (innerWidth < 700) { CHART_H = 200; return; }   // phones: the page scrolls anyway, keep charts readable
  const card = grid.querySelector(".chart");
  const top = grid.getBoundingClientRect().top + scrollY;
  const head = card ? [...card.children].filter(n => n.tagName === "H2" || n.classList.contains("sub")).reduce((t, n) => t + n.offsetHeight, 0) : 40;
  const chrome = head + 24 /* card padding */ + 22 /* legend */ + 20 /* show data */ + 12 /* page bottom */ + 8;
  CHART_H = Math.max(120, Math.min(220, Math.floor(innerHeight - top - chrome)));
}

function rolling(xs, k) {
  return xs.map((_, i) => { const w = xs.slice(Math.max(0, i - k + 1), i + 1).filter(v => v != null); return w.length ? w.reduce((a, b) => a + b, 0) / w.length : null; });
}
