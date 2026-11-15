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
from abc import ABC, abstractmethod
from typing import Any, Callable, Optional

logger = logging.getLogger("tdc.queue")


class TaskQueueAdapter(ABC):
    name: str = "abstract"

    @abstractmethod
    def enqueue(
        self,
        func: Callable[..., Any],
        *args: Any,
        background_tasks: Any = None,
        task_name: Optional[str] = None,
        **kwargs: Any,
    ) -> str:
        ...


class InlineBackgroundTaskAdapter(TaskQueueAdapter):
    """Mode Free-Tier aktif: memanfaatkan FastAPI BackgroundTasks (atau langsung eksekusi aman)."""

    name = "fastapi_background_tasks"

    def enqueue(
        self,
        func: Callable[..., Any],
        *args: Any,
        background_tasks: Any = None,
        task_name: Optional[str] = None,
        **kwargs: Any,
    ) -> str:
        if background_tasks is not None and hasattr(background_tasks, "add_task"):
            background_tasks.add_task(func, *args, **kwargs)
            return "queued_background_task"
        func(*args, **kwargs)
        return "executed_inline"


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
        **kwargs: Any,
    ) -> str:
        job = self._queue.enqueue(func, *args, **kwargs)
        return str(getattr(job, "id", "enqueued_rq"))


_QUEUE_LOCK = threading.Lock()
_ACTIVE_QUEUE: Optional[TaskQueueAdapter] = None


def get_task_queue_backend() -> TaskQueueAdapter:
    global _ACTIVE_QUEUE
    if _ACTIVE_QUEUE is not None:
        return _ACTIVE_QUEUE
    with _QUEUE_LOCK:
        if _ACTIVE_QUEUE is not None:
            return _ACTIVE_QUEUE
        backend = (os.getenv("TASK_QUEUE_BACKEND") or "inline").strip().lower()
        redis_url = (os.getenv("REDIS_URL") or "").strip()
        if backend in ("rq", "redis") and redis_url:
            try:
                _ACTIVE_QUEUE = RedisWorkerQueueAdapter(redis_url)
                return _ACTIVE_QUEUE
            except Exception as exc:
                logger.warning("[QUEUE] Fallback ke FastAPI BackgroundTasks: %r", exc)
        _ACTIVE_QUEUE = InlineBackgroundTaskAdapter()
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
