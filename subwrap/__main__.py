import http.server
import logging
import sys

from . import config, panel, proxy

logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
log = logging.getLogger("subwrap")

srv = http.server.ThreadingHTTPServer(("0.0.0.0", config.PORT), proxy.Handler)
srv.daemon_threads = True
try:
    panel.token()
except OSError as e:
    log.warning(f"can't read the panel token ({e}); the container runs as uid 65534, see README")
log.info(f"subwrap :{config.PORT} -> {config.UPSTREAM}")
srv.serve_forever()
