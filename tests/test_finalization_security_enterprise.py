# ============================================================================
# KATEGORI        : TESTING - REGRESI FINALISASI ENTERPRISE (WAVES 1-9)
# FUNGSI          : Menguji isolasi hermetic, RBAC negatif, SSRF, XSS nh3, CSRF,
#                   upload 413/magic bytes, atomic rate limit, Alembic 0004, dan /tdc + /api/v1/.
# CARI            : [CARI: test finalisasi enterprise, regresi Wave 9, isolasi hermetic, SSRF CSRF, subpath /tdc]
# TITIK UBAH UTAMA: _login, TestFinalizationSecurityEnterprise
# ============================================================================

"""
Test Suite Regresi Finalisasi Wave 9: Keamanan, Enterprise Readiness & Hermetic Isolation (Waves 1-9)

Memverifikasi dalam satu suite regresi menyeluruh:
 1. Hermetic Isolation: WRITABLE_DIR, EMAIL_OUTBOX_DIR, STORAGE_LOCAL_DIR/NAS, MONITORING_BACKUP_DIR -> temp dir,
    FTP_CATALOG_PATH -> tests/fixtures/ftp_catalog_sample.json (0 artefak di workspace).
 2. RBAC Negatif: pembatasan ketat antar role (admin/staff/manajemen/viewer) di seluruh endpoint sensitif.
 3. Takeover Akun & Anti-Enumerasi: ALLOW_PUBLIC_REGISTRATION=0 di strict env, error_code seragam INVALID_CREDENTIALS.
 4. SSRF Guard: validate_smtp_target menolak loopback/link-local/private & port ilegal; Omniroute allowlist strict env.
 5. XSS nh3 CMS: sanitasi HTML CMS via nh3 (zero <script>/onerror/javascript:).
 6. CSRF & Logout GET Ditolak: mutasi cookie tanpa X-CSRF-Token -> 403; GET /api/auth/logout -> 405; POST revoke JTI.
 7. Formula Excel Sanitization: sanitize_spreadsheet_cell & export nyata bebas formula mentah.
 8. Upload >4MB / >5MB HTTP 413 & Magic Bytes Guard.
 9. Atomic Rate-Limit StateBackend (sequential + concurrent thread safety).
10. Alembic 0004 Upgrade + Downgrade + Upgrade Head Reversibel pada Fresh DB.
11. Soft-Delete Kepatuhan (deleted_at terisi, data tetap ada di DB namun tersaring dari daftar aktif).
12. Pagination Server-Side (silent clamp <= 200, metadata total/page/limit/has_more).
13. Health Probes (/livez, /readyz HTTP 503 saat DB down, X-Request-ID).
14. Subpath APP_ROOT_PATH=/tdc & Alias /api/v1/.
"""

import concurrent.futures
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, inspect, text  # noqa: E402

import main  # noqa: E402
from config.database import SessionLocal  # noqa: E402
from config.paths import WRITABLE_DIR  # noqa: E402
from config.settings import settings  # noqa: E402
from controllers.reservasi.setting_controller import _clean_page_body  # noqa: E402
from models import Sertifikasi  # noqa: E402
from services.email_service import EMAIL_OUTBOX_DIR  # noqa: E402
from services.export_security import sanitize_spreadsheet_cell  # noqa: E402
from services.ftp_catalog_service import get_ftp_catalog_repository  # noqa: E402
from services.reservasi.email_service import validate_smtp_target  # noqa: E402
from services.state_backend import get_state_backend  # noqa: E402

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
client = TestClient(main.app)


