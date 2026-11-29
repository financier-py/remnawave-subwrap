"""HTML of the personal page and of the block on the subscription page, from the files in web/.

A file with the same name in THEME_DIR replaces the built-in one, so you can change the logo, the colors or the
whole page without touching the code. Files are read once, restart subwrap after changing them.

The data goes in as JSON in a <script type="application/json"> tag, and the scripts set it with textContent.
"""
import json
import os
import re

from . import config

BUILTIN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
# me.html links its own css and js so it opens in a browser as is; here they go inline, one request per page
LINKED = re.compile(r'<link rel="stylesheet" href="([\w-]+\.css)">|<script src="([\w-]+\.js)"></script>')
DATA = re.compile(r'<script type="application/json" id="data">.*?</script>', re.DOTALL)

_files = {}


def read(name):
    """Bytes of a file from THEME_DIR, else from web/, else None. Only call it with fixed names."""
    for d in (config.THEME_DIR, BUILTIN):
        try:
            with open(os.path.join(d, name), "rb") as f:
                return f.read()
        except OSError:
            pass
    return None


def _text(name):
    if name not in _files:
        _files[name] = read(name).decode()
    return _files[name]


def _json(d):
    # inside <script>: escaping every "<" also covers "</script>" and "<!--"
    return json.dumps(d, ensure_ascii=False).replace("<", "\\u003c")


def _inline(m):
    css, js = m.groups()
    return f"<style>{_text(css)}</style>" if css else f"<script>{_text(js)}</script>"


def page(d):
    """d is what me.data returns."""
    html = LINKED.sub(_inline, _text("me.html"))
    tag = f'<script type="application/json" id="data">{_json(d)}</script>'
    return DATA.sub(lambda _: tag, html, count=1)


def block(d):
    """d is what me.block returns."""
    return (f"<style>{_text('block.css')}</style>"
            f'<script type="application/json" id="fn-me-data">{_json(d)}</script>'
            f"<script>{_text('block.js')}</script>")
