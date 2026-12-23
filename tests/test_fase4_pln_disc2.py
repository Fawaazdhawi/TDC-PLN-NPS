# ============================================================================
# KATEGORI        : TESTING - FASE 4 (CERT MANAGER V3, FTP & MUTASI ELLIPSE)
# FUNGSI          : Menguji migrasi 0003_fase4, import 4 format Certificate Manager
#                   v3.0 dan SKP 1-9, email TDC_2X, ZIP bulk, mutasi Ellipse, dan FTP.
# CARI            : [CARI: test fase 4, Certificate Manager v3, SKP level 1-9, mutasi Ellipse, FTP Synology, TDC_2X]
# TITIK UBAH UTAMA: make_xlsx_bytes, TestFase4PlnDisc2
# ============================================================================

"""
Pengujian Fase 4 (Diskusi 2 TDC + Certificate Manager v3.0 + Synology FTP + Mutasi SDM Ellipse):
- R-01: Skema migrasi 0003_fase4 (resource_code, level_skp, peran_skp, institute_code, subfolder_ftp, mutasi pegawai, H-20)
- R-02 & R-03: Import 4 format Certificate Manager v3.0 (17-col, 18-col, 14-col FTP, 10-col MSO765) & Level 1-9 SKP
- R-04: Jadwal pengingat email TDC_2X (H-30 pada 21-30 hari & H-20 pada 1-20 hari, masing-masing 1x kirim) + pisah Scan vs Kirim
- R-05: Validasi scan PDF sertifikat periode lama wajib ada sebelum perpanjangan (renew-with-pdf)
- R-06 & R-07: Menu navigasi eksplisit Data Pelatihan (#nav-pelatihan), filter Unit Kerja (#sertUnitFilter, #latUnitFilter) & pencarian kode
- R-08: Unduh massal sertifikasi & pelatihan sebagai satu arsip .ZIP berisi PDF + manifest_export.xlsx (flat & ftp_synology)
- R-09: Sinkronisasi mutasi SDM Ellipse (15 kolom UNITKET/POSISI) & propagasi otomatis Unit Kerja ke sertifikat/pelatihan
- R-10: Pencarian katalog 82.989 berkas FTP Synology (/api/ftp-catalog/search & /api/ftp-catalog/summary)
"""

import io
import os
import sys
import unittest
import zipfile
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

import openpyxl  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from main import app  # noqa: E402
from config.timeutil import today_wib  # noqa: E402
from services.ellipse_sync_service import normalize_google_sheet_csv_url  # noqa: E402


MINIMAL_PDF = (
    b"%PDF-1.4\n"
    b"1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj\n"
    b"2 0 obj<< /Type /Pages /Kids [3 0 R] /Count 1 >>endobj\n"
    b"3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>endobj\n"
    b"xref\n0 4\n0000000000 65535 f \n"
    b"0000000009 00000 n \n0000000058 00000 n \n0000000115 00000 n \n"
    b"trailer<< /Size 4 /Root 1 0 R >>\nstartxref\n184\n%%EOF\n"
)


