#!/usr/bin/env python3
"""subwrap: a proxy in front of the Remnawave subscription page that adds a personal `announce` line for each user.

    client → reverse proxy (Caddy) → subwrap :8080 → remnawave-subscription-page:3010
                                       └ the person behind the link → panel API (cached for a minute)

The response body (server configs, the browser page) goes through byte for byte. subwrap only adds the
`announce` header to responses that carry a subscription (`subscription-userinfo`), and only if the panel
hasn't set its own announce. Put subwrap and the subscription page behind one reverse_proxy with
`lb_policy first`: if subwrap is down, people get their subscription as before, just without the line.

The line: «34 ГБ в ноябре · 1,2 ТБ за 214 дней». The month comes from the panel's daily stats, the days from the
first connection (firstConnectedAt), the total from lifetimeUsedTrafficBytes. Units are binary, like Happ's own
traffic bar. Everything is in panel units, that is with node consumption multipliers: the panel counts a user's
traffic multiplied, but its daily stats come raw, per node, so subwrap multiplies them by the same coefficients.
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
import page  # noqa: E402
import versions  # noqa: E402

UPSTREAM = os.environ.get("UPSTREAM", "remnawave-subscription-page:3010")
PANEL = os.environ.get("PANEL", "remnawave:3000")
TOKEN_FILE = os.environ.get("TOKEN_FILE", "/run/subwrap/token")
LISTEN = int(os.environ.get("PORT", "8080"))
# Dates are local: «first day», «this month», holidays. A fixed offset: Moscow has no daylight saving time,
# and the slim Python images have no time zone database.
TZ = dt.timezone(dt.timedelta(hours=float(os.environ.get("TZ_OFFSET", "3"))))
TZ_LABEL = os.environ.get("TZ_LABEL", "МСК")
HOLIDAYS = os.environ.get("HOLIDAYS", "ru")            # ru | off
INCY_TIP = os.environ.get("INCY_TIP", "0") == "1"      # suggest Happ to INCY users
STATUS_FILE = os.environ.get("STATUS_FILE", "/run/subwrap/status/status.json")
PEOPLE_FILE = os.environ.get("PEOPLE_FILE", "/run/subwrap/status/people.json")
STATIC_DIR = os.environ.get("STATIC_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "static"))
OLD_DAYS = int(os.environ.get("OLD_DAYS", "14"))       # «давно не заходили»
CACHE_TTL = 60
MAX_LEN = 200            # Happ shows no more than 200 characters of an announce
# hop-by-hop headers are never forwarded (the body is read whole and sent with Content-Length)
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers",
       "transfer-encoding", "upgrade", "content-length"}


# ---------- text ----------

def plural(n, one, few, many):
    """1 день, 2 дня, 5 дней, 11 дней, 21 день, 111 дней."""
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def size(b):
    """Binary units, like Happ's traffic bar (1299·10⁹ bytes show there as «1209 GB»): 850 МБ, 4,5 ГБ, 1,2 ТБ."""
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
    t = dt.datetime.fromisoformat(iso_or_dt.replace("Z", "+00:00")) if isinstance(iso_or_dt, str) else iso_or_dt
    return t.astimezone(TZ).date()


def days_since(first_iso, now):
    """The day of the first connection is day one: connected today — «за 1 день»."""
    return max((local_date(now) - local_date(first_iso)).days + 1, 1)


def easter(y):
    """Orthodox Easter (Julian computus + 13 days, right for 1900–2099)."""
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
    """A Russian holiday on this date, or None."""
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
    """The month to show: the current one; on the 1st, while the new month is almost empty, the previous one."""
    d = local_date(now)
    if d.day == 1:
        d = d - dt.timedelta(days=1)
    return d.year, d.month


def personal(user, today_bytes, now):
    """A personal congratulation: anniversary of the first connection, a round day, a new terabyte in total."""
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
    if today_bytes and life // 2**40 > (life - today_bytes) // 2**40:
        return f"🎉 Сегодня {life // 2**40} ТБ за всё время"
    return None


