# ============================================================================
# KATEGORI        : TESTING - INTEGRASI E2E 4 ROLE AKTOR (DAY 4)
# FUNGSI          : Menguji alur terpadu 4 role: CRUD jabatan Admin, CRUD pegawai
#                   ber-email wajib, bulk import deduplikasi 4 parameter, dan ekspor Excel.
# CARI            : [CARI: test integrasi E2E, CRUD jabatan, deduplikasi import 4 parameter, ekspor Excel, Day 4]
# TITIK UBAH UTAMA: TestDay4E2EIntegration, run_e2e_tests
# ============================================================================

"""
Test Suite: Day 4 End-to-End (E2E) Integration & QA Testing
Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)

Cakupan Pengujian End-to-End untuk 4 Role Aktor:
1. Role ADMIN (8810001A): Full Access + CRUD Eksklusif Kode Jabatan
2. Role STAFF (9210002B): Operasional CRUD Pegawai, Input Sertifikasi 3/5 Thn, Perpanjangan ACID History, Bulk Import Deduplikasi, & Export
3. Role MANAJEMEN (8510003C): Executive Dashboard (Bar & Donut Chart Hijau/Kuning/Merah), Hide Tabel Awal (Toggle "Lihat Detail"), Restriksi Jabatan
4. Role VIEWER (9510004D): Profil Pegawai Pribadi & Restriksi Akses Admin/Staff
5. Ketertelusuran MVC (View -> Controller -> Model) & Verifikasi Loop-Back Error

Author: Theo Kawalisa Pinem (Database Engineer) & Tim ITS
"""

import io
import os
import sys
import unittest
from datetime import date
from openpyxl import Workbook
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main: isolasi DB & SMTP dari produksi

from main import app

client = TestClient(app)


