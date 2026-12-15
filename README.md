# mi-fitness-tracker
Personal tracker for runs using mi fitness as data source

**Live dashboard: https://assebc.github.io/mi-fitness-tracker/** (updated every 12 hours)

A dashboard for running and general fitness, built from Mi Fitness data, with
rule-based training suggestions. It runs locally, or on GitHub Actions on a schedule
with the result published to GitHub Pages. Anyone can set up their own copy: see
[Build your own dashboard](#build-your-own-dashboard).

## How it works

Mi Fitness has no official API. The phone app syncs to Xiaomi's cloud, and
[mifit](https://github.com/Jenwein/mifit) (an unofficial, reverse-engineered client)
reads it back from there. `refresh.py` fetches the data, computes the metrics and
suggestions, and writes `dashboard.html`, a single self-contained HTML file.

The scheduled workflow (`.github/workflows/refresh-dashboard.yml`) runs every 12 hours.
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
   - `RUN_CODES`: Xiaomi sport codes counted as running. Default `1,3,5` (outdoor, treadmill and trail runs).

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

## What's on the dashboard

- **Tiles:** this week's km, 4-week average, 28-day pace, runs, resting HR, sleep and steps
- **Charts:** weekly distance, pace per run, training load (7-day vs 28-day), resting HR,
  sleep and daily steps, over 30 days to 2 years. Each chart has a data table under "Show data".
- **Recent runs** table
- **Training suggestions**, based on:
  - recovery: resting HR vs your baseline and recent sleep
  - load balance: the acute:chronic ratio of heart-rate-weighted load (TRIMP)
  - the 10% weekly-volume rule and how big your long run is relative to the week
  - days since your last run, and readiness for a quality session
  - aerobic efficiency: distance per heartbeat, this month vs last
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

- **Running detection:** Xiaomi sport codes `1` (outdoor run), `3` (treadmill / indoor
  run) and `5` (trail run) count as running. If other runs are missing, find their `source_sport_code`
  in `data/workouts.json` and set `RUN_CODES` (environment or repo variable), e.g. `1,3,5,7`.
- mifit is unofficial and can break when Xiaomi changes its cloud.
