# ============================================================================
# KATEGORI        : BACKEND SERVICE - CACHE TTL TERDISTRIBUSI / MEMORI
# FUNGSI          : Utilitas cache TTL thread-safe untuk endpoint read-heavy:
#                   otomatis memakai StateBackend (Redis) saat multi-pod atau
#                   memori proses lokal, dan nonaktif otomatis saat PLN_TESTING=1.
# CARI            : [CARI: TTL cache, invalidasi cache, cached_call, get_cached, set_cached]
# TITIK UBAH UTAMA: get_cached, set_cached, cached_call, invalidate_cache
# ============================================================================

"""
Shared lightweight thread-safe TTL cache for read-heavy public & config endpoints.
- Saat `REDIS_URL` aktif (Enterprise multi-pod), baca/tulis/invalidasi didelegasikan ke
  `StateBackend` (`ttlcache:<key>`) agar konsisten lintas-pod.
- Saat `REDIS_URL` kosong, memakai dict in-memory per proses.
- Otomatis dilewati saat automated unit tests (`PLN_TESTING=1`) agar mutasi fixture
  langsung terbaca tanpa hook tambahan.
"""

from __future__ import annotations

import copy
import threading
import time
from typing import Any, Callable, Dict, Optional, Tuple, TypeVar

from config.settings import settings

T = TypeVar("T")

_LOCK = threading.Lock()
_STORE: Dict[str, Tuple[float, Any]] = {}
_SHARED_PREFIX = "ttlcache:"


def _caching_enabled() -> bool:
    return not settings.pln_testing


def _use_shared_backend() -> bool:
    return bool(settings.redis_url)


# Mengambil salinan nilai cache TTL dari StateBackend (Redis) atau memori proses lokal
def get_cached(key: str) -> Optional[Any]:
    if not _caching_enabled():
        return None
    if _use_shared_backend():
        try:
            from services.state_backend import get_state_backend

            wrapped = get_state_backend().get_json(f"{_SHARED_PREFIX}{key}")
            if isinstance(wrapped, dict) and "v" in wrapped:
                return wrapped["v"]
            return None
        except Exception:
            pass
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


# Menyimpan nilai ke cache TTL selama ttl_seconds (dilewati saat PLN_TESTING=1)
def set_cached(key: str, value: Any, ttl_seconds: float = 30.0) -> Any:
    if _caching_enabled() and ttl_seconds > 0:
        if _use_shared_backend():
            try:
                from services.state_backend import get_state_backend

                get_state_backend().set_json(
                    f"{_SHARED_PREFIX}{key}",
                    {"v": value},
                    ttl_seconds=max(1, int(ttl_seconds)),
                )
                return value
            except Exception:
                pass
        with _LOCK:
            _STORE[key] = (time.monotonic() + ttl_seconds, copy.deepcopy(value))
    return value


# Membungkus pemanggilan fungsi loader dengan cache TTL otomatis berdasarkan key
def cached_call(key: str, loader: Callable[[], T], ttl_seconds: float = 30.0) -> T:
    hit = get_cached(key)
    if hit is not None:
        return hit
    val = loader()
    set_cached(key, val, ttl_seconds=ttl_seconds)
    return val


# Menghapus entri cache lokal maupun terdistribusi yang diawali prefix tertentu
def invalidate_cache(*prefixes: str) -> None:
    with _LOCK:
        if not prefixes:
            _STORE.clear()
        else:
            for k in list(_STORE.keys()):
                if any(k.startswith(p) for p in prefixes):
                    _STORE.pop(k, None)
    if _use_shared_backend():
        try:
            from services.state_backend import get_state_backend

            sb = get_state_backend()
            if not prefixes:
                sb.delete_prefix(_SHARED_PREFIX)
            else:
                for p in prefixes:
                    sb.delete_prefix(f"{_SHARED_PREFIX}{p}")
        except Exception:
            pass
