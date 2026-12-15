"""Calendar page: the periodised training plan toward planned races and objectives."""

from __future__ import annotations

from datetime import date, timedelta

from tracker.core import PLAN, athlete_config
from tracker.training import describe_session, gym_days, race_km, regular_sport_days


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
    cfg = athlete_config()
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
