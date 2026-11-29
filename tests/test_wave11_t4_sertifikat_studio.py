# ============================================================================
# KATEGORI        : TESTING - WAVE 11 TRACK 4 (TEMPLATE XLSX, TTD LAYER 15 & GEMINI DB)
# FUNGSI          : Menguji template .xlsx 2 sheet dan custom mapper, TTD digital
#                   layer 15, kalibrasi koordinat bebas tumpang tindih, dan fallback Gemini DB.
# CARI            : [CARI: test wave 11 track 4, template xlsx 2 sheet, digital signature layer 15, kalibrasi studio]
# TITIK UBAH UTAMA: _make_signature_png_bytes, _make_blank_template_png, TestWave11T4SertifikatStudio
# ============================================================================

"""
Test Suite Wave 11 Track 4 — Sertifikat Studio:
- Poin 3: Template .xlsx 2 sheet ([WAJIB] vs [OPSIONAL]), /parse-csv headers/raw_rows/suggested_mapping,
          penolakan .xls biner lawas dengan pesan jelas, & instansi opsional tanpa paksa "Eksternal"
- Poin 5: Digital Signature Layer 15 (/upload-signature, /signature/{id}/image, template attach/detach,
          sanitasi _sanitize_layout_config, & embedding image XObject di PyMuPDF)
- Poin 6: Kalibrasi koordinat default bebas tumpang tindih (>= 16 pt antar layer vertikal)
- Poin 9: _resolve_gemini_api_key fallback DB global Admin (ai_gemini_api_key / ai_api_key non-sk-) via decrypt_secret
"""

import io
import os
import sys
import unittest

import openpyxl
import pymupdf
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import tests._isolated_env  # noqa: F401,E402

import main  # noqa: F401,E402
from config.database import SessionLocal  # noqa: E402
from models import AuditLog, Dokumen  # noqa: E402
from models.sertifikat_eksternal import SertifikatEksternal  # noqa: E402
from models.tdc_reservasi import Setting  # noqa: E402
from services import sertifikat_eksternal_service as svc  # noqa: E402
from services.crypto_service import encrypt_secret  # noqa: E402
from services.state_backend import get_state_backend  # noqa: E402

client = TestClient(main.app)


