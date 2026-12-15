"""Analyse the cached data and assemble dashboard.html from the page sources in web/."""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from datetime import date, datetime, timedelta

from tracker.core import (DAILY_DOMAINS, DATA, DEMO_MARKER, HISTORY_DAYS, OUT, WEB, load_domain,
                          local_day)
from tracker.demo import make_demo
from tracker.pages import activities, calendar, header, overview
from tracker.training import races


def analyse() -> dict:
    daily = {d: load_domain(d) for d in DAILY_DOMAINS}
    wk = sorted(load_domain("workouts").values(), key=lambda w: w["start_epoch_s"])
    prof_p = DATA / "profile.json"
    profile = json.loads(prof_p.read_text()) if prof_p.exists() else {}
    if not wk and not any(daily.values()):
        sys.exit("No data in ./data yet. Run refresh.py (after logging in) or refresh.py --demo.")

    today = date.today()
    all_days = [d for dom in daily.values() for d in dom] + [local_day(w).isoformat() for w in wk]
    first = min(date.fromisoformat(d) for d in all_days)
    first = max(first, today - timedelta(days=HISTORY_DAYS))
    days = [(first + timedelta(days=i)) for i in range((today - first).days + 1)]

    # Resting HR baseline and max HR estimate, used for training load (TRIMP).
    rhr_vals = [r["resting_bpm"] for r in daily["heart_rate_daily"].values() if r.get("resting_bpm")]
    rhr_base = statistics.median(rhr_vals) if rhr_vals else 60
    hr_max = max([w["max_hr_bpm"] for w in wk if w.get("max_hr_bpm")] + [185])

    runs, acts, load_by_day = activities.from_workouts(wk, first, rhr_base, hr_max, profile)
    series = overview.daily_series(daily, days, load_by_day)
    week_list = overview.weekly_totals(runs, acts, first, today)

    zone_info = header.zones(wk, runs, rhr_base)
    suggestions = overview.suggest(series, runs, week_list, profile, rhr_base, acts)
    fatigued = any(x.get("fatigue") for x in suggestions)
    plan = overview.weekly_plan(week_list, runs, acts, zone_info, fatigued)
    race_list = races()
    future = calendar.training_plan(plan, runs, acts, zone_info, race_list)

    return {"generated": datetime.now().strftime("%Y-%m-%d %H:%M"), "profile": profile,
            "demo": DEMO_MARKER.exists(),
            "rhr_baseline": rhr_base, "series": series, "runs": runs, "weeks": week_list,
            "activities": acts, "zones": zone_info, "plan": plan,
            "athlete": header.athlete_info(), "bests": header.personal_bests(runs), "races": race_list,
            "training_plan": future,
            "suggestions": suggestions, "details": activities.activity_details(acts, zone_info)}


INCLUDE = re.compile(r"^[ \t]*<!-- @include (\S+) -->[ \t]*$", re.M)
STYLESHEET = re.compile(r'^<link rel="stylesheet" href="(\S+)">$', re.M)
SCRIPTS = re.compile(r'(?:^<script src="\S+"></script>\n?)+', re.M)


def assemble() -> str:
    """web/index.html with its partials, pages, stylesheet and scripts inlined: one self-contained file."""
    html = (WEB / "index.html").read_text()
    html = INCLUDE.sub(lambda m: (WEB / m.group(1)).read_text().rstrip("\n"), html)
    html = STYLESHEET.sub(lambda m: "<style>\n" + (WEB / m.group(1)).read_text() + "</style>", html)

    def scripts(m):  # all scripts in one block, in order: they share one scope, like the original page
        srcs = re.findall(r'<script src="(\S+)"></script>', m.group(0))
        return "<script>\n" + "\n".join((WEB / s).read_text() for s in srcs) + "</script>\n"
    return SCRIPTS.sub(scripts, html)


def build(payload: dict) -> None:
    html = assemble().replace("/*__DATA__*/null", json.dumps(payload).replace("</", "<\\/"))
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
        from tracker.sync import fetch
        first_run = DEMO_MARKER.exists() or not any(load_domain(d) for d in DAILY_DOMAINS + ["workouts"])
        days = args.days or (HISTORY_DAYS if first_run else 14)
        print(f"Fetching last {days} days from Mi Fitness...")
        fetch(days)
    build(analyse())
