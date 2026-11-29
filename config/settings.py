# ============================================================================
# KATEGORI        : BACKEND CORE - KONFIGURASI 12-FACTOR (SSOT)
# FUNGSI          : Single Source of Truth pembacaan variabel environment secara
#                   dinamis, deteksi mode strict (staging/production), dan validasi
#                   fail-fast secret serta URL database saat aplikasi startup.
# CARI            : [CARI: konfigurasi env, 12-factor, is_strict_env, validate_startup_settings, JWT_SECRET_KEY, allow_web_db_restore]
# TITIK UBAH UTAMA: Settings, settings, is_strict_env, validate_startup_settings
# ============================================================================

"""
Konfigurasi Terpusat 12-Factor (Single Source of Truth) — PT PLN Nusantara Power Services (Divisi TDC)

Menggantikan pembacaan `os.getenv()` yang tersebar di seluruh modul dengan:
1. Validasi `APP_ENV in ("development", "test", "staging", "production")`
2. Helper tunggal `is_strict_env()` untuk `staging` dan `production`
3. Validasi fail-fast startup secrets (`JWT_SECRET_KEY`, `APP_ENCRYPTION_KEY`, `CRON_SECRET`, `DATABASE_URL`)
4. Pembacaan dinamis per properti agar override env di unit test tetap akurat tanpa restart proses.
"""

from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv

load_dotenv()

VALID_APP_ENVS = frozenset({"development", "test", "staging", "production"})


def _get_str(name: str, default: str = "") -> str:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip()


def _get_int(name: str, default: int) -> int:
    raw = _get_str(name, "")
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _get_float(name: str, default: float) -> float:
    raw = _get_str(name, "")
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _get_bool(name: str, default: bool = False) -> bool:
    raw = _get_str(name, "").lower()
    if not raw:
        return default
    return raw in ("1", "true", "yes", "on")


