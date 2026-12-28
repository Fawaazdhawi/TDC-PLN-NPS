# ============================================================================
# KATEGORI        : TESTING - CMS TERPADU BERANDA & TENTANG KAMI + MEDIA PORTAL
# FUNGSI          : Menguji endpoint CMS publik/admin, RBAC, sanitasi HTML nh3
#                   & URL media aman, optimasi gambar/video ffmpeg, HTTP 206
#                   Partial Content Range streaming, slideshow video, orphan GC,
#                   dan reset + AuditLog.
# CARI            : [CARI: test portal cms, test video upload, test range 206, test nh3 cms]
# TITIK UBAH UTAMA: TestPortalCmsAndMedia
# ============================================================================

"""
Test Suite Track 4 — CMS Terpadu Beranda & Tentang Kami + Optimasi Foto/Video.
Berjalan terisolasi penuh melalui tests/_isolated_env.py.
"""

import copy
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402

from fastapi.testclient import TestClient  # noqa: E402
from main import app  # noqa: E402
from config.database import SessionLocal  # noqa: E402
from models import AuditLog  # noqa: E402
from models.tdc_reservasi import Page, Slideshow, SlideshowMedia  # noqa: E402
from services.reservasi.media_helper import MAX_DOC_UPLOAD_BYTES, MAX_VIDEO_UPLOAD_BYTES  # noqa: E402
from services.state_backend import get_state_backend  # noqa: E402

client = TestClient(app)


