# ============================================================================
# KATEGORI        : TESTING - HARDENING BACKEND, PDF & IMPORT (FASE 3)
# FUNGSI          : Menguji PDF berversi <= 500 KB, rollback perpanjangan mundur,
#                   bulk import dry-run & validasi baris, pagination, soft-delete, dan audit.
# CARI            : [CARI: test fase 3, optimasi PDF 500KB, import dry-run, soft delete pegawai, audit log]
# TITIK UBAH UTAMA: _xlsx, _big_scan_pdf, TestFase3
# ============================================================================

"""
Test Suite Fase 3: Backend Hardening
- Dokumen PDF berversi (BYTEA) + optimasi ≤ 500 KB + tidak pernah tertimpa saat perpanjangan
- Endpoint multipart satu transaksi (sertifikat+PDF, perpanjangan+PDF)
- Bulk import: dry-run, error per baris, perpanjangan & arsip otomatis, anti-duplikat
- Pagination/filter server, dashboard GROUP BY, soft delete pegawai, audit log persisten
- Rate limit login, cek role/aktif/password per request
- Migrasi Alembic dari skema lama (PDF base64) ke tabel dokumen
Berjalan di database test terisolasi (tests/_isolated_env.py).
"""
import io
import os
import sys
import unittest
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import Workbook  # noqa: E402

from main import app  # noqa: E402
from config.database import SessionLocal  # noqa: E402
from config.timeutil import today_wib  # noqa: E402

client = TestClient(app)
HEAD = ["NID", "Nama_Pegawai", "Email_Korporat", "Kode_Jabatan", "Kategori_Data", "Kode_Sertifikasi",
        "Nomor_Sertifikat", "Judul_Sertifikasi_Atau_Pelatihan", "Tahun", "Tanggal_Terbit_Atau_Mulai"]


