# ============================================================================
# KATEGORI        : TESTING - WAVE 4 (ADAPTER ENTERPRISE & STREAMING EKSPOR)
# FUNGSI          : Menguji DocumentStorage, TaskQueue, EmailTransport, validasi
#                   Pillow polyglot, streaming backup/Excel, serta logging email DB.
# CARI            : [CARI: test wave 4, DocumentStorage adapter, TaskQueue, streaming backup, validasi polyglot]
# TITIK UBAH UTAMA: _login_headers, TestWave4AdaptersAndStreaming
# ============================================================================

"""
Test Suite Wave 4 — Enterprise Adapters (`DocumentStorage`, `TaskQueue`, Unified `EmailTransport`)
& Streaming Backup/Media/Excel, SQL-Filtered Email Cron, Header Sanitization, & DB Email Log.
"""

import gzip
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import timedelta
from unittest.mock import patch

import openpyxl
from PIL import Image
from sqlalchemy import event

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402

from fastapi.testclient import TestClient  # noqa: E402
from config.database import SessionLocal, engine  # noqa: E402
from config.paths import EXPORT_DIR, PUBLIC_TDC_DIR  # noqa: E402
from config.timeutil import today_wib  # noqa: E402
from main import app  # noqa: E402
from models import Dokumen, Pegawai, Sertifikasi  # noqa: E402
from models.sertifikat_eksternal import TemplateSertifikatEksternal  # noqa: E402
from models.tdc_reservasi import EmailLogReservasi, Room, SlideshowMedia  # noqa: E402
from services import backup_monitoring_service  # noqa: E402
from services import email_service as monitoring_mail  # noqa: E402
from services.dokumen_service import create_dokumen, delete_dokumen, read_dokumen  # noqa: E402
from services.storage_backend import reset_storage_backend  # noqa: E402
from services.task_queue_backend import get_job_status, reset_task_queue_backend  # noqa: E402

client = TestClient(app)


