# ============================================================================
# KATEGORI        : TESTING - FASE 5 (OTOMASI HARIAN MAGANG & BULK AUDIT)
# FUNGSI          : Menguji Bulk Certificate & FTP Audit Checker (WA/Excel, 4 status,
#                   highlight kuning), jadwal mingguan + flyer WA, dan koreksi ZIP Excel.
# CARI            : [CARI: test fase 5, bulk audit WA, highlight kuning Excel, flyer jadwal mingguan, koreksi ZIP]
# TITIK UBAH UTAMA: TestFase5OtomasiMagang
# ============================================================================

"""
Pengujian Fase 5 (Otomasi Operasional Harian Magang TDC PLN NPS + Koreksi Export/ZIP & UI):
- Wave 1: Bulk Certificate & FTP Audit Checker (`POST /api/sertifikasi/bulk-audit-check` via teks WA & Excel),
  klasifikasi 4 status (`ADA_AKTIF`, `HANYA_LISENSI_ATAU_BEDA`, `EXPIRED`, `TIDAK_ADA`), format laporan WA,
  export Excel highlight kuning otomatis (`#FEF08A`), dan pengemasan ZIP per Judul Kegiatan VO.
- Wave 2: Jadwal Pelatihan Mingguan & Generator Flyer WA Otomatis (`GET/POST/PUT/DELETE /api/pelatihan/jadwal-mingguan`).
- Wave 3: Integrasi UI Modal Cek Massal & Audit Excel di `#view-sertifikasi` & Flyer WA di `#view-pelatihan`.
- Koreksi Export & ZIP (`Koreksi.md`):
  1. `Unduh ZIP Terpilih` (`/api/sertifikasi/bulk-download-zip` & `/api/pelatihan/bulk-download-zip`) menghasilkan
     PDF + 2 jenis Excel (1 file Excel gabungan `Rekap_Gabungan_*.xlsx` + masing-masing file Excel per peserta di `Excel_Per_Peserta/*.xlsx`)
     yang 100% kompatibel untuk di-import kembali ke Website Monitoring & Certificate Manager.
  2. Perbaikan tampilan `.upload-box` pada modal Unggah Scan agar tidak saling menimpa (`display: flex; flex-direction: column`).
"""

import io
import os
import sys
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

import openpyxl  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from main import app  # noqa: E402


MINIMAL_PDF = (
    b"%PDF-1.4\n"
    b"1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj\n"
    b"2 0 obj<< /Type /Pages /Kids [3 0 R] /Count 1 >>endobj\n"
    b"3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>endobj\n"
    b"xref\n0 4\n0000000000 65535 f \n"
    b"0000000009 00000 n \n0000000058 00000 n \n0000000115 00000 n \n"
    b"trailer<< /Size 4 /Root 1 0 R >>\nstartxref\n184\n%%EOF\n"
)


