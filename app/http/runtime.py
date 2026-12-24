"""Shared HTTP runtime constants, TTL cache, and admin sliding-window rate limiter."""
import os
import threading
import time

import config

_BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PORT = config.PORT
GOOGLE_CLIENT_ID = config.GOOGLE_CLIENT_ID
BASE_DIR = _BASE_DIR
PUBLIC_DIR = os.path.join(_BASE_DIR, "public")
PRIVATE_ADMIN_DIR = os.path.join(_BASE_DIR, "private_admin")

_ADMIN_RL_LOCK = threading.Lock()
_ADMIN_RL_BUCKETS = {}


def _check_admin_rate_limit(key, max_requests=120, window_sec=60):
    """Thread-safe sliding-window in-memory rate limiter for admin endpoints."""
    now = time.monotonic()
    with _ADMIN_RL_LOCK:
        bucket = _ADMIN_RL_BUCKETS.get(key) or []
        cutoff = now - window_sec
        bucket = [t for t in bucket if t > cutoff]
        if len(bucket) >= max_requests:
            _ADMIN_RL_BUCKETS[key] = bucket
            return False, max(1, int(window_sec - (now - bucket[0])))
        bucket.append(now)
        _ADMIN_RL_BUCKETS[key] = bucket
        return True, 0


class _TTLCache:
    """Thread-safe in-memory TTL cache with prefix invalidation."""
    def __init__(self):
        self._data = {}
        self._lock = threading.Lock()

    def get(self, key):
        now = time.monotonic()
        with self._lock:
            entry = self._data.get(key)
            if not entry:
                return None
            exp, val, etag = entry
            if now >= exp:
                del self._data[key]
                return None
            return val, etag

    def set(self, key, val, ttl_sec=300, etag=None):
        exp = time.monotonic() + ttl_sec
        with self._lock:
            self._data[key] = (exp, val, etag)

    def invalidate_prefix(self, prefix):
        with self._lock:
            keys = [k for k in self._data if k.startswith(prefix)]
            for k in keys:
                del self._data[k]

    def clear(self):
        with self._lock:
            self._data.clear()


_CACHE = _TTLCache()


def _invalidate_user_cache(user_id):
    if user_id:
        _CACHE.invalidate_prefix(f"user:{user_id}:")


def _invalidate_global_cache():
    _CACHE.invalidate_prefix("global:")

