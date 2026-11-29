# ============================================================================
# KATEGORI        : BACKEND CORE [LOCKED] - ADAPTER TASK QUEUE & CIRCUIT BREAKER
# FUNGSI          : Abstraksi TaskQueueAdapter (FastAPI BackgroundTasks vs Redis
#                   RQ worker) dengan pelacakan status job di StateBackend serta
#                   CircuitBreaker thread-safe untuk panggilan layanan eksternal.
# CARI            : [CARI: task queue, antrean job, status job, circuit breaker, get_task_queue_backend]
# TITIK UBAH UTAMA: TaskQueueAdapter, InlineBackgroundTaskAdapter, RedisWorkerQueueAdapter, get_task_queue_backend, CircuitBreaker
# ============================================================================

"""
Pluggable Task Queue Adapter & Circuit Breaker Pattern (Free-Tier -> Enterprise Worker Ready).
- TaskQueueAdapter: Memisahkan pemanggilan tugas berat (email SMTP, kompresi PDF batch, bulk export)
  agar saat ini berjalan via FastAPI BackgroundTasks ($0) dan siap dipindah ke Redis/ARQ/Celery
  hanya via konfigurasi environment `TASK_QUEUE_BACKEND`.
- CircuitBreaker: Mencegah cascading failures & kehabisan socket jika layanan AI eksternal mengalami gangguan.
"""

from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from abc import ABC, abstractmethod
from typing import Any, Callable, Dict, Optional, Tuple

logger = logging.getLogger("tdc.queue")

_JOB_STATE_PREFIX = "task_job:"
_JOB_TTL_SECONDS = 86400


def _iso_now() -> str:
    from config.timeutil import iso_utc, now_utc_naive

    return iso_utc(now_utc_naive()) or ""


def _record_job_state(job_id: str, payload: Dict[str, Any]) -> None:
    try:
        from services.state_backend import get_state_backend

        get_state_backend().set_json(f"{_JOB_STATE_PREFIX}{job_id}", payload, ttl_seconds=_JOB_TTL_SECONDS)
    except Exception as exc:
        logger.debug("[QUEUE] Gagal mencatat status job %s: %r", job_id, exc)


def get_job_status(job_id: str) -> Optional[Dict[str, Any]]:
    """Membaca status eksekusi job dari `StateBackend` terdistribusi."""
    clean_id = str(job_id or "").strip()
    if not clean_id:
        return None
    try:
        from services.state_backend import get_state_backend

        return get_state_backend().get_json(f"{_JOB_STATE_PREFIX}{clean_id}")
    except Exception:
        return None


def _summarize_job_result(res: Any) -> Dict[str, Any]:
    if isinstance(res, dict):
        summary: Dict[str, Any] = {}
        for k in (
            "status",
            "message",
            "total_berhasil",
            "total_gagal",
            "total_diproses",
            "emails_triggered_count",
            "emails_failed_count",
            "filename",
            "total_rows",
            "size_kb",
        ):
            if k in res and isinstance(res[k], (str, int, float, bool)):
                summary[k] = res[k]
        return summary
    if isinstance(res, tuple) and len(res) == 3 and isinstance(res[1], int):
        return {"total_records": res[1], "pdf_included": res[2]}
    return {}


