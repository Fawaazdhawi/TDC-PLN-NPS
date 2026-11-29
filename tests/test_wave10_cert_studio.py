# ============================================================================
# KATEGORI        : TESTING - WAVE 10 FASE 5 (CERTIFICATE STUDIO V2)
# FUNGSI          : Menguji penyimpanan layout_version 2, sanitasi/clamping A4,
#                   audit UPDATE_TEMPLATE_LAYOUT, render preview-pdf, dan regresi v1.
# CARI            : [CARI: test wave 10 studio, layout_version 2, clamping A4, preview-pdf, RBAC layout]
# TITIK UBAH UTAMA: _login_headers, _make_blank_template_png, TestWave10CertStudio
# ============================================================================

"""
Test Suite Wave 10 (Fase 5 — Certificate Layout Studio v2):
- Simpan layout_version: 2 (custom x/y, color #0F766E, bold/italic, visible=False, resized QR)
- Sanitasi & clamping koordinat out-of-bounds + pencatatan AuditLog UPDATE_TEMPLATE_LAYOUT
- Render preview-pdf (`%PDF-`, <= 250 KB) menghormati `visible=False` & posisi baru
- Regresi backward compatibility template v1 lama
- Proteksi RBAC endpoint layout
"""

import io
import json
import os
import sys
import unittest

import pymupdf
from fastapi.testclient import TestClient
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import tests._isolated_env  # noqa: F401,E402

import main  # noqa: F401,E402
from config.database import SessionLocal  # noqa: E402
from models import AuditLog  # noqa: E402
from models.sertifikat_eksternal import TemplateSertifikatEksternal  # noqa: E402
from services.state_backend import get_state_backend  # noqa: E402

client = TestClient(main.app)


