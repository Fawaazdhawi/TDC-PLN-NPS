# ============================================================================
# KATEGORI        : TESTING - WAVE 1 (SECURITY HOTFIX P0 & BOUNDARY GATES)
# FUNGSI          : Menguji validasi startup 12-factor, lockdown registrasi, lockout
#                   login, POST-only logout CSRF, isolasi dual-portal, dan boundary SSRF/AI.
# CARI            : [CARI: test wave 1, hotfix keamanan P0, lockdown registrasi, dual-portal isolation, boundary gate]
# TITIK UBAH UTAMA: _bearer, TestWave1SecurityHotfix
# ============================================================================

"""
Test Suite Wave 1: Security Hotfix P0, Auth/CSRF, Dual-Portal RBAC, Boundary Gates, SSRF & 12-Factor Config.
Berjalan terisolasi penuh di SQLite sementara melalui tests/_isolated_env.py.
"""

import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

import jwt  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from config.database import SessionLocal  # noqa: E402
from config.settings import is_strict_env, settings, validate_startup_settings  # noqa: E402
from main import app  # noqa: E402
from models import Pegawai, User  # noqa: E402
from models.tdc_reservasi import PortalUserAccess  # noqa: E402
from services import ai_copilot_service as cop_svc  # noqa: E402
from services import ai_tools_registry as reg  # noqa: E402
from services.auth_service import get_jwt_secret, JWT_ALGORITHM  # noqa: E402
from services.bulk_audit_service import build_bulk_audit_zip  # noqa: E402
from services.crypto_service import is_encrypted_secret  # noqa: E402
from services.ellipse_sync_service import normalize_google_sheet_export_url  # noqa: E402
from services.state_backend import get_state_backend  # noqa: E402

client = TestClient(app)