def _execute_tracked_job(
    job_id: str,
    task_name: str,
    backend_name: str,
    func: Callable[..., Any],
    owner_user_id: Optional[int],
    *args: Any,
    **kwargs: Any,
) -> Any:
    """Runner top-level (picklable untuk RQ/Celery) dengan pelacakan status job di `StateBackend`."""
    started_at = _iso_now()
    _record_job_state(
        job_id,
        {
            "job_id": job_id,
            "task_name": task_name,
            "backend": backend_name,
            "status": "running",
            "owner_user_id": owner_user_id,
            "started_at": started_at,
            "updated_at": started_at,
        },
    )
    try:
        res = func(*args, **kwargs)
        done_at = _iso_now()
        _record_job_state(
            job_id,
            {
                "job_id": job_id,
                "task_name": task_name,
                "backend": backend_name,
                "status": "completed",
                "owner_user_id": owner_user_id,
                "started_at": started_at,
                "finished_at": done_at,
                "updated_at": done_at,
                "summary": _summarize_job_result(res),
            },
        )
        return res
    except Exception as exc:
        fail_at = _iso_now()
        _record_job_state(
            job_id,
            {
                "job_id": job_id,
                "task_name": task_name,
                "backend": backend_name,
                "status": "failed",
                "owner_user_id": owner_user_id,
                "started_at": started_at,
                "finished_at": fail_at,
                "updated_at": fail_at,
                "error": f"{type(exc).__name__}: {str(exc)[:240]}",
            },
        )
        raise


# Kontrak antarmuka antrean tugas latar belakang dengan pelacakan status job di StateBackend
class TaskQueueAdapter(ABC):
    name: str = "abstract"

    @abstractmethod
    def enqueue(
        self,
        func: Callable[..., Any],
        *args: Any,
        background_tasks: Any = None,
        task_name: Optional[str] = None,
        owner_user_id: Optional[int] = None,
        **kwargs: Any,
    ) -> str:
        ...

    def run_tracked(
        self,
        func: Callable[..., Any],
        *args: Any,
        task_name: Optional[str] = None,
        owner_user_id: Optional[int] = None,
        **kwargs: Any,
    ) -> Tuple[str, Any]:
        """Eksekusi sinkron terpantau (mencatat status job ke `StateBackend` sambil mengembalikan hasil langsung)."""
        job_id = f"job_{uuid.uuid4().hex[:12]}"
        resolved_name = task_name or getattr(func, "__name__", "task")
        res = _execute_tracked_job(job_id, resolved_name, self.name, func, owner_user_id, *args, **kwargs)
        return job_id, res


class InlineBackgroundTaskAdapter(TaskQueueAdapter):
    """Mode Free-Tier aktif: memanfaatkan FastAPI BackgroundTasks (atau langsung eksekusi aman)."""

    name = "fastapi_background_tasks"

    def enqueue(
        self,
        func: Callable[..., Any],
        *args: Any,
        background_tasks: Any = None,
        task_name: Optional[str] = None,
        owner_user_id: Optional[int] = None,
        **kwargs: Any,
    ) -> str:
        job_id = f"job_{uuid.uuid4().hex[:12]}"
        resolved_name = task_name or getattr(func, "__name__", "task")
        now_s = _iso_now()
        _record_job_state(
            job_id,
            {
                "job_id": job_id,
                "task_name": resolved_name,
                "backend": self.name,
                "status": "queued",
                "owner_user_id": owner_user_id,
                "created_at": now_s,
                "updated_at": now_s,
            },
        )
        if background_tasks is not None and hasattr(background_tasks, "add_task"):
            background_tasks.add_task(
                _execute_tracked_job, job_id, resolved_name, self.name, func, owner_user_id, *args, **kwargs
            )
            return job_id
        _execute_tracked_job(job_id, resolved_name, self.name, func, owner_user_id, *args, **kwargs)
        return job_id


