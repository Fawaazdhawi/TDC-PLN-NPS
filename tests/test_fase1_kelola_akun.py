# ============================================================================
# KATEGORI        : TESTING - MANAJEMEN AKUN & ROLE DB (FASE 1)
# FUNGSI          : Menguji CRUD akun pengguna khusus Admin TDC, perubahan role,
#                   reset kata sandi, nonaktif akun, dan proteksi anti-self-lock.
# CARI            : [CARI: test kelola akun, ubah role, reset password, anti self-lock admin, Fase 1]
# TITIK UBAH UTAMA: _login, TestKelolaAkun
# ============================================================================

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


# Suite pengujian manajemen akun & role tersimpan di database oleh Admin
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
        res_inactive = client.post("/api/auth/login", json={"username_nid": "7712345K", "password": new_pw})
        self.assertEqual(res_inactive.status_code, 401)
        self.assertEqual(res_inactive.json()["detail"]["error_code"], "INVALID_CREDENTIALS")

    def test_04_admin_tidak_bisa_mengunci_diri_sendiri(self):
        self.assertEqual(client.put("/api/users/8810001A", headers=self.admin, json={"role": "viewer"}).status_code, 400)
        self.assertEqual(client.put("/api/users/8810001A", headers=self.admin, json={"is_active": False}).status_code, 400)
        self.assertEqual(client.put("/api/users/8810001A", headers=self.admin, json={"role": "superuser"}).status_code, 400)

    def test_05_custom_password_reset_dan_create(self):
        # Buat pegawai baru
        r = client.post("/api/pegawai", headers=self.staff, json={
            "nid": "7799999P", "nama_lengkap": "Pegawai Custom Pass", "id_jabatan": 1,
            "email_korporat": "custom.pass@plnnusantarapower.co.id", "unit_kerja": "TDC"})
        self.assertEqual(r.status_code, 201)

        # Password kustom lemah ('123456') wajib ditolak kebijakan kata sandi seragam
        c_weak = client.post("/api/users", headers=self.admin, json={
            "nid": "7799999P", "role": "viewer", "password": "123456"
        })
        self.assertEqual(c_weak.status_code, 400)

        # Buat akun dengan password kustom kuat 'PlnCustom#2026'
        c = client.post("/api/users", headers=self.admin, json={
            "nid": "7799999P", "role": "viewer", "password": "PlnCustom#2026"
        })
        self.assertEqual(c.status_code, 201)
        self.assertEqual(c.json()["password_sementara"], "PlnCustom#2026")
        self.assertTrue(c.json()["is_custom"])

        # Login dengan password kustom
        login_res = client.post("/api/auth/login", json={"username_nid": "7799999P", "password": "PlnCustom#2026"})
        self.assertEqual(login_res.status_code, 200)

        # Admin reset password dengan password kustom baru 'plncustom99'
        rst = client.post("/api/users/7799999P/reset-password", headers=self.admin, json={"password": "plncustom99"})
        self.assertEqual(rst.status_code, 200)
        self.assertEqual(rst.json()["password_sementara"], "plncustom99")
        self.assertTrue(rst.json()["is_custom"])

        # Login dengan password baru berhasil
        login_new = client.post("/api/auth/login", json={"username_nid": "7799999P", "password": "plncustom99"})
        self.assertEqual(login_new.status_code, 200)

        # Password lama sudah tidak bisa dipakai
        login_old = client.post("/api/auth/login", json={"username_nid": "7799999P", "password": "PlnCustom#2026"})
        self.assertEqual(login_old.status_code, 401)

        # Verifikasi last_login berakhiran 'Z' (ISO UTC) agar frontend memformatnya ke WIB dengan benar
        users_resp = client.get("/api/users", headers=self.admin)
        self.assertEqual(users_resp.status_code, 200)
        u_custom = next((u for u in users_resp.json()["data"] if u["nid"] == "7799999P"), None)
        self.assertIsNotNone(u_custom)
        self.assertTrue(u_custom.get("last_login", "").endswith("Z"), f"last_login harus berakhiran 'Z': {u_custom.get('last_login')}")

    def test_06_dual_role_sso_parity_dan_soft_delete(self):
        # Tambah akun SSO dual-role baru (tanpa harus membuat pegawai terlebih dahulu)
        c = client.post("/api/users", headers=self.admin, json={
            "nid": "7788991S",
            "fullname": "Surya Dual Role",
            "email": "surya.dual@plnnusantarapower.co.id",
            "unit_kerja": "Unit Pembangkitan Paiton",
            "monitoring_role": "viewer",
            "reservasi_role": "staff",
            "catatan_skenario": "PIC Ruangan & Monitoring",
            "password": "SuryaPass#2026",
        })
        self.assertEqual(c.status_code, 201, c.text)
        created = c.json()["data"]
        self.assertEqual(created["monitoring_role"], "viewer")
        self.assertEqual(created["reservasi_role"], "staff")
        self.assertTrue(created["can_approve_reservasi"])
        self.assertFalse(created["can_manage_master"])
        self.assertEqual(created["catatan_skenario"], "PIC Ruangan & Monitoring")

        # Edit dual-role, profil, switch izin, dan password baru sekaligus
        u = client.put("/api/users/7788991S", headers=self.admin, json={
            "fullname": "Surya Dual Role Updated",
            "email": "surya.updated@plnnusantarapower.co.id",
            "unit_kerja": "Divisi TDC Pusat",
            "monitoring_role": "staff",
            "reservasi_role": "manajemen",
            "can_approve_reservasi": False,
            "can_manage_master": False,
            "catatan_skenario": "Rotasi Q2",
            "password": "SuryaNew#2026",
            "is_active": True,
        })
        self.assertEqual(u.status_code, 200, u.text)
        updated = u.json()["data"]
        self.assertEqual(updated["fullname"], "Surya Dual Role Updated")
        self.assertEqual(updated["email"], "surya.updated@plnnusantarapower.co.id")
        self.assertEqual(updated["monitoring_role"], "staff")
        self.assertEqual(updated["reservasi_role"], "manajemen")
        self.assertFalse(updated["can_approve_reservasi"])
        self.assertEqual(updated["catatan_skenario"], "Rotasi Q2")

        # Login dengan password baru berhasil
        self.assertEqual(client.post("/api/auth/login", json={"username_nid": "7788991S", "password": "SuryaNew#2026"}).status_code, 200)

        # Soft-delete via DELETE /api/users/{nid}
        d = client.delete("/api/users/7788991S", headers=self.admin)
        self.assertEqual(d.status_code, 200, d.text)
        self.assertTrue(d.json().get("soft_delete"))
        self.assertEqual(client.post("/api/auth/login", json={"username_nid": "7788991S", "password": "SuryaNew#2026"}).status_code, 401)


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=2).result
    sys.exit(0 if result.wasSuccessful() else 1)
