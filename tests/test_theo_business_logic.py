# ============================================================================
# KATEGORI        : TESTING - LOGIKA BISNIS DURASI & DEDUPLIKASI IMPORT
# FUNGSI          : Menguji kalkulasi status sertifikasi nyata, validasi durasi 0/3/5
#                   tahun master sertifikasi, deduplikasi 4 parameter, dan template 10 kolom.
# CARI            : [CARI: test logika bisnis, status sertifikasi, durasi 0 3 5 tahun, deduplikasi 4 parameter]
# TITIK UBAH UTAMA: _build_xlsx_bytes, TestTheoBusinessLogic
# ============================================================================

"""
Test Suite: Validasi Logika Bisnis & Deduplikasi Modul Theo
Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)

Menguji (memanggil fungsi layanan & endpoint produksi nyata):
1. Kalkulasi Masa Berlaku (0=Selamanya, 3, atau 5 Tahun) & Status Sertifikasi (AKTIF, WARNING, EXPIRED, ALWAYS_ACTIVE)
2. Normalisasi & Algoritma Anti-Duplikat 4 Parameter via layanan import produksi (`/api/import/excel?dry_run=true`)
3. Validasi Format Template Excel Baku (10 Kolom Header Wajib Mas Risanto)
4. Validasi Email Korporat Wajib (NOT NULL)
5. Verifikasi Endpoint Template Excel & Health Check melalui FastAPI TestClient

Author: Theo Kawalisa Pinem (Database Engineer)
"""

import io
import os
import re
import sys
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main: isolasi DB & SMTP dari produksi

from openpyxl import Workbook, load_workbook  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from main import app  # noqa: E402
from models.sertifikasi import Sertifikasi  # noqa: E402
from controllers.master_controller import EMAIL_REGEX  # noqa: E402
from services.sertifikasi_service import calculate_expiry_and_status  # noqa: E402

client = TestClient(app)


