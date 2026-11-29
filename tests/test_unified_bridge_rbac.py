# ============================================================================
# KATEGORI        : TESTING - DUAL-ROLE SSO, AUTOFILL & BRIDGE PELATIHAN-TDC
# FUNGSI          : Menguji parser rentang tanggal Indonesia/ISO, matriks RBAC dual-role
#                   SSO lintas portal, autofill pegawai, dan deteksi bentrok ruang bridge.
# CARI            : [CARI: test dual-role SSO, autofill pegawai, bridge pelatihan TDC, parser tanggal Indonesia]
# TITIK UBAH UTAMA: _login_tdc, TestUnifiedBridgeRbac
# ============================================================================

"""
Test Suite Terpadu: Dual-Role SSO, RBAC Lintas Portal, Autofill Pegawai,
Bridge Jadwal Pelatihan <-> Ruangan TDC, dan Parser Tanggal Indonesia.
Berjalan di database SQLite sementara yang terisolasi via tests/_isolated_env.py.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

from fastapi.testclient import TestClient  # noqa: E402
from main import app  # noqa: E402
from services.reservasi.bridge_service import parse_jadwal_date_range  # noqa: E402

client = TestClient(app)


def _login_tdc(nid: str, pw: str = "pln12345"):
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200 and r.json().get("access_token"), r.text
    return r.json()


# Suite pengujian SSO lintas portal, autofill pegawai, dan bridge jadwal ke ruang TDC
class TestUnifiedBridgeRbac(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        adm = _login_tdc("8810001A", "pln12345")
        cls.admin_hdr = {"Authorization": f"Bearer {adm['access_token']}"}

        # Pastikan minimal 1 ruangan TDC tersedia di DB test terisolasi
        rooms_res = client.get("/api/room")
        rooms = (rooms_res.json() or {}).get("data") or []
        if not rooms:
            cr = client.post(
                "/api/room/save",
                headers=cls.admin_hdr,
                json={
                    "room_nama": "Ruang Simulator Unified Test",
                    "room_lokasi": "Lantai 1",
                    "room_kapasitas": 24,
                },
            )
            assert cr.status_code in (200, 201), cr.text
            rooms = (client.get("/api/room").json() or {}).get("data") or []
        cls.room_id = int(rooms[0]["room_id"])

        # Seed akun Staff TDC (Monitoring Viewer, TDC Staff)
        r_staff = client.post(
            "/api/user/save",
            headers=cls.admin_hdr,
            json={
                "nid": "7722001X",
                "username": "7722001X",
                "fullname": "Bintang Operator TDC",
                "email": "bintang.tdc@plnnusantarapower.co.id",
                "unit_kerja": "Divisi TDC",
                "monitoring_role": "viewer",
                "reservasi_role": "staff",
                "can_approve_reservasi": 1,
                "can_manage_master": 0,
                "password": "TestPassword123!",
                "is_active": 1,
            },
        )
        assert r_staff.status_code in (200, 201), r_staff.text

        # Seed akun Manajemen (Read-Only kedua portal)
        r_mgmt = client.post(
            "/api/user/save",
            headers=cls.admin_hdr,
            json={
                "nid": "7722002Y",
                "username": "7722002Y",
                "fullname": "Citra Eksekutif TDC",
                "email": "citra.exec@plnnusantarapower.co.id",
                "unit_kerja": "Manajemen TDC",
                "monitoring_role": "manajemen",
                "reservasi_role": "manajemen",
                "can_approve_reservasi": 0,
                "can_manage_master": 0,
                "password": "TestPassword123!",
                "is_active": 1,
            },
        )
        assert r_mgmt.status_code in (200, 201), r_mgmt.text

        cls.staff_hdr = {"Authorization": f"Bearer {_login_tdc('7722001X', 'TestPassword123!')['access_token']}"}
        cls.mgmt_hdr = {"Authorization": f"Bearer {_login_tdc('7722002Y', 'TestPassword123!')['access_token']}"}

    def test_01_date_range_parser_indonesian_and_iso(self):
        self.assertEqual(parse_jadwal_date_range("2031-12-05"), ("2031-12-05", "2031-12-05"))
        self.assertEqual(parse_jadwal_date_range("2 – 6 November 2026"), ("2026-11-02", "2026-11-06"))
        self.assertEqual(parse_jadwal_date_range("07 November 2026"), ("2026-11-07", "2026-11-07"))
        self.assertEqual(parse_jadwal_date_range("30 Nov - 02 Des 2026"), ("2026-11-30", "2026-12-02"))

    def test_02_dual_role_sso_login_and_rbac_matrix(self):
        # /auth/login memakai label TDC
        tdc_login = client.post("/auth/login", json={"username": "7722001X", "password": "TestPassword123!"})
        self.assertEqual(tdc_login.status_code, 200)
        self.assertIn("Staff Operator TDC", tdc_login.json()["message"])

        # /api/auth/login memakai token yang sama untuk /api/auth/me
        mon_login = client.post("/api/auth/login", json={"username_nid": "7722001X", "password": "TestPassword123!"})
        self.assertEqual(mon_login.status_code, 200)
        me = client.get("/api/auth/me", headers=self.staff_hdr)
        self.assertEqual(me.status_code, 200)
        user_obj = me.json()["user"]
        self.assertEqual(user_obj["monitoring_role"], "viewer")
        self.assertEqual(user_obj["reservasi_role"], "staff")
        self.assertTrue(user_obj["can_approve_reservasi"])
        self.assertFalse(user_obj["can_manage_master"])

        # Staff TDC boleh lihat dashboard & master agenda, ditolak ke admin master & jabatan admin
        self.assertEqual(client.get("/api/dashboard", headers=self.staff_hdr).status_code, 200)
        self.assertEqual(client.get("/api/user", headers=self.staff_hdr).status_code, 403)
        self.assertEqual(client.post("/api/auth/verify-jabatan-access", headers=self.staff_hdr).status_code, 403)

        # Manajemen boleh pantau bridge, namun dilarang menulis sync
        self.assertEqual(client.get("/api/reservasi/jadwal-bridge", headers=self.mgmt_hdr).status_code, 200)
        deny_sync = client.post(
            "/api/reservasi/jadwal-bridge/sync",
            headers=self.mgmt_hdr,
            json={"id_jadwal": 1, "room_id": self.room_id},
        )
        self.assertEqual(deny_sync.status_code, 403)

    def test_03_autofill_bridge_sync_and_conflict(self):
        af = client.get("/api/reservasi/autofill", headers=self.staff_hdr)
        self.assertEqual(af.status_code, 200)
        self.assertEqual(af.json()["data"]["nid"], "7722001X")
        self.assertEqual(af.json()["data"]["nama_lengkap"], "Bintang Operator TDC")

        # Buat Jadwal Pelatihan Mingguan di modul Monitoring
        cj = client.post(
            "/api/pelatihan/jadwal-mingguan",
            headers=self.admin_hdr,
            json={
                "judul_pelatihan": "Simulator PLTU Terpadu",
                "tanggal_pelaksanaan": "10 – 12 Mei 2032",
                "lokasi_metode": "Offline · TDC Surabaya",
                "pic_tdc": "Mas Risanto",
                "estimasi_peserta": 20,
                "status_pelaksanaan": "Terjadwal",
            },
        )
        self.assertIn(cj.status_code, (200, 201), cj.text)
        jid = cj.json()["data"]["id_jadwal"]

        # Sinkronkan jadwal pelatihan ke ruangan TDC sebagai Staff TDC
        sync1 = client.post(
            "/api/reservasi/jadwal-bridge/sync",
            headers=self.staff_hdr,
            json={"id_jadwal": jid, "room_id": self.room_id, "waktu": "09:00", "waktu_selesai": "15:00"},
        )
        self.assertEqual(sync1.status_code, 200, sync1.text)
        sync_data = sync1.json()["data"]
        self.assertEqual(sync_data["tgl_agenda"], "2032-05-10")
        self.assertEqual(sync_data["tgl_selesai"], "2032-05-12")
        self.assertTrue(sync_data["agenda_kode"].startswith("TRN-"))

        # Cek bentrok ketika booking lain mencoba jam yang bertabrakan di ruangan & tanggal sama
        chk = client.get(
            f"/api/agenda/check-availability?room_id={self.room_id}&tgl_agenda=2032-05-11&waktu=10:00&waktu_selesai=12:00"
        )
        self.assertEqual(chk.status_code, 200)
        self.assertFalse(chk.json()["available"])

        # Settings publik aman tanpa membocorkan SMTP password
        ps = client.get("/api/setting")
        self.assertEqual(ps.status_code, 200)
        self.assertNotIn("smtp_password", ps.json().get("data") or {})


if __name__ == "__main__":
    unittest.main()
