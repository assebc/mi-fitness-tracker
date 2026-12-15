"""Training helpers shared by the Overview (this week's plan) and Calendar (future plan) pages."""

from __future__ import annotations

from datetime import date

from tracker.core import SPORT_TYPES_IN_TOTAL, WEEKDAYS, athlete_config


RACE_TYPES = {"road", "trail", "ultra", "hyrox", "backyard", "triathlon", "other"}


def races() -> list[dict]:
    """Planned races from athlete.json "races", sorted by date. Rows without a valid date are skipped."""
    out = []
    for r in athlete_config().get("races") or []:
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
    return {WEEKDAYS.index(k.strip().lower()[:3]): v for k, v in (athlete_config().get("gym_plan") or {}).items()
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
