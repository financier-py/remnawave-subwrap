#!/usr/bin/env python3
"""subwrap: a proxy in front of the Remnawave subscription page that adds a personal `announce` line for each user.

    client -> Caddy -> subwrap :8080 -> remnawave-subscription-page:3010
                          +-> panel API: who owns the link, their traffic (cached for a minute)

Subscription responses (the ones with `subscription-userinfo`) get an `announce` header unless the panel set
its own; the body is passed through unchanged. The browser page of a subscription also gets a small stats block.
With `lb_policy first` in Caddy the subscription still works if subwrap is down, just without the line.

Example line: "34 ГБ в ноябре · 1,2 ТБ за 214 дней". The month is summed from the panel's daily stats, the days
are counted from firstConnectedAt, the total is lifetimeUsedTrafficBytes. Sizes are binary, as in Happ. Daily
stats from the panel are raw per node, while the user's counter includes node multipliers, so they are
multiplied here the same way.
"""
import base64
import datetime as dt
import http.client
import http.server
import json
import os
import re
import sys
import threading
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import page
import versions

UPSTREAM = os.environ.get("UPSTREAM", "remnawave-subscription-page:3010")
PANEL = os.environ.get("PANEL", "remnawave:3000")
TOKEN_FILE = os.environ.get("TOKEN_FILE", "/run/subwrap/token")
LISTEN = int(os.environ.get("PORT", "8080"))
# Local dates for "this month", day counts and holidays. A fixed offset because Moscow has no DST and
# python:alpine has no tzdata.
TZ = dt.timezone(dt.timedelta(hours=float(os.environ.get("TZ_OFFSET", "3"))))
TZ_LABEL = os.environ.get("TZ_LABEL", "МСК")
HOLIDAYS = os.environ.get("HOLIDAYS", "ru")            # ru | off
INCY_TIP = os.environ.get("INCY_TIP", "0") == "1"      # suggest Happ to INCY users
STATUS_FILE = os.environ.get("STATUS_FILE", "/run/subwrap/status/status.json")
PEOPLE_FILE = os.environ.get("PEOPLE_FILE", "/run/subwrap/status/people.json")
STATIC_DIR = os.environ.get("STATIC_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "static"))
OLD_DAYS = int(os.environ.get("OLD_DAYS", "14"))       # device shown as "давно не заходили"
CACHE_TTL = 60
CACHE_MAX = 2000         # entries per cache; random links in /me/ must not eat the 64 MB of the container
MAX_LEN = 200            # Happ cuts an announce at 200 characters
MAX_BODY = 1 << 20       # request bodies are tiny (subscription clients send none)
# not forwarded; bodies are read whole and sent with Content-Length
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers",
       "transfer-encoding", "upgrade", "content-length"}


def plural(n, one, few, many):
    """1 день, 2 дня, 5 дней, 11 дней, 21 день"""
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def size(b):
    """850 МБ, 4,5 ГБ, 1,2 ТБ. Binary units, as in Happ's traffic bar."""
    gib, tib = b / 2**30, b / 2**40
    if tib >= 1:
        s = f"{tib:.1f}"
        return (s[:-2] if s.endswith(".0") else s.replace(".", ",")) + " ТБ"
    if gib >= 10:
        return f"{round(gib)} ГБ"
    if gib >= 1:
        s = f"{gib:.1f}"
        return (s[:-2] if s.endswith(".0") else s.replace(".", ",")) + " ГБ"
    return f"{max(round(b / 2**20), 1) if b else 0} МБ"


def local_date(iso_or_dt):
    t = dt.datetime.fromisoformat(iso_or_dt) if isinstance(iso_or_dt, str) else iso_or_dt
    return t.astimezone(TZ).date()


def days_since(first_iso, now):
    """Days since the first connection, that day being day 1."""
    return max((local_date(now) - local_date(first_iso)).days + 1, 1)


