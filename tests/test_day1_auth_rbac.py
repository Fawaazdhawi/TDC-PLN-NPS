# ============================================================================
# KATEGORI        : TESTING - AUTENTIKASI & RBAC 4 AKTOR (DAY 1)
# FUNGSI          : Memverifikasi AuthController, validasi loop-back form kosong,
#                   pesan anti-enumerasi NID, dan guard RBAC 4 aktor Monitoring.
# CARI            : [CARI: test login, RBAC 4 aktor, anti enumerasi NID, loop-back validation, Day 1]
# TITIK UBAH UTAMA: _clear_login_attempts, TestDay1AuthRbac, run_day1_tests
# ============================================================================

"""
Automated Test Suite — Day 1 (Dafa): AuthController, Loop-Back Validation, & RBAC 4 Aktor
Menguji kesesuaian kode dengan Diagram Swimlane MVC 1 (diagram_aset/mvc_1_auth_login.png)
Discoverable oleh `pytest` dan kompatibel dengan eksekusi langsung (`python tests/test_day1_auth_rbac.py`).
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main: isolasi DB & SMTP dari produksi

from fastapi.testclient import TestClient  # noqa: E402
from config.database import SessionLocal  # noqa: E402
from main import app  # noqa: E402

client = TestClient(app)


def _clear_login_attempts(*nids: str) -> None:
    db = SessionLocal()
    try:
        from models import LoginAttempt
        db.query(LoginAttempt).filter(LoginAttempt.nid.in_(list(nids))).delete(synchronize_session=False)
        db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()


# Suite pengujian autentikasi login, anti-enumerasi NID, dan hak akses 4 aktor
class TestDay1AuthRbac(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        # Pastikan startup/migrasi DB selesai sebelum query helper apapun
        client.get("/api/health")

    def setUp(self):
        _clear_login_attempts("8810001A", "9210002B", "8510003C", "9510004D", "9999999X")

    def tearDown(self):
        _clear_login_attempts("8810001A", "9999999X")

    def test_01_validasi_form_kosong_loop_back(self):
        r1 = client.post("/api/auth/login", json={"username_nid": "", "password": ""})
        self.assertEqual(r1.status_code, 400)
        self.assertEqual(r1.json()["detail"]["mvc_trace"]["loop_back_view"], "LoginView")

    def test_02_nid_tidak_terdaftar_dan_password_salah_anti_enumerasi(self):
        r2 = client.post("/api/auth/login", json={"username_nid": "9999999X", "password": "pln12345"})
        self.assertEqual(r2.status_code, 401)
        self.assertEqual(r2.json()["detail"]["error_code"], "INVALID_CREDENTIALS")
        self.assertEqual(r2.json()["detail"]["mvc_trace"]["loop_back_view"], "LoginView")

        r3 = client.post("/api/auth/login", json={"username_nid": "8810001A", "password": "salahpassword"})
        self.assertEqual(r3.status_code, 401)
        self.assertEqual(r3.json()["detail"]["error_code"], "INVALID_CREDENTIALS")
        self.assertEqual(r3.json()["detail"]["error_code"], r2.json()["detail"]["error_code"])
        self.assertEqual(r3.json()["detail"]["message"], r2.json()["detail"]["message"])
        self.assertEqual(r3.json()["detail"]["mvc_trace"]["loop_back_view"], "LoginView")

    def test_03_login_4_aktor_dan_guard_kode_jabatan(self):
        expected_actors = [
            ("8810001A", "admin", "AdminDashboardView", True, False),
            ("9210002B", "staff", "StaffDashboardView", False, False),
            ("8510003C", "manajemen", "ManajemenDashboardView", False, True),
            ("9510004D", "viewer", "ViewerProfileView", False, False),
        ]
        tokens = {}

        for nid, expected_role, expected_view, can_jabatan, hide_table in expected_actors:
            res = client.post("/api/auth/login", json={"username_nid": nid, "password": "pln12345"})
            self.assertEqual(res.status_code, 200, f"Gagal login untuk {nid}: {res.text}")
            data = res.json()
            self.assertEqual(data["user"]["role"], expected_role)
            self.assertEqual(data["routing"]["target_view"], expected_view)
            self.assertEqual(data["routing"]["permissions"]["can_manage_kode_jabatan"], can_jabatan)
            self.assertEqual(data["routing"]["hide_detail_table_by_default"], hide_table)
            tokens[expected_role] = data["access_token"]

        # Guard eksklusif Admin: Kelola Kode Jabatan
        res_admin = client.post(
            "/api/auth/verify-jabatan-access",
            headers={"Authorization": f"Bearer {tokens['admin']}"},
        )
        self.assertEqual(res_admin.status_code, 200)

        for forbidden_role in ("staff", "manajemen", "viewer"):
            res_forbid = client.post(
                "/api/auth/verify-jabatan-access",
                headers={"Authorization": f"Bearer {tokens[forbidden_role]}"},
            )
            self.assertEqual(res_forbid.status_code, 403)

    def test_04_registered_accounts_autocomplete(self):
        res_accounts = client.get("/api/auth/registered-accounts")
        self.assertEqual(res_accounts.status_code, 200)
        data_accounts = res_accounts.json()
        self.assertEqual(data_accounts["status"], "success")
        self.assertIsInstance(data_accounts["accounts"], list)
        self.assertGreaterEqual(len(data_accounts["accounts"]), 4)
        first_acc = data_accounts["accounts"][0]
        self.assertIn("nid", first_acc)
        self.assertIn("nama", first_acc)
        self.assertIn("role", first_acc)
        self.assertNotIn("password_hash", first_acc)


def run_day1_tests():
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TestDay1AuthRbac)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        sys.exit(1)


if __name__ == "__main__":
    run_day1_tests()
