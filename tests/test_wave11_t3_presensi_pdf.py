# ============================================================================
# KATEGORI        : TESTING - WAVE 11 TRACK 3 (PRESENSI SPLIT, TTD & PDF RESMI)
# FUNGSI          : Menguji split field Internal vs Eksternal, kamera selfie dual-path,
#                   sanitasi PNG tanda tangan, dual PresensiMedia, PDF Daftar Hadir, dan ZIP.
# CARI            : [CARI: test wave 11 track 3, presensi split field, kamera selfie, signature pad, PDF daftar hadir]
# TITIK UBAH UTAMA: _create_approved_agenda_orm, _make_signature_png, TestWave11T3PresensiPdf
# ============================================================================

"""
Test Suite Wave 11 — Track 3:
- Poin 10: Pemisahan 3 field presensi (NID, Unit/Divisi, Jabatan) vs Asal Instansi Eksternal + propagasi `kategori_pemohon`
- Poin 11: Kamera Selfie Langsung Dual-Path (`getUserMedia` + fallback `capture="user"`, 0 `capture="environment"`, CSP ketat)
- Poin 12: Signature Pad PNG (`sanitize_signature_png_bytes`), dual `PresensiMedia` (`foto` & `ttd` coexist + filter `jenis_media=='foto'`),
           Engine PDF Daftar Hadir Resmi (`pymupdf`, 6-col Internal vs 4-col Eksternal, `RUANGAN` anti-meluber, paginasi >15 peserta, TTD PNG embedded),
           Endpoint `GET /api/reservasi/presensi/{agenda_id}/export-pdf` (RBAC & audit),
           Struktur Paket `.zip` baru (`Daftar_Hadir_*.pdf`, `.xlsx`, `.csv`, `foto kehadiran/`, `tanda tangan/`).

Berjalan terisolasi penuh melalui `tests._isolated_env`.
"""

import io
import os
import re
import sys
import unittest
import zipfile
from datetime import timedelta

import openpyxl
import pymupdf
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import tests._isolated_env  # noqa: F401,E402

from fastapi.testclient import TestClient  # noqa: E402
from config.database import SessionLocal  # noqa: E402
from config.timeutil import today_wib  # noqa: E402
from main import app  # noqa: E402
from models import AuditLog  # noqa: E402
from models.tdc_reservasi import Agenda, PresensiMedia, PresensiPeserta, Room  # noqa: E402
from services.reservasi import presensi_service  # noqa: E402
from services.state_backend import get_state_backend  # noqa: E402

client = TestClient(app)


def _login(nid: str, pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _create_room(name: str, kapasitas: str = "40 Orang") -> int:
    with SessionLocal() as db:
        rm = Room(room_nama=name, room_kapasitas=kapasitas, room_lantai="2", room_kategori="Kelas")
        db.add(rm)
        db.commit()
        db.refresh(rm)
        return int(rm.room_id)


def _create_approved_agenda_orm(
    *,
    room_id: int,
    nama: str,
    kategori_pemohon: str = "INTERNAL",
    tgl_start: str,
    tgl_end: str = "",
) -> dict:
    with SessionLocal() as db:
        ag = Agenda(
            agenda_kode=f"T3-{os.urandom(3).hex().upper()}",
            agenda_nama=nama,
            agenda_detail="Uji Wave 11 Track 3",
            agenda_tempat=str(room_id),
            room_id=room_id,
            tgl_agenda=tgl_start,
            tgl_selesai=tgl_end or tgl_start,
            waktu="08:00",
            waktu_selesai="16:30",
            jenis_agenda=1,
            agenda_pic_nama="PIC Track 3",
            agenda_pic_kontak="081200009999",
            agenda_pic_email="pic.t3@pln-npservices.com",
            agenda_pic_nid="8810001A",
            kategori_pemohon=kategori_pemohon,
            presensi_wajib_foto=0,
        )
        presensi_service.ensure_agenda_presensi_token(ag, db)
        db.add(ag)
        db.commit()
        db.refresh(ag)
        return {
            "agenda_id": ag.agenda_id,
            "agenda_kode": ag.agenda_kode,
            "presensi_token": ag.presensi_token,
            "kategori_pemohon": ag.kategori_pemohon,
        }


def _make_signature_png(width: int = 360, height: int = 160, blank: bool = False) -> bytes:
    im = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    if not blank:
        draw = ImageDraw.Draw(im)
        draw.line([(40, 110), (110, 45), (170, 115), (260, 50), (310, 95)], fill=(7, 36, 64, 255), width=5)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def _make_sample_jpg(width: int = 640, height: int = 480) -> bytes:
    im = Image.new("RGB", (width, height), (20, 82, 136))
    draw = ImageDraw.Draw(im)
    draw.rectangle([40, 40, width - 40, height - 40], fill=(240, 245, 250))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=88)
    return buf.getvalue()