def easter(y):
    """Orthodox Easter (Julian computus + 13 days, valid for 1900-2099)."""
    a, b, c = y % 4, y % 7, y % 19
    d = (19 * c + 15) % 30
    e = (2 * a + 4 * b - d + 34) % 7
    m, day = divmod(d + e + 114, 31)
    return dt.date(y, m, day + 1) + dt.timedelta(days=13)


FIXED = {(12, 31): "🎄 С наступающим Новым годом!", (1, 7): "⭐ С Рождеством!",
         (2, 14): "💌 С Днём святого Валентина!", (2, 23): "🎖 С Днём защитника Отечества!",
         (3, 8): "🌷 С 8 Марта!", (4, 12): "🚀 С Днём космонавтики!", (5, 1): "🌸 С Праздником Весны и Труда!",
         (5, 9): "🎗 С Днём Победы!", (6, 12): "🇷🇺 С Днём России!", (9, 1): "📚 С Днём знаний!",
         (11, 4): "🤝 С Днём народного единства!"}


def holiday(d):
    if HOLIDAYS != "ru":
        return None
    if (d.month, d.day) in FIXED:
        return FIXED[(d.month, d.day)]
    if d.month == 1 and d.day <= 8:
        return "🎄 С Новым годом!"
    if d.timetuple().tm_yday == 256:
        return "💻 С Днём программиста!"
    p = easter(d.year)
    if d == p:
        return "🥚 Со Светлой Пасхой!"
    if p - dt.timedelta(days=55) <= d <= p - dt.timedelta(days=49):
        return "🥞 Масленица!"
    return None


MONTH_IN = ["январе", "феврале", "марте", "апреле", "мае", "июне", "июле", "августе", "сентябре", "октябре", "ноябре", "декабре"]
MONTH_NOM = ["январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь"]
MONTH_OF = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"]


def month_of(now):
    """(year, month) to show; on the 1st it's still the previous month, the new one is empty."""
    d = local_date(now)
    if d.day == 1:
        d = d - dt.timedelta(days=1)
    return d.year, d.month


def personal(user, today_bytes, now):
    """Anniversary of the first connection, every 100th day, or a new terabyte today."""
    t = user["userTraffic"]
    first, d = local_date(t["firstConnectedAt"]), local_date(now)
    years = d.year - first.year
    if years >= 1 and (d.month, d.day) == (first.month, first.day):
        return "🎉 Ровно год с первого подключения" if years == 1 else \
            f"🎉 Ровно {years} {plural(years, 'год', 'года', 'лет')} с первого подключения"
    n = days_since(t["firstConnectedAt"], now)
    if n % 100 == 0:
        return f"🎉 Сегодня {n}-й день"
    life = t.get("lifetimeUsedTrafficBytes") or 0
    tb = life // 2**40
    if today_bytes and tb >= 1 and tb > max(life - today_bytes, 0) // 2**40:
        return f"🎉 Сегодня {tb} ТБ за всё время"
    return None


# The hint goes by the User-Agent of the current request, so only the outdated device sees it.
APPS = [(re.compile(r"^happ/(\d+)\.(\d+)(?:\.(\d+))?/(\w+)", re.IGNORECASE), "Happ"),
        (re.compile(r"^incy/(\d+)\.(\d+)(?:\.(\d+))?/(\w+)", re.IGNORECASE), "INCY"),
        (re.compile(r"^koala-clash/(\d+)\.(\d+)(?:\.(\d+))?()", re.IGNORECASE), "Koala"),
        # "FlClashX/v0.5.8 core/v1.19.34 Platform/android", older builds say "FlClash X"
        (re.compile(r"^flclash ?x/v?(\d+)\.(\d+)(?:\.(\d+))?.*?platform/(\w+)", re.IGNORECASE), "FlClashX")]


