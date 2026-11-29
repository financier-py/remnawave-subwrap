"""Small in-memory caches: a dict per kind of data, CACHE_TTL seconds per entry, at most CACHE_MAX entries."""
import threading
import time

from . import config

_lock = threading.Lock()


def get(cache, key):
    with _lock:
        hit = cache.get(key)
    return hit[1] if hit and time.monotonic() - hit[0] < config.CACHE_TTL else None


def put(cache, key, value):
    with _lock:
        if len(cache) >= config.CACHE_MAX:
            now = time.monotonic()
            for k in [k for k, (at, _) in cache.items() if now - at >= config.CACHE_TTL]:
                del cache[k]
            if len(cache) >= config.CACHE_MAX:
                cache.clear()
        cache[key] = (time.monotonic(), value)
