# ============================================================================
# KATEGORI        : TESTING - UNDUH .ZIP PER PEGAWAI (PELATIHAN / SERTIFIKASI / SEMUA)
# FUNGSI          : Memverifikasi endpoint POST /api/pegawai/{id_pegawai}/download-zip
#                   untuk 3 opsi scope (pelatihan, sertifikasi, all), checkbox
#                   include_history (riwayat perpanjangan & arsip > 3 thn), RBAC
#                   viewer self-only, soft-delete exclusion, 404 tanpa PDF, dan audit log.
# CARI            : [CARI: test pegawai zip download, download_pegawai_zip, include_history]
# TITIK UBAH UTAMA: TestPegawaiZipDownload
# ============================================================================

import io
import os
import sys
import unittest
import zipfile
from datetime import date, timedelta

from openpyxl import load_workbook

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

from fastapi.testclient import TestClient  # noqa: E402

from config.database import SessionLocal  # noqa: E402
from config.timeutil import now_utc_naive, today_wib  # noqa: E402
from main import app  # noqa: E402
from models import (  # noqa: E402
    AuditLog,
    KodeJabatan,
    MasterJenisSertifikasi,
    Pegawai,
    Pelatihan,
    RiwayatSertifikasi,
    Sertifikasi,
    User,
)
from services.auth_service import hash_password  # noqa: E402
from services.dokumen_service import create_dokumen  # noqa: E402
from services.sertifikasi_service import _archive_cutoff  # noqa: E402

client = TestClient(app)

MINIMAL_PDF = (
    b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
)