def parse_ua(ua):
    """(app, platform, (major, minor, patch)) or None"""
    for rx, name in APPS:
        m = rx.match(ua or "")
        if m:
            return name, (m.group(4) or "").lower(), tuple(int(x or 0) for x in m.groups()[:3])
    return None


def outdated(p, latest=None):
    """At least one minor version behind; patch releases don't count."""
    if not p:
        return False
    ref = (latest or versions.latest)(p[0], p[1], log)
    return bool(ref) and p[2][:2] < ref[:2]


def hint(username, ua, stale, latest=None):
    """At most one hint: refresh the subscription, then update the app, then try Happ instead of INCY."""
    if username in stale:
        return "🔄 Обнови подписку"
    p = parse_ua(ua)
    if outdated(p, latest):
        return f"⬆️ Обнови {p[0]}"
    if INCY_TIP and p and p[0] == "INCY":
        return "💡 Лучше поставить Happ"
    return None


def announce(user, now, daily=None, alerts=(), tip=None):
    """Alerts, traffic line, hint, congratulation and holiday, one per line; None if there is nothing.

    daily is {"YYYY-MM-DD": bytes} from by_day. The month is summed from it, not taken from the traffic
    counter, so it's a calendar month whatever reset strategy the user has."""
    t = user.get("userTraffic") or {}
    daily = daily or {}
    lines = list(alerts)
    if t.get("firstConnectedAt"):
        n = days_since(t["firstConnectedAt"], now)
        y, m = month_of(now)
        mb = sum(v for k, v in daily.items() if k.startswith(f"{y}-{m:02d}-"))
        life = f"{size(t.get('lifetimeUsedTrafficBytes') or 0)} за {n} {plural(n, 'день', 'дня', 'дней')}"
        lines.append(f"{size(mb)} в {MONTH_IN[m - 1]} · {life}" if mb else life)
        lines.append(tip)
        lines.append(personal(user, daily.get(now.astimezone(dt.UTC).strftime("%Y-%m-%d"), 0), now))
    lines.append(holiday(local_date(now)))
    lines = [x for x in lines if x]
    return "\n".join(lines) if lines else None


def encode(text):
    """Same as the panel: Happ reads "base64:..." and Cyrillic in a raw header gets mangled."""
    return "base64:" + base64.b64encode(text.encode()).decode()


_cache, _lock = {}, threading.Lock()


def cached(cache, key):
    with _lock:
        hit = cache.get(key)
    return hit[1] if hit and time.monotonic() - hit[0] < CACHE_TTL else None


def remember(cache, key, value):
    with _lock:
        if len(cache) >= CACHE_MAX:
            now = time.monotonic()
            for k in [k for k, (at, _) in cache.items() if now - at >= CACHE_TTL]:
                del cache[k]
            if len(cache) >= CACHE_MAX:
                cache.clear()
        cache[key] = (time.monotonic(), value)


def _token():
    with open(TOKEN_FILE) as f:
        return f.read().strip()


def _get(path):
    """The panel's "response" field, or None on any HTTP error."""
    c = http.client.HTTPConnection(PANEL, timeout=5)
    try:
        # over plain http the panel only accepts requests that look like they came through a reverse proxy
        c.request("GET", "/api" + path, headers={
            "Authorization": "Bearer " + _token(), "X-Forwarded-For": "127.0.0.1", "X-Forwarded-Proto": "https"})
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
            log(f"panel {where}: HTTP {r.status}")
        return None
    return json.loads(body).get("response")


def stats_start(now):
    """First day of the stats we ask for: five months back, for the months table on the personal page."""
    d = now.astimezone(TZ).date().replace(day=1)
    for _ in range(5):
        d = (d - dt.timedelta(days=1)).replace(day=1)
    return d


