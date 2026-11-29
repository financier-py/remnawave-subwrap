"""Latest app versions from the App Store, GitHub releases and INCY's release manifest.

A version counts only after VERSION_GRACE_DAYS, since stores roll updates out gradually. Lookups run in a background
thread and are cached for CACHE_HOURS, so a slow GitHub never delays a subscription. A failed lookup keeps the
previous answer and is retried after RETRY_MINUTES.

To add an app, add a row to SOURCES and a pattern to apps.APPS.
"""
import datetime as dt
import json
import logging
import threading
import time
import urllib.request

from . import config

log = logging.getLogger("subwrap")
CACHE_HOURS = 6
RETRY_MINUTES = 10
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
    """'4.11.2' or 'v4.11.2' -> (4, 11, 2), None if it isn't a version"""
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
    return dt.datetime.fromisoformat(iso)


def appstore(app_id, now):
    """The App Store only shows the current version."""
    r = (_get(f"https://itunes.apple.com/lookup?id={app_id}&country=us").get("results") or [{}])[0]
    if r.get("version") and now - _when(r["currentVersionReleaseDate"]) >= dt.timedelta(days=config.GRACE_DAYS):
        return parse(r["version"])
    return None


def github(repo, now):
    """Newest release that isn't a draft or a pre-release and is at least VERSION_GRACE_DAYS old."""
    for rel in _get(f"https://api.github.com/repos/{repo}/releases?per_page=20"):
        if rel.get("draft") or rel.get("prerelease") or not rel.get("published_at"):
            continue
        if now - _when(rel["published_at"]) >= dt.timedelta(days=config.GRACE_DAYS) and parse(rel.get("tag_name") or ""):
            return parse(rel["tag_name"])
    return None


def manifest(repo, key, now):
    """INCY keeps versions in RELEASE.json, which also changes for other reasons (download links), so read it
    at the newest commit that is at least VERSION_GRACE_DAYS old."""
    for commit in _get(f"https://api.github.com/repos/{repo}/commits?path=RELEASE.json&per_page=20"):
        if now - _when(commit["commit"]["committer"]["date"]) >= dt.timedelta(days=config.GRACE_DAYS):
            raw = _get(f"https://raw.githubusercontent.com/{repo}/{commit['sha']}/RELEASE.json")
            return parse((raw.get(key) or {}).get("version") or "")
    return None


def fetch(source, now):
    kind, *args = source
    return {"appstore": appstore, "github": github, "manifest": manifest}[kind](*args, now)


_cache, _lock, _busy = {}, threading.Lock(), set()   # source -> (good until, version or None)


def _refresh(source, now):
    try:
        version, ttl = fetch(source, now or dt.datetime.now(dt.UTC)), CACHE_HOURS * 3600
    except Exception as e:  # noqa: BLE001
        log.warning(f"versions {source[1]}: {type(e).__name__}: {e}")
        version, ttl = None, RETRY_MINUTES * 60
    with _lock:
        if version is None and source in _cache:
            version = _cache[source][1]
        _cache[source] = (time.monotonic() + ttl, version)
        _busy.discard(source)


def latest(app, platform, now=None, wait=False):
    """Latest known version, or None. Never waits for the network unless wait=True: a missing or old entry
    starts a lookup in the background and the caller gets what is cached now."""
    source = SOURCES.get((app, platform))
    if not source:
        return None
    with _lock:
        hit = _cache.get(source)
        stale = not hit or time.monotonic() > hit[0]
        start = stale and source not in _busy
        if start:
            _busy.add(source)
    if start:
        if wait:
            _refresh(source, now)
            return _cache[source][1]
        threading.Thread(target=_refresh, args=(source, now), daemon=True).start()
    return hit[1] if hit else None