# ---------- app versions ----------
# The version comes from the User-Agent of this very request, so the hint lands on the device that is behind.
APPS = [(re.compile(r"^happ/(\d+)\.(\d+)(?:\.(\d+))?/(\w+)", re.I), "Happ"),
        (re.compile(r"^incy/(\d+)\.(\d+)(?:\.(\d+))?/(\w+)", re.I), "INCY"),
        (re.compile(r"^koala-clash/(\d+)\.(\d+)(?:\.(\d+))?()", re.I), "Koala"),
        # «FlClashX/v0.5.8 core/v1.19.34 Platform/android»; old builds called themselves «FlClash X»
        (re.compile(r"^flclash ?x/v?(\d+)\.(\d+)(?:\.(\d+))?.*?platform/(\w+)", re.I), "FlClashX")]


def parse_ua(ua):
    """→ (app, platform, (major, minor, patch)) or None."""
    for rx, name in APPS:
        m = rx.match(ua or "")
        if m:
            return name, (m.group(4) or "").lower(), tuple(int(x or 0) for x in m.groups()[:3])
    return None


def outdated(p, latest=None):
    """Behind the latest release by at least a minor version; bug-fix releases don't count."""
    if not p:
        return False
    ref = (latest or versions.latest)(p[0], p[1], log)
    return bool(ref) and p[2][:2] < ref[:2]


def hint(username, ua, stale, latest=None):
    """One hint or None, in order: old server list → old app → INCY instead of Happ."""
    if username in stale:
        return "🔄 Обнови подписку"
    p = parse_ua(ua)
    if outdated(p, latest):
        return f"⬆️ Обнови {p[0]}"
    if INCY_TIP and p and p[0] == "INCY":
        return "💡 Лучше поставить Happ"
    return None


def announce(user, now, daily=None, alerts=(), tip=None):
    """The announce text: alerts, «34 ГБ в ноябре · 1,2 ТБ за 214 дней», hint, congratulation, holiday; None if empty.

    daily — traffic by day {"YYYY-MM-DD": bytes} (panel days, UTC), already multiplied, see by_day. The month is
    summed from it rather than taken from the traffic bar, so it is a calendar month whatever the reset strategy."""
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
        lines.append(personal(user, daily.get(now.astimezone(dt.timezone.utc).strftime("%Y-%m-%d"), 0), now))
    lines.append(holiday(local_date(now)))
    lines = [x for x in lines if x]
    return "\n".join(lines) if lines else None


def encode(text):
    """Like the panel does: Happ understands «base64:…» (Cyrillic in a raw header breaks)."""
    return "base64:" + base64.b64encode(text.encode()).decode()


# ---------- panel ----------

_cache, _lock = {}, threading.Lock()


def _token():
    return open(TOKEN_FILE).read().strip()


def _get(path):
    c = http.client.HTTPConnection(PANEL, timeout=5)
    # over plain http the panel only talks to requests that come «from a reverse proxy»
    c.request("GET", "/api" + path, headers={
        "Authorization": "Bearer " + _token(), "X-Forwarded-For": "127.0.0.1", "X-Forwarded-Proto": "https"})
    r = c.getresponse()
    body = r.read()
    if r.status != 200:
        log(f"panel {path.split('?')[0]}: HTTP {r.status}")
        return None
    return json.loads(body).get("response")


def panel_user(short):
    """(user, multiplied traffic by day since the 1st of last month) by short link; cached for a minute,
    failures included."""
    with _lock:
        hit = _cache.get(short)
        if hit and time.monotonic() - hit[0] < CACHE_TTL:
            return hit[1]
    res = (None, {})
    try:
        user = _get("/users/by-short-uuid/" + urllib.parse.quote(short, safe=""))
        daily = {}
        if user:
            try:   # from the 1st of last month: the month line, «a new terabyte today», last month's total on the 1st
                now = dt.datetime.now(dt.timezone.utc)
                frm = (now.replace(day=1) - dt.timedelta(days=1)).replace(day=1).strftime("%Y-%m-%d")
                st = _get(f"/bandwidth-stats/users/{user['uuid']}?start={frm}&end={now:%Y-%m-%d}") or {}
                daily = by_day(st, multipliers())
            except Exception as e:  # noqa: BLE001
                log(f"stats {type(e).__name__}: {e}")
        res = (user, daily)
    except Exception as e:  # noqa: BLE001 — any trouble with the panel means just no line
        log(f"panel {type(e).__name__}: {e}")
    with _lock:
        _cache[short] = (time.monotonic(), res)
    return res