# Suite pengujian otomasi harian TDC: bulk audit, flyer jadwal mingguan, dan ZIP Excel
class TestFase5OtomasiMagang(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.admin_headers = cls._login("8810001A", "pln12345")

        # Pastikan data uji expired & aktif tersedia jika test dijalankan berurutan di TEST_DATABASE_URL bersama
        from config.database import SessionLocal
        from models import Pegawai, Sertifikasi, MasterJenisSertifikasi
        from datetime import date
        db = SessionLocal()
        try:
            p2 = db.query(Pegawai).filter(Pegawai.nid == "9210002B").first()
            if p2:
                exp_cert = db.query(Sertifikasi).filter(
                    Sertifikasi.id_pegawai == p2.id_pegawai,
                    Sertifikasi.tgl_expired < date.today()
                ).first()
                if not exp_cert:
                    m2 = db.query(MasterJenisSertifikasi).filter(MasterJenisSertifikasi.kode_sertifikasi == "SKT-KIT-02").first()
                    if not m2:
                        m2 = MasterJenisSertifikasi(
                            kode_sertifikasi="SKT-KIT-02",
                            nama_sertifikasi="Pengoperasian Generator Pembangkit Level 2",
                            masa_berlaku_tahun=3,
                            lembaga_penerbit="DJK",
                            bidang="Pembangkitan"
                        )
                        db.add(m2)
                        db.flush()
                    db.add(Sertifikasi(
                        id_pegawai=p2.id_pegawai,
                        id_jenis_sertifikasi=m2.id_jenis_sertifikasi,
                        nomor_sertifikat="No. 019/LSP-GEN/2022",
                        judul_sertifikasi=m2.nama_sertifikasi,
                        tahun_sertifikasi=2022,
                        tgl_terbit=date(2022, 5, 1),
                        tgl_expired=date(2025, 5, 1),
                        status_masa_berlaku="EXPIRED",
                    ))
                    db.commit()
        finally:
            db.close()

    @classmethod
    def _login(cls, nid: str, password: str) -> dict:
        r = cls.client.post("/api/auth/login", json={"username_nid": nid, "password": password})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    def test_01_wave1_bulk_audit_check_wa_text_dan_excel(self):
        # Jika test sebelumnya dalam sesi pytest sudah memperpanjang sertifikat ID 3 milik Sekar menjadi AKTIF,
        # buat 1 pegawai uji khusus yang hanya memiliki sertifikat EXPIRED agar uji deteksi EXPIRED deterministik.
        sekar_all = self.client.get("/api/sertifikasi?q=9210002B", headers=self.admin_headers).json().get("data", [])
        sekar_has_active = any(
            x.get("nid") == "9210002B" and x.get("status_masa_berlaku") in ("AKTIF", "ALWAYS_ACTIVE")
            for x in sekar_all
        )
        exp_line = "2. 9210002B - Sekar Ayu Ningrum (Pengoperasian Generator)"
        if sekar_has_active:
            r_peg = self.client.post(
                "/api/pegawai",
                headers=self.admin_headers,
                json={
                    "nid": "9299002E",
                    "nama_lengkap": "Pegawai Expired Fase5",
                    "id_jabatan": 1,
                    "email_korporat": "expired.fase5@plnnusantarapower.co.id",
                    "unit_kerja": "Unit Uji Fase 5",
                },
            )
            pid = r_peg.json()["data"]["id_pegawai"] if r_peg.status_code in (200, 201) else (
                self.client.get("/api/pegawai?search=9299002E", headers=self.admin_headers).json()["data"][0]["id_pegawai"]
            )
            self.client.post(
                "/api/sertifikasi",
                headers=self.admin_headers,
                json={
                    "id_pegawai": pid,
                    "id_jenis_sertifikasi": 2,
                    "nomor_sertifikat": "F5-EXP-PEG-2020",
                    "judul_sertifikasi": "Pengoperasian Generator",
                    "tahun_sertifikasi": 2020,
                    "tgl_terbit": "2020-01-15",
                },
            )
            exp_line = "2. 9299002E - Pegawai Expired Fase5 (Pengoperasian Generator)"
        # 1. Paste daftar nama dari WA (Budi Santoso aktif, pegawai ke-2 expired, Nama Baru tidak ada)
        raw_wa = (
            "*Daftar Pemeriksaan Sertifikat Unit:*\n"
            "1. 9510004D - Budi Santoso (Ahli K3 Umum)\n"
            f"{exp_line}\n"
            "3. 9999999X - Sahbudin Mahifa NonExistent (Ahli K3 Kimia)\n"
        )
        r = self.client.post(
            "/api/sertifikasi/bulk-audit-check",
            json={"raw_text": raw_wa},
            headers=self.admin_headers,
        )
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["status"], "success")
        self.assertEqual(body["total"], 3)
        self.assertGreaterEqual(body["summary"]["ADA_AKTIF"], 1)
        self.assertGreaterEqual(body["summary"]["EXPIRED"], 1)
        self.assertGreaterEqual(body["summary"]["TIDAK_ADA"], 1)
        self.assertIn("LAPORAN PENGECEKAN SERTIFIKAT", body["wa_report_text"])

        # 2. Export ke Excel dengan highlight kuning otomatis (#FEF08A)
        r_xl = self.client.post(
            "/api/sertifikasi/bulk-audit-export-excel",
            json={"items": body["items"], "filter_jenis": "K3 & Generator"},
            headers=self.admin_headers,
        )
        self.assertEqual(r_xl.status_code, 200)
        wb = openpyxl.load_workbook(io.BytesIO(r_xl.content))
        self.assertIn("Hasil_Audit_FTP_DB", wb.sheetnames)
        self.assertIn("Siap_Import_Monitoring", wb.sheetnames)
        ws = wb["Hasil_Audit_FTP_DB"]
        # Cek warna kuning pada baris TIDAK_ADA (baris ke-4 = peserta ke-3)
        fill_color = ws.cell(row=4, column=7).fill.start_color.rgb
        self.assertTrue(fill_color and fill_color.endswith("FEF08A"), f"Warna bukan kuning FEF08A: {fill_color}")

        # 3. Download ZIP Tagihan VO dari hasil audit
        r_zip = self.client.post(
            "/api/sertifikasi/bulk-audit-download-zip",
            json={"items": body["items"], "group_by_vo": True},
            headers=self.admin_headers,
        )
        self.assertEqual(r_zip.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(r_zip.content), "r") as zf:
            names = zf.namelist()
            self.assertIn("Hasil_Audit_Reconcile_Kuning.xlsx", names)
            per_peserta = [n for n in names if n.startswith("Excel_Per_Peserta/") and n.endswith(".xlsx")]
            self.assertEqual(len(per_peserta), 3)

    def test_02_wave2_jadwal_pelatihan_mingguan_crud(self):
        # 1. List jadwal mingguan (auto-seed 3 item awal)
        r_list = self.client.get("/api/pelatihan/jadwal-mingguan", headers=self.admin_headers)
        self.assertEqual(r_list.status_code, 200)
        initial = r_list.json()["data"]
        self.assertGreaterEqual(len(initial), 3)

        # 2. Tambah jadwal baru
        r_add = self.client.post(
            "/api/pelatihan/jadwal-mingguan",
            json={
                "periode_minggu": "Minggu II November 2026 (9–13 Nov 2026)",
                "judul_pelatihan": "Sertifikasi Kompetensi K3 Bekerja di Ketinggian (TKBT Level 1)",
                "tanggal_pelaksanaan": "9 – 11 November 2026",
                "lokasi_metode": "Offline — Ruang 302 TDC Surabaya",
                "pic_tdc": "Mbak Janne",
                "estimasi_peserta": 22,
                "status_pelaksanaan": "Lanjut",
            },
            headers=self.admin_headers,
        )
        self.assertEqual(r_add.status_code, 200, r_add.text)
        new_id = r_add.json()["data"]["id_jadwal"]

        # 3. Update status ke Cancel
        r_upd = self.client.put(
            f"/api/pelatihan/jadwal-mingguan/{new_id}",
            json={
                "periode_minggu": "Minggu II November 2026 (9–13 Nov 2026)",
                "judul_pelatihan": "Sertifikasi Kompetensi K3 Bekerja di Ketinggian (TKBT Level 1)",
                "tanggal_pelaksanaan": "9 – 11 November 2026",
                "lokasi_metode": "Offline — Ruang 302 TDC Surabaya",
                "pic_tdc": "Mbak Janne",
                "estimasi_peserta": 22,
                "status_pelaksanaan": "Cancel",
            },
            headers=self.admin_headers,
        )
        self.assertEqual(r_upd.status_code, 200)
        self.assertEqual(r_upd.json()["data"]["status_pelaksanaan"], "Cancel")

        # 4. Delete jadwal
        r_del = self.client.delete(f"/api/pelatihan/jadwal-mingguan/{new_id}", headers=self.admin_headers)
        self.assertEqual(r_del.status_code, 200)

    def test_03_koreksi_zip_2_jenis_excel_dan_reimport_kompatibel(self):
        # Ambil daftar sertifikasi aktif dan unggah PDF ke 2 sertifikasi pertama
        r_sert = self.client.get("/api/sertifikasi", headers=self.admin_headers)
        self.assertEqual(r_sert.status_code, 200)
        serts = r_sert.json()["data"]
        self.assertGreaterEqual(len(serts), 2)
        target_ids = [serts[0]["id_sertifikasi"], serts[1]["id_sertifikasi"]]

        for sid in target_ids:
            self.client.post(
                f"/api/sertifikasi/{sid}/upload-pdf",
                files={"file": ("scan.pdf", MINIMAL_PDF, "application/pdf")},
                headers=self.admin_headers,
            )

        # Unduh ZIP terpilih
        r_zip = self.client.post(
            "/api/sertifikasi/bulk-download-zip",
            json={"ids": target_ids, "folder_mode": "flat", "include_manifest": True},
            headers=self.admin_headers,
        )
        self.assertEqual(r_zip.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(r_zip.content), "r") as zf:
            names = zf.namelist()
            pdfs = [n for n in names if n.lower().endswith(".pdf")]
            single_excels = [n for n in names if n.startswith("Excel_Per_Peserta/") and n.endswith(".xlsx")]
            self.assertEqual(len(pdfs), 2, f"PDF dalam ZIP harus 2, ditemukan: {pdfs}")
            self.assertIn("manifest_export.xlsx", names)
            self.assertIn("Rekap_Gabungan_Sertifikasi.xlsx", names)
            self.assertEqual(len(single_excels), 2, f"Excel per peserta harus 2, ditemukan: {single_excels}")

            # Pastikan Rekap_Gabungan_Sertifikasi.xlsx dan Excel_Per_Peserta/*.xlsx 100% bisa di-import kembali ke website!
            rekap_bytes = zf.read("Rekap_Gabungan_Sertifikasi.xlsx")
            single_bytes = zf.read(single_excels[0])

        r_imp_rekap = self.client.post(
            "/api/import/excel/preview",
            files={"file": ("Rekap_Gabungan_Sertifikasi.xlsx", rekap_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=self.admin_headers,
        )
        self.assertEqual(r_imp_rekap.status_code, 200, r_imp_rekap.text)
        self.assertEqual(r_imp_rekap.json().get("error_count", 0), 0)

        r_imp_single = self.client.post(
            "/api/import/excel/preview",
            files={"file": ("Single_Peserta.xlsx", single_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=self.admin_headers,
        )
        self.assertEqual(r_imp_single.status_code, 200, r_imp_single.text)
        self.assertEqual(r_imp_single.json().get("error_count", 0), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
