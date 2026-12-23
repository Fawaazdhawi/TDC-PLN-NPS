# ============================================================================
# KATEGORI        : TESTING - WAVE 8 (DOCKER, PROBE OBSERVABILITY & CLI GUARD)
# FUNGSI          : Menguji Dockerfile non-root, /livez /readyz 503, JSON log +
#                   X-Request-ID, CLI guard production, dan kebersihan git ls-files.
# CARI            : [CARI: test wave 8, Dockerfile non-root, probe /livez /readyz, JSON log, CLI guard, git hygiene]
# TITIK UBAH UTAMA: _read, TestWave8DeployObservabilityCli
# ============================================================================

"""
Test Suite Wave 8: Container Hardening, Observability (`/livez`/`/readyz`/JSON Log/`X-Request-ID`),
CLI Hardening (`APP_ENV=production`), Placeholder Hygiene & Git Hygiene.
"""

import io
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import tests._isolated_env  # noqa: F401, E402
from fastapi.testclient import TestClient  # noqa: E402
from main import app  # noqa: E402


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


# Suite verifikasi container hardening, probe observability, CLI guard, dan git hygiene
class TestWave8DeployObservabilityCli(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_01_docker_deploy_pins_and_cron_parity(self):
        dockerignore = _read(".dockerignore")
        for pat in (
            ".env*",
            ".venv/",
            ".git/",
            "storage/",
            "writable/",
            "data_uji/",
            "data/uji/",
            "*.m4a",
            "*.zip",
            "*.pdf",
            "*.docx",
            "Pesan_WA_*.txt",
            "synology_ftp_catalog.json",
        ):
            self.assertIn(pat, dockerignore, f".dockerignore missing {pat}")

        dockerfile = _read("Dockerfile")
        self.assertIn("FROM python:3.12-slim AS builder", dockerfile)
        self.assertIn("FROM python:3.12-slim AS runtime", dockerfile)
        self.assertIn("USER appuser", dockerfile)
        self.assertIn("HEALTHCHECK", dockerfile)
        self.assertIn("/livez", dockerfile)
        self.assertIn("--proxy-headers", dockerfile)
        self.assertIn("--forwarded-allow-ips", dockerfile)
        self.assertIn("--timeout-keep-alive 30", dockerfile)
        self.assertIn("WEB_CONCURRENCY", dockerfile)
        self.assertIn("PORT", dockerfile)

        procfile = _read("Procfile")
        self.assertIn("--proxy-headers", procfile)
        self.assertIn("--forwarded-allow-ips", procfile)
        self.assertIn("--timeout-keep-alive 30", procfile)
        self.assertIn("WEB_CONCURRENCY", procfile)

        render_yaml = _read("render.yaml")
        self.assertIn("3.12", render_yaml)
        self.assertIn("--proxy-headers", render_yaml)
        self.assertIn("--timeout-keep-alive 30", render_yaml)
        self.assertIn("/livez", render_yaml)

        req_lines = [
            ln.strip()
            for ln in _read("requirements.txt").splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]
        self.assertGreaterEqual(len(req_lines), 20)
        for ln in req_lines:
            self.assertIn("==", ln, f"Unpinned dependency in requirements.txt: {ln}")
            self.assertNotIn(">=", ln)
        self.assertTrue(any(ln.startswith("nh3==") for ln in req_lines))
        self.assertTrue(any(ln.startswith("tzdata==") for ln in req_lines))

        ent_req = _read("requirements-enterprise.txt")
        for pkg in ("redis==", "rq==", "boto3==", "gunicorn==", "sentry-sdk", "prometheus-fastapi-instrumentator=="):
            self.assertIn(pkg, ent_req)

        vercel = json.loads(_read("vercel.json"))
        self.assertEqual(vercel["crons"][0]["schedule"], "0 2 * * *")
        gh_cron = _read(".github/workflows/daily_email_cron.yml")
        self.assertIn("02:00 UTC", gh_cron)

    def test_02_lifespan_and_health_probes(self):
        main_src = _read("main.py")
        self.assertIn("lifespan=lifespan", main_src)
        self.assertNotIn('@app.on_event("startup")', main_src)
        self.assertNotIn('@app.on_event("shutdown")', main_src)
        self.assertIn("engine.dispose()", main_src)

        with patch("main.test_db_connection", side_effect=AssertionError("/livez must not query DB")):
            r_live = self.client.get("/livez")
        self.assertEqual(r_live.status_code, 200)
        self.assertEqual(r_live.json()["status"], "alive")
        self.assertEqual(r_live.headers.get("cache-control"), "no-store")

        r_ready = self.client.get("/readyz")
        self.assertEqual(r_ready.status_code, 200)
        self.assertEqual(r_ready.json()["status"], "ready")
        self.assertTrue(r_ready.json()["checks"]["database"])

        with patch("main.test_db_connection", return_value={"connected": False}):
            r_ready_down = self.client.get("/readyz")
            self.assertEqual(r_ready_down.status_code, 503)
            self.assertEqual(r_ready_down.json()["status"], "not_ready")

            r_health_down = self.client.get("/api/health")
            self.assertEqual(r_health_down.status_code, 503)
            self.assertEqual(r_health_down.json()["status"], "degraded")
            self.assertFalse(r_health_down.json()["database"]["connected"])

        with patch.dict(os.environ, {"STORAGE_BACKEND": "local_fs", "STORAGE_NAS_DIR": "/nonexistent/tdc_nas_dir_wave8"}):
            r_ready_nas = self.client.get("/readyz")
            self.assertEqual(r_ready_nas.status_code, 503)
            self.assertFalse(r_ready_nas.json()["checks"]["storage"])

        with patch.dict(os.environ, {"REDIS_URL": "redis://127.0.0.1:6399/0"}):
            r_ready_redis = self.client.get("/readyz")
            self.assertEqual(r_ready_redis.status_code, 503)
            self.assertFalse(r_ready_redis.json()["checks"]["redis"])

        # Lifespan startup/shutdown + Prometheus fallback hook check
        with TestClient(app) as lifespan_client:
            r_lf = lifespan_client.get("/livez")
            self.assertEqual(r_lf.status_code, 200)

        from fastapi import FastAPI
        from config.observability import mount_prometheus_metrics
        with patch.dict(os.environ, {"ENABLE_PROMETHEUS_METRICS": "1"}):
            metrics_app = FastAPI()
            self.assertTrue(mount_prometheus_metrics(metrics_app))
            r_m = TestClient(metrics_app).get("/metrics")
            self.assertEqual(r_m.status_code, 200)
            self.assertIn("http", r_m.text.lower())

    def test_03_json_logging_request_id_and_no_operational_prints(self):
        r1 = self.client.get("/livez")
        rid1 = r1.headers.get("x-request-id")
        self.assertTrue(rid1 and len(rid1) >= 8)

        r2 = self.client.get("/livez", headers={"X-Request-ID": "trace-wave8-abc_123"})
        self.assertEqual(r2.headers.get("x-request-id"), "trace-wave8-abc_123")

        r3 = self.client.get("/livez", headers={"X-Request-ID": "bad id with spaces!!"})
        self.assertNotEqual(r3.headers.get("x-request-id"), "bad id with spaces!!")
        self.assertRegex(r3.headers.get("x-request-id", ""), r"^[A-Za-z0-9_.-]{1,64}$")

        from config.observability import JsonLogFormatter, REQUEST_ID_CTX

        fmt = JsonLogFormatter()
        tok = REQUEST_ID_CTX.set("req-json-999")
        try:
            rec = logging.LogRecord("tdc.test", logging.INFO, __file__, 10, "halo json %s", ("ok",), None)
            parsed = json.loads(fmt.format(rec))
        finally:
            REQUEST_ID_CTX.reset(tok)
        for k in ("timestamp", "level", "request_id", "logger", "message"):
            self.assertIn(k, parsed)
        self.assertEqual(parsed["request_id"], "req-json-999")
        self.assertEqual(parsed["message"], "halo json ok")

        # Subprocess stdout JSON validation
        out = subprocess.check_output(
            [
                sys.executable,
                "-c",
                "import logging; from config.observability import configure_logging; "
                "configure_logging(force=True); logging.getLogger('tdc.probe').info('stdout_json_ok')",
            ],
            cwd=str(ROOT),
            text=True,
        )
        lines = [ln for ln in out.splitlines() if ln.strip()]
        self.assertTrue(any(json.loads(ln).get("message") == "stdout_json_ok" for ln in lines))

        for rel in (
            "controllers/email_controller.py",
            "services/audit_service.py",
            "services/auth_service.py",
            "services/email_service.py",
            "services/sertifikasi_service.py",
        ):
            self.assertNotRegex(_read(rel), r"\bprint\(", f"Unexpected print() in {rel}")

    def test_04_cli_guards_and_migration_hardening(self):
        env_prod = dict(os.environ)
        env_prod["APP_ENV"] = "production"
        env_prod["PLN_TESTING"] = "0"

        for cmd in (
            [sys.executable, "db_cli.py", "sql", "DELETE FROM users"],
            [sys.executable, "db_cli.py", "show", "sys_security_state"],
            [sys.executable, "scripts/seed_comprehensive_demo.py"],
            [sys.executable, "manage_users.py", "akun-awal", "--otomatis"],
            [sys.executable, "manage_users.py", "amankan-semua", "--otomatis"],
            [sys.executable, "manage_users.py", "set-role", "8810001A", "viewer"],
        ):
            res = subprocess.run(cmd, cwd=str(ROOT), env=env_prod, capture_output=True, text=True)
            self.assertNotEqual(res.returncode, 0, f"Expected failure in production for {cmd}")

        # Even in dev/test, db_cli rejects mutations and allows read-only show without password_hash
        res_mut = subprocess.run(
            [sys.executable, "db_cli.py", "sql", "UPDATE pegawai SET nama_lengkap='X'"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(res_mut.returncode, 0)

        res_users = subprocess.run(
            [sys.executable, "db_cli.py", "show", "users"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(res_users.returncode, 0, res_users.stderr)
        self.assertNotIn("password_hash", res_users.stdout)

        mig_src = _read("scripts/migrate_tdc_sqlite_to_neon.py")
        self.assertNotIn("/home/dapp", mig_src)
        for weak in ('"12345678"', '"user1234"', '"tdcpln2026"'):
            self.assertNotIn(weak, mig_src)

        from manage_users import _redact_password
        masked = _redact_password("SuperSecretPass#2026")
        self.assertNotIn("Secret", masked)
        self.assertTrue(masked.startswith("Su") and masked.endswith("26"))

    def test_05_placeholder_and_git_hygiene(self):
        run_demo = _read("run_demo.py")
        self.assertIn("127.0.0.1", run_demo)
        self.assertNotIn('host="0.0.0.0"', run_demo)

        for rel in ("views/reservasi/dashboard.html", "scripts/generate_data_uji.py", "services/ftp_catalog_service.py"):
            txt = _read(rel)
            for forbidden in ("10.7.43.8", "ahmaddafa1017@gmail.com", "fawaazdhawi@gmail.com", "theopinem05@gmail.com"):
                self.assertNotIn(forbidden, txt, f"Forbidden placeholder {forbidden} found in {rel}")

        res_ver = subprocess.run([sys.executable, "verify_database.py"], cwd=str(ROOT), capture_output=True, text=True)
        self.assertEqual(res_ver.returncode, 0, res_ver.stderr + res_ver.stdout)
        self.assertIn("DIAGNOSTIK SELESAI", res_ver.stdout)

        tracked = subprocess.check_output(["git", "ls-files"], cwd=str(ROOT), text=True).splitlines()
        for f in tracked:
            if f.startswith(".env"):
                self.assertEqual(f, ".env.example", f"Unexpected env file tracked: {f}")
            self.assertNotEqual(f, "synology_ftp_catalog.json")
            self.assertFalse(f.startswith("Pesan_WA_"), f"Tracked WA text: {f}")
            if not f.startswith("frontend_tdc_public/assets/docs/"):
                self.assertFalse(f.endswith(".docx"), f"Tracked docx: {f}")
                self.assertFalse(f.endswith(".pdf"), f"Tracked pdf: {f}")
            self.assertFalse(f.startswith("data/uji/") or f.startswith("data_uji/"), f"Tracked test data dir: {f}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
