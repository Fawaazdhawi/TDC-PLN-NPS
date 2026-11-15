"""
Pluggable Distributed State Backend (Free-Tier DB+Memory -> Drop-In Enterprise Redis).

Saat ini (`REDIS_URL` belum diisi):
- Memakai tabel ringan `sys_security_state` + `sys_rate_limit` (Neon PostgreSQL / SQLite)
  dipadukan L1 in-memory cache agar konsisten lintas serverless Vercel & restart proses
  tanpa biaya tambahan (Rp 0).

Saat Enterprise (`REDIS_URL=redis://...`):
- Otomatis mengaktifkan `RedisStateBackend` (sub-millisecond atomic INCR/GETDEL/EXPIRE)
  tanpa mengubah kode bisnis aplikasi sama sekali.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone


def _utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger("tdc.state")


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


class DatabaseStateBackend(StateBackend):
    """Implementasi Free-Tier terdistribusi memakai SQLAlchemy + L1 in-memory negative/hot cache."""

    name = "database_persistent"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._l1_kv: Dict[str, Tuple[float, Optional[Dict[str, Any]]]] = {}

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
        now = time.monotonic()
        with self._lock:
            if len(self._l1_kv) > 2048:
                self._l1_kv.clear()
            self._l1_kv[key] = (now + ttl_sec, val)

    def _l1_del(self, key: str) -> None:
        with self._lock:
            self._l1_kv.pop(key, None)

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
        exp_dt = _utcnow_naive() + timedelta(seconds=ttl)
        self._l1_set(key, value, min(float(ttl), 30.0))
        try:
            from config.database import SessionLocal, init_database
            from models.security_state import SecurityState

            init_database()
            db = SessionLocal()
            try:
                k = key[:160]
                row = db.query(SecurityState).filter(SecurityState.state_key == k).first()
                if row:
                    row.state_value = encoded
                    row.expires_at = exp_dt
                else:
                    db.add(SecurityState(state_key=k, state_value=encoded, expires_at=exp_dt))
                # Bersihkan baris usang sesekali tanpa query berat
                db.query(SecurityState).filter(SecurityState.expires_at <= _utcnow_naive()).delete(
                    synchronize_session=False
                )
                db.commit()
            finally:
                db.close()
        except Exception as exc:
            logger.debug("State set fallback (%s): %r", key, exc)

    def pop_json(self, key: str) -> Optional[Dict[str, Any]]:
        self._l1_del(key)
        try:
            from config.database import SessionLocal, engine, init_database
            from models.security_state import SecurityState

            init_database()
            now_dt = _utcnow_naive()
            db = SessionLocal()
            try:
                with self._lock:
                    q = db.query(SecurityState).filter(SecurityState.state_key == key[:160])
                    if engine.dialect.name == "postgresql":
                        q = q.with_for_update()
                    row = q.first()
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
        try:
            from config.database import SessionLocal, engine, init_database
            from models.security_state import SecurityRateLimit

            init_database()
            now_dt = _utcnow_naive()
            reset_dt = now_dt + timedelta(seconds=max(1, int(window_seconds)))
            bkey = bucket_key[:160]
            db = SessionLocal()
            try:
                with self._lock:
                    q = db.query(SecurityRateLimit).filter(SecurityRateLimit.bucket_key == bkey)
                    if engine.dialect.name == "postgresql":
                        q = q.with_for_update()
                    row = q.first()
                    if not row or row.window_reset_at <= now_dt:
                        if row:
                            row.hit_count = 1
                            row.window_reset_at = reset_dt
                        else:
                            db.add(
                                SecurityRateLimit(
                                    bucket_key=bkey, hit_count=1, window_reset_at=reset_dt
                                )
                            )
                        db.commit()
                        return True, 1, max(0, limit - 1)
                    if row.hit_count >= limit:
                        return False, int(row.hit_count), 0
                    row.hit_count = int(row.hit_count) + 1
                    cnt = row.hit_count
                    db.commit()
                    return True, cnt, max(0, limit - cnt)
            finally:
                db.close()
        except Exception as exc:
            logger.debug("Rate limit DB fallback (%s): %r", bucket_key, exc)
            return True, 0, limit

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
        import redis  # type: ignore

        self._client = redis.Redis.from_url(redis_url, decode_responses=True, socket_timeout=2.5)

    def get_json(self, key: str) -> Optional[Dict[str, Any]]:
        raw = self._client.get(key)
        return json.loads(raw) if raw else None

    def set_json(self, key: str, value: Dict[str, Any], ttl_seconds: int) -> None:
        self._client.setex(
            key, max(1, int(ttl_seconds)), json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        )

    def pop_json(self, key: str) -> Optional[Dict[str, Any]]:
        pipe = self._client.pipeline()
        pipe.get(key)
        pipe.delete(key)
        raw, _ = pipe.execute()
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
        pipe = self._client.pipeline()
        pipe.incr(bucket_key, 1)
        pipe.ttl(bucket_key)
        cnt, ttl = pipe.execute()
        if int(cnt) == 1 or int(ttl or -1) < 0:
            self._client.expire(bucket_key, max(1, int(window_seconds)))
        if int(cnt) > limit:
            return False, int(cnt), 0
        return True, int(cnt), max(0, limit - int(cnt))

    def get_rate_limit_count(self, bucket_key: str) -> int:
        val = self._client.get(bucket_key)
        return int(val) if val else 0


_BACKEND_LOCK = threading.Lock()
_ACTIVE_BACKEND: Optional[StateBackend] = None


def get_state_backend() -> StateBackend:
    global _ACTIVE_BACKEND
    if _ACTIVE_BACKEND is not None:
        return _ACTIVE_BACKEND
    with _BACKEND_LOCK:
        if _ACTIVE_BACKEND is not None:
            return _ACTIVE_BACKEND
        redis_url = (os.getenv("REDIS_URL") or "").strip()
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
