# ============================================================================
# KATEGORI        : TESTING - KEAMANAN & 7 FIX KRITIS (FASE 0)
# FUNGSI          : Memverifikasi pagar RBAC/JWT/cron/DB-viewer, anti-enumerasi
#                   login, serta 7 fix ledger pada jalur database nyata.
# CARI            : [CARI: test fase 0, 7 fix ledger, cron secret, database viewer RBAC, jalur DB nyata]
# TITIK UBAH UTAMA: _login, TestFase0
# ============================================================================

"""
Test Suite Fase 0: Pagar Pengaman Keamanan & 7 Fix Kritis (Hard-Won Fixes Ledger)
Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)

Berbeda dari test lama, seluruh skenario di sini berjalan di jalur DATABASE sungguhan
(bukan list cadangan di memori), sehingga perilaku 7 fix benar-benar terkunci.
Database yang dipakai SELALU database test terisolasi (lihat tests/_isolated_env.py).
"""

import io
import os
import sys
import unittest
import urllib.parse
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

import jwt  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import Workbook  # noqa: E402

from main import app  # noqa: E402
from config.database import SessionLocal  # noqa: E402
from models import Sertifikasi, RiwayatSertifikasi, Pelatihan  # noqa: E402
from services.pdf_storage_service import build_download_filename  # noqa: E402

client = TestClient(app)
PDF_BYTES = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _login(nid: str) -> dict:
    res = client.post("/api/auth/login", json={"username_nid": nid, "password": "pln12345"})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


