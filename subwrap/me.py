"""Data for the personal page /me/<link> and for the small block on the subscription page.

The page itself is in web/, this only collects the numbers and texts it shows.
"""
import datetime as dt

from . import apps, cache, config, panel, status, text

pages = {}   # link -> data


def ago(iso, now):
    """("сегодня" / "вчера" / "3 дня назад", days)"""
    if not iso:
        return "", 0
    d = (text.local_date(now) - text.local_date(iso)).days
    return ("сегодня" if d <= 0 else "вчера" if d == 1 else f"{d} {text.plural(d, 'день', 'дня', 'дней')} назад"), d


def hint(username, stale):
    if username in stale:
        return ["Обнови подписку.", f"В приложении остался старый список серверов. Нажми ↻ рядом с {panel.title()} и переподключись."]
    return None


def device(x, now):
    when, d = ago(x.get("updatedAt") or x.get("createdAt"), now)
    p, tag = apps.parse_ua(x.get("userAgent")), None
    if d > config.OLD_DAYS:
        tag = "давно не заходили"
    elif apps.outdated(p):
        tag = f"обнови {p[0]}"
    system = f"{x.get('platform') or ''} {x.get('osVersion') or ''}".strip()
    return {"name": x.get("deviceModel") or x.get("platform") or "устройство",
            "sub": " · ".join(v for v in (system, apps.app_of(x.get("userAgent"))) if v),
            "when": when, "old": d > config.OLD_DAYS, "tag": tag}


def data(short, now):
    """Everything the page shows, cached for a minute; None if the link isn't ours."""
    hit = cache.get(pages, short)
    if hit:
        return hit
    user, byday = panel.user(short)
    if not user:
        return None
    t = user.get("userTraffic") or {}
    loc = now.astimezone(config.TZ)
    y, m = text.month_of(now)   # same month as in the app line
    ndays = (dt.date(y + m // 12, m % 12 + 1, 1) - dt.timedelta(days=1)).day
    last = loc.day if (y, m) == (loc.year, loc.month) else ndays
    daily = [round(byday.get(f"{y}-{m:02d}-{d:02d}", 0) / 2**30, 4) if d <= last else None for d in range(1, ndays + 1)]
    months, cur = [], panel.stats_start(now)
    while cur <= loc.date():
        months.append([text.MONTH_NOM[cur.month - 1], round(text.month_sum(byday, cur.year, cur.month) / 2**30, 4)])
        cur = (cur + dt.timedelta(days=32)).replace(day=1)
    while len(months) > 1 and not months[0][1]:      # skip months before the first connection
        months.pop(0)
    _, stale = status.read(now)
    devs = sorted(panel.devices(user["uuid"]), key=lambda x: x.get("updatedAt") or "", reverse=True)
    n = text.days_since(t["firstConnectedAt"], now) if t.get("firstConnectedAt") else 0
    exp = user.get("expireAt")
    d = {"title": panel.title(), "name": user.get("username") or "", "hint": hint(user.get("username"), stale),
         "meta": (f"Подписка до {text.local_date(exp):%d.%m.%Y}. " if exp else "") + f"Данные на {loc:%d.%m, %H:%M} ({config.TZ_LABEL}).",
         "month_in": text.MONTH_IN[m - 1], "month_of": text.MONTH_OF[m - 1], "month": text.size(text.month_sum(byday, y, m)),
         "life": text.size(t.get("lifetimeUsedTrafficBytes") or 0), "days": text.days(n),
         "daily": daily, "months": months, "devices": [device(x, now) for x in devs], "limit": panel.device_limit(user),
         "ent": status.entrances(user.get("username")), "setup": "/" + short, "me": "/me/" + short}
    cache.put(pages, short, d)
    return d


def block(d):
    """The part of the page data the block on the subscription page needs."""
    return {k: d[k] for k in ("month_in", "month", "life", "limit", "hint", "me")} | {"devices": len(d["devices"])}