def _login(nid: str, pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _make_jpeg_bytes(size=(2000, 1200), color=(0, 90, 156)) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", size, color=color)
    img.save(buf, format="JPEG", quality=95)
    return buf.getvalue()


def _make_real_mp4_bytes() -> bytes:
    """Bangun berkas MP4 nyata berdurasi 1 detik memakai ffmpeg bila tersedia, atau fallback magic MP4."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin:
        with tempfile.TemporaryDirectory(prefix="tdc_test_vid_") as tmpdir:
            out_path = os.path.join(tmpdir, "sample.mp4")
            cmd = [
                ffmpeg_bin,
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=c=blue:s=320x180:d=1",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=r=44100:cl=mono",
                "-t",
                "1",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                out_path,
            ]
            proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, check=False)
            if proc.returncode == 0 and os.path.isfile(out_path):
                with open(out_path, "rb") as fh:
                    raw = fh.read()
                if len(raw) > 256:
                    return raw
    # Fallback MP4 ISO-BMFF header sintetik untuk lingkungan tanpa ffmpeg
    return b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + (b"\x00" * 512)


class TestPortalCmsAndMedia(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        get_state_backend().delete_prefix("rl:")
        cls.admin_hdr = _login("8810001A")
        cls.viewer_hdr = _login("9510004D")

    def test_01_portal_cms_rbac_sanitization_and_persistence(self):
        # 1. Publik dapat membaca default CMS Beranda & Tentang Kami
        r_pub = client.get("/api/home/portal-cms")
        self.assertEqual(r_pub.status_code, 200, r_pub.text)
        pub_data = r_pub.json()["data"]
        self.assertIn("home", pub_data)
        self.assertIn("about", pub_data)
        self.assertGreaterEqual(len(pub_data["home"]["facility_cards"]), 4)
        self.assertGreaterEqual(len(pub_data["about"]["clusters"]), 4)
        self.assertGreaterEqual(len(pub_data["about"]["partners"]), 7)

        # 2. RBAC: anonim & viewer wajib ditolak pada endpoint admin CMS
        self.assertIn(client.get("/api/admin/portal-cms").status_code, (401, 403))
        self.assertEqual(client.get("/api/admin/portal-cms", headers=self.viewer_hdr).status_code, 403)
        self.assertEqual(client.put("/api/admin/portal-cms", headers=self.viewer_hdr, json={}).status_code, 403)
        self.assertEqual(client.post("/api/admin/portal-cms/reset", headers=self.viewer_hdr).status_code, 403)

        # 3. Tolak URL skema berbahaya (javascript: / data:)
        bad_payload = copy.deepcopy(pub_data)
        bad_payload["home"]["facility_cards"][0]["media_url"] = "javascript:alert(1)"
        r_bad_url = client.put("/api/admin/portal-cms", headers=self.admin_hdr, json=bad_payload)
        self.assertEqual(r_bad_url.status_code, 400, r_bad_url.text)

        # 4. Simpan konten custom + uji sanitasi HTML nh3 pada about.hero_body_html
        edited = copy.deepcopy(pub_data)
        edited["home"]["hero_title"] = "Pusat Diklat & Simulator Terpadu PLN NPS"
        edited["about"]["hero_title"] = "TDC Sidoarjo Center"
        edited["about"]["hero_body_html"] = (
            '<p>Profil resmi terverifikasi.</p>'
            '<script>alert("xss")</script>'
            '<img src="data:image/png;base64,AAAA" onerror="alert(2)">'
        )
        edited["about"]["tech_curriculums"].append("Pelatihan Turbin Gas Generasi Baru")

        r_save = client.put("/api/admin/portal-cms", headers=self.admin_hdr, json=edited)
        self.assertEqual(r_save.status_code, 200, r_save.text)
        saved = r_save.json()["data"]
        self.assertEqual(saved["home"]["hero_title"], "Pusat Diklat & Simulator Terpadu PLN NPS")
        self.assertEqual(saved["about"]["hero_title"], "TDC Sidoarjo Center")
        self.assertIn("Profil resmi terverifikasi.", saved["about"]["hero_body_html"])
        self.assertNotIn("<script", saved["about"]["hero_body_html"])
        self.assertNotIn("onerror", saved["about"]["hero_body_html"])
        self.assertNotIn("data:image/png;base64", saved["about"]["hero_body_html"])
        self.assertIn("Pelatihan Turbin Gas Generasi Baru", saved["about"]["tech_curriculums"])

        # 5. Publik langsung melihat perubahan & AuditLog tercatat
        r_pub2 = client.get("/api/home/portal-cms")
        self.assertEqual(r_pub2.status_code, 200)
        self.assertEqual(r_pub2.json()["data"]["home"]["hero_title"], "Pusat Diklat & Simulator Terpadu PLN NPS")

        db = SessionLocal()
        try:
            aud = (
                db.query(AuditLog)
                .filter(AuditLog.aksi == "UPDATE_PORTAL_CMS")
                .order_by(AuditLog.id_audit.desc())
                .first()
            )
            self.assertIsNotNone(aud)
        finally:
            db.close()

    def test_02_portal_image_upload_resize_validation_and_413(self):
        # 1. Non-admin ditolak upload
        jpg = _make_jpeg_bytes(size=(2000, 1200))
        r_forbid = client.post(
            "/api/admin/portal-cms/upload-media",
            headers=self.viewer_hdr,
            files={"file": ("hero.jpg", jpg, "image/jpeg")},
        )
        self.assertEqual(r_forbid.status_code, 403)

        # 2. Tolak file korup / polyglot
        for bad_name, bad_bytes in [
            ("evil.jpg", b"<html><script>alert(1)</script></html>"),
            ("corrupt.png", b"\x89PNG\r\n\x1a\nCORRUPT"),
        ]:
            r_bad = client.post(
                "/api/admin/portal-cms/upload-media",
                headers=self.admin_hdr,
                files={"file": (bad_name, bad_bytes, "image/jpeg")},
            )
            self.assertEqual(r_bad.status_code, 400, f"{bad_name}: {r_bad.text}")

        # 3. Upload gambar >5 MB ditolak HTTP 413
        oversize_img = b"\xff\xd8\xff\xe0" + (b"\x00" * (5 * 1024 * 1024 + 1024))
        r_413 = client.post(
            "/api/admin/portal-cms/upload-media",
            headers=self.admin_hdr,
            files={"file": ("huge.jpg", oversize_img, "image/jpeg")},
        )
        self.assertEqual(r_413.status_code, 413, r_413.text)

        # 4. Upload gambar 2000x1200 valid -> otomatis resize <= 1600px & dapat diakses
        r_ok = client.post(
            "/api/admin/portal-cms/upload-media",
            headers=self.admin_hdr,
            files={"file": ("banner_2k.jpg", jpg, "image/jpeg")},
        )
        self.assertEqual(r_ok.status_code, 200, r_ok.text)
        data = r_ok.json()["data"]
        self.assertEqual(data["media_type"], "image")
        self.assertTrue(data["url"].startswith("/images/portal/"))
        self.assertGreater(data["original_bytes"], 0)
        self.assertGreater(data["optimized_bytes"], 0)

        r_get = client.get(data["url"])
        self.assertEqual(r_get.status_code, 200)
        decoded = Image.open(io.BytesIO(r_get.content))
        self.assertLessEqual(decoded.width, 1600)

    def test_03_portal_video_upload_range_206_slideshow_and_reset_gc(self):
        # 1. Tolak video palsu & video > 30 MB (413)
        r_fake_vid = client.post(
            "/api/admin/portal-cms/upload-media",
            headers=self.admin_hdr,
            files={"file": ("fake.mp4", b"<html>not a video</html>", "video/mp4")},
        )
        self.assertEqual(r_fake_vid.status_code, 400, r_fake_vid.text)

        oversize_vid = b"\x00\x00\x00\x18ftypmp42" + (b"\x00" * (MAX_VIDEO_UPLOAD_BYTES + 2048))
        r_vid_413 = client.post(
            "/api/admin/portal-cms/upload-media",
            headers=self.admin_hdr,
            files={"file": ("too_big.mp4", oversize_vid, "video/mp4")},
        )
        self.assertEqual(r_vid_413.status_code, 413, r_vid_413.text)

        # 2. Upload video MP4 valid -> simpan & sajikan dengan HTTP Range 206 Partial Content
        mp4_bytes = _make_real_mp4_bytes()
        r_up = client.post(
            "/api/admin/portal-cms/upload-media",
            headers=self.admin_hdr,
            files={"file": ("tour_tdc.mp4", mp4_bytes, "video/mp4")},
        )
        self.assertEqual(r_up.status_code, 200, r_up.text)
        vid_data = r_up.json()["data"]
        self.assertEqual(vid_data["media_type"], "video")
        vid_url = vid_data["url"]
        self.assertTrue(vid_url.startswith("/images/portal/"))

        r_full = client.get(vid_url)
        self.assertEqual(r_full.status_code, 200)
        self.assertEqual(r_full.headers.get("accept-ranges"), "bytes")
        self.assertTrue(r_full.headers.get("etag"))
        total_len = len(r_full.content)
        self.assertGreater(total_len, 100)

        r_range = client.get(vid_url, headers={"Range": "bytes=0-63"})
        self.assertEqual(r_range.status_code, 206, r_range.text)
        self.assertEqual(r_range.headers.get("accept-ranges"), "bytes")
        self.assertEqual(r_range.headers.get("content-range"), f"bytes 0-63/{total_len}")
        self.assertEqual(len(r_range.content), 64)
        self.assertEqual(r_range.content, r_full.content[:64])

        r_bad_range = client.get(vid_url, headers={"Range": f"bytes={total_len + 100}-"})
        self.assertEqual(r_bad_range.status_code, 416)

        if vid_data.get("poster_url"):
            r_poster = client.get(vid_data["poster_url"])
            self.assertEqual(r_poster.status_code, 200)

        # 3. Kaitkan video ke CMS Tentang Kami lalu Reset -> video orphan dibersihkan & AuditLog tercatat
        cms_now = client.get("/api/admin/portal-cms", headers=self.admin_hdr).json()["data"]
        cms_now["about"]["hero_media_type"] = "video"
        cms_now["about"]["hero_media_url"] = vid_url
        cms_now["about"]["hero_media_poster_url"] = vid_data.get("poster_url") or ""
        r_put = client.put("/api/admin/portal-cms", headers=self.admin_hdr, json=cms_now)
        self.assertEqual(r_put.status_code, 200, r_put.text)

        r_reset = client.post("/api/admin/portal-cms/reset", headers=self.admin_hdr)
        self.assertEqual(r_reset.status_code, 200, r_reset.text)
        self.assertEqual(
            r_reset.json()["data"]["home"]["hero_title"],
            "Ruang kelas, workshop, dan simulator dalam satu jadwal.",
        )
        self.assertEqual(client.get(vid_url).status_code, 404)

        db = SessionLocal()
        try:
            aud_rst = (
                db.query(AuditLog)
                .filter(AuditLog.aksi == "RESET_PORTAL_CMS")
                .order_by(AuditLog.id_audit.desc())
                .first()
            )
            self.assertIsNotNone(aud_rst)
        finally:
            db.close()

        # 4. Upload video di Slideshow Beranda -> disimpan di /images/portal/ (Range 206) & cleanup saat delete
        r_slide_up = client.post(
            "/api/slideshow/upload",
            headers=self.admin_hdr,
            files={"image": ("slide_tour.mp4", mp4_bytes, "video/mp4")},
        )
        self.assertEqual(r_slide_up.status_code, 200, r_slide_up.text)
        s_data = r_slide_up.json()["data"]
        self.assertEqual(s_data["media_type"], "video")
        self.assertTrue(s_data["url"].startswith("/images/portal/"))

        r_slide_save = client.post(
            "/api/slideshow/save",
            headers=self.admin_hdr,
            json={
                "title_slide": "Video Tour TDC",
                "deskripsi_slide": "Tur fasilitas simulator",
                "image_slide": s_data["url"],
                "status": 1,
            },
        )
        self.assertEqual(r_slide_save.status_code, 200, r_slide_save.text)
        sid = r_slide_save.json()["data"]["slideshow_id"]

        r_home_slides = client.get("/api/home/slideshow")
        self.assertEqual(r_home_slides.status_code, 200)
        matched = [x for x in r_home_slides.json()["data"] if x["slideshow_id"] == sid]
        self.assertEqual(len(matched), 1)
        self.assertEqual(matched[0]["media_type"], "video")

        r_slide_del = client.delete(f"/api/slideshow/delete/{sid}", headers=self.admin_hdr)
        self.assertEqual(r_slide_del.status_code, 200)
        self.assertEqual(client.get(s_data["url"]).status_code, 404)

        db = SessionLocal()
        try:
            left = (
                db.query(SlideshowMedia)
                .filter(SlideshowMedia.filename == f"portal/{s_data['filename']}")
                .count()
            )
            self.assertEqual(left, 0)
        finally:
            db.close()

    def test_04_default_slideshow_pages_seed_and_unified_dashboard_ui(self):
        # 1. Viewer ditolak memanggil endpoint seed-defaults
        self.assertEqual(client.post("/api/slideshow/seed-defaults", headers=self.viewer_hdr).status_code, 403)
        self.assertEqual(client.post("/api/pages/seed-defaults", headers=self.viewer_hdr).status_code, 403)

        # 2. Auto-seed 4 slide bawaan di /api/slideshow dan /api/home/slideshow (idempoten)
        r_slides = client.get("/api/slideshow", headers=self.admin_hdr)
        self.assertEqual(r_slides.status_code, 200, r_slides.text)
        slides = r_slides.json()["data"]
        self.assertGreaterEqual(len(slides), 4)
        titles = {s["title_slide"] for s in slides}
        self.assertIn("Training Development Center", titles)
        self.assertIn("Simulator Pembangkit Digital", titles)

        # Idempoten saat dipanggil ulang / seed-defaults
        r_seed_s = client.post("/api/slideshow/seed-defaults", headers=self.admin_hdr)
        self.assertEqual(r_seed_s.status_code, 200, r_seed_s.text)
        self.assertEqual(r_seed_s.json()["inserted"], 0)

        # 3. Auto-seed 4 halaman legal/portal bawaan (tanpa duplikat slug 'about')
        r_pages = client.get("/api/pages", headers=self.admin_hdr)
        self.assertEqual(r_pages.status_code, 200, r_pages.text)
        slugs = {p["slug"] for p in r_pages.json()["data"]}
        for expected_slug in ("terms", "privacy", "contact", "today"):
            self.assertIn(expected_slug, slugs)
        self.assertNotIn("about", slugs)

        r_home_pages = client.get("/api/home/pages")
        self.assertEqual(r_home_pages.status_code, 200)
        hp_data = r_home_pages.json()["data"]
        self.assertIn("terms", hp_data)
        self.assertIn("privacy", hp_data)

        r_seed_p = client.post("/api/pages/seed-defaults", headers=self.admin_hdr)
        self.assertEqual(r_seed_p.status_code, 200, r_seed_p.text)
        self.assertEqual(r_seed_p.json()["inserted"], 0)

        # 4. Dashboard UI sudah menyatukan Slideshow & Halaman ke 'portal_cms' (tanpa menu sidebar terpisah)
        dash_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "views",
            "reservasi",
            "dashboard.html",
        )
        with open(dash_path, "r", encoding="utf-8") as fh:
            dash_src = fh.read()
        self.assertNotIn("@click=\"setView('slideshow')\"", dash_src)
        self.assertNotIn("@click=\"setView('pages')\"", dash_src)
        self.assertIn("Facility Booking &amp; Carousel", dash_src)
        self.assertIn("Beranda (Profil TDC)", dash_src)
        self.assertIn("hero_media_mode", dash_src)
        self.assertIn("Halaman Legal &amp; Info", dash_src)
        self.assertIn("managedPagesList", dash_src)
        self.assertIn("seedDefaultSlideshows", dash_src)

    def test_05_beranda_swap_hero_video_and_slideshow_mode(self):
        # 1. Verifikasi aset video hero Beranda lokal tersedia & tidak bergantung CDN
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        hero_vid = os.path.join(repo_root, "frontend_tdc_public", "assets", "media", "tdc_beranda_hero.mp4")
        hero_poster = os.path.join(repo_root, "frontend_tdc_public", "assets", "media", "tdc_beranda_hero_poster.jpg")
        old_cat_vid = os.path.join(repo_root, "frontend_tdc_public", "assets", "media", "demo_cat_meow.mp4")
        self.assertTrue(os.path.isfile(hero_vid))
        self.assertTrue(os.path.isfile(hero_poster))
        self.assertFalse(os.path.exists(old_cat_vid))
        self.assertGreater(os.path.getsize(hero_vid), 100_000)

        # 2. Verifikasi hero_media_mode validasi & persistensi (media | slideshow)
        cms = client.get("/api/admin/portal-cms", headers=self.admin_hdr).json()["data"]
        self.assertEqual(cms["about"]["hero_media_url"], "/assets/media/tdc_beranda_hero.mp4")
        cms["about"]["hero_media_mode"] = "slideshow"
        r_save = client.put("/api/admin/portal-cms", headers=self.admin_hdr, json=cms)
        self.assertEqual(r_save.status_code, 200, r_save.text)
        self.assertEqual(r_save.json()["data"]["about"]["hero_media_mode"], "slideshow")

        cms["about"]["hero_media_mode"] = "invalid_mode"
        r_save2 = client.put("/api/admin/portal-cms", headers=self.admin_hdr, json=cms)
        self.assertEqual(r_save2.status_code, 200, r_save2.text)
        self.assertEqual(r_save2.json()["data"]["about"]["hero_media_mode"], "media")

        # 3. Verifikasi portal publik sudah swap Beranda <-> Facility Booking + video baru + dokumen katalog
        idx_path = os.path.join(repo_root, "views", "reservasi", "index.html")
        with open(idx_path, "r", encoding="utf-8") as fh:
            idx_src = fh.read()
        self.assertIn("Facility Booking", idx_src)
        self.assertIn("setView('facility-booking')", idx_src)
        self.assertIn("hm-vol-slider", idx_src)
        self.assertIn("togglePortalVolumeControl", idx_src)
        self.assertIn("setPortalVideoVolume", idx_src)
        self.assertIn("hero_media_mode === 'slideshow'", idx_src)
        self.assertIn("tdc_beranda_hero.mp4", idx_src)
        self.assertNotIn("demo_cat_meow.mp4", idx_src)
        self.assertIn("openTrainingCatalogDoc", idx_src)

        # 4. Verifikasi kontrol ganti video manual di dashboard CMS
        dash_path = os.path.join(repo_root, "views", "reservasi", "dashboard.html")
        with open(dash_path, "r", encoding="utf-8") as fh:
            dash_src = fh.read()
        self.assertIn("Ganti Video (.mp4/.mov/.webm)", dash_src)
        self.assertIn("restoreDefaultHeroVideo", dash_src)
        self.assertIn("catalog_doc_pdf_url", dash_src)
        self.assertIn("Unggah PDF (.pdf)", dash_src)
        self.assertIn("triggerPortalDocUpload", dash_src)
        self.assertIn("restoreDefaultCatalogDocs", dash_src)

    def test_06_portal_catalog_document_upload_range_and_gc(self):
        import zipfile

        def _make_pdf_bytes() -> bytes:
            return b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n%%EOF\n" + (b"%" * 128)

        def _make_docx_bytes() -> bytes:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"></Types>')
                zf.writestr("word/document.xml", '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body/></w:document>')
            return buf.getvalue()

        def _make_plain_zip_bytes() -> bytes:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as zf:
                zf.writestr("hello.txt", "bukan docx")
            return buf.getvalue()

        pdf_bytes = _make_pdf_bytes()
        docx_bytes = _make_docx_bytes()

        # 1. RBAC: anonim & viewer ditolak
        self.assertIn(
            client.post(
                "/api/admin/portal-cms/upload-document",
                files={"file": ("katalog.pdf", pdf_bytes, "application/pdf")},
            ).status_code,
            (401, 403),
        )
        self.assertEqual(
            client.post(
                "/api/admin/portal-cms/upload-document",
                headers=self.viewer_hdr,
                files={"file": ("katalog.pdf", pdf_bytes, "application/pdf")},
            ).status_code,
            403,
        )

        # 2. Tolak magic bytes palsu, ZIP non-DOCX, ekstensi salah, mismatch slot & >15 MB (413)
        self.assertEqual(
            client.post(
                "/api/admin/portal-cms/upload-document",
                headers=self.admin_hdr,
                data={"doc_kind": "pdf"},
                files={"file": ("fake.pdf", b"<html>xss</html>", "application/pdf")},
            ).status_code,
            400,
        )
        self.assertEqual(
            client.post(
                "/api/admin/portal-cms/upload-document",
                headers=self.admin_hdr,
                data={"doc_kind": "docx"},
                files={"file": ("fake.docx", _make_plain_zip_bytes(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            ).status_code,
            400,
        )
        self.assertEqual(
            client.post(
                "/api/admin/portal-cms/upload-document",
                headers=self.admin_hdr,
                data={"doc_kind": "pdf"},
                files={"file": ("wrong.docx", docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            ).status_code,
            400,
        )
        self.assertEqual(
            client.post(
                "/api/admin/portal-cms/upload-document",
                headers=self.admin_hdr,
                data={"doc_kind": "pdf"},
                files={"file": ("evil.html", b"<script>alert(1)</script>", "text/html")},
            ).status_code,
            400,
        )
        oversize_pdf = b"%PDF-1.4\n" + (b"0" * (MAX_DOC_UPLOAD_BYTES + 1024))
        self.assertEqual(
            client.post(
                "/api/admin/portal-cms/upload-document",
                headers=self.admin_hdr,
                data={"doc_kind": "pdf"},
                files={"file": ("big.pdf", oversize_pdf, "application/pdf")},
            ).status_code,
            413,
        )

        # 3. Upload PDF & DOCX valid -> header aman, Range 206, & path traversal ditolak
        r_pdf = client.post(
            "/api/admin/portal-cms/upload-document",
            headers=self.admin_hdr,
            data={"doc_kind": "pdf"},
            files={"file": ("Katalog_Baru_2027.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(r_pdf.status_code, 200, r_pdf.text)
        pdf_url = r_pdf.json()["data"]["url"]
        self.assertTrue(pdf_url.startswith("/docs/portal/") and pdf_url.endswith(".pdf"))

        r_get_pdf = client.get(pdf_url)
        self.assertEqual(r_get_pdf.status_code, 200)
        self.assertEqual(r_get_pdf.headers.get("content-type"), "application/pdf")
        self.assertEqual(r_get_pdf.headers.get("x-content-type-options"), "nosniff")
        self.assertIn("inline;", r_get_pdf.headers.get("content-disposition", ""))
        self.assertEqual(r_get_pdf.content, pdf_bytes)

        r_pdf_range = client.get(pdf_url, headers={"Range": "bytes=0-7"})
        self.assertEqual(r_pdf_range.status_code, 206)
        self.assertEqual(r_pdf_range.content, b"%PDF-1.4")

        r_docx = client.post(
            "/api/admin/portal-cms/upload-document",
            headers=self.admin_hdr,
            data={"doc_kind": "docx"},
            files={"file": ("Katalog_Baru_2027.docx", docx_bytes, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
        )
        self.assertEqual(r_docx.status_code, 200, r_docx.text)
        docx_url = r_docx.json()["data"]["url"]
        self.assertTrue(docx_url.startswith("/docs/portal/") and docx_url.endswith(".docx"))

        r_get_docx = client.get(docx_url)
        self.assertEqual(r_get_docx.status_code, 200)
        self.assertEqual(r_get_docx.headers.get("x-content-type-options"), "nosniff")
        self.assertIn("attachment;", r_get_docx.headers.get("content-disposition", ""))

        # Path traversal & ekstensi non-dokumen wajib 404
        self.assertEqual(client.get("/docs/portal/..%2Fmain.py").status_code, 404)
        self.assertEqual(client.get("/docs/portal/evil.html").status_code, 404)

        # 4. Kaitkan ke CMS -> sinkron ke /api/home/training-catalog -> AuditLog tercatat -> Reset GC membersihkan berkas lama
        cms = client.get("/api/admin/portal-cms", headers=self.admin_hdr).json()["data"]
        cms["about"]["catalog_doc_pdf_url"] = pdf_url
        cms["about"]["catalog_doc_docx_url"] = docx_url
        r_save = client.put("/api/admin/portal-cms", headers=self.admin_hdr, json=cms)
        self.assertEqual(r_save.status_code, 200, r_save.text)

        r_cat = client.get("/api/home/training-catalog")
        self.assertEqual(r_cat.status_code, 200, r_cat.text)
        self.assertEqual(r_cat.json()["data"]["document"]["pdf_url"], pdf_url)
        self.assertEqual(r_cat.json()["data"]["document"]["docx_url"], docx_url)

        db = SessionLocal()
        try:
            aud = (
                db.query(AuditLog)
                .filter(AuditLog.aksi == "UPLOAD_PORTAL_DOCUMENT")
                .order_by(AuditLog.id_audit.desc())
                .first()
            )
            self.assertIsNotNone(aud)
        finally:
            db.close()

        # Reset CMS -> PDF & DOCX lama di /docs/portal/ otomatis dibersihkan (404)
        r_reset = client.post("/api/admin/portal-cms/reset", headers=self.admin_hdr)
        self.assertEqual(r_reset.status_code, 200, r_reset.text)
        self.assertEqual(client.get(pdf_url).status_code, 404)
        self.assertEqual(client.get(docx_url).status_code, 404)

    def test_07_header_branding_logo_upload_sync_and_gc(self):
        import json

        # 1. Default branding tersedia pada endpoint publik /api/home/portal-cms
        r_pub = client.get("/api/home/portal-cms")
        self.assertEqual(r_pub.status_code, 200, r_pub.text)
        brand0 = r_pub.json()["data"]["branding"]
        self.assertEqual(brand0["primary_logo_url"], "/assets/images/pln_logo.png")
        self.assertEqual(brand0["secondary_logo_url"], "/assets/images/tdc_logo.png")
        self.assertTrue(brand0["show_secondary_logo"])
        self.assertEqual(brand0["portal_name"], "Manajemen TDC")
        self.assertEqual(brand0["console_name"], "Manajemen TDC")
        self.assertEqual(brand0["monitoring_name"], "Monitoring TDC")

        # 2. Tolak URL berbahaya & URL video untuk slot logo header
        cms = client.get("/api/admin/portal-cms", headers=self.admin_hdr).json()["data"]
        bad_cms = json.loads(json.dumps(cms))
        bad_cms["branding"]["primary_logo_url"] = "javascript:alert(1)"
        self.assertEqual(client.put("/api/admin/portal-cms", headers=self.admin_hdr, json=bad_cms).status_code, 400)

        vid_cms = json.loads(json.dumps(cms))
        vid_cms["branding"]["primary_logo_url"] = "/assets/media/tdc_beranda_hero.mp4"
        self.assertEqual(client.put("/api/admin/portal-cms", headers=self.admin_hdr, json=vid_cms).status_code, 400)

        # 3. Unggah logo PNG baru -> simpan branding -> verifikasi sinkron di /api/home/portal-cms & penyajian gambar
        img_buf = io.BytesIO()
        Image.new("RGBA", (120, 120), (0, 90, 156, 255)).save(img_buf, format="PNG")
        r_up = client.post(
            "/api/admin/portal-cms/upload-media",
            headers=self.admin_hdr,
            files={"file": ("logo_baru.png", img_buf.getvalue(), "image/png")},
        )
        self.assertEqual(r_up.status_code, 200, r_up.text)
        logo_url = r_up.json()["data"]["url"]
        self.assertTrue(logo_url.startswith("/images/portal/"))

        cms["branding"]["primary_logo_url"] = logo_url
        cms["branding"]["portal_name"] = "TDC Academy NPS"
        cms["branding"]["console_name"] = "Console TDC Academy"
        cms["branding"]["monitoring_name"] = "Sertifikasi TDC Academy"
        cms["branding"]["org_subtitle"] = "PT PLN NPS · ACADEMY"
        cms["branding"]["show_secondary_logo"] = False

        r_save = client.put("/api/admin/portal-cms", headers=self.admin_hdr, json=cms)
        self.assertEqual(r_save.status_code, 200, r_save.text)
        saved_brand = r_save.json()["data"]["branding"]
        self.assertEqual(saved_brand["primary_logo_url"], logo_url)
        self.assertEqual(saved_brand["portal_name"], "TDC Academy NPS")
        self.assertEqual(saved_brand["console_name"], "Console TDC Academy")
        self.assertEqual(saved_brand["monitoring_name"], "Sertifikasi TDC Academy")
        self.assertFalse(saved_brand["show_secondary_logo"])

        r_pub2 = client.get("/api/home/portal-cms")
        self.assertEqual(r_pub2.status_code, 200)
        self.assertEqual(r_pub2.json()["data"]["branding"]["primary_logo_url"], logo_url)
        self.assertEqual(r_pub2.json()["data"]["branding"]["monitoring_name"], "Sertifikasi TDC Academy")
        self.assertEqual(client.get(logo_url).status_code, 200)

        # 4. Verifikasi UI ketiga halaman telah terikat ke branding dinamis
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for rel, needle in [
            (os.path.join("views", "reservasi", "dashboard.html"), "portalBranding.console_name"),
            (os.path.join("views", "reservasi", "index.html"), "portalBrand.portal_name"),
            (os.path.join("views", "index.html"), 'id="brandLogoImg"'),
            (os.path.join("public", "js", "main.js"), "initMonitoringBranding"),
        ]:
            with open(os.path.join(repo_root, rel), "r", encoding="utf-8") as fh:
                self.assertIn(needle, fh.read(), f"{rel} wajib berisi {needle}")

        # 5. Reset CMS -> logo lama yang sudah tidak dirujuk dibersihkan GC (404) & kembali ke default
        r_reset = client.post("/api/admin/portal-cms/reset", headers=self.admin_hdr)
        self.assertEqual(r_reset.status_code, 200, r_reset.text)
        self.assertEqual(r_reset.json()["data"]["branding"]["primary_logo_url"], "/assets/images/pln_logo.png")
        self.assertEqual(client.get(logo_url).status_code, 404)

    def test_08_contact_cms_brochure_upload_validation_and_gc(self):
        import json

        # 1. Default kontak & brosur HD tersedia pada /api/home/portal-cms
        r_pub = client.get("/api/home/portal-cms")
        self.assertEqual(r_pub.status_code, 200, r_pub.text)
        c0 = r_pub.json()["data"]["contact"]
        self.assertEqual(c0["cta_brochure_label"], "Brosur HD")
        self.assertTrue(c0["brochure_url"].startswith("/assets/images/tdc_contact_brochure.jpg"))
        self.assertGreaterEqual(len(c0["helpdesk_categories"]), 5)

        # 2. Validasi keamanan URL brosur (tolak JS/video) & map_url (wajib http/https)
        cms = client.get("/api/admin/portal-cms", headers=self.admin_hdr).json()["data"]
        bad_url = json.loads(json.dumps(cms))
        bad_url["contact"]["brochure_url"] = "javascript:alert(1)"
        self.assertEqual(client.put("/api/admin/portal-cms", headers=self.admin_hdr, json=bad_url).status_code, 400)

        vid_url = json.loads(json.dumps(cms))
        vid_url["contact"]["brochure_url"] = "/assets/media/tdc_beranda_hero.mp4"
        self.assertEqual(client.put("/api/admin/portal-cms", headers=self.admin_hdr, json=vid_url).status_code, 400)

        bad_map = json.loads(json.dumps(cms))
        bad_map["contact"]["map_url"] = "/relative-not-http"
        self.assertEqual(client.put("/api/admin/portal-cms", headers=self.admin_hdr, json=bad_map).status_code, 400)

        # 3. Upload gambar brosur HD baru -> simpan -> sinkron ke publik
        jpg = _make_jpeg_bytes(size=(1024, 1536), color=(0, 90, 156))
        r_up = client.post(
            "/api/admin/portal-cms/upload-media",
            headers=self.admin_hdr,
            files={"file": ("brosur_kontak_hd.jpg", jpg, "image/jpeg")},
        )
        self.assertEqual(r_up.status_code, 200, r_up.text)
        brochure_url = r_up.json()["data"]["url"]
        self.assertTrue(brochure_url.startswith("/images/portal/"))

        cms["contact"]["brochure_url"] = brochure_url
        cms["contact"]["brochure_title"] = "Katalog Produk TDC Edisi 2027"
        cms["contact"]["cta_brochure_label"] = "Unduh Brosur 2027"
        cms["contact"]["directory_title"] = "Sekretariat & Layanan Resmi TDC"
        cms["contact"]["helpdesk_title"] = "Formulir Konsultasi Pelatihan"
        cms["contact"]["helpdesk_categories"] = ["Reservasi Ruangan", "Training Custom", "Lainnya"]

        r_save = client.put("/api/admin/portal-cms", headers=self.admin_hdr, json=cms)
        self.assertEqual(r_save.status_code, 200, r_save.text)
        saved_c = r_save.json()["data"]["contact"]
        self.assertEqual(saved_c["brochure_url"], brochure_url)
        self.assertEqual(saved_c["cta_brochure_label"], "Unduh Brosur 2027")
        self.assertEqual(saved_c["helpdesk_categories"], ["Reservasi Ruangan", "Training Custom", "Lainnya"])
        self.assertEqual(client.get(brochure_url).status_code, 200)

        r_pub2 = client.get("/api/home/portal-cms")
        self.assertEqual(r_pub2.status_code, 200)
        self.assertEqual(r_pub2.json()["data"]["contact"]["brochure_url"], brochure_url)
        self.assertEqual(r_pub2.json()["data"]["contact"]["directory_title"], "Sekretariat & Layanan Resmi TDC")

        # 4. Pastikan UI portal publik & dashboard console sudah terhubung
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for rel, needle in [
            (os.path.join("views", "reservasi", "index.html"), "cmsContact.brochure_url"),
            (os.path.join("views", "reservasi", "index.html"), "cmsContact.helpdesk_title"),
            (os.path.join("views", "reservasi", "dashboard.html"), "portalCmsForm.contact.brochure_url"),
            (os.path.join("views", "reservasi", "dashboard.html"), "contact_brochure"),
        ]:
            with open(os.path.join(repo_root, rel), "r", encoding="utf-8") as fh:
                self.assertIn(needle, fh.read(), f"{rel} wajib berisi {needle}")

        # 5. Reset -> file brosur unggahan lama dibersihkan GC (404) & kembali default
        r_reset = client.post("/api/admin/portal-cms/reset", headers=self.admin_hdr)
        self.assertEqual(r_reset.status_code, 200, r_reset.text)
        self.assertTrue(r_reset.json()["data"]["contact"]["brochure_url"].startswith("/assets/images/tdc_contact_brochure.jpg"))
        self.assertEqual(client.get(brochure_url).status_code, 404)

    def test_09_full_portal_cms_services_agenda_matrix_chrome(self):
        import json

        # 1. Default semua seksi baru tersedia di /api/home/portal-cms
        r_pub = client.get("/api/home/portal-cms")
        self.assertEqual(r_pub.status_code, 200, r_pub.text)
        data = r_pub.json()["data"]
        for key in ("services", "agenda", "matrix", "chrome"):
            self.assertIn(key, data, f"Seksi CMS '{key}' wajib tersedia")
        self.assertEqual(data["services"]["hero_title_accent"], "{room_count} Ruangan TDC")
        self.assertGreaterEqual(len(data["services"]["sop_steps"]), 4)
        self.assertGreaterEqual(len(data["services"]["k3_rules"]), 6)
        self.assertEqual(data["home"]["floor_explorer_all_label"], "Semua ({room_count})")
        self.assertTrue(data["chrome"]["footer_org_url"].startswith("https://"))

        # 2. Validasi keamanan footer_org_url (tolak javascript:/relative) & sanitasi ikon SOP
        cms = client.get("/api/admin/portal-cms", headers=self.admin_hdr).json()["data"]
        bad_footer = json.loads(json.dumps(cms))
        bad_footer["chrome"]["footer_org_url"] = "javascript:alert(1)"
        self.assertEqual(client.put("/api/admin/portal-cms", headers=self.admin_hdr, json=bad_footer).status_code, 400)

        rel_footer = json.loads(json.dumps(cms))
        rel_footer["chrome"]["footer_org_url"] = "/relative-not-http"
        self.assertEqual(client.put("/api/admin/portal-cms", headers=self.admin_hdr, json=rel_footer).status_code, 400)

        # 3. Simpan perubahan seluruh seksi baru -> verifikasi persistensi & fallback ikon invalid
        cms["services"]["hero_title"] = "Katalog Fasilitas"
        cms["services"]["hero_title_accent"] = "{room_count} Unit Siap Pakai"
        cms["services"]["sop_steps"][0]["icon"] = "invalid icon<script>"
        cms["services"]["sop_steps"].append({
            "title": "Evaluasi Akhir",
            "icon": "mdi-star-outline",
            "summary": "Isi survei kepuasan layanan.",
            "detail": "Opsional untuk peningkatan mutu.",
        })
        cms["services"]["k3_rules"].append({
            "idx": "07",
            "title": "Akses Kartu",
            "desc": "Wajib menggunakan ID card peserta selama di area gedung.",
        })
        cms["agenda"]["hero_title"] = "Jadwal Terpadu"
        cms["matrix"]["hero_accent_unused"] = "ignore"
        cms["matrix"]["hero_title_accent"] = "07:30–16:30 WIB"
        cms["chrome"]["nav_services"] = "Fasilitas"
        cms["chrome"]["footer_tagline"] = "Learning & Simulator Center."

        r_save = client.put("/api/admin/portal-cms", headers=self.admin_hdr, json=cms)
        self.assertEqual(r_save.status_code, 200, r_save.text)
        saved = r_save.json()["data"]
        self.assertEqual(saved["services"]["hero_title"], "Katalog Fasilitas")
        self.assertEqual(saved["services"]["hero_title_accent"], "{room_count} Unit Siap Pakai")
        self.assertEqual(saved["services"]["sop_steps"][0]["icon"], "mdi-calendar-plus")
        self.assertEqual(len(saved["services"]["sop_steps"]), 5)
        self.assertEqual(len(saved["services"]["k3_rules"]), 7)
        self.assertEqual(saved["agenda"]["hero_title"], "Jadwal Terpadu")
        self.assertEqual(saved["matrix"]["hero_title_accent"], "07:30–16:30 WIB")
        self.assertEqual(saved["chrome"]["nav_services"], "Fasilitas")
        self.assertEqual(saved["chrome"]["footer_tagline"], "Learning & Simulator Center.")

        # 4. Pastikan portal publik & dashboard terikat ke CMS penuh dan menu bernama 'Kustomisasi Portal'
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(repo_root, "views", "reservasi", "index.html"), "r", encoding="utf-8") as fh:
            idx_src = fh.read()
        for needle in (
            "cmsServices.hero_title_accent",
            "cmsServices.sop_steps",
            "cmsServices.k3_rules",
            "cmsAgenda.hero_title",
            "cmsMatrix.meta_count_text",
            "cmsChrome.nav_services",
            "cmsChrome.footer_org_url",
            "cmsHome.floor_explorer_all_label",
        ):
            self.assertIn(needle, idx_src, f"index.html wajib berisi {needle}")

        with open(os.path.join(repo_root, "views", "reservasi", "dashboard.html"), "r", encoding="utf-8") as fh:
            dash_src = fh.read()
        for needle in (
            "Kustomisasi Portal",
            "Layanan, Agenda &amp; Slot",
            "Navigasi &amp; Footer",
            "portalCmsForm.services.hero_title_accent",
            "portalCmsForm.agenda.hero_title",
            "portalCmsForm.matrix.hero_title",
            "portalCmsForm.chrome.nav_services",
            "cms-pv-shell",
            "cmsPreviewMode",
            "focusCmsField",
            "cmsLiveRoomCount",
        ):
            self.assertIn(needle, dash_src, f"dashboard.html wajib berisi {needle}")

        # 5. Reset ke default
        r_reset = client.post("/api/admin/portal-cms/reset", headers=self.admin_hdr)
        self.assertEqual(r_reset.status_code, 200, r_reset.text)
        self.assertEqual(r_reset.json()["data"]["services"]["hero_title_accent"], "{room_count} Ruangan TDC")
        self.assertEqual(r_reset.json()["data"]["chrome"]["nav_services"], "Layanan")


if __name__ == "__main__":
    unittest.main()
