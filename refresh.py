"""Pull Mi Fitness data from the Xiaomi cloud (via mifit) and rebuild dashboard.html.

Usage:
    .venv/bin/python refresh.py            # incremental: re-fetch the last 14 days
    .venv/bin/python refresh.py --days 365 # (re)fetch a longer history
    .venv/bin/python refresh.py --demo     # synthetic data, no login needed
    .venv/bin/python refresh.py --offline  # rebuild from the local cache only

Data is cached in ./data (one JSON file per domain, keyed by day or workout start)
and never leaves this machine. The login session lives in ~/.mifit (mifit's default).
"""

from __future__ import annotations

import argparse
import os
import json
import math
import random
import statistics
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT = ROOT / "dashboard.html"
TEMPLATE = ROOT / "template.html"
ATHLETE = ROOT / "athlete.json"   # Strava link and personal bests (edit for your own dashboard)
DEMO_MARKER = DATA / ".demo"  # present while ./data holds synthetic demo data

# Activity types, mapped from Xiaomi's numeric sport codes (`source_sport_code` in
# data/workouts.json). Mi Fitness only stores the number, so check your own codes and
# override with the ACTIVITY_CODES environment variable in the same format.
# Types: run, trail, swim, hybrid, padel, football, walk (anything unmapped is "other").
# "run" and "trail" both count towards the running stats.
DEFAULT_ACTIVITY_CODES = "run:1,3;trail:5;swim:9;hybrid:7,8,309;padel:609;football:600;walk:2"
RUN_TYPES = {"run", "trail"}


def _parse_activity_codes(spec: str) -> dict[int, str]:
    codes: dict[int, str] = {}
    for part in spec.split(";"):
        if ":" not in part:
            continue
        kind, nums = part.split(":", 1)
        for n in nums.split(","):
            if n.strip():
                codes[int(n)] = kind.strip().lower()
    return codes


ACTIVITY_CODES = _parse_activity_codes(os.environ.get("ACTIVITY_CODES", "").strip() or DEFAULT_ACTIVITY_CODES)


# Estimated distance for sessions without GPS. A workout with steps uses your own
# stride length (from GPS walks); otherwise a typical speed in km/h for the activity.
# Override or add sports with ESTIMATE_KMH, e.g. "padel:2.5,football:5,tennis:3".
# Rough recreational averages: padel covers about 2-3 km per match, football 4-6 km per hour.
DEFAULT_ESTIMATE_KMH = "padel:2.5,football:5"
ESTIMATE_KMH = {k.strip().lower(): float(v) for k, v in
                (p.split(":", 1) for p in (os.environ.get("ESTIMATE_KMH", "").strip() or DEFAULT_ESTIMATE_KMH).split(",") if ":" in p)}


# Weekly running plan: weekday -> session (easy, intervals, tempo, long). Override with
# PLAN, e.g. "tue:easy,thu:intervals,sun:long".
DEFAULT_PLAN = "mon:easy,wed:intervals,sat:long"
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
PLAN = [(WEEKDAYS.index(d.strip().lower()[:3]), kind.strip().lower())
        for d, kind in (p.split(":", 1) for p in (os.environ.get("PLAN", "").strip() or DEFAULT_PLAN).split(",") if ":" in p)
        if d.strip().lower()[:3] in WEEKDAYS]
# Sports whose estimated distance counts towards the weekly total (running done during play)
SPORT_TYPES_IN_TOTAL = {"padel", "football"} | (set(ESTIMATE_KMH) - {"walk", "swim"})


def activity_type(w: dict) -> str:
    return ACTIVITY_CODES.get(w.get("source_sport_code")) or ("run" if w.get("sport") == "running" else "other")

# Mi Fitness regional server holding your data. mifit can't always tell the region
# at login and then falls back to "cn", which returns nothing for non-China accounts.
# By default the right region is detected automatically (and saved in the session).
# To force one, set the MIFIT_REGION environment variable: de (Europe), sg, us, ru,
# i2 (India) or cn.
REGION = os.environ.get("MIFIT_REGION", "").strip().lower() or None

# How far back to fetch on the first run, and how much history the dashboard keeps.
HISTORY_DAYS = 730

DAILY_DOMAINS = ["steps", "activity_daily", "heart_rate_daily", "sleep", "stress_daily", "spo2_daily"]


# ---------------------------------------------------------------- fetching

def _key(domain: str, rec: dict) -> str:
    if domain == "workouts":
        return str(rec["start_epoch_s"])
    return rec["date"]


def _load(domain: str) -> dict:
    p = DATA / f"{domain}.json"
    return json.loads(p.read_text()) if p.exists() else {}


def _save(domain: str, rows: dict) -> None:
    DATA.mkdir(exist_ok=True)
    (DATA / f"{domain}.json").write_text(json.dumps(rows, indent=1, sort_keys=True))


def fetch(days: int) -> None:
    from mifit import MiFit, AuthError
    from mifit.jsonsafe import plain

    try:
        client = MiFit()
    except AuthError:
        sys.exit("Not logged in. Run:  .venv/bin/mifit login   (scan the QR code with the Mi Fitness app)")

    region = REGION or detect_region(client)
    if region and region != client.session.region:
        import dataclasses
        from mifit.auth.session import save_session
        save_session(dataclasses.replace(client.session, region=region))
        print(f"  session region set to {region!r} (was {client.session.region!r})")
        client = MiFit()

    if DEMO_MARKER.exists():  # logged in: replace the synthetic demo data with real data
        for name in DAILY_DOMAINS + ["workouts", "profile"]:
            (DATA / f"{name}.json").unlink(missing_ok=True)
        DEMO_MARKER.unlink()

    start = (date.today() - timedelta(days=days - 1)).isoformat()
    end = date.today().isoformat()
    failed = 0
    for domain in DAILY_DOMAINS + ["workouts"]:
        cache = _load(domain)
        n = 0
        try:
            for _chunk, result in client.read_chunks(domain, start, end):
                for rec in result.records:
                    row = plain(rec)
                    if domain == "sleep":
                        row.pop("sessions", None)  # stage-level detail not needed
                    cache[_key(domain, row)] = row
                    n += 1
        except Exception as exc:  # keep going with the other domains
            print(f"  {domain}: failed ({type(exc).__name__}: {exc})")
            failed += 1
            continue
        _save(domain, cache)
        print(f"  {domain}: {n} records")
    if failed == len(DAILY_DOMAINS) + 1:
        sys.exit("Every fetch failed (expired login? Run `mifit login` again). Dashboard not rebuilt.")

    fetch_details(client)

    try:
        prof = plain(client.profile().records[0])
        DATA.mkdir(exist_ok=True)
        (DATA / "profile.json").write_text(json.dumps(prof, indent=1))
    except Exception as exc:
        print(f"  profile: failed ({type(exc).__name__})")