def _every(seconds, fetch, default):
    """A value refreshed at most once per `seconds`; a failed refresh keeps the old value."""
    box = [0.0, default]

    def get():
        if time.monotonic() - box[0] > seconds:
            try:
                box[1] = fetch()
            except Exception as e:  # noqa: BLE001
                log(f"{fetch.__name__} {type(e).__name__}: {e}")
            box[0] = time.monotonic()
        return box[1]
    return get


def _multipliers():
    return {n["uuid"]: n.get("consumptionMultiplier") or 1 for n in _get("/nodes") or []}


def _settings():
    return _get("/subscription-settings") or {}


multipliers = _every(600, _multipliers, {})   # {node uuid: user consumption multiplier}, set on the node's card
settings = _every(600, _settings, {})         # subscription title and the default device limit


def title():
    return settings().get("profileTitle") or "VPN"


def device_limit(user):
    """The user's own device limit, else the panel's default if HWID limits are on; None if there is no limit."""
    if user.get("hwidDeviceLimit"):
        return user["hwidDeviceLimit"]
    hw = settings().get("hwidSettings") or {}
    return hw.get("fallbackDeviceLimit") if hw.get("enabled") else None


def by_day(st, mult):
    """bandwidth-stats → {day: bytes, multiplied}. The panel returns raw bytes per node (series) while it keeps
    the user's counter multiplied; multiply the same way. An unknown (deleted) node counts with 1."""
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
    """Optional status.json: {"updated": iso, "alerts": [str], "refresh_subscription": [username]}. A file older than
    20 minutes is ignored: whatever writes it has stopped, so say nothing rather than something stale."""
    try:
        s = json.load(open(STATUS_FILE))
        if now - dt.datetime.fromisoformat(s["updated"]) > dt.timedelta(minutes=20):
            return [], set()
        return [a for a in s.get("alerts", []) if isinstance(a, str)][:3], set(s.get("refresh_subscription") or [])
    except (OSError, ValueError, KeyError):
        return [], set()


def entrances(username):
    """Optional people.json: {"days": [labels], "people": {username: {row label: [cell per day]}}}."""
    try:
        s = json.load(open(PEOPLE_FILE))
        rows = s["people"].get(username)
        return {"days": s["days"], "rows": rows} if rows else None
    except (OSError, ValueError, KeyError):
        return None


# ---------- personal page and the block on the subscription page ----------

SHORT_RX = r"[A-Za-z0-9_-]{6,64}"


def app_of(ua):
    """App name with version from a device's User-Agent."""
    p = parse_ua(ua)
    if p:
        return f"{p[0]} {'.'.join(map(str, p[2]))}"
    u = (ua or "").lower()
    for k, n in (("rabbit", "RabbitHole"), ("koala", "Koala"), ("flclash", "FlClash"), ("clash", "Clash"), ("incy", "INCY")):
        if k in u:
            return n
    return (ua or "").split("/")[0][:24]


def ago(iso, now):
    """(«сегодня» / «вчера» / «3 дня назад», days)."""
    d = (local_date(now) - local_date(iso)).days
    return ("сегодня" if d <= 0 else "вчера" if d == 1 else f"{d} {plural(d, 'день', 'дня', 'дней')} назад"), d


def page_hint(username, stale):
    if username in stale:
        return ["Обнови подписку.", f"В приложении остался старый список серверов. Нажми ↻ рядом с {title()} и переподключись."]
    return None


_me = {}


