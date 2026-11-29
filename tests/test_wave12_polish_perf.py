# ============================================================================
# KATEGORI        : TESTING - WAVE 12 (RESPONSIVE HOME, TTD <= 45 KB, NAMA LAPORAN & LAN)
# FUNGSI          : Menguji container-query CSS beranda, kompresi TTD HD <= 45 KB +
#                   ETag 304, nama laporan Excel dinamis, dan resolusi URL presensi lokal vs strict.
# CARI            : [CARI: test wave 12, kompresi TTD 45KB, ETag signature, nama laporan ruangan, presensi URL lokal]
# TITIK UBAH UTAMA: _make_large_signature_bytes, _extract_decoded_filename, TestWave12PolishPerf
# ============================================================================

"""
Test Suite Wave 12 — Polish, Performance, Compression, Dynamic Report Filename & Local Presensi URL:
- Poin 1: Cek struktur CSS responsive beranda (container-type, @container hm-finder, bebas min-height kaku,
          zero CDN & zero CSS gradient)
- Poin 2: Kompresi & kecepatan TTD digital sertifikat HD paletted RGBA (<= 45 KB, <= 640x280 px),
          preview_data_url instan pada /upload-signature & /template-desain/{id}/signature,
          ETag + Cache-Control + 304 Not Modified pada /signature/{id}/image, serta render PyMuPDF
- Poin 3: Penamaan file dinamis Laporan Manajemen Ruangan TDC_{rentang_waktu}.xlsx (30d, 90d, all,
          year, custom date range, auto-detect 30/90 hari, & validitas 3-sheet)
- Poin 4: get_presensi_url() otomatis memakai localhost/127.0.0.1/IP privat LAN pada non-strict env,
          tetap terkunci F-47 di staging/production & menghormati PUBLIC_BASE_URL eksplisit
"""

import base64
import io
import os
import re
import sys
import time
import unittest
import urllib.parse
from datetime import timedelta
from unittest.mock import patch

import openpyxl
import pymupdf
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import tests._isolated_env  # noqa: F401,E402

import main  # noqa: F401,E402
from config.database import SessionLocal  # noqa: E402
from config.timeutil import today_wib  # noqa: E402
from models import Dokumen  # noqa: E402
from services import sertifikat_eksternal_service as ext_svc  # noqa: E402
from services.reservasi import presensi_service  # noqa: E402
from services.state_backend import get_state_backend  # noqa: E402

client = TestClient(main.app)


