# mi-fitness-tracker
Personal tracker for runs using mi fitness as data source

**Live dashboard: https://assebc.github.io/mi-fitness-tracker/** (updated every 12 hours and on every push to `master`)

A dashboard for running and general fitness, built from Mi Fitness data, with
rule-based training suggestions. It runs locally, or on GitHub Actions on a schedule
with the result published to GitHub Pages. Anyone can set up their own copy: see
[Build your own dashboard](#build-your-own-dashboard).

## How it works

Mi Fitness has no official API. The phone app syncs to Xiaomi's cloud, and
[mifit](https://github.com/Jenwein/mifit) (an unofficial, reverse-engineered client)
reads it back from there. `refresh.py` fetches the data, computes the metrics and
suggestions, and writes `dashboard.html`, a single self-contained HTML file.

The workflow (`.github/workflows/refresh-dashboard.yml`) runs every 12 hours and on every push to `master`.
It logs in with a session stored as an encrypted Actions secret, refreshes the data,
and deploys the dashboard to GitHub Pages. Fetched data is kept between runs in the
Actions cache, not committed to the repo.

## Build your own dashboard

You need a Mi Fitness account with data synced from the phone app, Python 3.12+
([uv](https://docs.astral.sh/uv/) recommended), and the [GitHub CLI](https://cli.github.com/).

1. **Fork this repo** and clone your fork.
2. **Log in to Mi Fitness locally** and check that it works:
   ```sh
   uv venv --python 3.12 .venv
   uv pip install --python .venv/bin/python -r requirements.txt
   .venv/bin/mifit login          # scan the QR code with the Mi Fitness app
   .venv/bin/python refresh.py    # first run pulls 2 years and detects your region
   open dashboard.html
   ```
3. **Store your session as a repository secret.** This uploads the file directly, so
   the value is never printed or committed:
   ```sh
   gh secret set MIFIT_SESSION < ~/.mifit/session.json
   ```
4. **Enable GitHub Pages** with GitHub Actions as the source (Settings > Pages >
   Source: GitHub Actions), or run:
   ```sh
   gh api -X POST repos/OWNER/REPO/pages -f build_type=workflow
   ```
5. **Enable workflows in your fork** (Actions tab; GitHub disables them in forks by
   default), then run **Refresh dashboard** once with *Run workflow*. Your dashboard
   will be at `https://OWNER.github.io/REPO/`.
6. Optional repository **variables** (Settings > Secrets and variables > Actions > Variables):
   - `TZ`: your timezone, e.g. `Europe/Lisbon`. Default `UTC`. Sets where each day starts and ends.
   - `MIFIT_REGION`: force a Mi Fitness region (`de`, `sg`, `us`, `ru`, `i2`, `cn`).
     It's auto-detected if unset.
   - `ACTIVITY_CODES`: how Xiaomi sport codes map to activity types (see below).
   - `ESTIMATE_KMH`: typical km/h per activity for estimated distances, e.g. `padel:2.5,football:5,tennis:3`.
   - `RUN_EQUIVALENT`: cross-training that counts towards the weekly total, as a fraction of its km. Default `cycling:0.33`.
   - `PLAN`: your weekly running sessions, e.g. `tue:easy,thu:intervals,sun:long` (sessions: easy, intervals, tempo, long).
7. **Create your athlete config** (optional): copy `athlete.example.json` to `athlete.json`
   and fill in your Strava profile link, personal bests, gym plan, races and objectives.
   `athlete.json` is git-ignored; upload it as a secret so the workflow can use it:
   ```sh
   cp athlete.example.json athlete.json   # then edit it
   gh secret set ATHLETE_JSON < athlete.json
   ```
   Re-run the `gh secret set` command whenever you change it. Without the secret the
   dashboard is built with no Strava link, entered bests, races or plan.

> **Your dashboard is public.** GitHub Pages sites on free plans are public, so anyone
> with the link can see your health data and running schedule. If you don't want
> that, keep your fork private and run `refresh.py` locally instead (Pages for private
> repos needs a paid plan).

## Running locally

```sh
.venv/bin/python refresh.py             # update: re-fetch the last 14 days
.venv/bin/python refresh.py --days 730  # re-fetch a longer history
.venv/bin/python refresh.py --offline   # rebuild the dashboard from ./data only
.venv/bin/python refresh.py --demo      # synthetic data, no login needed
```

## Project layout

```
refresh.py                 entry point (CLI)
tracker/
  core.py                  settings, paths, data cache, athlete.json, shared helpers
  sync.py                  fetching from Mi Fitness (mifit), per-run detail, region detection
  demo.py                  synthetic demo data
  training.py              race and session helpers shared by Overview and Calendar
  build.py                 runs the analysis and assembles dashboard.html
  pages/
    header.py              Strava profile, personal bests, heart-rate zones (every page)
    overview.py            daily series, weekly totals, this week's plan, suggestions
    activities.py          activities, runs, training load, per-activity detail
    calendar.py            periodised training plan toward races and objectives
web/
  index.html               page shell: includes the partials and pages, links CSS and JS
  partials/                header.html, activity-dialog.html (shared by every page)
  pages/                   overview.html, activities.html, calendar.html
  css/style.css
  js/                      core.js, charts.js, header.js, one file per page, main.js
```

`build.py` inlines `web/` (each `<!-- @include path -->`, the stylesheet and the scripts, in
order) and the data into `dashboard.html`, so the output is still one self-contained file.

## What's on the dashboard

**Header**
- Strava profile (photo, name, link) and best marks: 5 km, 10 km, half marathon, marathon,
  Hyrox, Hyrox doubles, 50 km, 100 km and backyard distance. Set both in `athlete.json`;
  distance marks left `null` are detected from Mi Fitness runs of about that distance.
  Hyrox and backyard can't be detected.

**Overview**
- **Heart-rate zones:** five zones by the heart-rate-reserve (Karvonen) method, with max HR
  from your workouts and resting HR from your baseline, and the pace for each zone
  estimated from your recent runs
- **This week's plan:** easy run, intervals and long run (`PLAN`, default
  `mon:easy,wed:intervals,sat:long`) with distances sized from your last 4 weeks (at most
  +10%), paces from your zones, your usual sports days, gym sessions (`gym_plan` in
  `athlete.json`, ticked off when a strength/hybrid workout is logged that day) and
  done/missed status
- **Tiles:** this week's km, weekly average, 28-day pace, runs, resting HR, sleep and steps
- **Per-run averages** for the selected range: distance, time, calories, training load and
  speed, compared with the previous period of the same length
- **Charts:** weekly distance (runs plus estimated km from sports), pace per run, training load (7-day vs 28-day), resting HR,
  sleep and daily steps, over 30 days to 2 years. Each chart has a data table under "Show data".

**Activities**
- Sessions, time and distance per activity type: run, trail run, swim, hybrid, padel,
  football and walk
- Weekly training time stacked by activity
- Recent activities by month (current month first, "+" loads the month before), with an
  icon per type, filterable by type. Click a sport card to highlight it in the weekly chart.
- Click an activity for its detail: distance, time, pace, HR, calories, load, steps, cadence
  and stride; for outdoor runs also time in each HR zone, pace and heart-rate curves and
  per-km splits (pace, HR, cadence)
- Estimated distance (marked ≈) for sessions without GPS: steps × your walking stride when
  the workout has steps, otherwise a typical speed for the sport (`ESTIMATE_KMH`, default
  `padel:2.5,football:5` km/h; add any sport you map in `ACTIVITY_CODES`)

**Calendar**
- A full year (opens on the current year; ‹ › to change) with a dot per activity type on each day
  you trained (click to open the activity) and race days coloured by priority
- Your planned races from `athlete.json` (`"races"`): date, name, distance, type, location,
  goal, link and priority (A = main goal, B, C = training race), with a countdown
- **Training plan** on future days, rebuilt on every refresh from your races, objectives and
  recent training: base → build → peak → taper → race week toward each A race (or the next B
  race), recovery after long races, volume +8 %/week at most with every 4th week lighter, the
  long run growing toward a peak suited to the race, and session caps that fit your run days
  (`PLAN`). B races get a lighter week; C races are run as training. Add `"objectives"` in
  `athlete.json` (e.g. `{"by": "2027-03-01", "weekly_km": 40}` or `"long_run_km": 25`) for goals
  without a race. Click a planned day for what to do.

**Training suggestions**, based on:
  - recovery: resting HR vs your baseline and recent sleep
  - load balance: the acute:chronic ratio of heart-rate-weighted load (TRIMP)
  - the 10% weekly-volume rule and how big your long run is relative to the week
  - days since your last run, and readiness for a quality session
  - aerobic efficiency: distance per heartbeat, this month vs last
  - cross-training: no hybrid/strength session in 2 weeks, or padel/football in the last 24 h
  - steps vs your Mi Fitness step goal

The suggestions are heuristics, not medical advice.

## Security

- **The session is a credential.** mifit's session file (`~/.mifit/session.json`) can
  access your whole Xiaomi account, not just fitness data. Never commit it; `.gitignore`
  excludes it. In CI it lives only in the `MIFIT_SESSION` secret, which is encrypted,
  masked in logs and not available to workflows triggered from forks. The workflow
  writes it to the runner for the refresh and deletes it afterwards.
- **To revoke access,** sign out of other devices in your Xiaomi account settings (or
  change your password), then delete the `MIFIT_SESSION` secret. To log in again, repeat
  steps 2 and 3.
- `data/` and `dashboard.html` are git-ignored, so health data never enters the repo history.

## Notes

- **Activity types:** Mi Fitness only stores a number per workout (`source_sport_code` in
  `data/workouts.json`). The default mapping is
  `run:1,3;trail:5;swim:9;cycling:7;hybrid:8,309;padel:609;football:600;walk:2`. Your codes may
  differ, so check yours and set `ACTIVITY_CODES` (environment or repo variable) in the same
  format. `run` and `trail` count towards the running stats; unmapped codes show as "Other".
- **Distances entered by hand:** sessions without GPS or steps, such as indoor cycling, have
  no distance in Mi Fitness. Add them to `athlete.json` as `"distances": {"2026-12-17 18:27": 18}`
  (the workout's local start date and time, as shown on the Activities page, and km).
- **Per-second run detail:** read from the workout's record file. mifit 0.4.0 doesn't enable
  record format version 5 (what many Xiaomi watches write), so `refresh.py` registers that
  layout at runtime (`_enable_record_v5`): a 17-byte segment header and mifit's own v5 point
  fields, checked against the watch's totals. Each run costs up to 3 requests, so at most
  `DETAIL_BACKFILL` (default 30) new runs are read per refresh; older runs fill in over the
  next refreshes.
- **Routes are off by default.** The GPS route is cached locally but only shown if you set
  `"show_routes": true` in `athlete.json`. On a public page a route map shows where you live
  and train.
- mifit is unofficial and can break when Xiaomi changes its cloud.
