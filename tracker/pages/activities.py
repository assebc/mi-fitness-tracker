"""Activities page: every workout, per-activity detail (splits, curves, zones, route)."""

from __future__ import annotations

import math
import statistics
from datetime import datetime, timezone

from tracker.core import ESTIMATE_KMH, RUN_TYPES, activity_type, athlete_config, load_domain, local_day


def from_workouts(wk, first, rhr_base, hr_max, profile):
    """Activities (every workout) and runs, plus training load (TRIMP) per day."""
    def trimp(w):
        dur = (w.get("duration_s") or 0) / 60
        hr = w.get("avg_hr_bpm")
        if not hr or not dur:
            return dur * 0.5  # no HR: modest default
        x = max(0.0, min(1.0, (hr - rhr_base) / max(1, hr_max - rhr_base)))
        return dur * x * 0.64 * math.exp(1.92 * x)  # Banister TRIMP

    load_by_day: dict[str, float] = {}
    # Personal walking stride (m/step) from GPS walks, for step-based estimates
    strides = [w["distance_m"] / w["steps"] for w in wk
               if activity_type(w) == "walk" and w.get("distance_m") and w.get("steps")]
    height = (profile or {}).get("height_cm")
    stride = statistics.median(strides) if strides else (height * 0.00415 if height else 0.75)

    # Distances entered by hand in athlete.json ("distances": {"YYYY-MM-DD HH:MM": km}), for
    # sessions the watch can't measure, such as indoor cycling read off the bike's display
    manual_km = {k.strip(): float(v) for k, v in (athlete_config().get("distances") or {}).items() if v}

    runs, activities = [], []
    for w in wk:
        ds = local_day(w).isoformat()
        if ds < first.isoformat():
            continue
        load = trimp(w)
        load_by_day[ds] = load_by_day.get(ds, 0) + load
        kind = activity_type(w)
        off = w.get("utc_offset_s")
        start = (datetime.fromtimestamp(w["start_epoch_s"] + off, tz=timezone.utc) if off is not None
                 else datetime.fromtimestamp(w["start_epoch_s"]))
        km = manual_km.get(f"{ds} {start:%H:%M}") or (w.get("distance_m") or 0) / 1000
        est = None
        if not km:
            if w.get("steps"):
                est = w["steps"] * stride / 1000
            elif kind in ESTIMATE_KMH and w.get("duration_s"):
                est = ESTIMATE_KMH[kind] * w["duration_s"] / 3600
        activities.append({"date": ds, "time": start.strftime("%H:%M"), "type": kind,
                           "km": round(km, 2) if km else None,
                           "km_est": round(est, 2) if est else None,
                           "min": round((w.get("duration_s") or 0) / 60, 1),
                           "hr": w.get("avg_hr_bpm"), "kcal": w.get("total_kcal") or w.get("active_kcal"),
                           "load": round(load), "code": w.get("source_sport_code"),
                           "id": str(w["start_epoch_s"]), "max_hr": w.get("max_hr_bpm"), "steps": w.get("steps")})
        if kind in RUN_TYPES and km and w.get("duration_s"):
            runs.append({"date": ds, "type": kind, "km": round(km, 2), "min": round(w["duration_s"] / 60, 1),
                         "pace": round(w["duration_s"] / km), "hr": w.get("avg_hr_bpm"),
                         "kcal": w.get("total_kcal") or w.get("active_kcal"), "load": round(load)})
    return runs, activities, load_by_day


def activity_details(activities, zone_info=None) -> dict:
    """Detail per activity id. Routes are left out unless athlete.json sets "show_routes": true,
    because a public page showing GPS routes reveals where you live and train."""
    cache = load_domain("details")
    show_routes = bool(athlete_config().get("show_routes"))
    out = {}
    for a in activities:
        d = cache.get(a["id"])
        if d and not d.get("none"):
            out[a["id"]] = {k: v for k, v in d.items() if k not in ("hr_hist", "source") and (k != "route" or show_routes)}
            out[a["id"]]["zone_s"] = zone_seconds(d.get("hr_hist"), zone_info)
    return out


def zone_seconds(hist: dict | None, zone_info: dict) -> list[int] | None:
    """Seconds spent in each HR zone (Z1-Z5) from a {bpm: seconds} histogram; below Z1 counts as Z1."""
    zs = (zone_info or {}).get("zones") or []
    if not hist or len(zs) != 5:
        return None
    out = [0] * 5
    for bpm, sec in hist.items():
        b = int(bpm)
        k = next((i for i in range(4, -1, -1) if b >= zs[i]["bpm"][0]), 0)
        out[k] += sec
    return out
