import unittest
from fastapi.testclient import TestClient

import tests._isolated_env  # noqa: F401, E402

from main import app  # noqa: E402
from config.database import ensure_tables_and_seed  # noqa: E402


class TestAccountRequests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ensure_tables_and_seed()
        cls.client = TestClient(app)

    def _login(self, nid: str, password: str):
        r = self.client.post("/api/auth/login", json={"nid": nid, "password": password})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["access_token"]

    def test_request_approve_and_reject_flow(self):
        # 1. User mengajukan permintaan akun (berhasil tanpa login)
        r = self.client.post(
            "/auth/request-account",
            json={
                "nid": "9988001A",
                "fullname": "Budi Pengaju",
                "email": "budi.pengaju@pln-npservices.com",
                "unit_kerja": "Unit Pembangkitan Paiton",
                "password": "StrongPass2026!",
            },
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["status"], r.text)

        # 2. Belum bisa login sebelum di-approve Admin
        r_login_before = self.client.post(
            "/api/auth/login",
            json={"nid": "9988001A", "password": "StrongPass2026!"},
        )
        self.assertEqual(r_login_before.status_code, 401)

        # 3. Staff non-admin ditolak (403) melihat antrean permintaan
        staff_tok = self._login("9210002B", "pln12345")
        r_staff = self.client.get(
            "/api/users/requests",
            headers={"Authorization": f"Bearer {staff_tok}"},
        )
        self.assertEqual(r_staff.status_code, 403)

        # 4. Admin melihat daftar pending & menyetujui dengan role staff
        admin_tok = self._login("8810001A", "pln12345")
        r_list = self.client.get(
            "/api/users/requests?status_filter=pending",
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
        self.assertEqual(r_list.status_code, 200, r_list.text)
        items = r_list.json()["data"]
        target = next((x for x in items if x["nid"] == "9988001A"), None)
        self.assertIsNotNone(target)

        r_app = self.client.post(
            f"/api/users/requests/{target['id']}/approve",
            json={"role": "staff"},
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
        self.assertEqual(r_app.status_code, 200, r_app.text)
        self.assertEqual(r_app.json()["data"]["role"], "staff")

        # 5. Setelah disetujui Admin, akun langsung bisa login
        r_login_after = self.client.post(
            "/api/auth/login",
            json={"nid": "9988001A", "password": "StrongPass2026!"},
        )
        self.assertEqual(r_login_after.status_code, 200, r_login_after.text)

        # 6. Pengajuan kedua -> ditolak oleh Admin
        r2 = self.client.post(
            "/auth/request-account",
            json={
                "nid": "9988002B",
                "fullname": "Citra Ditolak",
                "email": "citra.ditolak@pln-npservices.com",
                "password": "StrongPass2026!",
            },
        )
        self.assertEqual(r2.status_code, 200)
        r_list2 = self.client.get(
            "/api/users/requests?status_filter=pending",
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
        target2 = next((x for x in r_list2.json()["data"] if x["nid"] == "9988002B"), None)
        self.assertIsNotNone(target2)
        r_rej = self.client.post(
            f"/api/users/requests/{target2['id']}/reject",
            json={"catatan": "Data tidak sesuai"},
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
        self.assertEqual(r_rej.status_code, 200, r_rej.text)


if __name__ == "__main__":
    unittest.main()
