"""
Shared lightweight thread-safe in-memory TTL cache for read-heavy public & config endpoints.
Automatically bypassed during automated unit tests (`PLN_TESTING=1`) so fixture mutations take
effect immediately without requiring extra test hooks.
"""

from __future__ import annotations

import copy
import os
import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple, TypeVar

T = TypeVar("T")

_LOCK = threading.Lock()
_STORE: Dict[str, Tuple[float, Any]] = {}


def _caching_enabled() -> bool:
    return os.getenv("PLN_TESTING", "").strip() != "1"


def get_cached(key: str) -> Optional[Any]:
    if not _caching_enabled():
        return None
    now = time.monotonic()
    with _LOCK:
        entry = _STORE.get(key)
        if not entry:
            return None
        expires_at, value = entry
        if expires_at <= now:
            _STORE.pop(key, None)
            return None
        return copy.deepcopy(value)


def set_cached(key: str, value: Any, ttl_seconds: float = 30.0) -> Any:
    if _caching_enabled() and ttl_seconds > 0:
        with _LOCK:
            _STORE[key] = (time.monotonic() + ttl_seconds, copy.deepcopy(value))
    return value


def cached_call(key: str, loader: Callable[[], T], ttl_seconds: float = 30.0) -> T:
    hit = get_cached(key)
    if hit is not None:
        return hit
    val = loader()
    set_cached(key, val, ttl_seconds=ttl_seconds)
    return val


def invalidate_cache(*prefixes: str) -> None:
    with _LOCK:
        if not prefixes:
            _STORE.clear()
            return
        for k in list(_STORE.keys()):
            if any(k.startswith(p) for p in prefixes):
                _STORE.pop(k, None)