def _login(nid: str, password: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": password})
    assert r.status_code == 200, f"Gagal login {nid}: {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# Suite regresi terintegrasi seluruh pagar keamanan dan kesiapan enterprise Wave 1-9
class TestFinalizationSecurityEnterprise(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.admin_hdr = _login("8810001A")
        cls.staff_hdr = _login("9210002B")
        cls.mgt_hdr = _login("8510003C")
        cls.viewer_hdr = _login("9510004D")

    def test_01_hermetic_isolation_paths_and_ftp_fixture(self):
        root_real = os.path.realpath(ROOT_DIR)
        tmp_root = os.path.realpath(tests._isolated_env._TMP_ROOT)

        self.assertTrue(os.path.realpath(WRITABLE_DIR).startswith(tmp_root))
        self.assertTrue(os.path.realpath(EMAIL_OUTBOX_DIR).startswith(tmp_root))
        self.assertTrue(os.path.realpath(settings.storage_nas_dir).startswith(tmp_root))
        self.assertTrue(os.path.realpath(settings.monitoring_backup_dir).startswith(tmp_root))
        self.assertFalse(os.path.realpath(WRITABLE_DIR).startswith(os.path.join(root_real, "writable")))
        self.assertFalse(os.path.realpath(EMAIL_OUTBOX_DIR).startswith(os.path.join(root_real, "storage")))

        expected_fixture = os.path.realpath(os.path.join(ROOT_DIR, "tests", "fixtures", "ftp_catalog_sample.json"))
        self.assertEqual(os.path.realpath(settings.ftp_catalog_path), expected_fixture)
        self.assertTrue(os.path.isfile(expected_fixture))
        repo = get_ftp_catalog_repository()
        res = repo.search(q="Budi")
        self.assertGreaterEqual(res["total_matched"], 1)

    def test_02_rbac_negatif_lintas_aktor(self):
        # Audit log hanya admin
        self.assertEqual(client.get("/api/audit-log", headers=self.staff_hdr).status_code, 403)
        self.assertEqual(client.get("/api/audit-log", headers=self.mgt_hdr).status_code, 403)
        self.assertEqual(client.get("/api/audit-log", headers=self.viewer_hdr).status_code, 403)

        # Kelola user hanya admin
        self.assertEqual(
            client.post("/api/users", headers=self.staff_hdr, json={"nid": "9999888Z", "role": "viewer"}).status_code,
            403,
        )
        self.assertEqual(
            client.post("/api/users", headers=self.viewer_hdr, json={"nid": "9999888Z", "role": "admin"}).status_code,
            403,
        )

        # FTP Catalog & Bulk Audit ZIP
        self.assertEqual(client.get("/api/ftp-catalog/search?q=Budi", headers=self.viewer_hdr).status_code, 403)
        self.assertEqual(
            client.post("/api/sertifikasi/bulk-audit-download-zip", json={"items": [{"nama": "Budi"}]}, headers=self.viewer_hdr).status_code,
            403,
        )
        self.assertEqual(
            client.post("/api/sertifikasi/bulk-audit-download-zip", json={"items": [{"nama": "Budi"}]}, headers=self.mgt_hdr).status_code,
            403,
        )

        # Backup reservasi hanya admin (dan wajib POST)
        self.assertEqual(client.get("/api/backup/run", headers=self.admin_hdr).status_code, 405)
        self.assertEqual(client.post("/api/backup/run", headers=self.viewer_hdr).status_code, 403)

        # Guard /dashboard untuk anonim
        r_dash_anon = client.get("/dashboard", follow_redirects=False)
        self.assertIn(r_dash_anon.status_code, (302, 307))
        self.assertIn("login=1", r_dash_anon.headers.get("location", ""))

    def test_03_takeover_and_anti_enumeration(self):
        # Error login seragam untuk NID tidak ada vs password salah
        r_missing = client.post("/api/auth/login", json={"username_nid": "0000NOPE", "password": "wrongpassword"})
        r_bad_pw = client.post("/api/auth/login", json={"username_nid": "9510004D", "password": "wrongpassword"})
        self.assertEqual(r_missing.status_code, 401)
        self.assertEqual(r_bad_pw.status_code, 401)
        self.assertEqual(r_missing.json()["detail"]["error_code"], "INVALID_CREDENTIALS")
        self.assertEqual(r_bad_pw.json()["detail"]["error_code"], "INVALID_CREDENTIALS")
        self.assertEqual(r_missing.json()["detail"]["message"], r_bad_pw.json()["detail"]["message"])

        # Bersihkan login attempt agar tidak mengganggu test lain
        db = SessionLocal()
        try:
            from models import LoginAttempt
            db.query(LoginAttempt).filter(LoginAttempt.nid.in_(["0000NOPE", "9510004D"])).delete(synchronize_session=False)
            db.commit()
        finally:
            db.close()

        # Registrasi publik terkunci pada production/staging (anti account takeover)
        with mock.patch.dict(os.environ, {"APP_ENV": "production", "ALLOW_PUBLIC_REGISTRATION": "1"}):
            self.assertFalse(settings.allow_public_registration)
            r_reg = client.post(
                "/auth/register",
                json={
                    "nid": "8810001A",
                    "fullname": "Attacker",
                    "email": "attacker@example.com",
                    "password": "Password123!",
                },
            )
            self.assertEqual(r_reg.status_code, 403)

    def test_04_ssrf_guards_smtp_and_omniroute(self):
        for bad_host, bad_port in (
            ("169.254.169.254", 587),
            ("127.0.0.1", 587),
            ("10.0.0.1", 587),
            ("smtp.gmail.com", 22),
            ("smtp.gmail.com", 80),
        ):
            with self.assertRaises((ValueError, HTTPException)):
                validate_smtp_target(bad_host, bad_port)

        # Di strict env tanpa OMNIROUTE_ALLOWED_HOSTS, daftar host diizinkan kosong (fail-closed)
        with mock.patch.dict(os.environ, {"APP_ENV": "production", "OMNIROUTE_ALLOWED_HOSTS": ""}):
            self.assertEqual(settings.omniroute_allowed_hosts, [])

    def test_05_xss_nh3_cms_sanitization(self):
        dirty = (
            '<script>alert("xss")</script>'
            '<img src="x" onerror="alert(2)">'
            '<a href="javascript:alert(3)">Klik</a>'
            '<p class="lead">Konten <strong>Aman</strong> TDC</p>'
        )
        clean = _clean_page_body(dirty)
        self.assertNotIn("<script", clean.lower())
        self.assertNotIn("onerror", clean.lower())
        self.assertNotIn("javascript:", clean.lower())
        self.assertIn("Konten", clean)
        self.assertIn("<strong>Aman</strong>", clean)

    def test_06_csrf_enforcement_and_logout_post_only_jti_revoke(self):
        # GET /api/auth/logout ditolak
        self.assertEqual(client.get("/api/auth/logout").status_code, 405)

        # Login memakai cookie HttpOnly terpisah (body tidak membocorkan access_token saat set_cookie=True)
        c_cookie = TestClient(main.app)
        r_login = c_cookie.post(
            "/api/auth/login",
            json={"username_nid": "9210002B", "password": "pln12345", "set_cookie": True},
        )
        self.assertEqual(r_login.status_code, 200)
        self.assertNotIn("access_token", r_login.json())
        token = c_cookie.cookies.get("access_token")
        csrf_tok = c_cookie.cookies.get("pln_csrf_token")
        self.assertTrue(token)
        self.assertTrue(csrf_tok)

        # Mutasi memakai cookie TANPA X-CSRF-Token wajib ditolak 403
        r_no_csrf = c_cookie.post(
            "/api/pelatihan",
            json={
                "id_pegawai": 4,
                "judul_pelatihan": "Uji CSRF Reject",
                "penyelenggara": "TDC",
                "tahun_pelaksanaan": 2026,
                "tgl_mulai": "2026-06-01",
                "tgl_selesai": "2026-06-02",
            },
        )
        self.assertEqual(r_no_csrf.status_code, 403)

        # Logout via POST + CSRF mencabut JTI token
        r_out = c_cookie.post("/api/auth/logout", headers={"X-CSRF-Token": csrf_tok})
        self.assertEqual(r_out.status_code, 200)

        # Bearer token yang sudah dicabut tidak boleh bisa dipakai lagi
        r_after = client.get("/api/pegawai", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(r_after.status_code, 401)

    def test_07_formula_excel_sanitization(self):
        for dangerous in ("=CMD|' /C calc'!A0", "+1+1", "-2+3", "@SUM(A1:A5)", "\t=1", "\r=1"):
            sanitized = sanitize_spreadsheet_cell(dangerous)
            self.assertIsInstance(sanitized, str)
            self.assertTrue(sanitized.startswith("'"), f"Formula belum dinetralkan: {dangerous!r} -> {sanitized!r}")

        self.assertEqual(sanitize_spreadsheet_cell(12345), 12345)
        self.assertEqual(sanitize_spreadsheet_cell(98.5), 98.5)
        self.assertEqual(sanitize_spreadsheet_cell("Budi Santoso"), "Budi Santoso")

    def test_08_upload_size_413_and_magic_bytes(self):
        # Dokumen > 4 MB ditolak HTTP 413
        oversized_pdf = b"%PDF-1.4\n" + (b"0" * (4 * 1024 * 1024 + 2048))
        r_big_pdf = client.post(
            "/api/dokumen/unggah-berdasarkan-nama",
            headers=self.staff_hdr,
            files={"file": ("9510004D_Budi_Santoso_Big.pdf", oversized_pdf, "application/pdf")},
        )
        self.assertEqual(r_big_pdf.status_code, 413)

        # Gambar > 5 MB ditolak HTTP 413
        oversized_img = b"\x89PNG\r\n\x1a\n" + (b"\x00" * (5 * 1024 * 1024 + 2048))
        r_big_img = client.post(
            "/api/slideshow/upload",
            headers=self.admin_hdr,
            files={"image": ("oversized.png", oversized_img, "image/png")},
        )
        self.assertEqual(r_big_img.status_code, 413)

        # File menyamar PDF tanpa magic bytes %PDF- ditolak 400
        fake_pdf = b"<html><script>alert(1)</script></html>"
        r_fake = client.post(
            "/api/dokumen/unggah-berdasarkan-nama",
            headers=self.staff_hdr,
            files={"file": ("9510004D_Budi_Santoso_Fake.pdf", fake_pdf, "application/pdf")},
        )
        self.assertEqual(r_fake.status_code, 400)

    def test_09_atomic_rate_limit_state_backend(self):
        sb = get_state_backend()
        key = "rl:wave9:atomic_test"
        results = []

        def _hit(_i):
            allowed, count, _ = sb.check_and_increment_rate_limit(key, limit=4, window_seconds=60)
            return allowed, count

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(_hit, range(8)))

        allowed_count = sum(1 for ok, _ in results if ok)
        self.assertEqual(allowed_count, 4, f"Rate limit atomik meloloskan {allowed_count} dari limit 4: {results}")

    def test_10_alembic_0004_upgrade_downgrade_upgrade_fresh_db(self):
        with tempfile.TemporaryDirectory(prefix="pln_w9_alembic_") as td:
            db_path = os.path.join(td, "fresh.sqlite")
            eng = create_engine(f"sqlite:///{db_path}")
            cfg = Config()
            cfg.set_main_option("script_location", os.path.join(ROOT_DIR, "migrations"))
            with eng.connect() as conn:
                cfg.attributes["connection"] = conn
                command.upgrade(cfg, "head")
                conn.commit()
                rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
                self.assertEqual(rev, "0013_pegawai_merged_lineage")
                tables = set(inspect(conn).get_table_names())
                self.assertIn("email_log_reservasi", tables)
                self.assertIn("sys_security_state", tables)
                self.assertIn("sys_rate_limit", tables)
                self.assertIn("lampiran_kegiatan", tables)
                self.assertIn("tdc_training_catalog", tables)
                self.assertIn("master_kode_ellipse", tables)
                self.assertIn("profile_change_requests", tables)
                self.assertIn("merged_into_pegawai_id", {c["name"] for c in inspect(conn).get_columns("pegawai")})

                command.downgrade(cfg, "-1")
                conn.commit()
                rev_down = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
                self.assertEqual(rev_down, "0012_profile_change_requests")

                command.upgrade(cfg, "head")
                conn.commit()
                rev_up = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
                self.assertEqual(rev_up, "0013_pegawai_merged_lineage")
            eng.dispose()

    def test_11_soft_delete_kepatuhan_dan_pagination_server(self):
        # Buat sertifikat baru lalu hapus -> harus soft-delete (deleted_at terisi, row tetap ada)
        r_new = client.post(
            "/api/sertifikasi",
            headers=self.staff_hdr,
            json={
                "id_pegawai": 4,
                "id_jenis_sertifikasi": 1,
                "nomor_sertifikat": "W9-SOFTDEL-01",
                "judul_sertifikasi": "Sertifikasi Uji Soft Delete Wave 9",
                "tahun_sertifikasi": 2025,
                "tgl_terbit": "2025-07-01",
            },
        )
        self.assertEqual(r_new.status_code, 200, r_new.text)
        sid = r_new.json()["data"]["id_sertifikasi"]

        # Staff tidak boleh menghapus sertifikasi (403); Admin boleh (soft-delete)
        self.assertEqual(client.delete(f"/api/sertifikasi/{sid}", headers=self.staff_hdr).status_code, 403)
        r_del = client.delete(f"/api/sertifikasi/{sid}", headers=self.admin_hdr)
        self.assertEqual(r_del.status_code, 200, r_del.text)

        # Tidak muncul di daftar aktif
        r_find = client.get("/api/sertifikasi?q=W9-SOFTDEL-01", headers=self.staff_hdr).json()
        self.assertEqual(r_find["data"], [])

        # Tetap tersimpan di DB dengan deleted_at != None
        db = SessionLocal()
        try:
            row = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == sid).first()
            self.assertIsNotNone(row)
            self.assertIsNotNone(row.deleted_at)
        finally:
            db.close()

        # Pagination server-side clamp limit > 200
        r_pg = client.get("/api/sertifikasi?page=1&limit=999", headers=self.staff_hdr)
        self.assertEqual(r_pg.status_code, 200)
        body = r_pg.json()
        self.assertIsInstance(body["data"], list)
        self.assertLessEqual(body["limit"], 200)
        self.assertIn("total", body)
        self.assertIn("has_more", body)

    def test_12_probes_503_request_id_subpath_and_api_v1(self):
        r_live = client.get("/livez")
        self.assertEqual(r_live.status_code, 200)
        self.assertTrue(r_live.headers.get("x-request-id"))

        r_ready = client.get("/readyz")
        self.assertEqual(r_ready.status_code, 200)

        with mock.patch("main.test_db_connection", return_value={"connected": False}):
            self.assertEqual(client.get("/readyz").status_code, 503)
            self.assertEqual(client.get("/api/health").status_code, 503)

        # Alias /api/v1/
        r_v1 = client.get("/api/v1/health")
        self.assertEqual(r_v1.status_code, 200)
        self.assertEqual(r_v1.json()["status"], "ok")

        # Pastikan rendered HTML `/` tidak merusak referensi JS `window.__BASE_PATH__`
        r_root = client.get("/")
        self.assertEqual(r_root.status_code, 200)
        self.assertIn("window.__BASE_PATH__", r_root.text)
        self.assertNotIn("window. =", r_root.text)

        # Subpath APP_ROOT_PATH=/tdc
        with mock.patch.dict(os.environ, {"APP_ROOT_PATH": "/tdc"}):
            main._INDEX_CACHE.clear()
            try:
                self.assertEqual(client.get("/tdc/api/health").status_code, 200)
                self.assertEqual(client.get("/tdc/api/v1/health").status_code, 200)
                r_mon = client.get("/tdc/monitoring")
                self.assertEqual(r_mon.status_code, 200)
                self.assertIn('<meta name="tdc-base-path" content="/tdc">', r_mon.text)
                r_home_tdc = client.get("/tdc/")
                self.assertEqual(r_home_tdc.status_code, 200)
                self.assertIn('<meta name="tdc-base-path" content="/tdc">', r_home_tdc.text)
                self.assertIn("window.__BASE_PATH__", r_home_tdc.text)
            finally:
                main._INDEX_CACHE.clear()


if __name__ == "__main__":
    unittest.main(verbosity=2)
