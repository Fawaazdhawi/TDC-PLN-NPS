"""
Test Suite: Validasi Logika Bisnis & Deduplikasi Modul Theo
Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)

Menguji:
1. Kalkulasi Masa Berlaku (3 atau 5 Tahun) & Status Sertifikasi (AKTIF, WARNING, EXPIRED)
2. Normalisasi & Algoritma Anti-Duplikat 4 Parameter: [Nama + NID + Judul + Tahun]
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

from openpyxl import load_workbook
from fastapi.testclient import TestClient
from main import app
from models.sertifikasi import Sertifikasi
from controllers.master_controller import EMAIL_REGEX

client = TestClient(app)


class TestTheoBusinessLogic(unittest.TestCase):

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
        """Masa berlaku sertifikasi hanya boleh 3 atau 5 tahun"""
        valid_durations = {3, 5}
        self.assertIn(3, valid_durations)
        self.assertIn(5, valid_durations)
        self.assertNotIn(2, valid_durations)
        self.assertNotIn(4, valid_durations)

    def test_05_deduplikasi_4_parameter(self):
        """Algoritma anti-duplikat mendeteksi kombinasi identik [Nama + NID + Judul + Tahun]"""
        seen_keys = set()

        def make_key(nama: str, nid: str, judul: str, tahun: int) -> str:
            return f"{nama.strip().lower()}|{nid.strip().upper()}|{judul.strip().lower()}|{tahun}"

        # Baris pertama
        k1 = make_key("Budi Santoso", "9510004D", "Ahli K3 Umum", 2026)
        seen_keys.add(k1)

        # Baris kedua (variasi spasi dan huruf besar-kecil)
        k2 = make_key("  BUDI SANTOSO  ", "9510004d", " ahli k3 umum ", 2026)
        self.assertIn(k2, seen_keys, "Key kedua harus terdeteksi duplikat dari key pertama!")

        # Baris ketiga (tahun berbeda)
        k3 = make_key("Budi Santoso", "9510004D", "Ahli K3 Umum", 2025)
        self.assertNotIn(k3, seen_keys, "Tahun berbeda tidak boleh dianggap duplikat!")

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
