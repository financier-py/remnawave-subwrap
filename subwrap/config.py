"""Settings. All of them come from environment variables, see the table in README."""
import datetime as dt
import os

UPSTREAM = os.environ.get("UPSTREAM", "remnawave-subscription-page:3010")
PANEL = os.environ.get("PANEL", "remnawave:3000")
TOKEN_FILE = os.environ.get("TOKEN_FILE", "/run/subwrap/token")
PORT = int(os.environ.get("PORT", "8080"))

# Local dates for "this month", day counts and holidays. A fixed offset because Moscow has no DST and
# python:alpine has no tzdata.
TZ = dt.timezone(dt.timedelta(hours=float(os.environ.get("TZ_OFFSET", "3"))))
TZ_LABEL = os.environ.get("TZ_LABEL", "МСК")
HOLIDAYS = os.environ.get("HOLIDAYS", "ru")            # ru | off
INCY_TIP = os.environ.get("INCY_TIP", "0") == "1"      # suggest Happ to INCY users
OLD_DAYS = int(os.environ.get("OLD_DAYS", "14"))       # device shown as "давно не заходили"
GRACE_DAYS = int(os.environ.get("VERSION_GRACE_DAYS", "3"))   # a new app version counts after this many days

STATUS_FILE = os.environ.get("STATUS_FILE", "/run/subwrap/status/status.json")
PEOPLE_FILE = os.environ.get("PEOPLE_FILE", "/run/subwrap/status/people.json")
# your own logo, styles or page: a file here replaces the one with the same name in subwrap/web
THEME_DIR = os.environ.get("THEME_DIR", "/run/subwrap/theme")

CACHE_TTL = 60
CACHE_MAX = 2000         # entries per cache; random links in /me/ must not eat the 64 MB of the container
MAX_LEN = 200            # Happ cuts an announce at 200 characters
MAX_BODY = 1 << 20       # request bodies are tiny (subscription clients send none)
