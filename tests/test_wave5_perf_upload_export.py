# ============================================================================
# KATEGORI        : TESTING - WAVE 5 (UPLOAD 413/BOMB, EKSPOR AMAN & PERFORMA N+1)
# FUNGSI          : Menguji guard upload 413/magic/zip-bomb/MediaBox, sanitasi
#                   formula write-only Excel, ETag PDF cache, pagination, N+1, dan indeks FTP.
# CARI            : [CARI: test wave 5, upload 413 zip-bomb, formula Excel write-only, ETag PDF, query budget N+1, FTP index]
# TITIK UBAH UTAMA: TestWave5UploadAndMediaBoxSecurity, TestWave5ExportSecurityAndWriteOnly, TestWave5CachedPdfAndETag, TestWave5PaginationQueriesAndAnalytics
# ============================================================================

"""
Test Suite Wave 5 — Security Uploads, Formula-Safe Streaming Exports,
Cached PDF Serving + ETag, Server-Side Pagination, N+1 Elimination,
CASE WHEN Aggregates, Multi-Day Heatmap Analytics & O(log N) FTP Catalog Index.
"""

import inspect
import io
import json
import os
import sys
import tempfile
import time
import unittest
import zipfile
from datetime import date, timedelta
from unittest.mock import patch

import openpyxl
import pymupdf
from PIL import Image
from sqlalchemy import event

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402

from fastapi.testclient import TestClient  # noqa: E402
from config.database import SessionLocal, engine  # noqa: E402
from config.settings import settings  # noqa: E402
from config.timeutil import today_wib  # noqa: E402
from main import app  # noqa: E402
from models import Dokumen, KodeJabatan, MasterJenisSertifikasi, Pegawai, Pelatihan, Sertifikasi  # noqa: E402
from models.sertifikat_eksternal import SertifikatEksternal  # noqa: E402
from models.tdc_reservasi import Agenda, Room  # noqa: E402
from services import bulk_audit_service, ftp_catalog_service, sertifikasi_service  # noqa: E402
from services.export_security import (  # noqa: E402
    build_content_disposition,
    sanitize_content_disposition_filename,
    sanitize_spreadsheet_cell,
)
from services.upload_security import (  # noqa: E402
    UploadTooLargeError,
    UploadValidationError,
    validate_pdf_mediabox_for_render,
    validate_spreadsheet_bytes,
)

client = TestClient(app)


def _login_headers(nid: str = "8810001A", pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _make_sample_pdf(width_pt: float = 595, height_pt: float = 842) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=width_pt, height=height_pt)
    page.insert_text((50, 80), "PT PLN Nusantara Power Services Test PDF")
    raw = doc.tobytes()
    doc.close()
    return raw


def _make_simple_xlsx(headers, rows) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(list(headers))
    for r in rows:
        ws.append(list(r))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _make_zip_bomb_bytes(uncompressed_mb: int = 36) -> bytes:
    buf = io.BytesIO()
    payload = b"\x00" * (uncompressed_mb * 1024 * 1024)
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", b"<Types/>")
        zf.writestr("xl/worksheets/sheet1.xml", payload)
    return buf.getvalue()


