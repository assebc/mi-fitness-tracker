"""Header shown on every page: Strava profile, personal bests and heart-rate zones."""

from __future__ import annotations

import statistics
from datetime import date, timedelta

from tracker.core import athlete_config, fmt_pace, fmt_time, local_day


def athlete_info() -> dict:
    """Strava profile link, plus photo and name read from the profile's public preview tags."""
    url = (athlete_config().get("strava_url") or "").strip()
    if not url:
        return {}
    info = {"url": url}
    try:
        import re
        import urllib.request
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        html = urllib.request.urlopen(req, timeout=10).read(400_000).decode("utf-8", "replace")
        img = re.search(r'<meta[^>]+property="og:image"[^>]+content="([^"]+)"', html)
        title = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"', html)
        if img and img.group(1).startswith("https://"):
            info["image"] = img.group(1)
        if title:
            info["name"] = title.group(1).split("|")[0].strip()
    except Exception as exc:  # offline or Strava changed: keep just the link
        print(f"  strava: couldn't read profile ({type(exc).__name__})")
    return info


BEST_DISTANCES = [("5k", "5 km", 5.0), ("10k", "10 km", 10.0), ("half_marathon", "Half marathon", 21.0975),
                  ("marathon", "Marathon", 42.195), ("hyrox", "Hyrox", None), ("hyrox_doubles", "Hyrox doubles", None),
                  ("50k", "50 km", 50.0), ("100k", "100 km", 100.0), ("backyard", "Backyard", None)]


def personal_bests(runs) -> list[dict]:
    """Entered times from athlete.json win; otherwise the fastest run of about that distance.

    Mi Fitness stores whole workouts only (no best splits), so a mark is detected when a run
    is within -4%/+6% of the distance (GPS often measures races short); its time is scaled
    to the exact distance.
    """
    entered = athlete_config().get("personal_bests") or {}
    out = []
    for key, label, km in BEST_DISTANCES:
        manual = entered.get(key)
        if manual:
            out.append({"key": key, "label": label, "time": str(manual), "source": "manual"})
            continue
        best = None
        if km:
            for r in runs:
                if km * 0.96 <= r["km"] <= km * 1.06:
                    t = r["min"] * 60 * km / r["km"]
                    if best is None or t < best[0]:
                        best = (t, r["date"])
        out.append({"key": key, "label": label, "time": fmt_time(best[0]) if best else None,
                    "date": best[1] if best else None, "source": "auto" if best else None})
    return out


def zones(workouts, runs, rhr_base) -> dict:
    """Five heart-rate zones (heart-rate reserve / Karvonen) with estimated running paces.

    Max HR is the 98th percentile of workout max HR over the last year (robust to
    sensor spikes). Paces come from a linear fit of speed vs average HR over recent
    road/treadmill runs of 3 km+; zone pace = predicted pace at the zone's HR bounds.
    """
    year_ago = (date.today() - timedelta(days=365)).isoformat()
    peaks = sorted(w["max_hr_bpm"] for w in workouts if w.get("max_hr_bpm")
                   and local_day(w).isoformat() >= year_ago)
    hr_max = peaks[min(len(peaks) - 1, int(len(peaks) * 0.98))] if len(peaks) >= 10 else 190
    rest = rhr_base or 60
    bands = [("Z1", "Recovery", .50, .60), ("Z2", "Easy / aerobic", .60, .70), ("Z3", "Tempo", .70, .80),
             ("Z4", "Threshold", .80, .90), ("Z5", "VO2 max", .90, 1.0)]

    cutoff = (date.today() - timedelta(days=180)).isoformat()
    sample = [r for r in runs if r["type"] == "run" and r["km"] >= 3 and r["hr"] and r["date"] >= cutoff]
    fit = None
    if len(sample) >= 8:
        hr = [r["hr"] for r in sample]; sp = [3600 / r["pace"] for r in sample]  # km/h
        mh, ms = statistics.mean(hr), statistics.mean(sp)
        var = sum((h - mh) ** 2 for h in hr)
        if var:
            slope = sum((h - mh) * (v - ms) for h, v in zip(hr, sp)) / var
            if slope > 0:
                fit = (ms - slope * mh, slope, min(hr), max(hr))
    pace_at = lambda bpm: (3600 / (fit[0] + fit[1] * bpm)) if fit and fit[0] + fit[1] * bpm > 3 else None

    out = []
    for z, name, lo, hi in bands:
        b_lo, b_hi = round(rest + lo * (hr_max - rest)), round(rest + hi * (hr_max - rest))
        out.append({"zone": z, "name": name, "bpm": [b_lo, b_hi],
                    "pace": [fmt_pace(pace_at(b_lo)), fmt_pace(pace_at(b_hi))],  # slow, fast
                    "extrapolated": bool(fit) and (b_hi > fit[3] + 3 or b_lo < fit[2] - 3)})
    return {"hr_max": hr_max, "hr_rest": rest, "runs_used": len(sample), "zones": out, "has_pace": bool(fit)}