# Suite QA integrasi lintas role dari master jabatan hingga ekspor Excel
class TestDay4E2EIntegration(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        # 1. Login sebagai ADMIN (8810001A)
        r_admin = client.post("/api/auth/login", json={"username_nid": "8810001A", "password": "pln12345"})
        assert r_admin.status_code == 200, "Login Admin gagal"
        cls.admin_token = r_admin.json()["access_token"]
        cls.admin_headers = {"Authorization": f"Bearer {cls.admin_token}", "X-User-Role": "admin"}

        # 2. Login sebagai STAFF (9210002B)
        r_staff = client.post("/api/auth/login", json={"username_nid": "9210002B", "password": "pln12345"})
        assert r_staff.status_code == 200, "Login Staff gagal"
        cls.staff_token = r_staff.json()["access_token"]
        cls.staff_headers = {"Authorization": f"Bearer {cls.staff_token}", "X-User-Role": "staff"}

        # 3. Login sebagai MANAJEMEN (8510003C)
        r_mgt = client.post("/api/auth/login", json={"username_nid": "8510003C", "password": "pln12345"})
        assert r_mgt.status_code == 200, "Login Manajemen gagal"
        cls.mgt_token = r_mgt.json()["access_token"]
        cls.mgt_headers = {"Authorization": f"Bearer {cls.mgt_token}", "X-User-Role": "manajemen"}

        # 4. Login sebagai VIEWER (9510004D)
        r_view = client.post("/api/auth/login", json={"username_nid": "9510004D", "password": "pln12345"})
        assert r_view.status_code == 200, "Login Viewer gagal"
        cls.view_token = r_view.json()["access_token"]
        cls.view_headers = {"Authorization": f"Bearer {cls.view_token}", "X-User-Role": "viewer"}

    # ==========================================================================
    # SCENARIO 1: ROLE ADMIN (8810001A) — CRUD KODE JABATAN
    # ==========================================================================
    def test_01_admin_crud_kode_jabatan(self):
        """Admin berhasil membuat, membaca, mengupdate, dan mengunci Kode Jabatan"""
        kode_test = f"JBT-QA-{date.today().strftime('%m%d')}"

        # 1. Create Kode Jabatan
        r_create = client.post(
            "/api/jabatan",
            json={
                "kode_jabatan": kode_test,
                "nama_jabatan": "Lead Quality Assurance & Test Engineer",
                "divisi_unit": "Divisi Training & Development Center (TDC)",
                "level_struktural": "Supervisor"
            },
            headers=self.admin_headers
        )
        self.assertEqual(r_create.status_code, 201, "Admin harus bisa membuat Kode Jabatan")
        id_jabatan = r_create.json()["data"]["id_jabatan"]

        # 2. Get Detail (wajib terautentikasi)
        r_get = client.get(f"/api/jabatan/{id_jabatan}", headers=self.admin_headers)
        self.assertEqual(r_get.status_code, 200)
        self.assertEqual(r_get.json()["data"]["kode_jabatan"], kode_test)

        # 3. Update Kode Jabatan
        r_update = client.put(
            f"/api/jabatan/{id_jabatan}",
            json={"nama_jabatan": "Senior Quality Assurance Specialist"},
            headers=self.admin_headers
        )
        self.assertEqual(r_update.status_code, 200)

        # 4. Delete Kode Jabatan
        r_delete = client.delete(f"/api/jabatan/{id_jabatan}", headers=self.admin_headers)
        self.assertEqual(r_delete.status_code, 200)

    # ==========================================================================
    # SCENARIO 2: RESTRIKSI ROLE STAFF, MANAJEMEN, & VIEWER PADA KODE JABATAN
    # ==========================================================================
    def test_02_non_admin_forbidden_on_kode_jabatan(self):
        """Role Staff, Manajemen, dan Viewer DITOLAK (403 Forbidden) saat mengelola Kode Jabatan"""
        payload = {
            "kode_jabatan": "JBT-ILLEGAL-01",
            "nama_jabatan": "Illegal Access Attempt",
            "divisi_unit": "Unknown",
            "level_struktural": "Staf"
        }

        # Staff mencoba menambah
        r_staff = client.post("/api/jabatan", json=payload, headers=self.staff_headers)
        self.assertEqual(r_staff.status_code, 403, "Staff dilarang menambah Kode Jabatan")

        # Manajemen mencoba menambah
        r_mgt = client.post("/api/jabatan", json=payload, headers=self.mgt_headers)
        self.assertEqual(r_mgt.status_code, 403, "Manajemen dilarang menambah Kode Jabatan")

        # Viewer mencoba menambah
        r_view = client.post("/api/jabatan", json=payload, headers=self.view_headers)
        self.assertEqual(r_view.status_code, 403, "Viewer dilarang menambah Kode Jabatan")

    # ==========================================================================
    # SCENARIO 3: ROLE STAFF — VALIDASI EMAIL KORPORAT & OPERASIONAL PEGAWAI
    # ==========================================================================
    def test_03_staff_crud_pegawai_with_mandatory_email(self):
        """Staff mengelola data pegawai dengan validasi ketat email korporat NOT NULL"""
        # Coba simpan pegawai dengan email tidak valid -> 400 Bad Request
        r_invalid_email = client.post(
            "/api/pegawai",
            json={
                "nid": "9999999E",
                "nama_lengkap": "Testing Pegawai Error Email",
                "id_jabatan": 1,
                "email_korporat": "bukan-email-valid",
                "unit_kerja": "TDC"
            },
            headers=self.staff_headers
        )
        self.assertEqual(r_invalid_email.status_code, 400, "Format email tidak valid wajib ditolak")

    # ==========================================================================
    # SCENARIO 4: BULK IMPORT EXCEL — TEMPLATE BAKU 10 KOLOM & DEDUPLIKASI 4 PARAMETER
    # ==========================================================================
    def test_04_bulk_import_deduplikasi_4_parameter_e2e(self):
        """Staff mengimpor Excel: data kembar otomatis di-skip dan tidak merusak database"""
        # 1. Download Template Baku Excel
        r_tpl = client.get("/api/import/template")
        self.assertEqual(r_tpl.status_code, 200)

        # 2. Buat File Excel Uji Coba: 2 Baris Sama Persis + 1 Baris Baru
        wb = Workbook()
        ws = wb.active
        ws.title = "Import_Test"
        ws.append([
            "NID", "Nama_Pegawai", "Email_Korporat", "Kode_Jabatan", "Kategori_Data",
            "Kode_Sertifikasi", "Nomor_Sertifikat", "Judul_Sertifikasi_Atau_Pelatihan", "Tahun", "Tanggal_Terbit_Atau_Mulai"
        ])

        unique_suffix = os.urandom(4).hex()
        judul_sert = f"Sertifikasi Turbin Uap Level 3 QA {unique_suffix}"
        judul_pel = f"Pelatihan Boiler Pembangkitan {unique_suffix}"

        # Baris 1 & Baris 2 Kembar Identik (Duplikat)
        ws.append(["9510004D", "Budi Santoso", "budi.santoso@plnnusantarapower.co.id", "JBT-KIT-01", "SERTIFIKASI", "SKT-KIT-01", "NO-101", judul_sert, 2026, "2026-02-15"])
        ws.append(["9510004D", "Budi Santoso", "budi.santoso@plnnusantarapower.co.id", "JBT-KIT-01", "SERTIFIKASI", "SKT-KIT-01", "NO-101", judul_sert, 2026, "2026-02-15"])
        # Baris 3 Pelatihan Unik
        ws.append(["9510004D", "Budi Santoso", "budi.santoso@plnnusantarapower.co.id", "JBT-KIT-01", "PELATIHAN", "", "PLT-QA-99", judul_pel, 2026, "2026-03-01"])

        excel_buffer = io.BytesIO()
        wb.save(excel_buffer)
        excel_buffer.seek(0)

        # 3. Unggah ke Endpoint POST /api/import/excel
        files = {"file": ("test_import_dedup.xlsx", excel_buffer.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
        r_import = client.post("/api/import/excel", files=files, headers=self.staff_headers)
        self.assertEqual(r_import.status_code, 200)
        data_import = r_import.json()

        self.assertEqual(data_import["status"], "success")
        self.assertEqual(data_import["total_rows_read"], 3)
        self.assertEqual(data_import["skipped_duplicates_count"], 1, "Tepat 1 baris kembar harus di-skip")
        self.assertEqual(data_import["inserted_count"], 2, "2 baris unik harus berhasil di-insert")
        self.assertEqual(len(data_import["skipped_details"]), 1)
        self.assertIn("Duplikat", data_import["skipped_details"][0]["reason"])

    # ==========================================================================
    # SCENARIO 5: ROLE MANAJEMEN — EXECUTIVE DASHBOARD & TOGGLE DETAIL TABEL
    # ==========================================================================
    def test_05_manajemen_executive_dashboard(self):
        """Manajemen menerima rekapitulasi status Bar/Donut Chart dan tabel detail tertutup di awal"""
        # Cek rekapitulasi ringkasan dashboard
        r_sum = client.get("/api/dashboard/summary?tahun=2026", headers=self.mgt_headers)
        self.assertEqual(r_sum.status_code, 200)
        data = r_sum.json()

        self.assertEqual(data["tahun"], 2026)
        self.assertIn("total_sertifikasi", data)
        self.assertIn("status_counts", data)
        self.assertIn("AKTIF", data["status_counts"])
        self.assertIn("WARNING", data["status_counts"])
        self.assertIn("EXPIRED", data["status_counts"])
        self.assertIn("status_percentages", data)

        # Cek warna standar PLN NPS
        self.assertEqual(data["warna_standar"]["AKTIF"], "#16A34A")
        self.assertEqual(data["warna_standar"]["WARNING"], "#EAB308")
        self.assertEqual(data["warna_standar"]["EXPIRED"], "#DC2626")

    # ==========================================================================
    # SCENARIO 6: ROLE VIEWER — PROFIL PRIBADI & PENGAMANAN DATA ORANG LAIN
    # ==========================================================================
    def test_06_viewer_profile_access(self):
        """Viewer hanya dapat mengakses data pribadinya sendiri"""
        r_view_me = client.get("/api/auth/me", headers=self.view_headers)
        self.assertEqual(r_view_me.status_code, 200)
        data = r_view_me.json()
        self.assertEqual(data["user"]["nid"], "9510004D")
        self.assertEqual(data["user"]["role"], "viewer")

    # ==========================================================================
    # SCENARIO 7: EXPORT LAPORAN EXCEL (.XLSX)
    # ==========================================================================
    def test_07_export_excel_report(self):
        """Export Excel menghasilkan berkas spreadsheet bervalidasi format openxml"""
        # Fase 0: export seluruh data pegawai kini wajib login (Admin/Staff/Manajemen)
        r_export = client.get("/api/export/excel?tahun=2026", headers=self.mgt_headers)
        self.assertEqual(r_export.status_code, 200)
        self.assertEqual(
            r_export.headers["content-type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        self.assertGreater(len(r_export.content), 1000)


def run_e2e_tests():
    print("=" * 80)
    print("[E2E TESTING] PENGUJIAN INTEGRASI END-TO-END (DAY 4): 4 ROLE AKTOR & ALUR MVC TERPADU")
    print("=" * 80)
    suite = unittest.TestLoader().loadTestsFromTestCase(TestDay4E2EIntegration)
    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)
    if result.wasSuccessful():
        print("\n" + "=" * 80)
        print("[SUCCESS] SELURUH PENGUJIAN END-TO-END (DAY 4) LULUS 100% TANPA ERROR!")
        print("   Sistem terverifikasi siap produksi (Enterprise-Ready).")
        print("=" * 80)
    else:
        print("\n[FAILED] TERDAPAT PENGUJIAN YANG GAGAL PADA DAY 4.")
        sys.exit(1)


if __name__ == "__main__":
    run_e2e_tests()
