# ============================================================================
# KATEGORI        : BACKEND CORE [LOCKED] - ADAPTER STATE TERDISTRIBUSI
# FUNGSI          : Abstraksi StateBackend (KV JSON TTL, atomic rate limiter, &
#                   distributed lock) lintas worker dengan implementasi Database +
#                   L1 cache (Free-Tier) serta Redis Lua (Enterprise).
# CARI            : [CARI: state backend, rate limit atomik, JTI redis, StateBackend, get_state_backend]
# TITIK UBAH UTAMA: StateBackend, DatabaseStateBackend, RedisStateBackend, get_state_backend
# ============================================================================

"""
Pluggable Distributed State Backend (Free-Tier DB+Memory -> Drop-In Enterprise Redis).

Saat ini (`REDIS_URL` belum diisi):
- Memakai tabel ringan `sys_security_state` + `sys_rate_limit` (Neon PostgreSQL / SQLite)
  dengan operasi SQL atomik (`INSERT ... ON CONFLICT DO UPDATE`, `DELETE ... RETURNING`)
  dipadukan L1 in-memory cache (`_lock` hanya menjaga dict L1, tidak pernah membungkus I/O DB)
  agar konsisten lintas worker & restart proses tanpa biaya tambahan (Rp 0).
- Negative-caching L1 dimatikan untuk prefix `revoked_jti:` agar pencabutan sesi langsung
  berlaku lintas-worker tanpa jendela 15 detik.

Saat Enterprise (`REDIS_URL=redis://...`):
- Otomatis mengaktifkan `RedisStateBackend` dengan Lua script atomik `INCR`+`EXPIRE`
  dan `GETDEL` atomik tanpa mengubah kode bisnis aplikasi sama sekali.
- Impor paket `redis` bersifat lazy di dalam `RedisStateBackend.__init__` agar dev SQLite
  tanpa paket `redis` tidak gagal impor.
"""

from __future__ import annotations

import json
import logging
import secrets
import threading
import time
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

logger = logging.getLogger("tdc.state")

_NO_NEG_CACHE_PREFIXES = ("revoked_jti:",)
_PRUNE_INTERVAL_SECONDS = 60.0

_REDIS_RATE_LIMIT_LUA = """
local current = redis.call('INCR', KEYS[1])
if tonumber(current) == 1 then
    redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
else
    local ttl = redis.call('TTL', KEYS[1])
    if ttl < 0 then
        redis.call('EXPIRE', KEYS[1], tonumber(ARGV[1]))
    end
end
return current
"""

_REDIS_GETDEL_LUA = """
local val = redis.call('GET', KEYS[1])
if val then
    redis.call('DEL', KEYS[1])
end
return val
"""