def _login_headers(nid: str, pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _make_large_signature_bytes(width: int = 2400, height: int = 1200, fmt: str = "PNG") -> bytes:
    """Buat citra TTD resolusi besar berlatar putih dengan beberapa goresan tinta biru tua."""
    mode = "RGB" if fmt.upper() == "JPEG" else "RGBA"
    bg = (255, 255, 255) if mode == "RGB" else (255, 255, 255, 255)
    im = Image.new(mode, (width, height), bg)
    draw = ImageDraw.Draw(im)
    ink = (10, 38, 82) if mode == "RGB" else (10, 38, 82, 255)
    draw.line(
        [
            (int(width * 0.12), int(height * 0.72)),
            (int(width * 0.28), int(height * 0.25)),
            (int(width * 0.44), int(height * 0.75)),
            (int(width * 0.62), int(height * 0.30)),
            (int(width * 0.84), int(height * 0.55)),
        ],
        fill=ink,
        width=18,
    )
    draw.line(
        [(int(width * 0.16), int(height * 0.58)), (int(width * 0.78), int(height * 0.50))],
        fill=ink,
        width=10,
    )
    buf = io.BytesIO()
    im.save(buf, format=fmt)
    return buf.getvalue()


def _make_blank_template_png() -> bytes:
    im = Image.new("RGB", (842, 595), (248, 250, 252))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def _extract_decoded_filename(content_disposition: str) -> str:
    m_utf8 = re.search(r"filename\*=UTF-8''([^;\r\n]+)", content_disposition or "", flags=re.IGNORECASE)
    if m_utf8:
        return urllib.parse.unquote(m_utf8.group(1))
    m_ascii = re.search(r'filename="?([^";\r\n]+)"?', content_disposition or "", flags=re.IGNORECASE)
    return m_ascii.group(1) if m_ascii else ""


# Suite pengujian Wave 12: TTD HD <= 45 KB, nama laporan dinamis, URL lokal, dan CSS beranda
class TestWave12PolishPerf(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        get_state_backend().delete_prefix("rl:")
        cls.admin_hdr = _login_headers("8810001A")

    def test_01_signature_hd_compression_speed_preview_data_url_and_etag(self):
        large_png = _make_large_signature_bytes(2400, 1200, fmt="PNG")
        large_jpg = _make_large_signature_bytes(2200, 1100, fmt="JPEG")

        sig_ids = []
        tpl_id = None
        try:
            # 1. Upload PNG resolusi besar (2400x1200) -> <= 45 KB, <= 640x280, & preview_data_url
            t0 = time.perf_counter()
            r_up = client.post(
                "/api/sertifikat-eksternal/upload-signature",
                headers=self.admin_hdr,
                files={"file": ("ttd_besar_kamera.png", large_png, "image/png")},
                data={"remove_white_bg": "true"},
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            self.assertEqual(r_up.status_code, 200, r_up.text)
            self.assertLess(elapsed_ms, 5000.0)

            data = r_up.json()["data"]
            sig_id = int(data["id_dokumen_ttd"])
            sig_ids.append(sig_id)
            self.assertLessEqual(int(data["ukuran_bytes"]), 45 * 1024)
            self.assertLessEqual(int(data["width"]), 640)
            self.assertLessEqual(int(data["height"]), 280)
            self.assertTrue(str(data.get("preview_data_url", "")).startswith("data:image/png;base64,"))
            decoded_preview = base64.b64decode(data["preview_data_url"].split(",", 1)[1])

            # 2. Upload JPEG berlatar putih (2200x1100) -> juga terkompresi <= 45 KB & transparan
            r_jpg = client.post(
                "/api/sertifikat-eksternal/upload-signature",
                headers=self.admin_hdr,
                files={"file": ("ttd_kamera.jpg", large_jpg, "image/jpeg")},
                data={"remove_white_bg": "true"},
            )
            self.assertEqual(r_jpg.status_code, 200, r_jpg.text)
            jpg_data = r_jpg.json()["data"]
            sig_ids.append(int(jpg_data["id_dokumen_ttd"]))
            self.assertLessEqual(int(jpg_data["ukuran_bytes"]), 45 * 1024)
            self.assertLessEqual(int(jpg_data["width"]), 640)
            self.assertLessEqual(int(jpg_data["height"]), 280)

            # 3. GET /signature/{id}/image -> ETag + Cache-Control + 304 Not Modified
            r_img = client.get(f"/api/sertifikat-eksternal/signature/{sig_id}/image", headers=self.admin_hdr)
            self.assertEqual(r_img.status_code, 200)
            self.assertEqual(r_img.content, decoded_preview)
            etag = r_img.headers.get("etag")
            self.assertTrue(etag and etag.startswith(f'"sig-{sig_id}-'))
            self.assertIn("max-age=3600", r_img.headers.get("cache-control", ""))

            with Image.open(io.BytesIO(r_img.content)) as im_out:
                self.assertIn(im_out.mode, ("P", "RGBA"))
                rgba_out = im_out.convert("RGBA")
                self.assertEqual(rgba_out.getpixel((0, 0))[3], 0)

            r_304 = client.get(
                f"/api/sertifikat-eksternal/signature/{sig_id}/image",
                headers={**self.admin_hdr, "If-None-Match": etag},
            )
            self.assertEqual(r_304.status_code, 304)
            self.assertEqual(r_304.headers.get("etag"), etag)

            # 4. Upload langsung ke endpoint template attach & render ke PDF PyMuPDF
            r_tpl = client.post(
                "/api/sertifikat-eksternal/template-desain/upload",
                headers=self.admin_hdr,
                files={"file": ("tpl_w12.png", _make_blank_template_png(), "image/png")},
                data={"nama_template": "Template Uji Wave 12"},
            )
            self.assertEqual(r_tpl.status_code, 200, r_tpl.text)
            tpl_id = int(r_tpl.json()["data"]["id_template"])

            r_attach = client.post(
                f"/api/sertifikat-eksternal/template-desain/{tpl_id}/signature",
                headers=self.admin_hdr,
                files={"file": ("ttd_attach.png", large_png, "image/png")},
                data={"remove_white_bg": "true"},
            )
            self.assertEqual(r_attach.status_code, 200, r_attach.text)
            att = r_attach.json()["data"]
            sig_ids.append(int(att["id_dokumen_ttd"]))
            self.assertLessEqual(int(att["ukuran_bytes"]), 45 * 1024)
            self.assertLessEqual(int(att["width"]), 640)
            self.assertLessEqual(int(att["height"]), 280)
            self.assertTrue(str(att.get("preview_data_url", "")).startswith("data:image/png;base64,"))

            r_pdf = client.post(
                f"/api/sertifikat-eksternal/template-desain/{tpl_id}/preview-pdf",
                headers=self.admin_hdr,
                json={"layout": ext_svc.DEFAULT_CERTIFICATE_LAYOUT},
            )
            self.assertEqual(r_pdf.status_code, 200, r_pdf.text)
            self.assertTrue(r_pdf.content.startswith(b"%PDF-"))
            doc = pymupdf.open(stream=r_pdf.content, filetype="pdf")
            self.assertGreaterEqual(len(doc[0].get_images(full=True)), 1)
            doc.close()
        finally:
            if tpl_id:
                client.delete(f"/api/sertifikat-eksternal/template-desain/{tpl_id}", headers=self.admin_hdr)
                client.post("/api/sertifikat-eksternal/template-desain/reset-default", headers=self.admin_hdr)
            if sig_ids:
                with SessionLocal() as db:
                    db.query(Dokumen).filter(Dokumen.id_dokumen.in_(sig_ids)).delete(synchronize_session=False)
                    db.commit()

    def test_02_room_management_excel_dynamic_filenames(self):
        today = today_wib()
        d_30_start = (today - timedelta(days=29)).isoformat()
        d_90_start = (today - timedelta(days=89)).isoformat()
        today_iso = today.isoformat()

        cases = [
            ("/api/reservasi/rooms/export-excel?period=30d", "Laporan Manajemen Ruangan TDC_30_Hari_Terakhir.xlsx"),
            ("/api/reservasi/rooms/export-excel?period=90d", "Laporan Manajemen Ruangan TDC_90_Hari_Terakhir.xlsx"),
            ("/api/reservasi/rooms/export-excel?period=all", "Laporan Manajemen Ruangan TDC_Semua.xlsx"),
            ("/api/reservasi/rooms/export-excel", "Laporan Manajemen Ruangan TDC_Semua.xlsx"),
            (
                "/api/reservasi/rooms/export-excel?period=year&start_date=2026-01-01&end_date=2026-12-31",
                "Laporan Manajemen Ruangan TDC_Tahun_2026.xlsx",
            ),
            (
                "/api/reservasi/rooms/export-excel?start_date=2026-06-01&end_date=2026-06-15",
                "Laporan Manajemen Ruangan TDC_20260601_sd_20260615.xlsx",
            ),
            (
                f"/api/reservasi/rooms/export-excel?start_date={d_30_start}&end_date={today_iso}",
                "Laporan Manajemen Ruangan TDC_30_Hari_Terakhir.xlsx",
            ),
            (
                f"/api/reservasi/rooms/export-excel?start_date={d_90_start}&end_date={today_iso}",
                "Laporan Manajemen Ruangan TDC_90_Hari_Terakhir.xlsx",
            ),
        ]
        for url, expected_name in cases:
            r = client.get(url, headers=self.admin_hdr)
            self.assertEqual(r.status_code, 200, f"{url}: {r.text}")
            decoded_name = _extract_decoded_filename(r.headers.get("content-disposition", ""))
            self.assertEqual(decoded_name, expected_name, f"Mismatch on {url}: {r.headers.get('content-disposition')}")
            wb = openpyxl.load_workbook(io.BytesIO(r.content))
            self.assertEqual(wb.sheetnames, ["Summary Analitik", "Manajemen Ruangan", "Log Lengkap Reservasi"])
            wb.close()

    def test_03_presensi_url_local_lan_vs_strict_production_f47(self):
        # 1. Mode non-strict (test/development), PUBLIC_BASE_URL kosong, APP_BASE_URL Vercel -> host lokal & LAN menang
        with patch.dict(
            os.environ,
            {
                "APP_ENV": "test",
                "PUBLIC_BASE_URL": "",
                "APP_BASE_URL": "https://pln-nps-monitoring-tdc.vercel.app",
            },
        ):
            self.assertEqual(
                presensi_service.get_presensi_url("tok123", base_url="http://127.0.0.1:8490"),
                "http://127.0.0.1:8490/presensi/tok123",
            )
            self.assertEqual(
                presensi_service.get_presensi_url("tok123", base_url="http://localhost:8490/"),
                "http://localhost:8490/presensi/tok123",
            )
            self.assertEqual(
                presensi_service.get_presensi_url("tok123", base_url="http://192.168.1.25:8490"),
                "http://192.168.1.25:8490/presensi/tok123",
            )
            # Host publik asing tetap ditolak agar jatuh ke APP_BASE_URL
            self.assertEqual(
                presensi_service.get_presensi_url("tok123", base_url="https://evil.host"),
                "https://pln-nps-monitoring-tdc.vercel.app/presensi/tok123",
            )

        # 2. Mode strict (production) -> tetap terkunci ke APP_BASE_URL (anti-spoofing F-47)
        with patch.dict(
            os.environ,
            {
                "APP_ENV": "production",
                "PUBLIC_BASE_URL": "",
                "APP_BASE_URL": "https://pln-nps-monitoring-tdc.vercel.app",
            },
        ):
            self.assertEqual(
                presensi_service.get_presensi_url("tok123", base_url="http://127.0.0.1:8490"),
                "https://pln-nps-monitoring-tdc.vercel.app/presensi/tok123",
            )
            self.assertEqual(
                presensi_service.get_presensi_url("tok123", base_url="https://evil.host"),
                "https://pln-nps-monitoring-tdc.vercel.app/presensi/tok123",
            )

        # 3. PUBLIC_BASE_URL eksplisit selalu menang bahkan di non-strict
        with patch.dict(
            os.environ,
            {
                "APP_ENV": "test",
                "PUBLIC_BASE_URL": "https://tdc.pln-nps.co.id",
                "APP_BASE_URL": "https://pln-nps-monitoring-tdc.vercel.app",
            },
        ):
            self.assertEqual(
                presensi_service.get_presensi_url("tok123", base_url="http://127.0.0.1:8490"),
                "https://tdc.pln-nps.co.id/presensi/tok123",
            )

    def test_04_home_responsive_css_and_dashboard_period_wiring(self):
        with open(os.path.join(ROOT, "views/reservasi/index.html"), "r", encoding="utf-8") as f:
            home_src = f.read()
        self.assertIn("container-type: inline-size;", home_src)
        self.assertIn("container-name: hm-finder;", home_src)
        self.assertIn("@container hm-finder (max-width: 560px)", home_src)
        self.assertIn("@media (max-width: 1024px)", home_src)
        self.assertNotIn("min-height: 390px;", home_src)
        self.assertNotIn("min-height: 320px;", home_src)
        self.assertNotRegex(home_src, r"(linear|radial|conic)-gradient\s*\(")
        self.assertNotRegex(home_src, r"https?://(cdn|fonts|cdnjs|unpkg)")

        with open(os.path.join(ROOT, "views/reservasi/dashboard.html"), "r", encoding="utf-8") as f:
            dash_src = f.read()
        self.assertIn("period: periodKey", dash_src)
        self.assertIn("Laporan Manajemen Ruangan TDC_", dash_src)


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=2).result
    sys.exit(0 if result.wasSuccessful() else 1)
