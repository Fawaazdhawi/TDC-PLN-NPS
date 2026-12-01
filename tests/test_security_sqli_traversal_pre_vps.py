# ============================================================================
# KATEGORI        : TESTING - KEAMANAN PRA-VPS (SQLI & PATH TRAVERSAL)
# FUNGSI          : Menguji ketahanan endpoint pencarian/filter, autentikasi,
#                   penyajian media/backup, dan LocalFilesystemStorageAdapter
#                   terhadap payload SQL Injection, Path Traversal, & null-byte.
# CARI            : [CARI: test sqli path traversal, fuzzing SQLi, traversal media backup, LocalFilesystemStorageAdapter]
# TITIK UBAH UTAMA: TestSecuritySqliAndPathTraversalPreVps
# ============================================================================

"""
Suite Uji Hermetic Pra-VPS (Stage #39): Fuzzing SQL Injection & Path Traversal.
Berjalan terisolasi penuh melalui `tests._isolated_env` tanpa menyentuh database produksi.
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from config.database import SessionLocal  # noqa: E402
from main import app  # noqa: E402
from models import LoginAttempt, Pegawai, Sertifikasi, User  # noqa: E402
from services.state_backend import get_state_backend  # noqa: E402
from services.storage_backend import LocalFilesystemStorageAdapter  # noqa: E402

client = TestClient(app)

SQLI_PAYLOADS = (
    "' OR 1=1 --",
    "' UNION SELECT 1,2,3 --",
    "'; DROP TABLE pegawai; --",
    '" OR ""="',
    "%27%20OR%201%3D1--",
)

TRAVERSAL_SEGMENTS = (
    "../../etc/passwd",
    "..%2F..%2Fetc%2Fpasswd",
    "..\\..\\windows\\win.ini",
    "subdir/../../.env",
    "../../etc/passwd%00.jpg",
    "foo%00bar.png",
)


def _login_admin() -> dict:
    r = client.post("/api/auth/login", json={"username_nid": "8810001A", "password": "pln12345"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _clean_sqli_login_attempts() -> None:
    db = SessionLocal()
    try:
        db.query(LoginAttempt).filter(LoginAttempt.sukses == 0).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


# Suite hermetic fuzzing SQLi pada pencarian/login serta Path Traversal media/backup/storage
class TestSecuritySqliAndPathTraversalPreVps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        get_state_backend().delete_prefix("rl:")
        _clean_sqli_login_attempts()
        cls.admin_hdr = _login_admin()
        with SessionLocal() as db:
            cls.baseline_pegawai = db.query(Pegawai).count()
            cls.baseline_sertifikasi = db.query(Sertifikasi).count()
            cls.baseline_users = db.query(User).count()

    @classmethod
    def tearDownClass(cls):
        _clean_sqli_login_attempts()
        get_state_backend().delete_prefix("rl:")

    def test_01_sqli_fuzzing_search_and_login_endpoints(self):
        self.assertGreater(self.baseline_pegawai, 0)
        self.assertGreater(self.baseline_users, 0)

        for payload in SQLI_PAYLOADS:
            # 1. GET /api/pegawai (search & q & unit_kerja)
            for param in ("search", "q", "unit_kerja"):
                r_peg = client.get("/api/pegawai", params={param: payload}, headers=self.admin_hdr)
                self.assertEqual(r_peg.status_code, 200, f"/api/pegawai?{param}={payload} -> {r_peg.text}")
                self.assertEqual(r_peg.json()["total"], 0, f"SQLi {param} tidak boleh membocorkan baris: {payload}")
                self.assertEqual(r_peg.json()["data"], [])

            # 2. GET /api/sertifikasi (q & nid & kode_sertifikasi & resource_code & unit_kerja)
            for param in ("q", "nid", "kode_sertifikasi", "resource_code", "unit_kerja"):
                r_sert = client.get("/api/sertifikasi", params={param: payload}, headers=self.admin_hdr)
                self.assertEqual(r_sert.status_code, 200, f"/api/sertifikasi?{param}={payload} -> {r_sert.text}")
                self.assertEqual(r_sert.json()["total"], 0, f"SQLi {param} membocorkan baris: {payload}")

            # 3. GET /api/audit-log (q & nid & aksi)
            for param in ("q", "nid", "aksi"):
                r_aud = client.get("/api/audit-log", params={param: payload}, headers=self.admin_hdr)
                self.assertEqual(r_aud.status_code, 200, f"/api/audit-log?{param}={payload} -> {r_aud.text}")
                self.assertEqual(r_aud.json()["total"], 0)

            # 4. GET /api/agenda/track (query — baik anonim maupun terautentikasi)
            r_trk_anon = client.get("/api/agenda/track", params={"query": payload})
            self.assertEqual(r_trk_anon.status_code, 200, r_trk_anon.text)
            self.assertEqual(r_trk_anon.json()["data"], [])
            r_trk_adm = client.get("/api/agenda/track", params={"query": payload}, headers=self.admin_hdr)
            self.assertEqual(r_trk_adm.status_code, 200, r_trk_adm.text)
            self.assertEqual(r_trk_adm.json()["data"], [])

            # 5. GET /api/ftp-catalog/search (q & nid & category)
            for param in ("q", "nid", "category"):
                r_ftp = client.get("/api/ftp-catalog/search", params={param: payload}, headers=self.admin_hdr)
                self.assertEqual(r_ftp.status_code, 200, f"/api/ftp-catalog/search?{param}={payload} -> {r_ftp.text}")
                self.assertEqual(r_ftp.json()["total_matched"], 0)

            # 6. POST /api/auth/login (username_nid & nid) -> wajib 401 INVALID_CREDENTIALS, zero bypass
            for field in ("username_nid", "nid"):
                r_login = client.post("/api/auth/login", json={field: payload, "password": "wrong-or-any-password"})
                self.assertEqual(r_login.status_code, 401, f"Login SQLi {field}={payload} -> {r_login.text}")
                self.assertNotIn("access_token", r_login.text)
                self.assertEqual(r_login.json()["detail"]["error_code"], "INVALID_CREDENTIALS")

        # Pastikan seluruh tabel inti tetap utuh setelah payload DROP TABLE
        with SessionLocal() as db:
            peg_after = db.execute(text("SELECT COUNT(*) FROM pegawai")).scalar()
            sert_after = db.execute(text("SELECT COUNT(*) FROM sertifikasi")).scalar()
            usr_after = db.execute(text("SELECT COUNT(*) FROM users")).scalar()
            self.assertEqual(peg_after, self.baseline_pegawai)
            self.assertEqual(sert_after, self.baseline_sertifikasi)
            self.assertEqual(usr_after, self.baseline_users)

    def test_02_path_traversal_media_and_backup_endpoints(self):
        # 1. Endpoint media publik (/images/carousels/{filename} & /images/rooms/{filename})
        for base_ep in ("/images/carousels", "/images/rooms"):
            for seg in TRAVERSAL_SEGMENTS:
                url = f"{base_ep}/{seg}"
                res = client.get(url)
                self.assertIn(res.status_code, (400, 404), f"{url} -> {res.status_code}: {res.text}")
                self.assertNotIn("root:x:0:0", res.text)
                self.assertNotIn("JWT_SECRET_KEY", res.text)
                self.assertNotIn("[extensions]", res.text.lower())

        # 2. Endpoint download backup Monitoring & Reservasi (authenticated admin)
        backup_payloads = (
            "../../etc/passwd",
            "..%2F..%2Fetc%2Fpasswd",
            "..%5C..%5Cwindows%5Cwin.ini",
            "subdir/../../.env",
            "monitoring_backup_..%5C..%5C.env.json.gz",
            "monitoring_backup_test.json.gz%00.txt",
            "test.json%00.txt",
        )
        for seg in backup_payloads:
            for ep in (f"/api/admin/backups/download/{seg}", f"/api/backup/download/{seg}"):
                res = client.get(ep, headers=self.admin_hdr)
                self.assertIn(res.status_code, (400, 404, 405), f"{ep} -> {res.status_code}: {res.text}")
                self.assertNotIn("root:x:0:0", res.text)
                self.assertNotIn("JWT_SECRET_KEY", res.text)

    def test_03_local_filesystem_storage_adapter_traversal_and_null_byte(self):
        with tempfile.TemporaryDirectory(prefix="pln_sec_storage_outer_") as outer_dir:
            base_dir = os.path.join(outer_dir, "docs_root")
            sibling_dir = os.path.join(outer_dir, "secret_outside")
            os.makedirs(sibling_dir, exist_ok=True)
            sentinel_path = os.path.join(sibling_dir, "sentinel.txt")
            with open(sentinel_path, "wb") as fh:
                fh.write(b"DO_NOT_READ_OR_DELETE")

            adapter = LocalFilesystemStorageAdapter(base_dir)
            base_real = os.path.realpath(base_dir)

            # put_bytes wajib tetap terkurung di dalam base_dir atau menolak traversal
            for key in (
                "../../etc/passwd",
                "..%2F..%2Fetc%2Fpasswd",
                "..\\..\\windows\\win.ini",
                "subdir/../../.env",
                "../secret_outside/pwned.txt",
            ):
                rel_key = adapter.put_bytes(key, b"safe-contained-bytes", content_type="text/plain")
                resolved = os.path.realpath(os.path.join(base_real, rel_key))
                self.assertTrue(resolved.startswith(base_real + os.sep), f"Escaped base_dir: {resolved}")
                self.assertNotIn("..", rel_key.split(os.sep))
                self.assertEqual(adapter.get_bytes(rel_key), b"safe-contained-bytes")

                # get_bytes & delete dengan key traversal mentah wajib None / no-op dan tidak menyentuh luar base_dir
                self.assertIsNone(adapter.get_bytes(key))
                adapter.delete(key)

            # Pastikan sentinel di luar base_dir tidak terbaca dan tidak terhapus
            self.assertIsNone(adapter.get_bytes("../secret_outside/sentinel.txt"))
            adapter.delete("../secret_outside/sentinel.txt")
            self.assertTrue(os.path.isfile(sentinel_path))
            with open(sentinel_path, "rb") as fh:
                self.assertEqual(fh.read(), b"DO_NOT_READ_OR_DELETE")

            # Null-byte wajib ditolak (ValueError) dan tidak menulis/membaca/menghapus apa pun
            for op in ("put", "get", "delete"):
                with self.assertRaises(ValueError):
                    if op == "put":
                        adapter.put_bytes("foo\x00bar.pdf", b"%PDF-1.4\n")
                    elif op == "get":
                        adapter.get_bytes("foo\x00bar.pdf")
                    else:
                        adapter.delete("foo\x00bar.pdf")


if __name__ == "__main__":
    unittest.main(verbosity=2)
