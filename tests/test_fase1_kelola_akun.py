"""
Test Suite Fase 1: Kelola Akun & Role tersimpan di database (khusus Admin TDC).
Berjalan di database test terisolasi (tests/_isolated_env.py).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

from fastapi.testclient import TestClient  # noqa: E402
from main import app  # noqa: E402

client = TestClient(app)


def _login(nid, pw="pln12345"):
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


class TestKelolaAkun(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin = _login("8810001A")
        cls.staff = _login("9210002B")

    def test_01_hanya_admin(self):
        self.assertEqual(client.get("/api/users").status_code, 401)
        self.assertEqual(client.get("/api/users", headers=self.staff).status_code, 403)
        r = client.get("/api/users", headers=self.admin)
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("password_hash", str(r.json()))

    def test_02_buat_akun_login_dan_ubah_role(self):
        r = client.post("/api/pegawai", headers=self.staff, json={
            "nid": "7712345K", "nama_lengkap": "Pegawai Akun Baru", "id_jabatan": 1,
            "email_korporat": "akun.baru@plnnusantarapower.co.id", "unit_kerja": "TDC"})
        self.assertEqual(r.status_code, 201, r.text)
        c = client.post("/api/users", headers=self.admin, json={"nid": "7712345K", "role": "viewer"})
        self.assertEqual(c.status_code, 201, c.text)
        pw = c.json()["password_sementara"]
        self.assertEqual(client.post("/api/users", headers=self.admin, json={"nid": "7712345K"}).status_code, 409)
        viewer = _login("7712345K", pw)
        me = client.get("/api/auth/me", headers=viewer).json()["user"]
        self.assertEqual(me["role"], "viewer")
        u = client.put("/api/users/7712345K", headers=self.admin, json={"role": "staff"})
        self.assertEqual(u.status_code, 200)
        self.assertEqual(client.post("/api/auth/login", json={"username_nid": "7712345K", "password": pw}).json()["user"]["role"], "staff")

    def test_03_reset_password_dan_nonaktif(self):
        r = client.post("/api/users/7712345K/reset-password", headers=self.admin)
        self.assertEqual(r.status_code, 200)
        new_pw = r.json()["password_sementara"]
        self.assertEqual(client.post("/api/auth/login", json={"username_nid": "7712345K", "password": new_pw}).status_code, 200)
        self.assertEqual(client.put("/api/users/7712345K", headers=self.admin, json={"is_active": False}).status_code, 200)
        self.assertEqual(client.post("/api/auth/login", json={"username_nid": "7712345K", "password": new_pw}).status_code, 403)

    def test_04_admin_tidak_bisa_mengunci_diri_sendiri(self):
        self.assertEqual(client.put("/api/users/8810001A", headers=self.admin, json={"role": "viewer"}).status_code, 400)
        self.assertEqual(client.put("/api/users/8810001A", headers=self.admin, json={"is_active": False}).status_code, 400)
        self.assertEqual(client.put("/api/users/8810001A", headers=self.admin, json={"role": "superuser"}).status_code, 400)


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=2).result
    sys.exit(0 if result.wasSuccessful() else 1)
