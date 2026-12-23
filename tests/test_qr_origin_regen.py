"""Hermetic unit test: deteksi & regenerasi QR PDF sertifikat yang masih memakai IP/origin lama."""

import os
import sys
import unittest
import uuid
from datetime import date
from unittest import mock

import pymupdf

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import tests._isolated_env  # noqa: E402,F401

from config.database import SessionLocal, init_database  # noqa: E402
from models import SertifikatEksternal  # noqa: E402
from services.dokumen_service import create_dokumen, read_dokumen  # noqa: E402
from services.sertifikat_eksternal_service import (  # noqa: E402
    _pdf_has_mismatched_qr_origin,
    ensure_all_certificates_have_qr_tokens,
)


def _make_pdf_with_uri(uri: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=400, height=200)
    page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(10, 10, 100, 100), "uri": uri})
    data = doc.tobytes()
    doc.close()
    return data


def _extract_uris(raw_pdf: bytes) -> list[str]:
    doc = pymupdf.open(stream=raw_pdf, filetype="pdf")
    try:
        return [str(lnk.get("uri") or "") for page in doc for lnk in page.get_links() if lnk.get("uri")]
    finally:
        doc.close()


class TestQrOriginRegen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_database()

    def test_detects_old_ip_and_wrong_scheme(self):
        old_ip_pdf = _make_pdf_with_uri("http://103.157.97.105/verify/cert/abc123")
        old_http_pdf = _make_pdf_with_uri("http://tdc-npservices.com/verify/cert/abc123")
        local_pdf = _make_pdf_with_uri("http://127.0.0.1:8000/verify/cert/abc123")
        ok_pdf = _make_pdf_with_uri("https://tdc-npservices.com/verify/cert/abc123")

        canon = "https://tdc-npservices.com/verify/cert/check"
        self.assertTrue(_pdf_has_mismatched_qr_origin(old_ip_pdf, canon))
        self.assertTrue(_pdf_has_mismatched_qr_origin(old_http_pdf, canon))
        self.assertTrue(_pdf_has_mismatched_qr_origin(local_pdf, canon))
        self.assertFalse(_pdf_has_mismatched_qr_origin(ok_pdf, canon))

        # Saat canonical adalah localhost/dev lokal, jangan churn PDF.
        self.assertFalse(_pdf_has_mismatched_qr_origin(old_ip_pdf, "http://127.0.0.1:8000/verify/cert/check"))
        self.assertFalse(_pdf_has_mismatched_qr_origin(old_ip_pdf, "http://localhost:8000/verify/cert/check"))

    def test_ensure_regenerates_old_ip_studio_pdf_only_and_is_idempotent(self):
        tag = uuid.uuid4().hex[:8]
        tok_studio = f"tok-studio-{tag}"
        tok_mig = f"tok-mig-{tag}"
        db = SessionLocal()
        try:
            old_studio_pdf = _make_pdf_with_uri(f"http://103.157.97.105/verify/cert/{tok_studio}")
            old_migrated_pdf = _make_pdf_with_uri(f"http://103.157.97.105/verify/cert/{tok_mig}")

            studio_cert = SertifikatEksternal(
                nomor_sertifikat=f"QR-TEST-STUDIO-{tag}",
                nama_peserta="PESERTA STUDIO QR",
                instansi="PT Test QR",
                judul_pelatihan="Training QR Origin",
                tgl_terbit=date(2026, 12, 1),
                qr_token=tok_studio,
                source_origin="STUDIO_EKSTERNAL",
                nama_penandatangan="PENANDATANGAN UJI",
                jabatan_penandatangan="VP TDC",
            )
            migrated_cert = SertifikatEksternal(
                nomor_sertifikat=f"QR-TEST-MIG-{tag}",
                nama_peserta="PESERTA ARSIP SCAN",
                instansi="PT Test Arsip",
                judul_pelatihan="Arsip Scan Asli",
                tgl_terbit=date(2026, 12, 1),
                qr_token=tok_mig,
                source_origin="MIGRATED_NON_NID_SERTIFIKASI",
            )
            db.add_all([studio_cert, migrated_cert])
            db.flush()

            d1, _ = create_dokumen(
                db=db,
                kategori="sertifikat_eksternal",
                ref_id=studio_cert.id_sertifikat_eksternal,
                id_pegawai=None,
                file_name="studio_old.pdf",
                raw=old_studio_pdf,
                optimize=False,
            )
            d2, _ = create_dokumen(
                db=db,
                kategori="sertifikat_eksternal",
                ref_id=migrated_cert.id_sertifikat_eksternal,
                id_pegawai=None,
                file_name="migrated_scan.pdf",
                raw=old_migrated_pdf,
                optimize=False,
            )
            studio_cert.id_dokumen = d1.id_dokumen
            migrated_cert.id_dokumen = d2.id_dokumen
            db.commit()

            with mock.patch.dict(os.environ, {"PUBLIC_BASE_URL": "https://tdc-npservices.com"}, clear=False):
                first_count = ensure_all_certificates_have_qr_tokens(db, base_url="http://103.157.97.105")
                self.assertGreaterEqual(first_count, 1)

                refreshed_studio = read_dokumen(db, studio_cert.id_dokumen)["bytes"]
                self.assertIn(
                    f"https://tdc-npservices.com/verify/cert/{tok_studio}",
                    _extract_uris(refreshed_studio),
                )

                # Arsip scan non-Studio tidak boleh disentuh.
                untouched_migrated = read_dokumen(db, migrated_cert.id_dokumen)["bytes"]
                self.assertEqual(untouched_migrated, old_migrated_pdf)

                # Run kedua wajib idempoten (0 update).
                second_count = ensure_all_certificates_have_qr_tokens(db, base_url="http://103.157.97.105")
                self.assertEqual(second_count, 0)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
