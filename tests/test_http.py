"""The proxy against a fake panel and a fake subscription page: python -m tests.test_http"""
import datetime as dt
import http.client
import http.server
import json
import logging
import socket
import tempfile
import threading
import time

from subwrap import config, page, panel, proxy, text, versions

USER = {"uuid": "u1", "username": "alice", "shortUuid": "alice123", "expireAt": None, "hwidDeviceLimit": 3,
        "userTraffic": {"firstConnectedAt": "2026-04-15T10:00:00Z", "lifetimeUsedTrafficBytes": 5 * 2**30}}
fake = {"fail": False, "hits": []}
upstream = {"hits": []}


class Panel(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        fake["hits"].append(self.path)
        answers = {"/api/users/by-short-uuid/alice123": USER, "/api/nodes": [{"uuid": "n1", "consumptionMultiplier": 0}],
                   "/api/subscription-settings": {"profileTitle": "Test VPN"},
                   "/api/hwid/devices/u1": {"devices": [{"deviceModel": "Pixel", "userAgent": "Happ/4.11.2/Android/1"}]}}
        path = self.path.split("?")[0]
        body = answers.get(path)
        if path.startswith("/api/bandwidth-stats/"):
            body = {"categories": [], "series": []}
        status = 500 if fake["fail"] else 200 if body is not None else 404
        data = json.dumps({"response": body}).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


class Upstream(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        upstream["hits"].append((self.command, self.path))
        if "text/html" in self.headers.get("Accept", ""):
            body, extra = b'<html><body class="x"><div id="root"></div></body></html>', \
                [("Content-Type", "text/html"), ("Cache-Control", "public, max-age=3600"), ("ETag", '"e"')]
        else:
            body, extra = b"vless://ok", [("Content-Type", "text/plain"), ("subscription-userinfo", "upload=0; download=1")]
        self.send_response(200)
        for k, v in extra:
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    do_HEAD = do_POST = do_GET

    def log_message(self, *a):
        pass


def serve(handler):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"127.0.0.1:{srv.server_address[1]}"


def request(addr, method, path, headers=None, body=None):
    c = http.client.HTTPConnection(addr, timeout=10)
    c.request(method, path, body=body, headers=headers or {})
    r = c.getresponse()
    return r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()


def raw(addr, data):
    host, port = addr.split(":")
    with socket.create_connection((host, int(port)), timeout=5) as s:
        s.sendall(data)
        return s.recv(65536)


def main():
    config.PANEL, config.UPSTREAM = serve(Panel), serve(Upstream)
    with tempfile.NamedTemporaryFile("w", suffix=".token", delete=False) as f:
        f.write("test-token\n")
    config.TOKEN_FILE = f.name
    logged = []
    handler = logging.Handler()
    handler.emit = lambda record: logged.append(record.getMessage())
    logging.getLogger("subwrap").addHandler(handler)
    real_latest, versions.latest = versions.latest, lambda *a, **k: None
    sub = serve(proxy.Handler)

    status, headers, body = request(sub, "GET", "/alice123", {"User-Agent": "Happ/4.11.2/Android/1"})
    assert status == 200 and body == b"vless://ok" and "announce" in headers, logged

    # the page in a browser gets the block and must not be cached anywhere
    status, headers, body = request(sub, "GET", "/alice123", {"Accept": "text/html"})
    assert b'<body class="x"><style>' in body and b'id="fn-me-data"' in body
    assert headers["cache-control"] == "no-store" and "etag" not in headers

    # HEAD of the personal page is the personal page, not a request upstream
    upstream["hits"].clear()
    status, headers, body = request(sub, "HEAD", "/me/alice123")
    assert status == 200 and body == b"" and not upstream["hits"]

    # broken bodies are refused instead of desyncing the connection
    assert b" 400 " in raw(sub, b"POST /alice123 HTTP/1.1\r\nHost: x\r\nContent-Length: abc\r\n\r\n")
    assert b" 501 " in raw(sub, b"POST /alice123 HTTP/1.1\r\nHost: x\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n")

    # a failing panel: the subscription still works, and links don't end up in the log
    panel.users.clear()
    fake["fail"] = True
    status, headers, body = request(sub, "GET", "/bob4567", {})
    assert status == 200 and body == b"vless://ok" and "announce" not in headers
    assert logged and not any("bob4567" in line for line in logged), logged
    fake["fail"] = False

    # caches stay bounded however many made-up links come in
    config.CACHE_MAX = 50
    for i in range(200):
        panel.user(f"nope{i:04d}")
    assert len(panel.users) <= 50

    # a failed refresh keeps the last good value; a 0 multiplier stays 0
    calls = iter([{"n1": 0}, RuntimeError("down")])

    def fetch():
        v = next(calls)
        if isinstance(v, Exception):
            raise v
        return v
    get = panel._every(0, fetch, {})
    assert get() == {"n1": 0} and get() == {"n1": 0}
    assert panel._multipliers() == {"n1": 0}

    # version lookups never block a response
    def slow(source, now):
        time.sleep(2)
        return (9, 9, 9)
    versions.fetch, versions.latest = slow, real_latest
    t = time.monotonic()
    assert versions.latest("Happ", "android") is None and time.monotonic() - t < 0.5
    time.sleep(2.5)
    assert versions.latest("Happ", "android") == (9, 9, 9)

    # "<" inside <script> can't break out of it, whatever is in the data
    d = {"x": "<!-- <script> </script>"}
    assert "<" not in page._json(d)

    now = dt.datetime(2026, 12, 1, 0, 30, tzinfo=dt.UTC)   # 03:30 MSK on the 1st
    assert text.month_of(now) == (2026, 11)
    print("subwrap http: all tests passed")


if __name__ == "__main__":
    main()