def _login_headers(nid: str = "8810001A", pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _make_png_bytes(color=(0, 90, 156), size=(600, 420)) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", size, color=color)
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_xlsx_bytes(headers, rows) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# Suite pengujian adapter storage/task-queue/email serta streaming backup dan Excel
class TestWave4AdaptersAndStreaming(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin_hdr = _login_headers("8810001A", "pln12345")
        cls.staff_hdr = _login_headers("9210002B", "pln12345")
        cls.viewer_hdr = _login_headers("9510004D", "pln12345")
        cls.nas_dir = tempfile.mkdtemp(prefix="w4_nas_")
        cls.mon_bkp_dir = tempfile.mkdtemp(prefix="w4_mon_bkp_")

    @classmethod
    def tearDownClass(cls):
        reset_storage_backend()
        reset_task_queue_backend()
        shutil.rmtree(cls.nas_dir, ignore_errors=True)
        shutil.rmtree(cls.mon_bkp_dir, ignore_errors=True)

    # ------------------------------------------------------------------
    # 1. DocumentStorageAdapter <-> Dokumen + Legacy BYTEA + S3 Presigned
    # ------------------------------------------------------------------
    def test_01_dokumen_storage_adapter_nas_legacy_fallback_and_presigned(self):
        sample_pdf = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF"
        with patch.dict(os.environ, {"STORAGE_BACKEND": "local_fs", "STORAGE_NAS_DIR": self.nas_dir}):
            reset_storage_backend()
            db = SessionLocal()
            try:
                doc, _ = create_dokumen(
                    db,
                    kategori="sertifikasi",
                    ref_id=9901,
                    id_pegawai=4,
                    file_name="nas_doc.pdf",
                    raw=sample_pdf,
                    optimize=False,
                )
                db.commit()
                doc_id = doc.id_dokumen
                self.assertEqual(doc.storage_backend, "local_filesystem_nas")
                self.assertIsNotNone(doc.storage_key)
                self.assertIsNone(doc.isi)
                nas_file = os.path.join(self.nas_dir, doc.storage_key)
                self.assertTrue(os.path.isfile(nas_file))

                loaded = read_dokumen(db, doc_id)
                self.assertIsNotNone(loaded)
                self.assertEqual(loaded["bytes"], sample_pdf)

                # Legacy BYTEA row (storage_backend="database" pasca-0004, tanpa storage_key) tetap terbaca saat NAS aktif
                legacy = Dokumen(
                    kategori="sertifikasi",
                    ref_id=9902,
                    id_pegawai=4,
                    file_name="legacy.pdf",
                    mime_type="application/pdf",
                    isi=sample_pdf,
                    storage_backend="database",
                    storage_key=None,
                    ukuran=len(sample_pdf),
                    ukuran_asli=len(sample_pdf),
                    sha256="deadbeef" * 8,
                )
                db.add(legacy)
                db.commit()
                leg_loaded = read_dokumen(db, legacy.id_dokumen)
                self.assertIsNotNone(leg_loaded)
                self.assertEqual(leg_loaded["bytes"], sample_pdf)

                # Simulasi baris legacy pre-0004 dengan storage_backend IS NULL
                class _FakeNullBackendQuery:
                    def filter(self, *a, **kw):
                        return self

                    def first(self):
                        return ("null_legacy.pdf", "application/pdf", sample_pdf, len(sample_pdf), "0" * 64, None, None)

                with patch.object(db, "query", return_value=_FakeNullBackendQuery()):
                    null_loaded = read_dokumen(db, 123456)
                    self.assertIsNotNone(null_loaded)
                    self.assertEqual(null_loaded["bytes"], sample_pdf)

                # Cleanup delete_dokumen menghapus file NAS & baris DB
                self.assertTrue(delete_dokumen(db, doc_id))
                delete_dokumen(db, legacy.id_dokumen)
                db.commit()
                self.assertFalse(os.path.isfile(nas_file))
                self.assertIsNone(read_dokumen(db, doc_id))
            finally:
                db.close()
                reset_storage_backend()

        # Presigned URL redirect saat S3 aktif
        class _FakeS3:
            name = "s3_compatible"

            def put_bytes(self, key, content, content_type="application/pdf"):
                return key

            def get_bytes(self, key):
                return sample_pdf

            def delete(self, key):
                pass

            def get_presigned_url(self, key, expires_in=300):
                return f"https://s3.example.local/bucket/{key}?sig=ok"

        db = SessionLocal()
        try:
            s = db.query(Sertifikasi).filter(Sertifikasi.deleted_at.is_(None)).first()
            self.assertIsNotNone(s)
            s3_doc = Dokumen(
                kategori="sertifikasi",
                ref_id=s.id_sertifikasi,
                id_pegawai=s.id_pegawai,
                file_name="s3_doc.pdf",
                mime_type="application/pdf",
                isi=None,
                storage_backend="s3_compatible",
                storage_key="dokumen/sertifikasi/s3_test.pdf",
                ukuran=len(sample_pdf),
                ukuran_asli=len(sample_pdf),
                sha256="0" * 64,
            )
            db.add(s3_doc)
            db.flush()
            old_doc_id = s.id_dokumen
            s.id_dokumen = s3_doc.id_dokumen
            db.commit()
            sid = s.id_sertifikasi
            s3_doc_id = s3_doc.id_dokumen
        finally:
            db.close()

        try:
            with patch("services.dokumen_service.get_storage_backend_for_name", return_value=_FakeS3()):
                r_dl = client.get(
                    f"/api/sertifikasi/{sid}/download-pdf",
                    headers=self.admin_hdr,
                    follow_redirects=False,
                )
                self.assertEqual(r_dl.status_code, 307, r_dl.text)
                self.assertIn("https://s3.example.local/bucket/dokumen/sertifikasi/s3_test.pdf", r_dl.headers["location"])
        finally:
            db = SessionLocal()
            try:
                s = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == sid).first()
                if s:
                    s.id_dokumen = old_doc_id
                db.query(Dokumen).filter(Dokumen.id_dokumen == s3_doc_id).delete()
                db.commit()
            finally:
                db.close()

    # ------------------------------------------------------------------
    # 2. TemplateSertifikatEksternal adapter + hapus dead path import
    # ------------------------------------------------------------------
    def test_02_template_eksternal_storage_adapter_and_import_no_dead_paths(self):
        png_tpl = _make_png_bytes((10, 50, 95), size=(800, 560))
        with patch.dict(os.environ, {"STORAGE_BACKEND": "local_fs", "STORAGE_NAS_DIR": self.nas_dir}):
            reset_storage_backend()
            try:
                r_up = client.post(
                    "/api/sertifikat-eksternal/template-desain/upload",
                    headers=self.admin_hdr,
                    files={"file": ("tpl_nas.png", png_tpl, "image/png")},
                    data={"nama_template": "Template NAS Wave 4", "kategori_template": "Kompetensi & Sertifikasi"},
                )
                self.assertEqual(r_up.status_code, 200, r_up.text)
                tpl_id = r_up.json()["data"]["id_template"]

                db = SessionLocal()
                try:
                    tpl = db.query(TemplateSertifikatEksternal).filter_by(id_template=tpl_id).first()
                    self.assertIsNotNone(tpl)
                    self.assertEqual(tpl.storage_backend, "local_filesystem_nas")
                    self.assertIsNotNone(tpl.storage_key)
                    self.assertIsNone(tpl.isi_bytes)
                    nas_tpl_path = os.path.join(self.nas_dir, tpl.storage_key)
                    self.assertTrue(os.path.isfile(nas_tpl_path))
                finally:
                    db.close()

                r_prev = client.get(
                    f"/api/sertifikat-eksternal/template-desain/{tpl_id}/preview-image",
                    headers=self.admin_hdr,
                )
                self.assertEqual(r_prev.status_code, 200)
                self.assertGreater(len(r_prev.content), 500)

                r_del = client.delete(
                    f"/api/sertifikat-eksternal/template-desain/{tpl_id}",
                    headers=self.admin_hdr,
                )
                self.assertEqual(r_del.status_code, 200)
                self.assertFalse(os.path.isfile(nas_tpl_path))
            finally:
                reset_storage_backend()

        # Import Excel tidak boleh menulis path mati "storage/sertifikat/..."
        xlsx = _make_xlsx_bytes(
            [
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
                "Nama_File_PDF",
            ],
            [
                [
                    "7788001W",
                    "Pegawai Wave Empat",
                    "w4.pegawai@plnnusantarapower.co.id",
                    "",
                    "PELATIHAN",
                    "",
                    "PLT-W4-001",
                    "Pelatihan Adapter Wave 4",
                    2026,
                    "2026-04-01",
                    "file_yang_belum_ada.pdf",
                ]
            ],
        )
        r_imp = client.post(
            "/api/import/excel?dry_run=false&mode=internal",
            headers=self.staff_hdr,
            files={"file": ("imp_w4.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(r_imp.status_code, 200, r_imp.text)
        from models import Pelatihan

        db = SessionLocal()
        try:
            pel = db.query(Pelatihan).filter(Pelatihan.judul_pelatihan == "Pelatihan Adapter Wave 4").first()
            self.assertIsNotNone(pel)
            self.assertIsNone(pel.file_sertifikat_path)
        finally:
            db.close()

    # ------------------------------------------------------------------
    # 3. Media Storage, Anti-Stale Disk, Pillow verify(), Slideshow cleanup
    # ------------------------------------------------------------------
    def test_03_media_storage_verify_corrupt_polyglot_anti_stale_and_slideshow_cleanup(self):
        # 1. File korup / polyglot / non-gambar berukuran kecil (< 90 KB) WAJIB ditolak 400
        for bad_name, bad_bytes in [
            ("evil.jpg", b"<html><script>alert(1)</script></html>"),
            ("polyglot.png", b"\x89PNG\r\n\x1a\nCORRUPT_NOT_REAL_IMAGE_DATA"),
            ("fake_pdf.webp", b"%PDF-1.4\n%%EOF"),
        ]:
            r1 = client.post(
                "/api/room/upload-image",
                headers=self.admin_hdr,
                files={"image": (bad_name, bad_bytes, "image/png")},
            )
            self.assertEqual(r1.status_code, 400, f"{bad_name} seharusnya ditolak 400: {r1.text}")
            r2 = client.post(
                "/api/slideshow/upload",
                headers=self.admin_hdr,
                files={"image": (bad_name, bad_bytes, "image/jpeg")},
            )
            self.assertEqual(r2.status_code, 400, f"{bad_name} slideshow seharusnya ditolak 400: {r2.text}")

        # 2. Upload slideshow dengan STORAGE_BACKEND=local_fs: tidak menulis ke PUBLIC_TDC_DIR & menang dari file stale disk
        png1 = _make_png_bytes((220, 40, 40), size=(320, 200))
        png2 = _make_png_bytes((20, 140, 60), size=(320, 200))
        with patch.dict(os.environ, {"STORAGE_BACKEND": "local_fs", "STORAGE_NAS_DIR": self.nas_dir}):
            reset_storage_backend()
            stale_path = None
            try:
                u1 = client.post("/api/slideshow/upload", headers=self.admin_hdr, files={"image": ("s1.png", png1, "image/png")})
                self.assertEqual(u1.status_code, 200, u1.text)
                fn1 = u1.json()["data"]["filename"]
                url1 = u1.json()["data"]["url"]
                disk_candidate = os.path.join(PUBLIC_TDC_DIR, "images", "carousels", fn1)
                self.assertFalse(os.path.exists(disk_candidate), "Upload media tidak boleh menulis file ke PUBLIC_TDC_DIR")

                # Simulasi stale file pada disk lokal pod lain -> _serve_uploaded_media wajib memprioritaskan storage adapter
                os.makedirs(os.path.dirname(disk_candidate), exist_ok=True)
                stale_path = disk_candidate
                with open(stale_path, "wb") as fh:
                    fh.write(b"STALE_DISK_CONTENT")
                got = client.get(url1)
                self.assertEqual(got.status_code, 200)
                self.assertNotEqual(got.content, b"STALE_DISK_CONTENT")

                # Simpan slide -> update image_slide -> media lama yatim wajib dibersihkan
                sv = client.post(
                    "/api/slideshow/save",
                    headers=self.admin_hdr,
                    json={"title_slide": "Slide W4", "deskripsi_slide": "Uji", "image_slide": f"images/carousels/{fn1}", "status": 1},
                )
                self.assertEqual(sv.status_code, 200)
                sid = sv.json()["data"]["slideshow_id"]

                u2 = client.post("/api/slideshow/upload", headers=self.admin_hdr, files={"image": ("s2.png", png2, "image/png")})
                self.assertEqual(u2.status_code, 200)
                fn2 = u2.json()["data"]["filename"]

                upd = client.put(
                    f"/api/slideshow/update/{sid}",
                    headers=self.admin_hdr,
                    json={"image_slide": f"images/carousels/{fn2}"},
                )
                self.assertEqual(upd.status_code, 200)

                db = SessionLocal()
                try:
                    self.assertEqual(db.query(SlideshowMedia).filter(SlideshowMedia.filename == fn1).count(), 0)
                    self.assertEqual(db.query(SlideshowMedia).filter(SlideshowMedia.filename == fn2).count(), 1)
                finally:
                    db.close()

                client.delete(f"/api/slideshow/delete/{sid}", headers=self.admin_hdr)
            finally:
                if stale_path and os.path.isfile(stale_path):
                    os.remove(stale_path)
                reset_storage_backend()

    # ------------------------------------------------------------------
    # 4. Backup Reservasi POST-Only Streaming + Snapshot Lengkap + Audit
    # ------------------------------------------------------------------
    def test_04_backup_reservasi_post_only_streaming_and_full_snapshot(self):
        # GET pada rute mutasi/stream lama wajib 405
        self.assertEqual(client.get("/api/backup/run", headers=self.admin_hdr).status_code, 405)
        self.assertEqual(client.get("/backup/download", headers=self.admin_hdr).status_code, 405)

        # POST /api/backup/run -> 200 StreamingResponse JSON lengkap + tercatat di audit_log
        r_run = client.post("/api/backup/run", headers=self.admin_hdr)
        self.assertEqual(r_run.status_code, 200, r_run.text)
        self.assertIn("application/json", r_run.headers.get("content-type", ""))
        snap = json.loads(r_run.text)
        for key in (
            "rooms",
            "agendas",
            "presensi_peserta",
            "presensi_media",
            "slideshows",
            "slideshow_media",
            "settings",
            "pages",
            "portal_access",
            "email_logs",
        ):
            self.assertIn(key, snap, f"Snapshot harus menyertakan tabel '{key}'")

        # Audit tercatat
        r_aud = client.get("/api/audit-log", params={"aksi": "BACKUP_RESERVASI"}, headers=self.admin_hdr)
        self.assertEqual(r_aud.status_code, 200)
        self.assertGreaterEqual(r_aud.json()["total"], 1)

        # POST /backup/download juga streaming 200
        r_dl = client.post("/backup/download", headers=self.admin_hdr)
        self.assertEqual(r_dl.status_code, 200)
        self.assertIn("presensi_peserta", json.loads(r_dl.text))

    # ------------------------------------------------------------------
    # 5. Anti-OOM Backup Monitoring (include_pdfs=False tanpa query BYTEA)
    # ------------------------------------------------------------------
    def test_05_monitoring_backup_no_bytea_query_when_include_pdfs_false(self):
        png_tpl = _make_png_bytes((30, 80, 120), size=(640, 440))
        client.post(
            "/api/sertifikat-eksternal/template-desain/upload",
            headers=self.admin_hdr,
            files={"file": ("tpl_bkp.png", png_tpl, "image/png")},
            data={"nama_template": "Tpl Backup Check"},
        )
        executed_sql = []

        def _capture_sql(conn, cursor, statement, parameters, context, executemany):
            executed_sql.append(statement)

        with patch.dict(os.environ, {"MONITORING_BACKUP_DIR": self.mon_bkp_dir}):
            db = SessionLocal()
            try:
                doc, _ = create_dokumen(
                    db,
                    kategori="sertifikasi",
                    ref_id=8801,
                    id_pegawai=4,
                    file_name="bkp_check.pdf",
                    raw=b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF",
                    optimize=False,
                )
                db.commit()
                doc_id = doc.id_dokumen

                event.listen(engine, "before_cursor_execute", _capture_sql)
                try:
                    info = backup_monitoring_service.create_monitoring_backup(
                        db, created_by="ADMIN", include_pdfs=False
                    )
                finally:
                    event.remove(engine, "before_cursor_execute", _capture_sql)

                # Tidak ada SELECT * maupun kueri kolom BYTEA isi / isi_bytes / file_base64
                for stmt in executed_sql:
                    low = stmt.lower()
                    if 'from "dokumen"' in low:
                        self.assertNotIn("select *", low)
                        self.assertNotIn('"isi"', low)
                    if 'from "template_sertifikat_eksternal"' in low:
                        self.assertNotIn("select *", low)
                        self.assertNotIn('"isi_bytes"', low)
                    if 'from "dokumen_sertifikasi"' in low or 'from "dokumen_pelatihan"' in low or 'from "dokumen_riwayat"' in low:
                        self.assertNotIn('"file_base64"', low)

                gz_path = os.path.join(self.mon_bkp_dir, info["filename"])
                with gzip.open(gz_path, "rt", encoding="utf-8") as fh:
                    parsed = json.load(fh)
                self.assertIn("dokumen", parsed["tables"])
                self.assertGreaterEqual(len(parsed["tables"]["dokumen"]), 1)
                self.assertEqual(parsed["tables"]["dokumen"][0]["isi"], "[BINARY_OMITTED]")
                delete_dokumen(db, doc_id)
                db.commit()
            finally:
                db.close()

    # ------------------------------------------------------------------
    # 6. Single-step streaming Excel export
    # ------------------------------------------------------------------
    def test_06_agenda_excel_single_step_streaming(self):
        before_files = set(os.listdir(EXPORT_DIR)) if os.path.isdir(EXPORT_DIR) else set()
        r_post = client.post("/api/excel/exporttoexcel", headers=self.admin_hdr, json={})
        self.assertEqual(r_post.status_code, 200)
        self.assertIn("spreadsheetml.sheet", r_post.headers.get("content-type", ""))
        wb = openpyxl.load_workbook(io.BytesIO(r_post.content))
        self.assertEqual(
            wb.sheetnames,
            ["Summary Analitik", "Manajemen Ruangan", "Log Lengkap Reservasi"],
        )

        r_get = client.get("/api/excel/exporttoexcel", headers=self.admin_hdr)
        self.assertEqual(r_get.status_code, 200)
        self.assertIn("spreadsheetml.sheet", r_get.headers.get("content-type", ""))
        after_files = set(os.listdir(EXPORT_DIR)) if os.path.isdir(EXPORT_DIR) else set()
        self.assertEqual(before_files, after_files)
        self.assertEqual(client.get("/api/excel/download/x.xlsx", headers=self.admin_hdr).status_code, 404)

    # ------------------------------------------------------------------
    # 7. Unified EmailTransport, SQL Filter, 1x Setting, DB Release, Header Sanitize, DB Log
    # ------------------------------------------------------------------
    def test_07_email_transport_sql_filter_db_release_header_sanitize_and_db_log(self):
        # 1. Header injection \r\nBcc: wajib ternetralisasi
        evil_cert = {
            "id_sertifikasi": 1,
            "id_pegawai": 4,
            "nid": "9510004D",
            "nama_lengkap": "Budi\r\nBcc: attacker@evil.com",
            "kode_sertifikasi": "SKT-01",
            "judul_sertifikasi": "Sertifikasi\r\nBcc: attacker@evil.com",
            "nomor_sertifikat": "001",
            "masa_berlaku_tahun": 3,
            "tgl_terbit": "2026-01-01",
            "tgl_expired": "2026-06-01",
            "sisa_hari": 25,
        }
        msg, _ = monitoring_mail.build_message(
            evil_cert,
            "H-30",
            "budi@pln.co.id\r\nBcc: evil@attacker.com",
            "cc@pln.co.id\r\nX-Injected: yes",
        )
        raw_mime = msg.as_string()
        self.assertNotIn("\nBcc:", raw_mime)
        self.assertNotIn("\nX-Injected:", raw_mime)

        # Sanitasi outbox_name
        safe_out = monitoring_mail.sanitize_outbox_filename("../../etc/passwd<script>.html")
        self.assertNotIn("..", safe_out)
        self.assertNotIn("/", safe_out)
        self.assertTrue(safe_out.endswith(".html"))

        # 2. EmailTransportAdapter modes (smtp / google_oauth / ms_graph stub)
        self.assertEqual(monitoring_mail.get_email_transport_adapter("smtp").name, "smtp")
        self.assertEqual(monitoring_mail.get_email_transport_adapter("google_oauth").name, "google_oauth")
        ms_adapter = monitoring_mail.get_email_transport_adapter("ms_graph")
        self.assertEqual(ms_adapter.name, "ms_graph")
        ok_ms, msg_ms = ms_adapter.send_message(msg, ["budi@pln.co.id"])
        self.assertTrue(ok_ms)
        self.assertIn("MS Graph", msg_ms)

        # 3. Cron email: SQL filter tgl_expired <= cutoff, muat Setting <= 1x, lepas DB sebelum SMTP
        db = SessionLocal()
        try:
            peg = db.query(Pegawai).filter(Pegawai.deleted_at.is_(None)).first()
            r_cert = client.post(
                "/api/sertifikasi",
                headers=self.staff_hdr,
                json={
                    "id_pegawai": peg.id_pegawai,
                    "id_jenis_sertifikasi": 1,
                    "nomor_sertifikat": "W4-CRON-001",
                    "judul_sertifikasi": "Sertifikasi Uji Wave 4 Cron",
                    "tahun_sertifikasi": today_wib().year - 3,
                    "tgl_terbit": (lambda d: d.replace(year=d.year - 3))(today_wib() + timedelta(days=25)).isoformat(),
                },
            )
            self.assertEqual(r_cert.status_code, 200, r_cert.text)
            sid_due = r_cert.json()["data"]["id_sertifikasi"]
        finally:
            db.close()

        sql_log = []
        active_sessions = {"count": 0}
        from sqlalchemy.orm import Session as _SASession

        orig_close = _SASession.close
        orig_init = _SASession.__init__

        def _track_init(self_s, *a, **kw):
            active_sessions["count"] += 1
            return orig_init(self_s, *a, **kw)

        def _track_close(self_s):
            active_sessions["count"] = max(0, active_sessions["count"] - 1)
            return orig_close(self_s)

        def _cap_sql(conn, cursor, statement, parameters, context, executemany):
            sql_log.append(statement)

        smtp_db_open_states = []

        class _CheckingSMTP:
            def sendmail(self_f, frm, rcpts, raw):
                smtp_db_open_states.append(active_sessions["count"])
                return {}

            def quit(self_f):
                pass

        event.listen(engine, "before_cursor_execute", _cap_sql)
        try:
            with (
                patch.dict(
                    os.environ,
                    {"SMTP_HOST": "smtp.uji.local", "SMTP_USER": "uji@uji.local", "SMTP_PASSWORD": "secret", "PLN_ALLOW_DB_SMTP_IN_TEST": "1"},
                ),
                patch("services.email_service._open_smtp", lambda: _CheckingSMTP()),
                patch.object(_SASession, "__init__", _track_init),
                patch.object(_SASession, "close", _track_close),
            ):
                active_sessions["count"] = 0
                scan_res = monitoring_mail.run_daily_email_reminder_scan(only_ids=[sid_due], schedule_mode="TDC_2X")
                self.assertEqual(scan_res["emails_triggered_count"], 1, scan_res)
        finally:
            event.remove(engine, "before_cursor_execute", _cap_sql)

        settings_queries = [s for s in sql_log if "settings" in s.lower() and s.lstrip().upper().startswith("SELECT")]
        sert_queries = [s for s in sql_log if "sertifikasi" in s.lower() and "tgl_expired" in s.lower()]
        self.assertLessEqual(len(settings_queries), 1, f"Setting dimuat lebih dari 1x: {len(settings_queries)}")
        self.assertGreaterEqual(len(sert_queries), 1, "Query SQL wajib memfilter sertifikasi berdasarkan tgl_expired <= cutoff")
        self.assertEqual(smtp_db_open_states, [0], f"Sesi DB masih terbuka saat panggilan SMTP: {smtp_db_open_states}")

        # 4. Outbox tidak ditulis saat non-test live SMTP
        outbox_probe = os.path.join(monitoring_mail.EMAIL_OUTBOX_DIR, "live_skip_probe.html")
        if os.path.exists(outbox_probe):
            os.remove(outbox_probe)
        with (
            patch.dict(os.environ, {"PLN_TESTING": "0", "APP_ENV": "development", "SMTP_HOST": "smtp.uji.local", "SMTP_USER": "uji@uji.local", "SMTP_PASSWORD": "secret"}),
            patch("services.email_service._open_smtp", lambda: _CheckingSMTP()),
        ):
            r_live = monitoring_mail.run_daily_email_reminder_scan(force_resend=True, only_ids=[sid_due], schedule_mode="TDC_2X")
            self.assertEqual(r_live["emails_triggered_count"], 1)
            self.assertIsNone(r_live["sent_details"][0]["preview_html_path"])

        # 5. Log email reservasi masuk ke DB `EmailLogReservasi` (bukan flat-file email_notifications.log)
        rc = client.post(
            "/api/contact/send",
            json={
                "nama": "Tester DB Log",
                "email": "tester.db@pln-npservices.com",
                "kontak": "081234567890",
                "unit": "TDC",
                "subjek": "Uji Log DB Wave 4",
                "pesan": "Pastikan tersimpan di tabel reservasi.email_log_reservasi",
            },
        )
        self.assertEqual(rc.status_code, 200, rc.text)
        db = SessionLocal()
        try:
            db_logs = db.query(EmailLogReservasi).filter(EmailLogReservasi.subjek.ilike("%Uji Log DB Wave 4%")).all()
            self.assertGreaterEqual(len(db_logs), 1)
        finally:
            db.close()
        r_st = client.get("/api/settings/email-status", headers=self.admin_hdr)
        self.assertEqual(r_st.status_code, 200)
        self.assertGreaterEqual(len(r_st.json()["logs_items"]), 1)

    # ------------------------------------------------------------------
    # 8. TaskQueueAdapter wiring + pelacakan status job di StateBackend
    # ------------------------------------------------------------------
    def test_08_task_queue_adapter_and_job_status_tracking(self):
        # Async email scan via TaskQueueAdapter
        r_async = client.post("/api/notifications/email/trigger-scan?async_job=true", headers=self.admin_hdr)
        self.assertEqual(r_async.status_code, 200, r_async.text)
        job_id = r_async.json()["job_id"]
        self.assertTrue(job_id.startswith("job_"))

        # TestClient menjalankan BackgroundTasks sebelum response dikembalikan -> StateBackend terisi
        st = get_job_status(job_id)
        self.assertIsNotNone(st)
        self.assertEqual(st["status"], "completed")

        r_job = client.get(f"/api/jobs/{job_id}", headers=self.admin_hdr)
        self.assertEqual(r_job.status_code, 200)
        self.assertEqual(r_job.json()["data"]["status"], "completed")

        # Viewer tidak boleh mengintip job milik Admin
        self.assertEqual(client.get(f"/api/jobs/{job_id}", headers=self.viewer_hdr).status_code, 403)

        # Backup monitoring, bulk zip, & bulk generate sertifikat eksternal semua terpantau
        with patch.dict(os.environ, {"MONITORING_BACKUP_DIR": self.mon_bkp_dir}):
            r_bkp = client.post("/api/admin/backups", headers=self.admin_hdr, json={"include_pdfs": False})
            self.assertEqual(r_bkp.status_code, 200)
            bkp_job = r_bkp.json()["job_id"]
            self.assertEqual(get_job_status(bkp_job)["status"], "completed")

        r_zip = client.post("/api/sertifikasi/bulk-download-zip", headers=self.admin_hdr, json={"ids": [1]})
        self.assertEqual(r_zip.status_code, 200)
        zip_job = r_zip.headers.get("x-task-job-id")
        self.assertIsNotNone(zip_job)
        self.assertEqual(get_job_status(zip_job)["status"], "completed")

        r_ext = client.post(
            "/api/sertifikat-eksternal/bulk-generate",
            headers=self.staff_hdr,
            json={
                "rows": [{"nama_peserta": "Peserta Queue W4", "instansi": "PT Mitra W4"}],
                "default_meta": {"judul_pelatihan": "Diklat Queue Wave 4", "tgl_terbit": "2026-05-10"},
            },
        )
        self.assertEqual(r_ext.status_code, 200, r_ext.text)
        ext_job = r_ext.json()["job_id"]
        self.assertEqual(get_job_status(ext_job)["status"], "completed")


if __name__ == "__main__":
    unittest.main()