def panel_user(short):
    """(user, multiplied traffic by day) for a subscription link, or (None, {}). Cached for a minute,
    misses and errors included."""
    hit = cached(_cache, short)
    if hit:
        return hit
    res = (None, {})
    try:
        user = _get("/users/by-short-uuid/" + urllib.parse.quote(short, safe=""))
        daily = {}
        if user:
            try:
                now = dt.datetime.now(dt.UTC)
                st = _get(f"/bandwidth-stats/users/{user['uuid']}?start={stats_start(now)}&end={now:%Y-%m-%d}") or {}
                daily = by_day(st, multipliers())
            except Exception as e:  # noqa: BLE001
                log(f"stats {type(e).__name__}: {e}")
        res = (user, daily)
    except Exception as e:  # noqa: BLE001
        log(f"panel {type(e).__name__}: {e}")
    remember(_cache, short, res)
    return res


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
                    log(f"{fetch.__name__} {type(e).__name__}: {e}")
                    box[0] = time.monotonic() - seconds + 60
            return box[1]
    return get


def _answer(path):
    r = _get(path)
    if r is None:
        raise RuntimeError(f"no answer for {path}")
    return r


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


def status(now):
    """Optional status.json: {"updated": iso, "alerts": [str], "refresh_subscription": [username]}.
    Ignored if older than 20 minutes, so a dead writer doesn't leave stale alerts up."""
    try:
        with open(STATUS_FILE) as f:
            s = json.load(f)
        updated = dt.datetime.fromisoformat(s["updated"])
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=TZ)
        if now - updated > dt.timedelta(minutes=20):
            return [], set()
        return [a for a in s.get("alerts") or [] if isinstance(a, str)][:3], set(s.get("refresh_subscription") or [])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return [], set()


def entrances(username):
    """Optional people.json: {"days": [labels], "people": {username: {row label: cells}}, "title", "note"}."""
    try:
        with open(PEOPLE_FILE) as f:
            s = json.load(f)
        rows = s["people"].get(username)
        if not rows:
            return None
        return {"days": s["days"], "rows": rows, "title": s.get("title"), "note": s.get("note")}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None



SHORT_RX = r"[A-Za-z0-9_-]{6,64}"


def app_of(ua):
    """"Happ 4.11.2" from a device's User-Agent."""
    p = parse_ua(ua)
    if p:
        return f"{p[0]} {'.'.join(map(str, p[2]))}"
    u = (ua or "").lower()
    for k, n in (("rabbit", "RabbitHole"), ("koala", "Koala"), ("flclash", "FlClash"), ("clash", "Clash"), ("incy", "INCY")):
        if k in u:
            return n
    return (ua or "").split("/")[0][:24]


def ago(iso, now):
    """("сегодня" / "вчера" / "3 дня назад", days)"""
    if not iso:
        return "", 0
    d = (local_date(now) - local_date(iso)).days
    return ("сегодня" if d <= 0 else "вчера" if d == 1 else f"{d} {plural(d, 'день', 'дня', 'дней')} назад"), d


def page_hint(username, stale):
    if username in stale:
        return ["Обнови подписку.", f"В приложении остался старый список серверов. Нажми ↻ рядом с {title()} и переподключись."]
    return None


_me = {}