def me_data(short, now):
    """Everything for the personal page and the block; cached for a minute. None — not our link."""
    hit = _me.get(short)
    if hit and time.monotonic() - hit[0] < CACHE_TTL:
        return hit[1]
    user, _ = panel_user(short)
    if not user:
        return None
    t = user.get("userTraffic") or {}
    loc = now.astimezone(TZ)
    y, m = loc.year, loc.month
    first = dt.date(y, m, 1)
    for _ in range(5):
        first = (first - dt.timedelta(days=1)).replace(day=1)
    st = _get(f"/bandwidth-stats/users/{user['uuid']}?start={first}&end={loc:%Y-%m-%d}") or {}
    byday = by_day(st, multipliers())
    ndays = ((dt.date(y + m // 12, m % 12 + 1, 1)) - dt.timedelta(days=1)).day
    daily = [round(byday.get(f"{y}-{m:02d}-{d:02d}", 0) / 2**30, 4) if d <= loc.day else None for d in range(1, ndays + 1)]
    months, cur = [], first
    while cur <= loc.date():
        months.append([MONTH_NOM[cur.month - 1], round(sum(v for k, v in byday.items() if k.startswith(f"{cur:%Y-%m}-")) / 2**30, 4)])
        cur = (cur + dt.timedelta(days=32)).replace(day=1)
    while len(months) > 1 and not months[0][1]:      # months before the first connection are not shown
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
    _me[short] = (time.monotonic(), d)
    return d


def block_data(d):
    return {k: d[k] for k in ("month_in", "month", "life", "limit", "hint", "me")} | {"devices": len(d["devices"])}


# ---------- proxy ----------

def short_uuid(path):
    """/<shortUuid>[/json|/mihomo…][?…] → shortUuid."""
    seg = urllib.parse.urlsplit(path).path.strip("/").split("/")
    return seg[0] if seg and seg[0] else None


def rewrite(headers, path, now=None, ua="", latest=None):
    """Response headers as (name, value) pairs → new list. A pure function, covered by the tests."""
    names = {k.lower() for k, _ in headers}
    # an announce from the panel wins: with happAnnounce set or «device limit reached» it is the panel's message
    if "subscription-userinfo" not in names or "announce" in names:
        return headers
    short = short_uuid(path)
    user, daily = panel_user(short) if short else (None, {})
    if not user:                          # not our link or the panel is silent: the response as is
        return headers
    now = now or dt.datetime.now(dt.timezone.utc)
    alerts, stale = status(now)
    text = announce(user, now, daily, alerts, hint(user.get("username"), ua, stale, latest))
    return headers + [("announce", encode(text[:MAX_LEN]))] if text else headers


def log(msg):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), msg, file=sys.stderr, flush=True)


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send(self, status, body, ctype, cache="no-store"):
        self.send_response_only(status)
        for k, v in (("Content-Type", ctype), ("Cache-Control", cache), ("X-Robots-Tag", "noindex, nofollow"),
                     ("Referrer-Policy", "no-referrer"), ("Content-Length", str(len(body)))):
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _me(self, short):
        try:
            d = me_data(short, dt.datetime.now(dt.timezone.utc))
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
                body = open(os.path.join(STATIC_DIR, static[path]), "rb").read()
                self._send(200, body, "image/svg+xml", "public, max-age=86400")
                return
            except OSError:
                pass
        m = re.fullmatch(rf"/me/({SHORT_RX})/?", path)
        if m:
            self._me(m.group(1))
        else:
            self._proxy()

    def _proxy(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else None
        fwd = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
        # the subscription page in a browser: ask for it uncompressed to insert the block (~110 KB, fine)
        sm = re.fullmatch(rf"/({SHORT_RX})/?", urllib.parse.urlsplit(self.path).path)
        inject = self.command == "GET" and sm and "text/html" in self.headers.get("Accept", "")
        if inject:
            fwd = {k: v for k, v in fwd.items() if k.lower() != "accept-encoding"}
        try:
            c = http.client.HTTPConnection(UPSTREAM, timeout=60)
            c.request(self.command, self.path, body=body, headers=fwd)
            r = c.getresponse()
            data = r.read()
        except Exception as e:  # noqa: BLE001
            log(f"upstream {type(e).__name__}: {e}")
            self.send_error(502)
            return
        out = [(k, v) for k, v in r.getheaders() if k.lower() not in HOP]
        try:
            out = rewrite(out, self.path, ua=self.headers.get("User-Agent", ""))
        except Exception as e:  # noqa: BLE001 — the line failed: the response as is
            log(f"rewrite {type(e).__name__}: {e}")
        hd = {k.lower(): v for k, v in out}
        if inject and r.status == 200 and "text/html" in hd.get("content-type", "") and not hd.get("content-encoding") \
                and b"<body>" in data:
            try:
                d = me_data(sm.group(1), dt.datetime.now(dt.timezone.utc))
                if d:
                    data = data.replace(b"<body>", b"<body>" + page.block(block_data(d)).encode(), 1)
                    out = [(k, v) for k, v in out if k.lower() != "etag"]
            except Exception as e:  # noqa: BLE001 — no block: the page as is
                log(f"block {type(e).__name__}: {e}")
        self.send_response_only(r.status, r.reason)
        for k, v in out:
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _proxy

    def log_message(self, fmt, *args):
        pass


def main():
    srv = http.server.ThreadingHTTPServer(("0.0.0.0", LISTEN), Handler)
    srv.daemon_threads = True
    log(f"subwrap :{LISTEN} → {UPSTREAM}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