def _login_headers(nid: str, pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _make_signature_png_bytes(with_white_bg: bool = True) -> bytes:
    bg = (255, 255, 255, 255) if with_white_bg else (0, 0, 0, 0)
    im = Image.new("RGBA", (320, 140), bg)
    draw = ImageDraw.Draw(im)
    draw.line([(40, 95), (120, 40), (190, 100), (275, 52)], fill=(10, 38, 82, 255), width=6)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def _make_blank_template_png() -> bytes:
    im = Image.new("RGB", (842, 595), (252, 252, 253))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


# Suite pengujian template .xlsx 2 sheet, TTD layer 15, kalibrasi koordinat, dan Gemini DB
class TestWave11T4SertifikatStudio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        get_state_backend().delete_prefix("rl:")
        cls.admin_hdr = _login_headers("8810001A")
        cls.viewer_hdr = _login_headers("9510004D")

    def test_01_template_excel_two_sheets_and_parse_mapping(self):
        # 1. Unduh template Eksternal (.xlsx)
        r_eks = client.get("/api/sertifikat-eksternal/template-excel?kategori=EKSTERNAL", headers=self.admin_hdr)
        self.assertEqual(r_eks.status_code, 200, r_eks.text)
        self.assertIn("spreadsheetml", r_eks.headers.get("content-type", ""))
        self.assertIn("template_peserta_eksternal_pln_tdc.xlsx", r_eks.headers.get("content-disposition", ""))

        wb = openpyxl.load_workbook(io.BytesIO(r_eks.content))
        self.assertEqual(wb.sheetnames, ["Template Peserta", "Panduan Pengisian"])
        ws = wb["Template Peserta"]
        headers = [ws.cell(1, c).value for c in range(1, ws.max_column + 1)]
        self.assertIn("nama_peserta [WAJIB]", headers)
        self.assertIn("instansi [OPSIONAL]", headers)
        self.assertEqual(ws.cell(1, 1).fill.start_color.rgb[-6:].upper(), "072440")
        self.assertEqual(ws.cell(1, 3).fill.start_color.rgb[-6:].upper(), "DBEAFE")
        self.assertGreaterEqual(ws.max_row, 4)  # 1 header + 3 contoh
        wb.close()

        # 2. Unduh template Internal Pelatihan (.xlsx)
        r_int = client.get("/api/sertifikat-eksternal/template-excel?kategori=INTERNAL_PELATIHAN", headers=self.admin_hdr)
        self.assertEqual(r_int.status_code, 200, r_int.text)
        wb_int = openpyxl.load_workbook(io.BytesIO(r_int.content))
        self.assertEqual(wb_int.sheetnames, ["Template Peserta", "Panduan Pengisian"])
        ws_int = wb_int["Template Peserta"]
        self.assertEqual(ws_int.cell(1, 1).value, "nid [WAJIB]")
        wb_int.close()

        # 3. Parse ulang .xlsx hasil unduhan via /parse-csv -> headers, raw_rows, suggested_mapping, rows
        r_parse = client.post(
            "/api/sertifikat-eksternal/parse-csv",
            headers=self.admin_hdr,
            files={
                "file": (
                    "template_peserta_eksternal_pln_tdc.xlsx",
                    r_eks.content,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        self.assertEqual(r_parse.status_code, 200, r_parse.text)
        body = r_parse.json()
        self.assertIn("rows", body)
        self.assertIn("headers", body)
        self.assertIn("raw_rows", body)
        self.assertIn("suggested_mapping", body)
        self.assertEqual(len(body["rows"]), 3)
        self.assertEqual(body["suggested_mapping"].get("nama_peserta"), "nama_peserta [WAJIB]")
        self.assertEqual(body["suggested_mapping"].get("instansi"), "instansi [OPSIONAL]")
        self.assertEqual(body["rows"][1]["nama_peserta"], "DWI HANDOKO")
        self.assertEqual(body["rows"][1]["instansi"], "")

        # 4. File .xls biner lawas ditolak 400 dengan pesan jelas menuju .xlsx
        xls_magic = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64
        r_xls = client.post(
            "/api/sertifikat-eksternal/parse-csv",
            headers=self.admin_hdr,
            files={"file": ("legacy.xls", xls_magic, "application/vnd.ms-excel")},
        )
        self.assertEqual(r_xls.status_code, 400)
        self.assertIn(".xlsx", r_xls.json()["detail"].lower())

    def test_02_optional_instansi_never_forces_eksternal(self):
        created_ids = []
        try:
            # 1. Generate satuan tanpa instansi
            r_single = client.post(
                "/api/sertifikat-eksternal/generate",
                headers=self.admin_hdr,
                json={
                    "nama_peserta": "PESERTA TANPA INSTANSI",
                    "instansi": "",
                    "judul_pelatihan": "PELATIHAN OPTIMALISASI BOILER",
                    "tgl_terbit": "2026-11-25",
                },
            )
            self.assertEqual(r_single.status_code, 200, r_single.text)
            single_data = r_single.json()["data"]
            created_ids.append(single_data["id_sertifikat_eksternal"])
            self.assertEqual(single_data["instansi"], "")

            r_pdf = client.get(
                f"/api/sertifikat-eksternal/{single_data['id_sertifikat_eksternal']}/download-pdf",
                headers=self.admin_hdr,
            )
            self.assertEqual(r_pdf.status_code, 200)
            doc = pymupdf.open(stream=r_pdf.content, filetype="pdf")
            text_pdf = "\n".join(p.get_text("text") for p in doc)
            doc.close()
            self.assertIn("PESERTA TANPA INSTANSI", text_pdf)
            self.assertNotIn("EKSTERNAL", text_pdf.upper())

            # 2. Bulk generate tanpa instansi dan default_meta.instansi kosong
            r_bulk = client.post(
                "/api/sertifikat-eksternal/bulk-generate",
                headers=self.admin_hdr,
                json={
                    "rows": [{"nama_peserta": "BULK TANPA INSTANSI", "instansi": ""}],
                    "default_meta": {
                        "judul_pelatihan": "PELATIHAN OPTIMALISASI TURBIN",
                        "instansi": "",
                        "tgl_terbit": "2026-11-25",
                    },
                },
            )
            self.assertEqual(r_bulk.status_code, 200, r_bulk.text)
            bulk_items = r_bulk.json()["result"]["items"]
            self.assertEqual(len(bulk_items), 1)
            created_ids.append(bulk_items[0]["id_sertifikat_eksternal"])
            self.assertEqual(bulk_items[0]["instansi"], "")
        finally:
            for cid in created_ids:
                client.delete(f"/api/sertifikat-eksternal/{cid}", headers=self.admin_hdr)

    def test_03_digital_signature_upload_security_template_and_pdf_embed(self):
        # 1. Spoofed non-image -> 400
        r_bad = client.post(
            "/api/sertifikat-eksternal/upload-signature",
            headers=self.admin_hdr,
            files={"file": ("fake.png", b"not-an-image-bytes", "image/png")},
        )
        self.assertEqual(r_bad.status_code, 400)

        # 2. Oversized > 2 MB -> 413
        r_big = client.post(
            "/api/sertifikat-eksternal/upload-signature",
            headers=self.admin_hdr,
            files={"file": ("big.png", b"\x89PNG\r\n\x1a\n" + (b"0" * (2 * 1024 * 1024 + 128)), "image/png")},
        )
        self.assertEqual(r_big.status_code, 413)

        # 3. Upload valid PNG berlatar putih -> auto-crop, RGBA transparan, <= 800 px, AuditLog
        sig_bytes = _make_signature_png_bytes(with_white_bg=True)
        r_up = client.post(
            "/api/sertifikat-eksternal/upload-signature",
            headers=self.admin_hdr,
            files={"file": ("ttd_willy.png", sig_bytes, "image/png")},
            data={"remove_white_bg": "true"},
        )
        self.assertEqual(r_up.status_code, 200, r_up.text)
        sig_data = r_up.json()["data"]
        sig_id = int(sig_data["id_dokumen_ttd"])
        self.assertLessEqual(sig_data["width"], 800)

        with SessionLocal() as db:
            audit_row = (
                db.query(AuditLog)
                .filter(AuditLog.aksi == "UPLOAD_SIGNATURE", AuditLog.entitas_id == str(sig_id))
                .first()
            )
            self.assertIsNotNone(audit_row)

        # 4. GET signature image: anon 401, auth 200 PNG RGBA transparan
        self.assertEqual(client.get(f"/api/sertifikat-eksternal/signature/{sig_id}/image").status_code, 401)
        r_img = client.get(f"/api/sertifikat-eksternal/signature/{sig_id}/image", headers=self.admin_hdr)
        self.assertEqual(r_img.status_code, 200)
        self.assertEqual(r_img.headers.get("content-type"), "image/png")
        with Image.open(io.BytesIO(r_img.content)) as im_out:
            self.assertIn(im_out.mode, ("RGBA", "P"))
            rgba_out = im_out.convert("RGBA")
            # Sudut padding harus transparan (alpha == 0)
            self.assertEqual(rgba_out.getpixel((0, 0))[3], 0)

        # 5. Upload template kustom -> preview PDF tanpa TTD vs dengan TTD tertaut
        r_tpl = client.post(
            "/api/sertifikat-eksternal/template-desain/upload",
            headers=self.admin_hdr,
            files={"file": ("sig_tpl.png", _make_blank_template_png(), "image/png")},
            data={"nama_template": "Template Uji TTD Digital"},
        )
        self.assertEqual(r_tpl.status_code, 200, r_tpl.text)
        tpl_id = int(r_tpl.json()["data"]["id_template"])

        try:
            r_pdf_no_sig = client.post(
                f"/api/sertifikat-eksternal/template-desain/{tpl_id}/preview-pdf",
                headers=self.admin_hdr,
                json={"layout": svc.DEFAULT_CERTIFICATE_LAYOUT},
            )
            self.assertEqual(r_pdf_no_sig.status_code, 200)
            d_no = pymupdf.open(stream=r_pdf_no_sig.content, filetype="pdf")
            img_count_no = len(d_no[0].get_images(full=True))
            d_no.close()

            r_attach = client.post(
                f"/api/sertifikat-eksternal/template-desain/{tpl_id}/signature",
                headers=self.admin_hdr,
                data={"id_dokumen_ttd": str(sig_id)},
            )
            self.assertEqual(r_attach.status_code, 200, r_attach.text)
            self.assertEqual(r_attach.json()["data"]["id_dokumen_ttd"], sig_id)
            self.assertTrue(r_attach.json()["data"]["has_signature"])

            r_pdf_with_sig = client.post(
                f"/api/sertifikat-eksternal/template-desain/{tpl_id}/preview-pdf",
                headers=self.admin_hdr,
                json={"layout": svc.DEFAULT_CERTIFICATE_LAYOUT},
            )
            self.assertEqual(r_pdf_with_sig.status_code, 200)
            d_yes = pymupdf.open(stream=r_pdf_with_sig.content, filetype="pdf")
            img_count_yes = len(d_yes[0].get_images(full=True))
            d_yes.close()
            self.assertGreater(img_count_yes, img_count_no)

            # Detach TTD dari template
            r_det = client.delete(
                f"/api/sertifikat-eksternal/template-desain/{tpl_id}/signature",
                headers=self.admin_hdr,
            )
            self.assertEqual(r_det.status_code, 200, r_det.text)
            self.assertIsNone(r_det.json()["data"]["id_dokumen_ttd"])
        finally:
            client.delete(f"/api/sertifikat-eksternal/template-desain/{tpl_id}", headers=self.admin_hdr)
            client.post("/api/sertifikat-eksternal/template-desain/reset-default", headers=self.admin_hdr)
            with SessionLocal() as db:
                db.query(Dokumen).filter(Dokumen.id_dokumen == sig_id).delete(synchronize_session=False)
                db.commit()

    def test_04_calibrated_default_coordinates_no_overlap(self):
        cfg = svc.DEFAULT_CERTIFICATE_LAYOUT
        self.assertEqual(cfg["nomor"]["y"], 154.0)
        self.assertEqual(cfg["subtitle"]["y"], 214.0)
        self.assertEqual(cfg["nama"]["y"], 244.0)
        self.assertEqual(cfg["nid"]["y"], 266.0)
        self.assertEqual(cfg["instansi"]["y"], 284.0)
        self.assertEqual(cfg["recognition"]["y"], 304.0)
        self.assertEqual(cfg["judul"]["y"], 332.0)
        self.assertEqual(cfg["penyelenggara_div"]["y"], 362.0)
        self.assertEqual(cfg["penyelenggara_corp"]["y"], 379.0)
        self.assertEqual(cfg["pelaksanaan"]["y"], 396.0)
        self.assertEqual(cfg["signature_image"]["x"], 365.96)
        self.assertEqual(cfg["signature_image"]["y"], 412.0)
        self.assertEqual(cfg["kota_tgl"]["x"], 745.0)
        self.assertEqual(cfg["kota_tgl"]["y"], 442.0)
        self.assertEqual(cfg["signer"]["y_nama"], 476.0)
        self.assertEqual(cfg["signer"]["y_jabatan"], 496.0)
        self.assertEqual(cfg["signer"]["y_unit"], 511.0)
        self.assertEqual(cfg["qr_code"]["x"], 72.0)
        self.assertEqual(cfg["qr_code"]["y"], 470.0)

        # Verifikasi jarak vertikal minimum anti-overlap (>= 16 pt antar baseline utama)
        self.assertGreaterEqual(cfg["nama"]["y"] - cfg["subtitle"]["y"], 28.0)
        self.assertGreaterEqual(cfg["nid"]["y"] - cfg["nama"]["y"], 20.0)
        self.assertGreaterEqual(cfg["instansi"]["y"] - cfg["nid"]["y"], 16.0)
        self.assertGreaterEqual(cfg["recognition"]["y"] - cfg["instansi"]["y"], 18.0)
        self.assertGreaterEqual((cfg["judul"]["y"] - 8.0) - cfg["recognition"]["y"], 18.0)
        self.assertGreaterEqual(cfg["penyelenggara_div"]["y"] - (cfg["judul"]["y"] + 10.0), 18.0)
        self.assertGreaterEqual(cfg["penyelenggara_corp"]["y"] - cfg["penyelenggara_div"]["y"], 16.0)
        self.assertGreaterEqual(cfg["pelaksanaan"]["y"] - cfg["penyelenggara_corp"]["y"], 16.0)
        self.assertGreaterEqual(cfg["signature_image"]["y"] - cfg["pelaksanaan"]["y"], 16.0)
        sig_bottom = cfg["signature_image"]["y"] + cfg["signature_image"]["height"]
        self.assertGreaterEqual(cfg["signer"]["y_nama"] - sig_bottom, 16.0)

    def test_05_resolve_gemini_api_key_db_fallback_priority(self):
        with SessionLocal() as db:
            orig_rows = {
                s.setting_variable: s.setting_value
                for s in db.query(Setting)
                .filter(Setting.setting_variable.in_(("ai_gemini_api_key", "ai_api_key")))
                .all()
            }
            try:
                def _upsert(var: str, val: str):
                    row = db.query(Setting).filter_by(setting_variable=var).first()
                    if row:
                        row.setting_value = val
                    else:
                        db.add(Setting(setting_group="ai", setting_variable=var, setting_value=val))

                # 1. Input langsung paling tinggi
                _upsert("ai_gemini_api_key", encrypt_secret("AIzaDbGeminiPrimaryKey"))
                _upsert("ai_api_key", encrypt_secret("sk-omniroute-ignore"))
                db.commit()

                self.assertEqual(svc._resolve_gemini_api_key("AIzaDirectUserKey", db=db), "AIzaDirectUserKey")
                # 2. DB ai_gemini_api_key terdekripsi
                self.assertEqual(svc._resolve_gemini_api_key("", db=db), "AIzaDbGeminiPrimaryKey")

                # 3. Jika ai_gemini_api_key kosong -> cek ai_api_key non-sk-
                _upsert("ai_gemini_api_key", "")
                _upsert("ai_api_key", encrypt_secret("AIzaDbFallbackKey"))
                db.commit()
                self.assertEqual(svc._resolve_gemini_api_key("", db=db), "AIzaDbFallbackKey")

                # 4. Jika ai_api_key berawalan sk- -> abaikan, jatuh ke env
                _upsert("ai_api_key", encrypt_secret("sk-omni-key-should-skip"))
                db.commit()
                self.assertNotEqual(svc._resolve_gemini_api_key("", db=db), "sk-omni-key-should-skip")
            finally:
                for var in ("ai_gemini_api_key", "ai_api_key"):
                    row = db.query(Setting).filter_by(setting_variable=var).first()
                    if var in orig_rows:
                        if row:
                            row.setting_value = orig_rows[var]
                    elif row:
                        db.delete(row)
                db.commit()


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=2).result
    sys.exit(0 if result.wasSuccessful() else 1)
