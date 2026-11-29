# ============================================================================
# KATEGORI        : TESTING - MODUL SERTIFIKAT EKSTERNAL, TEMPLATE & VERIFIKASI QR
# FUNGSI          : Menguji penerbitan sertifikat satuan/massal (Non-NID & NID),
#                   template kustom multi-layout, verifikasi QR + revokasi, dan PDF <= 250 KB.
# CARI            : [CARI: test sertifikat eksternal, generate bulk sertifikat, verifikasi QR publik, multi-template, revokasi]
# TITIK UBAH UTAMA: TestSertifikatEksternal
# ============================================================================

"""
Unit & Integration Test: Sertifikat Pelatihan Eksternal (Non-NID)
PT PLN Nusantara Power Services (Divisi TDC)

PIC: Ahmad Dafa Salam (Lead Backend)
Pengujian:
1. Unduh template CSV baku peserta eksternal tanpa kolom NID
2. Generate sertifikat satuan dengan base template resmi & nomor otomatis
3. Validasi berkas PDF yang dihasilkan (PyMuPDF) & penyimpanan di tabel dokumen
4. Pratinjau PDF langsung tanpa simpan (live sample)
5. Parsing file CSV peserta eksternal
6. Generate massal (bulk) dari baris peserta
7. Filter dan pencarian tabel data sertifikat eksternal
8. Export rekap sertifikat eksternal ke Excel
9. Unduh dan pratinjau PDF via endpoint terproteksi
10. Penghapusan sertifikat dan dokumen terkait
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

from fastapi.testclient import TestClient  # noqa: E402

from main import app  # noqa: E402
from services.auth_service import create_access_token  # noqa: E402


# Suite pengujian penerbitan sertifikat satuan/bulk, template multi-layout, dan verifikasi QR
class TestSertifikatEksternal(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        # Login admin
        res_login = cls.client.post("/api/auth/login", json={"username_nid": "8810001A", "password": "pln12345"})
        assert res_login.status_code == 200, f"Login gagal: {res_login.text}"
        cls.token = res_login.json()["access_token"]
        cls.headers = {"Authorization": f"Bearer {cls.token}"}

        # Bersihkan data test lama jika ada
        from config.database import SessionLocal
        from models.sertifikat_eksternal import SertifikatEksternal
        db = SessionLocal()
        try:
            db.query(SertifikatEksternal).filter(
                SertifikatEksternal.nomor_sertifikat.like("%TEST%") |
                (SertifikatEksternal.nomor_sertifikat == "273/TDC/PLN-NPS/V/2026")
            ).delete(synchronize_session=False)
            db.commit()
        finally:
            db.close()

    def test_01_template_csv(self):
        res = self.client.get("/api/sertifikat-eksternal/template-csv")
        self.assertEqual(res.status_code, 200)
        self.assertIn("nama_peserta", res.text)
        self.assertIn("instansi", res.text)
        self.assertIn("nid", res.text.lower())

    def test_02_generate_single_dan_dokumen_pdf(self):
        payload = {
            "nama_peserta": "AGUSLIM PUTRA",
            "instansi": "PT Petrokimia Gresik",
            "judul_pelatihan": "ULTRA-SUPERCRITICAL (USC)BOILER SIMULATOR TRAINING",
            "tgl_pelaksanaan": "4–7 Mei 2026",
            "tgl_terbit": "2026-05-07",
            "kota_terbit": "Surabaya",
            "nomor_sertifikat": "273/TDC/PLN-NPS/V/2026",
            "masa_berlaku_tahun": 0,
            "predikat": "Lulus Kompeten",
        }
        res = self.client.post("/api/sertifikat-eksternal/generate", json=payload, headers=self.headers)
        self.assertEqual(res.status_code, 200, res.text)
        data = res.json()["data"]
        self.assertEqual(data["nama_peserta"], "AGUSLIM PUTRA")
        self.assertEqual(data["nomor_sertifikat"], "273/TDC/PLN-NPS/V/2026")
        self.assertEqual(data["status_masa_berlaku"], "ALWAYS_ACTIVE")
        self.assertTrue(data["has_pdf"])

        cert_id = data["id_sertifikat_eksternal"]

        # Unduh PDF
        res_dl = self.client.get(f"/api/sertifikat-eksternal/{cert_id}/download-pdf", headers=self.headers)
        self.assertEqual(res_dl.status_code, 200)
        self.assertTrue(res_dl.content.startswith(b"%PDF-"))

        # Pratinjau PDF
        res_pv = self.client.get(f"/api/sertifikat-eksternal/{cert_id}/preview-pdf", headers=self.headers)
        self.assertEqual(res_pv.status_code, 200)
        self.assertTrue(res_pv.content.startswith(b"%PDF-"))

    def test_03_preview_sample_tanpa_simpan(self):
        payload = {
            "nama_peserta": "CONTOH PESERTA",
            "instansi": "PT MITRA ENERGI",
            "judul_pelatihan": "PELATIHAN SIMULATOR BOILER",
            "tgl_terbit": "2026-05-10",
        }
        res = self.client.post("/api/sertifikat-eksternal/preview-sample", json=payload, headers=self.headers)
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.content.startswith(b"%PDF-"))

    def test_04_parse_csv_dan_bulk_generate(self):
        csv_text = (
            "nama_peserta,instansi,email,no_telepon,judul_pelatihan,tgl_pelaksanaan,tgl_terbit,masa_berlaku_tahun,predikat\n"
            "DWI HANDOKO,Universitas Indonesia,dwi@ui.ac.id,081234567,USC BOILER TRAINING,4–7 Mei 2026,2026-05-07,0,Lulus Kompeten\n"
            "SITI NURHALIZA,PT Pupuk Indonesia,siti@pupuk.com,081987654,USC BOILER TRAINING,4–7 Mei 2026,2026-05-07,0,Sangat Baik\n"
        )
        res_parse = self.client.post(
            "/api/sertifikat-eksternal/parse-csv",
            files={"file": ("peserta.csv", csv_text.encode("utf-8"), "text/csv")},
            headers=self.headers,
        )
        self.assertEqual(res_parse.status_code, 200)
        rows = res_parse.json()["rows"]
        self.assertEqual(len(rows), 2)

        res_bulk = self.client.post(
            "/api/sertifikat-eksternal/bulk-generate",
            json={"rows": rows, "default_meta": {"judul_pelatihan": "USC BOILER TRAINING"}},
            headers=self.headers,
        )
        self.assertEqual(res_bulk.status_code, 200)
        result = res_bulk.json()["result"]
        self.assertEqual(result["total_berhasil"], 2)

    def test_05_list_dan_filter(self):
        res = self.client.get("/api/sertifikat-eksternal?q=AGUSLIM", headers=self.headers)
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertGreaterEqual(data["total"], 1)
        self.assertIn("kpi", data)

    def test_06_export_excel(self):
        res = self.client.get("/api/sertifikat-eksternal/export-excel", headers=self.headers)
        self.assertEqual(res.status_code, 200)
        self.assertIn("spreadsheetml", res.headers.get("content-type", ""))

    def test_07_edit_sertifikat_dan_nama_atasan(self):
        # 1. Cari sertifikat AGUSLIM
        res_list = self.client.get("/api/sertifikat-eksternal?q=AGUSLIM", headers=self.headers)
        self.assertEqual(res_list.status_code, 200)
        items = res_list.json()["items"]
        self.assertGreaterEqual(len(items), 1)
        cert_id = items[0]["id_sertifikat_eksternal"]

        # 2. Update data peserta dan ganti nama atasan penandatangan (dari Willy Siska ke nama baru)
        edit_payload = {
            "nomor_sertifikat": "273/TDC/PLN-NPS/V/2026",
            "nama_peserta": "AGUSLIM PUTRA PRATAMA",
            "instansi": "PT Petrokimia Gresik (Persero)",
            "judul_pelatihan": "ADVANCED ULTRA-SUPERCRITICAL (USC) SIMULATOR TRAINING",
            "tgl_pelaksanaan": "4–8 Mei 2026",
            "tgl_terbit": "2026-05-08",
            "kota_terbit": "Surabaya",
            "masa_berlaku_tahun": 3,
            "predikat": "Dengan Pujian (Honors)",
            "nama_penandatangan": "IR. BAMBANG HENDRO, M.M.",
            "jabatan_penandatangan": "Plt. Director Human Capital",
            "unit_penandatangan": "PT PLN Nusantara Power Services",
        }
        res_edit = self.client.put(f"/api/sertifikat-eksternal/{cert_id}", json=edit_payload, headers=self.headers)
        self.assertEqual(res_edit.status_code, 200, res_edit.text)
        updated = res_edit.json()["data"]
        self.assertEqual(updated["nama_peserta"], "AGUSLIM PUTRA PRATAMA")
        self.assertEqual(updated["instansi"], "PT Petrokimia Gresik (Persero)")
        self.assertEqual(updated["nama_penandatangan"], "IR. BAMBANG HENDRO, M.M.")
        self.assertEqual(updated["jabatan_penandatangan"], "Plt. Director Human Capital")
        self.assertEqual(updated["masa_berlaku_tahun"], 3)
        self.assertEqual(updated["tgl_expired"], "2029-05-08")

        # 3. Verifikasi PDF teregenerasi dengan nama & jabatan atasan baru menimpa posisi TTD secara presisi
        res_dl = self.client.get(f"/api/sertifikat-eksternal/{cert_id}/download-pdf", headers=self.headers)
        self.assertEqual(res_dl.status_code, 200)
        import pymupdf
        doc = pymupdf.open(stream=res_dl.content, filetype="pdf")
        text = doc[0].get_text()
        self.assertIn("AGUSLIM PUTRA PRATAMA", text)
        self.assertIn("IR. BAMBANG HENDRO, M.M.", text)
        self.assertIn("Plt. Director Human Capital", text)

        # 4. Hapus sertifikat
        res_del = self.client.delete(f"/api/sertifikat-eksternal/{cert_id}", headers=self.headers)
        self.assertEqual(res_del.status_code, 200)

    def test_08_template_desain_workflow(self):
        import io
        from PIL import Image

        # 1. Info template awal (default korporat bawaan sistem)
        res_info = self.client.get("/api/sertifikat-eksternal/template-desain", headers=self.headers)
        self.assertEqual(res_info.status_code, 200)
        data_info = res_info.json()["data"]
        self.assertFalse(data_info["is_custom"])
        self.assertIn("PLN NPS", data_info["nama_template"] + data_info["status_label"])

        # 2. Preview gambar template awal
        res_img = self.client.get("/api/sertifikat-eksternal/template-desain/preview-image", headers=self.headers)
        self.assertEqual(res_img.status_code, 200)
        self.assertTrue(res_img.content.startswith(b"\xff\xd8") or res_img.content.startswith(b"\x89PNG"))

        # 3. Buat gambar template kustom landscape (misal era kepemimpinan baru)
        img_dummy = Image.new("RGB", (2400, 1697), color=(240, 244, 250))
        buf = io.BytesIO()
        img_dummy.save(buf, format="JPEG", quality=90)
        dummy_bytes = buf.getvalue()

        # 4. Upload template kustom baru
        upload_data = {
            "nama_template": "Desain Sertifikat Kepemimpinan 2026/2027",
            "catatan": "Penyelarasan logo dan penyesuaian corporate branding baru",
        }
        files = {
            "file": ("desain_baru_2026.jpg", dummy_bytes, "image/jpeg"),
        }
        res_upload = self.client.post(
            "/api/sertifikat-eksternal/template-desain/upload",
            data=upload_data,
            files=files,
            headers=self.headers,
        )
        self.assertEqual(res_upload.status_code, 200, res_upload.text)
        tpl_data = res_upload.json()["data"]
        self.assertTrue(tpl_data["is_custom"])
        self.assertEqual(tpl_data["nama_template"], "Desain Sertifikat Kepemimpinan 2026/2027")

        # 5. Verifikasi preview PDF menggunakan template baru yang aktif
        preview_payload = {
            "nama_peserta": "TEST CUSTOM TEMPLATE",
            "instansi": "PT PLN INDONESIA POWER",
            "judul_pelatihan": "PELATIHAN ADVANCED COMBINED CYCLE",
            "tgl_terbit": "2026-06-01",
        }
        res_pv = self.client.post("/api/sertifikat-eksternal/preview-sample", json=preview_payload, headers=self.headers)
        self.assertEqual(res_pv.status_code, 200)
        self.assertTrue(res_pv.content.startswith(b"%PDF-"))

        # 6. Reset kembali ke template bawaan sistem
        res_reset = self.client.post("/api/sertifikat-eksternal/template-desain/reset-default", headers=self.headers)
        self.assertEqual(res_reset.status_code, 200)
        reset_data = res_reset.json()["data"]
        self.assertFalse(reset_data["is_custom"])

    def test_09_template_gallery_dan_pemilihan_spesifik(self):
        import io
        from PIL import Image

        # 1. Buat 2 gambar template kustom berbeda
        img1 = Image.new("RGB", (2400, 1697), color=(230, 240, 255))
        buf1 = io.BytesIO()
        img1.save(buf1, format="PNG")
        bytes1 = buf1.getvalue()

        img2 = Image.new("RGB", (2400, 1697), color=(255, 245, 230))
        buf2 = io.BytesIO()
        img2.save(buf2, format="PNG")
        bytes2 = buf2.getvalue()

        # Upload Template Alpha
        res_up1 = self.client.post(
            "/api/sertifikat-eksternal/template-desain/upload",
            data={"nama_template": "Template Alpha TDC 2026", "catatan": "Tema Biru Laut"},
            files={"file": ("alpha.png", bytes1, "image/png")},
            headers=self.headers,
        )
        self.assertEqual(res_up1.status_code, 200)
        tpl1 = res_up1.json()["data"]
        id_tpl1 = tpl1["id_template"]

        # Upload Template Beta
        res_up2 = self.client.post(
            "/api/sertifikat-eksternal/template-desain/upload",
            data={"nama_template": "Template Beta TDC 2026", "catatan": "Tema Emas Korporat"},
            files={"file": ("beta.png", bytes2, "image/png")},
            headers=self.headers,
        )
        self.assertEqual(res_up2.status_code, 200)
        tpl2 = res_up2.json()["data"]
        id_tpl2 = tpl2["id_template"]

        # 2. Periksa endpoint list semua template
        res_list = self.client.get("/api/sertifikat-eksternal/template-desain/list", headers=self.headers)
        self.assertEqual(res_list.status_code, 200)
        tpl_list = res_list.json()["data"]
        self.assertGreaterEqual(len(tpl_list), 3)  # default + alpha + beta
        names = [t["nama_template"] for t in tpl_list]
        self.assertIn("Template Alpha TDC 2026", names)
        self.assertIn("Template Beta TDC 2026", names)

        # 3. Pratinjau gambar spesifik per ID (wajib auth terautentikasi)
        res_img1 = self.client.get(
            f"/api/sertifikat-eksternal/template-desain/{id_tpl1}/preview-image",
            headers=self.headers,
        )
        self.assertEqual(res_img1.status_code, 200)
        self.assertTrue(res_img1.content.startswith(b"\x89PNG") or res_img1.content.startswith(b"\xff\xd8"))

        res_img2 = self.client.get(
            f"/api/sertifikat-eksternal/template-desain/{id_tpl2}/preview-image",
            headers=self.headers,
        )
        self.assertEqual(res_img2.status_code, 200)
        self.assertTrue(res_img2.content.startswith(b"\x89PNG") or res_img2.content.startswith(b"\xff\xd8"))

        # 4. Generate sertifikat dengan memilih Template Beta secara spesifik
        payload = {
            "nama_peserta": "SITI AMINAH",
            "instansi": "PT PLN NUSANTARA POWER",
            "judul_pelatihan": "K3 LISTRIK TEGANGAN TINGGI",
            "tgl_pelaksanaan": "10-12 Juni 2026",
            "tgl_terbit": "2026-06-12",
            "kota_terbit": "Surabaya",
            "nomor_sertifikat": "888/TDC/TEST/VI/2026",
            "masa_berlaku_tahun": 2,
            "id_template": id_tpl2,
        }
        res_gen = self.client.post("/api/sertifikat-eksternal/generate", json=payload, headers=self.headers)
        self.assertEqual(res_gen.status_code, 200, res_gen.text)
        cert_data = res_gen.json()["data"]
        self.assertEqual(cert_data["id_template"], id_tpl2)

        # Unduh PDF yang dibuat dengan Template Beta
        id_cert = cert_data["id_sertifikat_eksternal"]
        res_pdf = self.client.get(f"/api/sertifikat-eksternal/{id_cert}/download-pdf", headers=self.headers)
        self.assertEqual(res_pdf.status_code, 200)
        self.assertTrue(res_pdf.content.startswith(b"%PDF-"))

        # 5. Aktifkan Template Alpha sebagai template utama sistem
        res_act = self.client.put(f"/api/sertifikat-eksternal/template-desain/{id_tpl1}/activate", headers=self.headers)
        self.assertEqual(res_act.status_code, 200)
        self.assertEqual(res_act.json()["data"]["nama_template"], "Template Alpha TDC 2026")

        # Verifikasi bahwa Template Alpha kini adalah active template
        res_active = self.client.get("/api/sertifikat-eksternal/template-desain", headers=self.headers)
        self.assertEqual(res_active.status_code, 200)
        self.assertEqual(res_active.json()["data"]["id_template"], id_tpl1)

        # 6. Hapus Template Beta
        res_del_tpl = self.client.delete(f"/api/sertifikat-eksternal/template-desain/{id_tpl2}", headers=self.headers)
        self.assertEqual(res_del_tpl.status_code, 200)

        # 7. Bersihkan sertifikat test & reset default
        self.client.delete(f"/api/sertifikat-eksternal/{id_cert}", headers=self.headers)
        self.client.post("/api/sertifikat-eksternal/template-desain/reset-default", headers=self.headers)

    def test_09_nid_support_dan_edit(self):
        """Memverifikasi sertifikat dengan NID tersimpan, dirender di PDF, dan dapat dikoreksi/diedit."""
        payload = {
            "nama_peserta": "IRWAN PRASETYO",
            "nid": "98765432",
            "instansi": "PT PLN Nusantara Power Services",
            "judul_pelatihan": "POWER PLANT DIGITAL TWIN CERTIFICATION",
            "tgl_pelaksanaan": "15-18 Juni 2026",
            "tgl_terbit": "2026-06-18",
            "nomor_sertifikat": "999/TDC/NID/VI/2026",
            "masa_berlaku_tahun": 0,
        }
        res_gen = self.client.post("/api/sertifikat-eksternal/generate", json=payload, headers=self.headers)
        self.assertEqual(res_gen.status_code, 200, res_gen.text)
        data = res_gen.json()["data"]
        self.assertEqual(data["nid"], "98765432")
        id_cert = data["id_sertifikat_eksternal"]

        # Edit sertifikat & ubah NID
        update_payload = {
            "nomor_sertifikat": "999/TDC/NID/VI/2026",
            "nama_peserta": "IRWAN PRASETYO, M.T.",
            "nid": "11223344",
            "instansi": "PT PLN Nusantara Power Services",
            "judul_pelatihan": "POWER PLANT DIGITAL TWIN CERTIFICATION",
            "tgl_pelaksanaan": "15-18 Juni 2026",
            "tgl_terbit": "2026-06-18",
            "kota_terbit": "Surabaya",
            "masa_berlaku_tahun": 0,
            "predikat": "Sangat Baik (Distinction)",
            "nama_penandatangan": "WILLY SISKA",
            "jabatan_penandatangan": "Director Human Capital",
        }
        res_up = self.client.put(f"/api/sertifikat-eksternal/{id_cert}", json=update_payload, headers=self.headers)
        self.assertEqual(res_up.status_code, 200, res_up.text)
        updated = res_up.json()["data"]
        self.assertEqual(updated["nid"], "11223344")
        self.assertEqual(updated["nama_peserta"], "IRWAN PRASETYO, M.T.")

        # Bersihkan
        self.client.delete(f"/api/sertifikat-eksternal/{id_cert}", headers=self.headers)

    def test_10_upload_template_with_sample_layout_learning(self):
        """Memverifikasi pengunggahan template desain disertai sampel PDF untuk pembelajaran tata letak teks presisi."""
        from PIL import Image
        import io

        # 1. Gambar latar belakang template baru
        img = Image.new("RGB", (2400, 1697), color=(245, 248, 255))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        bg_bytes = buf.getvalue()

        # 2. Baca sampel PDF referensi jika ada
        import os
        sample_path = "sertifikat peserta-new 02jul2026.pdf"
        sample_bytes = None
        if os.path.exists(sample_path):
            with open(sample_path, "rb") as f:
                sample_bytes = f.read()

        files = {
            "file": ("template_learning.png", bg_bytes, "image/png"),
        }
        if sample_bytes:
            files["sample_file"] = ("sample.pdf", sample_bytes, "application/pdf")

        res_up = self.client.post(
            "/api/sertifikat-eksternal/template-desain/upload",
            files=files,
            data={"nama_template": "Template AI Learned 2026", "catatan": "Otomatis ekstrak koordinat teks"},
            headers=self.headers,
        )
        self.assertEqual(res_up.status_code, 200, res_up.text)
        tpl_data = res_up.json()["data"]
        if sample_bytes:
            self.assertTrue(tpl_data["has_custom_layout"])

        # Reset template ke default
        self.client.post("/api/sertifikat-eksternal/template-desain/reset-default", headers=self.headers)

    def test_11_template_layout_adjuster_endpoints(self):
        """Memverifikasi endpoint konfigurasi tata letak kustom (GET/PUT/Preview) per template."""
        from PIL import Image
        import io

        # 1. Pastikan template default memiliki konfigurasi lengkap
        res_get_def = self.client.get("/api/sertifikat-eksternal/template-desain/0/layout", headers=self.headers)
        self.assertEqual(res_get_def.status_code, 200)
        def_layout = res_get_def.json()["data"]
        for k in ["nomor", "subtitle", "nama", "nid", "instansi", "recognition", "judul", "penyelenggara_div", "signer"]:
            self.assertIn(k, def_layout)

        # 2. Unggah template kustom baru
        img = Image.new("RGB", (2400, 1697), color=(250, 252, 255))
        buf = io.BytesIO()
        img.save(buf, format="JPEG")
        bg_bytes = buf.getvalue()

        res_up = self.client.post(
            "/api/sertifikat-eksternal/template-desain/upload",
            files={"file": ("tpl_adj.jpg", bg_bytes, "image/jpeg")},
            data={"nama_template": "Template Penyesuaian 2028", "catatan": "Uji penyesuaian tata letak"},
            headers=self.headers,
        )
        self.assertEqual(res_up.status_code, 200)
        id_tpl = res_up.json()["data"]["id_template"]

        # 3. GET layout template kustom
        res_get = self.client.get(f"/api/sertifikat-eksternal/template-desain/{id_tpl}/layout", headers=self.headers)
        self.assertEqual(res_get.status_code, 200)
        layout = res_get.json()["data"]

        # 4. PUT update tata letak kustom (ubah posisi vertikal nama & judul)
        layout["nama"]["y"] = 275.0
        layout["judul"]["y"] = 350.0
        layout["cover_signer_box"] = False
        res_put = self.client.put(f"/api/sertifikat-eksternal/template-desain/{id_tpl}/layout", json=layout, headers=self.headers)
        self.assertEqual(res_put.status_code, 200)

        # 5. Verifikasi tersimpan
        res_get_updated = self.client.get(f"/api/sertifikat-eksternal/template-desain/{id_tpl}/layout", headers=self.headers)
        self.assertEqual(res_get_updated.status_code, 200)
        self.assertEqual(res_get_updated.json()["data"]["nama"]["y"], 275.0)
        self.assertEqual(res_get_updated.json()["data"]["judul"]["y"], 350.0)

        # 6. Uji pratinjau PDF langsung dengan layout yang telah disesuaikan
        res_prev_post = self.client.post(
            f"/api/sertifikat-eksternal/template-desain/{id_tpl}/preview-pdf",
            json={"layout": layout},
            headers=self.headers,
        )
        self.assertEqual(res_prev_post.status_code, 200)
        self.assertEqual(res_prev_post.headers.get("content-type"), "application/pdf")
        self.assertTrue(res_prev_post.content.startswith(b"%PDF-"))

        # 7. Bersihkan template kustom
        self.client.delete(f"/api/sertifikat-eksternal/template-desain/{id_tpl}", headers=self.headers)
        self.client.post("/api/sertifikat-eksternal/template-desain/reset-default", headers=self.headers)

    def test_13_upload_pdf_template_design_and_sample(self):
        """Memverifikasi pengunggahan template desain berbasis PDF dan sampel teks PDF."""
        import pymupdf

        # 1. Buat template desain berupa dokumen PDF A4 Landscape
        doc_tpl = pymupdf.open()
        page_tpl = doc_tpl.new_page(width=841.92, height=595.32)
        page_tpl.draw_rect(pymupdf.Rect(20, 20, 821.92, 575.32), color=(0.0, 0.4, 0.3), width=2)
        tpl_pdf_bytes = doc_tpl.tobytes()
        doc_tpl.close()

        # 2. Buat sampel sertifikat berteks berupa PDF
        doc_sample = pymupdf.open()
        page_sample = doc_sample.new_page(width=841.92, height=595.32)
        page_sample.insert_text((350, 150), "123/TDC/PLN-NPS/PDF/2026", fontsize=11, fontname="helv")
        page_sample.insert_text((300, 220), "This certificate is proudly presented to", fontsize=14, fontname="helv")
        page_sample.insert_text((320, 260), "BUDI HARTO", fontsize=26, fontname="hebo")
        sample_pdf_bytes = doc_sample.tobytes()
        doc_sample.close()

        # 3. Upload berkas PDF template dan sampel teks PDF
        files = {
            "file": ("template_desain_vector.pdf", tpl_pdf_bytes, "application/pdf"),
            "sample_file": ("sampel_teks_sertifikat.pdf", sample_pdf_bytes, "application/pdf"),
        }
        res_upload = self.client.post(
            "/api/sertifikat-eksternal/template-desain/upload",
            data={
                "nama_template": "Desain Vektor PDF 2026",
                "catatan": "Desain template dari berkas PDF langsung",
            },
            files=files,
            headers=self.headers,
        )
        self.assertEqual(res_upload.status_code, 200, res_upload.text)
        tpl_data = res_upload.json()["data"]
        self.assertTrue(tpl_data["is_custom"])
        self.assertEqual(tpl_data["nama_template"], "Desain Vektor PDF 2026")
        id_tpl = tpl_data["id_template"]

        # 4. Generate sertifikat menggunakan template PDF ini
        cert_payload = {
            "nama_peserta": "IRWAN SANTOSO",
            "instansi": "PT PLN NUSANTARA POWER SERVICES",
            "judul_pelatihan": "ADVANCED TURBINE GOVERNOR",
            "tgl_pelaksanaan": "20-22 Juli 2026",
            "tgl_terbit": "2026-07-22",
            "nomor_sertifikat": "777/TDC/PLN-NPS/VII/2026",
            "id_template": id_tpl,
        }
        res_gen = self.client.post("/api/sertifikat-eksternal/generate", json=cert_payload, headers=self.headers)
        self.assertEqual(res_gen.status_code, 200, res_gen.text)
        id_cert = res_gen.json()["data"]["id_sertifikat_eksternal"]

        # 5. Unduh PDF hasil generate
        res_pdf = self.client.get(f"/api/sertifikat-eksternal/{id_cert}/download-pdf", headers=self.headers)
        self.assertEqual(res_pdf.status_code, 200)
        self.assertTrue(res_pdf.content.startswith(b"%PDF-"))

        # 6. Bersihkan data test
        self.client.delete(f"/api/sertifikat-eksternal/{id_cert}", headers=self.headers)
        self.client.delete(f"/api/sertifikat-eksternal/template-desain/{id_tpl}", headers=self.headers)
        self.client.post("/api/sertifikat-eksternal/template-desain/reset-default", headers=self.headers)

    def test_14_dynamic_multi_template_layout_isolation(self):
        """Memverifikasi isolasi dan keakuratan tata letak dinamis saat berganti antar beberapa template berbeda."""
        import pymupdf

        # 1. Buat Template A (gaya nomor di kiri-atas x=72, y=108.3, kota di y=541.7, tanpa signer di sampel)
        doc_tpl_a = pymupdf.open()
        page_tpl_a = doc_tpl_a.new_page(width=841.92, height=595.32)
        page_tpl_a.draw_rect(pymupdf.Rect(380, 90, 460, 155), color=(0.8, 0.6, 0.1), fill=(0.8, 0.6, 0.1))  # medali di tengah
        tpl_a_bytes = doc_tpl_a.tobytes()
        doc_tpl_a.close()

        doc_sample_a = pymupdf.open()
        ps_a = doc_sample_a.new_page(width=841.92, height=595.32)
        ps_a.insert_text((72.0, 108.3), "273/TDC/PLN-NPS/V/2026", fontsize=12.0, fontname="hebo")
        ps_a.insert_text((294.0, 219.6), "This certificate is proudly presented to", fontsize=15.0, fontname="helv")
        ps_a.insert_text((307.0, 257.5), "AGUSLIM PUTRA", fontsize=28.0, fontname="hebo")
        ps_a.insert_text((610.7, 541.7), "Surabaya, 7 Mei 2026", fontsize=11.0, fontname="hebo")
        sample_a_bytes = doc_sample_a.tobytes()
        doc_sample_a.close()

        res_up_a = self.client.post(
            "/api/sertifikat-eksternal/template-desain/upload",
            data={"nama_template": "Template Korporat A"},
            files={
                "file": ("tpl_a.pdf", tpl_a_bytes, "application/pdf"),
                "sample_file": ("sample_a.pdf", sample_a_bytes, "application/pdf"),
            },
            headers=self.headers,
        )
        self.assertEqual(res_up_a.status_code, 200, res_up_a.text)
        id_tpl_a = res_up_a.json()["data"]["id_template"]

        # 2. Buat Template B (gaya nomor di tengah x=420.96, y=155.0, signer di y=455)
        doc_tpl_b = pymupdf.open()
        page_tpl_b = doc_tpl_b.new_page(width=841.92, height=595.32)
        page_tpl_b.draw_rect(pymupdf.Rect(15, 15, 826.92, 580.32), color=(0.1, 0.5, 0.3), width=3)
        tpl_b_bytes = doc_tpl_b.tobytes()
        doc_tpl_b.close()

        doc_sample_b = pymupdf.open()
        ps_b = doc_sample_b.new_page(width=841.92, height=595.32)
        ps_b.insert_text((355.0, 155.0), "888/TDC/PLN-NPS/VI/2026", fontsize=11.5, fontname="hebo")
        ps_b.insert_text((307.0, 250.0), "BUDI SANTOSO", fontsize=28.0, fontname="hebo")
        ps_b.insert_text((375.0, 455.0), "WILLY SISKA", fontsize=13.0, fontname="hebo")
        ps_b.insert_text((365.0, 472.0), "Director Human Capital", fontsize=10.5, fontname="helv")
        ps_b.insert_text((610.0, 485.0), "Surabaya, 10 Juni 2026", fontsize=11.0, fontname="hebo")
        sample_b_bytes = doc_sample_b.tobytes()
        doc_sample_b.close()

        res_up_b = self.client.post(
            "/api/sertifikat-eksternal/template-desain/upload",
            data={"nama_template": "Template Geometris B"},
            files={
                "file": ("tpl_b.pdf", tpl_b_bytes, "application/pdf"),
                "sample_file": ("sample_b.pdf", sample_b_bytes, "application/pdf"),
            },
            headers=self.headers,
        )
        self.assertEqual(res_up_b.status_code, 200, res_up_b.text)
        id_tpl_b = res_up_b.json()["data"]["id_template"]

        # 3. Verifikasi layout Template A dan Template B benar-benar independen
        layout_a = self.client.get(f"/api/sertifikat-eksternal/template-desain/{id_tpl_a}/layout", headers=self.headers).json()["data"]
        layout_b = self.client.get(f"/api/sertifikat-eksternal/template-desain/{id_tpl_b}/layout", headers=self.headers).json()["data"]

        self.assertEqual(layout_a["nomor"]["align"], "left")
        self.assertAlmostEqual(layout_a["nomor"]["x"], 72.0, delta=2.0)
        self.assertAlmostEqual(layout_a["nomor"]["y"], 108.3, delta=2.0)
        self.assertTrue(layout_a["show_subtitle"])
        self.assertFalse(layout_a["show_signer"])
        self.assertAlmostEqual(layout_a["kota_tgl"]["y"], 541.7, delta=2.0)

        self.assertEqual(layout_b["nomor"]["align"], "center")
        self.assertAlmostEqual(layout_b["nomor"]["y"], 155.0, delta=2.0)
        self.assertTrue(layout_b["show_signer"])
        self.assertAlmostEqual(layout_b["kota_tgl"]["y"], 485.0, delta=2.0)

        # 4. Ubah posisi di Template B, pastikan Template A sama sekali tidak berubah
        layout_b["nama"]["y"] = 262.0
        self.client.put(f"/api/sertifikat-eksternal/template-desain/{id_tpl_b}/layout", json=layout_b, headers=self.headers)

        layout_a_after = self.client.get(f"/api/sertifikat-eksternal/template-desain/{id_tpl_a}/layout", headers=self.headers).json()["data"]
        self.assertAlmostEqual(layout_a_after["nama"]["y"], 257.5, delta=1.0)
        self.assertEqual(layout_a_after["nomor"]["align"], "left")

        # 5. Bersihkan template test
        self.client.delete(f"/api/sertifikat-eksternal/template-desain/{id_tpl_a}", headers=self.headers)
        self.client.delete(f"/api/sertifikat-eksternal/template-desain/{id_tpl_b}", headers=self.headers)
        self.client.post("/api/sertifikat-eksternal/template-desain/reset-default", headers=self.headers)

    def test_15_qr_code_verification_portal_and_pdf_generation(self):
        """Memverifikasi penyisipan QR Code aman dengan token acak dan portal verifikasi publik."""
        # 1. Generate sertifikat baru dengan data lengkap
        res = self.client.post(
            "/api/sertifikat-eksternal/generate",
            json={
                "nama_peserta": "PROF. DR. ENG. RAHMAT HIDAYAT",
                "nid": "98765432",
                "instansi": "PT PLN Nusantara Power Services",
                "judul_pelatihan": "ADVANCED POWER PLANT CYBERSECURITY & OT AUDIT",
                "tgl_pelaksanaan": "1–5 November 2026",
                "tgl_terbit": "2026-11-05",
                "kota_terbit": "Surabaya",
                "masa_berlaku_tahun": 2,
                "predikat": "Lulus Kompeten (Distinction)",
                "nama_penandatangan": "WILLY SISKA",
                "jabatan_penandatangan": "Director Human Capital",
            },
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200, res.text)
        created = res.json()["data"]
        id_cert = created["id_sertifikat_eksternal"]
        token = created["qr_token"]

        # Pastikan token acak dihasilkan dan unik
        self.assertIsNotNone(token)
        self.assertGreaterEqual(len(token), 24)
        self.assertIn("verify_url", created)
        self.assertEqual(created["verify_url"], f"/verify/cert/{token}")

        # 2. Akses halaman publik verifikasi QR (tanpa header Authorization)
        res_portal = self.client.get(f"/verify/cert/{token}")
        self.assertEqual(res_portal.status_code, 200)
        self.assertIn("PROF. DR. ENG. RAHMAT HIDAYAT", res_portal.text)
        self.assertIn("ADVANCED POWER PLANT CYBERSECURITY", res_portal.text)
        self.assertIn("Sertifikat Resmi &amp; Terverifikasi", res_portal.text)
        self.assertIn(token, res_portal.text)

        # 3. Akses alias URL verifikasi (/sertifikat/verifikasi/{token})
        res_alias = self.client.get(f"/sertifikat/verifikasi/{token}")
        self.assertEqual(res_alias.status_code, 200)
        self.assertIn("PROF. DR. ENG. RAHMAT HIDAYAT", res_alias.text)

        # 4. Akses endpoint download PDF resmi publik (/verify/cert/{token}/download)
        res_dl = self.client.get(f"/verify/cert/{token}/download")
        self.assertEqual(res_dl.status_code, 200)
        self.assertEqual(res_dl.headers.get("content-type"), "application/pdf")
        self.assertTrue(res_dl.content.startswith(b"%PDF-"))
        self.assertIn("attachment", res_dl.headers.get("content-disposition", ""))

        # 5. Akses endpoint pratinjau gambar PNG tajam (/verify/cert/{token}/preview.png)
        res_png = self.client.get(f"/verify/cert/{token}/preview.png")
        self.assertEqual(res_png.status_code, 200)
        self.assertEqual(res_png.headers.get("content-type"), "image/png")
        self.assertGreater(len(res_png.content), 20000)

        # 6. Uji jika token tidak terdaftar / palsu
        res_fake = self.client.get("/verify/cert/token_keamanan_palsu_9999")
        self.assertEqual(res_fake.status_code, 200)
        self.assertIn("Sertifikat Tidak Ditemukan", res_fake.text)

        # 7. Bersihkan data pengujian
        self.client.delete(f"/api/sertifikat-eksternal/{id_cert}", headers=self.headers)

    def test_16_pdf_optimization_under_250kb(self):
        """Memverifikasi bahwa file PDF sertifikat yang dihasilkan (satuan, template kustom, unduhan publik)
        selalu teroptimasi dengan batas maksimal 250 KB (<= 256.000 byte) sesuai standar korporat PLN NPS."""
        from services.sertifikat_eksternal_service import generate_certificate_pdf, MAX_CERTIFICATE_PDF_BYTES

        # 1. Uji generator fungsi inti langsung
        pdf_data = {
            "nomor_sertifikat": "PLN-NPS/TEST-OPT/2026/001",
            "nama_peserta": "IR. KURNIAWAN ADI WIBOWO, M.SC.",
            "nid": "1992010199",
            "instansi": "PT PLN Nusantara Power Services",
            "judul_pelatihan": "ADVANCED TURBINE GOVERNOR & PROTECTION SYSTEM",
            "tgl_pelaksanaan": "15-18 Mei 2026",
            "tgl_terbit": "2026-05-18",
            "kota_terbit": "Surabaya",
            "nama_penandatangan": "WILLY SISKA",
            "jabatan_penandatangan": "Director Human Capital",
            "unit_penandatangan": "PT PLN Nusantara Power Services",
            "qr_token": "TEST_TOKEN_OPT_250KB",
        }
        raw_pdf = generate_certificate_pdf(pdf_data)
        self.assertTrue(raw_pdf.startswith(b"%PDF-"))
        self.assertLessEqual(len(raw_pdf), 250 * 1024, f"Ukuran PDF ({len(raw_pdf)/1024:.2f} KB) melebihi batas 250 KB!")

        # 2. Uji pembuatan sertifikat via API
        res = self.client.post(
            "/api/sertifikat-eksternal/generate",
            json={
                "nama_peserta": "Drs. Hendro Waskito",
                "instansi": "PT PJB Services",
                "judul_pelatihan": "Boiler Overhaul & Life Assessment",
                "tgl_pelaksanaan": "20-24 Mei 2026",
                "tgl_terbit": "2026-05-24",
                "masa_berlaku_tahun": 3,
                "predikat": "Lulus Kompeten",
            },
            headers=self.headers,
        )
        self.assertEqual(res.status_code, 200, res.text)
        created = res.json()["data"]
        id_cert = created["id_sertifikat_eksternal"]
        token = created["qr_token"]

        # 3. Uji ukuran unduhan PDF internal
        res_dl = self.client.get(f"/api/sertifikat-eksternal/{id_cert}/download-pdf", headers=self.headers)
        self.assertEqual(res_dl.status_code, 200)
        self.assertLessEqual(len(res_dl.content), 250 * 1024, f"Ukuran unduhan internal ({len(res_dl.content)/1024:.2f} KB) melebihi batas 250 KB!")

        # 4. Uji ukuran unduhan PDF dari QR Code publik
        res_pub_dl = self.client.get(f"/verify/cert/{token}/download")
        self.assertEqual(res_pub_dl.status_code, 200)
        self.assertLessEqual(len(res_pub_dl.content), 250 * 1024, f"Ukuran unduhan publik ({len(res_pub_dl.content)/1024:.2f} KB) melebihi batas 250 KB!")

        # Bersihkan data uji
        self.client.delete(f"/api/sertifikat-eksternal/{id_cert}", headers=self.headers)

    def test_17_security_auth_template_and_rbac_viewer(self):
        # 1. Endpoint pratinjau template tidak boleh diakses anonim
        res_unauth = self.client.get("/api/sertifikat-eksternal/template-desain/preview-image")
        self.assertEqual(res_unauth.status_code, 401)

        # 2. Viewer (9510004D) tidak boleh membaca daftar atau mengunduh sertifikat eksternal
        res_login_v = self.client.post("/api/auth/login", json={"username_nid": "9510004D", "password": "pln12345"})
        self.assertEqual(res_login_v.status_code, 200, res_login_v.text)
        viewer_headers = {"Authorization": f"Bearer {res_login_v.json()['access_token']}"}

        res_v_list = self.client.get("/api/sertifikat-eksternal", headers=viewer_headers)
        self.assertEqual(res_v_list.status_code, 403)

    def test_18_verify_portal_xss_escaping_and_nid_masking(self):
        payload = {
            "nama_peserta": 'BUDI <script>alert(1)</script>',
            "nid": "1234567890",
            "instansi": "PT MITRA <img src=x onerror=alert(2)>",
            "judul_pelatihan": "SIMULASI <script>window.__xss=1</script> TDC",
            "tgl_pelaksanaan": "1-3 Agustus 2026",
            "tgl_terbit": "2026-08-03",
            "kota_terbit": "Surabaya",
            "masa_berlaku_tahun": 2,
        }
        res_gen = self.client.post("/api/sertifikat-eksternal/generate", json=payload, headers=self.headers)
        self.assertEqual(res_gen.status_code, 200, res_gen.text)
        created = res_gen.json()["data"]
        id_cert = created["id_sertifikat_eksternal"]
        token = created["qr_token"]

        try:
            res_html = self.client.get(f"/verify/cert/{token}")
            self.assertEqual(res_html.status_code, 200)
            self.assertIn("Content-Security-Policy", res_html.headers)
            self.assertIn("no-store", res_html.headers.get("Cache-Control", ""))
            self.assertNotIn("<script>alert(1)</script>", res_html.text)
            self.assertNotIn("<script>window.__xss=1</script>", res_html.text)
            self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", res_html.text)
            # NID harus disamarkan di halaman publik
            self.assertNotIn("1234567890", res_html.text)
            self.assertIn("12******90", res_html.text)
        finally:
            self.client.delete(f"/api/sertifikat-eksternal/{id_cert}", headers=self.headers)

    def test_19_revocation_restore_and_blocked_download(self):
        payload = {
            "nama_peserta": "PESERTA REVOKE TEST",
            "instansi": "PT MITRA UJI",
            "judul_pelatihan": "TEST REVOCATION FLOW",
            "tgl_terbit": "2026-08-10",
            "masa_berlaku_tahun": 1,
        }
        res_gen = self.client.post("/api/sertifikat-eksternal/generate", json=payload, headers=self.headers)
        self.assertEqual(res_gen.status_code, 200, res_gen.text)
        created = res_gen.json()["data"]
        id_cert = created["id_sertifikat_eksternal"]
        token = created["qr_token"]

        try:
            # 1. Cabut sertifikat
            res_rev = self.client.post(
                f"/api/sertifikat-eksternal/{id_cert}/revoke",
                json={"reason": "Dibatalkan karena kesalahan data peserta TEST"},
                headers=self.headers,
            )
            self.assertEqual(res_rev.status_code, 200, res_rev.text)
            self.assertTrue(res_rev.json()["data"]["is_revoked"])

            # 2. Portal publik menampilkan status DICABUT dan memblokir unduhan PDF (410)
            res_page = self.client.get(f"/verify/cert/{token}")
            self.assertEqual(res_page.status_code, 200)
            self.assertIn("DICABUT", res_page.text)
            self.assertIn("Dibatalkan karena kesalahan data peserta TEST", res_page.text)

            res_dl_blocked = self.client.get(f"/verify/cert/{token}/download")
            self.assertEqual(res_dl_blocked.status_code, 410)

            res_api_blocked = self.client.get(f"/api/sertifikat-eksternal/verify/{token}/download")
            self.assertEqual(res_api_blocked.status_code, 410)

            res_png = self.client.get(f"/verify/cert/{token}/preview.png")
            self.assertEqual(res_png.status_code, 200)
            self.assertTrue(res_png.content.startswith(b"\x89PNG"))

            # 3. Pulihkan kembali keaslian sertifikat
            res_rest = self.client.post(
                f"/api/sertifikat-eksternal/{id_cert}/restore",
                json={},
                headers=self.headers,
            )
            self.assertEqual(res_rest.status_code, 200, res_rest.text)
            self.assertFalse(res_rest.json()["data"]["is_revoked"])

            res_dl_ok = self.client.get(f"/verify/cert/{token}/download")
            self.assertEqual(res_dl_ok.status_code, 200)
        finally:
            self.client.delete(f"/api/sertifikat-eksternal/{id_cert}", headers=self.headers)

    def test_20_internal_pelatihan_single_bulk_and_unified_verify(self):
        from config.database import SessionLocal
        from models.pelatihan import Pelatihan

        created_ids = []
        try:
            # 1. Generate tunggal pelatihan internal pegawai (8810001A)
            res_single = self.client.post(
                "/api/sertifikat-eksternal/generate-pelatihan",
                json={
                    "nid": "8810001A",
                    "judul_pelatihan": "PELATIHAN TURBINE CONTROL TEST 2026",
                    "penyelenggara": "PT PLN Nusantara Power Services (TDC)",
                    "tgl_pelaksanaan": "5-8 September 2026",
                    "tgl_terbit": "2026-09-08",
                    "kota_terbit": "Surabaya",
                    "predikat": "Lulus Kompeten",
                },
                headers=self.headers,
            )
            self.assertEqual(res_single.status_code, 200, res_single.text)
            pel_single = res_single.json()["data"]
            id_pel_single = pel_single["id_pelatihan"]
            created_ids.append(id_pel_single)
            token_single = pel_single["qr_token"]
            self.assertTrue(token_single)
            self.assertTrue(pel_single["has_pdf"])

            # 2. Verifikasi PDF internal pelatihan terunduh & valid
            res_pdf = self.client.get(f"/api/pelatihan/{id_pel_single}/download-pdf", headers=self.headers)
            self.assertEqual(res_pdf.status_code, 200)
            self.assertTrue(res_pdf.content.startswith(b"%PDF"))

            # 3. Verifikasi QR publik terpadu (/verify/cert/{token}) langsung mengenali Pelatihan Internal
            res_v_html = self.client.get(f"/verify/cert/{token_single}")
            self.assertEqual(res_v_html.status_code, 200, res_v_html.text)
            self.assertIn("PELATIHAN TURBINE CONTROL TEST 2026", res_v_html.text)
            self.assertIn("Sertifikat Pelatihan Internal", res_v_html.text)
            self.assertIn("88****1A", res_v_html.text)

            res_v_png = self.client.get(f"/verify/cert/{token_single}/preview.png")
            self.assertEqual(res_v_png.status_code, 200)
            self.assertTrue(res_v_png.content.startswith(b"\x89PNG"))

            res_v_dl = self.client.get(f"/verify/cert/{token_single}/download")
            self.assertEqual(res_v_dl.status_code, 200)
            self.assertTrue(res_v_dl.content.startswith(b"%PDF"))

            # 4. Generate 1-klik langsung dari ID Pelatihan existing via endpoint pelatihan
            res_regen = self.client.post(
                f"/api/pelatihan/{id_pel_single}/generate-certificate",
                json={"kota_terbit": "Gresik", "predikat": "Sangat Memuaskan"},
                headers=self.headers,
            )
            self.assertEqual(res_regen.status_code, 200, res_regen.text)
            self.assertEqual(res_regen.json()["data"]["qr_token"], token_single)

            # 5. Generate massal pelatihan internal dari CSV rows (pegawai 9510004D)
            res_bulk = self.client.post(
                "/api/sertifikat-eksternal/bulk-generate-pelatihan",
                json={
                    "rows": [{"nid": "9510004D", "judul_pelatihan": "PELATIHAN BULK INTERNAL TEST"}],
                    "default_meta": {"penyelenggara": "TDC PLN NPS", "tgl_terbit": "2026-09-15"},
                },
                headers=self.headers,
            )
            self.assertEqual(res_bulk.status_code, 200, res_bulk.text)
            bulk_res = res_bulk.json()["result"]
            self.assertEqual(bulk_res["total_berhasil"], 1)
            created_ids.append(bulk_res["items"][0]["id_pelatihan"])
        finally:
            db = SessionLocal()
            try:
                if created_ids:
                    for pid in created_ids:
                        self.client.delete(f"/api/pelatihan/{pid}", headers=self.headers)
                    db.query(Pelatihan).filter(Pelatihan.id_pelatihan.in_(created_ids)).delete(synchronize_session=False)
                    db.commit()
            finally:
                db.close()

    def test_21_gemini_flash_lite_latest_mock_and_cache(self):
        import io
        import json
        from unittest.mock import patch, MagicMock
        from PIL import Image
        import services.sertifikat_eksternal_service as svc

        buf = io.BytesIO()
        Image.new("RGB", (400, 280), color=(248, 250, 252)).save(buf, format="PNG")
        dummy_png = buf.getvalue()

        mock_layout = {
            "nomor": {"x": 0.5, "y": 0.25, "size": 14, "align": "center"},
            "nama": {"x": 0.5, "y": 0.42, "size": 30, "align": "center"},
            "qr_code": {"x": 0.88, "y": 0.84, "size": 0.08},
        }
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "modelVersion": "gemini-3.5-flash-lite",
            "usageMetadata": {"totalTokenCount": 42},
            "candidates": [
                {"content": {"parts": [{"text": json.dumps(mock_layout)}]}}
            ],
        }
        mock_client_instance = MagicMock()
        mock_client_instance.__enter__.return_value = mock_client_instance
        mock_client_instance.__exit__.return_value = False
        mock_client_instance.post.return_value = mock_response

        with svc._GEMINI_CACHE_LOCK:
            svc._GEMINI_LAYOUT_CACHE.clear()

        with patch("httpx.Client", return_value=mock_client_instance) as _:
            conn_res = svc.test_gemini_api_key("AIzaMockFlashLiteTestKey")
            self.assertTrue(conn_res["ok"])
            self.assertEqual(conn_res["model"], "gemini-flash-lite-latest")
            self.assertEqual(conn_res["model_version"], "gemini-3.5-flash-lite")

            layout1, used1, _ = svc.analyze_layout_with_gemini_ai(
                dummy_png,
                gemini_api_key="AIzaMockFlashLiteTestKey",
                sample_bytes=dummy_png,
            )
            self.assertTrue(used1)
            self.assertIn("qr_code", layout1)

            # Panggilan kedua untuk template + sample identik harus hit cache SHA-256 (hemat kuota)
            layout2, used2, msg2 = svc.analyze_layout_with_gemini_ai(
                dummy_png,
                gemini_api_key="AIzaMockFlashLiteTestKey",
                sample_bytes=dummy_png,
            )
            self.assertTrue(used2)
            self.assertIn("cache", msg2.lower())
            self.assertEqual(layout1, layout2)

            # Total HTTP POST ke Gemini hanya 2x (1 test_gemini_api_key + 1 analyze pertama)
            self.assertEqual(mock_client_instance.post.call_count, 2)
            _, post_kwargs = mock_client_instance.post.call_args
            post_args, _ = mock_client_instance.post.call_args
            self.assertIn("gemini-flash-lite-latest:generateContent", post_args[0])
            self.assertEqual(post_kwargs["headers"].get("x-goog-api-key"), "AIzaMockFlashLiteTestKey")
            self.assertEqual(
                post_kwargs["json"]["generationConfig"]["thinkingConfig"],
                {"thinkingLevel": "minimal"},
            )

    def test_22_qr_code_with_tdc_logo_and_layout_toggle(self):
        import io
        from unittest.mock import patch
        from PIL import Image
        import services.sertifikat_eksternal_service as svc

        url = "https://pln-nps-monitoring-tdc.vercel.app/verify/cert/TEST_QR_LOGO_TDC_2026"
        png_logo = svc.generate_qr_code_image_bytes(url, with_logo=True)
        png_plain = svc.generate_qr_code_image_bytes(url, with_logo=False)

        self.assertTrue(png_logo.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertTrue(png_plain.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertNotEqual(png_logo, png_plain, "QR berlogo TDC harus berbeda dari QR polos")

        im_logo = Image.open(io.BytesIO(png_logo)).convert("RGB")
        im_plain = Image.open(io.BytesIO(png_plain)).convert("RGB")
        self.assertEqual(im_logo.size, im_plain.size)

        # Pastikan area tengah mengandung piksel berwarna non-grayscale (logo TDC PLN)
        w, h = im_logo.size
        center_crop = im_logo.crop((int(w * 0.36), int(h * 0.36), int(w * 0.64), int(h * 0.64)))
        raw_rgb = center_crop.tobytes()
        colored_pixels = sum(
            1
            for i in range(0, len(raw_rgb), 3)
            if max(
                abs(raw_rgb[i] - raw_rgb[i + 1]),
                abs(raw_rgb[i + 1] - raw_rgb[i + 2]),
                abs(raw_rgb[i] - raw_rgb[i + 2]),
            ) > 20
        )
        self.assertGreater(colored_pixels, 20, "Logo TDC PLN harus tersemat di bagian tengah QR Code")

        # Uji fallback aman bila file logo tidak ditemukan
        with patch.object(svc, "_load_tdc_qr_logo_rgba", return_value=None):
            png_fallback = svc.generate_qr_code_image_bytes(url, with_logo=True)
            self.assertEqual(png_fallback, png_plain)

        # Pastikan PDF dengan qr_with_logo=True dan qr_with_logo=False keduanya valid
        pdf_with_logo = svc.generate_certificate_pdf({
            "nomor_sertifikat": "901/TDC/PLN-NPS/XI/2026",
            "nama_peserta": "PESERTA QR LOGO",
            "instansi": "PT PLN NPS",
            "judul_pelatihan": "UJI QR BERLOGO TDC",
            "tgl_terbit": "2026-11-22",
            "qr_token": "TEST_QR_LOGO_PDF_1",
            "layout_override": {"qr_with_logo": True},
        })
        pdf_plain_qr = svc.generate_certificate_pdf({
            "nomor_sertifikat": "902/TDC/PLN-NPS/XI/2026",
            "nama_peserta": "PESERTA QR POLOS",
            "instansi": "PT PLN NPS",
            "judul_pelatihan": "UJI QR POLOS",
            "tgl_terbit": "2026-11-22",
            "qr_token": "TEST_QR_LOGO_PDF_2",
            "layout_override": {"qr_with_logo": False},
        })
        self.assertTrue(pdf_with_logo.startswith(b"%PDF-"))
        self.assertTrue(pdf_plain_qr.startswith(b"%PDF-"))

    def test_23_bulk_generate_custom_signer_default_meta(self):
        res_bulk = self.client.post(
            "/api/sertifikat-eksternal/bulk-generate",
            json={
                "rows": [
                    {"nama_peserta": "Peserta Signer Default", "instansi": "PT Mitra Energi"},
                    {
                        "nama_peserta": "Peserta Signer Row Override",
                        "instansi": "PT Mitra Energi",
                        "nama_penandatangan": "BUDI OVERRIDE",
                        "jabatan_penandatangan": "VP Learning Center",
                    },
                ],
                "default_meta": {
                    "judul_pelatihan": "Pelatihan K3 Pembangkitan Batch 2026",
                    "tgl_pelaksanaan": "20-22 November 2026",
                    "tgl_terbit": "2026-11-22",
                    "instansi": "Eksternal",
                    "masa_berlaku_tahun": 2,
                    "nama_penandatangan": "ANDI PRATAMA",
                    "jabatan_penandatangan": "VP Human Capital & TDC",
                },
            },
            headers=self.headers,
        )
        self.assertEqual(res_bulk.status_code, 200, res_bulk.text)
        result = res_bulk.json()["result"]
        self.assertEqual(result["total_berhasil"], 2)
        created_items = result["items"]
        by_name = {c["nama_peserta"]: c for c in created_items}

        try:
            self.assertEqual(by_name["Peserta Signer Default"]["nama_penandatangan"], "ANDI PRATAMA")
            self.assertEqual(by_name["Peserta Signer Default"]["jabatan_penandatangan"], "VP Human Capital & TDC")
            self.assertEqual(by_name["Peserta Signer Row Override"]["nama_penandatangan"], "BUDI OVERRIDE")
            self.assertEqual(by_name["Peserta Signer Row Override"]["jabatan_penandatangan"], "VP Learning Center")
        finally:
            for item in created_items:
                self.client.delete(
                    f"/api/sertifikat-eksternal/{item['id_sertifikat_eksternal']}",
                    headers=self.headers,
                )

    def test_24_template_catalog_category_upload_and_meta_update(self):
        import io
        from PIL import Image

        img = Image.new("RGB", (800, 566), color=(248, 250, 252))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        png_bytes = buf.getvalue()

        res_up = self.client.post(
            "/api/sertifikat-eksternal/template-desain/upload",
            files={"file": ("k3_tpl.png", png_bytes, "image/png")},
            data={
                "nama_template": "Template K3 Pembangkit 2026",
                "kategori_template": "K3 & Keselamatan",
                "catatan": "Khusus pelatihan keselamatan kerja",
            },
            headers=self.headers,
        )
        self.assertEqual(res_up.status_code, 200, res_up.text)
        up_data = res_up.json()["data"]
        tpl_id = up_data["id_template"]
        self.assertEqual(up_data["kategori_template"], "K3 & Keselamatan")

        try:
            # Cek daftar template & daftar kategori dinamis
            res_list = self.client.get("/api/sertifikat-eksternal/template-desain/list", headers=self.headers)
            self.assertEqual(res_list.status_code, 200, res_list.text)
            body = res_list.json()
            self.assertIn("categories", body)
            self.assertIn("K3 & Keselamatan", body["categories"])
            found = next((t for t in body["data"] if t["id_template"] == tpl_id), None)
            self.assertIsNotNone(found)
            self.assertEqual(found["kategori_template"], "K3 & Keselamatan")

            # Perbarui metadata & kategori kustom via PATCH .../meta
            res_meta = self.client.patch(
                f"/api/sertifikat-eksternal/template-desain/{tpl_id}/meta",
                json={
                    "nama_template": "Template Operasi Pembangkit Khusus",
                    "kategori_template": "Operasi Pembangkit",
                    "catatan": "Diperbarui ke kategori kustom",
                },
                headers=self.headers,
            )
            self.assertEqual(res_meta.status_code, 200, res_meta.text)
            self.assertEqual(res_meta.json()["data"]["kategori_template"], "Operasi Pembangkit")

            res_list2 = self.client.get("/api/sertifikat-eksternal/template-desain/list", headers=self.headers)
            body2 = res_list2.json()
            self.assertIn("Operasi Pembangkit", body2["categories"])
            found2 = next((t for t in body2["data"] if t["id_template"] == tpl_id), None)
            self.assertEqual(found2["nama_template"], "Template Operasi Pembangkit Khusus")
            self.assertEqual(found2["kategori_template"], "Operasi Pembangkit")
        finally:
            self.client.delete(f"/api/sertifikat-eksternal/template-desain/{tpl_id}", headers=self.headers)
            self.client.post("/api/sertifikat-eksternal/template-desain/reset-default", headers=self.headers)


if __name__ == "__main__":
    unittest.main()

