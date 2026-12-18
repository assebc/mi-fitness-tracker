// Shared state, formatting helpers, activity types and page routing.
const DATA = /*__DATA__*/null;
const $ = (s, el = document) => el.querySelector(s);
const NS = "http://www.w3.org/2000/svg";
const fmtPace = s => s == null ? "–" : `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`;
const fmtDate = ds => new Date(ds + "T00:00").toLocaleDateString(undefined, { month: "short", day: "numeric" });
const mean = xs => { xs = xs.filter(x => x != null); return xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null; };
const css = v => getComputedStyle(document.documentElement).getPropertyValue(v).trim();

// Activity types: fixed order = fixed categorical colour slot (never re-assigned by filters)
const TYPES = {
  run:      { label: "Run",       icon: "🏃", color: "--s1" },
  trail:    { label: "Trail run", icon: "⛰️", color: "--s2" },
  swim:     { label: "Swim",      icon: "🏊", color: "--s3" },
  cycling:  { label: "Cycling",   icon: "🚴", color: "--s7" },
  hybrid:   { label: "Hybrid",    icon: "🏋️", color: "--s4" },
  padel:    { label: "Padel",     icon: "🎾", color: "--s5" },
  football: { label: "Football",  icon: "⚽", color: "--s6" },
  walk:     { label: "Walk",      icon: "🚶", color: "--s0" },
  other:    { label: "Other",     icon: "•",  color: "--s0" },
};
// Types added via ACTIVITY_CODES that aren't listed above get a generic icon and their name as label
const T = k => TYPES[k] || { label: k ? k[0].toUpperCase() + k.slice(1).replace(/_/g, " ") : "Other", icon: "🏅", color: "--s0" };
const icon = (k, sm) => `<span class="icon${sm ? " sm" : ""}" style="--c:var(${T(k).color})" role="img" aria-label="${T(k).label}"><i>${T(k).icon}</i></span>`;
const fmtDur = m => { const h = Math.floor(m / 60), mm = Math.round(m % 60); return h ? `${h}h ${String(mm).padStart(2, "0")}m` : `${mm}m`; };
const SHOWN = new Set(["run", "trail", "swim", "cycling", "hybrid", "padel", "football"]);  // walks & other off by default

let DAYS = 90;
const VIEWS = ["overview", "activities", "calendar"];
const view = () => VIEWS.includes(location.hash.slice(1)) ? location.hash.slice(1) : "overview";
function render() {
  const v = view();
  VIEWS.forEach(n => { $("#view-" + n).hidden = n !== v; });
  document.querySelectorAll(".tabs a").forEach(a => a.toggleAttribute("aria-current", false) || (a.dataset.view === v && a.setAttribute("aria-current", "page")));
  if (!DATA) return;
  v === "activities" ? renderActivities() : v === "calendar" ? renderCalendar() : renderOverview();
}

// Local calendar date as YYYY-MM-DD (toISOString would convert to UTC and can shift the day)
const ymd = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const addDays = (ds, n) => { const d = new Date(ds + "T00:00"); d.setDate(d.getDate() + n); return ymd(d); };
function cutoffDate() { const c = new Date(); c.setDate(c.getDate() - DAYS + 1); return ymd(c); }

const esc = t => String(t).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);

// Zone colours: Z1 grey, Z2 green, Z3 yellow, Z4 orange, Z5 red (zone names are always shown too)
const ZONE_COLORS = ["#9c9c9c", "#0aac23", "#f2a600", "#f47230", "#ec4647"];
