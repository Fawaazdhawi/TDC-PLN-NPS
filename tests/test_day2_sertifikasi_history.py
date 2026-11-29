# ============================================================================
# KATEGORI        : TESTING - SERTIFIKASI, RIWAYAT ACID & PDF (DAY 2)
# FUNGSI          : Memverifikasi kalkulasi masa berlaku 3/5 tahun, auto-rename PDF
#                   standar, transaksi ACID perpanjangan riwayat, dan pelatihan non-expired.
# CARI            : [CARI: test sertifikasi 3 5 tahun, auto-rename PDF, riwayat ACID, pelatihan non-expired, Day 2]
# TITIK UBAH UTAMA: get_token, TestDay2SertifikasiHistory, run_day2_tests
# ============================================================================

"""
Automated Test Suite — Day 2 (Dafa):
- Kalkulasi Otomatis Masa Berlaku 3 Tahun vs 5 Tahun dari Master Kode Sertifikasi
- Auto-Rename PDF Standar ({NID}_{Nama}_{KodeSertifikasi}_{Tahun}.pdf) & Hook Auto-Slicer
- Transaksi ACID Perpanjangan Sertifikat & Penyimpanan History di `riwayat_sertifikasi` (Data Lama Tetap Stay!)
- Pelatihan Biasa Non-Expired
- Agregasi Statistik Dashboard Eksekutif Manajemen (Bar/Oval Chart Hijau-Kuning-Merah + Toggle 'Lihat Detail')
Discoverable oleh `pytest` dan kompatibel dengan eksekusi langsung (`python tests/test_day2_sertifikasi_history.py`).
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main: isolasi DB & SMTP dari produksi

from fastapi.testclient import TestClient  # noqa: E402
from config.database import SessionLocal  # noqa: E402
from main import app  # noqa: E402
from services.file_ingest_service import parse_standardized_pdf_filename  # noqa: E402

client = TestClient(app)


def get_token(nid: str) -> str:
    res = client.post("/api/auth/login", json={"username_nid": nid, "password": "pln12345"})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


# Suite pengujian kalkulasi 3/5 tahun, penamaan PDF baku, riwayat ACID, dan pelatihan
class TestDay2SertifikasiHistory(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.headers_staff = {"Authorization": f"Bearer {get_token('9210002B')}"}
        cls.headers_manajemen = {"Authorization": f"Bearer {get_token('8510003C')}"}
        cls.headers_viewer = {"Authorization": f"Bearer {get_token('9510004D')}"}

    def test_01_input_sertifikasi_5_tahun_dan_auto_rename_pdf(self):
        res_create = client.post(
            "/api/sertifikasi",
            headers=self.headers_staff,
            json={
                "id_pegawai": 4,
                "id_jenis_sertifikasi": 4,  # SKK-KON-05 -> Masa Berlaku 5 Tahun
                "nomor_sertifikat": "No. 777/LPJK-KON/2026",
                "judul_sertifikasi": "Sertifikat Kompetensi Kerja Konstruksi Ketenagalistrikan",
                "tahun_sertifikasi": 2026,
                "tgl_terbit": "2026-03-10",
                "nama_file_pdf": "scan_mentah_acak.pdf",
            },
        )
        self.assertEqual(res_create.status_code, 200, res_create.text)
        created_data = res_create.json()["data"]
        self.assertEqual(created_data["masa_berlaku_tahun"], 5)
        self.assertEqual(created_data["tgl_expired"], "2031-03-10")
        self.assertEqual(
            created_data["file_pdf_path"],
            "storage/sertifikat/9510004D_Budi_Santoso_SKK-KON-05_2026.pdf",
        )

    def test_02_penolakan_file_bukan_pdf_loop_back(self):
        res_bad_file = client.post(
            "/api/sertifikasi",
            headers=self.headers_staff,
            json={
                "id_pegawai": 4,
                "id_jenis_sertifikasi": 1,
                "nomor_sertifikat": "No. 111/TEST/2026",
                "judul_sertifikasi": "Sertifikasi Test File Salah",
                "tahun_sertifikasi": 2026,
                "tgl_terbit": "2026-03-10",
                "nama_file_pdf": "bukan_pdf.docx",
            },
        )
        self.assertEqual(res_bad_file.status_code, 400)
        self.assertEqual(res_bad_file.json()["detail"]["mvc_trace"]["loop_back_view"], "SertifikasiModalView")

    def test_03_perpanjangan_acid_dan_history_tetap_stay(self):
        # Pakai seed ID=3 jika masih utuh (saat jalan mandiri), atau buat target baru bila sudah dimodifikasi oleh test lain dalam 1 proses pytest
        target_id = None
        expected_old_no = "No. 019/LSP-GEN/2022"
        expected_old_path = "storage/sertifikat/9210002B_Sekar_Ayu_Ningrum_SKT-KIT-02_2022.pdf"
        db = SessionLocal()
        try:
            from models import Sertifikasi
            s3 = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == 3, Sertifikasi.deleted_at.is_(None)).first()
            if s3 is not None and s3.nomor_sertifikat == expected_old_no:
                target_id = 3
        finally:
            db.close()

        if target_id is None:
            r_new = client.post(
                "/api/sertifikasi",
                headers=self.headers_staff,
                json={
                    "id_pegawai": 2,
                    "id_jenis_sertifikasi": 2,  # SKT-KIT-02 -> 3 Tahun
                    "nomor_sertifikat": expected_old_no + "-D2",
                    "judul_sertifikasi": "Uji Perpanjangan ACID Day2",
                    "tahun_sertifikasi": 2022,
                    "tgl_terbit": "2022-05-01",
                    "nama_file_pdf": "lama_2022.pdf",
                },
            )
            self.assertEqual(r_new.status_code, 200, r_new.text)
            target_id = r_new.json()["data"]["id_sertifikasi"]
            expected_old_no = expected_old_no + "-D2"
            expected_old_path = r_new.json()["data"]["file_pdf_path"]

        res_renew = client.post(
            f"/api/sertifikasi/{target_id}/renew",
            headers=self.headers_staff,
            json={
                "nomor_sertifikat_baru": "No. 999/LSP-GEN-RENEW/2026",
                "tahun_sertifikasi_baru": 2026,
                "tgl_terbit_baru": "2026-05-01",
                "nama_file_pdf_baru": "scan_baru_2026.pdf",
            },
        )
        self.assertEqual(res_renew.status_code, 200, res_renew.text)
        renew_json = res_renew.json()
        updated_cert = renew_json["updated_sertifikasi"]
        archived_hist = renew_json["archived_history"]

        self.assertEqual(updated_cert["nomor_sertifikat"], "No. 999/LSP-GEN-RENEW/2026")
        self.assertEqual(updated_cert["tgl_expired"], "2029-05-01")
        self.assertEqual(updated_cert["status_masa_berlaku"], "AKTIF")
        self.assertEqual(archived_hist["nomor_sertifikat_lama"], expected_old_no)
        self.assertEqual(archived_hist["tahun_sertifikasi_lama"], 2022)
        self.assertEqual(archived_hist["file_pdf_lama_path"], expected_old_path)

        res_hist = client.get(f"/api/sertifikasi/{target_id}/riwayat", headers=self.headers_staff)
        self.assertEqual(res_hist.status_code, 200)
        self.assertGreaterEqual(res_hist.json()["total_history"], 1)

    def test_04_input_pelatihan_biasa_non_expired(self):
        res_pel = client.post(
            "/api/pelatihan",
            headers=self.headers_staff,
            json={
                "id_pegawai": 4,
                "judul_pelatihan": "Pelatihan Keselamatan Kerja Ruang Terbatas (Confined Space)",
                "penyelenggara": "PLN Pusdiklat",
                "tahun_pelaksanaan": 2026,
                "tgl_mulai": "2026-04-01",
                "tgl_selesai": "2026-04-03",
            },
        )
        self.assertEqual(res_pel.status_code, 200, res_pel.text)
        self.assertEqual(res_pel.json()["data"]["is_non_expired"], 1)

    def test_05_dashboard_eksekutif_manajemen(self):
        res_dash = client.get("/api/dashboard/summary?tahun=2026", headers=self.headers_manajemen)
        self.assertEqual(res_dash.status_code, 200, res_dash.text)
        dash = res_dash.json()
        self.assertIn("AKTIF", dash["status_counts"])
        self.assertIn("WARNING", dash["status_counts"])
        self.assertIn("EXPIRED", dash["status_counts"])
        self.assertIs(dash["manajemen_ui_config"]["hide_detail_table_by_default"], True)
        self.assertEqual(dash["manajemen_ui_config"]["toggle_button_label"], "Lihat Detail")

    def test_06_hook_parser_nama_file_standar(self):
        parsed = parse_standardized_pdf_filename("9510004D_Budi_Santoso_SKT-KIT-01_2026.pdf")
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["nid"], "9510004D")
        self.assertEqual(parsed["kode_sertifikasi"], "SKT-KIT-01")
        self.assertEqual(parsed["tahun"], 2026)


def run_day2_tests():
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TestDay2SertifikasiHistory)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        sys.exit(1)


if __name__ == "__main__":
    run_day2_tests()
