"""Which app a request comes from, by User-Agent, and whether it's outdated.

The hint goes by the User-Agent of the current request, so only the outdated device sees it.
To add an app, add a pattern to APPS and a source to versions.SOURCES.
"""
import re

from . import config, versions

# (pattern, name); the groups are major, minor, patch, platform
APPS = [(re.compile(r"^happ/(\d+)\.(\d+)(?:\.(\d+))?/(\w+)", re.IGNORECASE), "Happ"),
        (re.compile(r"^incy/(\d+)\.(\d+)(?:\.(\d+))?/(\w+)", re.IGNORECASE), "INCY"),
        (re.compile(r"^koala-clash/(\d+)\.(\d+)(?:\.(\d+))?()", re.IGNORECASE), "Koala"),
        # "FlClashX/v0.5.8 core/v1.19.34 Platform/android", older builds say "FlClash X"
        (re.compile(r"^flclash ?x/v?(\d+)\.(\d+)(?:\.(\d+))?.*?platform/(\w+)", re.IGNORECASE), "FlClashX")]

# apps we can only name, for the device list
NAMES = (("rabbit", "RabbitHole"), ("koala", "Koala"), ("flclash", "FlClash"), ("clash", "Clash"), ("incy", "INCY"))


def parse_ua(ua):
    """(app, platform, (major, minor, patch)) or None"""
    for rx, name in APPS:
        m = rx.match(ua or "")
        if m:
            return name, (m.group(4) or "").lower(), tuple(int(x or 0) for x in m.groups()[:3])
    return None


def app_of(ua):
    """"Happ 4.11.2" from a device's User-Agent."""
    p = parse_ua(ua)
    if p:
        return f"{p[0]} {'.'.join(map(str, p[2]))}"
    u = (ua or "").lower()
    for k, n in NAMES:
        if k in u:
            return n
    return (ua or "").split("/")[0][:24]


def outdated(p, latest=None):
    """At least one minor version behind; patch releases don't count."""
    if not p:
        return False
    ref = (latest or versions.latest)(p[0], p[1])
    return bool(ref) and p[2][:2] < ref[:2]


def hint(username, ua, stale, latest=None):
    """At most one hint: refresh the subscription, then update the app, then try Happ instead of INCY."""
    if username in stale:
        return "🔄 Обнови подписку"
    p = parse_ua(ua)
    if outdated(p, latest):
        return f"⬆️ Обнови {p[0]}"
    if config.INCY_TIP and p and p[0] == "INCY":
        return "💡 Лучше поставить Happ"
    return None