def _login_headers(nid: str, pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _make_blank_template_png() -> bytes:
    img = Image.new("RGB", (842, 595), (252, 252, 253))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# Suite pengujian Studio Sertifikat v2: validasi koordinat, preview PDF, dan regresi v1
class TestWave10CertStudio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        get_state_backend().delete_prefix("rl:")
        cls.admin_hdr = _login_headers("8810001A")
        cls.viewer_hdr = _login_headers("9510004D")

        png_bytes = _make_blank_template_png()
        r = client.post(
            "/api/sertifikat-eksternal/template-desain/upload",
            headers=cls.admin_hdr,
            files={"file": ("studio_test_tpl.png", png_bytes, "image/png")},
            data={
                "nama_template": "Template Uji Studio Wave 10",
                "kategori_template": "Umum / Korporat",
                "catatan": "Untuk uji studio tata letak v2",
            },
        )
        assert r.status_code == 200, r.text
        cls.tpl_id = int(r.json()["data"]["id_template"])

    @classmethod
    def tearDownClass(cls):
        try:
            client.delete(f"/api/sertifikat-eksternal/template-desain/{cls.tpl_id}", headers=cls.admin_hdr)
            client.post("/api/sertifikat-eksternal/template-desain/reset-default", headers=cls.admin_hdr)
        except Exception:
            pass

    def test_01_v2_layout_save_clamp_audit_and_preview_pdf(self):
        payload = {
            "layout_version": 2,
            "nomor": {"x": 180.0, "y": 140.0, "size": 12.0, "align": "left", "color": "#0F766E", "bold": True, "italic": False, "visible": True},
            "nama": {"x": 432.0, "y": 245.0, "size": 26.0, "align": "center", "color": "#0F766E", "bold": True, "italic": True, "visible": True},
            "nid": {"x": 420.96, "y": 270.0, "size": 13.5, "align": "center", "visible": False},
            "instansi": {"x": 420.96, "y": 290.0, "size": 13.0, "align": "center", "visible": True},
            "pelaksanaan": {"x": 9999.0, "y": -50.0, "size": 999.0, "align": "invalid_align", "color": "badcolor"},
            "signer": {
                "x": 620.0,
                "y_nama": 460.0,
                "y_jabatan": 478.0,
                "y_unit": 492.0,
                "size_nama": 13.5,
                "size_jabatan": 10.5,
                "size_unit": 10.5,
                "line_gap": 18.0,
                "align": "right",
                "color": "#0A2652",
                "bold": True,
                "italic": False,
                "visible": True,
            },
            "signature_image": {
                "x": 365.96,
                "y": 412.0,
                "width": 999.0,
                "height": 4.0,
                "keep_aspect": True,
                "visible": True,
            },
            "show_signer": True,
            "show_qr": True,
            "qr_with_logo": False,
            "qr_code": {"x": 65.0, "y": 440.0, "size": 88.0, "show_caption": True, "caption": "Verifikasi Resmi", "with_logo": False, "visible": True},
        }
        r_put = client.put(
            f"/api/sertifikat-eksternal/template-desain/{self.tpl_id}/layout",
            headers=self.admin_hdr,
            json=payload,
        )
        self.assertEqual(r_put.status_code, 200, r_put.text)
        saved_cfg = r_put.json()["data"]["layout_config"]
        self.assertEqual(saved_cfg["layout_version"], 2)
        self.assertEqual(saved_cfg["nama"]["color"], "#0F766E")
        self.assertEqual(saved_cfg["nama"]["italic"], True)
        self.assertEqual(saved_cfg["nid"]["visible"], False)
        self.assertEqual(saved_cfg["signature_image"]["width"], 420.0)
        self.assertEqual(saved_cfg["signature_image"]["height"], 12.0)
        self.assertEqual(saved_cfg["qr_code"]["size"], 88.0)
        # Out-of-bounds clamping check
        self.assertEqual(saved_cfg["pelaksanaan"]["x"], 841.92)
        self.assertEqual(saved_cfg["pelaksanaan"]["y"], 0.0)
        self.assertEqual(saved_cfg["pelaksanaan"]["size"], 72.0)
        self.assertEqual(saved_cfg["pelaksanaan"]["align"], "center")

        with SessionLocal() as db:
            audit_row = (
                db.query(AuditLog)
                .filter(
                    AuditLog.aksi == "UPDATE_TEMPLATE_LAYOUT",
                    AuditLog.entitas_id == str(self.tpl_id),
                )
                .order_by(AuditLog.id_audit.desc())
                .first()
            )
            self.assertIsNotNone(audit_row)

        r_pdf = client.post(
            f"/api/sertifikat-eksternal/template-desain/{self.tpl_id}/preview-pdf",
            headers=self.admin_hdr,
            json={"layout": saved_cfg},
        )
        self.assertEqual(r_pdf.status_code, 200)
        self.assertIn("application/pdf", r_pdf.headers.get("content-type", ""))
        self.assertTrue(r_pdf.content.startswith(b"%PDF-"))
        self.assertLessEqual(len(r_pdf.content), 250 * 1024)

        doc = pymupdf.open(stream=r_pdf.content, filetype="pdf")
        full_text = "\n".join(p.get_text("text") for p in doc)
        doc.close()
        self.assertIn("AGUSLIM PUTRA", full_text)
        self.assertNotIn("8816073TN", full_text)

    def test_02_legacy_v1_layout_regression_pdf(self):
        v1_layout = {
            "nomor": {"x": 420.96, "y": 155.0, "size": 11.5, "align": "center"},
            "show_subtitle": False,
            "nama": {"y": 252.0, "size": 28.0},
            "nid": {"y": 273.0, "size": 13.5},
            "instansi": {"y": 285.0, "size": 13.0},
            "recognition": {"y": 300.0, "size": 13.5},
            "judul": {"y": 330.0, "size": 21.0},
            "kota_tgl": {"x": 710.0, "y": 445.0, "size": 11.0, "align": "right"},
            "show_signer": True,
            "show_qr": True,
            "qr_code": {"x": 75.0, "y": 475.0, "size": 62.0, "show_caption": True, "caption": "Scan Verifikasi"},
        }
        with SessionLocal() as db:
            tpl = db.query(TemplateSertifikatEksternal).filter_by(id_template=self.tpl_id).first()
            tpl.layout_config = json.dumps(v1_layout)
            db.commit()

        r_pdf = client.post(
            f"/api/sertifikat-eksternal/template-desain/{self.tpl_id}/preview-pdf",
            headers=self.admin_hdr,
            json={"layout": v1_layout},
        )
        self.assertEqual(r_pdf.status_code, 200)
        self.assertTrue(r_pdf.content.startswith(b"%PDF-"))
        self.assertLessEqual(len(r_pdf.content), 250 * 1024)
        doc = pymupdf.open(stream=r_pdf.content, filetype="pdf")
        full_text = "\n".join(p.get_text("text") for p in doc)
        doc.close()
        self.assertIn("AGUSLIM PUTRA", full_text)
        self.assertIn("8816073TN", full_text)

    def test_03_rbac_layout_update(self):
        r_anon = client.put(
            f"/api/sertifikat-eksternal/template-desain/{self.tpl_id}/layout",
            json={"layout_version": 2},
        )
        self.assertEqual(r_anon.status_code, 401)
        r_view = client.put(
            f"/api/sertifikat-eksternal/template-desain/{self.tpl_id}/layout",
            headers=self.viewer_hdr,
            json={"layout_version": 2},
        )
        self.assertEqual(r_view.status_code, 403)


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=2).result
    sys.exit(0 if result.wasSuccessful() else 1)