def _login(nid: str, pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


class TestPegawaiZipDownload(unittest.TestCase):
    created_pegawai_ids = []
    created_user_ids = []
    created_sert_ids = []
    created_riwayat_ids = []
    created_pel_ids = []

    @classmethod
    def setUpClass(cls):
        cls.admin_headers = _login("8810001A")
        cls.today = today_wib()
        cls.cutoff = _archive_cutoff(cls.today)

        with SessionLocal() as db:
            master = db.query(MasterJenisSertifikasi).first()
            jab = db.query(KodeJabatan).first()
            assert master is not None
            assert jab is not None

            peg_main = Pegawai(
                nid="PZIP001",
                nama_lengkap="=CMD|Pegawai Zip Utama",
                id_jabatan=jab.id_jabatan,
                unit_kerja="UP Paiton",
                email_korporat="pzip001@pln.local",
                status_aktif=1,
            )
            peg_empty = Pegawai(
                nid="PZIP002",
                nama_lengkap="Pegawai Tanpa PDF",
                id_jabatan=jab.id_jabatan,
                unit_kerja="UP Gresik",
                email_korporat="pzip002@pln.local",
                status_aktif=1,
            )
            db.add_all([peg_main, peg_empty])
            db.flush()
            cls.peg_id = peg_main.id_pegawai
            cls.empty_peg_id = peg_empty.id_pegawai
            cls.created_pegawai_ids = [peg_main.id_pegawai, peg_empty.id_pegawai]

            u_viewer = User(
                id_pegawai=peg_main.id_pegawai,
                username_nid="PZIP001",
                password_hash=hash_password("pln12345"),
                role="viewer",
                is_active=1,
            )
            db.add(u_viewer)
            db.flush()
            cls.created_user_ids = [u_viewer.id_user]

            # 1. Sertifikasi aktif (punya PDF)
            s_aktif = Sertifikasi(
                id_pegawai=peg_main.id_pegawai,
                id_jenis_sertifikasi=master.id_jenis_sertifikasi,
                nomor_sertifikat="S-AKTIF-01",
                judul_sertifikasi="Ahli K3 Listrik",
                tahun_sertifikasi=2025,
                tgl_terbit=date(2025, 1, 10),
                tgl_expired=cls.today + timedelta(days=365),
                status_masa_berlaku="AKTIF",
            )
            # 2. Sertifikasi arsip > 3 tahun (punya PDF)
            s_arsip = Sertifikasi(
                id_pegawai=peg_main.id_pegawai,
                id_jenis_sertifikasi=master.id_jenis_sertifikasi,
                nomor_sertifikat="S-ARSIP-02",
                judul_sertifikasi="Sertifikat Turbin Lama",
                tahun_sertifikasi=2018,
                tgl_terbit=date(2018, 1, 10),
                tgl_expired=cls.cutoff - timedelta(days=10),
                status_masa_berlaku="EXPIRED",
            )
            # 3. Sertifikasi soft-deleted (tidak boleh ikut ZIP)
            s_deleted = Sertifikasi(
                id_pegawai=peg_main.id_pegawai,
                id_jenis_sertifikasi=master.id_jenis_sertifikasi,
                nomor_sertifikat="S-DEL-03",
                judul_sertifikasi="Sertifikat Dihapus",
                tahun_sertifikasi=2024,
                tgl_terbit=date(2024, 1, 10),
                tgl_expired=cls.today + timedelta(days=100),
                status_masa_berlaku="AKTIF",
                deleted_at=now_utc_naive(),
            )
            db.add_all([s_aktif, s_arsip, s_deleted])
            db.flush()
            cls.created_sert_ids = [s_aktif.id_sertifikasi, s_arsip.id_sertifikasi, s_deleted.id_sertifikasi]

            d_aktif, _ = create_dokumen(
                db, "sertifikasi", s_aktif.id_sertifikasi, peg_main.id_pegawai,
                "aktif.pdf", MINIMAL_PDF + b"%AK1", None,
            )
            s_aktif.id_dokumen = d_aktif.id_dokumen

            d_arsip, _ = create_dokumen(
                db, "sertifikasi", s_arsip.id_sertifikasi, peg_main.id_pegawai,
                "arsip.pdf", MINIMAL_PDF + b"%AR2", None,
            )
            s_arsip.id_dokumen = d_arsip.id_dokumen

            d_del, _ = create_dokumen(
                db, "sertifikasi", s_deleted.id_sertifikasi, peg_main.id_pegawai,
                "deleted.pdf", MINIMAL_PDF + b"%DL3", None,
            )
            s_deleted.id_dokumen = d_del.id_dokumen

            # 4. Riwayat perpanjangan (punya PDF)
            riw = RiwayatSertifikasi(
                id_sertifikasi_asal=s_aktif.id_sertifikasi,
                id_pegawai=peg_main.id_pegawai,
                id_jenis_sertifikasi=master.id_jenis_sertifikasi,
                nomor_sertifikat_lama="S-RIW-01",
                judul_sertifikasi_lama="Ahli K3 Listrik",
                tahun_sertifikasi_lama=2022,
                tgl_terbit_lama=date(2022, 1, 10),
                tgl_expired_lama=date(2025, 1, 10),
                perpanjangan_ke=1,
            )
            db.add(riw)
            db.flush()
            cls.created_riwayat_ids = [riw.id_riwayat]
            d_riw, _ = create_dokumen(
                db, "riwayat", riw.id_riwayat, peg_main.id_pegawai,
                "riwayat.pdf", MINIMAL_PDF + b"%RW4", None,
            )
            riw.id_dokumen = d_riw.id_dokumen

            # 5. Pelatihan aktif (punya PDF) + Pelatihan tanpa PDF + Pelatihan soft-deleted
            pel_pdf = Pelatihan(
                id_pegawai=peg_main.id_pegawai,
                judul_pelatihan="Diklat Boiler Dasar",
                penyelenggara="PLN Udiklat",
                tahun_pelaksanaan=2025,
                tgl_mulai=date(2025, 3, 1),
                tgl_selesai=date(2025, 3, 5),
                is_non_expired=1,
            )
            pel_no_pdf = Pelatihan(
                id_pegawai=peg_main.id_pegawai,
                judul_pelatihan="Diklat Tanpa Scan",
                penyelenggara="PLN Udiklat",
                tahun_pelaksanaan=2024,
                is_non_expired=1,
            )
            pel_del = Pelatihan(
                id_pegawai=peg_main.id_pegawai,
                judul_pelatihan="Diklat Terhapus",
                penyelenggara="PLN Udiklat",
                tahun_pelaksanaan=2023,
                is_non_expired=1,
                deleted_at=now_utc_naive(),
            )
            db.add_all([pel_pdf, pel_no_pdf, pel_del])
            db.flush()
            cls.created_pel_ids = [pel_pdf.id_pelatihan, pel_no_pdf.id_pelatihan, pel_del.id_pelatihan]

            d_pel, _ = create_dokumen(
                db, "pelatihan", pel_pdf.id_pelatihan, peg_main.id_pegawai,
                "pelatihan.pdf", MINIMAL_PDF + b"%PL5", None,
            )
            pel_pdf.id_dokumen = d_pel.id_dokumen

            # 6. Pegawai tanpa PDF (hanya metadata)
            s_empty = Sertifikasi(
                id_pegawai=peg_empty.id_pegawai,
                id_jenis_sertifikasi=master.id_jenis_sertifikasi,
                nomor_sertifikat="S-EMPTY-01",
                judul_sertifikasi="Sertifikat Tanpa Scan",
                tahun_sertifikasi=2025,
                tgl_terbit=date(2025, 2, 1),
                tgl_expired=cls.today + timedelta(days=200),
                status_masa_berlaku="AKTIF",
            )
            db.add(s_empty)
            db.flush()
            cls.created_sert_ids.append(s_empty.id_sertifikasi)
            db.commit()

        cls.viewer_headers = _login("PZIP001")

    @classmethod
    def tearDownClass(cls):
        with SessionLocal() as db:
            if cls.created_riwayat_ids:
                db.query(RiwayatSertifikasi).filter(
                    RiwayatSertifikasi.id_riwayat.in_(cls.created_riwayat_ids)
                ).delete(synchronize_session=False)
            if cls.created_sert_ids:
                db.query(Sertifikasi).filter(
                    Sertifikasi.id_sertifikasi.in_(cls.created_sert_ids)
                ).delete(synchronize_session=False)
            if cls.created_pel_ids:
                db.query(Pelatihan).filter(
                    Pelatihan.id_pelatihan.in_(cls.created_pel_ids)
                ).delete(synchronize_session=False)
            if cls.created_user_ids:
                db.query(User).filter(User.id_user.in_(cls.created_user_ids)).delete(synchronize_session=False)
            if cls.created_pegawai_ids:
                db.query(Pegawai).filter(Pegawai.id_pegawai.in_(cls.created_pegawai_ids)).delete(synchronize_session=False)
            db.commit()

    def _open_zip(self, raw_bytes: bytes) -> zipfile.ZipFile:
        return zipfile.ZipFile(io.BytesIO(raw_bytes), "r")

    def test_01_scope_pelatihan_only(self):
        r = client.post(
            f"/api/pegawai/{self.peg_id}/download-zip",
            headers=self.admin_headers,
            json={"scope": "pelatihan", "include_history": True},
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.headers.get("x-pdf-included"), "1")
        self.assertIn("Pelatihan.zip", r.headers.get("content-disposition", ""))
        with self._open_zip(r.content) as zf:
            names = zf.namelist()
            pdfs = [n for n in names if n.lower().endswith(".pdf")]
            self.assertEqual(len(pdfs), 1)
            self.assertIn("Diklat_Boiler_Dasar", pdfs[0])
            self.assertFalse(any("Sertifikat" in n for n in pdfs))
            self.assertFalse(any("Dihapus" in n or "Terhapus" in n for n in names))
            # Verifikasi sanitasi formula injection di Rekap Excel
            xlsx_names = [n for n in names if n.endswith(".xlsx")]
            self.assertEqual(len(xlsx_names), 1)
            wb = load_workbook(io.BytesIO(zf.read(xlsx_names[0])), read_only=True)
            profil_rows = list(wb["Profil"].iter_rows(values_only=True))
            self.assertTrue(str(profil_rows[1][1]).startswith("'=CMD|"))
            wb.close()

    def test_02_scope_sertifikasi_without_and_with_history(self):
        # Tanpa riwayat & arsip > 3 thn -> hanya 1 PDF aktif
        r_no_hist = client.post(
            f"/api/pegawai/{self.peg_id}/download-zip",
            headers=self.admin_headers,
            json={"scope": "sertifikasi", "include_history": False},
        )
        self.assertEqual(r_no_hist.status_code, 200, r_no_hist.text)
        self.assertEqual(r_no_hist.headers.get("x-pdf-included"), "1")
        with self._open_zip(r_no_hist.content) as zf:
            pdfs = [n for n in zf.namelist() if n.endswith(".pdf")]
            self.assertEqual(len(pdfs), 1)
            self.assertIn("Ahli_K3_Listrik", pdfs[0])

        # Dengan riwayat & arsip > 3 thn -> 3 PDF (aktif + arsip >3thn + riwayat perpanjangan)
        r_with_hist = client.post(
            f"/api/pegawai/{self.peg_id}/download-zip",
            headers=self.admin_headers,
            json={"scope": "sertifikasi", "include_history": True},
        )
        self.assertEqual(r_with_hist.status_code, 200, r_with_hist.text)
        self.assertEqual(r_with_hist.headers.get("x-pdf-included"), "3")
        with self._open_zip(r_with_hist.content) as zf:
            pdfs = [n for n in zf.namelist() if n.endswith(".pdf")]
            self.assertEqual(len(pdfs), 3)
            self.assertTrue(any(n.startswith("Sertifikasi/") for n in pdfs))
            self.assertEqual(sum(1 for n in pdfs if n.startswith("Riwayat_dan_Arsip/")), 2)

    def test_03_scope_all_toggle_history_and_audit(self):
        # Semua tanpa riwayat & arsip -> 2 PDF (1 sert aktif + 1 pelatihan)
        r_active = client.post(
            f"/api/pegawai/{self.peg_id}/download-zip",
            headers=self.admin_headers,
            json={"scope": "all", "include_history": False},
        )
        self.assertEqual(r_active.status_code, 200, r_active.text)
        self.assertEqual(r_active.headers.get("x-pdf-included"), "2")
        with self._open_zip(r_active.content) as zf:
            pdfs = [n for n in zf.namelist() if n.endswith(".pdf")]
            self.assertEqual(len(pdfs), 2)
            self.assertFalse(any(n.startswith("Riwayat_dan_Arsip/") for n in pdfs))
            self.assertTrue(any(n.startswith("Sertifikasi/") for n in pdfs))
            self.assertTrue(any(n.startswith("Pelatihan/") for n in pdfs))

        # Semua dengan riwayat & arsip -> 4 PDF (1 sert aktif + 1 arsip + 1 riwayat + 1 pelatihan)
        r_full = client.post(
            f"/api/pegawai/{self.peg_id}/download-zip",
            headers=self.admin_headers,
            json={"scope": "all", "include_history": True},
        )
        self.assertEqual(r_full.status_code, 200, r_full.text)
        self.assertEqual(r_full.headers.get("x-pdf-included"), "4")
        with self._open_zip(r_full.content) as zf:
            pdfs = [n for n in zf.namelist() if n.endswith(".pdf")]
            self.assertEqual(len(pdfs), 4)
            self.assertEqual(sum(1 for n in pdfs if n.startswith("Riwayat_dan_Arsip/")), 2)

        with SessionLocal() as db:
            aud = (
                db.query(AuditLog)
                .filter(
                    AuditLog.aksi == "DOWNLOAD_PEGAWAI_ZIP",
                    AuditLog.entitas_id == str(self.peg_id),
                )
                .order_by(AuditLog.id_audit.desc())
                .first()
            )
            self.assertIsNotNone(aud)

    def test_04_rbac_and_errors(self):
        # Unauthenticated -> 401
        r_unauth = client.post(f"/api/pegawai/{self.peg_id}/download-zip", json={"scope": "all"})
        self.assertEqual(r_unauth.status_code, 401)

        # Viewer boleh unduh miliknya sendiri
        r_self = client.post(
            f"/api/pegawai/{self.peg_id}/download-zip",
            headers=self.viewer_headers,
            json={"scope": "pelatihan"},
        )
        self.assertEqual(r_self.status_code, 200)

        # Viewer ditolak untuk pegawai lain -> 403
        r_other = client.post(
            f"/api/pegawai/{self.empty_peg_id}/download-zip",
            headers=self.viewer_headers,
            json={"scope": "all"},
        )
        self.assertEqual(r_other.status_code, 403)

        # Pegawai tanpa PDF -> 404 jelas
        r_no_pdf = client.post(
            f"/api/pegawai/{self.empty_peg_id}/download-zip",
            headers=self.admin_headers,
            json={"scope": "all", "include_history": True},
        )
        self.assertEqual(r_no_pdf.status_code, 404)

        # Scope tidak valid -> 400
        r_bad_scope = client.post(
            f"/api/pegawai/{self.peg_id}/download-zip",
            headers=self.admin_headers,
            json={"scope": "invalid_scope"},
        )
        self.assertEqual(r_bad_scope.status_code, 400)


if __name__ == "__main__":
    unittest.main()
