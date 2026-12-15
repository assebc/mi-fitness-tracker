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

    try:
        prof = plain(client.profile().records[0])
        DATA.mkdir(exist_ok=True)
        (DATA / "profile.json").write_text(json.dumps(prof, indent=1))
    except Exception as exc:
        print(f"  profile: failed ({type(exc).__name__})")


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
                           "load": round(load), "code": w.get("source_sport_code")})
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

    # Weekly running summary (Mon-start weeks)
    weeks: dict[str, dict] = {}
    for r in runs:
        d = date.fromisoformat(r["date"])
        wk_start = (d - timedelta(days=d.weekday())).isoformat()
        b = weeks.setdefault(wk_start, {"week": wk_start, "km": 0.0, "runs": 0, "longest": 0.0})
        b["km"] = round(b["km"] + r["km"], 2); b["runs"] += 1; b["longest"] = max(b["longest"], r["km"])
    week_list = []
    d0 = first - timedelta(days=first.weekday())
    while d0 <= today:
        week_list.append(weeks.get(d0.isoformat(), {"week": d0.isoformat(), "km": 0, "runs": 0, "longest": 0}))
        d0 += timedelta(days=7)

    return {"generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "profile": profile,
            "demo": DEMO_MARKER.exists(),
            "rhr_baseline": rhr_base, "series": series, "runs": runs, "weeks": week_list,
            "activities": activities,
            "suggestions": suggest(series, runs, week_list, profile, rhr_base, activities)}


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
        out.append({"level": "warn", "title": "Resting HR is elevated",
                    "detail": f"Last 3 days avg {rhr3:.0f} bpm vs baseline {rhr_base:.0f}. Possible fatigue, illness or stress: keep today easy (rest or a 20-30 min Zone 1-2 jog)."})
    if sleep3 and sleep3 < 390:
        fatigued = True
        out.append({"level": "warn", "title": "Short on sleep",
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
        base = _mean([w["km"] for w in prev4]) or 0
        if base > 0:
            cap = base * 1.1
            out.append({"level": "info", "title": f"Weekly target: ~{cap:.0f} km max",
                        "detail": f"Last 4 weeks averaged {base:.1f} km. This week so far: {this_wk['km']:.1f} km. Keep the weekly increase within about 10%."})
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
