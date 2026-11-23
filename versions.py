"""Latest app versions from where the apps are published: the App Store, GitHub releases, a release manifest.

A version counts only after it has been out for GRACE_DAYS: stores roll updates out gradually, and nobody
should be told to update before the update can reach them. Everything is cached for CACHE_HOURS; a source that
fails keeps its last good answer.

To add an app: put a row in SOURCES and a pattern in subwrap.APPS.
"""
import datetime as dt
import json
import os
import threading
import time
import urllib.request

GRACE_DAYS = int(os.environ.get("VERSION_GRACE_DAYS", "3"))
CACHE_HOURS = 6
UA = "remnawave-subwrap"

# (app, platform as in User-Agent) -> how to find the latest version
SOURCES = {
    ("Happ", "ios"): ("appstore", "6504287215"),
    ("Happ", "android"): ("github", "Happ-proxy/happ-android"),
    ("Happ", "windows"): ("github", "Happ-proxy/happ-desktop"),
    ("Happ", "macos"): ("github", "Happ-proxy/happ-desktop"),
    ("Happ", "linux"): ("github", "Happ-proxy/happ-desktop"),
    ("INCY", "ios"): ("appstore", "6756943388"),
    ("INCY", "android"): ("manifest", "INCY-DEV/incy-platforms", "android"),
    ("INCY", "windows"): ("manifest", "INCY-DEV/incy-platforms", "desktop"),
    ("INCY", "macos"): ("manifest", "INCY-DEV/incy-platforms", "desktop"),
    ("INCY", "linux"): ("manifest", "INCY-DEV/incy-platforms", "desktop"),
    ("Koala", ""): ("github", "coolcoala/koala-clash"),
    ("FlClashX", "android"): ("github", "pluralplay/FlClashX"),
    ("FlClashX", "windows"): ("github", "pluralplay/FlClashX"),
    ("FlClashX", "macos"): ("github", "pluralplay/FlClashX"),
    ("FlClashX", "linux"): ("github", "pluralplay/FlClashX"),
}


def parse(v):
    """'4.11.2' or 'v4.11.2' -> (4, 11, 2); None if it isn't a version."""
    try:
        parts = [int(x) for x in v.lstrip("vV").split("-")[0].split(".")[:3]]
    except ValueError:
        return None
    return tuple(parts + [0] * (3 - len(parts)))


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def _when(iso):
    return dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))


def appstore(app_id, now):
    """The current App Store version, if it has been out long enough. The store keeps only the current one."""
    r = (_get(f"https://itunes.apple.com/lookup?id={app_id}&country=us").get("results") or [{}])[0]
    if r.get("version") and now - _when(r["currentVersionReleaseDate"]) >= dt.timedelta(days=GRACE_DAYS):
        return parse(r["version"])
    return None


def github(repo, now):
    """The newest release (not a pre-release, not a draft) published at least GRACE_DAYS ago."""
    for rel in _get(f"https://api.github.com/repos/{repo}/releases?per_page=20"):
        if rel.get("draft") or rel.get("prerelease") or not rel.get("published_at"):
            continue
        if now - _when(rel["published_at"]) >= dt.timedelta(days=GRACE_DAYS) and parse(rel.get("tag_name") or ""):
            return parse(rel["tag_name"])
    return None


def manifest(repo, key, now):
    """INCY lists its versions in RELEASE.json. The file changes often (download links), so the version is read
    from the newest commit to it that is at least GRACE_DAYS old."""
    for commit in _get(f"https://api.github.com/repos/{repo}/commits?path=RELEASE.json&per_page=20"):
        if now - _when(commit["commit"]["committer"]["date"]) >= dt.timedelta(days=GRACE_DAYS):
            raw = _get(f"https://raw.githubusercontent.com/{repo}/{commit['sha']}/RELEASE.json")
            return parse((raw.get(key) or {}).get("version") or "")
    return None


def fetch(source, now):
    kind, *args = source
    return {"appstore": appstore, "github": github, "manifest": manifest}[kind](*args, now)


_cache, _lock = {}, threading.Lock()   # source -> (checked at, version or None)


def latest(app, platform, log=print, now=None):
    """Latest version of an app on a platform, or None if unknown. Network errors keep the previous answer."""
    source = SOURCES.get((app, platform))
    if not source:
        return None
    with _lock:
        hit = _cache.get(source)
    if hit and time.monotonic() - hit[0] < CACHE_HOURS * 3600:
        return hit[1]
    try:
        version = fetch(source, now or dt.datetime.now(dt.timezone.utc))
    except Exception as e:  # noqa: BLE001 — a dead source must not break the subscription
        log(f"versions {source[1]}: {type(e).__name__}: {e}")
        version = hit[1] if hit else None
    with _lock:
        _cache[source] = (time.monotonic(), version)
    return version