class Settings:
    """Aksesor konfigurasi 12-Factor dinamis yang membaca environment terkini."""

    # ------------------------------------------------------------------
    # 1. CORE & ENVIRONMENT
    # ------------------------------------------------------------------
    @property
    def app_env(self) -> str:
        raw = _get_str("APP_ENV", "").lower()
        if raw:
            if raw not in VALID_APP_ENVS:
                raise ValueError(
                    f"APP_ENV tidak valid: {raw!r}. Nilai yang diizinkan: {', '.join(sorted(VALID_APP_ENVS))}."
                )
            return raw
        if _get_str("VERCEL_ENV", "").lower() == "production":
            return "production"
        if _get_str("PLN_TESTING", "") == "1":
            return "test"
        return "development"

    @property
    def vercel_env(self) -> str:
        return _get_str("VERCEL_ENV", "").lower()

    @property
    def is_vercel(self) -> bool:
        return bool(_get_str("VERCEL", "") or _get_str("AWS_LAMBDA_FUNCTION_NAME", ""))

    @property
    def vercel_url(self) -> str:
        return _get_str("VERCEL_URL", "")

    @property
    def vercel_git_commit_sha(self) -> str:
        return _get_str("VERCEL_GIT_COMMIT_SHA", "")

    @property
    def is_strict_env(self) -> bool:
        """True untuk environment `staging` atau `production` (termasuk VERCEL_ENV=production)."""
        return self.app_env in ("staging", "production") or self.vercel_env == "production"

    @property
    def pln_testing(self) -> bool:
        return _get_str("PLN_TESTING", "") == "1"

    @property
    def pln_allow_db_smtp_in_test(self) -> bool:
        return _get_str("PLN_ALLOW_DB_SMTP_IN_TEST", "") == "1"

    @property
    def pln_allow_oauth_in_test(self) -> bool:
        return _get_str("PLN_ALLOW_OAUTH_IN_TEST", "") == "1"

    @property
    def app_root_path(self) -> str:
        return _get_str("APP_ROOT_PATH", "").rstrip("/")

    @property
    def public_base_url(self) -> str:
        url = _get_str("PUBLIC_BASE_URL", "") or _get_str("APP_BASE_URL", "")
        if url:
            return url.rstrip("/")
        if self.vercel_url:
            return f"https://{self.vercel_url.rstrip('/')}"
        if self.is_strict_env:
            return ""
        return "http://127.0.0.1:8000"

    def resolve_public_base_url(self, request: Any = None) -> str:
        env_url = (_get_str("PUBLIC_BASE_URL", "") or _get_str("APP_BASE_URL", "")).rstrip("/")
        if env_url and env_url.startswith(("http://", "https://")):
            return env_url
        if request is not None:
            try:
                req_url = str(request.base_url).rstrip("/")
                if req_url.startswith(("http://", "https://")):
                    return req_url
            except Exception:
                pass
        return self.public_base_url or "http://127.0.0.1:8000"

    # ------------------------------------------------------------------
    # 2. SECRETS & AUTH POLICY
    # ------------------------------------------------------------------
    @property
    def jwt_secret_key(self) -> str:
        return _get_str("JWT_SECRET_KEY", "")

    @property
    def app_encryption_key(self) -> str:
        return _get_str("APP_ENCRYPTION_KEY", "")

    @property
    def cron_secret(self) -> str:
        return _get_str("CRON_SECRET", "")

    @property
    def jwt_expire_hours(self) -> int:
        return max(1, _get_int("JWT_EXPIRE_HOURS", 8))

    @property
    def allow_public_registration(self) -> bool:
        if self.is_strict_env:
            return False
        return _get_bool("ALLOW_PUBLIC_REGISTRATION", False)

    @property
    def sso_group_role_map(self) -> Dict[str, str]:
        raw = _get_str("SSO_GROUP_ROLE_MAP", "")
        if not raw:
            return {}
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return {str(k).strip(): str(v).strip().lower() for k, v in parsed.items() if str(k).strip()}
        except Exception:
            pass
        return {}

    @property
    def login_max_fails_per_nid(self) -> int:
        return max(1, _get_int("LOGIN_MAX_FAILS_PER_NID", 5))

    @property
    def login_max_fails_per_ip(self) -> int:
        return max(1, _get_int("LOGIN_MAX_FAILS_PER_IP", 20))

    @property
    def login_window_minutes(self) -> int:
        return max(1, _get_int("LOGIN_WINDOW_MINUTES", 15))

    @property
    def account_cache_seconds(self) -> float:
        return max(0.0, _get_float("ACCOUNT_CACHE_SECONDS", 20.0))

    # ------------------------------------------------------------------
    # 3. SECURITY GATES & PROXY
    # ------------------------------------------------------------------
    @property
    def enable_db_viewer(self) -> bool:
        if self.is_strict_env:
            return False
        return _get_str("ENABLE_DB_VIEWER", "0") == "1"

    @property
    def allow_public_account_directory(self) -> bool:
        if self.is_strict_env:
            return False
        return _get_str("ALLOW_PUBLIC_ACCOUNT_DIRECTORY", "0") == "1"

    @property
    def allowed_origins(self) -> List[str]:
        raw = _get_str("ALLOWED_ORIGINS", "")
        return [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]

    @property
    def trust_proxy_headers(self) -> bool:
        return bool(self.is_vercel or _get_str("TRUST_PROXY_HEADERS", "0") == "1")

    @property
    def forwarded_allow_ips(self) -> str:
        return _get_str("FORWARDED_ALLOW_IPS", "127.0.0.1")

    @property
    def allow_data_reset(self) -> str:
        return _get_str("ALLOW_DATA_RESET", "")

    @property
    def allow_web_db_restore(self) -> bool:
        """Feature flag terkendali untuk Web DB Restore: default OFF di staging/production, ON di dev/test."""
        default = False if self.is_strict_env else True
        return _get_bool("ALLOW_WEB_DB_RESTORE", default)

    # ------------------------------------------------------------------
    # 4. DATABASE & POOLING
    # ------------------------------------------------------------------
    @property
    def database_url(self) -> str:
        return _get_str("DATABASE_URL", "")

    @property
    def auto_migrate_on_startup(self) -> bool:
        default = False if self.is_strict_env else True
        return _get_bool("AUTO_MIGRATE_ON_STARTUP", default)

    @property
    def allow_sqlite_dev(self) -> bool:
        if self.is_strict_env:
            return False
        return _get_str("ALLOW_SQLITE_DEV", "1") == "1"

    @property
    def db_pool_size(self) -> int:
        return _get_int("DB_POOL_SIZE", 3 if self.is_vercel else 5)

    @property
    def db_max_overflow(self) -> int:
        return _get_int("DB_MAX_OVERFLOW", 5 if self.is_vercel else 8)

    @property
    def db_connect_timeout(self) -> int:
        return _get_int("DB_CONNECT_TIMEOUT", 15)

    @property
    def db_force_ipv4(self) -> bool:
        return _get_str("DB_FORCE_IPV4", "1") == "1"

    @property
    def seed_demo_data(self) -> str:
        return _get_str("SEED_DEMO_DATA", "")

    # ------------------------------------------------------------------
    # 5. STORAGE, PDF, ADAPTERS & OBSERVABILITY
    # ------------------------------------------------------------------
    @property
    def pdf_target_bytes(self) -> int:
        return _get_int("PDF_TARGET_BYTES", 512000)

    @property
    def neon_storage_quota_bytes(self) -> int:
        return _get_int("NEON_STORAGE_QUOTA_BYTES", 1024 ** 3)

    @property
    def redis_url(self) -> str:
        return _get_str("REDIS_URL", "")

    @property
    def storage_backend(self) -> str:
        return _get_str("STORAGE_BACKEND", "database").lower()

    @property
    def s3_bucket(self) -> str:
        return _get_str("S3_BUCKET", "")

    @property
    def s3_endpoint_url(self) -> Optional[str]:
        val = _get_str("S3_ENDPOINT_URL", "")
        return val or None

    @property
    def s3_region(self) -> str:
        return _get_str("S3_REGION", "ap-southeast-1")

    @property
    def storage_nas_dir(self) -> str:
        return _get_str("STORAGE_NAS_DIR", "") or _get_str("STORAGE_LOCAL_DIR", "")

    @property
    def task_queue_backend(self) -> str:
        return _get_str("TASK_QUEUE_BACKEND", "inline").lower()

    @property
    def email_transport_mode(self) -> str:
        return _get_str("EMAIL_TRANSPORT_MODE", "smtp").lower()

    @property
    def ftp_catalog_path(self) -> str:
        return _get_str("FTP_CATALOG_PATH", "")

    @property
    def monitoring_backup_dir(self) -> str:
        return _get_str("MONITORING_BACKUP_DIR", "")

    @property
    def sentry_dsn(self) -> str:
        return _get_str("SENTRY_DSN", "")

    @property
    def enable_prometheus_metrics(self) -> bool:
        return _get_bool("ENABLE_PROMETHEUS_METRICS", False)

    @property
    def sqlite_migration_source(self) -> str:
        return _get_str("SQLITE_MIGRATION_SOURCE", "")

    # ------------------------------------------------------------------
    # 6. EMAIL, OAUTH & PRESENSI RETENTION
    # ------------------------------------------------------------------
    @property
    def smtp_host(self) -> str:
        return _get_str("SMTP_HOST", "")

    @property
    def smtp_port(self) -> str:
        return _get_str("SMTP_PORT", "587")

    @property
    def smtp_user(self) -> str:
        return _get_str("SMTP_USER", "")

    @property
    def smtp_password(self) -> str:
        return os.getenv("SMTP_PASSWORD", "")

    @property
    def smtp_from_email(self) -> str:
        return _get_str("SMTP_FROM_EMAIL", "")

    @property
    def smtp_from_name(self) -> str:
        return _get_str("SMTP_FROM_NAME", "Training Development Center (TDC) PT PLN NPS")

    @property
    def smtp_use_tls(self) -> str:
        return _get_str("SMTP_USE_TLS", "true")

    @property
    def smtp_use_ssl(self) -> str:
        return _get_str("SMTP_USE_SSL", "false")

    @property
    def smtp_mock(self) -> str:
        return _get_str("SMTP_MOCK", "false")

    @property
    def smtp_allowed_relay_hosts(self) -> List[str]:
        raw = _get_str("SMTP_ALLOWED_RELAY_HOSTS", "")
        return [h.strip().lower() for h in raw.split(",") if h.strip()]

    @property
    def google_oauth_client_id(self) -> str:
        return _get_str("GOOGLE_OAUTH_CLIENT_ID", "")

    @property
    def google_oauth_client_secret(self) -> str:
        return _get_str("GOOGLE_OAUTH_CLIENT_SECRET", "")

    @property
    def google_oauth_redirect_uri(self) -> str:
        return _get_str("GOOGLE_OAUTH_REDIRECT_URI", "")

    @property
    def cc_tim_perencanaan_tdc(self) -> str:
        return _get_str("CC_TIM_PERENCANAAN_TDC", f"perencanaan.tdc@{self.corp_email_domain}")

    @property
    def email_recipient_allowlist(self) -> str:
        return _get_str("EMAIL_RECIPIENT_ALLOWLIST", "")

    @property
    def email_max_per_run(self) -> int:
        return _get_int("EMAIL_MAX_PER_RUN", 40)

    @property
    def email_time_budget_seconds(self) -> int:
        return _get_int("EMAIL_TIME_BUDGET_SECONDS", 45)

    @property
    def email_expired_max_days(self) -> int:
        return _get_int("EMAIL_EXPIRED_MAX_DAYS", 90)

    @property
    def presensi_photo_retention_days(self) -> int:
        return _get_int("PRESENSI_PHOTO_RETENTION_DAYS", 30)

    # ------------------------------------------------------------------
    # 7. AI COPILOT
    # ------------------------------------------------------------------
    @property
    def ai_provider(self) -> str:
        return _get_str("AI_PROVIDER", "gemini").lower()

    @property
    def omniroute_base_url(self) -> str:
        return _get_str("OMNIROUTE_BASE_URL", "")

    @property
    def omniroute_allowed_hosts(self) -> List[str]:
        if self.is_strict_env:
            raw = _get_str("OMNIROUTE_ALLOWED_HOSTS", "")
        else:
            raw = _get_str("OMNIROUTE_ALLOWED_HOSTS", "127.0.0.1,localhost")
        return [h.strip().lower() for h in raw.split(",") if h.strip()]

    @property
    def omniroute_api_key(self) -> str:
        return _get_str("OMNIROUTE_API_KEY", "")

    @property
    def omniroute_model(self) -> str:
        return _get_str("OMNIROUTE_MODEL", "Agent")

    @property
    def gemini_model_default(self) -> str:
        return _get_str("GEMINI_MODEL_DEFAULT", "gemini-3.5-flash-lite")

    @property
    def gemini_api_key(self) -> str:
        return _get_str("GEMINI_API_KEY", "") or _get_str("GOOGLE_API_KEY", "")

    # ------------------------------------------------------------------
    # 8. CORPORATE BRANDING (EXTERNALIZED — ZERO HARDCODE)
    # ------------------------------------------------------------------
    @property
    def corp_signer_name(self) -> str:
        return _get_str("CORP_SIGNER_NAME", "WILLY SISKA")

    @property
    def corp_signer_title(self) -> str:
        return _get_str("CORP_SIGNER_TITLE", "Director Human Capital")

    @property
    def corp_city(self) -> str:
        return _get_str("CORP_CITY", "Surabaya")

    @property
    def corp_email_domain(self) -> str:
        return _get_str("CORP_EMAIL_DOMAIN", "plnnusantarapower.co.id")

    @property
    def corp_tdc_email_domain(self) -> str:
        return _get_str("CORP_TDC_EMAIL_DOMAIN", "pln-npservices.com")


