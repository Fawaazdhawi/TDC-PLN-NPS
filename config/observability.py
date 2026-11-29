# ============================================================================
# KATEGORI        : BACKEND CORE - OBSERVABILITY & TELEMETRI
# FUNGSI          : Logging JSON terstruktur ke stdout, korelasi X-Request-ID
#                   via contextvars (RequestIdMiddleware), Sentry, & Prometheus.
# CARI            : [CARI: JSON logging, X-Request-ID, RequestIdMiddleware, Sentry, Prometheus metrics]
# TITIK UBAH UTAMA: JsonLogFormatter, configure_logging, RequestIdMiddleware, init_sentry, mount_prometheus_metrics
# ============================================================================

"""
Observability Terpusat: Structured JSON Logging, `X-Request-ID` (`contextvars`),
serta Hook Opsional Sentry & Prometheus Metrics (`ENT-20`).
"""

from __future__ import annotations

import contextvars
from datetime import datetime, timezone
import json
import logging
import logging.config
import os
import re
import threading
import uuid
from typing import Any, Dict, Optional

from config.settings import settings

REQUEST_ID_CTX: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")

_SAFE_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_LOGGING_LOCK = threading.Lock()
_LOGGING_CONFIGURED = False
_SENTRY_INITIALIZED = False

_METRICS_LOCK = threading.Lock()
_HTTP_REQUEST_COUNT = 0
_HTTP_ERROR_COUNT = 0


def get_request_id() -> str:
    """Mengembalikan request_id aktif dari contextvars ('-' bila di luar request)."""
    return REQUEST_ID_CTX.get() or "-"


def sanitize_request_id(raw: Optional[str]) -> str:
    """Validasi X-Request-ID masuk agar bebas CRLF/log injection; buat UUID baru bila kosong/tidak valid."""
    val = (raw or "").strip()
    if val and _SAFE_REQUEST_ID_RE.match(val):
        return val
    return uuid.uuid4().hex[:16]


class JsonLogFormatter(logging.Formatter):
    """Formatter log terstruktur 1-baris JSON ke stdout (timestamp, level, request_id, logger, message)."""

    def format(self, record: logging.LogRecord) -> str:
        payload: Dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "request_id": getattr(record, "request_id", None) or get_request_id(),
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(force: bool = False) -> None:
    """Mengonfigurasi `logging.config.dictConfig` berformat JSON ke `stdout`."""
    global _LOGGING_CONFIGURED
    if _LOGGING_CONFIGURED and not force:
        return
    with _LOGGING_LOCK:
        if _LOGGING_CONFIGURED and not force:
            return
        log_level = (os.getenv("LOG_LEVEL") or "INFO").strip().upper()
        if log_level not in ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"):
            log_level = "INFO"

        logging.config.dictConfig(
            {
                "version": 1,
                "disable_existing_loggers": False,
                "formatters": {
                    "json": {
                        "()": "config.observability.JsonLogFormatter",
                    }
                },
                "handlers": {
                    "stdout": {
                        "class": "logging.StreamHandler",
                        "stream": "ext://sys.stdout",
                        "formatter": "json",
                    }
                },
                "root": {
                    "level": log_level,
                    "handlers": ["stdout"],
                },
                "loggers": {
                    "uvicorn": {"level": log_level, "handlers": ["stdout"], "propagate": False},
                    "uvicorn.error": {"level": log_level, "handlers": ["stdout"], "propagate": False},
                    "uvicorn.access": {"level": log_level, "handlers": ["stdout"], "propagate": False},
                    "tdc": {"level": log_level, "propagate": True},
                },
            }
        )
        _LOGGING_CONFIGURED = True