def make_xlsx_bytes(headers, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# Suite regresi Fase 4: Certificate Manager v3.0, SKP 1-9, Ellipse, ZIP, dan FTP
class TestFase4PlnDisc2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        cls.admin_headers = cls._login("8810001A", "pln12345")

    @classmethod
    def _login(cls, nid: str, password: str) -> dict:
        r = cls.client.post("/api/auth/login", json={"username_nid": nid, "password": password})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    def test_01_skema_migrasi_0003_fase4(self):
        from sqlalchemy import text
        from config.database import engine
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["database"]["connected"])
        self.assertNotIn("schema_version", r.json()["database"])
        with engine.connect() as conn:
            ver = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
        self.assertEqual(ver, "0010_ellipse_catalog_and_viewer_all")

    def test_02_import_4_format_certificate_manager_dan_skp_level(self):
        # 1) Template default (10 kolom) & Template Cert Manager (17 kolom)
        t_def = self.client.get("/api/import/template", headers=self.admin_headers)
        self.assertEqual(t_def.status_code, 200)
        wb_def = openpyxl.load_workbook(io.BytesIO(t_def.content))
        headers_def = [c.value for c in next(wb_def.active.iter_rows(min_row=1, max_row=1))]
        self.assertEqual(len(headers_def), 10)

        t_cm = self.client.get("/api/import/template?format=cert_manager", headers=self.admin_headers)
        self.assertEqual(t_cm.status_code, 200)
        wb_cm = openpyxl.load_workbook(io.BytesIO(t_cm.content))
        headers_cm = [str(c.value or "").upper() for c in next(wb_cm.active.iter_rows(min_row=1, max_row=1))]
        self.assertEqual(len(headers_cm), 17)
        self.assertIn("RESOURCE CODE", headers_cm)
        self.assertTrue(any("LEVEL" in h for h in headers_cm))

        # 2) Format 1: 17-kolom Certificate Manager v3.0 (data.xlsx)
        h17 = [
            "NO", "NID", "NAMA LENGKAP", "JABATAN", "UNIT KERJA",
            "JUDUL SERTIFIKAT", "SUB BIDANG", "LEVEL", "KATEGORI",
            "LEMBAGA SERTIFIKASI", "RESOURCE CODE", "INSTITUTE CODE",
            "NOMOR SERTIFIKAT", "TANGGAL TERBIT", "TANGGAL EXPIRED",
            "SCAN FILE", "SUBFOLDER",
        ]
        xlsx_17 = make_xlsx_bytes(h17, [[
            1, "9418199Z", "Budi Santoso KTL", "TEKNISI HAR LISTRIK", "UP Gresik",
            "Pemeliharaan Pembangkit Tenaga Listrik", "Pemeliharaan", "Level 3", "SKP Ketenagalistrikan",
            "PT PLN (Persero) Pusertif", "KTL222", "D001",
            "SKP-17COL-2025-01", "2025-01-15", "2030-01-15",
            "9418199Z_Budi_Santoso_KTL.pdf", "Sertifikat Tahun 2025",
        ]])
        res17 = self.client.post(
            "/api/import/excel",
            files={"file": ("data_17col.xlsx", xlsx_17, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=self.admin_headers,
        )
        self.assertEqual(res17.status_code, 200, res17.text)
        self.assertEqual(res17.json()["inserted_count"], 1)

        # 3) Format 2: 18-kolom rekap_seluruh_sertifikat.xlsx (dengan STATUS SERTIFIKAT)
        h18 = h17[:15] + ["STATUS SERTIFIKAT"] + h17[15:]
        xlsx_18 = make_xlsx_bytes(h18, [[
            1, "9418199Z", "Budi Santoso KTL", "TEKNISI HAR LISTRIK", "UP Gresik",
            "Manajemen Risiko Korporat", "Manajemen", "Level 5", "Sertifikat Standar",
            "BNSP", "MJM124", "D002",
            "STD-18COL-2025-02", "2025-02-10", "2028-02-10", "AKTIF",
            "9418199Z_Manajemen_Risiko.pdf", "Sertifikat Tahun 2025",
        ]])
        res18 = self.client.post(
            "/api/import/excel",
            files={"file": ("rekap_18col.xlsx", xlsx_18, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=self.admin_headers,
        )
        self.assertEqual(res18.status_code, 200, res18.text)
        self.assertEqual(res18.json()["inserted_count"], 1)

        # 4) Format 3: 14-kolom FTP Scan (NAMA FILE DI FTP)
        h14 = [
            "NO", "NID", "NAMA LENGKAP", "JABATAN", "UNIT KERJA",
            "JUDUL SERTIFIKAT", "LEMBAGA SERTIFIKASI", "LEVEL",
            "RESOURCE CODE", "NOMOR SERTIFIKAT", "TANGGAL TERBIT",
            "TANGGAL EXPIRED", "NAMA FILE DI FTP", "SUBFOLDER",
        ]
        xlsx_14 = make_xlsx_bytes(h14, [[
            1, "9418199Z", "Budi Santoso KTL", "TEKNISI HAR LISTRIK", "UP Gresik",
            "Pengoperasian Pembangkit", "DJK", "4",
            "KTL221", "FTP-14COL-2024-03", "2024-05-01",
            "2029-05-01", "9418199Z_Pengoperasian.pdf", "Sertifikat Tahun 2024",
        ]])
        res14 = self.client.post(
            "/api/import/excel",
            files={"file": ("ftp_14col.xlsx", xlsx_14, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=self.admin_headers,
        )
        self.assertEqual(res14.status_code, 200, res14.text)
        self.assertEqual(res14.json()["inserted_count"], 1)

        # 5) Format 4: 10-kolom For NPS 0726.xlsx (MSO765 dengan tanggal integer YYYYMMDD)
        h10_nps = [
            "EMPLOYEE ID", "EMPLOYEE NAME", "RESOURCE CODE", "RESOURCE DESCRIPTION",
            "INSTITUTE CODE", "INSTITUTE DESCRIPTION", "DOCUMENT NO",
            "ISSUED DATE", "EXPIRY DATE", "DOCUMENT SAVED",
        ]
        xlsx_10_nps = make_xlsx_bytes(h10_nps, [[
            "9418199Z", "Budi Santoso KTL", "K3L122", "Keselamatan dan Kesehatan Kerja (K3)",
            "D002", "Kemnaker RI", "MSO-10COL-2024-04",
            20240615, 20270615, "Y",
        ]])
        res10 = self.client.post(
            "/api/import/excel",
            files={"file": ("for_nps_0726.xlsx", xlsx_10_nps, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=self.admin_headers,
        )
        self.assertEqual(res10.status_code, 200, res10.text)
        self.assertEqual(res10.json()["inserted_count"], 1)

        # Verifikasi data sertifikasi tersimpan lengkap dengan resource_code & level_skp
        certs = self.client.get("/api/sertifikasi?nid=9418199Z", headers=self.admin_headers).json()["data"]
        self.assertEqual(len(certs), 4)
        by_no = {c["nomor_sertifikat"]: c for c in certs}
        c17 = by_no["SKP-17COL-2025-01"]
        self.assertEqual(c17["resource_code"], "KTL222")
        self.assertEqual(c17["level_skp"], "Level 3")
        self.assertEqual(c17["peran_skp"], "Pelaksana Utama")
        self.assertEqual(c17["institute_code"], "D001")
        self.assertEqual(c17["subfolder_ftp"], "Sertifikat Tahun 2025")

        c14 = by_no["FTP-14COL-2024-03"]
        self.assertEqual(c14["level_skp"], "Level 4")
        self.assertEqual(c14["peran_skp"], "Teknisi / Analis Muda")

        c10 = by_no["MSO-10COL-2024-04"]
        self.assertEqual(c10["resource_code"], "K3L122")
        self.assertEqual(c10["tgl_terbit"], "2024-06-15")
        self.assertEqual(c10["tgl_expired"], "2027-06-15")

    def test_03_jadwal_email_tdc_2x_h30_h20_dan_pisah_scan_kirim(self):
        today = today_wib()
        # Buat 2 sertifikat yang jatuh tempo di H-60 (sisa 45 hari) dan H-30 (sisa 20 hari)
        d_exp_h60 = today + timedelta(days=45)
        d_terbit_h60 = d_exp_h60.replace(year=d_exp_h60.year - 3)
        exp_h60 = d_exp_h60.isoformat()
        terbit_h60 = d_terbit_h60.isoformat()

        d_exp_h30 = today + timedelta(days=20)
        d_terbit_h30 = d_exp_h30.replace(year=d_exp_h30.year - 3)
        exp_h30 = d_exp_h30.isoformat()
        terbit_h30 = d_terbit_h30.isoformat()

        h17 = [
            "NO", "NID", "NAMA LENGKAP", "JABATAN", "UNIT KERJA",
            "JUDUL SERTIFIKAT", "SUB BIDANG", "LEVEL", "KATEGORI",
            "LEMBAGA SERTIFIKASI", "RESOURCE CODE", "INSTITUTE CODE",
            "NOMOR SERTIFIKAT", "TANGGAL TERBIT", "TANGGAL EXPIRED",
            "SCAN FILE", "SUBFOLDER",
        ]
        xlsx_rem = make_xlsx_bytes(h17, [
            [
                1, "9418201Z", "Siti Rahma H60", "ENGINEER", "UP Paiton",
                "Sertifikasi Uji H60 TDC", "Operasi", "Level 4", "Sertifikat Standar",
                "BNSP", "KTL221", "D002",
                "REM-H60-001", terbit_h60, exp_h60, "", "",
            ],
            [
                2, "9418202Z", "Andi Wijaya H30", "ENGINEER", "UP Muara Karang",
                "Sertifikasi Uji H30 TDC", "Operasi", "Level 5", "Sertifikat Standar",
                "BNSP", "KTL221", "D002",
                "REM-H30-001", terbit_h30, exp_h30, "", "",
            ],
        ])
        r_imp = self.client.post(
            "/api/import/excel",
            files={"file": ("rem_tdc2x.xlsx", xlsx_rem, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=self.admin_headers,
        )
        self.assertEqual(r_imp.status_code, 200, r_imp.text)

        # Langkah 1: Scan kandidat jatuh tempo (tanpa mengirim email)
        logs_before = len(self.client.get("/api/notifications/email/logs", headers=self.admin_headers).json()["logs"])
        r_scan = self.client.get("/api/notifications/email/scan-candidates?schedule_mode=TDC_2X", headers=self.admin_headers)
        self.assertEqual(r_scan.status_code, 200, r_scan.text)
        candidates = r_scan.json()["candidates"]
        tiers_by_nid = {c["nid"]: c["tipe_pengingat"] for c in candidates if c["nid"] in ("9418201Z", "9418202Z")}
        self.assertEqual(tiers_by_nid.get("9418201Z"), "H-60")
        self.assertEqual(tiers_by_nid.get("9418202Z"), "H-30")

        logs_after_scan = len(self.client.get("/api/notifications/email/logs", headers=self.admin_headers).json()["logs"])
        self.assertEqual(logs_before, logs_after_scan, "Scan kandidat tidak boleh mengirim email")

        # Langkah 2: Kirim email pengingat TDC_2X
        r_send = self.client.post(
            "/api/notifications/email/send-reminders",
            json={"schedule_mode": "TDC_2X", "include_expired": False},
            headers=self.admin_headers,
        )
        self.assertEqual(r_send.status_code, 200, r_send.text)
        self.assertGreaterEqual(r_send.json()["total_emails_dispatched"], 2)

        # Langkah 3: Kirim ulang pada hari/periode yang sama -> harus idempoten (0 terkirim ulang)
        r_send_again = self.client.post(
            "/api/notifications/email/send-reminders",
            json={"schedule_mode": "TDC_2X", "include_expired": False},
            headers=self.admin_headers,
        )
        self.assertEqual(r_send_again.status_code, 200)
        self.assertEqual(r_send_again.json()["total_emails_dispatched"], 0)

        # Verifikasi batas jendela TDC_2X: hanya H-60 (31-60 hari) & H-30 (20-30 hari)
        # Sisa < 20 hari (H-7, H-4, H-3, H-1, expired) HARUS None (TIDAK kirim email)
        from services.email_service import classify_reminder_tier_tdc2x
        self.assertEqual(classify_reminder_tier_tdc2x(60), "H-60")
        self.assertEqual(classify_reminder_tier_tdc2x(45), "H-60")
        self.assertEqual(classify_reminder_tier_tdc2x(31), "H-60")
        self.assertEqual(classify_reminder_tier_tdc2x(30), "H-30")
        self.assertEqual(classify_reminder_tier_tdc2x(25), "H-30")
        self.assertEqual(classify_reminder_tier_tdc2x(20), "H-30")
        self.assertIsNone(classify_reminder_tier_tdc2x(19), "Sisa 19 hari tidak boleh dikirimi email")
        self.assertIsNone(classify_reminder_tier_tdc2x(15), "Sisa 15 hari tidak boleh dikirimi email")
        self.assertIsNone(classify_reminder_tier_tdc2x(7), "Sisa 7 hari (H-7) tidak boleh dikirimi email pada TDC_2X")
        self.assertIsNone(classify_reminder_tier_tdc2x(4), "Sisa 4 hari tidak boleh dikirimi email pada TDC_2X")
        self.assertIsNone(classify_reminder_tier_tdc2x(3), "Sisa 3 hari tidak boleh dikirimi email pada TDC_2X")
        self.assertIsNone(classify_reminder_tier_tdc2x(1), "Sisa 1 hari tidak boleh dikirimi email pada TDC_2X")
        self.assertIsNone(classify_reminder_tier_tdc2x(0), "Sisa 0 hari tidak boleh dikirimi email pada TDC_2X")
        self.assertIsNone(classify_reminder_tier_tdc2x(-5), "Expired tidak boleh dikirimi email pada TDC_2X")

    def test_04_validasi_scan_lama_sebelum_perpanjangan(self):
        # Ambil sertifikat milik 9418199Z yang belum punya PDF (SKP-17COL-2025-01)
        certs = self.client.get("/api/sertifikasi?nid=9418199Z", headers=self.admin_headers).json()["data"]
        target = next(c for c in certs if c["nomor_sertifikat"] == "SKP-17COL-2025-01")
        self.assertFalse(target["has_pdf"])

        # Coba perpanjang TANPA scan sertifikat lama -> wajib ditolak 400
        r_fail = self.client.post(
            f"/api/sertifikasi/{target['id_sertifikasi']}/renew-with-pdf",
            data={
                "nomor_sertifikat_baru": "SKP-17COL-RENEW-2026",
                "tahun_sertifikasi_baru": "2026",
                "tgl_terbit_baru": "2026-01-20",
            },
            files={"file": ("scan_baru.pdf", MINIMAL_PDF, "application/pdf")},
            headers=self.admin_headers,
        )
        self.assertEqual(r_fail.status_code, 400)
        detail = r_fail.json()["detail"]
        msg_fail = detail["message"] if isinstance(detail, dict) else str(detail)
        self.assertIn("periode lama", msg_fail.lower())

        # Perpanjang DENGAN melampirkan file_lama (scan periode lama) + file (scan baru) -> sukses 200
        r_ok = self.client.post(
            f"/api/sertifikasi/{target['id_sertifikasi']}/renew-with-pdf",
            data={
                "nomor_sertifikat_baru": "SKP-17COL-RENEW-2026",
                "tahun_sertifikasi_baru": "2026",
                "tgl_terbit_baru": "2026-01-20",
            },
            files={
                "file": ("scan_baru.pdf", MINIMAL_PDF, "application/pdf"),
                "file_lama": ("scan_lama.pdf", MINIMAL_PDF, "application/pdf"),
            },
            headers=self.admin_headers,
        )
        self.assertEqual(r_ok.status_code, 200, r_ok.text)
        body = r_ok.json()
        self.assertTrue(body["archived_history"]["has_pdf"])
        self.assertEqual(body["archived_history"]["resource_code"], "KTL222")
        self.assertEqual(body["archived_history"]["level_skp"], "Level 3")
        self.assertTrue(body["updated_sertifikasi"]["has_pdf"])

    def test_05_bulk_download_zip_sertifikasi_dan_pelatihan(self):
        certs = self.client.get("/api/sertifikasi?nid=9418199Z", headers=self.admin_headers).json()["data"]
        ids = [c["id_sertifikasi"] for c in certs]

        # Mode flat
        r_zip_flat = self.client.post(
            "/api/sertifikasi/bulk-download-zip",
            json={"ids": ids, "folder_mode": "flat"},
            headers=self.admin_headers,
        )
        self.assertEqual(r_zip_flat.status_code, 200)
        self.assertEqual(r_zip_flat.headers.get("content-type"), "application/zip")
        with zipfile.ZipFile(io.BytesIO(r_zip_flat.content), "r") as zf:
            names = zf.namelist()
            self.assertIn("manifest_export.xlsx", names)
            pdf_files = [n for n in names if n.lower().endswith(".pdf")]
            self.assertGreaterEqual(len(pdf_files), 1)

        # Mode ftp_synology
        r_zip_ftp = self.client.post(
            "/api/sertifikasi/bulk-download-zip",
            json={"ids": ids, "folder_mode": "ftp_synology"},
            headers=self.admin_headers,
        )
        self.assertEqual(r_zip_ftp.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(r_zip_ftp.content), "r") as zf:
            names_ftp = zf.namelist()
            self.assertIn("manifest_export.xlsx", names_ftp)
            self.assertTrue(any("/" in n and n.lower().endswith(".pdf") for n in names_ftp))

    def test_06_sinkronisasi_mutasi_sdm_ellipse_dan_propagasi_unit(self):
        # Pegawai 9418199Z saat ini di "UP Gresik". Mutasikan ke "UP Paiton" lewat file Ellipse 15 kolom.
        ellipse_headers = [
            "NO", "NID", "NAMA", "POSISI", "DIREKTORAT", "SUBDIT", "UNIT",
            "KODEPOSISI", "TGL MUTASI", "JENJANG", "KLASIFIKASI", "FUNGSI",
            "EMAIL", "STATUS", "UNITKET",
        ]
        xlsx_ellipse = make_xlsx_bytes(ellipse_headers, [[
            1, "9418199Z", "Budi Santoso KTL", "SPV SENIOR HAR LISTRIK",
            "DIREKTORAT OPERASI", "SUBDIT PEMELIHARAAN", "UPPAITON",
            "POS-991", "2026-03-01", "SUPERVISORI ATAS", "TEKNIK", "PEMELIHARAAN",
            "budi.santoso@plnnusantarapower.co.id", "AKTIF", "UP Paiton",
        ]])

        # 1) Dry-run preview
        r_dry = self.client.post(
            "/api/pegawai/sync-ellipse?dry_run=true",
            files={"file": ("Data_Pegawai_Ellipse.xlsx", xlsx_ellipse, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=self.admin_headers,
        )
        self.assertEqual(r_dry.status_code, 200, r_dry.text)
        self.assertEqual(r_dry.json()["updated_unit_count"], 1)

        # Pastikan belum berubah saat dry-run
        certs_before = self.client.get("/api/sertifikasi?nid=9418199Z", headers=self.admin_headers).json()["data"]
        self.assertEqual(certs_before[0]["unit_kerja"], "UP Gresik")

        # 2) Commit sinkronisasi Ellipse
        r_commit = self.client.post(
            "/api/pegawai/sync-ellipse?dry_run=false",
            files={"file": ("Data_Pegawai_Ellipse.xlsx", xlsx_ellipse, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=self.admin_headers,
        )
        self.assertEqual(r_commit.status_code, 200, r_commit.text)
        self.assertEqual(r_commit.json()["updated_unit_count"], 1)

        # Pastikan seluruh sertifikat milik 9418199Z otomatis berpindah ke "UP Paiton"
        certs_after = self.client.get("/api/sertifikasi?nid=9418199Z", headers=self.admin_headers).json()["data"]
        self.assertTrue(all(c["unit_kerja"] == "UP Paiton" for c in certs_after))
        self.assertTrue(all(c["jabatan"] == "SPV SENIOR HAR LISTRIK" for c in certs_after))

        # 3) Uji normalisasi URL Google Spreadsheet & sync-config endpoint
        csv_url = normalize_google_sheet_csv_url("https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz/edit#gid=12345")
        self.assertEqual(csv_url, "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz/export?format=csv&gid=12345")

        r_cfg = self.client.put(
            "/api/pegawai/sync-config",
            json={"sheet_url": "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz/edit#gid=0", "auto_sync_enabled": True},
            headers=self.admin_headers,
        )
        self.assertEqual(r_cfg.status_code, 200)
        self.assertIn("export?format=csv", r_cfg.json()["config"]["sheet_csv_url"])

    def test_07_pencarian_katalog_ftp_synology_dan_ui_fase4(self):
        r_sum = self.client.get("/api/ftp-catalog/summary", headers=self.admin_headers)
        self.assertEqual(r_sum.status_code, 200)
        self.assertIn("total_files", r_sum.json())

        r_search = self.client.get("/api/ftp-catalog/search?limit=5", headers=self.admin_headers)
        self.assertEqual(r_search.status_code, 200)
        self.assertIn("results", r_search.json())

        # Verifikasi elemen UI Fase 4 di views/index.html (/monitoring)
        html = self.client.get("/monitoring").text
        for required_id_or_action in (
            'id="nav-pelatihan"',
            'id="sertUnitFilter"',
            'id="sertResourceFilter"',
            'id="latUnitFilter"',
            'data-action="scanEmailCandidates"',
            'data-action="sendEmailRemindersTdc"',
            'data-action="openEllipseSyncModal"',
            'data-action="downloadCertManagerTemplate"',
        ):
            self.assertIn(required_id_or_action, html)

    def test_08_bootstrap_endpoint_terpadu_dan_anti_cold_start(self):
        # 1) Admin akses bootstrap -> seluruh data awal dalam 1 koneksi
        r = self.client.get("/api/bootstrap", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["status"], "success")
        data = body["data"]
        for key in ("master", "pegawai", "sertifikasi", "pelatihan", "riwayat", "dashboard", "jabatan"):
            self.assertIn(key, data)
        self.assertIsInstance(data["master"], list)
        self.assertIsInstance(data["pegawai"], list)
        self.assertIsInstance(data["sertifikasi"], list)
        self.assertIsInstance(data["pelatihan"], list)
        self.assertIsInstance(data["riwayat"], list)
        self.assertIsInstance(data["dashboard"], dict)
        self.assertIsInstance(data["jabatan"], list)

        # 2) Viewer akses bootstrap -> dashboard None, data terisolasi milik sendiri
        viewer_headers = self._login("9510004D", "pln12345")
        r_v = self.client.get("/api/bootstrap", headers=viewer_headers)
        self.assertEqual(r_v.status_code, 200)
        v_data = r_v.json()["data"]
        self.assertIsNone(v_data["dashboard"])
        self.assertEqual(v_data["jabatan"], [])
        self.assertTrue(all(p["nid"] == "9510004D" for p in v_data["pegawai"]))

        # 3) Tanpa autentikasi -> 401 Unauthorized
        r_unauth = self.client.get("/api/bootstrap")
        self.assertEqual(r_unauth.status_code, 401)


if __name__ == "__main__":
    unittest.main(verbosity=2)