settings = Settings()


def is_strict_env() -> bool:
    """Helper tunggal untuk mendeteksi environment strict (`staging` atau `production`)."""
    return settings.is_strict_env


def validate_startup_settings() -> None:
    """
    Validasi fail-fast saat startup aplikasi:
    - `APP_ENV` wajib valid (`development`, `test`, `staging`, `production`).
    - Pada `is_strict_env()` (`staging`/`production`), wajib tersedia:
      `JWT_SECRET_KEY` (>= 32 char), `APP_ENCRYPTION_KEY`, `CRON_SECRET`, dan `DATABASE_URL` non-SQLite.
    """
    env_name = settings.app_env  # raises ValueError jika APP_ENV tidak valid
    if not settings.is_strict_env:
        return

    errors: List[str] = []
    jwt_sec = settings.jwt_secret_key
    if not jwt_sec:
        errors.append("JWT_SECRET_KEY belum diset")
    elif len(jwt_sec) < 32:
        errors.append("JWT_SECRET_KEY minimal 32 karakter")

    if not settings.app_encryption_key:
        errors.append("APP_ENCRYPTION_KEY belum diset")

    if not settings.cron_secret:
        errors.append("CRON_SECRET belum diset")

    db_url = settings.database_url
    if not db_url:
        errors.append("DATABASE_URL belum diset")
    elif db_url.lower().startswith("sqlite"):
        errors.append("DATABASE_URL tidak boleh memakai SQLite di staging/production")

    if errors:
        raise RuntimeError(
            f"[FAIL-FAST] Konfigurasi startup tidak valid untuk APP_ENV={env_name}: "
            + "; ".join(errors)
            + "."
        )