# Per-activity detail from the workout's files: the per-second record (heart rate, distance, pace,
# cadence, stride) and the GPS track. Each workout costs up to 3 requests, so at most DETAIL_BACKFILL
# new ones are read per refresh and the cache fills over time. Only outdoor runs have these files.
DETAIL_CODES = {1, 5}
DETAIL_BACKFILL = int(os.environ.get("DETAIL_BACKFILL", "30"))


def _enable_record_v5() -> None:
    """Teach mifit (0.4.0) to read outdoor-run record files of format version 5.

    mifit ships the v5 point fields (its RUN_FIELDS table already covers them) but only enables v8,
    whose segment header is 27 bytes. In v5 the header is 17 bytes: initial altitude (f32), point
    count (u32), resume time stamp (u32), segment info (u8) and the segment's distance in metres (u32).
    Checked against a real file: steps, distance, max HR and file length all match the watch summary.
    """
    from mifit.fds import layouts
    from mifit.fds.ids import RECORD
    segment = (("initialAltitude", "<f"), ("recordCount", "<I"), ("resumeTimestamp", "<I"),
               ("segmentInfo", "<B"), ("totalDistance", "<I"))
    layouts.LAYOUTS.setdefault((22, RECORD, 5), layouts.RecordLayout(layouts.RUN_FIELDS, segment))


def _haversine(a, b) -> float:
    from math import radians, sin, cos, asin, sqrt
    la1, lo1, la2, lo2 = map(radians, (a[0], a[1], b[0], b[1]))
    h = sin((la2 - la1) / 2) ** 2 + cos(la1) * cos(la2) * sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371000 * asin(sqrt(h))


def _distance_series(samples, track, recorded_m):
    """[(elapsed_s, metres, sample_or_None)] from the record (preferred) or the GPS track."""
    if samples:  # one sample per moving second, so the index is moving time (pauses excluded)
        out = [(i, s.get("distance_m") or 0.0, s) for i, s in enumerate(samples)]
        if out[-1][1] > 300:
            return out
    pts = [(p["latitude_deg"], p["longitude_deg"], p["epoch_s"]) for p in track or []
           if p.get("latitude_deg") is not None and p.get("epoch_s") is not None]
    if len(pts) < 20:
        return None
    cum = [0.0]
    for a, b in zip(pts, pts[1:]):
        step = _haversine(a, b)
        cum.append(cum[-1] + (step if step < 100 else 0))   # drop GPS jumps
    if cum[-1] < 300:
        return None
    k = (recorded_m / cum[-1]) if recorded_m else 1.0       # match the watch's distance
    return [(p[2] - pts[0][2], c * k, None) for p, c in zip(pts, cum)]