# Kelompok 1: validasi batas ukuran 413, magic bytes, zip-bomb, dan MediaBox PDF
class TestWave5UploadAndMediaBoxSecurity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin_hdr = _login_headers()

    def test_upload_413_and_magic_bytes_guards(self):
        oversized_5mb = b"%PDF-1.4\n" + (b"0" * (5 * 1024 * 1024))
        r_excel = client.post(
            "/api/import/excel",
            headers=self.admin_hdr,
            files={"file": ("big.xlsx", oversized_5mb, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(r_excel.status_code, 413)

        r_ellipse = client.post(
            "/api/pegawai/sync-ellipse",
            headers=self.admin_hdr,
            files={"file": ("big.xlsx", oversized_5mb, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(r_ellipse.status_code, 413)

        r_ext_csv = client.post(
            "/api/sertifikat-eksternal/parse-csv",
            headers=self.admin_hdr,
            files={"file": ("big.csv", oversized_5mb, "text/csv")},
        )
        self.assertEqual(r_ext_csv.status_code, 413)

        # Spoofed magic bytes (.xlsx containing %PDF-, .pdf containing MZ executable)
        r_bad_xlsx = client.post(
            "/api/import/excel/preview",
            headers=self.admin_hdr,
            files={"file": ("fake.xlsx", b"%PDF-1.7\nnot an xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(r_bad_xlsx.status_code, 400)

        r_bad_tpl = client.post(
            "/api/sertifikat-eksternal/template-desain/upload",
            headers=self.admin_hdr,
            files={"file": ("bad.png", b"<svg onload=alert(1)></svg>", "image/png")},
        )
        self.assertEqual(r_bad_tpl.status_code, 400)

        # XLSX ZIP-bomb rejection before decompression OOM
        bomb = _make_zip_bomb_bytes(uncompressed_mb=34)
        with self.assertRaises(UploadTooLargeError):
            validate_spreadsheet_bytes(bomb, filename="bomb.xlsx", allowed_kinds=("xlsx",))
        r_bomb = client.post(
            "/api/import/excel/preview",
            headers=self.admin_hdr,
            files={"file": ("bomb.xlsx", bomb, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(r_bomb.status_code, 413)

        # Huge PDF MediaBox rejected BEFORE 300 DPI get_pixmap()
        huge_pdf = _make_sample_pdf(width_pt=12000, height_pt=8000)
        doc = pymupdf.open(stream=huge_pdf, filetype="pdf")
        try:
            with self.assertRaises(UploadTooLargeError):
                validate_pdf_mediabox_for_render(doc, dpi=300, page_index=0)
        finally:
            doc.close()

        r_huge_tpl = client.post(
            "/api/sertifikat-eksternal/template-desain/upload",
            headers=self.admin_hdr,
            files={"file": ("huge.pdf", huge_pdf, "application/pdf")},
        )
        self.assertEqual(r_huge_tpl.status_code, 413)

    def test_sync_handlers_non_blocking_and_optimize_outside_for_update(self):
        from controllers import bulk_import_controller, master_controller, sertifikasi_controller, sertifikat_eksternal_controller
        from controllers.reservasi import presensi_controller, setting_controller

        for fn in (
            bulk_import_controller.import_excel,
            bulk_import_controller.import_excel_preview,
            master_controller.sync_ellipse_endpoint,
            sertifikasi_controller.upload_sertifikasi_pdf_endpoint,
            sertifikasi_controller.upload_pelatihan_pdf_endpoint,
            sertifikasi_controller.upload_pdf_by_filename,
            sertifikasi_controller.create_sertifikasi_with_pdf_endpoint,
            sertifikasi_controller.renew_sertifikasi_with_pdf_endpoint,
            sertifikat_eksternal_controller.parse_external_csv,
            sertifikat_eksternal_controller.upload_template_design,
            sertifikat_eksternal_controller.auto_detect_template_layout_config,
            presensi_controller.submit_public_presensi,
            setting_controller.save_settings,
        ):
            self.assertFalse(inspect.iscoroutinefunction(fn), f"{fn.__name__} must be sync `def` to run in threadpool")

        # Verify optimize_pdf is invoked BEFORE opening DB transaction in upload_sertifikasi_pdf
        with SessionLocal() as db:
            sert = db.query(Sertifikasi).filter(Sertifikasi.deleted_at.is_(None)).first()
            self.assertIsNotNone(sert)
            sid = sert.id_sertifikasi

        call_order = []
        raw_pdf = _make_sample_pdf()

        orig_prepare = __import__("services.dokumen_service", fromlist=["prepare_pdf_for_storage"]).prepare_pdf_for_storage
        orig_session = sertifikasi_service._session

        def tracked_prepare(*args, **kwargs):
            call_order.append("prepare_pdf")
            return orig_prepare(*args, **kwargs)

        def tracked_session():
            call_order.append("open_db")
            return orig_session()

        with patch("services.dokumen_service.prepare_pdf_for_storage", side_effect=tracked_prepare), patch.object(
            sertifikasi_service, "_session", side_effect=tracked_session
        ):
            res = sertifikasi_service.upload_sertifikasi_pdf(sid, raw_pdf, user={"id_user": 1, "nid": "8810001A"})
            self.assertIn("download_url", res)

        self.assertGreaterEqual(len(call_order), 2)
        self.assertEqual(call_order[0], "prepare_pdf")
        self.assertEqual(call_order[1], "open_db")


# Kelompok 2: sanitasi formula sel spreadsheet dan mode streaming Workbook write_only
class TestWave5ExportSecurityAndWriteOnly(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin_hdr = _login_headers()

    def test_formula_sanitization_preserves_numbers_and_escapes_triggers(self):
        self.assertEqual(sanitize_spreadsheet_cell("=HYPERLINK(\"http://evil\",\"click\")"), "'=HYPERLINK(\"http://evil\",\"click\")")
        self.assertEqual(sanitize_spreadsheet_cell("+1+2"), "'+1+2")
        self.assertEqual(sanitize_spreadsheet_cell("-cmd|'/c calc'"), "'-cmd|'/c calc'")
        self.assertEqual(sanitize_spreadsheet_cell("@SUM(1,2)"), "'@SUM(1,2)")
        self.assertEqual(sanitize_spreadsheet_cell("\t=1"), "'\t=1")
        self.assertEqual(sanitize_spreadsheet_cell("\r=1"), "'\r=1")
        self.assertEqual(sanitize_spreadsheet_cell(" =cmd"), "' =cmd")
        # Numbers stay numeric!
        self.assertIsInstance(sanitize_spreadsheet_cell(42), int)
        self.assertEqual(sanitize_spreadsheet_cell(42), 42)
        self.assertIsInstance(sanitize_spreadsheet_cell(3.14), float)
        self.assertEqual(sanitize_spreadsheet_cell("Normal Text"), "Normal Text")

        # Content-Disposition stripping quotes/newlines
        cd = build_content_disposition('bad"name\r\nX-Injected: 1/file.pdf', disposition="attachment")
        self.assertNotIn("\r", cd)
        self.assertNotIn("\n", cd)
        self.assertEqual(sanitize_content_disposition_filename('a"b\nc.pdf'), "abc.pdf")

    def test_exporters_sanitize_formulas_and_preserve_yellow_fill(self):
        # 1. Bulk audit Excel (write_only=True + yellow fill FEF08A + sanitized formula)
        items = [
            {
                "no": 1,
                "nid": "9990001Z",
                "nama": '=HYPERLINK("http://evil.example","Payload")',
                "unit": "+Divisi",
                "jenis_dicari": "K3",
                "kegiatan_vo": "@VO1",
                "status_audit": "TIDAK_ADA",
                "judul_ditemukan": "-",
                "nomor_sertifikat": "-",
                "resource_code": "-",
                "level_skp": "-",
                "tgl_terbit": "-",
                "tgl_expired": "-",
                "ftp_path": "-",
                "keterangan": "Tidak ada",
            }
        ]
        xl_bytes = bulk_audit_service.export_bulk_audit_excel(items)
        wb = openpyxl.load_workbook(io.BytesIO(xl_bytes))
        ws = wb["Hasil_Audit_FTP_DB"]
        self.assertTrue(str(ws.cell(row=2, column=3).value).startswith("'=HYPERLINK"))
        self.assertEqual(ws.cell(row=2, column=4).value, "'+Divisi")
        self.assertEqual(ws.cell(row=2, column=6).value, "'@VO1")
        self.assertIsInstance(ws.cell(row=2, column=1).value, int)
        fill_rgb = str(ws.cell(row=2, column=7).fill.start_color.rgb or "")
        self.assertTrue(fill_rgb.endswith("FEF08A"), f"Expected yellow fill FEF08A, got {fill_rgb}")
        wb.close()

        # 2. Export monitoring Excel endpoint + External export Excel endpoint
        r_exp = client.get("/api/export/excel", headers=self.admin_hdr)
        self.assertEqual(r_exp.status_code, 200)
        wb_mon = openpyxl.load_workbook(io.BytesIO(r_exp.content))
        self.assertIn("Rekap_Sertifikasi", wb_mon.sheetnames)
        wb_mon.close()

        r_ext = client.get("/api/sertifikat-eksternal/export-excel", headers=self.admin_hdr)
        self.assertEqual(r_ext.status_code, 200)
        wb_ext = openpyxl.load_workbook(io.BytesIO(r_ext.content))
        self.assertIn("Sertifikat Eksternal TDC", wb_ext.sheetnames)
        wb_ext.close()

        # 3. Agenda export + Presensi Excel/CSV formula neutralization
        from controllers.reservasi.agenda_controller import _build_excel_workbook
        from models.tdc_reservasi import PresensiPeserta
        from services.reservasi.presensi_service import build_presensi_csv_bytes, build_presensi_excel_bytes
        from types import SimpleNamespace

        wb_ag = _build_excel_workbook(
            [{"agenda_id": 1, "agenda_nama": '=HYPERLINK("http://evil")', "agenda_tempat": "1", "agenda_pic_nama": "+PIC"}],
            {"1": "Ruang Aula"},
        )
        ag_buf = io.BytesIO()
        wb_ag.save(ag_buf)
        wb_ag.close()
        wb_ag_chk = openpyxl.load_workbook(io.BytesIO(ag_buf.getvalue()))
        self.assertEqual(wb_ag_chk.active.cell(row=2, column=3).value, '\'=HYPERLINK("http://evil")')
        self.assertEqual(wb_ag_chk.active.cell(row=2, column=8).value, "'+PIC")
        wb_ag_chk.close()

        fake_ag = Agenda(agenda_id=1, agenda_kode="REV-1", agenda_nama="Test Agenda", tgl_agenda="2026-06-08", agenda_tempat="1")
        fake_rec = SimpleNamespace(
            presensi_id=1, tgl_presensi="2026-06-08", submitted_at=None, nama_lengkap="=CMD|'/C calc'!A0",
            nid="-", is_eksternal=0, unit_bidang="+Unit", email="a@b.c", email_norm="a@b.c",
            no_hp="08123", has_foto=0, foto_size_bytes=0, foto_purged_at=None,
        )
        xl_pres = build_presensi_excel_bytes(fake_ag, "Ruang Aula", [fake_rec])
        wb_pres = openpyxl.load_workbook(io.BytesIO(xl_pres))
        self.assertTrue(str(wb_pres["Daftar Hadir"].cell(row=2, column=4).value).startswith("'=CMD"))
        wb_pres.close()

        csv_pres = build_presensi_csv_bytes([fake_rec]).decode("utf-8-sig")
        self.assertIn("'=CMD", csv_pres)
        self.assertIn("'+Unit", csv_pres)


# Kelompok 3: penyajian ulang PDF cache tanpa regenerasi dan validasi header ETag 304
class TestWave5CachedPdfAndETag(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin_hdr = _login_headers()

    def test_cached_pdf_served_without_regen_and_preview_etag_304(self):
        r_gen = client.post(
            "/api/sertifikat-eksternal/generate",
            headers=self.admin_hdr,
            json={
                "nomor_sertifikat": "EXT/W5/CACHE/001",
                "nama_peserta": "Peserta Cache Wave 5",
                "instansi": "PT PLN NPS",
                "judul_pelatihan": "Wave 5 Cache Check",
                "tgl_pelaksanaan": "1-3 Mei 2026",
                "tgl_terbit": "2026-05-03",
                "masa_berlaku_tahun": 0,
            },
        )
        self.assertEqual(r_gen.status_code, 200, r_gen.text)
        cert_data = r_gen.json()["data"]
        cid = cert_data["id_sertifikat_eksternal"]
        qr_token = cert_data["qr_token"]

        try:
            with patch("services.sertifikat_eksternal_service.generate_certificate_pdf") as mock_gen:
                r_dl = client.get(f"/api/sertifikat-eksternal/{cid}/download-pdf", headers=self.admin_hdr)
                self.assertEqual(r_dl.status_code, 200)
                self.assertTrue(r_dl.content.startswith(b"%PDF-"))

                r_pv = client.get(f"/api/sertifikat-eksternal/{cid}/preview-pdf", headers=self.admin_hdr)
                self.assertEqual(r_pv.status_code, 200)
                self.assertTrue(r_pv.content.startswith(b"%PDF-"))

                r_v_dl = client.get(f"/api/sertifikat-eksternal/verify/{qr_token}/download")
                self.assertEqual(r_v_dl.status_code, 200)
                self.assertTrue(r_v_dl.content.startswith(b"%PDF-"))

                mock_gen.assert_not_called()

            # Verify PNG ETag + 304 Not Modified
            r_png1 = client.get(f"/api/sertifikat-eksternal/verify/{qr_token}/preview.png")
            self.assertEqual(r_png1.status_code, 200)
            etag = r_png1.headers.get("etag")
            self.assertTrue(bool(etag))
            self.assertIn("max-age=", r_png1.headers.get("cache-control", ""))

            r_png2 = client.get(
                f"/api/sertifikat-eksternal/verify/{qr_token}/preview.png",
                headers={"If-None-Match": etag},
            )
            self.assertEqual(r_png2.status_code, 304)
        finally:
            client.delete(f"/api/sertifikat-eksternal/{cid}", headers=self.admin_hdr)


# Kelompok 4: pagination server, eliminasi N+1, heatmap multi-hari, dan indeks katalog FTP
class TestWave5PaginationQueriesAndAnalytics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin_hdr = _login_headers()

    def _count_queries(self, fn):
        executed = []

        def before_cursor_execute(conn, cursor, statement, parameters, context, executemany):
            executed.append(statement)

        event.listen(engine, "before_cursor_execute", before_cursor_execute)
        try:
            result = fn()
        finally:
            event.remove(engine, "before_cursor_execute", before_cursor_execute)
        return result, executed

    def test_pagination_6_endpoints_and_slim_bootstrap(self):
        for path in ("/api/sertifikasi", "/api/pelatihan", "/api/riwayat", "/api/pegawai", "/api/agenda"):
            r = client.get(f"{path}?page=1&limit=9999", headers=self.admin_hdr)
            self.assertEqual(r.status_code, 200, f"{path} -> {r.text}")
            body = r.json()
            self.assertIsInstance(body["data"], list)
            self.assertIn("total", body)
            self.assertIn("page", body)
            self.assertIn("limit", body)
            self.assertIn("has_more", body)
            self.assertLessEqual(body["limit"], 200)

        # Presensi rekap pagination envelope + backward-compat records
        with SessionLocal() as db:
            ag = db.query(Agenda).first()
            aid = ag.agenda_id if ag else None
        if aid:
            r_rek = client.get(f"/api/reservasi/presensi/{aid}/rekap?page=1&limit=2", headers=self.admin_hdr)
            self.assertEqual(r_rek.status_code, 200)
            b_rek = r_rek.json()
            self.assertIsInstance(b_rek["records"], list)
            self.assertEqual(b_rek["records"], b_rek["data"])
            self.assertEqual(b_rek["limit"], 2)
            self.assertIn("has_more", b_rek)

        r_boot = client.get("/api/bootstrap", headers=self.admin_hdr)
        self.assertEqual(r_boot.status_code, 200)
        b_data = r_boot.json()["data"]
        self.assertIn("pagination", b_data)
        self.assertLessEqual(len(b_data["sertifikasi"]), 50)

        # /api/display/agenda date range params
        r_disp = client.get("/api/display/agenda?tgl_start=2025-01-01&tgl_end=2027-12-31")
        self.assertEqual(r_disp.status_code, 200)

    def test_n1_elimination_query_budget_and_case_when(self):
        # query_sertifikasi <= 3 queries even with Pegawai -> KodeJabatan & MasterJenis
        r_sert, stmts_sert = self._count_queries(lambda: client.get("/api/sertifikasi?page=1&limit=20", headers=self.admin_hdr))
        self.assertEqual(r_sert.status_code, 200)
        self.assertLessEqual(len(stmts_sert), 3, f"query_sertifikasi ran {len(stmts_sert)} SQLs: {stmts_sert}")

        # list_agenda <= 3 domain queries (count + agenda outerjoin user + batch presensi count; eksklusif auth JTI check)
        r_ag, stmts_ag = self._count_queries(lambda: client.get("/api/agenda?page=1&limit=20", headers=self.admin_hdr))
        self.assertEqual(r_ag.status_code, 200)
        domain_stmts_ag = [s for s in stmts_ag if "sys_security_state" not in s]
        self.assertLessEqual(len(domain_stmts_ag), 3, f"list_agenda ran {len(domain_stmts_ag)} domain SQLs: {domain_stmts_ag}")

        # list_users (/api/users & /api/user) <= 3 queries
        r_u1, stmts_u1 = self._count_queries(lambda: client.get("/api/users", headers=self.admin_hdr))
        self.assertEqual(r_u1.status_code, 200)
        self.assertLessEqual(len(stmts_u1), 3, f"/api/users ran {len(stmts_u1)} SQLs")

        r_u2, stmts_u2 = self._count_queries(lambda: client.get("/api/user", headers=self.admin_hdr))
        self.assertEqual(r_u2.status_code, 200)
        self.assertLessEqual(len(stmts_u2), 3, f"/api/user ran {len(stmts_u2)} SQLs")

        # ZIP batch Dokumen read instead of N+1 (pick up to 20 active IDs within MAX_BULK_ZIP_ITEMS=250)
        with SessionLocal() as db:
            sample_ids = [
                r[0]
                for r in db.query(Sertifikasi.id_sertifikasi)
                .filter(Sertifikasi.deleted_at.is_(None))
                .limit(20)
                .all()
            ]
        self.assertGreater(len(sample_ids), 0)
        zip_bytes, stmts_zip = self._count_queries(
            lambda: sertifikasi_service.build_sertifikasi_bulk_zip(ids=sample_ids, include_manifest=False)
        )
        doc_selects = [s for s in stmts_zip if "FROM dokumen" in s.lower()]
        self.assertLessEqual(len(doc_selects), 1, f"Expected batched Dokumen read, got {len(doc_selects)} queries")
        self.assertGreater(len(zip_bytes[0]), 0)

        # Dashboard & telemetry sanity
        self.assertEqual(client.get("/api/dashboard", headers=self.admin_hdr).status_code, 200)
        r_tel = client.get("/api/audit-log/telemetry", headers=self.admin_hdr)
        self.assertEqual(r_tel.status_code, 200)
        self.assertEqual(r_tel.json()["status"], "success")

    def test_multiday_heatmap_expansion_and_dynamic_occupancy(self):
        # Mon 2026-06-08 through Wed 2026-06-10 (3 weekdays), 09:00-11:00 = 2h/day = 6h total
        # Week filter Mon..Fri 2026-06-08..2026-06-12 = 5 workdays -> capacity = 50.0 hours -> 12.0%
        with SessionLocal() as db:
            rm = Room(room_nama="Wave5 MultiDay Test Room", room_kapasitas="20")
            db.add(rm)
            db.flush()
            ag = Agenda(
                agenda_kode="REV-W5-HEATMAP-01",
                agenda_nama="Multi-Day Pelatihan Wave 5",
                agenda_tempat=str(rm.room_id),
                room_id=rm.room_id,
                tgl_agenda="2026-06-08",
                tgl_selesai="2026-06-10",
                waktu="09:00",
                waktu_selesai="11:00",
                jenis_agenda=1,
                user_id=1,
            )
            db.add(ag)
            db.commit()
            rm_id = rm.room_id
            ag_id = ag.agenda_id

        try:
            r = client.get(
                "/api/dashboard/analytics?start_date=2026-06-08&end_date=2026-06-12",
                headers=self.admin_hdr,
            )
            self.assertEqual(r.status_code, 200, r.text)
            d = r.json()["data"]
            matrix = d["heatmap"]["matrix"]
            # Hours index: 07:00->0, 08:00->1, 09:00->2, 10:00->3
            for dow in (0, 1, 2):  # Senin, Selasa, Rabu
                self.assertGreaterEqual(matrix[dow][2], 1, f"Missing 09:00 on weekday {dow}")
                self.assertGreaterEqual(matrix[dow][3], 1, f"Missing 10:00 on weekday {dow}")

            room_util = next((u for u in d["rooms_utilization"] if u["room_id"] == rm_id), None)
            self.assertIsNotNone(room_util)
            self.assertAlmostEqual(room_util["total_hours"], 6.0, places=1)
            self.assertEqual(d["period"]["capacity_hours"], 50.0)
            self.assertAlmostEqual(room_util["occupancy_rate"], 12.0, places=1)
        finally:
            with SessionLocal() as db:
                db.query(Agenda).filter(Agenda.agenda_id == ag_id).delete()
                db.query(Room).filter(Room.room_id == rm_id).delete()
                db.commit()

    def test_ftp_catalog_inverted_index_and_missing_fallback(self):
        # 1. Missing file fallback via custom repository instance
        missing_repo = ftp_catalog_service.InProcessFtpCatalogRepository(catalog_path="/nonexistent/ftp.json")
        sum_missing = missing_repo.get_summary()
        self.assertFalse(sum_missing["catalog"]["available"])
        res_missing = missing_repo.search(q="Budi")
        self.assertEqual(res_missing["results"], [])

        # 2. Performance benchmark against real synology_ftp_catalog.json if present (200 names < 500 ms)
        real_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "synology_ftp_catalog.json",
        )
        if os.path.exists(real_path):
            repo = ftp_catalog_service.get_ftp_catalog_repository()
            repo.get_summary()  # Warm inverted index once before querying 200 names

            lines = [f"{i+1}. Budi Santoso {i} (Ahli K3 Listrik)" for i in range(200)]
            raw_text = "\n".join(lines)
            t0 = time.perf_counter()
            res = bulk_audit_service.run_bulk_audit_check(raw_text=raw_text)
            elapsed = time.perf_counter() - t0
            self.assertEqual(res["total"], 200)
            self.assertLess(elapsed, 0.5, f"200-name bulk audit took {elapsed:.3f}s (expected < 0.500s)")


if __name__ == "__main__":
    unittest.main()