# Suite regresi 7 fix kritis dan pagar keamanan inti pada sesi DB nyata
class TestFase0(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.admin = _login("8810001A")
        cls.staff = _login("9210002B")
        cls.mgt = _login("8510003C")
        cls.viewer = _login("9510004D")   # Budi Santoso (id_pegawai 4)

    # ------------------------------------------------------------------
    # A. KEAMANAN
    # ------------------------------------------------------------------
    def test_a01_tanpa_token_ditolak_bukan_admin(self):
        for method, url in [("get", "/api/sertifikasi"), ("get", "/api/pegawai"), ("get", "/api/pelatihan"),
                            ("get", "/api/riwayat"), ("post", "/api/sertifikasi/bulk-delete"),
                            ("delete", "/api/pegawai/1"), ("get", "/api/export/excel"),
                            ("post", "/api/import/excel"), ("get", "/api/notifications/email/logs"),
                            ("post", "/api/notifications/email/trigger-scan")]:
            res = getattr(client, method)(url)
            self.assertEqual(res.status_code, 401, f"{method.upper()} {url} harus 401 tanpa token, dapat {res.status_code}")

    def test_a02_header_x_user_role_palsu_tidak_berlaku(self):
        res = client.delete("/api/pegawai/1", headers={"X-User-Role": "admin"})
        self.assertEqual(res.status_code, 401)
        res = client.post("/api/jabatan", json={"kode_jabatan": "X", "nama_jabatan": "X", "divisi_unit": "X"},
                          headers={**self.staff, "X-User-Role": "admin"})
        self.assertEqual(res.status_code, 403)

    def test_a03_token_palsu_dengan_secret_lama_ditolak(self):
        old_secret = "pln-nps-divisi-tdc-enterprise-jwt-secret-key-2026-mvc-secure"
        now = datetime.now(timezone.utc)
        forged = jwt.encode({"sub": "X", "id_user": 1, "id_pegawai": 1, "role": "admin",
                             "exp": int((now + timedelta(hours=1)).timestamp())}, old_secret, algorithm="HS256")
        res = client.get("/api/sertifikasi", headers={"Authorization": f"Bearer {forged}"})
        self.assertEqual(res.status_code, 401)

    def test_a04_viewer_dibatasi_ke_data_sendiri(self):
        self.assertEqual(client.post("/api/pegawai", json={}, headers=self.viewer).status_code, 403)
        peg = client.get("/api/pegawai", headers=self.viewer).json()["data"]
        self.assertTrue(all(p["id_pegawai"] == 4 for p in peg))
        self.assertEqual(client.get("/api/pegawai/1", headers=self.viewer).status_code, 403)
        sert = client.get("/api/sertifikasi", headers=self.viewer).json()["data"]
        self.assertTrue(all(s["id_pegawai"] == 4 for s in sert))
        # Sertifikat ID 3 milik Sekar (id_pegawai 2) -> Viewer Budi dilarang
        self.assertEqual(client.get("/api/sertifikasi/3/riwayat", headers=self.viewer).status_code, 403)
        self.assertEqual(client.get("/api/sertifikasi/3/download-pdf", headers=self.viewer).status_code, 403)

    def test_a05_database_explorer_khusus_admin_dan_read_only(self):
        # Default (ENABLE_DB_VIEWER tidak aktif) -> seluruh endpoint DB Viewer diblokir 404 untuk Admin
        self.assertEqual(client.get("/api/database/table/users").status_code, 401)
        self.assertEqual(client.get("/api/database/table/users", headers=self.staff).status_code, 403)
        self.assertEqual(client.get("/api/database/table/users", headers=self.admin).status_code, 404)

        saved_flag = os.environ.get("ENABLE_DB_VIEWER")
        os.environ["ENABLE_DB_VIEWER"] = "1"
        try:
            res = client.get("/api/database/table/users", headers=self.admin)
            self.assertEqual(res.status_code, 200)
            self.assertNotIn("password_hash", res.json()["columns"])

            q = client.post("/api/database/query", json={"query": "SELECT * FROM users"}, headers=self.admin)
            self.assertEqual(q.status_code, 200)
            self.assertNotIn("password_hash", q.json()["columns"])
            for bad in [
                "SELECT 1; DELETE FROM users",
                "DELETE FROM users",
                "UPDATE users SET role='admin'",
                "SELECT password_hash AS x FROM users",
                "SELECT * FROM sys_security_state",
            ]:
                r = client.post("/api/database/query", json={"query": bad}, headers=self.admin)
                self.assertEqual(r.status_code, 400, bad)
        finally:
            if saved_flag is None:
                os.environ.pop("ENABLE_DB_VIEWER", None)
            else:
                os.environ["ENABLE_DB_VIEWER"] = saved_flag
        db = SessionLocal()
        try:
            from models import User
            self.assertGreaterEqual(db.query(User).count(), 4)
        finally:
            db.close()

    def test_a06_cron_wajib_secret_dan_tidak_force_resend(self):
        self.assertEqual(client.get("/api/notifications/email/cron-daily").status_code, 401)
        self.assertEqual(client.get("/api/notifications/email/cron-daily",
                                    headers={"Authorization": "Bearer salah"}).status_code, 401)
        ok = client.get("/api/notifications/email/cron-daily",
                        headers={"Authorization": f"Bearer {os.environ['CRON_SECRET']}"})
        self.assertEqual(ok.status_code, 200)
        again = client.get("/api/notifications/email/cron-daily",
                           headers={"Authorization": f"Bearer {os.environ['CRON_SECRET']}"}).json()
        self.assertEqual(again["result"]["emails_triggered_count"], 0, "Cron kedua tidak boleh mengirim ulang")

    def test_a07_pesan_login_tidak_membocorkan_keberadaan_nid(self):
        r1 = client.post("/api/auth/login", json={"username_nid": "TIDAKADA99", "password": "x12345678"})
        r2 = client.post("/api/auth/login", json={"username_nid": "8810001A", "password": "salah-total"})
        self.assertEqual(r1.status_code, 401)
        self.assertEqual(r2.status_code, 401)
        self.assertEqual(r1.json()["detail"]["message"], r2.json()["detail"]["message"])
        self.assertEqual(r1.json()["detail"]["error_code"], "INVALID_CREDENTIALS")
        self.assertEqual(r1.json()["detail"]["error_code"], r2.json()["detail"]["error_code"])

    def test_a08_produksi_memblokir_password_bawaan_dan_wajib_jwt_secret(self):
        saved = os.environ.get("VERCEL_ENV", "")
        os.environ["VERCEL_ENV"] = "production"
        try:
            r = client.post("/api/auth/login", json={"username_nid": "8810001A", "password": "pln12345"})
            self.assertEqual(r.status_code, 403)
            self.assertEqual(r.json()["detail"]["error_code"], "DEFAULT_PASSWORD_BLOCKED")
            secret = os.environ.pop("JWT_SECRET_KEY")
            try:
                r = client.get("/api/sertifikasi", headers=self.admin)
                self.assertEqual(r.status_code, 503)
            finally:
                os.environ["JWT_SECRET_KEY"] = secret
        finally:
            os.environ["VERCEL_ENV"] = saved

    # ------------------------------------------------------------------
    # B. LEDGER 7 FIX (JALUR DATABASE)
    # ------------------------------------------------------------------
    def test_b1_fix1_data_tersimpan_di_db_dan_tanpa_dummy(self):
        # Pegawai baru tanpa sertifikat -> daftar KOSONG, bukan data dummy
        r = client.post("/api/pegawai", headers=self.staff, json={
            "nid": "7700001Z", "nama_lengkap": "Pegawai Tanpa Sertifikat", "id_jabatan": 1,
            "email_korporat": "tanpa.sertifikat@plnnusantarapower.co.id", "unit_kerja": "TDC"})
        self.assertEqual(r.status_code, 201, r.text)
        idp = r.json()["data"]["id_pegawai"]
        rows = client.get(f"/api/sertifikasi?id_pegawai={idp}", headers=self.staff).json()["data"]
        self.assertEqual(rows, [], "Tidak boleh ada data dummy untuk pegawai tanpa sertifikat")

    def test_b2_fix2_fix4_simpan_sertifikat_upload_dan_unduh_dengan_nama_baku(self):
        r = client.post("/api/sertifikasi", headers=self.staff, json={
            "id_pegawai": 4, "id_jenis_sertifikasi": 3, "nomor_sertifikat": "No. 77/AK3/2026",
            "judul_sertifikasi": "Ahli K3 Umum & Keselamatan (Level 2)", "tahun_sertifikasi": 2026,
            "tgl_terbit": "2026-02-01"})
        self.assertEqual(r.status_code, 200, r.text)
        sid = r.json()["data"]["id_sertifikasi"]
        db = SessionLocal()
        try:
            self.assertIsNotNone(db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == sid).first(),
                                 "Sertifikat wajib benar-benar tersimpan di database")
        finally:
            db.close()

        up = client.post(f"/api/sertifikasi/{sid}/upload-pdf", headers=self.staff,
                         data={"nid": "9510004D", "nama": "Budi Santoso", "kode_sertifikasi": "AK3-UMUM-05",
                               "tahun": "2026", "judul": "Ahli K3 Umum & Keselamatan (Level 2)"},
                         files={"file": ("scan.pdf", PDF_BYTES, "application/pdf")})
        self.assertEqual(up.status_code, 200, up.text)
        expected = "9510004D_Budi_Santoso_Ahli_K3_Umum_Keselamatan_Level_2.pdf"
        self.assertEqual(build_download_filename("9510004D", "Budi Santoso", "Ahli K3 Umum & Keselamatan (Level 2)"), expected)

        item = next(s for s in client.get("/api/sertifikasi", headers=self.staff).json()["data"] if s["id_sertifikasi"] == sid)
        self.assertEqual(item["file_pdf_path"], f"/api/sertifikasi/{sid}/download-pdf")
        self.assertEqual(item["file_name"], expected)

        dl = client.get(f"/api/sertifikasi/{sid}/download-pdf?download=1", headers=self.viewer)
        self.assertEqual(dl.status_code, 200)
        self.assertEqual(dl.content, PDF_BYTES)
        cd = dl.headers["content-disposition"]
        self.assertTrue(cd.startswith("attachment;"))
        self.assertIn(f"filename*=UTF-8''{urllib.parse.quote(expected)}", cd)
        self.assertEqual(client.get(f"/api/sertifikasi/{sid}/download-pdf").status_code, 401, "Unduh wajib login")

    def test_b3_fix3_import_dedup_4_parameter_tanpa_wildcard_palsu(self):
        wb = Workbook()
        ws = wb.active
        ws.append(["NID", "Nama_Pegawai", "Email_Korporat", "Kode_Jabatan", "Kategori_Data", "Kode_Sertifikasi",
                   "Nomor_Sertifikat", "Judul_Sertifikasi_Atau_Pelatihan", "Tahun", "Tanggal_Terbit_Atau_Mulai"])
        row = ["9510004D", "Budi Santoso", "budi.santoso@plnnusantarapower.co.id", "JBT-KIT-01", "SERTIFIKASI",
               "SKT-KIT-01", "IMP-1", "Uji_Wildcard 50% A", 2026, "2026-01-10"]
        ws.append(row)
        ws.append(row)  # kembar persis -> skip
        ws.append(row[:7] + ["UjiXWildcard 50% A"] + row[8:])  # bukan duplikat walau mirip pola wildcard
        buf = io.BytesIO()
        wb.save(buf)
        files = {"file": ("imp.xlsx", buf.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
        res = client.post("/api/import/excel", files=files, headers=self.staff)
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["inserted_count"], 2)
        self.assertEqual(body["skipped_duplicates_count"], 1)
        juduls = [s["judul_sertifikasi"] for s in client.get("/api/sertifikasi", headers=self.staff).json()["data"]]
        self.assertIn("Uji_Wildcard 50% A", juduls)
        self.assertIn("UjiXWildcard 50% A", juduls)

    def test_b4_fix5_perpanjangan_data_hasil_import_mengarsip_riwayat(self):
        sid = next(s["id_sertifikasi"] for s in client.get("/api/sertifikasi", headers=self.staff).json()["data"]
                   if s["judul_sertifikasi"] == "Uji_Wildcard 50% A")
        db = SessionLocal()
        try:
            before = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == sid).first()
            old_nomor, old_exp = before.nomor_sertifikat, before.tgl_expired
        finally:
            db.close()
        res = client.post(f"/api/sertifikasi/{sid}/renew", headers=self.staff, json={
            "nomor_sertifikat_baru": "IMP-1-R1", "tahun_sertifikasi_baru": 2027, "tgl_terbit_baru": "2027-01-10"})
        self.assertEqual(res.status_code, 200, res.text)
        db = SessionLocal()
        try:
            hist = db.query(RiwayatSertifikasi).filter(RiwayatSertifikasi.id_sertifikasi_asal == sid).all()
            self.assertEqual(len(hist), 1)
            self.assertEqual(hist[0].nomor_sertifikat_lama, old_nomor)
            self.assertEqual(hist[0].tgl_expired_lama, old_exp)
            now = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == sid).first()
            self.assertEqual(now.nomor_sertifikat, "IMP-1-R1")
            self.assertEqual(now.tgl_expired, date(2030, 1, 10))
        finally:
            db.close()
        riw = client.get(f"/api/sertifikasi/{sid}/riwayat", headers=self.staff).json()
        self.assertEqual(riw["total_history"], 1)
        # Sertifikat yang tidak ada -> 404 jujur, bukan sukses palsu
        self.assertEqual(client.post("/api/sertifikasi/999999/renew", headers=self.staff, json={
            "nomor_sertifikat_baru": "X", "tahun_sertifikasi_baru": 2027, "tgl_terbit_baru": "2027-01-01"}).status_code, 404)

    def test_b5_fix6_pelatihan_selalu_non_expired(self):
        r = client.post("/api/pelatihan", headers=self.staff, json={
            "id_pegawai": 4, "judul_pelatihan": "Pelatihan Fase0 Non Expired", "tahun_pelaksanaan": 2026})
        self.assertEqual(r.status_code, 200, r.text)
        pid = r.json()["data"]["id_pelatihan"]
        db = SessionLocal()
        try:
            self.assertEqual(db.query(Pelatihan).filter(Pelatihan.id_pelatihan == pid).first().is_non_expired, 1)
        finally:
            db.close()
        item = next(p for p in client.get("/api/pelatihan", headers=self.viewer).json()["data"] if p["id_pelatihan"] == pid)
        self.assertEqual(item["status_masa_berlaku"], "NON-EXPIRED")
        # Upload bukti PDF pelatihan -> path tersimpan (dulu tidak pernah diperbarui)
        up = client.post(f"/api/pelatihan/{pid}/upload-pdf", headers=self.staff,
                         files={"file": ("bukti.pdf", PDF_BYTES, "application/pdf")})
        self.assertEqual(up.status_code, 200, up.text)
        item = next(p for p in client.get("/api/pelatihan", headers=self.staff).json()["data"] if p["id_pelatihan"] == pid)
        self.assertEqual(item["file_pdf_path"], f"/api/pelatihan/{pid}/download-pdf")
        self.assertEqual(item["file_name"], "9510004D_Budi_Santoso_Pelatihan_Fase0_Non_Expired.pdf")

    def test_b6_fix5_scan_pdf_lama_tidak_tertimpa_saat_perpanjangan(self):
        r = client.post("/api/sertifikasi", headers=self.staff, json={
            "id_pegawai": 2, "id_jenis_sertifikasi": 1, "nomor_sertifikat": "OLD-1",
            "judul_sertifikasi": "Turbin Uap Fase0", "tahun_sertifikasi": 2023, "tgl_terbit": "2023-03-01"})
        sid = r.json()["data"]["id_sertifikasi"]
        pdf_lama = PDF_BYTES + b"% periode-lama\n"
        pdf_baru = PDF_BYTES + b"% periode-baru\n"
        form = {"nid": "9210002B", "nama": "Sekar Ayu Ningrum", "kode_sertifikasi": "SKT-KIT-01", "tahun": "2023", "judul": "Turbin Uap Fase0"}
        self.assertEqual(client.post(f"/api/sertifikasi/{sid}/upload-pdf", headers=self.staff, data=form,
                                     files={"file": ("a.pdf", pdf_lama, "application/pdf")}).status_code, 200)
        ren = client.post(f"/api/sertifikasi/{sid}/renew", headers=self.staff, json={
            "nomor_sertifikat_baru": "NEW-1", "tahun_sertifikasi_baru": 2026, "tgl_terbit_baru": "2026-03-01"})
        self.assertEqual(ren.status_code, 200, ren.text)
        id_riw = ren.json()["archived_history"]["id_riwayat"]
        self.assertEqual(ren.json()["archived_history"]["file_pdf_lama_path"], f"/api/riwayat/{id_riw}/download-pdf")
        # Sebelum PDF baru diunggah, periode baru jujur "belum ada scan"
        self.assertEqual(client.get(f"/api/sertifikasi/{sid}/download-pdf", headers=self.staff).status_code, 404)
        self.assertEqual(client.post(f"/api/sertifikasi/{sid}/upload-pdf", headers=self.staff, data=form,
                                     files={"file": ("b.pdf", pdf_baru, "application/pdf")}).status_code, 200)
        self.assertEqual(client.get(f"/api/sertifikasi/{sid}/download-pdf", headers=self.staff).content, pdf_baru)
        arsip = client.get(f"/api/riwayat/{id_riw}/download-pdf?download=1", headers=self.staff)
        self.assertEqual(arsip.status_code, 200)
        self.assertEqual(arsip.content, pdf_lama, "Scan PDF periode lama wajib tetap utuh")
        self.assertIn("9210002B_Sekar_Ayu_Ningrum_Turbin_Uap_Fase0.pdf", arsip.headers["content-disposition"])
        # Viewer lain (Budi) tidak boleh mengunduh arsip milik Sekar
        self.assertEqual(client.get(f"/api/riwayat/{id_riw}/download-pdf", headers=self.viewer).status_code, 403)


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=2).result
    sys.exit(0 if result.wasSuccessful() else 1)