def _login_headers(nid: str, password: str = "pln12345") -> dict:
    res = client.post("/api/auth/login", json={"username_nid": nid, "password": password})
    assert res.status_code == 200, f"Login gagal untuk {nid}: {res.text}"
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _build_xlsx_bytes(rows) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append([
        "NID",
        "Nama_Pegawai",
        "Email_Korporat",
        "Kode_Jabatan",
        "Kategori_Data",
        "Kode_Sertifikasi",
        "Nomor_Sertifikat",
        "Judul_Sertifikasi_Atau_Pelatihan",
        "Tahun",
        "Tanggal_Terbit_Atau_Mulai",
    ])
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# Suite validasi kalkulasi status kadaluarsa, master durasi, dan deduplikasi import
class TestTheoBusinessLogic(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.admin_headers = _login_headers("8810001A")
        cls.staff_headers = _login_headers("9210002B")

    def test_01_hitung_status_aktif(self):
        """Sertifikat dengan sisa > 60 hari wajib berstatus 'AKTIF' (Hijau)"""
        future_date = date.today() + timedelta(days=90)
        status = Sertifikasi.hitung_status(future_date)
        self.assertEqual(status, "AKTIF", f"Status harus AKTIF, diperoleh {status}")

    def test_02_hitung_status_warning(self):
        """Sertifikat dengan sisa 45 hari (<= 60 hari) wajib berstatus 'WARNING' (Kuning)"""
        warn_date = date.today() + timedelta(days=45)
        status = Sertifikasi.hitung_status(warn_date)
        self.assertEqual(status, "WARNING", f"Status harus WARNING, diperoleh {status}")

    def test_03_hitung_status_expired(self):
        """Sertifikat yang telah melewati tanggal kadaluarsa wajib berstatus 'EXPIRED' (Merah)"""
        past_date = date.today() - timedelta(days=5)
        status = Sertifikasi.hitung_status(past_date)
        self.assertEqual(status, "EXPIRED", f"Status harus EXPIRED, diperoleh {status}")

    def test_04_validasi_durasi_master_sertifikasi(self):
        """Layanan produksi memvalidasi masa berlaku 0 (Selamanya), 3, atau 5 tahun dan menolak 1, 2, 4, -1"""
        # 1. Verifikasi kalkulasi layanan produksi calculate_expiry_and_status (0, 3, 5 tahun)
        calc_perm = calculate_expiry_and_status("2026-06-15", 0)
        self.assertIsNone(calc_perm["tgl_expired"])
        self.assertIsNone(calc_perm["sisa_hari"])
        self.assertEqual(calc_perm["status_masa_berlaku"], "ALWAYS_ACTIVE")
        self.assertEqual(calc_perm["masa_berlaku_tahun"], 0)

        calc_3 = calculate_expiry_and_status("2026-06-15", 3)
        self.assertEqual(calc_3["tgl_expired"], "2029-06-15")
        self.assertEqual(calc_3["masa_berlaku_tahun"], 3)

        calc_5 = calculate_expiry_and_status("2026-06-15", 5)
        self.assertEqual(calc_5["tgl_expired"], "2031-06-15")
        self.assertEqual(calc_5["masa_berlaku_tahun"], 5)

        # 2. Verifikasi validasi API Master Jenis Sertifikasi untuk durasi 0..5 dan nilai ilegal
        for dur in (0, 3, 5):
            kode = f"THEO-DUR-{dur}"
            res_ok = client.post(
                "/api/master-sertifikasi",
                headers=self.admin_headers,
                json={
                    "kode_sertifikasi": kode,
                    "nama_sertifikasi": f"Uji Durasi Valid {dur} Tahun",
                    "masa_berlaku_tahun": dur,
                    "deskripsi": "Uji layanan validasi durasi nyata",
                },
            )
            self.assertIn(res_ok.status_code, (200, 201, 409), res_ok.text)
            if res_ok.status_code in (200, 201):
                self.assertEqual(res_ok.json()["data"]["masa_berlaku_tahun"], dur)

        for bad_dur in (-1, 1, 2, 4, 6):
            res_bad = client.post(
                "/api/master-sertifikasi",
                headers=self.admin_headers,
                json={
                    "kode_sertifikasi": f"THEO-BAD-{abs(bad_dur)}",
                    "nama_sertifikasi": f"Uji Durasi Ilegal {bad_dur}",
                    "masa_berlaku_tahun": bad_dur,
                },
            )
            self.assertEqual(
                res_bad.status_code,
                400,
                f"Durasi ilegal {bad_dur} tahun wajib ditolak HTTP 400, dapat {res_bad.status_code}: {res_bad.text}",
            )

    def test_05_deduplikasi_4_parameter(self):
        """Layanan import produksi mendeteksi duplikat case/whitespace-insensitive [NID + Nama + Judul + Tahun]"""
        rows = [
            [
                "9510004D", "Budi Santoso", "budi.santoso@plnnusantarapower.co.id",
                "JBT-KIT-01", "SERTIFIKASI", "SKT-KIT-01",
                "THEO-DEDUP-2025-A", "Uji Dedup Layanan Nyata Theo", 2025, "2025-05-01",
            ],
            [
                "9510004d", "  BUDI SANTOSO  ", "budi.santoso@plnnusantarapower.co.id",
                "JBT-KIT-01", "SERTIFIKASI", "SKT-KIT-01",
                "THEO-DEDUP-2025-B", "  uji dedup layanan nyata theo ", 2025, "2025-05-01",
            ],
            [
                "9510004D", "Budi Santoso", "budi.santoso@plnnusantarapower.co.id",
                "JBT-KIT-01", "SERTIFIKASI", "SKT-KIT-01",
                "THEO-DEDUP-2024-C", "Uji Dedup Layanan Nyata Theo", 2024, "2024-05-01",
            ],
        ]
        files = {
            "file": (
                "theo_dedup.xlsx",
                _build_xlsx_bytes(rows),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        }
        res = client.post("/api/import/excel?dry_run=true", files=files, headers=self.staff_headers)
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertTrue(body["dry_run"])
        self.assertEqual(body["error_count"], 0, body.get("errors"))
        self.assertEqual(body["skipped_duplicates_count"], 1, f"Baris kedua wajib terdeteksi duplikat: {body}")
        self.assertEqual(body["rows"][1]["aksi"], "DUPLIKAT")
        # Baris 1 (2025) dan baris 3 (2024) memiliki tahun berbeda -> keduanya non-duplikat
        self.assertNotEqual(body["rows"][0]["aksi"], "DUPLIKAT")
        self.assertNotEqual(body["rows"][2]["aksi"], "DUPLIKAT")

    def test_06_template_excel_baku_10_kolom(self):
        """Endpoint GET /api/import/template wajib menghasilkan 10 kolom baku sesuai spesifikasi Mas Risanto"""
        response = client.get("/api/import/template")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.headers["content-type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )

        wb = load_workbook(filename=io.BytesIO(response.content))
        ws = wb.active

        expected_headers = [
            "NID",
            "Nama_Pegawai",
            "Email_Korporat",
            "Kode_Jabatan",
            "Kategori_Data",
            "Kode_Sertifikasi",
            "Nomor_Sertifikat",
            "Judul_Sertifikasi_Atau_Pelatihan",
            "Tahun",
            "Tanggal_Terbit_Atau_Mulai"
        ]

        actual_headers = [cell.value for cell in ws[1]]
        self.assertEqual(len(actual_headers), 10, f"Jumlah kolom harus 10, dapat {len(actual_headers)}")
        self.assertEqual(actual_headers, expected_headers, "Urutan header kolom tidak cocok dengan template baku")

    def test_07_validasi_email_korporat(self):
        """Email korporat wajib berformat valid untuk notifikasi email"""
        valid_email = "budi.santoso@plnnusantarapower.co.id"
        invalid_email = "budi santoso@pln"

        self.assertTrue(re.match(EMAIL_REGEX, valid_email))
        self.assertFalse(re.match(EMAIL_REGEX, invalid_email))

    def test_08_health_check_endpoint(self):
        """Endpoint health check berjalan dan memuat 4 role aktor"""
        response = client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "ok")
        self.assertIn("admin", data["actors"])
        self.assertIn("manajemen", data["actors"])


if __name__ == "__main__":
    unittest.main()
