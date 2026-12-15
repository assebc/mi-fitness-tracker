"""Synthetic demo data, for trying the dashboard without a Mi Fitness login."""

from __future__ import annotations

import json
import random
from datetime import date, datetime, timedelta

from tracker.core import DATA, DEMO_MARKER, save_domain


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
        save_domain(name, rows)
    DEMO_MARKER.touch()
    (DATA / "profile.json").write_text(json.dumps({"height_cm": 178, "weight_kg": 74, "step_goal": 8000, "calorie_goal_kcal": 450, "activity_goal_min": 30}))