class RedisWorkerQueueAdapter(TaskQueueAdapter):
    """Skeleton siap-pakai untuk RQ / ARQ / Celery worker ketika dipindahkan ke Redis Enterprise."""

    name = "redis_worker_queue"

    def __init__(self, redis_url: str, queue_name: str = "tdc_default") -> None:
        import redis  # type: ignore
        from rq import Queue  # type: ignore

        conn = redis.Redis.from_url(redis_url)
        self._queue = Queue(queue_name, connection=conn)

    def enqueue(
        self,
        func: Callable[..., Any],
        *args: Any,
        background_tasks: Any = None,
        task_name: Optional[str] = None,
        owner_user_id: Optional[int] = None,
        **kwargs: Any,
    ) -> str:
        job_id = f"job_{uuid.uuid4().hex[:12]}"
        resolved_name = task_name or getattr(func, "__name__", "task")
        now_s = _iso_now()
        _record_job_state(
            job_id,
            {
                "job_id": job_id,
                "task_name": resolved_name,
                "backend": self.name,
                "status": "queued",
                "owner_user_id": owner_user_id,
                "created_at": now_s,
                "updated_at": now_s,
            },
        )
        job = self._queue.enqueue(
            _execute_tracked_job, job_id, resolved_name, self.name, func, owner_user_id, *args, **kwargs
        )
        return str(getattr(job, "id", job_id) or job_id)


_QUEUE_LOCK = threading.Lock()
_ACTIVE_QUEUE: Optional[TaskQueueAdapter] = None
_ACTIVE_QUEUE_SIG: Optional[Tuple[str, str]] = None


def reset_task_queue_backend() -> None:
    global _ACTIVE_QUEUE, _ACTIVE_QUEUE_SIG
    with _QUEUE_LOCK:
        _ACTIVE_QUEUE = None
        _ACTIVE_QUEUE_SIG = None


# Mengembalikan singleton TaskQueueAdapter sesuai konfigurasi TASK_QUEUE_BACKEND aktif
def get_task_queue_backend() -> TaskQueueAdapter:
    global _ACTIVE_QUEUE, _ACTIVE_QUEUE_SIG
    from config.settings import settings

    backend = settings.task_queue_backend
    redis_url = settings.redis_url
    sig = (backend, redis_url)
    if _ACTIVE_QUEUE is not None and _ACTIVE_QUEUE_SIG == sig:
        return _ACTIVE_QUEUE
    with _QUEUE_LOCK:
        if _ACTIVE_QUEUE is not None and _ACTIVE_QUEUE_SIG == sig:
            return _ACTIVE_QUEUE
        if backend in ("rq", "redis") and redis_url:
            try:
                _ACTIVE_QUEUE = RedisWorkerQueueAdapter(redis_url)
                _ACTIVE_QUEUE_SIG = sig
                return _ACTIVE_QUEUE
            except Exception as exc:
                logger.warning("[QUEUE] Fallback ke FastAPI BackgroundTasks: %r", exc)
        _ACTIVE_QUEUE = InlineBackgroundTaskAdapter()
        _ACTIVE_QUEUE_SIG = sig
        return _ACTIVE_QUEUE


class CircuitBreaker:
    """Thread-safe Circuit Breaker melindungi worker API dari upstream AI yang macet."""

    def __init__(self, failure_threshold: int = 5, recovery_seconds: float = 30.0) -> None:
        self.failure_threshold = max(2, int(failure_threshold))
        self.recovery_seconds = max(5.0, float(recovery_seconds))
        self._lock = threading.Lock()
        self._failures = 0
        self._opened_until = 0.0

    def allow_request(self) -> bool:
        now = time.monotonic()
        with self._lock:
            if self._opened_until > now:
                return False
            if self._opened_until and self._opened_until <= now:
                # Half-open: beri kesempatan satu permintaan uji
                self._opened_until = 0.0
                self._failures = max(0, self.failure_threshold - 1)
            return True

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._opened_until = 0.0

    def record_failure(self) -> None:
        now = time.monotonic()
        with self._lock:
            self._failures += 1
            if self._failures >= self.failure_threshold:
                self._opened_until = now + self.recovery_seconds

    def reset(self) -> None:
        with self._lock:
            self._failures = 0
            self._opened_until = 0.0

    def status(self) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            open_rem = max(0.0, self._opened_until - now)
            return {
                "state": "open" if open_rem > 0 else "closed",
                "consecutive_failures": self._failures,
                "cooldown_remaining_seconds": round(open_rem, 1),
            }
