"""Shared configuration, paths and the local data cache.

Settings come from environment variables (see README): ACTIVITY_CODES, ESTIMATE_KMH, RUN_EQUIVALENT, PLAN,
MIFIT_REGION. Personal settings (Strava link, bests, races, gym plan) come from athlete.json.
"""

from __future__ import annotations

import json
import os
import statistics
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OUT = ROOT / "dashboard.html"
WEB = ROOT / "web"            # page sources: assembled into dashboard.html by build.py
ATHLETE = ROOT / "athlete.json"   # Strava link and personal bests (edit for your own dashboard)
DEMO_MARKER = DATA / ".demo"  # present while ./data holds synthetic demo data

# Activity types, mapped from Xiaomi's numeric sport codes (`source_sport_code` in
# data/workouts.json). Mi Fitness only stores the number, so check your own codes and
# override with the ACTIVITY_CODES environment variable in the same format.
# Types: run, trail, swim, cycling, hybrid, padel, football, walk (anything unmapped is "other").
# "run" and "trail" both count towards the running stats.
DEFAULT_ACTIVITY_CODES = "run:1,3;trail:5;swim:9;cycling:7;hybrid:8,309;padel:609;football:600;walk:2"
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
# Cross-training that stands in for running: km of it count towards the weekly total at this
# fraction (cycling ~1/3: 18 km on the bike = ~6 km run). Override with RUN_EQUIVALENT, e.g. "cycling:0.33".
DEFAULT_RUN_EQUIVALENT = "cycling:0.33"
RUN_EQUIVALENT = {k.strip().lower(): float(v) for k, v in
                  (p.split(":", 1) for p in (os.environ.get("RUN_EQUIVALENT", "").strip() or DEFAULT_RUN_EQUIVALENT).split(",") if ":" in p)}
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


def load_domain(domain: str) -> dict:
    p = DATA / f"{domain}.json"
    return json.loads(p.read_text()) if p.exists() else {}


def save_domain(domain: str, rows: dict) -> None:
    DATA.mkdir(exist_ok=True)
    (DATA / f"{domain}.json").write_text(json.dumps(rows, indent=1, sort_keys=True))


def mean(xs):
    xs = [x for x in xs if x is not None]
    return statistics.mean(xs) if xs else None


def local_day(w: dict) -> date:
    off = w.get("utc_offset_s")
    if off is None:
        return datetime.fromtimestamp(w["start_epoch_s"]).date()
    return datetime.fromtimestamp(w["start_epoch_s"] + off, tz=timezone.utc).date()


def athlete_config() -> dict:
    try:
        return json.loads(ATHLETE.read_text())
    except (OSError, ValueError):
        return {}


def fmt_time(sec: float) -> str:
    sec = round(sec)
    h, m, s_ = sec // 3600, sec % 3600 // 60, sec % 60
    return f"{h}:{m:02d}:{s_:02d}" if h else f"{m}:{s_:02d}"


def fmt_pace(sec_per_km: float | None) -> str | None:
    if not sec_per_km:
        return None
    sec_per_km = round(sec_per_km)
    return f"{sec_per_km // 60}:{sec_per_km % 60:02d}"
