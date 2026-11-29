"""Tests on made-up data: python3 test_subwrap.py (and python3 test_http.py for the proxy itself)"""
import base64
import datetime as dt
import json
import tempfile

import page as P
import subwrap as S
import versions as V

STATUS = S.status   # main() stubs it out further down
NOW = dt.datetime(2026, 11, 14, 1, 0, tzinfo=dt.UTC)   # 04:00 MSK


def dec(h):
    v = dict(h)["announce"]
    assert v.startswith("base64:")
    return base64.b64decode(v[7:]).decode()


def main():
    for n, w in [(1, "день"), (2, "дня"), (4, "дня"), (5, "дней"), (11, "дней"), (12, "дней"), (14, "дней"),
                 (21, "день"), (22, "дня"), (111, "дней"), (112, "дней"), (214, "дней"), (1001, "день")]:
        assert S.plural(n, "день", "дня", "дней") == w, (n, w)

    G, T = 2**30, 2**40
    for b, s in [(0, "0 МБ"), (1, "1 МБ"), (900 * 2**20, "900 МБ"), (G, "1 ГБ"), (int(4.5 * G), "4,5 ГБ"),
                 (int(9.96 * G), "10 ГБ"), (640 * G, "640 ГБ"), (1299 * 10**9, "1,2 ТБ"), (2 * T, "2 ТБ")]:
        assert S.size(b) == s, (b, S.size(b), s)

    # days go by MSK: connected 13.11 23:30 MSK (20:30 UTC), now 14.11 04:00 MSK, so day 2
    assert S.days_since("2026-11-13T20:30:00.000Z", NOW) == 2
    assert S.days_since("2026-11-14T00:30:00.000Z", NOW) == 1          # today in MSK
    assert S.days_since("2026-04-15T10:00:00.000Z", NOW) == 214

    u = {"userTraffic": {"firstConnectedAt": "2026-04-15T10:00:00.000Z", "lifetimeUsedTrafficBytes": 1299 * 10**9}}
    assert S.announce(u, NOW) == "1,2 ТБ за 214 дней"                     # nothing this month, only the total
    nov = {"2026-10-31": 50 * G, "2026-11-01": 4 * G, "2026-11-14": 30 * G}
    assert S.announce(u, NOW, nov) == "34 ГБ в ноябре · 1,2 ТБ за 214 дней"
    first = dt.datetime(2026, 12, 1, 9, 0, tzinfo=dt.UTC)      # on the 1st, last month's total
    assert S.announce(u, first, {"2026-11-14": 30 * G, "2026-12-01": G}).startswith("30 ГБ в ноябре · ")
    # daily stats are raw per node, the counter includes multipliers
    st = {"categories": ["2026-11-20", "2026-11-21"], "sparklineData": [6 * G, 10 * G],
          "series": [{"uuid": "ru1", "data": [5 * G, 10 * G]}, {"uuid": "nl", "data": [G, 0]}, {"uuid": "old", "data": [0, 0]}]}
    assert S.by_day(st, {"ru1": 4, "nl": 2}) == {"2026-11-20": 22 * G, "2026-11-21": 40 * G}
    assert S.by_day({"categories": ["2026-11-20"], "sparklineData": [G]}, {}) == {"2026-11-20": G}   # no per-node series: as is
    x4 = {"userTraffic": {"firstConnectedAt": "2026-11-11T12:08:15Z", "lifetimeUsedTrafficBytes": 62 * G}}
    assert S.announce(x4, NOW, S.by_day(st, {"ru1": 4, "nl": 2})) == "62 ГБ в ноябре · 62 ГБ за 4 дня"
    assert S.month_of(dt.datetime(2026, 11, 30, 22, 0, tzinfo=dt.UTC)) == (2026, 11)   # 01:00 MSK on Dec 1 is still November
    assert S.announce({"userTraffic": {"firstConnectedAt": None}}, NOW) is None

    assert S.short_uuid("/AbCd123/json?x=1") == "AbCd123" and S.short_uuid("/") is None

    # holidays: Easter, Maslenitsa, Programmer's Day, New Year
    assert [S.easter(y) for y in (2025, 2026, 2027)] == [dt.date(2025, 4, 20), dt.date(2026, 4, 12), dt.date(2027, 5, 2)]
    D = dt.date
    assert S.holiday(D(2026, 2, 16)) == S.holiday(D(2026, 2, 22)) == "🥞 Масленица!" and S.holiday(D(2026, 2, 23)) == "🎖 С Днём защитника Отечества!"
    assert S.holiday(D(2026, 9, 13)) == "💻 С Днём программиста!" and S.holiday(D(2028, 9, 12)) == "💻 С Днём программиста!"
    assert S.holiday(D(2027, 1, 3)) == "🎄 С Новым годом!" and S.holiday(D(2027, 1, 7)) == "⭐ С Рождеством!"
    assert S.holiday(D(2026, 12, 31)) == "🎄 С наступающим Новым годом!" and S.holiday(D(2026, 11, 14)) is None
    assert S.holiday(D(2026, 11, 4)) == "🤝 С Днём народного единства!"

    # congratulations: anniversary, round day, new terabyte today
    def U(first, life):
        return {"userTraffic": {"firstConnectedAt": first, "lifetimeUsedTrafficBytes": life}}
    assert S.personal(U("2025-11-14T08:00:00Z", 0), 0, NOW) == "🎉 Ровно год с первого подключения"
    assert S.personal(U("2023-11-14T08:00:00Z", 0), 0, NOW) == "🎉 Ровно 3 года с первого подключения"
    assert S.personal(U("2026-08-07T08:00:00Z", 0), 0, NOW) == "🎉 Сегодня 100-й день"
    assert S.personal(U("2026-04-15T10:00:00Z", T + 5 * G), 10 * G, NOW) == "🎉 Сегодня 1 ТБ за всё время"
    assert S.personal(U("2026-04-15T10:00:00Z", T + 5 * G), 2 * G, NOW) is None
    assert S.personal(U("2026-04-15T10:00:00Z", 5 * G), 10 * G, NOW) is None     # not "0 ТБ"
    assert S.ago(None, NOW) == ("", 0)
    # all together: alert, totals, holiday
    xmas = dt.datetime(2026, 12, 31, 9, 0, tzinfo=dt.UTC)
    assert S.announce(U("2026-09-22T10:00:00Z", 640 * G), xmas, 0, ["⚠️ RU2 🔒 сейчас не работает"]) == \
        "⚠️ RU2 🔒 сейчас не работает\n640 ГБ за 101 день\n🎄 С наступающим Новым годом!"

    S.panel_user = lambda short: (u, nov) if short == "AbCd123" else (None, {})
    # hints: the latest versions come from the stores (versions.py); here a stub
    REF = {("Happ", "android"): (4, 11, 2), ("Happ", "ios"): (6, 4, 0), ("Happ", "windows"): (4, 8, 3), ("Koala", ""): (1, 6, 1)}
    L = lambda app, platform, log=None: REF.get((app, platform))
    assert S.hint("x", "Happ/4.8.0/Android/17921", set(), L) == "⬆️ Обнови Happ"
    assert S.hint("x", "Happ/4.11.0/Android/1", set(), L) is None            # behind only by a bug-fix release
    assert S.hint("x", "Happ/2.1.0/Windows/26091", set(), L) == "⬆️ Обнови Happ"
    assert S.hint("x", "Happ/6.4.0/ios/1", set(), L) is None
    assert S.hint("x", "koala-clash/1.5.0", set(), L) == "⬆️ Обнови Koala"
    S.INCY_TIP = False                                                       # whatever INCY_TIP the env has
    assert S.hint("x", "INCY/3.9.9/android", set(), L) is None
    S.INCY_TIP = True
    assert S.hint("x", "INCY/3.9.9/android", set(), L) == "💡 Лучше поставить Happ"
    S.INCY_TIP = False
    assert S.hint("Agent", "Happ/6.4.0/ios/1", {"Agent"}, L) == "🔄 Обнови подписку"
    assert S.hint("x", "Rabbit-Hole/iOS (1.7.1)", set(), L) is None
    assert S.hint("x", "Happ/1.0.0/Plan9/1", set(), L) is None               # no source for the platform — no hint
    REF[("FlClashX", "android")] = (0, 5, 8)
    assert S.parse_ua("FlClashX/v0.5.8 core/v1.19.34 Platform/android") == ("FlClashX", "android", (0, 5, 8))
    assert S.parse_ua("FlClash X/v0.3.2 Platform/android") == ("FlClashX", "android", (0, 3, 2))
    assert S.hint("x", "FlClash X/v0.3.2 Platform/android", set(), L) == "⬆️ Обнови FlClashX"
    assert S.hint("x", "FlClashX/v0.5.8 core/v1.19.34 Platform/android", set(), L) is None
    assert V.parse("legacy-v0.5.9-pre.1") is None
    assert V.parse("v4.11.2") == (4, 11, 2) and V.parse("6.4") == (6, 4, 0) and V.parse("latest") is None
    assert S.announce(u, NOW, nov, [], "🔄 Обнови подписку") == "34 ГБ в ноябре · 1,2 ТБ за 214 дней\n🔄 Обнови подписку"
    S.status = lambda now: ([], set())
    S.versions.latest = L
    sub = [("content-type", "application/json"), ("subscription-userinfo", "upload=0; download=5; total=0")]
    assert dec(S.rewrite(sub, "/AbCd123", NOW)) == "34 ГБ в ноябре · 1,2 ТБ за 214 дней"
    assert "announce-url" not in dict(S.rewrite(sub, "/AbCd123", NOW))
    # the browser page (no subscription-userinfo) is left alone
    page = [("content-type", "text/html")]
    assert S.rewrite(page, "/AbCd123", NOW) == page
    # the panel's own announce (device limit, happAnnounce) wins
    own = sub + [("announce", "base64:eA==")]
    assert S.rewrite(own, "/AbCd123", NOW) == own
    # unknown link or no panel: response as is
    assert S.rewrite(sub, "/nope", NOW) == sub
    # holidays can be switched off
    S.HOLIDAYS = "off"
    assert S.holiday(dt.date(2026, 12, 31)) is None
    S.HOLIDAYS = "ru"
    # the page: the title from the panel, no device limit, the optional entrances block, panel text never as HTML
    d = {"title": "My VPN</title><b>", "name": "</script><b>x", "hint": None, "meta": "", "month_in": "ноябре",
         "month_of": "ноября", "month": "34 ГБ", "life": "1,2 ТБ", "days": "214 дней", "daily": [1.0, None],
         "months": [["ноябрь", 34.0]], "devices": [], "limit": None, "ent": None, "setup": "/AbCd123", "me": "/me/AbCd123"}
    html = P.page(d)
    assert "<title>My VPN&lt;/title&gt;&lt;b&gt;</title>" in html and "</script><b>x" not in html
    assert S.device_limit({"hwidDeviceLimit": 3}) == 3
    S.settings = lambda: {"profileTitle": "My VPN", "hwidSettings": {"enabled": True, "fallbackDeviceLimit": 10}}
    assert S.device_limit({}) == 10 and S.title() == "My VPN"
    S.settings = lambda: {"hwidSettings": {"enabled": False, "fallbackDeviceLimit": 10}}
    assert S.device_limit({}) is None and S.title() == "VPN"
    # status.json with a naive date, people.json with a title and a note
    with tempfile.TemporaryDirectory() as tmp:
        S.STATUS_FILE, S.PEOPLE_FILE = f"{tmp}/status.json", f"{tmp}/people.json"
        with open(S.STATUS_FILE, "w") as f:
            json.dump({"updated": "2026-11-14T03:55:00", "alerts": ["⚠️ RU2"], "refresh_subscription": None}, f)
        assert STATUS(NOW) == (["⚠️ RU2"], set())
        with open(S.PEOPLE_FILE, "w") as f:
            json.dump({"days": ["пн"], "people": {"alice": {"RU1": "o"}}, "title": "T", "note": "N"}, f)
        assert S.entrances("alice") == {"days": ["пн"], "rows": {"RU1": "o"}, "title": "T", "note": "N"}
        assert S.entrances("bob") is None
    print("subwrap: all tests passed")


if __name__ == "__main__":
    main()