def _login(nid, pw="pln12345"):
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _xlsx(rows, head=HEAD):
    wb = Workbook()
    ws = wb.active
    ws.append(head)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _import(headers, rows, dry=False, head=HEAD):
    files = {"file": ("uji.xlsx", _xlsx(rows, head), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    return client.post(f"/api/import/excel?dry_run={'true' if dry else 'false'}", files=files, headers=headers)


def _small_pdf(tag: str) -> bytes:
    return b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%" + tag.encode() + b"\n%%EOF\n"


def _big_scan_pdf() -> bytes:
    """PDF hasil 'scan' realistis (gambar 300 DPI) > 1 MB."""
    import random
    import pymupdf
    from PIL import Image, ImageDraw
    random.seed(7)
    img = Image.new("RGB", (2480, 3508), (248, 246, 238))
    d = ImageDraw.Draw(img)
    for _ in range(90000):
        x, y = random.randrange(2480), random.randrange(3508)
        c = random.randint(150, 250)
        d.point((x, y), (c, c, c))
    for i in range(40):
        d.rectangle([200, 300 + i * 70, 2200, 330 + i * 70], fill=(30, 30, 30))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=96)
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(page.rect, stream=buf.getvalue())
    return doc.tobytes()


# Suite hardening backend untuk PDF berversi, import transaksional, soft-delete, dan audit
class TestFase3(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.admin = _login("8810001A")
        cls.staff = _login("9210002B")
        cls.mgt = _login("8510003C")
        cls.viewer = _login("9510004D")

    # ------------------------------------------------------------------ PDF berversi
    def test_01_pdf_kecil_disimpan_identik_dan_versi_tidak_tertimpa(self):
        r = client.post("/api/sertifikasi/with-pdf", headers=self.staff, data={
            "id_pegawai": "4", "id_jenis_sertifikasi": "1", "nomor_sertifikat": "F3-V1",
            "tahun_sertifikasi": "2023", "tgl_terbit": "2023-06-01", "judul_sertifikasi": "Uji Versi Dokumen"},
            files={"file": ("a.pdf", _small_pdf("v1"), "application/pdf")})
        self.assertEqual(r.status_code, 200, r.text)
        sid = r.json()["data"]["id_sertifikasi"]
        self.assertTrue(r.json()["data"]["pdf_tersimpan"])
        self.assertEqual(client.get(f"/api/sertifikasi/{sid}/download-pdf", headers=self.staff).content, _small_pdf("v1"))

        # Duplikat [Pegawai + Judul + Tahun] ditolak (dulu ditimpa diam-diam)
        dup = client.post("/api/sertifikasi", headers=self.staff, json={
            "id_pegawai": 4, "id_jenis_sertifikasi": 1, "nomor_sertifikat": "LAIN", "judul_sertifikasi": "uji versi dokumen",
            "tahun_sertifikasi": 2023, "tgl_terbit": "2023-06-01"})
        self.assertEqual(dup.status_code, 409)

        # Ganti scan pada periode yang sama -> versi lama (yatim) dihapus, versi baru aktif
        up = client.post(f"/api/sertifikasi/{sid}/upload-pdf", headers=self.staff,
                         files={"file": ("b.pdf", _small_pdf("v2"), "application/pdf")})
        self.assertEqual(up.status_code, 200, up.text)
        db = SessionLocal()
        try:
            from models import Dokumen
            self.assertEqual(db.query(Dokumen).filter(Dokumen.kategori == "sertifikasi", Dokumen.ref_id == sid).count(), 1)
        finally:
            db.close()

        # Perpanjangan + PDF baru dalam satu transaksi
        ren = client.post(f"/api/sertifikasi/{sid}/renew-with-pdf", headers=self.staff, data={
            "nomor_sertifikat_baru": "F3-V3", "tgl_terbit_baru": "2026-06-01"},
            files={"file": ("c.pdf", _small_pdf("v3"), "application/pdf")})
        self.assertEqual(ren.status_code, 200, ren.text)
        body = ren.json()
        self.assertEqual(body["updated_sertifikasi"]["perpanjangan_ke"], 1)
        self.assertTrue(body["pdf_tersimpan"])
        rid = body["archived_history"]["id_riwayat"]
        self.assertEqual(client.get(f"/api/sertifikasi/{sid}/download-pdf", headers=self.staff).content, _small_pdf("v3"))
        self.assertEqual(client.get(f"/api/riwayat/{rid}/download-pdf", headers=self.staff).content, _small_pdf("v2"),
                         "Scan periode lama wajib tetap utuh")
        # Viewer pemilik boleh mengunduh arsipnya sendiri
        self.assertEqual(client.get(f"/api/riwayat/{rid}/download-pdf", headers=self.viewer).status_code, 200)

    def test_02_perpanjangan_tanggal_mundur_ditolak_dan_rollback(self):
        sid = next(s["id_sertifikasi"] for s in client.get("/api/sertifikasi?q=Uji Versi Dokumen", headers=self.staff).json()["data"])
        before = client.get(f"/api/sertifikasi/{sid}/riwayat", headers=self.staff).json()["total_history"]
        bad = client.post(f"/api/sertifikasi/{sid}/renew-with-pdf", headers=self.staff, data={
            "nomor_sertifikat_baru": "MUNDUR", "tgl_terbit_baru": "2020-01-01"},
            files={"file": ("d.pdf", _small_pdf("x"), "application/pdf")})
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(client.get(f"/api/sertifikasi/{sid}/riwayat", headers=self.staff).json()["total_history"], before)
        nope = client.post(f"/api/sertifikasi/{sid}/renew-with-pdf", headers=self.staff, data={
            "nomor_sertifikat_baru": "X", "tgl_terbit_baru": "2027-01-01"},
            files={"file": ("e.txt", b"bukan pdf", "application/pdf")})
        self.assertEqual(nope.status_code, 400)

    def test_03_pdf_besar_dioptimalkan_maks_500kb_dan_tetap_valid(self):
        import pymupdf
        big = _big_scan_pdf()
        self.assertGreater(len(big), 600 * 1024)
        r = client.post("/api/sertifikasi", headers=self.staff, json={
            "id_pegawai": 2, "id_jenis_sertifikasi": 3, "nomor_sertifikat": "BIG-1", "judul_sertifikasi": "Uji Kompresi",
            "tahun_sertifikasi": 2024, "tgl_terbit": "2024-02-02"})
        sid = r.json()["data"]["id_sertifikasi"]
        up = client.post(f"/api/sertifikasi/{sid}/upload-pdf", headers=self.staff,
                         files={"file": ("scan.pdf", big, "application/pdf")})
        self.assertEqual(up.status_code, 200, up.text)
        meta = up.json()["storage"]
        self.assertLessEqual(meta["ukuran"], 500 * 1024)
        self.assertEqual(meta["ukuran_asli"], len(big))
        stored = client.get(f"/api/sertifikasi/{sid}/download-pdf", headers=self.staff).content
        doc = pymupdf.open(stream=stored, filetype="pdf")
        self.assertEqual(doc.page_count, 1)
        self.assertGreaterEqual(doc[0].get_images()[0][2], 1000, "Resolusi gambar tetap terbaca (≥ ~120 DPI)")
        stat = client.get("/api/dokumen/statistik", headers=self.admin).json()["data"]
        self.assertGreaterEqual(stat["jumlah_berkas"], 2)

    def test_03b_unggah_pdf_berdasarkan_nama_berkas(self):
        r = client.post("/api/sertifikasi", headers=self.staff, json={
            "id_pegawai": 4, "id_jenis_sertifikasi": 2, "nomor_sertifikat": "NM-1", "judul_sertifikasi": "Uji Nama & Berkas (Level 1)",
            "tahun_sertifikasi": 2025, "tgl_terbit": "2025-01-05"})
        sid = r.json()["data"]["id_sertifikasi"]
        nama = "9510004D_Budi_Santoso_Uji_Nama_Berkas_Level_1.pdf"
        up = client.post("/api/dokumen/unggah-berdasarkan-nama", headers=self.staff,
                         files={"file": (nama, _small_pdf("nm"), "application/pdf")})
        self.assertEqual(up.status_code, 200, up.text)
        self.assertEqual((up.json()["jenis"], up.json()["id"]), ("sertifikasi", sid))
        again = client.post("/api/dokumen/unggah-berdasarkan-nama", headers=self.staff,
                            files={"file": (nama, _small_pdf("nm2"), "application/pdf")})
        self.assertEqual(again.status_code, 409, "Tidak menimpa tanpa persetujuan")
        timpa = client.post("/api/dokumen/unggah-berdasarkan-nama?timpa=true", headers=self.staff,
                            files={"file": (nama, _small_pdf("nm2"), "application/pdf")})
        self.assertEqual(timpa.status_code, 200)
        miss = client.post("/api/dokumen/unggah-berdasarkan-nama", headers=self.staff,
                           files={"file": ("9510004D_Budi_Santoso_Judul_Tidak_Ada.pdf", _small_pdf("x"), "application/pdf")})
        self.assertEqual(miss.status_code, 404)
        self.assertIn(nama, miss.json()["detail"]["kandidat"])

    # ------------------------------------------------------------------ Bulk import
    def test_04_import_dry_run_tidak_menyimpan(self):
        rows = [["8800101A", "Dry Run Satu", "dry.satu@contoh.co.id", "JBT-TDC-02", "SERTIFIKASI", "SKT-KIT-01",
                 "DR-1", "Uji Dry Run", 2024, "2024-01-15"]]
        r = _import(self.staff, rows, dry=True)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["dry_run"])
        self.assertEqual(r.json()["inserted_count"], 1)
        self.assertEqual(r.json()["rows"][0]["aksi"], "BARU")
        peg = client.get("/api/pegawai?search=8800101A", headers=self.staff).json()["data"]
        self.assertEqual(peg, [], "Dry-run tidak boleh membuat pegawai")

    def test_05_import_error_per_baris_tanpa_nilai_karangan(self):
        y = today_wib().year
        rows = [
            ["8800201A", "Baris Valid", "valid.import@contoh.co.id", "", "SERTIFIKASI", "AK3-UMUM-05", "OK-1", "Uji Valid", 2024, "2024-03-03"],
            ["8800202A", "Tanpa Email", "", "", "SERTIFIKASI", "SKT-KIT-01", "E-1", "Uji Error A", 2024, "2024-03-03"],
            ["8800203A", "Kode Asing", "kode.asing@contoh.co.id", "", "SERTIFIKASI", "TIDAK-ADA", "E-2", "Uji Error B", 2024, "2024-03-03"],
            ["8800204A", "Tahun Rusak", "tahun.rusak@contoh.co.id", "", "SERTIFIKASI", "SKT-KIT-01", "E-3", "Uji Error C", "duaribu", "2024-03-03"],
            ["8800205A", "Tanggal Rusak", "tgl.rusak@contoh.co.id", "", "SERTIFIKASI", "SKT-KIT-01", "E-4", "Uji Error D", 2024, "31-31-2024"],
            ["8800206A", "Email Bentrok", "budi.santoso@plnnusantarapower.co.id", "", "PELATIHAN", "", "", "Uji Error E", 2024, "2024-03-03"],
            ["8800207A", "Kategori Salah", "kat.salah@contoh.co.id", "", "SEMINAR", "", "", "Uji Error F", 2024, "2024-03-03"],
            ["8800208A", "Masa Depan", "masa.depan@contoh.co.id", "", "SERTIFIKASI", "SKT-KIT-01", "E-5", "Uji Error G", y + 1, f"{y + 1}-12-30"],
            ["8800209A", "Tahun Beda", "tahun.beda@contoh.co.id", "", "SERTIFIKASI", "SKT-KIT-01", "E-6", "Uji Error H", 2023, "2024-03-03"],
            ["8800210A", "Jabatan Asing", "jab.asing@contoh.co.id", "JBT-ZZZ", "PELATIHAN", "", "", "Uji Error I", 2024, "2024-03-03"],
        ]
        r = _import(self.staff, rows)
        self.assertEqual(r.status_code, 200, r.text)
        b = r.json()
        self.assertEqual(b["inserted_count"], 1)
        self.assertEqual(b["error_count"], 9)
        kolom = {e["kolom"] for e in b["errors"]}
        for k in ("Email_Korporat", "Kode_Sertifikasi", "Tahun", "Tanggal_Terbit_Atau_Mulai", "Kategori_Data", "Kode_Jabatan"):
            self.assertIn(k, kolom)
        peg = client.get("/api/pegawai?search=8800201A", headers=self.staff).json()["data"][0]
        self.assertEqual(peg["kode_jabatan"], "BELUM-DITENTUKAN", "Jabatan kosong -> placeholder, bukan ID 1")
        self.assertEqual(client.get("/api/pegawai?search=8800202A", headers=self.staff).json()["data"], [])

    def test_06_import_perpanjangan_dan_arsip_otomatis(self):
        base = ["8800301A", "Pegawai Siklus", "siklus@contoh.co.id", "JBT-KIT-01", "SERTIFIKASI", "SKT-KIT-02"]
        r1 = _import(self.staff, [base + ["P-2021", "Uji Siklus Generator", 2021, "2021-04-01"]])
        self.assertEqual(r1.json()["inserted_count"], 1, r1.text)
        r2 = _import(self.staff, [
            base + ["P-2024", "Uji Siklus Generator", 2024, "2024-04-01"],   # lebih baru -> perpanjangan
            base + ["P-2018", "Uji Siklus Generator", 2018, "2018-04-01"],   # lebih lama -> arsip
            base + ["P-2024", "Uji Siklus Generator", 2024, "2024-04-01"],   # kembar dalam berkas -> skip
        ])
        b = r2.json()
        self.assertEqual((b["renewed_count"], b["archived_count"], b["skipped_duplicates_count"]), (1, 1, 1), b)
        s = client.get("/api/sertifikasi?q=Uji Siklus Generator", headers=self.staff).json()["data"]
        self.assertEqual(len(s), 1)
        self.assertEqual(s[0]["nomor_sertifikat"], "P-2024")
        self.assertEqual(s[0]["perpanjangan_ke"], 2)
        self.assertEqual(s[0]["tgl_expired"], "2027-04-01")
        riw = client.get(f"/api/sertifikasi/{s[0]['id_sertifikasi']}/riwayat", headers=self.staff).json()["history"]
        self.assertEqual(sorted(h["nomor_sertifikat_lama"] for h in riw), ["P-2018", "P-2021"])
        self.assertEqual(sorted((h["tahun_sertifikasi_lama"], h["perpanjangan_ke"]) for h in riw), [(2018, 0), (2021, 1)])
        # Import ulang berkas yang sama -> semua duplikat, tidak ada perubahan
        r3 = _import(self.staff, [base + ["P-2024", "Uji Siklus Generator", 2024, "2024-04-01"],
                                  base + ["P-2021", "Uji Siklus Generator", 2021, "2021-04-01"]])
        self.assertEqual(r3.json()["skipped_duplicates_count"], 2, r3.text)

    # ------------------------------------------------------------------ Pagination, filter, dashboard
    def test_07_pagination_filter_dan_escape_wildcard(self):
        t_exp = today_wib() - timedelta(days=365 * 4)
        client.post("/api/sertifikasi", headers=self.staff, json={
            "id_pegawai": 3, "id_jenis_sertifikasi": 1, "nomor_sertifikat": "EXP-UJI", "judul_sertifikasi": "Uji Sudah Expired",
            "tahun_sertifikasi": t_exp.year, "tgl_terbit": t_exp.isoformat()})
        r = client.get("/api/sertifikasi?page=1&page_size=2&sort=tgl_expired&order=asc", headers=self.staff).json()
        self.assertEqual(len(r["data"]), 2)
        self.assertGreaterEqual(r["total"], 3)
        self.assertEqual(r["pages"], (r["total"] + 1) // 2)
        exp = client.get("/api/sertifikasi?status_masa_berlaku=EXPIRED", headers=self.staff).json()["data"]
        self.assertTrue(exp and all(x["status_masa_berlaku"] == "EXPIRED" for x in exp))
        d30 = client.get("/api/sertifikasi?sisa_min=0&sisa_max=30", headers=self.staff).json()["data"]
        self.assertTrue(all(0 <= x["sisa_hari"] <= 30 for x in d30))
        self.assertEqual(client.get("/api/sertifikasi?q=_ji%25Expired", headers=self.staff).json()["data"], [],
                         "'_' dan '%' dicari sebagai karakter biasa, bukan wildcard")
        self.assertEqual(len(client.get("/api/sertifikasi?q=Uji Sudah Expired", headers=self.staff).json()["data"]), 1)

    def test_08_dashboard_group_by_per_unit_dan_antrian(self):
        d = client.get("/api/dashboard/summary?include_detail=false", headers=self.mgt).json()
        self.assertNotIn("detail_rows", d)
        self.assertEqual(sum(d["status_counts"].values()), d["total_sertifikasi"])
        self.assertTrue(d["per_unit"])
        self.assertIn("expired", d["antrian_tindakan"])
        all_rows = client.get("/api/sertifikasi", headers=self.staff).json()["data"]
        self.assertEqual(d["antrian_tindakan"]["expired"], sum(1 for x in all_rows if x["sisa_hari"] is not None and x["sisa_hari"] < 0))

    # ------------------------------------------------------------------ Soft delete & audit
    def test_09_soft_delete_pegawai_dan_pulihkan(self):
        r = client.post("/api/pegawai", headers=self.staff, json={
            "nid": "8800401A", "nama_lengkap": "Pegawai Dihapus", "id_jabatan": 1,
            "email_korporat": "dihapus@contoh.co.id", "unit_kerja": "Unit Uji"})
        pid = r.json()["data"]["id_pegawai"]
        client.post("/api/sertifikasi", headers=self.staff, json={
            "id_pegawai": pid, "id_jenis_sertifikasi": 1, "nomor_sertifikat": "SD-1", "judul_sertifikasi": "Uji Soft Delete",
            "tahun_sertifikasi": 2024, "tgl_terbit": "2024-05-05"})
        acc = client.post("/api/users", headers=self.admin, json={"nid": "8800401A", "role": "viewer"}).json()
        self.assertEqual(client.delete(f"/api/pegawai/{pid}", headers=self.staff).status_code, 200)
        self.assertEqual(client.get("/api/pegawai?search=8800401A", headers=self.staff).json()["data"], [])
        self.assertEqual(client.get("/api/sertifikasi?q=Uji Soft Delete", headers=self.staff).json()["data"], [])
        res_soft_login = client.post("/api/auth/login", json={"username_nid": "8800401A",
                                                              "password": acc["password_sementara"]})
        self.assertEqual(res_soft_login.status_code, 401)
        self.assertEqual(res_soft_login.json()["detail"]["error_code"], "INVALID_CREDENTIALS")
        db = SessionLocal()
        try:
            from models import Sertifikasi
            self.assertEqual(db.query(Sertifikasi).filter(Sertifikasi.id_pegawai == pid).count(), 1, "Data tetap diarsipkan")
        finally:
            db.close()
        self.assertEqual(client.post(f"/api/pegawai/{pid}/restore", headers=self.staff).status_code, 403)
        self.assertEqual(client.post(f"/api/pegawai/{pid}/restore", headers=self.admin).status_code, 200)
        self.assertEqual(len(client.get("/api/sertifikasi?q=Uji Soft Delete", headers=self.staff).json()["data"]), 1)

    def test_10_audit_log_persisten_khusus_admin(self):
        self.assertEqual(client.get("/api/audit-log", headers=self.staff).status_code, 403)
        r = client.get("/api/audit-log?page_size=200", headers=self.admin)
        self.assertEqual(r.status_code, 200)
        aksi = {x["aksi"] for x in r.json()["data"]}
        for a in ("TAMBAH_SERTIFIKASI", "PERPANJANGAN", "UNGGAH_PDF", "IMPORT_EXCEL", "HAPUS_PEGAWAI", "BUAT_AKUN"):
            self.assertIn(a, aksi)
        f = client.get("/api/audit-log?aksi=PERPANJANGAN", headers=self.admin).json()
        self.assertTrue(f["data"] and all(x["aksi"] == "PERPANJANGAN" for x in f["data"]))

    # ------------------------------------------------------------------ Auth hardening
    def test_11_rate_limit_login(self):
        for _ in range(5):
            self.assertEqual(client.post("/api/auth/login", json={"username_nid": "8510003C", "password": "salah-salah"}).status_code, 401)
        r = client.post("/api/auth/login", json={"username_nid": "8510003C", "password": "pln12345"})
        self.assertEqual(r.status_code, 429, "Password benar pun ditolak sementara setelah 5 kali gagal")
        db = SessionLocal()
        try:
            from models import LoginAttempt
            db.query(LoginAttempt).filter(LoginAttempt.nid == "8510003C").delete()
            db.commit()
        finally:
            db.close()
        self.assertEqual(client.post("/api/auth/login", json={"username_nid": "8510003C", "password": "pln12345"}).status_code, 200)

    def test_12_role_status_dan_password_dicek_per_request(self):
        from services.rbac_middleware import invalidate_account_cache
        client.post("/api/pegawai", headers=self.staff, json={
            "nid": "8800501A", "nama_lengkap": "Akun Per Request", "id_jabatan": 1,
            "email_korporat": "per.request@contoh.co.id", "unit_kerja": "Unit Uji"})
        pw = client.post("/api/users", headers=self.admin, json={"nid": "8800501A", "role": "staff"}).json()["password_sementara"]
        tok = _login("8800501A", pw)
        self.assertEqual(client.get("/api/pegawai", headers=tok).status_code, 200)
        client.put("/api/users/8800501A", headers=self.admin, json={"role": "viewer"})
        invalidate_account_cache()
        self.assertEqual(client.post("/api/pegawai", headers=tok, json={}).status_code, 403, "Role baru langsung berlaku")
        client.post("/api/users/8800501A/reset-password", headers=self.admin)
        invalidate_account_cache()
        self.assertEqual(client.get("/api/pegawai", headers=tok).status_code, 401, "Reset password mencabut sesi lama")

    # ------------------------------------------------------------------ Kesehatan & migrasi
    def test_13_health_menampilkan_versi_skema(self):
        h = client.get("/api/health").json()
        self.assertTrue(h["database"]["connected"])
        self.assertNotIn("schema_version", h["database"])
        self.assertNotIn("mode", h["database"])
        # Uji GZipMiddleware pada payload >= 1024 byte tanpa fallback tautologis
        r_gz = client.get("/monitoring", headers={"Accept-Encoding": "gzip"})
        self.assertEqual(r_gz.status_code, 200)
        self.assertEqual(r_gz.headers.get("content-encoding", "").lower(), "gzip")

    def test_14_migrasi_dari_skema_lama_base64(self):
        """Database produksi lama (PDF base64 di dokumen_sertifikasi) dimigrasikan ke tabel dokumen BYTEA."""
        import base64
        import tempfile
        from alembic import command
        from alembic.config import Config
        from sqlalchemy import create_engine, text
        fd, path = tempfile.mkstemp(suffix=".sqlite")
        os.close(fd)
        eng = create_engine(f"sqlite:///{path}")
        cfg = Config()
        cfg.set_main_option("script_location", os.path.join(os.path.dirname(os.path.dirname(__file__)), "migrations"))
        pdf = _small_pdf("legacy")
        with eng.connect() as conn:
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "0001_baseline")
            conn.commit()
            conn.execute(text("INSERT INTO kode_jabatan (kode_jabatan,nama_jabatan,divisi_unit) VALUES ('J','J','D')"))
            conn.execute(text("INSERT INTO pegawai (nid,nama_lengkap,id_jabatan,email_korporat,unit_kerja,status_aktif) VALUES ('N1','Nama',1,'a@b.co',  'U',1)"))
            conn.execute(text("INSERT INTO master_jenis_sertifikasi (kode_sertifikasi,nama_sertifikasi,masa_berlaku_tahun) VALUES ('K',  'K',3)"))
            conn.execute(text("INSERT INTO sertifikasi (id_pegawai,id_jenis_sertifikasi,nomor_sertifikat,judul_sertifikasi,tahun_sertifikasi,tgl_terbit,tgl_expired,status_masa_berlaku) VALUES (1,1,'X','Judul',2024,'2024-01-01','2027-01-01','AKTIF')"))
            conn.execute(text("INSERT INTO dokumen_sertifikasi (id_sertifikasi,file_name,mime_type,file_base64,file_size) VALUES (1,'a.pdf','application/pdf',:b,:s)"),
                         {"b": base64.b64encode(pdf).decode(), "s": len(pdf)})
            conn.commit()
            command.upgrade(cfg, "head")
            conn.commit()
            did = conn.execute(text("SELECT id_dokumen FROM sertifikasi WHERE id_sertifikasi=1")).scalar()
            self.assertIsNotNone(did)
            self.assertEqual(bytes(conn.execute(text("SELECT isi FROM dokumen WHERE id_dokumen=:d"), {"d": did}).scalar()), pdf)
            command.upgrade(cfg, "head")  # idempoten
        eng.dispose()
        os.remove(path)

    def test_15_sertifikat_selamanya_always_active_dan_rentang_tahun_ftp_2008(self):
        y = today_wib().year
        head_ext = HEAD + ["Masa_Berlaku_Tahun", "Tanggal_Selesai"]
        rows = [
            # 1) Sertifikat Selamanya (Always Active) dengan tanggal akhir tahun berjalan (unreleased di tahun yang sama, mis. 30 Des)
            ["8800901A", "Pegawai Tetap Satu", "tetap.satu@contoh.co.id", "JBT-TDC-01", "SERTIFIKASI", "SKK-TETAP-00",
             "TETAP-2026-01", "Sertifikasi Asesor Kompetensi Tetap", y, f"{y}-12-30", "SELAMANYA", "-"],
            # 2) Sertifikat pra-2008 (1999) dan tahun katalog FTP (2008) -> keduanya diterima
            ["8800902A", "Pegawai Arsip Katalog", "ftp.2008@contoh.co.id", "JBT-KIT-01", "SERTIFIKASI", "SKT-KIT-01",
             "FTP-2008-01", "Sertifikasi Arsip Katalog FTP 2008", 2008, "2008-11-07", 3, ""],
            ["8800904A", "Pegawai Arsip Klasik", "klasik.1999@contoh.co.id", "JBT-KIT-01", "SERTIFIKASI", "SKT-KIT-01",
             "OLD-1999-01", "Sertifikasi Klasik Pra 2008", 1999, "1999-06-15", 3, ""],
            # 3) Sertifikat di bawah batas historis wajar (1979 < 1980) -> ditolak
            ["8800903A", "Pegawai Arsip Tua", "old.1979@contoh.co.id", "JBT-KIT-01", "SERTIFIKASI", "SKT-KIT-01",
             "OLD-1979-01", "Sertifikasi Di Bawah Batas 1980", 1979, "1979-05-10", 3, ""],
        ]
        r = _import(self.staff, rows, head=head_ext)
        self.assertEqual(r.status_code, 200, r.text)
        b = r.json()
        self.assertEqual(b["inserted_count"], 3, b)
        self.assertEqual(b["error_count"], 1, b)
        self.assertIn("1980", b["errors"][0]["pesan"])

        # Verifikasi sertifikat Selamanya (Always Active) mengembalikan tgl_expired=None, sisa_hari=None, status=ALWAYS_ACTIVE
        perm_list = client.get("/api/sertifikasi?status_masa_berlaku=ALWAYS_ACTIVE", headers=self.staff).json()["data"]
        self.assertTrue(any(x["nomor_sertifikat"] == "TETAP-2026-01" for x in perm_list))
        perm_item = next(x for x in perm_list if x["nomor_sertifikat"] == "TETAP-2026-01")
        self.assertTrue(perm_item["is_permanent"])
        self.assertIsNone(perm_item["tgl_expired"])
        self.assertIsNone(perm_item["sisa_hari"])
        self.assertEqual(perm_item["status_masa_berlaku"], "ALWAYS_ACTIVE")
        self.assertEqual(perm_item["masa_berlaku_tahun"], 0)

        # 4) Uji batch 5 baris Always Active + unggah 5 PDF berdasarkan nama berkas secara hermetic (tanpa silent skip)
        batch_rows = [
            ["9924001A", "Ahmad Dafa Salam", "ahmad.dafa@contoh.co.id", "JBT-TDC-01", "SERTIFIKASI", "SKK-TETAP-00",
             "PERM-BATCH-01", "Sertifikasi Kompetensi Asesor Kompetensi Ketenagalistrikan Tetap", y, f"{y}-02-10", "SELAMANYA", "-"],
            ["9924002B", "Muhammad Fawwaz Dhawi", "fawwaz.dhawi@contoh.co.id", "JBT-TDC-02", "SERTIFIKASI", "SKK-TETAP-00",
             "PERM-BATCH-02", "Sertifikasi Kompetensi Instruktur Ahli Pembangkitan Tetap", y, f"{y}-03-11", "SELAMANYA", "-"],
            ["9924003C", "Theo Kawalisa Pinem", "theo.pinem@contoh.co.id", "JBT-KIT-01", "SERTIFIKASI", "SKK-TETAP-00",
             "PERM-BATCH-03", "Sertifikasi Insinyur Profesional Madya IPM Ketenagalistrikan", y, f"{y}-04-12", "SELAMANYA", "-"],
            ["9926001A", "Hendra Wijaya Tetap", "hendra.tetap@contoh.co.id", "JBT-KIT-01", "SERTIFIKASI", "SKK-TETAP-00",
             "PERM-BATCH-04", "Sertifikasi Kompetensi Dasar Operasi Pembangkit Thermal", y, f"{y}-05-13", "SELAMANYA", "-"],
            ["9926013M", "Rizky Firmansyah Tetap", "rizky.tetap@contoh.co.id", "JBT-KIT-01", "SERTIFIKASI", "SKK-TETAP-00",
             "PERM-BATCH-05", "Sertifikasi Lead Auditor ISO 45001 Sistem Manajemen K3", y, f"{y}-06-14", "SELAMANYA", "-"],
        ]
        batch_bytes = _xlsx(batch_rows, head=head_ext)
        r_dry = client.post(
            "/api/import/excel?dry_run=true",
            files={"file": ("Always_Active_Hermetic.xlsx", batch_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=self.staff,
        )
        self.assertEqual(r_dry.status_code, 200, r_dry.text)
        self.assertEqual(r_dry.json()["error_count"], 0, r_dry.json())
        self.assertEqual(r_dry.json()["inserted_count"], 5, r_dry.json())

        r_commit = client.post(
            "/api/import/excel?dry_run=false",
            files={"file": ("Always_Active_Hermetic.xlsx", batch_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=self.staff,
        )
        self.assertEqual(r_commit.status_code, 200, r_commit.text)
        self.assertEqual(r_commit.json()["error_count"], 0, r_commit.json())
        self.assertEqual(r_commit.json()["inserted_count"], 5, r_commit.json())

        pdf_names = [
            "9924001A_Ahmad_Dafa_Salam_Sertifikasi_Kompetensi_Asesor_Kompetensi_Ketenagalistrikan_Tetap.pdf",
            "9924002B_Muhammad_Fawwaz_Dhawi_Sertifikasi_Kompetensi_Instruktur_Ahli_Pembangkitan_Tetap.pdf",
            "9924003C_Theo_Kawalisa_Pinem_Sertifikasi_Insinyur_Profesional_Madya_IPM_Ketenagalistrikan.pdf",
            "9926001A_Hendra_Wijaya_Tetap_Sertifikasi_Kompetensi_Dasar_Operasi_Pembangkit_Thermal.pdf",
            "9926013M_Rizky_Firmansyah_Tetap_Sertifikasi_Lead_Auditor_ISO_45001_Sistem_Manajemen_K3.pdf",
        ]
        for idx, fname in enumerate(pdf_names, start=1):
            up_res = client.post(
                "/api/dokumen/unggah-berdasarkan-nama?timpa=true",
                headers=self.staff,
                files={"file": (fname, _small_pdf(f"always-active-{idx}"), "application/pdf")},
            )
            self.assertEqual(up_res.status_code, 200, f"Gagal cocokkan {fname}: {up_res.text}")


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=2).result
    sys.exit(0 if result.wasSuccessful() else 1)
