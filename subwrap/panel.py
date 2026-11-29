"""Remnawave panel API: who owns a link, their traffic by day, devices, node multipliers and subscription settings.

Daily stats from the panel are raw per node, while the user's counter includes node multipliers, so they are
multiplied here the same way.
"""
import datetime as dt
import http.client
import json
import logging
import threading
import time
import urllib.parse

from . import cache, config

log = logging.getLogger("subwrap")
users = {}   # link -> (user, traffic by day)


def token():
    with open(config.TOKEN_FILE) as f:
        return f.read().strip()


def get(path):
    """The panel's "response" field, or None on any HTTP error."""
    c = http.client.HTTPConnection(config.PANEL, timeout=5)
    try:
        # over plain http the panel only accepts requests that look like they came through a reverse proxy
        c.request("GET", "/api" + path, headers={
            "Authorization": "Bearer " + token(), "X-Forwarded-For": "127.0.0.1", "X-Forwarded-Proto": "https"})
        r = c.getresponse()
        body = r.read()
    finally:
        c.close()
    if r.status != 200:
        # paths end with a subscription link or a user uuid, keep those out of the logs
        where = path.split("?")[0]
        if where.count("/") > 1:
            where = where.rsplit("/", 1)[0] + "/*"
        if r.status != 404:
            log.warning(f"panel {where}: HTTP {r.status}")
        return None
    return json.loads(body).get("response")


def _answer(path):
    r = get(path)
    if r is None:
        raise RuntimeError(f"no answer for {path}")
    return r


def _every(seconds, fetch, default):
    """fetch() at most once per `seconds`. If it fails, keep the old value and try again in a minute."""
    box, lock = [0.0, default], threading.Lock()

    def get():
        with lock:
            if time.monotonic() - box[0] > seconds:
                try:
                    box[1] = fetch()
                    box[0] = time.monotonic()
                except Exception as e:  # noqa: BLE001
                    log.warning(f"{fetch.__name__} {type(e).__name__}: {e}")
                    box[0] = time.monotonic() - seconds + 60
            return box[1]
    return get


def _multipliers():
    return {n["uuid"]: 1 if n.get("consumptionMultiplier") is None else n["consumptionMultiplier"]
            for n in _answer("/nodes")}


def _settings():
    return _answer("/subscription-settings")


multipliers = _every(600, _multipliers, {})   # {node uuid: consumption multiplier}
settings = _every(600, _settings, {})         # profile title and the default device limit


def title():
    return settings().get("profileTitle") or "VPN"


def device_limit(user):
    """The user's limit, else the panel default if HWID limits are on, else None."""
    if user.get("hwidDeviceLimit"):
        return user["hwidDeviceLimit"]
    hw = settings().get("hwidSettings") or {}
    return hw.get("fallbackDeviceLimit") if hw.get("enabled") else None


def stats_start(now):
    """First day of the stats we ask for: five months back, for the months table on the personal page."""
    d = now.astimezone(config.TZ).date().replace(day=1)
    for _ in range(5):
        d = (d - dt.timedelta(days=1)).replace(day=1)
    return d


def by_day(st, mult):
    """bandwidth-stats -> {day: bytes} with node multipliers applied. A deleted node counts as 1."""
    cats = st.get("categories") or []
    if not st.get("series"):
        return dict(zip(cats, st.get("sparklineData") or []))
    out = dict.fromkeys(cats, 0)
    for x in st["series"]:
        k = mult.get(x.get("uuid"), 1)
        for c, v in zip(cats, x.get("data") or []):
            out[c] += v * k
    return out


def user(short):
    """(user, multiplied traffic by day) for a subscription link, or (None, {}). Cached for a minute,
    misses and errors included."""
    hit = cache.get(users, short)
    if hit:
        return hit
    res = (None, {})
    try:
        u = get("/users/by-short-uuid/" + urllib.parse.quote(short, safe=""))
        daily = {}
        if u:
            try:
                now = dt.datetime.now(dt.UTC)
                st = get(f"/bandwidth-stats/users/{u['uuid']}?start={stats_start(now)}&end={now:%Y-%m-%d}") or {}
                daily = by_day(st, multipliers())
            except Exception as e:  # noqa: BLE001
                log.warning(f"stats {type(e).__name__}: {e}")
        res = (u, daily)
    except Exception as e:  # noqa: BLE001
        log.warning(f"panel {type(e).__name__}: {e}")
    cache.put(users, short, res)
    return res


def devices(user_uuid):
    return (get(f"/hwid/devices/{user_uuid}") or {}).get("devices") or []