_REDIS_UNLOCK_LUA = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('DEL', KEYS[1])
end
return 0
"""


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# Kontrak antarmuka state terdistribusi untuk KV TTL, rate limit atomik, dan distributed lock
class StateBackend(ABC):
    name: str = "abstract"

    @abstractmethod
    def get_json(self, key: str) -> Optional[Dict[str, Any]]:
        ...

    @abstractmethod
    def set_json(self, key: str, value: Dict[str, Any], ttl_seconds: int) -> None:
        ...

    @abstractmethod
    def pop_json(self, key: str) -> Optional[Dict[str, Any]]:
        ...

    @abstractmethod
    def delete(self, key: str) -> None:
        ...

    @abstractmethod
    def delete_prefix(self, prefix: str) -> None:
        ...

    @abstractmethod
    def check_and_increment_rate_limit(
        self, bucket_key: str, limit: int, window_seconds: int
    ) -> Tuple[bool, int, int]:
        """Mengembalikan (allowed, current_count, remaining)."""
        ...

    @abstractmethod
    def get_rate_limit_count(self, bucket_key: str) -> int:
        ...

    def acquire_lock(self, lock_key: str, ttl_seconds: int = 300) -> Optional[str]:
        """Best-effort distributed lock; mengembalikan token unik bila berhasil, None bila sudah terkunci."""
        return None

    def release_lock(self, lock_key: str, token: str) -> None:
        return None


class DatabaseStateBackend(StateBackend):
    """Implementasi Free-Tier terdistribusi memakai SQLAlchemy atomik + L1 in-memory hot cache."""

    name = "database_persistent"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._l1_kv: Dict[str, Tuple[float, Optional[Dict[str, Any]]]] = {}
        self._last_prune_mono: float = 0.0

    def _l1_get(self, key: str) -> Tuple[bool, Optional[Dict[str, Any]]]:
        now = time.monotonic()
        with self._lock:
            entry = self._l1_kv.get(key)
            if not entry:
                return False, None
            exp, val = entry
            if now >= exp:
                self._l1_kv.pop(key, None)
                return False, None
            return True, val

    def _l1_set(self, key: str, val: Optional[Dict[str, Any]], ttl_sec: float) -> None:
        if val is None and key.startswith(_NO_NEG_CACHE_PREFIXES):
            return
        now = time.monotonic()
        with self._lock:
            if len(self._l1_kv) > 2048:
                self._l1_kv.clear()
            self._l1_kv[key] = (now + ttl_sec, val)

    def _l1_del(self, key: str) -> None:
        with self._lock:
            self._l1_kv.pop(key, None)

    def _should_prune(self) -> bool:
        now = time.monotonic()
        with self._lock:
            if (now - self._last_prune_mono) < _PRUNE_INTERVAL_SECONDS:
                return False
            self._last_prune_mono = now
            return True

    def _prune_expired(self, db: Any, now_dt: datetime) -> None:
        from models.security_state import SecurityRateLimit, SecurityState

        db.query(SecurityState).filter(SecurityState.expires_at <= now_dt).delete(
            synchronize_session=False
        )
        db.query(SecurityRateLimit).filter(SecurityRateLimit.window_reset_at <= now_dt).delete(
            synchronize_session=False
        )

    def get_json(self, key: str) -> Optional[Dict[str, Any]]:
        hit, val = self._l1_get(key)
        if hit:
            return val
        try:
            from config.database import SessionLocal, init_database
            from models.security_state import SecurityState

            init_database()
            now_dt = _utcnow_naive()
            db = SessionLocal()
            try:
                row = (
                    db.query(SecurityState)
                    .filter(SecurityState.state_key == key[:160])
                    .first()
                )
                if not row or row.expires_at <= now_dt:
                    if row and row.expires_at <= now_dt:
                        db.delete(row)
                        db.commit()
                    if not key.startswith(_NO_NEG_CACHE_PREFIXES):
                        self._l1_set(key, None, 15.0)
                    return None
                parsed = json.loads(row.state_value)
                rem = max(1.0, min(20.0, (row.expires_at - now_dt).total_seconds()))
                self._l1_set(key, parsed, rem)
                return parsed
            finally:
                db.close()
        except Exception as exc:
            logger.debug("State get fallback (%s): %r", key, exc)
            return None

    def set_json(self, key: str, value: Dict[str, Any], ttl_seconds: int) -> None:
        ttl = max(1, int(ttl_seconds))
        encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        now_dt = _utcnow_naive()
        exp_dt = now_dt + timedelta(seconds=ttl)
        k = key[:160]
        self._l1_set(key, value, min(float(ttl), 30.0))
        try:
            from config.database import SessionLocal, engine, init_database
            from models.security_state import SecurityState

            init_database()
            db = SessionLocal()
            try:
                dialect = getattr(engine.dialect, "name", "")
                if dialect == "postgresql":
                    from sqlalchemy.dialects.postgresql import insert as pg_insert

                    stmt = pg_insert(SecurityState).values(
                        state_key=k, state_value=encoded, expires_at=exp_dt
                    )
                    stmt = stmt.on_conflict_do_update(
                        index_elements=[SecurityState.state_key],
                        set_={"state_value": encoded, "expires_at": exp_dt},
                    )
                    db.execute(stmt)
                elif dialect == "sqlite":
                    from sqlalchemy.dialects.sqlite import insert as sqlite_insert

                    stmt = sqlite_insert(SecurityState).values(
                        state_key=k, state_value=encoded, expires_at=exp_dt
                    )
                    stmt = stmt.on_conflict_do_update(
                        index_elements=[SecurityState.state_key],
                        set_={"state_value": encoded, "expires_at": exp_dt},
                    )
                    db.execute(stmt)
                else:
                    row = db.query(SecurityState).filter(SecurityState.state_key == k).first()
                    if row:
                        row.state_value = encoded
                        row.expires_at = exp_dt
                    else:
                        db.add(SecurityState(state_key=k, state_value=encoded, expires_at=exp_dt))

                if self._should_prune():
                    self._prune_expired(db, now_dt)
                db.commit()
            finally:
                db.close()
        except Exception as exc:
            logger.debug("State set fallback (%s): %r", key, exc)

    def pop_json(self, key: str) -> Optional[Dict[str, Any]]:
        self._l1_del(key)
        k = key[:160]
        try:
            from config.database import SessionLocal, engine, init_database
            from models.security_state import SecurityState

            init_database()
            now_dt = _utcnow_naive()
            db = SessionLocal()
            try:
                dialect = getattr(engine.dialect, "name", "")
                if dialect in ("postgresql", "sqlite"):
                    res = db.execute(
                        text(
                            "DELETE FROM sys_security_state "
                            "WHERE state_key = :k "
                            "RETURNING state_value, expires_at"
                        ),
                        {"k": k},
                    ).fetchone()
                    db.commit()
                    if not res:
                        return None
                    raw_val, exp_at = res[0], res[1]
                    if isinstance(exp_at, str):
                        try:
                            exp_at = datetime.fromisoformat(exp_at)
                        except ValueError:
                            exp_at = now_dt
                    if exp_at is not None and exp_at <= now_dt:
                        return None
                    return json.loads(raw_val)

                row = db.query(SecurityState).filter(SecurityState.state_key == k).first()
                if not row:
                    return None
                expired = row.expires_at <= now_dt
                raw_val = row.state_value
                db.delete(row)
                db.commit()
                if expired:
                    return None
                return json.loads(raw_val)
            finally:
                db.close()
        except Exception as exc:
            logger.debug("State pop fallback (%s): %r", key, exc)
            return None

    def delete(self, key: str) -> None:
        self._l1_del(key)
        try:
            from config.database import SessionLocal, init_database
            from models.security_state import SecurityState

            init_database()
            db = SessionLocal()
            try:
                db.query(SecurityState).filter(SecurityState.state_key == key[:160]).delete(
                    synchronize_session=False
                )
                db.commit()
            finally:
                db.close()
        except Exception as exc:
            logger.debug("State delete fallback (%s): %r", key, exc)

    def delete_prefix(self, prefix: str) -> None:
        with self._lock:
            for k in list(self._l1_kv.keys()):
                if k.startswith(prefix):
                    self._l1_kv.pop(k, None)
        try:
            from config.database import SessionLocal, init_database
            from models.security_state import SecurityRateLimit, SecurityState

            init_database()
            db = SessionLocal()
            try:
                like = prefix[:150] + "%"
                db.query(SecurityState).filter(SecurityState.state_key.like(like)).delete(
                    synchronize_session=False
                )
                db.query(SecurityRateLimit).filter(SecurityRateLimit.bucket_key.like(like)).delete(
                    synchronize_session=False
                )
                db.commit()
            finally:
                db.close()
        except Exception as exc:
            logger.debug("State delete_prefix fallback (%s): %r", prefix, exc)

    def check_and_increment_rate_limit(
        self, bucket_key: str, limit: int, window_seconds: int
    ) -> Tuple[bool, int, int]:
        from config.database import SessionLocal, engine, init_database
        from config.settings import is_strict_env

        init_database()
        bkey = bucket_key[:160]
        win_sec = max(1, int(window_seconds))
        lim = max(1, int(limit))

        for attempt in range(3):
            now_dt = _utcnow_naive()
            reset_dt = now_dt + timedelta(seconds=win_sec)
            db = SessionLocal()
            try:
                dialect = getattr(engine.dialect, "name", "")
                if dialect in ("postgresql", "sqlite"):
                    row = db.execute(
                        text(
                            "INSERT INTO sys_rate_limit (bucket_key, hit_count, window_reset_at) "
                            "VALUES (:k, 1, :reset_at) "
                            "ON CONFLICT (bucket_key) DO UPDATE SET "
                            "hit_count = CASE WHEN sys_rate_limit.window_reset_at <= :now_dt "
                            "THEN 1 ELSE sys_rate_limit.hit_count + 1 END, "
                            "window_reset_at = CASE WHEN sys_rate_limit.window_reset_at <= :now_dt "
                            "THEN :reset_at ELSE sys_rate_limit.window_reset_at END "
                            "RETURNING hit_count"
                        ),
                        {"k": bkey, "reset_at": reset_dt, "now_dt": now_dt},
                    ).fetchone()
                    if self._should_prune():
                        self._prune_expired(db, now_dt)
                    db.commit()
                    cnt = int(row[0]) if row else 1
                else:
                    from models.security_state import SecurityRateLimit

                    existing = db.query(SecurityRateLimit).filter(
                        SecurityRateLimit.bucket_key == bkey
                    ).first()
                    if not existing or existing.window_reset_at <= now_dt:
                        if existing:
                            existing.hit_count = 1
                            existing.window_reset_at = reset_dt
                        else:
                            db.add(
                                SecurityRateLimit(
                                    bucket_key=bkey, hit_count=1, window_reset_at=reset_dt
                                )
                            )
                        cnt = 1
                    else:
                        existing.hit_count = int(existing.hit_count) + 1
                        cnt = existing.hit_count
                    if self._should_prune():
                        self._prune_expired(db, now_dt)
                    db.commit()

                if cnt > lim:
                    return False, cnt, 0
                return True, cnt, max(0, lim - cnt)
            except IntegrityError:
                db.rollback()
                if attempt < 2:
                    continue
                logger.warning("Rate limit IntegrityError exhausted retries (%s); fail-closed", bucket_key)
                return False, lim + 1, 0
            except Exception as exc:
                db.rollback()
                logger.warning("Rate limit DB error (%s): %r", bucket_key, exc)
                if is_strict_env():
                    return False, lim + 1, 0
                return True, 0, lim
            finally:
                db.close()

        return False, lim + 1, 0

    def get_rate_limit_count(self, bucket_key: str) -> int:
        try:
            from config.database import SessionLocal, init_database
            from models.security_state import SecurityRateLimit

            init_database()
            now_dt = _utcnow_naive()
            db = SessionLocal()
            try:
                row = (
                    db.query(SecurityRateLimit)
                    .filter(SecurityRateLimit.bucket_key == bucket_key[:160])
                    .first()
                )
                if not row or row.window_reset_at <= now_dt:
                    return 0
                return int(row.hit_count or 0)
            finally:
                db.close()
        except Exception:
            return 0


class RedisStateBackend(StateBackend):
    """
    Drop-In Enterprise Adapter untuk Redis / Upstash / Valkey.
    Aktif otomatis bila env REDIS_URL diset dan library `redis` terpasang.
    """

    name = "redis_enterprise"

    def __init__(self, redis_url: str) -> None:
        import redis  # type: ignore  # Lazy import (Hard Invariant Wave 2)

        self._client = redis.Redis.from_url(redis_url, decode_responses=True, socket_timeout=2.5)
        self._rate_limit_script = self._client.register_script(_REDIS_RATE_LIMIT_LUA)
        self._getdel_script = self._client.register_script(_REDIS_GETDEL_LUA)
        self._unlock_script = self._client.register_script(_REDIS_UNLOCK_LUA)

    def get_json(self, key: str) -> Optional[Dict[str, Any]]:
        raw = self._client.get(key)
        return json.loads(raw) if raw else None

    def set_json(self, key: str, value: Dict[str, Any], ttl_seconds: int) -> None:
        self._client.setex(
            key, max(1, int(ttl_seconds)), json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        )

    def pop_json(self, key: str) -> Optional[Dict[str, Any]]:
        raw = self._getdel_script(keys=[key])
        return json.loads(raw) if raw else None

    def delete(self, key: str) -> None:
        self._client.delete(key)

    def delete_prefix(self, prefix: str) -> None:
        cursor = 0
        while True:
            cursor, keys = self._client.scan(cursor=cursor, match=f"{prefix}*", count=200)
            if keys:
                self._client.delete(*keys)
            if cursor == 0:
                break

    def check_and_increment_rate_limit(
        self, bucket_key: str, limit: int, window_seconds: int
    ) -> Tuple[bool, int, int]:
        cnt = int(self._rate_limit_script(keys=[bucket_key], args=[max(1, int(window_seconds))]))
        if cnt > limit:
            return False, cnt, 0
        return True, cnt, max(0, limit - cnt)

    def get_rate_limit_count(self, bucket_key: str) -> int:
        val = self._client.get(bucket_key)
        return int(val) if val else 0

    def acquire_lock(self, lock_key: str, ttl_seconds: int = 300) -> Optional[str]:
        token = secrets.token_urlsafe(16)
        ok = self._client.set(lock_key, token, nx=True, ex=max(5, int(ttl_seconds)))
        return token if ok else None

    def release_lock(self, lock_key: str, token: str) -> None:
        try:
            self._unlock_script(keys=[lock_key], args=[token])
        except Exception:
            pass


_BACKEND_LOCK = threading.Lock()
_ACTIVE_BACKEND: Optional[StateBackend] = None


# Mengembalikan singleton StateBackend aktif (RedisStateBackend jika REDIS_URL tersedia, atau DatabaseStateBackend)
def get_state_backend() -> StateBackend:
    global _ACTIVE_BACKEND
    if _ACTIVE_BACKEND is not None:
        return _ACTIVE_BACKEND
    with _BACKEND_LOCK:
        if _ACTIVE_BACKEND is not None:
            return _ACTIVE_BACKEND
        from config.settings import settings

        redis_url = settings.redis_url
        if redis_url:
            try:
                _ACTIVE_BACKEND = RedisStateBackend(redis_url)
                logger.info("[STATE] RedisStateBackend aktif (Enterprise Mode).")
                return _ACTIVE_BACKEND
            except Exception as exc:
                logger.warning(
                    "[STATE] REDIS_URL diset tetapi inisialisasi gagal (%r); fallback ke DatabaseStateBackend.",
                    exc,
                )
        _ACTIVE_BACKEND = DatabaseStateBackend()
        return _ACTIVE_BACKEND