def derive_detail(samples, track, recorded_m) -> dict | None:
    """Splits per km, pace/HR curves, HR histogram, cadence/stride and a downsampled route."""
    series = _distance_series(samples, track, recorded_m)
    if not series:
        return None
    ts = [x[0] for x in series]; ds = [x[1] for x in series]

    def idx_at(dist):
        lo, hi = 0, len(ds) - 1
        while lo < hi:
            mid = (lo + hi) // 2
            if ds[mid] < dist: lo = mid + 1
            else: hi = mid
        return lo

    def time_at(dist):
        i = max(1, idx_at(dist))
        d0, d1 = ds[i - 1], ds[i]
        f = 0 if d1 == d0 else (dist - d0) / (d1 - d0)
        return ts[i - 1] + f * (ts[i] - ts[i - 1])

    def avg(vals):
        vals = [v for v in vals if v]
        return round(sum(vals) / len(vals)) if vals else None

    splits, prev_t, prev_i, km = [], 0.0, 0, 1
    marks = [k * 1000 for k in range(1, int(ds[-1] // 1000) + 1)]
    if ds[-1] - len(marks) * 1000 >= 100:
        marks.append(ds[-1])
    for m in marks:
        t = time_at(m) if m < ds[-1] else ts[-1]
        i = idx_at(m)
        chunk = [x[2] for x in series[prev_i:i + 1] if x[2]]
        splits.append({"km": round(m / 1000, 2), "sec": round(t - prev_t),
                       "hr": avg([c.get("heart_rate_bpm") for c in chunk]),
                       "cad": avg([c.get("cadence_spm") for c in chunk]),
                       **({"partial": True} if m % 1000 else {})})
        prev_t, prev_i = t, i

    step = max(100, ds[-1] / 120)          # curves: ~120 points; pace over a 400 m window
    curve, d = [], step
    while d <= ds[-1]:
        lo_d = max(0, d - 400)
        dt_ = time_at(d) - time_at(lo_d)
        i0, i1 = idx_at(lo_d), idx_at(d)
        hr = avg([x[2].get("heart_rate_bpm") for x in series[i0:i1 + 1] if x[2]])
        if d - lo_d > 50 and dt_ > 0:
            curve.append([round(d / 1000, 2), round(dt_ / ((d - lo_d) / 1000)), hr])
        d += step

    hist, cads = {}, []
    for s in samples or []:
        if s.get("heart_rate_bpm"):
            hist[s["heart_rate_bpm"]] = hist.get(s["heart_rate_bpm"], 0) + 1
        if s.get("cadence_spm"): cads.append(s["cadence_spm"])
    pts = [(p["latitude_deg"], p["longitude_deg"]) for p in track or [] if p.get("latitude_deg") is not None]
    every = max(1, len(pts) // 300)
    return {"splits": splits, "curve": curve, "hr_hist": hist or None,
            "cadence": avg(cads), "moving_s": round(ts[-1]),
            "route": [[round(a, 5), round(b, 5)] for a, b in pts[::every]] or None,
            "source": "record" if samples and series[0][2] is not None else "gps"}


def fetch_details(client) -> None:
    from mifit.jsonsafe import plain
    _enable_record_v5()
    details = _load("details")
    todo = sorted((w for w in _load("workouts").values()
                   if w.get("source_sport_code") in DETAIL_CODES and w.get("distance_m")
                   and str(w["start_epoch_s"]) not in details),
                  key=lambda w: -w["start_epoch_s"])[:DETAIL_BACKFILL]
    got = 0
    for w in todo:
        key = str(w["start_epoch_s"])
        try:
            res = client.workout_detail(w["start_epoch_s"], w["start_epoch_s"], track=True)
            rec = next((r for r in map(plain, res.records)
                        if (r.get("workout") or {}).get("start_epoch_s") == w["start_epoch_s"]), None)
            det = derive_detail(rec.get("samples"), rec.get("track"), w.get("distance_m")) if rec else None
            details[key] = det or {"none": True}
            got += bool(det)
        except Exception as exc:  # transient: try again next refresh
            print(f"  detail {key}: failed ({type(exc).__name__})")
    if todo:
        _save("details", details)
    print(f"  activity details: {got} new ({len(todo)} tried, {len(details)} cached)")


def detect_region(client) -> str | None:
    """Return the region whose server has recent data, trying the session's own first."""
    import dataclasses
    from mifit import MiFit
    from mifit.region import COUNTRY_CODE_TO_REGION

    start = (date.today() - timedelta(days=60)).isoformat()
    end = date.today().isoformat()
    current = client.session.region
    for region in [current] + sorted(set(COUNTRY_CODE_TO_REGION.values()) - {current}):
        try:
            # the session's own region uses the real client, so an expired token gets renewed
            probe = client if region == current else MiFit(dataclasses.replace(client.session, region=region), auto_renew=False)
            if probe.steps(start, end).records:
                return region
        except Exception:
            continue
    print("  warning: no region returned data for the last 60 days; keeping", repr(current))
    return None


# ---------------------------------------------------------------- demo data

def make_demo(days: int = 180) -> None:
    rnd = random.Random(7)
    today = date.today()
    steps, act, hr, sleep, stress, spo2, workouts = {}, {}, {}, {}, {}, {}, {}
    fitness = 0.0
    for i in range(days):
        d = today - timedelta(days=days - 1 - i)
        ds = d.isoformat()
        ep = int(datetime(d.year, d.month, d.day).timestamp())
        fitness = min(1.0, fitness + 0.006)
        st = int(rnd.gauss(8500, 2500))
        steps[ds] = {"date": ds, "steps": max(st, 1500), "distance_m": int(st * 0.75), "step_calories": st // 25, "epoch_s": ep}
        act[ds] = {"date": ds, "epoch_s": ep, "activity_count": rnd.randint(1, 6), "activity_min": rnd.randint(15, 90), "active_kcal": rnd.randint(250, 750)}
        rest = round(62 - 6 * fitness + rnd.gauss(0, 1.5) + (4 if i > days - 4 else 0))
        hr[ds] = {"date": ds, "epoch_s": ep, "avg_bpm": rest + 14, "max_bpm": rest + 100, "min_bpm": rest - 4, "resting_bpm": rest}
        asleep = int(rnd.gauss(420, 40)) - (60 if i > days - 4 else 0)
        sleep[ds] = {"date": ds, "epoch_s": ep, "asleep_min": asleep, "deep_min": int(asleep * .18), "light_min": int(asleep * .55), "rem_min": int(asleep * .22), "awake_min": rnd.randint(5, 40), "avg_hr_bpm": rest + 2, "min_hr_bpm": rest - 5, "max_hr_bpm": rest + 20}
        s = rnd.randint(20, 45)
        stress[ds] = {"date": ds, "epoch_s": ep, "avg_stress_level": s, "max_stress_level": s + 40, "min_stress_level": 5, "relaxed_min": 300, "mild_min": 200, "moderate_min": 60, "severe_min": 5}
        spo2[ds] = {"date": ds, "epoch_s": ep, "avg_pct": rnd.randint(95, 99)}
        if d.weekday() in (1, 3, 6) and rnd.random() < 0.85:
            km = (12 + rnd.uniform(0, 6)) if d.weekday() == 6 else rnd.uniform(4.5, 8)
            pace = 360 - 35 * fitness + rnd.gauss(0, 10)  # s/km
            start = ep + 7 * 3600
            dur = int(km * pace)
            workouts[str(start)] = {"start_epoch_s": start, "end_epoch_s": start + dur, "utc_offset_s": 0, "sport": "running", "source_sport_code": 1, "duration_s": dur, "distance_m": int(km * 1000), "active_kcal": int(km * 65), "total_kcal": int(km * 75), "avg_hr_bpm": int(150 + rnd.gauss(0, 6) + (6 if km > 11 else 0)), "max_hr_bpm": 178, "steps": int(km * 1300)}
        if d.weekday() == 4 and rnd.random() < 0.6:
            start = ep + 18 * 3600
            workouts[str(start)] = {"start_epoch_s": start, "end_epoch_s": start + 3000, "utc_offset_s": 0, "sport": "strength_training", "source_sport_code": 308, "duration_s": 3000, "distance_m": None, "active_kcal": 280, "total_kcal": 330, "avg_hr_bpm": 118, "max_hr_bpm": 150, "steps": None}
    for name, rows in [("steps", steps), ("activity_daily", act), ("heart_rate_daily", hr), ("sleep", sleep), ("stress_daily", stress), ("spo2_daily", spo2), ("workouts", workouts)]:
        _save(name, rows)
    DEMO_MARKER.touch()
    (DATA / "profile.json").write_text(json.dumps({"height_cm": 178, "weight_kg": 74, "step_goal": 8000, "calorie_goal_kcal": 450, "activity_goal_min": 30}))


# ---------------------------------------------------------------- analysis

def _mean(xs):
    xs = [x for x in xs if x is not None]
    return statistics.mean(xs) if xs else None


def _local_day(w: dict) -> date:
    off = w.get("utc_offset_s")
    if off is None:
        return datetime.fromtimestamp(w["start_epoch_s"]).date()
    return datetime.fromtimestamp(w["start_epoch_s"] + off, tz=timezone.utc).date()


def analyse() -> dict:
    daily = {d: _load(d) for d in DAILY_DOMAINS}
    wk = sorted(_load("workouts").values(), key=lambda w: w["start_epoch_s"])
    prof_p = DATA / "profile.json"
    profile = json.loads(prof_p.read_text()) if prof_p.exists() else {}
    if not wk and not any(daily.values()):
        sys.exit("No data in ./data yet. Run refresh.py (after logging in) or refresh.py --demo.")

    today = date.today()
    all_days = [d for dom in daily.values() for d in dom] + [_local_day(w).isoformat() for w in wk]
    first = min(date.fromisoformat(d) for d in all_days)
    first = max(first, today - timedelta(days=HISTORY_DAYS))
    days = [(first + timedelta(days=i)) for i in range((today - first).days + 1)]

    # Resting HR baseline and max HR estimate, used for training load (TRIMP).
    rhr_vals = [r["resting_bpm"] for r in daily["heart_rate_daily"].values() if r.get("resting_bpm")]
    rhr_base = statistics.median(rhr_vals) if rhr_vals else 60
    hr_max = max([w["max_hr_bpm"] for w in wk if w.get("max_hr_bpm")] + [185])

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

    runs, activities = [], []
    for w in wk:
        ds = _local_day(w).isoformat()
        if ds < first.isoformat():
            continue
        load = trimp(w)
        load_by_day[ds] = load_by_day.get(ds, 0) + load
        kind = activity_type(w)
        off = w.get("utc_offset_s")
        start = (datetime.fromtimestamp(w["start_epoch_s"] + off, tz=timezone.utc) if off is not None
                 else datetime.fromtimestamp(w["start_epoch_s"]))
        km = (w.get("distance_m") or 0) / 1000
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

    series = []
    acute = chronic = 0.0
    for d in days:
        ds = d.isoformat()
        L = load_by_day.get(ds, 0.0)
        acute += (L - acute) / 7      # exponentially weighted 7-day load
        chronic += (L - chronic) / 28  # 28-day
        g = lambda dom, f: (daily[dom].get(ds) or {}).get(f)
        series.append({"date": ds, "steps": g("steps", "steps"), "active_min": g("activity_daily", "activity_min"),
                       "rhr": g("heart_rate_daily", "resting_bpm"), "sleep_min": g("sleep", "asleep_min"),
                       "deep_min": g("sleep", "deep_min"), "stress": g("stress_daily", "avg_stress_level"),
                       "load": round(L, 1), "acute": round(acute, 1), "chronic": round(chronic, 1)})

    # Weekly summary (Mon-start weeks): run km, plus estimated km from sports (padel, football...)
    def empty_week(ws):
        return {"week": ws, "km": 0.0, "runs": 0, "longest": 0.0, "sport_km": 0.0, "total_km": 0.0}
    weeks: dict[str, dict] = {}
    week_of = lambda ds: (date.fromisoformat(ds) - timedelta(days=date.fromisoformat(ds).weekday())).isoformat()
    for r in runs:
        b = weeks.setdefault(week_of(r["date"]), empty_week(week_of(r["date"])))
        b["km"] = round(b["km"] + r["km"], 2); b["runs"] += 1; b["longest"] = max(b["longest"], r["km"])
    for a in activities:
        if a["type"] in SPORT_TYPES_IN_TOTAL and a.get("km_est"):
            b = weeks.setdefault(week_of(a["date"]), empty_week(week_of(a["date"])))
            b["sport_km"] = round(b["sport_km"] + a["km_est"], 2)
    for b in weeks.values():
        b["total_km"] = round(b["km"] + b["sport_km"], 2)
    week_list = []
    d0 = first - timedelta(days=first.weekday())
    while d0 <= today:
        week_list.append(weeks.get(d0.isoformat(), empty_week(d0.isoformat())))
        d0 += timedelta(days=7)

    zone_info = zones(wk, runs, rhr_base)
    suggestions = suggest(series, runs, week_list, profile, rhr_base, activities)
    fatigued = any(x.get("fatigue") for x in suggestions)
    plan = weekly_plan(week_list, runs, activities, zone_info, fatigued)
    race_list = races()
    future = training_plan(plan, runs, activities, zone_info, race_list)

    return {"generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "profile": profile,
            "demo": DEMO_MARKER.exists(),
            "rhr_baseline": rhr_base, "series": series, "runs": runs, "weeks": week_list,
            "activities": activities, "zones": zone_info, "plan": plan,
            "athlete": athlete_info(), "bests": personal_bests(runs), "races": race_list, "training_plan": future,
            "suggestions": suggestions, "details": activity_details(activities, zone_info)}


def activity_details(activities, zone_info=None) -> dict:
    """Detail per activity id. Routes are left out unless athlete.json sets "show_routes": true,
    because a public page showing GPS routes reveals where you live and train."""
    cache = _load("details")
    show_routes = bool(_athlete_config().get("show_routes"))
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


def _athlete_config() -> dict:
    try:
        return json.loads(ATHLETE.read_text())
    except (OSError, ValueError):
        return {}


RACE_TYPES = {"road", "trail", "ultra", "hyrox", "backyard", "triathlon", "other"}


def races() -> list[dict]:
    """Planned races from athlete.json "races", sorted by date. Rows without a valid date are skipped."""
    out = []
    for r in _athlete_config().get("races") or []:
        try:
            d = date.fromisoformat(str(r.get("date", ""))[:10])
        except ValueError:
            print(f"  race skipped (date must be YYYY-MM-DD): {r.get('name')!r}")
            continue
        kind = str(r.get("type") or "road").lower()
        out.append({"date": d.isoformat(), "time": r.get("time"), "name": str(r.get("name") or "Race"),
                    "distance": r.get("distance"), "type": kind if kind in RACE_TYPES else "other",
                    "location": r.get("location"), "goal": r.get("goal"), "url": r.get("url"),
                    "priority": str(r.get("priority") or "B").upper()[:1]})
    return sorted(out, key=lambda r: r["date"])


def athlete_info() -> dict:
    """Strava profile link, plus photo and name read from the profile's public preview tags."""
    url = (_athlete_config().get("strava_url") or "").strip()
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


def _fmt_time(sec: float) -> str:
    sec = round(sec)
    h, m, s_ = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02d}:{s_:02d}" if h else f"{m}:{s_:02d}"


def personal_bests(runs) -> list[dict]:
    """Entered times from athlete.json win; otherwise the fastest run of about that distance.

    Mi Fitness stores whole workouts only (no best splits), so a mark is detected when a run
    is within -4%/+6% of the distance (GPS often measures races short); its time is scaled
    to the exact distance.
    """
    entered = _athlete_config().get("personal_bests") or {}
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
        out.append({"key": key, "label": label, "time": _fmt_time(best[0]) if best else None,
                    "date": best[1] if best else None, "source": "auto" if best else None})
    return out


def _fmt_pace(sec_per_km: float | None) -> str | None:
    if not sec_per_km:
        return None
    sec_per_km = round(sec_per_km)
    return f"{sec_per_km // 60}:{sec_per_km % 60:02d}"


def zones(workouts, runs, rhr_base) -> dict:
    """Five heart-rate zones (heart-rate reserve / Karvonen) with estimated running paces.

    Max HR is the 98th percentile of workout max HR over the last year (robust to
    sensor spikes). Paces come from a linear fit of speed vs average HR over recent
    road/treadmill runs of 3 km+; zone pace = predicted pace at the zone's HR bounds.
    """
    year_ago = (date.today() - timedelta(days=365)).isoformat()
    peaks = sorted(w["max_hr_bpm"] for w in workouts if w.get("max_hr_bpm")
                   and _local_day(w).isoformat() >= year_ago)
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
                    "pace": [_fmt_pace(pace_at(b_lo)), _fmt_pace(pace_at(b_hi))],  # slow, fast
                    "extrapolated": bool(fit) and (b_hi > fit[3] + 3 or b_lo < fit[2] - 3)})
    return {"hr_max": hr_max, "hr_rest": rest, "runs_used": len(sample), "zones": out, "has_pace": bool(fit)}


def describe_session(kind: str, km: float, zone_info: dict) -> str:
    zs = {z["zone"]: z for z in zone_info["zones"]}

    def pace_range(z):
        p = zs[z]["pace"]
        return f"{p[1]}-{p[0]}/km" if p[0] and p[1] else None

    z2, z3, z4 = pace_range("Z2"), pace_range("Z3"), pace_range("Z4")
    b = lambda z: f"{zs[z]['bpm'][0]}-{zs[z]['bpm'][1]} bpm"
    if kind == "easy":
        return f"Easy, conversational. Z2: {b('Z2')}" + (f", {z2}" if z2 else "")
    if kind == "strides":
        return f"Easy Z2 ({b('Z2')}), then 6 x 20 s relaxed strides with full walk-back recovery."
    if kind == "long":
        return f"Steady Z2 ({b('Z2')}" + (f", {z2}" if z2 else "") + "). Fuel if over 90 min."
    if kind == "tempo":
        return f"2 km easy, {max(2, round(km - 4))} km at Z3 ({b('Z3')}" + (f", {z3}" if z3 else "") + "), 2 km easy."
    if kind == "intervals":
        reps = max(3, min(8, round((km - 3) / 1.2)))
        return (f"1.5 km warm-up, {reps} x 800 m at Z4 ({b('Z4')}" + (f", {z4}" if z4 else "") +
                ") with 400 m jog recoveries, 1 km cool-down.")
    if kind == "race_pace":
        return (f"2 km easy, {max(2, round(km - 4))} km at goal race effort (Z3 top / Z4 bottom, "
                f"{zs['Z3']['bpm'][1] - 4}-{zs['Z4']['bpm'][0] + 4} bpm), 2 km easy.")
    if kind == "sharpen":
        return f"2 km easy, 4 x 400 m at Z4 ({b('Z4')}) with 400 m jogs, 1-2 km easy. Short and crisp."
    return ""


def regular_sport_days(activities) -> dict[int, str]:
    """Weekday -> sport played on it at least 3 times in the last 8 weeks."""
    today = date.today()
    recent = [a for a in activities if (today - date.fromisoformat(a["date"])).days <= 56 and a["type"] in SPORT_TYPES_IN_TOTAL]
    out = {}
    for wd in range(7):
        kinds_on = [a["type"] for a in recent if date.fromisoformat(a["date"]).weekday() == wd]
        if len(kinds_on) >= 3:
            out[wd] = max(set(kinds_on), key=kinds_on.count)
    return out


def gym_days() -> dict[int, str]:
    return {WEEKDAYS.index(k.strip().lower()[:3]): v for k, v in (_athlete_config().get("gym_plan") or {}).items()
            if k.strip().lower()[:3] in WEEKDAYS and v}


def race_km(race: dict) -> float:
    """Running distance of a race in km, from its "distance" text or a default for its type."""
    import re
    m = re.search(r"([\d.,]+)\s*(km|k|mi|m)?\b", str(race.get("distance") or "").lower())
    if m and race.get("type") != "backyard":
        v = float(m.group(1).replace(",", "."))
        unit = m.group(2) or "km"
        v = v * 1.609 if unit == "mi" else v / 1000 if unit == "m" and v > 100 else v
        if 1 <= v <= 400:
            return v
    return {"hyrox": 8, "backyard": 60, "ultra": 50, "trail": 25, "triathlon": 10}.get(race.get("type"), 21.1)


def _peak_long(km: float, kind: str) -> float:
    if kind == "hyrox":
        return 14
    for limit, long in ((5, 10), (10, 14), (21.1, 19), (30, 24), (42.2, 32)):
        if km <= limit:
            return long
    return 35


# Longest sensible single session per kind (km); the weekly volume is capped by what the run days can hold
SESSION_MAX = {"easy": 12, "strides": 10, "intervals": 12, "tempo": 14, "race_pace": 16, "sharpen": 9}


def _taper_weeks(km: float) -> int:
    return 1 if km <= 10 else 2 if km <= 25 else 3


def training_plan(weekly, runs, activities, zone_info, race_list) -> dict:
    """Future sessions, week by week, toward the planned races and objectives in athlete.json.

    Periodised per A race (or the next B race when there is no A race): base -> build -> peak ->
    taper -> race week, then recovery after long races. Weekly running volume starts from this
    week's plan and grows at most 8 %/week with every 4th week lighter; the long run grows toward a
    peak suited to the race. B races get a lighter week and replace that week's long run; C races
    are run as training. Without races or objectives it plans 8 maintenance weeks. Rebuilt on every
    refresh, so changing races or objectives reshapes it.
    """
    today = date.today()
    this_monday = today - timedelta(days=today.weekday())
    cfg = _athlete_config()
    objectives = []
    for o in cfg.get("objectives") or []:
        try:
            objectives.append({**o, "by": date.fromisoformat(str(o.get("by"))[:10])})
        except ValueError:
            pass
    races_d = [{**r, "d": date.fromisoformat(r["date"]), "km": race_km(r)} for r in race_list
               if r["date"] > today.isoformat()]
    goals = [r for r in races_d if r["priority"] == "A"] or [r for r in races_d if r["priority"] == "B"]
    last = max([r["d"] + timedelta(weeks=2) for r in races_d] + [o["by"] for o in objectives]
               + [this_monday + timedelta(weeks=8)])
    n_weeks = min(60, (last - this_monday).days // 7 + 1)

    vol = max(weekly["run_target"], 10.0)
    recent_long = max([r["km"] for r in runs if (today - date.fromisoformat(r["date"])).days <= 42 and r["km"] < 42] or [8])
    long_now = min(recent_long, vol * 0.5)
    kinds = [k for _, k in PLAN]
    weight = {"long": .45, "intervals": .25, "tempo": .25, "easy": .30}
    total_w = sum(weight.get(k, .3) for k in kinds) or 1
    sport_days, gym = regular_sport_days(activities), gym_days()

    weeks, days, block_week, recovery_left, peak_vol = [], [], 0, 0, vol
    for w in range(1, n_weeks):
        mon = this_monday + timedelta(weeks=w)
        sun = mon + timedelta(days=6)
        goal = next((g for g in goals if g["d"] >= mon), None)
        obj = next((o for o in objectives if o["by"] >= mon), None)
        week_races = [r for r in races_d if mon <= r["d"] <= sun]
        just_raced = [r for r in races_d if r["d"] < mon and (mon - r["d"]).days <= 14]
        if recovery_left == 0 and just_raced:
            r = max(just_raced, key=lambda r: r["d"])
            if (mon - r["d"]).days <= 7:
                recovery_left = 2 if r["km"] >= 42 else 1 if r["km"] >= 21 else 0
        if goal:
            to = (goal["d"] - mon).days // 7
            T = _taper_weeks(goal["km"])
            phase = "race" if to == 0 else "taper" if to < T else "peak" if to < T + 3 else "build" if to < T + 11 else "base"
            target_long = _peak_long(goal["km"], goal["type"])
        else:
            to, phase, target_long = None, "maintain", max(long_now, 10)
        if obj and obj.get("long_run_km"):
            target_long = max(target_long, float(obj["long_run_km"]))
        if recovery_left:
            phase, recovery_left = "recovery", recovery_left - 1

        # weekly volume and long run
        if phase in ("base", "build", "peak", "maintain"):
            block_week += 1
            cap = max(peak_vol, target_long / 0.42, float(obj["weekly_km"]) if obj and obj.get("weekly_km") else 0)
            room = target_long + sum(SESSION_MAX["tempo" if k in ("intervals", "tempo") else "easy"] for k in kinds if k != "long")
            cap = min(cap, room)          # 3 run days can't carry a 70 km week
            if phase == "maintain" and not (obj and obj.get("weekly_km")):
                cap = max(vol, weekly["run_target"])
            vol = min(vol * 1.08, cap) if vol < cap else vol
            peak_vol = max(peak_vol, vol)
            steps_left = max(1, (to - _taper_weeks(goal["km"]) - 1) if goal else 6)
            long_now = min(target_long, long_now + max(0.5, (target_long - long_now) / steps_left))
            deload = block_week % 4 == 0 and phase != "peak"
            week_vol, week_long = (vol * 0.8, long_now * 0.8) if deload else (vol, long_now)
        elif phase in ("taper", "race"):
            deload, factor = False, (0.75 if to >= 2 else 0.6 if to == 1 else 0.4)
            week_vol, week_long = peak_vol * factor, long_now * (0.7 if to >= 2 else 0.55 if to == 1 else 0)
        else:  # recovery
            deload, week_vol, week_long = False, max(10.0, min(peak_vol * 0.5, 25.0)), 0
            block_week = 0
        if any(r["priority"] == "B" for r in week_races) and phase not in ("race", "taper"):
            week_vol *= 0.85

        quality = {"base": "strides", "build": "intervals" if (goal and goal["km"] <= 10) or w % 2 else "tempo",
                   "peak": "intervals" if goal and goal["km"] <= 10 else "race_pace", "taper": "sharpen",
                   "race": "sharpen", "recovery": "easy", "maintain": "intervals" if w % 2 else "tempo"}[phase]
        planned_km = 0.0
        for wd in range(7):
            d = mon + timedelta(days=wd)
            race = next((r for r in week_races if r["d"] == d), None)
            slot = next((k for dd, k in PLAN if dd == wd), None)
            item = {"date": d.isoformat(), "phase": phase}
            if race:
                item.update(session="race", km=round(race["km"], 1), race=race["name"], priority=race["priority"],
                            detail=f"{race['name']} ({race.get('distance') or str(round(race['km'], 1)) + ' km'})"
                                   + (f" at {race['time']}" if race.get("time") else "")
                                   + (f" · goal {race['goal']}" if race.get("goal") else "")
                                   + (" · run it as a training race" if race["priority"] == "C" else ""))
            elif slot and not (week_races and (slot == "long" or (d < max(r["d"] for r in week_races)
                                                                    and (max(r["d"] for r in week_races) - d).days <= 1))):
                kind = {"intervals": quality, "tempo": quality}.get(slot, slot)
                if phase == "recovery" and kind == "long":
                    kind = "easy"
                if kind == "long" and week_long < 6:
                    kind = "easy"
                if kind == "long":
                    km = week_long
                else:
                    share = (week_vol - week_long) * weight.get(slot, .3) / max(.01, total_w - weight["long"] * kinds.count("long")) \
                        if week_long else week_vol * weight.get(slot, .3) / total_w
                    km = min(max(share, 5.0 if kind in ("intervals", "tempo", "race_pace") else 4.0),
                             8.0 if phase == "recovery" else SESSION_MAX.get(kind, 12))
                    if phase == "race":
                        km = min(km, 6.0)
                item.update(session=kind, km=round(km, 1), detail=describe_session(kind, km, zone_info))
                if kind == "long" and goal and goal["km"] > 42.2 and phase in ("build", "peak"):
                    item["detail"] += " Ultra block: add an easy back-to-back run the next day if you feel good."
            if wd in gym and phase not in ("race",) and not race:
                item["gym"] = gym[wd]
            if wd in sport_days and not race and phase not in ("race",):
                item["sport"] = sport_days[wd]
            if len(item) > 2:
                planned_km += item.get("km", 0) if item.get("session") != "race" else 0
                days.append(item)
        weeks.append({"week": mon.isoformat(), "phase": phase, "run_km": round(planned_km, 1),
                      "deload": deload, "goal": goal["name"] if goal else None, "weeks_to_goal": to})

    # this week's remaining sessions come from the weekly plan shown on Overview
    for it in weekly["days"]:
        if it["date"] > today.isoformat() and (it.get("session") or it.get("gym") or it.get("sport")):
            days.insert(0, {"date": it["date"], "phase": "current", "session": it.get("session"), "km": it.get("km"),
                            "detail": it.get("detail"), **({"race": it["race"], "priority": it["priority"]} if it.get("race") else {}), **({"gym": it["gym"]} if it.get("gym") else {}),
                            **({"sport": it["sport"]} if it.get("sport") else {})})
    days.sort(key=lambda d: d["date"])
    return {"weeks": weeks, "days": days, "goal": goals[0]["name"] if goals else None,
            "objectives": [{**o, "by": o["by"].isoformat()} for o in objectives]}


def weekly_plan(weeks, runs, activities, zone_info, fatigued) -> dict:
    """This week's sessions with target distances, sized from recent total weekly volume."""
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    prev4 = weeks[-5:-1] if len(weeks) >= 5 else weeks[:-1]
    base_total = _mean([w["total_km"] for w in prev4]) or 15.0
    sport_avg = _mean([w["sport_km"] for w in prev4]) or 0.0
    target_total = base_total * (0.9 if fatigued else 1.1)        # 10% rule; back off when fatigued
    run_target = max(target_total - sport_avg, 10.0)

    kinds = [k for _, k in PLAN]
    weight = {"long": .45, "intervals": .25, "tempo": .25, "easy": .30}
    total_w = sum(weight.get(k, .3) for k in kinds) or 1
    recent_long = max([r["km"] for r in runs if (today - date.fromisoformat(r["date"])).days <= 42 and r["km"] < 42] or [8])
    describe = lambda kind, km: describe_session(kind, km, zone_info)
    sport_days = regular_sport_days(activities)

    run_by_day = {}
    for r in runs:
        run_by_day[r["date"]] = run_by_day.get(r["date"], 0) + r["km"]
    gym_plan = gym_days()
    strength_days = {a["date"] for a in activities if a["type"] == "hybrid"}
    sport_logged = {(a["date"], a["type"]) for a in activities}

    week_races = {r["date"]: r for r in races() if monday.isoformat() <= r["date"] <= (monday + timedelta(days=6)).isoformat()}
    days = []
    for wd in range(7):
        ds = (monday + timedelta(days=wd)).isoformat()
        session = next((k for d, k in PLAN if d == wd), None)
        if ds in week_races or (session == "long" and week_races):
            session = None        # the race is this week's long effort
        item = {"date": ds, "weekday": WEEKDAYS[wd], "session": session, "sport": sport_days.get(wd),
                "done_km": round(run_by_day.get(ds, 0), 2) or None}
        if item["sport"]:
            item["sport_done"] = (ds, item["sport"]) in sport_logged
        if wd in gym_plan:
            item["gym"] = gym_plan[wd]
            item["gym_done"] = ds in strength_days
        race = week_races.get(ds)
        if race:
            item.update(session="race", km=round(race_km(race), 1), race=race["name"], priority=race["priority"],
                        detail=f"{race['name']}" + (f" at {race['time']}" if race.get("time") else "")
                               + (f" · goal {race['goal']}" if race.get("goal") else "")
                               + (" · a fun/training race: enjoy it, don't go all-out" if race["priority"] == "C" else ""))
            item["status"] = ("done" if (item["done_km"] or 0) >= 0.6 * item["km"] else "missed") if ds < today.isoformat() \
                else "today" if ds == today.isoformat() else "planned"
        elif session:
            km = run_target * weight.get(session, .3) / total_w
            if session == "long":
                km = min(km, recent_long * 1.1)
            km = max(km, 5.0 if session in ("intervals", "tempo") else 4.0)
            if fatigued and session in ("intervals", "tempo"):
                item["note"] = "Recovery markers are off: run it easy instead."
                session = item["session"] = "easy"
            item["km"] = round(km, 1)
            item["detail"] = describe(session, km)
            if ds < today.isoformat():
                item["status"] = "done" if (item["done_km"] or 0) >= 0.6 * km else "missed"
            else:
                item["status"] = "today" if ds == today.isoformat() else "planned"
        days.append(item)
    return {"week": monday.isoformat(), "target_total": round(target_total, 1), "run_target": round(run_target, 1),
            "sport_est": round(sport_avg, 1), "base_total": round(base_total, 1), "days": days}


def suggest(series, runs, weeks, profile, rhr_base, activities=()) -> list[dict]:
    """Rule-based training suggestions. Each: level (good/info/warn), title, detail."""
    out = []
    last7 = series[-7:]
    last3 = series[-3:]
    today = date.today()

    # Recovery: resting HR vs baseline, recent sleep
    rhr3 = _mean([s["rhr"] for s in last3])
    sleep3 = _mean([s["sleep_min"] for s in last3])
    sleep_base = _mean([s["sleep_min"] for s in series[-30:]])
    fatigued = False
    if rhr3 and rhr3 >= rhr_base + 5:
        fatigued = True
        out.append({"level": "warn", "fatigue": True, "title": "Resting HR is elevated",
                    "detail": f"Last 3 days avg {rhr3:.0f} bpm vs baseline {rhr_base:.0f}. Possible fatigue, illness or stress: keep today easy (rest or a 20-30 min Zone 1-2 jog)."})
    if sleep3 and sleep3 < 390:
        fatigued = True
        out.append({"level": "warn", "fatigue": True, "title": "Short on sleep",
                    "detail": f"Averaging {sleep3/60:.1f} h over the last 3 nights{f' (30-day avg {sleep_base/60:.1f} h)' if sleep_base else ''}. Skip intensity until you've had a 7 h+ night."})

    # Load balance: acute vs chronic
    a, c = series[-1]["acute"], series[-1]["chronic"]
    if c > 5:
        ratio = a / c
        if ratio > 1.5:
            out.append({"level": "warn", "title": f"Load spike (ratio {ratio:.2f})",
                        "detail": "Your 7-day load is well above your 4-week norm, which raises injury risk. Hold volume flat or cut 20-30% this week."})
        elif ratio > 1.3:
            out.append({"level": "info", "title": f"Load ramping up (ratio {ratio:.2f})",
                        "detail": "You're on the high side of a safe build. Make the next 2 runs easy."})
        elif ratio < 0.8:
            out.append({"level": "info", "title": f"Load below your norm (ratio {ratio:.2f})",
                        "detail": "If you're not deliberately tapering, there's room to add a run or extend your long run by 10-15 min."})
        else:
            out.append({"level": "good", "title": f"Load in the sweet spot (ratio {ratio:.2f})",
                        "detail": "Training load is steady relative to your fitness base. Keep the routine."})

    # Weekly volume progression (10% rule)
    if len(weeks) >= 5:
        this_wk, prev4 = weeks[-1], weeks[-5:-1]
        base = _mean([w["total_km"] for w in prev4]) or 0
        if base > 0:
            cap = base * 1.1
            out.append({"level": "info", "title": f"Weekly target: ~{cap:.0f} km max",
                        "detail": f"Last 4 weeks averaged {base:.1f} km including sports. This week so far: {this_wk['total_km']:.1f} km. Keep the weekly increase within about 10%."})
            longest = max(w["longest"] for w in prev4)
            if longest and longest > 0.45 * base:
                out.append({"level": "info", "title": "Long run is a big share of volume",
                            "detail": f"Your longest recent run ({longest:.1f} km) is over 45% of your weekly average. Add easy km on other days before lengthening it."})

    # Run frequency / gap
    if runs:
        last_run = date.fromisoformat(runs[-1]["date"])
        gap = (today - last_run).days
        if gap >= 5 and not fatigued:
            out.append({"level": "info", "title": f"{gap} days since your last run",
                        "detail": "Ease back in with an easy 30-40 min run before any intensity."})
        elif not fatigued and gap >= 1:
            recent = [r for r in runs if (today - date.fromisoformat(r["date"])).days <= 14]
            hard = [r for r in recent if r["load"] > 1.3 * (_mean([x["load"] for x in runs[-20:]]) or 1)]
            if not hard and len(recent) >= 3:
                out.append({"level": "good", "title": "Ready for a quality session",
                            "detail": "Recovery looks fine and you haven't had a hard run in 2 weeks. Try intervals (e.g. 5x3 min at 5k effort, 2 min jog) or a 20 min tempo."})
            else:
                out.append({"level": "good", "title": "Good day for an easy run",
                            "detail": "Recovery markers look normal. An easy, conversational-pace run keeps the aerobic base building."})

        # Pace / efficiency trend: pace per heartbeat, recent 4 weeks vs the 4 before
        def eff(rs):
            v = [(1000 / r["pace"]) * 60 / r["hr"] for r in rs if r["hr"]]  # metres per heartbeat
            return _mean(v)
        r_now = [r for r in runs if (today - date.fromisoformat(r["date"])).days <= 28]
        r_prev = [r for r in runs if 28 < (today - date.fromisoformat(r["date"])).days <= 56]
        e1, e0 = eff(r_now), eff(r_prev)
        if e1 and e0:
            ch = (e1 / e0 - 1) * 100
            if ch > 2:
                out.append({"level": "good", "title": f"Aerobic efficiency up {ch:.0f}%",
                            "detail": "You're covering more distance per heartbeat than a month ago: the base work is paying off."})
            elif ch < -3:
                out.append({"level": "info", "title": f"Aerobic efficiency down {abs(ch):.0f}%",
                            "detail": "Slower for the same heart rate than last month. Common with fatigue, heat or poor sleep. Prioritise easy volume and recovery."})
    else:
        out.append({"level": "info", "title": "No runs recorded yet",
                    "detail": "Start with 3 easy runs a week of 20-30 min (run/walk is fine) and build from there."})

    # Cross-training: strength/hybrid work supports running and reduces injury risk
    def days_since(kind):
        ds = [a["date"] for a in activities if a["type"] == kind]
        return (today - date.fromisoformat(max(ds))).days if ds else None
    hyb = days_since("hybrid")
    if hyb is not None and hyb > 14 and not fatigued:
        out.append({"level": "info", "title": f"No hybrid session in {hyb} days",
                    "detail": "One 20-30 min strength or hybrid session a week (lunges, step-ups, core) helps running economy and injury resilience."})
    sport = [a for a in activities if a["type"] in ("padel", "football") and (today - date.fromisoformat(a["date"])).days <= 1]
    if sport and not fatigued:
        out.append({"level": "info", "title": f"{sport[-1]['type'].capitalize()} in the last 24 h",
                    "detail": "Court and pitch sports are hard on the legs (sprints, cutting). Keep today's run easy or make it a rest day."})

    # General activity
    goal = (profile or {}).get("step_goal") or 8000
    st7 = _mean([s["steps"] for s in last7])
    if st7 is not None:
        if st7 < goal * 0.8:
            out.append({"level": "info", "title": f"Steps below goal ({st7:,.0f}/day)",
                        "detail": f"Your 7-day average is under your {goal:,} goal. Short walks on rest days help recovery and everyday fitness."})
        else:
            out.append({"level": "good", "title": f"Daily movement on track ({st7:,.0f} steps/day)",
                        "detail": f"7-day average meets your {goal:,} step goal."})
    return out


def build(payload: dict) -> None:
    html = TEMPLATE.read_text().replace("/*__DATA__*/null", json.dumps(payload).replace("</", "<\\/"))
    OUT.write_text(html)
    print(f"Dashboard written: {OUT}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=None, help="days to fetch (default: HISTORY_DAYS on first run, else 14)")
    ap.add_argument("--demo", action="store_true", help="use synthetic data (writes to ./data)")
    ap.add_argument("--offline", action="store_true", help="don't fetch, rebuild from ./data")
    args = ap.parse_args()
    if args.demo:
        make_demo()
    elif not args.offline:
        first_run = DEMO_MARKER.exists() or not any(_load(d) for d in DAILY_DOMAINS + ["workouts"])
        days = args.days or (HISTORY_DAYS if first_run else 14)
        print(f"Fetching last {days} days from Mi Fitness...")
        fetch(days)
    build(analyse())


if __name__ == "__main__":
    main()
