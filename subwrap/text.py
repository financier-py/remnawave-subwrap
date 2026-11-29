"""The announce line: sizes, day counts, months, congratulations and holidays, all in Russian.

Example: "34 ГБ в ноябре · 1,2 ТБ за 214 дней". The month is summed from the panel's daily stats, the days
are counted from firstConnectedAt, the total is lifetimeUsedTrafficBytes. Sizes are binary, as in Happ.
"""
import base64
import datetime as dt

from . import config

MONTH_IN = ["январе", "феврале", "марте", "апреле", "мае", "июне", "июле", "августе", "сентябре", "октябре", "ноябре", "декабре"]
MONTH_NOM = ["январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь"]
MONTH_OF = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"]

FIXED = {(12, 31): "🎄 С наступающим Новым годом!", (1, 7): "⭐ С Рождеством!",
         (2, 14): "💌 С Днём святого Валентина!", (2, 23): "🎖 С Днём защитника Отечества!",
         (3, 8): "🌷 С 8 Марта!", (4, 12): "🚀 С Днём космонавтики!", (5, 1): "🌸 С Праздником Весны и Труда!",
         (5, 9): "🎗 С Днём Победы!", (6, 12): "🇷🇺 С Днём России!", (9, 1): "📚 С Днём знаний!",
         (11, 4): "🤝 С Днём народного единства!"}


def plural(n, one, few, many):
    """1 день, 2 дня, 5 дней, 11 дней, 21 день"""
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def days(n):
    return f"{n} {plural(n, 'день', 'дня', 'дней')}"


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
    return t.astimezone(config.TZ).date()


def days_since(first_iso, now):
    """Days since the first connection, that day being day 1."""
    return max((local_date(now) - local_date(first_iso)).days + 1, 1)


def month_of(now):
    """(year, month) to show; on the 1st it's still the previous month, the new one is empty."""
    d = local_date(now)
    if d.day == 1:
        d = d - dt.timedelta(days=1)
    return d.year, d.month


def month_sum(daily, y, m):
    return sum(v for k, v in daily.items() if k.startswith(f"{y}-{m:02d}-"))


def easter(y):
    """Orthodox Easter (Julian computus + 13 days, valid for 1900-2099)."""
    a, b, c = y % 4, y % 7, y % 19
    d = (19 * c + 15) % 30
    e = (2 * a + 4 * b - d + 34) % 7
    m, day = divmod(d + e + 114, 31)
    return dt.date(y, m, day + 1) + dt.timedelta(days=13)


def holiday(d):
    if config.HOLIDAYS != "ru":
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


def announce(user, now, daily=None, alerts=(), tip=None):
    """Alerts, traffic line, hint, congratulation and holiday, one per line; None if there is nothing.

    daily is {"YYYY-MM-DD": bytes} from panel.by_day. The month is summed from it, not taken from the traffic
    counter, so it's a calendar month whatever reset strategy the user has."""
    t = user.get("userTraffic") or {}
    daily = daily or {}
    lines = list(alerts)
    if t.get("firstConnectedAt"):
        n = days_since(t["firstConnectedAt"], now)
        y, m = month_of(now)
        mb = month_sum(daily, y, m)
        life = f"{size(t.get('lifetimeUsedTrafficBytes') or 0)} за {days(n)}"
        lines.append(f"{size(mb)} в {MONTH_IN[m - 1]} · {life}" if mb else life)
        lines.append(tip)
        lines.append(personal(user, daily.get(now.astimezone(dt.UTC).strftime("%Y-%m-%d"), 0), now))
    lines.append(holiday(local_date(now)))
    lines = [x for x in lines if x]
    return "\n".join(lines) if lines else None


def encode(text):
    """Same as the panel: Happ reads "base64:..." and Cyrillic in a raw header gets mangled."""
    return "base64:" + base64.b64encode(text.encode()).decode()