def me_data(short, now):
    """Data for the personal page and the block, cached for a minute; None if the link isn't ours."""
    hit = cached(_me, short)
    if hit:
        return hit
    user, byday = panel_user(short)
    if not user:
        return None
    t = user.get("userTraffic") or {}
    loc = now.astimezone(TZ)
    y, m = month_of(now)   # same month as in the app line
    first = stats_start(now)
    ndays = ((dt.date(y + m // 12, m % 12 + 1, 1)) - dt.timedelta(days=1)).day
    last = loc.day if (y, m) == (loc.year, loc.month) else ndays
    daily = [round(byday.get(f"{y}-{m:02d}-{d:02d}", 0) / 2**30, 4) if d <= last else None for d in range(1, ndays + 1)]
    months, cur = [], first
    while cur <= loc.date():
        months.append([MONTH_NOM[cur.month - 1], round(sum(v for k, v in byday.items() if k.startswith(f"{cur:%Y-%m}-")) / 2**30, 4)])
        cur = (cur + dt.timedelta(days=32)).replace(day=1)
    while len(months) > 1 and not months[0][1]:      # skip months before the first connection
        months.pop(0)
    mb = sum(v for k, v in byday.items() if k.startswith(f"{y}-{m:02d}-"))
    _, stale = status(now)
    devs = []
    for x in sorted((_get(f"/hwid/devices/{user['uuid']}") or {}).get("devices") or [], key=lambda x: x.get("updatedAt") or "", reverse=True):
        when, d = ago(x.get("updatedAt") or x.get("createdAt"), now)
        p, tag = parse_ua(x.get("userAgent")), None
        if d > OLD_DAYS:
            tag = "давно не заходили"
        elif outdated(p):
            tag = f"обнови {p[0]}"
        devs.append({"name": x.get("deviceModel") or x.get("platform") or "устройство",
                     "sub": " · ".join(v for v in (f"{x.get('platform') or ''} {x.get('osVersion') or ''}".strip(), app_of(x.get("userAgent"))) if v),
                     "when": when, "old": d > OLD_DAYS, "tag": tag})
    n = days_since(t["firstConnectedAt"], now) if t.get("firstConnectedAt") else 0
    exp = user.get("expireAt")
    d = {"title": title(), "name": user.get("username") or "", "hint": page_hint(user.get("username"), stale),
         "meta": (f"Подписка до {local_date(exp):%d.%m.%Y}. " if exp else "") + f"Данные на {loc:%d.%m, %H:%M} ({TZ_LABEL}).",
         "month_in": MONTH_IN[m - 1], "month_of": MONTH_OF[m - 1], "month": size(mb),
         "life": size(t.get("lifetimeUsedTrafficBytes") or 0), "days": f"{n} {plural(n, 'день', 'дня', 'дней')}",
         "daily": daily, "months": months, "devices": devs, "limit": device_limit(user),
         "ent": entrances(user.get("username")), "setup": "/" + short, "me": "/me/" + short}
    remember(_me, short, d)
    return d


def block_data(d):
    return {k: d[k] for k in ("month_in", "month", "life", "limit", "hint", "me")} | {"devices": len(d["devices"])}



def short_uuid(path):
    """/<shortUuid>[/json|/mihomo...][?...] -> shortUuid"""
    seg = urllib.parse.urlsplit(path).path.strip("/").split("/")
    return seg[0] if seg and seg[0] else None


def rewrite(headers, path, now=None, ua="", latest=None):
    """Upstream response headers -> headers with our announce added."""
    names = {k.lower() for k, _ in headers}
    # the panel's own announce (happAnnounce, device limit reached) wins
    if "subscription-userinfo" not in names or "announce" in names:
        return headers
    short = short_uuid(path)
    if not short or not re.fullmatch(SHORT_RX, short):
        return headers
    user, daily = panel_user(short)
    if not user:
        return headers
    now = now or dt.datetime.now(dt.UTC)
    alerts, stale = status(now)
    text = announce(user, now, daily, alerts, hint(user.get("username"), ua, stale, latest))
    return headers + [("announce", encode(text[:MAX_LEN]))] if text else headers


def log(msg):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), msg, file=sys.stderr, flush=True)


PRIVATE = [("Cache-Control", "no-store"), ("X-Robots-Tag", "noindex, nofollow"), ("Referrer-Policy", "no-referrer")]
BODY_TAG = re.compile(rb"<body[^>]*>", re.IGNORECASE)


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, status, body, ctype, cache="no-store"):
        self.send_response_only(status)
        headers = [("Content-Type", ctype), ("Cache-Control", cache), *PRIVATE[1:],
                   ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "DENY"),
                   ("Content-Length", str(len(body)))]
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _me(self, short):
        try:
            d = me_data(short, dt.datetime.now(dt.UTC))
        except Exception as e:  # noqa: BLE001
            log(f"me {type(e).__name__}: {e}")
            d = None
        if not d:
            self._send(404, b"not found", "text/plain")
            return
        self._send(200, page.page(d).encode(), "text/html; charset=utf-8")

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        static = {"/logo.svg": "logo.svg", "/favicon.svg": "favicon.svg", "/assets/favicon.svg": "favicon.svg"}
        if path in static:
            try:
                with open(os.path.join(STATIC_DIR, static[path]), "rb") as f:
                    body = f.read()
                self._send(200, body, "image/svg+xml", "public, max-age=86400")
                return
            except OSError:
                pass
        m = re.fullmatch(rf"/me/({SHORT_RX})/?", path)
        if m:
            self._me(m.group(1))
        else:
            self._proxy()

    def _refuse(self, status):
        self.close_connection = True
        self.send_error(status)

    def _proxy(self):
        if "chunked" in self.headers.get("Transfer-Encoding", "").lower():
            self._refuse(501)   # we don't read chunked bodies, and the next request would come out garbled
            return
        n = self.headers.get("Content-Length") or "0"
        if not n.isdigit() or int(n) > MAX_BODY:
            self._refuse(400 if not n.isdigit() else 413)
            return
        body = self.rfile.read(int(n)) if int(n) else None
        fwd = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
        # a browser opening the subscription page: get it uncompressed to put the block in (~110 KB)
        sm = re.fullmatch(rf"/({SHORT_RX})/?", urllib.parse.urlsplit(self.path).path)
        inject = self.command == "GET" and sm and "text/html" in self.headers.get("Accept", "")
        if inject:
            fwd = {k: v for k, v in fwd.items() if k.lower() != "accept-encoding"}
        c = http.client.HTTPConnection(UPSTREAM, timeout=60)
        try:
            c.request(self.command, self.path, body=body, headers=fwd)
            r = c.getresponse()
            data = r.read()
        except Exception as e:  # noqa: BLE001
            log(f"upstream {type(e).__name__}: {e}")
            self._refuse(502)
            return
        finally:
            c.close()
        out = [(k, v) for k, v in r.getheaders() if k.lower() not in HOP]
        try:
            out = rewrite(out, self.path, ua=self.headers.get("User-Agent", ""))
        except Exception as e:  # noqa: BLE001
            log(f"rewrite {type(e).__name__}: {e}")
        hd = {k.lower(): v for k, v in out}
        tag = BODY_TAG.search(data) if inject and r.status == 200 else None
        if tag and "text/html" in hd.get("content-type", "") and not hd.get("content-encoding"):
            try:
                d = me_data(sm.group(1), dt.datetime.now(dt.UTC))
                if d:
                    data = data[:tag.end()] + page.block(block_data(d)).encode() + data[tag.end():]
                    # the page now has this person's numbers in it
                    drop = {"etag", "last-modified"} | {k.lower() for k, _ in PRIVATE}
                    out = [(k, v) for k, v in out if k.lower() not in drop] + PRIVATE
            except Exception as e:  # noqa: BLE001
                log(f"block {type(e).__name__}: {e}")
        length = str(len(data))
        if self.command == "HEAD":   # no body, keep the length upstream would have sent
            length = r.getheader("Content-Length") or "0"
        self.send_response_only(r.status, r.reason)
        for k, v in out:
            self.send_header(k, v)
        self.send_header("Content-Length", length)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    do_HEAD = do_GET
    do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _proxy

    def log_message(self, fmt, *args):
        pass


def main():
    srv = http.server.ThreadingHTTPServer(("0.0.0.0", LISTEN), Handler)
    srv.daemon_threads = True
    try:
        _token()
    except OSError as e:
        log(f"can't read the panel token ({e}); the container runs as uid 65534, see README")
    log(f"subwrap :{LISTEN} -> {UPSTREAM}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
