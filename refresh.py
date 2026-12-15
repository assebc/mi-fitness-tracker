"""Pull Mi Fitness data from the Xiaomi cloud (via mifit) and rebuild dashboard.html.

Usage:
    .venv/bin/python refresh.py            # incremental: re-fetch the last 14 days
    .venv/bin/python refresh.py --days 365 # (re)fetch a longer history
    .venv/bin/python refresh.py --demo     # synthetic data, no login needed
    .venv/bin/python refresh.py --offline  # rebuild from the local cache only

Data is cached in ./data (one JSON file per domain, keyed by day or workout start)
and never leaves this machine. The login session lives in ~/.mifit (mifit's default).

The code lives in tracker/ (core, sync, demo, training, and one module per page in tracker/pages/);
the page sources (HTML partials, CSS, JS) live in web/ and are assembled into dashboard.html.
"""

from tracker.build import main

if __name__ == "__main__":
    main()