def _bearer(nid: str, pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# Suite regresi Wave 1 untuk konfigurasi ketat, auth/CSRF, dan batas akses dual-portal
class TestWave1SecurityHotfix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        get_state_backend().delete_prefix("rl:")
        cls.admin_hdr = _bearer("8810001A")
        cls.staff_hdr = _bearer("9210002B")
        cls.mgt_hdr = _bearer("8510003C")
        cls.viewer_hdr = _bearer("9510004D")

        # Seed 1 pegawai aktif TANPA akun login (untuk uji blokir self-register NID eksisting)
        r_peg = client.post(
            "/api/pegawai",
            headers=cls.staff_hdr,
            json={
                "nid": "7788001E",
                "nama_lengkap": "Pegawai Eksisting Tanpa Akun",
                "id_jabatan": 1,
                "email_korporat": "eksisting.tanpa.akun@plnnusantarapower.co.id",
                "unit_kerja": "Unit Uji",
            },
        )
        assert r_peg.status_code in (201, 409), r_peg.text

        # Seed akun dual-portal: monitoring_role=viewer, reservasi_role=admin
        r_ra = client.post(
            "/api/user/save",
            headers=cls.admin_hdr,
            json={
                "nid": "7788002R",
                "fullname": "Admin Portal Reservasi Saja",
                "email": "reservasi.admin@plnnusantarapower.co.id",
                "unit_kerja": "Divisi TDC",
                "monitoring_role": "viewer",
                "reservasi_role": "admin",
                "password": "StrongResAdmin#2026",
                "is_active": 1,
            },
        )
        assert r_ra.status_code in (200, 201), r_ra.text
        cls.res_admin_hdr = _bearer("7788002R", "StrongResAdmin#2026")
        cls.res_admin_uid = r_ra.json()["data"]["user_id"]

    # 1. 12-Factor Config & Fail-Fast Startup Secrets
    def test_01_settings_validation_and_fail_fast(self):
        self.assertEqual(settings.jwt_expire_hours, 8)
        self.assertEqual(settings.pdf_target_bytes, 512000)
        self.assertFalse(is_strict_env())

        with patch.dict(os.environ, {"APP_ENV": "invalid_env"}):
            with self.assertRaises(ValueError):
                _ = settings.app_env

        for env_name in ("staging", "production"):
            with patch.dict(
                os.environ,
                {
                    "APP_ENV": env_name,
                    "JWT_SECRET_KEY": "short",
                    "APP_ENCRYPTION_KEY": "",
                    "CRON_SECRET": "",
                    "DATABASE_URL": "sqlite:///tmp.db",
                },
            ):
                self.assertTrue(is_strict_env())
                with self.assertRaises(RuntimeError) as ctx:
                    validate_startup_settings()
                err_msg = str(ctx.exception)
                self.assertIn("JWT_SECRET_KEY", err_msg)
                self.assertIn("APP_ENCRYPTION_KEY", err_msg)
                self.assertIn("CRON_SECRET", err_msg)
                self.assertIn("DATABASE_URL", err_msg)

    # 2. Lockdown /auth/register & Anti-Account-Takeover NID Eksisting
    def test_02_register_lockdown_and_existing_nid_block(self):
        # Default ALLOW_PUBLIC_REGISTRATION=0 -> 403
        r_def = client.post(
            "/auth/register",
            json={"nid": "7788099N", "fullname": "Baru", "email": "baru99@pln.co.id", "password": "StrongPass#2026"},
        )
        self.assertEqual(r_def.status_code, 403)
        self.assertEqual(r_def.json()["detail"]["error_code"], "REGISTRATION_DISABLED")

        # Strict env selalu terkunci meski ALLOW_PUBLIC_REGISTRATION=1
        with patch.dict(os.environ, {"APP_ENV": "staging", "ALLOW_PUBLIC_REGISTRATION": "1"}):
            r_stg = client.post(
                "/auth/register",
                json={"nid": "7788099N", "fullname": "Baru", "email": "baru99@pln.co.id", "password": "StrongPass#2026"},
            )
            self.assertEqual(r_stg.status_code, 403)

        # Dev/test dengan ALLOW_PUBLIC_REGISTRATION=1: blokir keras pengikatan NID pegawai eksisting
        with patch.dict(os.environ, {"ALLOW_PUBLIC_REGISTRATION": "1"}):
            r_takeover = client.post(
                "/auth/register",
                json={
                    "nid": "7788001E",
                    "fullname": "Penyerang",
                    "email": "penyerang@evil.test",
                    "password": "StrongPass#2026",
                },
            )
            self.assertEqual(r_takeover.status_code, 403)
            self.assertEqual(r_takeover.json()["detail"]["error_code"], "ACCOUNT_REQUIRES_ADMIN_ACTIVATION")

    # 3. Lockout Long Identifier + Anti-Enumerasi Login
    def test_03_lockout_long_email_and_anti_enumeration(self):
        long_email = "pengguna.sangat.panjang.lockout.test@plnnusantarapower.co.id"
        for _ in range(5):
            r = client.post("/api/auth/login", json={"username_nid": long_email, "password": "WrongPassword#1"})
            self.assertEqual(r.status_code, 401)
            self.assertEqual(r.json()["detail"]["error_code"], "INVALID_CREDENTIALS")
        r_locked = client.post("/api/auth/login", json={"username_nid": long_email, "password": "WrongPassword#1"})
        self.assertEqual(r_locked.status_code, 429)
        self.assertEqual(r_locked.json()["detail"]["error_code"], "TOO_MANY_ATTEMPTS")

    # 4. Logout POST + CSRF, GET tidak mutasi, Cookie TTL 8h, No raw JWT di JSON set_cookie=True, pv wajib, Origin: null
    def test_04_logout_post_csrf_cookie_ttl_origin_null_and_pv(self):
        c = TestClient(app)
        login_res = c.post(
            "/api/auth/login",
            json={"username_nid": "8810001A", "password": "pln12345", "set_cookie": True},
        )
        self.assertEqual(login_res.status_code, 200)
        body = login_res.json()
        self.assertNotIn("access_token", body, "JWT mentah tidak boleh dikembalikan di JSON saat set_cookie=True")
        set_cookies = "\n".join(login_res.headers.get_list("set-cookie"))
        self.assertIn("Max-Age=28800", set_cookies)
        csrf_val = c.cookies.get("pln_csrf_token")
        self.assertTrue(csrf_val)

        # GET /auth/logout & GET /logout & GET /api/auth/logout tidak boleh memutasi sesi (405)
        for path in ("/auth/logout", "/logout", "/api/auth/logout"):
            g = c.get(path)
            self.assertEqual(g.status_code, 405, f"GET {path} harus 405")
        self.assertTrue(c.get("/api/auth/session").json()["authenticated"], "GET logout tidak boleh mencabut sesi")

        # Origin: null wajib ditolak 403 CSRF
        r_null = c.post(
            "/api/auth/logout",
            headers={"X-CSRF-Token": csrf_val, "Origin": "null"},
        )
        self.assertEqual(r_null.status_code, 403)
        self.assertEqual(r_null.json()["detail"]["error_code"], "CSRF_ORIGIN_MISMATCH")

        # POST logout via cookie tanpa CSRF header ditolak 403
        r_nocsrf = c.post("/api/auth/logout")
        self.assertEqual(r_nocsrf.status_code, 403)

        # POST logout via cookie + CSRF header sah berhasil mencabut sesi
        r_ok = c.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_val})
        self.assertEqual(r_ok.status_code, 200)
        self.assertFalse(c.get("/api/auth/session").json()["authenticated"])

        # Token valid signature TANPA klaim pv wajib ditolak 401
        now = datetime.now(timezone.utc)
        no_pv_tok = jwt.encode(
            {
                "sub": "8810001A",
                "id_user": 1,
                "id_pegawai": 1,
                "role": "admin",
                "exp": int((now + timedelta(hours=1)).timestamp()),
            },
            get_jwt_secret(),
            algorithm=JWT_ALGORITHM,
        )
        self.assertEqual(
            client.get("/api/sertifikasi", headers={"Authorization": f"Bearer {no_pv_tok}"}).status_code,
            401,
        )

    # 5. RBAC Negatif: Viewer 403 pada 5 endpoint Bulk-Audit/FTP & 3 endpoint Audit-Log + redaksi IP
    def test_05_viewer_forbidden_bulk_audit_ftp_and_audit_log(self):
        # 5 endpoint Bulk-Audit & FTP
        self.assertEqual(client.get("/api/ftp-catalog/summary", headers=self.viewer_hdr).status_code, 403)
        self.assertEqual(client.get("/api/ftp-catalog/search?q=Budi", headers=self.viewer_hdr).status_code, 403)
        self.assertEqual(
            client.post("/api/sertifikasi/bulk-audit-check", json={"raw_text": "Budi"}, headers=self.viewer_hdr).status_code,
            403,
        )
        self.assertEqual(
            client.post("/api/sertifikasi/bulk-audit-export-excel", json={"items": [{"nama": "Budi"}]}, headers=self.viewer_hdr).status_code,
            403,
        )
        self.assertEqual(
            client.post("/api/sertifikasi/bulk-audit-download-zip", json={"items": [{"nama": "Budi"}]}, headers=self.viewer_hdr).status_code,
            403,
        )
        # Manajemen boleh read-only FTP catalog, namun dilarang bulk-audit-download-zip
        self.assertEqual(client.get("/api/ftp-catalog/summary", headers=self.mgt_hdr).status_code, 200)
        self.assertEqual(
            client.post("/api/sertifikasi/bulk-audit-download-zip", json={"items": [{"nama": "Budi"}]}, headers=self.mgt_hdr).status_code,
            403,
        )
        # Verifikasi guard langsung di service build_bulk_audit_zip
        with self.assertRaises(HTTPException) as ctx:
            build_bulk_audit_zip(items=[{"nama": "Budi"}], current_user={"role": "viewer"})
        self.assertEqual(ctx.exception.status_code, 403)

        # 3 endpoint Audit Log ditolak untuk viewer
        self.assertEqual(client.get("/api/audit-log/aktivitas-pengguna", headers=self.viewer_hdr).status_code, 403)
        self.assertEqual(client.get("/api/audit-log/actors", headers=self.viewer_hdr).status_code, 403)
        self.assertEqual(client.get("/api/audit-log/telemetry", headers=self.viewer_hdr).status_code, 403)

        # Staff boleh membaca aktivitas-pengguna tetapi kolom IP wajib teredaksi (None)
        r_staff_audit = client.get("/api/audit-log/aktivitas-pengguna", headers=self.staff_hdr)
        self.assertEqual(r_staff_audit.status_code, 200)
        for row in r_staff_audit.json().get("data", []):
            self.assertIsNone(row.get("ip"))

    # 6. Dual-Portal Isolation & Staff tidak boleh hapus pegawai Admin & /api/jabatan wajib auth
    def test_06_dual_portal_isolation_jabatan_auth_and_admin_pegawai_guard(self):
        # Anonim pada /api/jabatan -> 401
        self.assertEqual(client.get("/api/jabatan").status_code, 401)
        self.assertEqual(client.get("/api/jabatan/1").status_code, 401)
        self.assertEqual(client.get("/api/jabatan", headers=self.viewer_hdr).status_code, 200)

        # Staff mencoba soft-delete pegawai Admin (id_pegawai=1) -> 403
        self.assertEqual(client.delete("/api/pegawai/1", headers=self.staff_hdr).status_code, 403)
        self.assertEqual(client.post("/api/pegawai/bulk-delete", json={"ids": [1]}, headers=self.staff_hdr).status_code, 403)

        # reservasi_admin (monitoring_role=viewer) DITOLAK 403 memutasi public.users
        self.assertEqual(
            client.put(
                f"/api/user/update/{self.res_admin_uid}",
                headers=self.res_admin_hdr,
                json={"monitoring_role": "admin"},
            ).status_code,
            403,
        )
        self.assertEqual(
            client.put(
                "/api/user/update/4",
                headers=self.res_admin_hdr,
                json={"password": "HijackedPass#2026"},
            ).status_code,
            403,
        )
        self.assertEqual(
            client.put(
                "/api/user/update/4",
                headers=self.res_admin_hdr,
                json={"is_active": 0},
            ).status_code,
            403,
        )
        self.assertEqual(
            client.delete("/api/user/delete/4", headers=self.res_admin_hdr).status_code,
            403,
        )
        # Namun reservasi_admin BOLEH mengelola PortalUserAccess
        ok_portal = client.put(
            "/api/user/update/4",
            headers=self.res_admin_hdr,
            json={"catatan_skenario": "Diatur oleh Admin Portal Reservasi"},
        )
        self.assertEqual(ok_portal.status_code, 200, ok_portal.text)

        # AI Copilot: can_user_admin wajib False untuk reservasi_admin (non-admin Monitoring)
        ai_st = client.get("/api/ai/status", headers=self.res_admin_hdr).json()
        self.assertFalse(ai_st["can_user_admin"])
        self.assertNotIn("reset_user_password_admin", ai_st["tools_agent"])

    # 7. Boundary Gates: DB Viewer, SSRF Ellipse, AI Copilot Test Connection/Model/HitL, Health & Cron
    def test_07_boundary_gates_ssrf_db_viewer_ai_and_health(self):
        # SSRF Ellipse: tolak file:///etc/passwd & host non-Google Sheets
        for bad_sheet in (
            "file:///etc/passwd",
            "http://127.0.0.1:8000/secret.csv",
            "https://evil.example/docs.google.com/spreadsheets/d/123456789012/edit",
        ):
            with self.assertRaises(HTTPException) as ctx:
                normalize_google_sheet_export_url(bad_sheet)
            self.assertEqual(ctx.exception.status_code, 400)

        # DB Viewer diblokir total di staging & production meski ENABLE_DB_VIEWER=1
        for strict_env in ("staging", "production"):
            with patch.dict(os.environ, {"APP_ENV": strict_env, "ENABLE_DB_VIEWER": "1"}):
                self.assertEqual(client.get("/api/database/tables", headers=self.admin_hdr).status_code, 404)
                self.assertEqual(client.get("/api/database/table/users", headers=self.admin_hdr).status_code, 404)
                self.assertEqual(
                    client.post("/api/database/query", json={"query": "SELECT * FROM users"}, headers=self.admin_hdr).status_code,
                    404,
                )
                self.assertEqual(client.get("/db-viewer").status_code, 404)

        # POST /api/ai/test-connection anonim tanpa BYOK wajib ditolak 401
        r_ai_anon = client.post("/api/ai/test-connection", json={"provider": "gemini"})
        self.assertEqual(r_ai_anon.status_code, 401)

        # Validasi model AI regex ketat (tolak traversal / query injection)
        r_bad_model = client.post(
            "/api/ai/test-connection",
            headers=self.admin_hdr,
            json={"provider": "gemini", "model": "../../etc/passwd"},
        )
        self.assertEqual(r_bad_model.status_code, 400)

        # Omniroute SSRF di staging/production memblokir loopback & gagal-tertutup pada DNS error
        with patch.dict(os.environ, {"APP_ENV": "production"}):
            with self.assertRaises(cop_svc.AICopilotUpstreamError):
                cop_svc._validate_omniroute_base_url("http://127.0.0.1:20129/v1")
            with self.assertRaises(cop_svc.AICopilotUpstreamError):
                cop_svc._validate_omniroute_base_url("https://nonexistent.invalid.pln.local/v1")

        # HitL custom password dienkripsi Fernet (tidak plaintext) & tolak password lemah
        db = SessionLocal()
        try:
            adm_caps = reg.resolve_copilot_caps({"id_user": 1, "nid": "8810001A", "role": "admin", "reservasi_role": "admin"})
            weak_res = reg._tool_reset_user_password_admin_preview(db, adm_caps, None, {"nid": "9510004D", "custom_password": "123456"})
            self.assertIn("error", weak_res)

            ok_prev = reg._tool_reset_user_password_admin_preview(db, adm_caps, None, {"nid": "9510004D", "custom_password": "StrongHitl#2026"})
            pa = ok_prev["pending_action"]
            from services.state_backend import get_state_backend
            stored = get_state_backend().get_json(f"hitl:{pa['action_id']}")
            self.assertIsNotNone(stored)
            self.assertNotIn("custom_password", stored["payload"])
            self.assertTrue(is_encrypted_secret(stored["payload"]["custom_password_enc"]))
            self.assertNotIn("StrongHitl#2026", stored["payload"]["custom_password_enc"])
        finally:
            db.close()

        # /api/health publik minimal (tanpa schema_version / mode)
        h = client.get("/api/health").json()
        self.assertEqual(h["status"], "ok")
        self.assertTrue(h["database"]["connected"])
        self.assertNotIn("mode", h["database"])
        self.assertNotIn("schema_version", h["database"])

        # Cron secret kosong di staging/production -> 503
        with patch.dict(os.environ, {"APP_ENV": "staging", "CRON_SECRET": ""}):
            self.assertEqual(client.get("/api/notifications/email/cron-daily").status_code, 503)

    # 8. JTI revoke pada change_my_password, PortalUserAccess sync downgrade, DB session release sebelum await LLM, & error masking
    def test_08_change_password_jti_portal_sync_db_release_and_error_masking(self):
        # 1. Buat akun khusus uji change-password & downgrade sync
        r_u = client.post(
            "/api/user/save",
            headers=self.admin_hdr,
            json={
                "nid": "7788003C",
                "fullname": "Uji ChangePass Sync",
                "email": "changepass.sync@plnnusantarapower.co.id",
                "unit_kerja": "Divisi TDC",
                "monitoring_role": "staff",
                "reservasi_role": "staff",
                "password": "InitStrong#2026",
                "is_active": 1,
            },
        )
        self.assertEqual(r_u.status_code, 200, r_u.text)
        uid = r_u.json()["data"]["user_id"]

        # Downgrade role via PUT /api/users/{nid} harus ikut menurunkan PortalUserAccess
        r_down = client.put("/api/users/7788003C", headers=self.admin_hdr, json={"role": "viewer"})
        self.assertEqual(r_down.status_code, 200, r_down.text)
        db = SessionLocal()
        try:
            acc = db.query(PortalUserAccess).filter(PortalUserAccess.id_user == uid).first()
            self.assertIsNotNone(acc)
            self.assertEqual(acc.reservasi_role, "viewer")
            self.assertEqual(acc.can_approve_reservasi, 0)
        finally:
            db.close()

        # change_my_password mencabut JTI segera
        tok_hdr = _bearer("7788003C", "InitStrong#2026")
        r_cp = client.post(
            "/api/auth/change-password",
            headers=tok_hdr,
            json={"password_lama": "InitStrong#2026", "password_baru": "NextStrong#2027"},
        )
        self.assertEqual(r_cp.status_code, 200, r_cp.text)
        self.assertEqual(client.get("/api/auth/me", headers=tok_hdr).status_code, 401)

        # 2. Verifikasi sesi DB dilepas sebelum await LLM pada /api/ai/chat
        session_events = []
        orig_session_local = __import__("controllers.ai_copilot_controller", fromlist=["SessionLocal"]).SessionLocal

        class _TrackingSession:
            def __init__(self, inner):
                self._inner = inner

            def __getattr__(self, item):
                return getattr(self._inner, item)

            def close(self):
                session_events.append("db_closed")
                return self._inner.close()

        async def _fake_chat(**kwargs):
            session_events.append("llm_awaited")
            self.assertIsNone(kwargs.get("db"), "DB session harus None saat await run_copilot_chat")
            return {"status": "success", "reply": "OK"}

        with (
            patch("controllers.ai_copilot_controller.SessionLocal", side_effect=lambda: _TrackingSession(orig_session_local())),
            patch("controllers.ai_copilot_controller.run_copilot_chat", side_effect=_fake_chat),
        ):
            r_chat = client.post(
                "/api/ai/chat",
                headers={**self.admin_hdr, "X-AI-Provider": "gemini", "X-AI-Api-Key": "AIzaSy-Test-Key"},
                json={"message": "Halo", "mode": "chat", "portal": "reservasi", "history": []},
            )
            self.assertEqual(r_chat.status_code, 200, r_chat.text)
        self.assertEqual(session_events[:2], ["db_closed", "llm_awaited"])

        # 3. Error masking di admin_controller tidak membocorkan raw exception string
        with patch("controllers.admin_controller.backup_monitoring_service.create_monitoring_backup", side_effect=RuntimeError("SECRET_INTERNAL_DSN_LEAK")):
            r_err = client.post("/api/admin/backups", headers=self.admin_hdr, json={"include_pdfs": False})
            self.assertEqual(r_err.status_code, 500)
            self.assertNotIn("SECRET_INTERNAL_DSN_LEAK", r_err.text)
            self.assertIn("error_id", r_err.json()["detail"])


if __name__ == "__main__":
    unittest.main()
