"""Overview page: daily series, weekly totals, this week's plan and training suggestions."""

from __future__ import annotations

from datetime import date, timedelta

from tracker.core import PLAN, RUN_EQUIVALENT, SPORT_TYPES_IN_TOTAL, WEEKDAYS, mean
from tracker.training import describe_session, gym_days, race_km, races, regular_sport_days


def daily_series(daily, days, load_by_day) -> list[dict]:
    """One row per day: steps, resting HR, sleep, stress and training load (7- and 28-day)."""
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
    return series


def weekly_totals(runs, activities, first, today) -> list[dict]:
    """Mon-start weeks from `first` to today: run km, plus estimated km from sports (padel, football...)
    and the run-equivalent km of cross-training such as cycling."""
    def empty_week(ws):
        return {"week": ws, "km": 0.0, "runs": 0, "longest": 0.0, "sport_km": 0.0, "total_km": 0.0}
    weeks: dict[str, dict] = {}
    week_of = lambda ds: (date.fromisoformat(ds) - timedelta(days=date.fromisoformat(ds).weekday())).isoformat()
    for r in runs:
        b = weeks.setdefault(week_of(r["date"]), empty_week(week_of(r["date"])))
        b["km"] = round(b["km"] + r["km"], 2); b["runs"] += 1; b["longest"] = max(b["longest"], r["km"])
    for a in activities:
        if a["type"] in SPORT_TYPES_IN_TOTAL and a.get("km_est"):
            extra = a["km_est"]
        elif a["type"] in RUN_EQUIVALENT and (a.get("km") or a.get("km_est")):
            extra = (a.get("km") or a["km_est"]) * RUN_EQUIVALENT[a["type"]]
        else:
            continue
        b = weeks.setdefault(week_of(a["date"]), empty_week(week_of(a["date"])))
        b["sport_km"] = round(b["sport_km"] + extra, 2)
    for b in weeks.values():
        b["total_km"] = round(b["km"] + b["sport_km"], 2)
    week_list = []
    d0 = first - timedelta(days=first.weekday())
    while d0 <= today:
        week_list.append(weeks.get(d0.isoformat(), empty_week(d0.isoformat())))
        d0 += timedelta(days=7)
    return week_list


def weekly_plan(weeks, runs, activities, zone_info, fatigued) -> dict:
    """This week's sessions with target distances, sized from recent total weekly volume."""
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    prev4 = weeks[-5:-1] if len(weeks) >= 5 else weeks[:-1]
    base_total = mean([w["total_km"] for w in prev4]) or 15.0
    sport_avg = mean([w["sport_km"] for w in prev4]) or 0.0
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
    rhr3 = mean([s["rhr"] for s in last3])
    sleep3 = mean([s["sleep_min"] for s in last3])
    sleep_base = mean([s["sleep_min"] for s in series[-30:]])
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
        base = mean([w["total_km"] for w in prev4]) or 0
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
            hard = [r for r in recent if r["load"] > 1.3 * (mean([x["load"] for x in runs[-20:]]) or 1)]
            if not hard and len(recent) >= 3:
                out.append({"level": "good", "title": "Ready for a quality session",
                            "detail": "Recovery looks fine and you haven't had a hard run in 2 weeks. Try intervals (e.g. 5x3 min at 5k effort, 2 min jog) or a 20 min tempo."})
            else:
                out.append({"level": "good", "title": "Good day for an easy run",
                            "detail": "Recovery markers look normal. An easy, conversational-pace run keeps the aerobic base building."})

        # Pace / efficiency trend: pace per heartbeat, recent 4 weeks vs the 4 before
        def eff(rs):
            v = [(1000 / r["pace"]) * 60 / r["hr"] for r in rs if r["hr"]]  # metres per heartbeat
            return mean(v)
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
    st7 = mean([s["steps"] for s in last7])
    if st7 is not None:
        if st7 < goal * 0.8:
            out.append({"level": "info", "title": f"Steps below goal ({st7:,.0f}/day)",
                        "detail": f"Your 7-day average is under your {goal:,} goal. Short walks on rest days help recovery and everyday fitness."})
        else:
            out.append({"level": "good", "title": f"Daily movement on track ({st7:,.0f} steps/day)",
                        "detail": f"7-day average meets your {goal:,} step goal."})
    return out
