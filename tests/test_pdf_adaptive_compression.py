# ============================================================================
# KATEGORI        : TESTING - KOMPRESI PDF ADAPTIF PER HALAMAN & ENV OVERRIDE
# FUNGSI          : Menguji get_pdf_base_target_bytes, compute_adaptive_pdf_target,
#                   optimize_pdf, prepare_pdf_for_storage, dan storage_usage()
#                   pada berbagai jumlah halaman serta override PDF_TARGET_BYTES.
# CARI            : [CARI: test kompresi PDF adaptif, PDF_TARGET_BYTES, compute_adaptive_pdf_target]
# TITIK UBAH UTAMA: _make_scan_pdf, TestAdaptivePdfCompression
# ============================================================================

import io
import os
import random
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import config/services

import pymupdf  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from config.settings import settings  # noqa: E402
from services.dokumen_service import (  # noqa: E402
    DEFAULT_SINGLE_PAGE_TARGET_BYTES,
    MAX_ADAPTIVE_TARGET_BYTES,
    MIN_TARGET_BYTES,
    compute_adaptive_pdf_target,
    get_pdf_base_target_bytes,
    optimize_pdf,
    prepare_pdf_for_storage,
    storage_usage,
)


def _make_scan_pdf(
    pages: int = 1,
    width: int = 2480,
    height: int = 3508,
    noise_points: int = 90000,
    quality: int = 96,
    seed: int = 7,
) -> bytes:
    """Bangun PDF scan sintetis dengan jumlah halaman & kualitas JPEG terkendali."""
    rng = random.Random(seed)
    doc = pymupdf.open()
    for p_idx in range(pages):
        img = Image.new("RGB", (width, height), (248, 246, 238))
        draw = ImageDraw.Draw(img)
        for _ in range(noise_points):
            x, y = rng.randrange(width), rng.randrange(height)
            c = rng.randint(150, 250)
            draw.point((x, y), (c, c, c))
        for i in range(30):
            y0 = 200 + i * max(10, (height - 400) // 35)
            draw.rectangle([width // 12, y0, (width * 11) // 12, y0 + max(8, height // 120)], fill=(30 + p_idx * 5, 30, 30))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=quality)
        page = doc.new_page(width=595, height=842)
        page.insert_image(page.rect, stream=buf.getvalue())
    raw = doc.tobytes()
    doc.close()
    return raw


def _env_without_pdf_target() -> dict:
    env = os.environ.copy()
    env.pop("PDF_TARGET_BYTES", None)
    return env


class TestAdaptivePdfCompression(unittest.TestCase):
    """Verifikasi kompresi adaptif per halaman & pembacaan dinamis PDF_TARGET_BYTES."""

    def test_default_base_target_and_env_override(self):
        with patch.dict(os.environ, _env_without_pdf_target(), clear=True):
            self.assertEqual(settings.pdf_target_bytes, 512000)
            self.assertEqual(get_pdf_base_target_bytes(), DEFAULT_SINGLE_PAGE_TARGET_BYTES)
            self.assertEqual(get_pdf_base_target_bytes(), 307200)

        with patch.dict(os.environ, {"PDF_TARGET_BYTES": "262144"}):
            self.assertEqual(get_pdf_base_target_bytes(), 262144)

        with patch.dict(os.environ, {"PDF_TARGET_BYTES": "1024"}):
            self.assertEqual(get_pdf_base_target_bytes(), MIN_TARGET_BYTES)

    def test_small_pdf_returned_identically_without_recompression(self):
        small = _make_scan_pdf(pages=1, width=900, height=1200, noise_points=3000, quality=70, seed=11)
        self.assertLess(len(small), 307200)
        with patch.dict(os.environ, _env_without_pdf_target(), clear=True):
            out, info, orig_len = prepare_pdf_for_storage(small)
        self.assertEqual(out, small)
        self.assertEqual(orig_len, len(small))
        self.assertFalse(info["dioptimalkan"])
        self.assertEqual(info["target_bytes"], 307200)

    def test_single_page_large_scan_compressed_to_300kb(self):
        big_1p = _make_scan_pdf(pages=1, width=2480, height=3508, noise_points=90000, quality=96, seed=7)
        self.assertGreater(len(big_1p), 900 * 1024)
        with patch.dict(os.environ, _env_without_pdf_target(), clear=True):
            out, info, orig_len = prepare_pdf_for_storage(big_1p)
        self.assertEqual(orig_len, len(big_1p))
        self.assertTrue(info["dioptimalkan"])
        self.assertEqual(info["target_bytes"], 307200)
        self.assertEqual(info["jumlah_halaman"], 1)
        self.assertLessEqual(len(out), 307200)
        doc = pymupdf.open(stream=out, filetype="pdf")
        try:
            self.assertEqual(doc.page_count, 1)
            self.assertGreaterEqual(doc[0].get_images()[0][2], 1000)
        finally:
            doc.close()

    def test_multipage_pdf_uses_adaptive_target_and_preserves_pages(self):
        with patch.dict(os.environ, _env_without_pdf_target(), clear=True):
            # 2-page PDF di antara 300 KB dan 500 KB tidak perlu dikompres ulang
            two_page_mid = _make_scan_pdf(pages=2, width=1200, height=1700, noise_points=5000, quality=88, seed=21)
            self.assertGreater(len(two_page_mid), 307200)
            self.assertLessEqual(len(two_page_mid), 512000)
            out_mid, info_mid, _ = prepare_pdf_for_storage(two_page_mid)
            self.assertEqual(out_mid, two_page_mid)
            self.assertFalse(info_mid["dioptimalkan"])
            self.assertEqual(info_mid["jumlah_halaman"], 2)
            self.assertEqual(info_mid["target_bytes"], 512000)

            # 3-page PDF besar > 900 KB mendapat target 300 KB + 2 * 200 KB = 700 KB (716800 B)
            three_page_big = _make_scan_pdf(pages=3, width=2000, height=2800, noise_points=65000, quality=94, seed=31)
            self.assertGreater(len(three_page_big), 900 * 1024)
            out_3p, info_3p, _ = prepare_pdf_for_storage(three_page_big)
            self.assertTrue(info_3p["dioptimalkan"])
            self.assertEqual(info_3p["jumlah_halaman"], 3)
            self.assertEqual(info_3p["target_bytes"], 716800)
            self.assertLessEqual(len(out_3p), 716800)
            doc = pymupdf.open(stream=out_3p, filetype="pdf")
            try:
                self.assertEqual(doc.page_count, 3)
            finally:
                doc.close()

            # 10-page PDF dibatasi plafon MAX_ADAPTIVE_TARGET_BYTES (1.5 MB)
            ten_page_doc = pymupdf.open()
            for _ in range(10):
                ten_page_doc.new_page(width=595, height=842)
            ten_page_raw = ten_page_doc.tobytes()
            ten_page_doc.close()
            eff_10p, count_10p = compute_adaptive_pdf_target(ten_page_raw)
            self.assertEqual(count_10p, 10)
            self.assertEqual(eff_10p, MAX_ADAPTIVE_TARGET_BYTES)

    def test_explicit_target_is_strictly_honored_without_page_scaling(self):
        two_page_mid = _make_scan_pdf(pages=2, width=1200, height=1700, noise_points=5000, quality=88, seed=21)
        self.assertGreater(len(two_page_mid), 256000)
        with patch.dict(os.environ, _env_without_pdf_target(), clear=True):
            out, info = optimize_pdf(two_page_mid, target=256000)
        self.assertEqual(info["target_bytes"], 256000)
        self.assertNotIn("jumlah_halaman", info)
        self.assertTrue(info["dioptimalkan"])
        self.assertLessEqual(len(out), 256000)

    def test_storage_usage_reflects_dynamic_env_target(self):
        mock_db = MagicMock()
        mock_db.query.return_value.one.return_value = (3, 300000, 900000)
        with patch.dict(os.environ, _env_without_pdf_target(), clear=True):
            self.assertEqual(storage_usage(mock_db)["target_per_berkas_kb"], 300)
        with patch.dict(os.environ, {"PDF_TARGET_BYTES": "262144"}):
            self.assertEqual(storage_usage(mock_db)["target_per_berkas_kb"], 256)


if __name__ == "__main__":
    unittest.main()