class RequestIdMiddleware:
    """
    ASGI Middleware ringan untuk korelasi `X-Request-ID` lintas log & header respons.
    - Membaca `X-Request-ID` valid dari header atau menghasilkan ID baru.
    - Menyimpan ke `REQUEST_ID_CTX` (`contextvars`) dan `scope["state"]["request_id"]`.
    - Menyuntikkan `X-Request-ID` pada header respons HTTP.
    """

    def __init__(self, app_asgi) -> None:
        self.app = app_asgi

    async def __call__(self, scope, receive, send) -> None:
        global _HTTP_REQUEST_COUNT, _HTTP_ERROR_COUNT
        if scope.get("type") not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        raw_rid = ""
        for k, v in scope.get("headers") or ():
            if k.lower() in (b"x-request-id", b"x-correlation-id"):
                raw_rid = v.decode("latin-1", errors="ignore")
                break
        req_id = sanitize_request_id(raw_rid)
        scope.setdefault("state", {})["request_id"] = req_id
        token = REQUEST_ID_CTX.set(req_id)

        async def _send_with_request_id(message):
            global _HTTP_ERROR_COUNT
            if message.get("type") == "http.response.start":
                status_code = int(message.get("status") or 200)
                if status_code >= 500:
                    with _METRICS_LOCK:
                        _HTTP_ERROR_COUNT += 1
                headers = list(message.get("headers") or ())
                has_rid = any(hk.lower() == b"x-request-id" for hk, _ in headers)
                if not has_rid:
                    headers.append((b"x-request-id", req_id.encode("ascii")))
                message = {**message, "headers": headers}
            await send(message)

        if scope.get("type") == "http":
            with _METRICS_LOCK:
                _HTTP_REQUEST_COUNT += 1

        try:
            await self.app(scope, receive, _send_with_request_id)
        finally:
            REQUEST_ID_CTX.reset(token)


def init_sentry() -> bool:
    """Hook opsional Sentry SDK saat `SENTRY_DSN` terkonfigurasi."""
    global _SENTRY_INITIALIZED
    dsn = settings.sentry_dsn
    if not dsn or _SENTRY_INITIALIZED:
        return False
    logger = logging.getLogger("tdc.observability")
    try:
        import sentry_sdk  # type: ignore

        try:
            rate = float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0.1"))
        except ValueError:
            rate = 0.1
        sentry_sdk.init(
            dsn=dsn,
            environment=settings.app_env,
            traces_sample_rate=max(0.0, min(1.0, rate)),
            send_default_pii=False,
        )
        _SENTRY_INITIALIZED = True
        logger.info("Sentry SDK aktif untuk environment=%s", settings.app_env)
        return True
    except ImportError:
        logger.warning("SENTRY_DSN diset tetapi paket `sentry-sdk` belum terpasang (pasang requirements-enterprise.txt).")
        return False
    except Exception as exc:
        logger.warning("Gagal menginisialisasi Sentry SDK: %r", exc)
        return False


def mount_prometheus_metrics(app) -> bool:
    """
    Hook opsional Prometheus `/metrics` saat `ENABLE_PROMETHEUS_METRICS=1`.
    Memakai `prometheus-fastapi-instrumentator` jika tersedia, atau fallback metrik dasar Prometheus.
    """
    if not settings.enable_prometheus_metrics:
        return False
    logger = logging.getLogger("tdc.observability")
    try:
        from prometheus_fastapi_instrumentator import Instrumentator  # type: ignore

        Instrumentator().instrument(app).expose(app, endpoint="/metrics", include_in_schema=False)
        logger.info("Prometheus FastAPI Instrumentator aktif pada /metrics")
        return True
    except ImportError:
        from fastapi.responses import Response

        @app.get("/metrics", include_in_schema=False)
        def _prometheus_fallback_metrics():
            with _METRICS_LOCK:
                req_total = _HTTP_REQUEST_COUNT
                err_total = _HTTP_ERROR_COUNT
            body = (
                "# HELP tdc_http_requests_total Total HTTP requests processed by TDC portal.\n"
                "# TYPE tdc_http_requests_total counter\n"
                f"tdc_http_requests_total {req_total}\n"
                "# HELP tdc_http_5xx_responses_total Total HTTP 5xx responses emitted by TDC portal.\n"
                "# TYPE tdc_http_5xx_responses_total counter\n"
                f"tdc_http_5xx_responses_total {err_total}\n"
            )
            return Response(
                content=body,
                media_type="text/plain; version=0.0.4; charset=utf-8",
                headers={"Cache-Control": "no-store"},
            )

        logger.info("Prometheus fallback metrics aktif pada /metrics (paket instrumentator belum terpasang).")
        return True
    except Exception as exc:
        logger.warning("Gagal mengaktifkan Prometheus metrics: %r", exc)
        return False
