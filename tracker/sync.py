"""Fetching from the Xiaomi cloud (via mifit) into the ./data cache."""

from __future__ import annotations

import json
import os
import sys
from datetime import date, timedelta

from tracker.core import DAILY_DOMAINS, DATA, DEMO_MARKER, REGION, load_domain, save_domain


def _key(domain: str, rec: dict) -> str:
    if domain == "workouts":
        return str(rec["start_epoch_s"])
    return rec["date"]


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
        cache = load_domain(domain)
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
        save_domain(domain, cache)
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
    details = load_domain("details")
    todo = sorted((w for w in load_domain("workouts").values()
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
        save_domain("details", details)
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
