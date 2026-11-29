# ============================================================================
# KATEGORI        : TESTING - ZONA UJI RESET DATA & BASELINE RESTORE
# FUNGSI          : Menguji aktivasi mode uji reset data, kewajiban Admin + password,
#                   preservasi akun/master/audit, dan pemulihan baseline demo.
# CARI            : [CARI: test reset data uji, restore baseline, proteksi akun master, konfirmasi admin]
# TITIK UBAH UTAMA: _import_some, TestResetDataUji
# ============================================================================

"""
Test Zona Uji: Reset Data Uji (Admin)
- Nonaktif saat bukan mode uji; aktif saat EMAIL_RECIPIENT_ALLOWLIST terisi; override ALLOW_DATA_RESET
- Wajib Admin + kalimat konfirmasi + password Admin
- Menghapus data operasional, MENYIMPAN akun login, pegawai pemilik akun, master data & audit
Berjalan di database test terisolasi (tests/_isolated_env.py).
"""
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import Workbook  # noqa: E402

from main import app  # noqa: E402

client = TestClient(app)
KONF = "RESET DATA UJI"


def _login(nid, pw="pln12345"):
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _import_some(h):
    wb = Workbook()
    ws = wb.active
    ws.append(["NID", "Nama_Pegawai", "Email_Korporat", "Kode_Jabatan", "Kategori_Data", "Kode_Sertifikasi",
               "Nomor_Sertifikat", "Judul_Sertifikasi_Atau_Pelatihan", "Tahun", "Tanggal_Terbit_Atau_Mulai"])
    ws.append(["7700001A", "Pegawai Reset Satu", "reset1@example.com", "JBT-TDC-01", "SERTIFIKASI", "SKT-KIT-01",
               "No. R-1/2025", "Sertifikat Uji Reset", 2025, "2025-01-10"])
    ws.append(["7700002B", "Pegawai Reset Dua", "reset2@example.com", "", "PELATIHAN", "",
               "", "Pelatihan Uji Reset", 2025, "2025-02-10"])
    buf = io.BytesIO()
    wb.save(buf)
    r = client.post("/api/import/excel", headers=h,
                    files={"file": ("reset.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    assert r.status_code == 200, r.text
    return r.json()


# Suite pengujian reset data uji dan pemulihan baseline demo secara aman
class TestResetDataUji(unittest.TestCase):
    def setUp(self):
        os.environ.pop("ALLOW_DATA_RESET", None)
        os.environ.pop("EMAIL_RECIPIENT_ALLOWLIST", None)

    def tearDown(self):
        self.setUp()

    def test_01_nonaktif_tanpa_mode_uji_dan_hak_akses(self):
        admin = _login("8810001A")
        r = client.get("/api/admin/reset-data", headers=admin)
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["aktif"])
        r = client.post("/api/admin/reset-data", headers=admin, json={"konfirmasi": KONF, "password": "pln12345"})
        self.assertEqual(r.status_code, 403)
        os.environ["ALLOW_DATA_RESET"] = "1"
        self.assertTrue(client.get("/api/admin/reset-data", headers=admin).json()["aktif"])
        os.environ["EMAIL_RECIPIENT_ALLOWLIST"] = "a@example.com"
        os.environ["ALLOW_DATA_RESET"] = "0"
        self.assertFalse(client.get("/api/admin/reset-data", headers=admin).json()["aktif"])
        # bukan admin / tanpa token
        self.assertEqual(client.get("/api/admin/reset-data", headers=_login("9210002B")).status_code, 403)
        self.assertEqual(client.post("/api/admin/reset-data", json={"konfirmasi": KONF, "password": "x"}).status_code, 401)

    def test_02_konfirmasi_dan_password_wajib(self):
        os.environ["EMAIL_RECIPIENT_ALLOWLIST"] = "a@example.com"
        admin = _login("8810001A")
        before = client.get("/api/admin/reset-data", headers=admin).json()["dihapus"]
        r = client.post("/api/admin/reset-data", headers=admin, json={"konfirmasi": "reset", "password": "pln12345"})
        self.assertEqual(r.status_code, 400)
        r = client.post("/api/admin/reset-data", headers=admin, json={"konfirmasi": KONF, "password": "salah123"})
        self.assertEqual(r.status_code, 401)
        self.assertEqual(client.get("/api/admin/reset-data", headers=admin).json()["dihapus"], before)

    def test_03_reset_menghapus_data_uji_dan_menyimpan_akun(self):
        os.environ["EMAIL_RECIPIENT_ALLOWLIST"] = "a@example.com"
        admin = _login("8810001A")
        _import_some(admin)
        pv = client.get("/api/admin/reset-data", headers=admin).json()
        self.assertTrue(pv["aktif"])
        self.assertGreaterEqual(pv["dihapus"]["sertifikasi"], 1)
        self.assertGreaterEqual(pv["dihapus"]["pegawai_tanpa_akun"], 2)
        akun = pv["disimpan"]["akun_login"]
        r = client.post("/api/admin/reset-data", headers=admin, json={"konfirmasi": KONF.lower(), "password": "pln12345"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["dihapus"]["sertifikasi"], pv["dihapus"]["sertifikasi"])
        after = client.get("/api/admin/reset-data", headers=admin).json()
        self.assertEqual(sum(after["dihapus"].values()), 0)
        self.assertEqual(after["disimpan"]["akun_login"], akun)
        self.assertEqual(after["disimpan"]["pegawai_pemilik_akun"], akun)
        self.assertGreaterEqual(after["disimpan"]["master_sertifikasi"], 4)
        # API kosong tetapi tetap bekerja, akun lain masih bisa login
        self.assertEqual(client.get("/api/sertifikasi", headers=admin).json()["data"], [])
        self.assertEqual(client.get("/api/pelatihan", headers=admin).json()["data"], [])
        self.assertEqual(len(client.get("/api/pegawai", headers=admin).json()["data"]), akun)
        _login("9510004D")
        log = client.get("/api/audit-log?aksi=RESET_DATA", headers=admin).json()
        self.assertGreaterEqual(log["total"], 1)
        # import ulang setelah reset berjalan normal (tidak dianggap duplikat)
        res = _import_some(admin)
        self.assertEqual(res["inserted_count"], 2)

    def test_04_restore_baseline_memulihkan_data_standar(self):
        os.environ["ALLOW_DATA_RESET"] = "1"
        admin = _login("8810001A")
        # 1. Reset dulu ke nol
        r_reset = client.post("/api/admin/reset-data", headers=admin, json={"konfirmasi": KONF, "password": "pln12345"})
        self.assertEqual(r_reset.status_code, 200)

        # 2. Restore baseline snapshot
        r_restore = client.post("/api/admin/restore-baseline", headers=admin, json={"konfirmasi": KONF, "password": "pln12345"})
        self.assertEqual(r_restore.status_code, 200, r_restore.text)
        data = r_restore.json()
        self.assertEqual(data["status"], "success")
        self.assertGreaterEqual(data["dipulihkan"]["sertifikasi"], 300)
        self.assertGreaterEqual(data["dipulihkan"]["pegawai"], 300)

        # 3. Verifikasi API sertifikasi dan pegawai kini terisi kembali (pagination server-side default 50, total >= 300)
        sert_res = client.get("/api/sertifikasi", headers=admin).json()
        self.assertGreaterEqual(sert_res["total"], 300)
        self.assertEqual(len(sert_res["data"]), 50)
        self.assertTrue(sert_res["has_more"])
        peg_res = client.get("/api/pegawai", headers=admin).json()
        self.assertGreaterEqual(peg_res["total"], 300)
        self.assertEqual(len(peg_res["data"]), 50)
        self.assertTrue(peg_res["has_more"])


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=2).result
    sys.exit(0 if result.wasSuccessful() else 1)