# Suite pengujian presensi split field, TTD PNG dual media, dan ekspor PDF Daftar Hadir
class TestWave11T3PresensiPdf(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        get_state_backend().delete_prefix("rl:")
        cls.admin_hdr = _login("8810001A")
        cls.manajemen_hdr = _login("8510003C")
        cls.viewer_hdr = _login("9510004D")
        cls.today_str = today_wib().isoformat()

    def test_01_public_page_info_split_fields_camera_signature_and_csp(self):
        """Form publik adaptif INTERNAL vs EKSTERNAL, live camera, signature pad, 0 inline JS, 0 capture=environment."""
        rm = _create_room("Ruang Form T3")
        ag_int = _create_approved_agenda_orm(room_id=rm, nama="Diklat Internal T3", kategori_pemohon="INTERNAL", tgl_start=self.today_str)
        ag_eks = _create_approved_agenda_orm(room_id=rm, nama="Seminar Eksternal T3", kategori_pemohon="EKSTERNAL", tgl_start=self.today_str)

        # /info mengembalikan kategori_pemohon
        r_info_int = client.get(f"/api/presensi/{ag_int['presensi_token']}/info")
        self.assertEqual(r_info_int.status_code, 200)
        self.assertEqual(r_info_int.json()["kategori_pemohon"], "INTERNAL")

        r_info_eks = client.get(f"/api/presensi/{ag_eks['presensi_token']}/info")
        self.assertEqual(r_info_eks.status_code, 200)
        self.assertEqual(r_info_eks.json()["kategori_pemohon"], "EKSTERNAL")

        # HTML INTERNAL
        r_html_int = client.get(f"/presensi/{ag_int['presensi_token']}")
        self.assertEqual(r_html_int.status_code, 200)
        html_int = r_html_int.text
        for must_id in (
            'id="nidInput"',
            'id="unitKerjaInput"',
            'id="jabatanInput"',
            'id="asalInstansiInput"',
            'id="fotoCameraBtn"',
            'id="fotoCameraInput"',
            'id="fotoTriggerBtn"',
            'id="cameraModal"',
            'id="cameraVideoEl"',
            'id="cameraSnapBtn"',
            'id="cameraFlipBtn"',
            'id="cameraCloseBtn"',
            'id="signatureCanvas"',
            'id="signatureClearBtn"',
            'data-kategori-pemohon="INTERNAL"',
        ):
            self.assertIn(must_id, html_int)

        # Invarian CSP, anti-slop, & test_wave10 L86
        self.assertNotIn('capture="environment"', html_int)
        self.assertIn('capture="user"', html_int)
        self.assertNotIn("onclick=", html_int.lower())
        self.assertNotIn("onchange=", html_int.lower())
        self.assertIsNone(re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html_int, re.IGNORECASE))
        self.assertIsNone(re.search(r"https?://(cdn|fonts|cdnjs|unpkg)", html_int, re.IGNORECASE))
        self.assertIsNone(re.search(r"(linear|radial|conic)-gradient", html_int, re.IGNORECASE))

        # HTML EKSTERNAL
        r_html_eks = client.get(f"/presensi/{ag_eks['presensi_token']}")
        self.assertEqual(r_html_eks.status_code, 200)
        self.assertIn('data-kategori-pemohon="EKSTERNAL"', r_html_eks.text)

    def test_02_split_field_validation_internal_vs_external_and_legacy_fallback(self):
        """Validasi split field Internal PLN, Tamu di agenda Internal, Agenda Eksternal, dan fallback legacy."""
        rm = _create_room("Ruang Validasi T3")
        ag_int = _create_approved_agenda_orm(room_id=rm, nama="Diklat Internal Validasi", kategori_pemohon="INTERNAL", tgl_start=self.today_str)
        ag_eks = _create_approved_agenda_orm(room_id=rm, nama="Forum Eksternal Validasi", kategori_pemohon="EKSTERNAL", tgl_start=self.today_str)
        tok_int = ag_int["presensi_token"]
        tok_eks = ag_eks["presensi_token"]

        # Internal PLN tanpa jabatan ditolak 400 saat unit_kerja diisi
        r_no_jab = client.post(
            f"/api/presensi/{tok_int}/submit",
            data={
                "nama_lengkap": "Pegawai Tanpa Jabatan",
                "is_eksternal": "0",
                "nid": "8899001A",
                "unit_kerja": "Divisi TDC",
                "jabatan": "",
                "email": "nojab@pln-npservices.com",
                "no_hp": "081234560001",
            },
        )
        self.assertEqual(r_no_jab.status_code, 400)

        # Internal PLN lengkap -> tersimpan terpisah + unit_bidang gabungan
        r_int_ok = client.post(
            f"/api/presensi/{tok_int}/submit",
            data={
                "nama_lengkap": "Andi Wijaya, S.T.",
                "is_eksternal": "0",
                "nid": "8899002B",
                "unit_kerja": "Divisi Operasi",
                "jabatan": "Lead Engineer",
                "email": "andi.wijaya@pln-npservices.com",
                "no_hp": "081234560002",
            },
        )
        self.assertEqual(r_int_ok.status_code, 201, r_int_ok.text)
        d_int = r_int_ok.json()["data"]
        self.assertEqual(d_int["unit_kerja"], "Divisi Operasi")
        self.assertEqual(d_int["jabatan"], "Lead Engineer")
        self.assertEqual(d_int["unit_bidang"], "Divisi Operasi — Lead Engineer")

        # Tamu eksternal di kegiatan INTERNAL -> NID=EKSTERNAL, asal_instansi tersimpan
        r_guest = client.post(
            f"/api/presensi/{tok_int}/submit",
            data={
                "nama_lengkap": "Narasumber Mitra",
                "is_eksternal": "1",
                "nid": "",
                "asal_instansi": "PT Konsultan Energi Mandiri",
                "email": "narasumber@kem.co.id",
                "no_hp": "081234560003",
            },
        )
        self.assertEqual(r_guest.status_code, 201, r_guest.text)
        d_guest = r_guest.json()["data"]
        self.assertTrue(d_guest["is_eksternal"])
        self.assertEqual(d_guest["nid"], "EKSTERNAL")
        self.assertEqual(d_guest["asal_instansi"], "PT Konsultan Energi Mandiri")
        self.assertIsNone(d_guest["unit_kerja"])
        self.assertIsNone(d_guest["jabatan"])

        # Agenda EKSTERNAL -> wajib asal_instansi, tidak butuh NID/unit/jabatan
        r_eks_ok = client.post(
            f"/api/presensi/{tok_eks}/submit",
            data={
                "nama_lengkap": "Rina Kurniawati",
                "asal_instansi": "Institut Teknologi Sepuluh Nopember",
                "email": "rina@its.ac.id",
                "no_hp": "081234560004",
            },
        )
        self.assertEqual(r_eks_ok.status_code, 201, r_eks_ok.text)
        d_eks = r_eks_ok.json()["data"]
        self.assertTrue(d_eks["is_eksternal"])
        self.assertEqual(d_eks["nid"], "EKSTERNAL")
        self.assertEqual(d_eks["asal_instansi"], "Institut Teknologi Sepuluh Nopember")

    def test_03_signature_sanitization_dual_media_and_photo_purge_preserves_ttd(self):
        """Validasi PNG TTD (trim RGBA, 400 spoofed/blank, 413 >512KB), coexistence foto+ttd, & purge foto pertahankan TTD."""
        # Unit test sanitizer
        sig_raw = _make_signature_png(900, 400, blank=False)
        clean_png, sz = presensi_service.sanitize_signature_png_bytes(sig_raw)
        self.assertTrue(clean_png.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(sz, len(clean_png))
        with Image.open(io.BytesIO(clean_png)) as im:
            self.assertEqual(im.mode, "RGBA")
            self.assertLessEqual(im.width, 600)
            self.assertLessEqual(im.height, 240)

        with self.assertRaises(Exception) as ctx_blank:
            presensi_service.sanitize_signature_png_bytes(_make_signature_png(200, 100, blank=True))
        self.assertEqual(getattr(ctx_blank.exception, "status_code", None), 400)

        with self.assertRaises(Exception) as ctx_spoof:
            presensi_service.sanitize_signature_png_bytes(b"\xff\xd8\xff\xe0not_a_png")
        self.assertEqual(getattr(ctx_spoof.exception, "status_code", None), 400)

        with self.assertRaises(Exception) as ctx_big:
            presensi_service.sanitize_signature_png_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * (512 * 1024 + 100))
        self.assertEqual(getattr(ctx_big.exception, "status_code", None), 413)

        # HTTP submit dengan foto + tanda_tangan
        rm = _create_room("Ruang Dual Media T3")
        ag = _create_approved_agenda_orm(room_id=rm, nama="Agenda Dual Media", kategori_pemohon="INTERNAL", tgl_start=self.today_str)
        aid = ag["agenda_id"]
        tok = ag["presensi_token"]

        jpg = _make_sample_jpg()
        png_sig = _make_signature_png()
        r_sub = client.post(
            f"/api/presensi/{tok}/submit",
            data={
                "nama_lengkap": "Budi Dual Media",
                "is_eksternal": "0",
                "nid": "8812345A",
                "unit_kerja": "Divisi TDC",
                "jabatan": "Instructor",
                "email": "budi.dual@pln-npservices.com",
                "no_hp": "081234560010",
            },
            files={
                "foto": ("selfie.jpg", jpg, "image/jpeg"),
                "tanda_tangan": ("ttd.png", png_sig, "image/png"),
            },
        )
        self.assertEqual(r_sub.status_code, 201, r_sub.text)
        pid = r_sub.json()["data"]["presensi_id"]
        self.assertTrue(r_sub.json()["data"]["has_foto"])
        self.assertTrue(r_sub.json()["data"]["has_ttd"])

        # Endpoint /foto/{id} hanya mengembalikan foto (bukan PNG TTD)
        r_foto = client.get(f"/api/reservasi/presensi/foto/{pid}", headers=self.admin_hdr)
        self.assertEqual(r_foto.status_code, 200)
        self.assertFalse(r_foto.content.startswith(b"\x89PNG\r\n\x1a\n"))

        # Purge foto -> media 'foto' terhapus, media 'ttd' tetap utuh!
        r_purge = client.post(f"/api/reservasi/presensi/{aid}/purge-photos", headers=self.admin_hdr)
        self.assertEqual(r_purge.status_code, 200, r_purge.text)
        self.assertEqual(r_purge.json()["purged_count"], 1)
        self.assertEqual(client.get(f"/api/reservasi/presensi/foto/{pid}", headers=self.admin_hdr).status_code, 404)

        with SessionLocal() as db:
            ttd_row = (
                db.query(PresensiMedia)
                .filter(PresensiMedia.presensi_id == pid, PresensiMedia.jenis_media == "ttd")
                .first()
            )
            self.assertIsNotNone(ttd_row)
            rec = db.query(PresensiPeserta).filter(PresensiPeserta.presensi_id == pid).first()
            self.assertEqual(rec.has_foto, 0)
            self.assertEqual(rec.has_ttd, 1)

    def test_04_export_pdf_rbac_audit_variants_overflow_pagination_and_zip(self):
        """PDF Daftar Hadir (RBAC, audit, 6-col Internal vs 4-col Eksternal, ruangan panjang, 22 peserta = 2 hal) & ZIP."""
        long_room = (
            "Auditorium Utama Training & Development Center Lantai 2 Sayap Timur Gedung Nusantara Power Services"
        )
        rm_long = _create_room(long_room)
        ag_int = _create_approved_agenda_orm(
            room_id=rm_long,
            nama="Pelatihan Manajemen Operasi Pembangkit & Keselamatan Kerja Angkatan IV Tahun 2026",
            kategori_pemohon="INTERNAL",
            tgl_start=self.today_str,
        )
        aid_int = ag_int["agenda_id"]
        tok_int = ag_int["presensi_token"]

        jpg = _make_sample_jpg()
        sig_png = _make_signature_png()

        # Submit 22 peserta Internal (3 dengan foto & TTD, sisanya dengan TTD) -> harus jadi 2 halaman PDF
        for i in range(1, 23):
            files = {"tanda_tangan": ("ttd.png", sig_png, "image/png")}
            if i <= 3:
                files["foto"] = ("f.jpg", jpg, "image/jpeg")
            r_sub = client.post(
                f"/api/presensi/{tok_int}/submit",
                data={
                    "nama_lengkap": f"Peserta Pelatihan {i:02d}",
                    "is_eksternal": "0",
                    "nid": f"8800{i:03d}A",
                    "unit_kerja": "Divisi Pemeliharaan",
                    "jabatan": "Engineer",
                    "email": f"peserta{i:02d}@pln-npservices.com",
                    "no_hp": f"08128888{i:04d}",
                },
                files=files,
            )
            self.assertEqual(r_sub.status_code, 201, r_sub.text)

        # RBAC export-pdf
        self.assertEqual(client.get(f"/api/reservasi/presensi/{aid_int}/export-pdf").status_code, 401)
        self.assertEqual(client.get(f"/api/reservasi/presensi/{aid_int}/export-pdf", headers=self.viewer_hdr).status_code, 403)

        r_pdf = client.get(f"/api/reservasi/presensi/{aid_int}/export-pdf", headers=self.manajemen_hdr)
        self.assertEqual(r_pdf.status_code, 200, r_pdf.text)
        self.assertEqual(r_pdf.headers.get("content-type"), "application/pdf")
        self.assertIn("Daftar_Hadir_", r_pdf.headers.get("content-disposition", ""))
        self.assertIn("no-store", r_pdf.headers.get("cache-control", ""))
        self.assertTrue(r_pdf.content.startswith(b"%PDF-"))

        with pymupdf.open(stream=r_pdf.content, filetype="pdf") as doc:
            self.assertEqual(len(doc), 2, "22 peserta harus terbagi menjadi 2 halaman PDF (15 + 7)")
            p1_text = doc[0].get_text("text")
            p2_text = doc[1].get_text("text")
            self.assertIn("DAFTAR HADIR", p1_text)
            self.assertIn("TDC Power Service", p1_text)
            self.assertIn("JABATAN", p1_text)
            self.assertIn("Peserta Pelatihan 01", p1_text)
            self.assertIn("Peserta Pelatihan 15", p1_text)
            self.assertIn("Peserta Pelatihan 16", p2_text)
            self.assertIn("Peserta Pelatihan 22", p2_text)
            # Pastikan nama ruangan panjang masuk terpotong bersih/terbungkus tanpa hilang dan tetap dalam lebar halaman
            self.assertIn("Auditorium Utama", p1_text)
            self.assertGreater(len(doc[0].get_images(full=True)), 3, "Harus menyematkan gambar header/footer & TTD PNG")

        # Audit log EXPORT_PRESENSI_PDF tercatat
        with SessionLocal() as db:
            aud = (
                db.query(AuditLog)
                .filter(AuditLog.aksi == "EXPORT_PRESENSI_PDF", AuditLog.entitas_id == str(aid_int))
                .first()
            )
            self.assertIsNotNone(aud)

        # Varian EKSTERNAL (4 kolom: NO, NAMA, ASAL INSTANSI, TANDA TANGAN)
        rm_eks = _create_room("Ruang Eksternal T3")
        ag_eks = _create_approved_agenda_orm(
            room_id=rm_eks,
            nama="Sosialisasi Mitra Eksternal",
            kategori_pemohon="EKSTERNAL",
            tgl_start=self.today_str,
        )
        aid_eks = ag_eks["agenda_id"]
        tok_eks = ag_eks["presensi_token"]
        r_sub_eks = client.post(
            f"/api/presensi/{tok_eks}/submit",
            data={
                "nama_lengkap": "Direktur Mitra",
                "asal_instansi": "PT Mitra Energi Nusantara",
                "email": "dir@mitra-energi.co.id",
                "no_hp": "081299990001",
            },
            files={"tanda_tangan": ("ttd.png", sig_png, "image/png")},
        )
        self.assertEqual(r_sub_eks.status_code, 201)

        r_pdf_eks = client.get(f"/api/reservasi/presensi/{aid_eks}/export-pdf", headers=self.admin_hdr)
        self.assertEqual(r_pdf_eks.status_code, 200)
        with pymupdf.open(stream=r_pdf_eks.content, filetype="pdf") as doc_eks:
            self.assertEqual(len(doc_eks), 1)
            eks_txt = doc_eks[0].get_text("text")
            self.assertIn("ASAL INSTANSI", eks_txt)
            self.assertNotIn("JABATAN", eks_txt)
            self.assertIn("PT Mitra Energi Nusantara", eks_txt)

        # Paket ZIP handoff baru: PDF + XLSX + CSV + foto kehadiran/ + tanda tangan/
        r_zip = client.get(f"/api/reservasi/presensi/{aid_int}/handoff-zip?part=1", headers=self.admin_hdr)
        self.assertEqual(r_zip.status_code, 200, r_zip.text)
        with zipfile.ZipFile(io.BytesIO(r_zip.content), "r") as zf:
            names = zf.namelist()
            pdf_names = [n for n in names if n.startswith("Daftar_Hadir_") and n.endswith(".pdf")]
            xlsx_names = [n for n in names if n.startswith("Daftar_Hadir_") and n.endswith(".xlsx")]
            foto_names = [n for n in names if n.startswith("foto kehadiran/")]
            ttd_names = [n for n in names if n.startswith("tanda tangan/")]

            self.assertEqual(len(pdf_names), 1)
            self.assertTrue(zf.read(pdf_names[0]).startswith(b"%PDF-"))
            self.assertEqual(len(xlsx_names), 1)
            self.assertEqual(len(foto_names), 3)
            self.assertEqual(len(ttd_names), 22)
            for fn in ttd_names[:3]:
                self.assertTrue(fn.endswith(".png"))
                self.assertTrue(zf.read(fn).startswith(b"\x89PNG\r\n\x1a\n"))

            wb = openpyxl.load_workbook(io.BytesIO(zf.read(xlsx_names[0])))
            ws = wb["Daftar Hadir"]
            self.assertEqual(ws.cell(row=1, column=4).value, "Nama Lengkap")
            wb.close()

            readme = zf.read("README_HANDOFF.txt").decode("utf-8")
            self.assertIn("foto kehadiran/", readme)
            self.assertIn("tanda tangan/", readme)
            self.assertIn(".pdf", readme)

    def test_05_public_submit_with_httponly_cookie_split_fields_and_signature(self):
        """Cookie login HttpOnly tanpa header X-CSRF-Token tetap sukses submit dengan split field + TTD."""
        rm = _create_room("Ruang Cookie T3")
        ag = _create_approved_agenda_orm(room_id=rm, nama="Agenda Cookie T3", kategori_pemohon="INTERNAL", tgl_start=self.today_str)
        tok = ag["presensi_token"]

        cookie_client = TestClient(app)
        r_login = cookie_client.post(
            "/api/auth/login",
            json={"username_nid": "8810001A", "password": "pln12345", "set_cookie": True},
        )
        self.assertEqual(r_login.status_code, 200)

        r_sub = cookie_client.post(
            f"/api/presensi/{tok}/submit",
            data={
                "nama_lengkap": "Admin Cookie T3",
                "is_eksternal": "0",
                "nid": "8810001A",
                "unit_kerja": "Divisi TDC",
                "jabatan": "Admin Sistem",
                "email": "admin.cookie.t3@pln-npservices.com",
                "no_hp": "081255550099",
            },
            files={"tanda_tangan": ("ttd.png", _make_signature_png(), "image/png")},
        )
        self.assertEqual(r_sub.status_code, 201, r_sub.text)
        self.assertTrue(r_sub.json()["data"]["has_ttd"])


if __name__ == "__main__":
    unittest.main()
