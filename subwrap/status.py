"""Optional files from your own monitoring: alerts for everyone and the entrances block of the personal page.

Both are read on every request, so a writer can update them at any time. See README for the format.
"""
import datetime as dt
import json

from . import config


def read(now):
    """status.json: {"updated": iso, "alerts": [str], "refresh_subscription": [username]} -> (alerts, stale).
    Ignored if older than 20 minutes, so a dead writer doesn't leave stale alerts up."""
    try:
        with open(config.STATUS_FILE) as f:
            s = json.load(f)
        updated = dt.datetime.fromisoformat(s["updated"])
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=config.TZ)
        if now - updated > dt.timedelta(minutes=20):
            return [], set()
        return [a for a in s.get("alerts") or [] if isinstance(a, str)][:3], set(s.get("refresh_subscription") or [])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return [], set()


def entrances(username):
    """people.json: {"days": [labels], "people": {username: {row label: cells}}, "title", "note"}."""
    try:
        with open(config.PEOPLE_FILE) as f:
            s = json.load(f)
        rows = s["people"].get(username)
        if not rows:
            return None
        return {"days": s["days"], "rows": rows, "title": s.get("title"), "note": s.get("note")}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
