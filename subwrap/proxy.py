"""The HTTP side: passes requests to the subscription page, adds `announce`, serves /me/<link> and the logo.

Subscription responses (the ones with `subscription-userinfo`) get an `announce` header unless the panel set
its own; the body is passed through unchanged. The browser page of a subscription also gets the stats block.
"""
import datetime as dt
import http.client
import http.server
import logging
import re
import urllib.parse

from . import apps, config, me, page, panel, status, text

log = logging.getLogger("subwrap")

SHORT_RX = r"[A-Za-z0-9_-]{6,64}"
STATIC = {"/logo.svg": "logo.svg", "/favicon.svg": "favicon.svg", "/assets/favicon.svg": "favicon.svg"}
PRIVATE = [("Cache-Control", "no-store"), ("X-Robots-Tag", "noindex, nofollow"), ("Referrer-Policy", "no-referrer")]
BODY_TAG = re.compile(rb"<body[^>]*>", re.IGNORECASE)
# not forwarded; bodies are read whole and sent with Content-Length
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers",
       "transfer-encoding", "upgrade", "content-length"}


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
    user, daily = panel.user(short)
    if not user:
        return headers
    now = now or dt.datetime.now(dt.UTC)
    alerts, stale = status.read(now)
    line = text.announce(user, now, daily, alerts, apps.hint(user.get("username"), ua, stale, latest))
    return headers + [("announce", text.encode(line[:config.MAX_LEN]))] if line else headers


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
            d = me.data(short, dt.datetime.now(dt.UTC))
        except Exception as e:  # noqa: BLE001
            log.warning(f"me {type(e).__name__}: {e}")
            d = None
        if not d:
            self._send(404, b"not found", "text/plain")
            return
        self._send(200, page.page(d).encode(), "text/html; charset=utf-8")

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        body = page.read(STATIC[path]) if path in STATIC else None
        if body is not None:
            self._send(200, body, "image/svg+xml", "public, max-age=86400")
            return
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
        if not n.isdigit() or int(n) > config.MAX_BODY:
            self._refuse(400 if not n.isdigit() else 413)
            return
        body = self.rfile.read(int(n)) if int(n) else None
        fwd = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
        # a browser opening the subscription page: get it uncompressed to put the block in (~110 KB)
        sm = re.fullmatch(rf"/({SHORT_RX})/?", urllib.parse.urlsplit(self.path).path)
        inject = self.command == "GET" and sm and "text/html" in self.headers.get("Accept", "")
        if inject:
            fwd = {k: v for k, v in fwd.items() if k.lower() != "accept-encoding"}
        c = http.client.HTTPConnection(config.UPSTREAM, timeout=60)
        try:
            c.request(self.command, self.path, body=body, headers=fwd)
            r = c.getresponse()
            data = r.read()
        except Exception as e:  # noqa: BLE001
            log.warning(f"upstream {type(e).__name__}: {e}")
            self._refuse(502)
            return
        finally:
            c.close()
        out = [(k, v) for k, v in r.getheaders() if k.lower() not in HOP]
        try:
            out = rewrite(out, self.path, ua=self.headers.get("User-Agent", ""))
        except Exception as e:  # noqa: BLE001
            log.warning(f"rewrite {type(e).__name__}: {e}")
        if inject and r.status == 200:
            data, out = self._with_block(sm.group(1), data, out)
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

    def _with_block(self, short, data, headers):
        """The subscription page with the stats block right after <body>, if it's a plain HTML page."""
        hd = {k.lower(): v for k, v in headers}
        tag = BODY_TAG.search(data)
        if not tag or "text/html" not in hd.get("content-type", "") or hd.get("content-encoding"):
            return data, headers
        try:
            d = me.data(short, dt.datetime.now(dt.UTC))
            if not d:
                return data, headers
            data = data[:tag.end()] + page.block(me.block(d)).encode() + data[tag.end():]
            # the page now has this person's numbers in it
            drop = {"etag", "last-modified"} | {k.lower() for k, _ in PRIVATE}
            return data, [(k, v) for k, v in headers if k.lower() not in drop] + PRIVATE
        except Exception as e:  # noqa: BLE001
            log.warning(f"block {type(e).__name__}: {e}")
            return data, headers

    do_HEAD = do_GET
    do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _proxy

    def log_message(self, fmt, *args):
        pass
