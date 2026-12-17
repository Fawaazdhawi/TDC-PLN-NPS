# ============================================================================
# KATEGORI        : TESTING - EKSTERNAL KPI/TABLE PARITY & LAMPIRAN KEGIATAN
# FUNGSI          : Menguji status dinamis WIB (WARNING/sisa_hari), 5 KPI &
#                   filter dinamis Sertifikat Eksternal, serta CRUD, RBAC,
#                   deduplikasi, paginasi, by-subfolder, soft-delete, & CLI
#                   bulk ingest Lampiran Kegiatan (Alembic 0007).
# CARI            : [CARI: test eksternal parity, test lampiran kegiatan, subfolder_ftp, bulk_ingest_lampiran]
# TITIK UBAH UTAMA: TestEksternalParityAndLampiran
# ============================================================================

import json
import os
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

import pymupdf
from openpyxl import Workbook

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

from fastapi.testclient import TestClient  # noqa: E402

from config.database import ROOT_DIR, SessionLocal  # noqa: E402
from config.timeutil import today_wib  # noqa: E402
from main import app  # noqa: E402
from models import AuditLog, Dokumen, LampiranKegiatan, SertifikatEksternal  # noqa: E402
from scripts.bulk_ingest_lampiran import load_manifest, run_bulk_ingest_lampiran  # noqa: E402
from services.backup_monitoring_service import MONITORING_BACKUP_TABLES  # noqa: E402
from services.restore_service import MONITORING_RESTORE_ORDER  # noqa: E402

client = TestClient(app)


def _login(nid: str, pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _make_pdf_bytes(text: str = "Lampiran Kegiatan TDC") -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    raw = doc.tobytes()
    doc.close()
    return raw


class TestEksternalParityAndLampiran(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin = _login("8810001A")
        cls.staff = _login("9210002B")
        cls.mgt = _login("8510003C")
        cls.viewer = _login("9510004D")

    def setUp(self):
        with SessionLocal() as db:
            db.query(SertifikatEksternal).filter(
                SertifikatEksternal.nomor_sertifikat.like("EXT-PARITY-%")
            ).delete(synchronize_session=False)
            db.query(LampiranKegiatan).delete(synchronize_session=False)
            db.commit()

    @classmethod
    def tearDownClass(cls):
        with SessionLocal() as db:
            db.query(SertifikatEksternal).filter(
                SertifikatEksternal.nomor_sertifikat.like("EXT-PARITY-%")
            ).delete(synchronize_session=False)
            db.commit()

    def test_01_eksternal_dynamic_status_kpi_warning_filter_and_tahun(self):
        today = today_wib()
        with SessionLocal() as db:
            rows = [
                SertifikatEksternal(
                    nomor_sertifikat="EXT-PARITY-PERM",
                    nama_peserta="Peserta Permanen",
                    instansi="PT Mitra A",
                    judul_pelatihan="K3 Permanen",
                    tgl_terbit=today.replace(year=2024),
                    masa_berlaku_tahun=0,
                    tgl_expired=None,
                    status_masa_berlaku="ALWAYS_ACTIVE",
                    id_dokumen=900001,
                    file_pdf_path="/api/sertifikat-eksternal/1/download-pdf",
                ),
                SertifikatEksternal(
                    nomor_sertifikat="EXT-PARITY-AKTIF",
                    nama_peserta="Peserta Aktif",
                    instansi="PT Mitra B",
                    judul_pelatihan="Pelatihan Aktif",
                    tgl_terbit=today.replace(year=2025),
                    masa_berlaku_tahun=3,
                    tgl_expired=today + timedelta(days=120),
                    status_masa_berlaku="AKTIF",
                    id_dokumen=900002,
                    file_pdf_path="/api/sertifikat-eksternal/2/download-pdf",
                ),
                SertifikatEksternal(
                    nomor_sertifikat="EXT-PARITY-WARN",
                    nama_peserta="Peserta Warning",
                    instansi="PT Mitra B",
                    judul_pelatihan="Pelatihan Warning",
                    tgl_terbit=today.replace(year=2023),
                    masa_berlaku_tahun=3,
                    tgl_expired=today + timedelta(days=30),
                    status_masa_berlaku="AKTIF",  # sengaja stale di DB untuk uji perhitungan dinamis WIB
                    id_dokumen=None,
                    file_pdf_path=None,
                ),
                SertifikatEksternal(
                    nomor_sertifikat="EXT-PARITY-EXP",
                    nama_peserta="Peserta Expired",
                    instansi="PT Mitra C",
                    judul_pelatihan="Pelatihan Expired",
                    tgl_terbit=today.replace(year=2022),
                    masa_berlaku_tahun=1,
                    tgl_expired=today - timedelta(days=10),
                    status_masa_berlaku="AKTIF",  # sengaja stale di DB
                    id_dokumen=None,
                    file_pdf_path=None,
                ),
            ]
            db.add_all(rows)
            db.commit()

        r_all = client.get("/api/sertifikat-eksternal?q=EXT-PARITY-", headers=self.mgt)
        self.assertEqual(r_all.status_code, 200, r_all.text)
        body = r_all.json()

        by_no = {it["nomor_sertifikat"]: it for it in body["items"]}
        self.assertEqual(by_no["EXT-PARITY-PERM"]["status_masa_berlaku"], "ALWAYS_ACTIVE")
        self.assertIsNone(by_no["EXT-PARITY-PERM"]["sisa_hari"])
        self.assertEqual(by_no["EXT-PARITY-AKTIF"]["status_masa_berlaku"], "AKTIF")
        self.assertEqual(by_no["EXT-PARITY-AKTIF"]["sisa_hari"], 120)
        self.assertEqual(by_no["EXT-PARITY-WARN"]["status_masa_berlaku"], "WARNING")
        self.assertEqual(by_no["EXT-PARITY-WARN"]["sisa_hari"], 30)
        self.assertEqual(by_no["EXT-PARITY-EXP"]["status_masa_berlaku"], "EXPIRED")
        self.assertEqual(by_no["EXT-PARITY-EXP"]["sisa_hari"], -10)

        kpi = body["kpi"]
        self.assertGreaterEqual(kpi["total_sertifikat"], 4)
        self.assertGreaterEqual(kpi["total_aktif"], 2)
        self.assertGreaterEqual(kpi["total_warning"], 1)
        self.assertGreaterEqual(kpi["total_expired"], 1)
        self.assertGreaterEqual(kpi["total_no_pdf"], 2)
        self.assertIn("total_peserta", kpi)
        self.assertIn("total_instansi", kpi)

        tahun_opts = body["filter_options"]["tahun"]
        for yr in (2025, 2024, 2023, 2022):
            self.assertIn(yr, tahun_opts)

        r_warn = client.get("/api/sertifikat-eksternal?q=EXT-PARITY-&status=WARNING", headers=self.mgt)
        self.assertEqual(r_warn.status_code, 200)
        warn_items = r_warn.json()["items"]
        self.assertEqual([x["nomor_sertifikat"] for x in warn_items], ["EXT-PARITY-WARN"])

        r_yr = client.get("/api/sertifikat-eksternal?q=EXT-PARITY-&tahun=2023", headers=self.mgt)
        self.assertEqual(r_yr.status_code, 200)
        self.assertEqual([x["nomor_sertifikat"] for x in r_yr.json()["items"]], ["EXT-PARITY-WARN"])

    def test_02_lampiran_rbac_upload_dedup_pagination_subfolder_soft_delete(self):
        pdf_a = _make_pdf_bytes("Absensi K3 Umum Batch 1")
        pdf_b = _make_pdf_bytes("Berita Acara K3 Umum Batch 1")
        pdf_c = _make_pdf_bytes("Rundown Pelatihan Boiler")

        # 1. RBAC checks
        self.assertEqual(client.get("/api/lampiran").status_code, 401)
        self.assertEqual(client.get("/api/lampiran", headers=self.viewer).status_code, 403)
        self.assertEqual(
            client.post(
                "/api/lampiran/upload",
                headers=self.mgt,
                data={"subfolder_ftp": "2024/K3_UMUM"},
                files={"file": ("absensi.pdf", pdf_a, "application/pdf")},
            ).status_code,
            403,
        )

        # 2. Invalid PDF rejected
        r_bad = client.post(
            "/api/lampiran/upload",
            headers=self.staff,
            data={"subfolder_ftp": "2024/K3_UMUM"},
            files={"file": ("palsu.pdf", b"NOT_A_PDF_FILE", "application/pdf")},
        )
        self.assertEqual(r_bad.status_code, 400)

        # 3. Upload valid PDFs
        r_up1 = client.post(
            "/api/lampiran/upload",
            headers=self.staff,
            data={
                "subfolder_ftp": "2024/K3_UMUM",
                "kategori_lampiran": "Daftar Hadir",
                "tahun": "2024",
                "path_ftp_asli": "/FTP/2024/K3_UMUM/LAMPIRAN/Daftar_Hadir_Batch_1.pdf",
                "keterangan": "Absensi hari 1-3",
            },
            files={"file": ("Daftar_Hadir_Batch_1.pdf", pdf_a, "application/pdf")},
        )
        self.assertEqual(r_up1.status_code, 200, r_up1.text)
        item1 = r_up1.json()["data"]
        id1 = item1["id_lampiran"]
        self.assertEqual(item1["nama_file_asli"], "Daftar_Hadir_Batch_1.pdf")
        self.assertEqual(item1["jumlah_halaman"], 1)
        self.assertTrue(item1["has_pdf"])

        # 4. Deduplication: same sha256 or same nama_file_asli in same subfolder_ftp -> 409
        r_dup_sha = client.post(
            "/api/lampiran/upload",
            headers=self.staff,
            data={"subfolder_ftp": "2024/K3_UMUM", "tahun": "2024"},
            files={"file": ("Nama_Lain.pdf", pdf_a, "application/pdf")},
        )
        self.assertEqual(r_dup_sha.status_code, 409)

        r_dup_name = client.post(
            "/api/lampiran/upload",
            headers=self.staff,
            data={"subfolder_ftp": "2024/K3_UMUM", "tahun": "2024"},
            files={"file": ("Daftar_Hadir_Batch_1.pdf", pdf_b, "application/pdf")},
        )
        self.assertEqual(r_dup_name.status_code, 409)

        # Same file in different subfolder_ftp succeeds
        r_up2 = client.post(
            "/api/lampiran/upload",
            headers=self.staff,
            data={"subfolder_ftp": "2024/K3_UMUM", "kategori_lampiran": "Berita Acara", "tahun": "2024"},
            files={"file": ("Berita_Acara.pdf", pdf_b, "application/pdf")},
        )
        self.assertEqual(r_up2.status_code, 200, r_up2.text)

        r_up3 = client.post(
            "/api/lampiran/upload",
            headers=self.admin,
            data={"subfolder_ftp": "2025/BOILER", "kategori_lampiran": "Rundown", "tahun": "2025"},
            files={"file": ("Rundown_Boiler.pdf", pdf_c, "application/pdf")},
        )
        self.assertEqual(r_up3.status_code, 200, r_up3.text)

        # 5. Pagination & filtering (Manajemen read access allowed)
        r_p1 = client.get("/api/lampiran?page=1&limit=2", headers=self.mgt)
        self.assertEqual(r_p1.status_code, 200)
        p1 = r_p1.json()
        self.assertEqual(p1["total"], 3)
        self.assertEqual(len(p1["items"]), 2)
        self.assertEqual(p1["pages"], 2)
        self.assertEqual(p1["kpi"]["total_lampiran"], 3)
        self.assertEqual(p1["kpi"]["total_subfolder"], 2)

        r_search = client.get("/api/lampiran?q=Daftar_Hadir&tahun=2024", headers=self.mgt)
        self.assertEqual(r_search.status_code, 200)
        self.assertEqual(r_search.json()["total"], 1)

        # 6. by-subfolder single & batch
        r_sub_batch = client.get(
            "/api/lampiran/by-subfolder?subfolders=2024/K3_UMUM,2025/BOILER,TIDAK_ADA",
            headers=self.mgt,
        )
        self.assertEqual(r_sub_batch.status_code, 200)
        self.assertEqual(
            r_sub_batch.json()["counts"],
            {"2024/K3_UMUM": 2, "2025/BOILER": 1, "TIDAK_ADA": 0},
        )

        r_sub_one = client.get("/api/lampiran/by-subfolder?subfolder_ftp=2024/K3_UMUM", headers=self.mgt)
        self.assertEqual(r_sub_one.status_code, 200)
        self.assertEqual(r_sub_one.json()["total"], 2)

        # 7. Download PDF preserves original FTP filename
        r_pdf = client.get(f"/api/lampiran/{id1}/pdf?download=1", headers=self.mgt)
        self.assertEqual(r_pdf.status_code, 200)
        self.assertTrue(r_pdf.content.startswith(b"%PDF-"))
        self.assertIn("Daftar_Hadir_Batch_1.pdf", r_pdf.headers.get("content-disposition", ""))

        # 8. Soft-delete & audit log
        self.assertEqual(client.delete(f"/api/lampiran/{id1}", headers=self.mgt).status_code, 403)
        r_del = client.delete(f"/api/lampiran/{id1}", headers=self.staff)
        self.assertEqual(r_del.status_code, 200)
        self.assertEqual(client.get(f"/api/lampiran/{id1}/pdf", headers=self.mgt).status_code, 404)

        r_after = client.get("/api/lampiran/by-subfolder?subfolder_ftp=2024/K3_UMUM", headers=self.mgt)
        self.assertEqual(r_after.json()["total"], 1)

        with SessionLocal() as db:
            row_deleted = db.query(LampiranKegiatan).filter_by(id_lampiran=id1).first()
            self.assertIsNotNone(row_deleted)
            self.assertIsNotNone(row_deleted.deleted_at)
            doc_row = db.query(Dokumen).filter_by(id_dokumen=row_deleted.id_dokumen).first()
            self.assertIsNotNone(doc_row)
            self.assertEqual(doc_row.kategori, "lampiran_kegiatan")
            aud_actions = {
                a.aksi
                for a in db.query(AuditLog)
                .filter(AuditLog.entitas == "lampiran_kegiatan", AuditLog.entitas_id == str(id1))
                .all()
            }
            self.assertIn("UNGGAH_LAMPIRAN_KEGIATAN", aud_actions)
            self.assertIn("HAPUS_LAMPIRAN_KEGIATAN", aud_actions)

    def test_03_backup_restore_registration_and_schema_sql(self):
        self.assertIn("lampiran_kegiatan", MONITORING_BACKUP_TABLES)
        self.assertIn("lampiran_kegiatan", MONITORING_RESTORE_ORDER)
        self.assertGreater(
            MONITORING_RESTORE_ORDER.index("lampiran_kegiatan"),
            MONITORING_RESTORE_ORDER.index("dokumen"),
        )
        schema_sql = (Path(ROOT_DIR) / "database_schema.sql").read_text(encoding="utf-8")
        self.assertIn("CREATE TABLE IF NOT EXISTS public.lampiran_kegiatan", schema_sql)
        self.assertIn("ix_lampiran_subfolder_deleted", schema_sql)

    def test_04_cli_bulk_ingest_lampiran_dry_run_commit_and_idempotent(self):
        with tempfile.TemporaryDirectory(prefix="tdc_lamp_cli_") as td:
            td_path = Path(td)
            pdf1 = td_path / "Lampiran_Absensi_CLI.pdf"
            pdf2 = td_path / "Lampiran_Materi_CLI.pdf"
            pdf1.write_bytes(_make_pdf_bytes("CLI Absensi"))
            pdf2.write_bytes(_make_pdf_bytes("CLI Materi"))

            manifest_json = td_path / "manifest.json"
            manifest_json.write_text(
                json.dumps([
                    {
                        "file_path": str(pdf1),
                        "nama_file_asli": "Lampiran_Absensi_CLI.pdf",
                        "subfolder_ftp": "2024/CLI_BATCH",
                        "kategori_lampiran": "Daftar Hadir",
                        "tahun": 2024,
                        "keterangan": "Impor CLI JSON",
                    },
                    {
                        "file_path": str(pdf2),
                        "nama_file_asli": "Lampiran_Materi_CLI.pdf",
                        "subfolder_ftp": "2024/CLI_BATCH",
                        "kategori_lampiran": "Materi",
                        "tahun": 2024,
                    },
                ]),
                encoding="utf-8",
            )
            cp_file = td_path / "checkpoint.jsonl"
            ov_file = td_path / "oversize.csv"

            # Dry run does not write to DB
            dry_res = run_bulk_ingest_lampiran(
                str(manifest_json),
                dry_run=True,
                checkpoint_jsonl=str(cp_file),
                oversize_csv=str(ov_file),
                actor_nid="8810001A",
            )
            self.assertEqual(dry_res["dry_run_ready"], 2)
            self.assertEqual(dry_res["ok"], 0)

            with SessionLocal() as db:
                self.assertEqual(
                    db.query(LampiranKegiatan).filter_by(subfolder_ftp="2024/CLI_BATCH").count(),
                    0,
                )

            # Commit creates 2 rows + documents
            commit_res = run_bulk_ingest_lampiran(
                str(manifest_json),
                dry_run=False,
                checkpoint_jsonl=str(cp_file),
                oversize_csv=str(ov_file),
                workers=1,
                actor_nid="8810001A",
            )
            self.assertEqual(commit_res["ok"], 2)
            self.assertEqual(commit_res["failed"], 0)

            # Re-run is idempotent
            rerun_res = run_bulk_ingest_lampiran(
                str(manifest_json),
                dry_run=False,
                checkpoint_jsonl=str(cp_file),
                oversize_csv=str(ov_file),
                workers=1,
                actor_nid="8810001A",
            )
            self.assertEqual(rerun_res["ok"], 0)
            self.assertEqual(rerun_res["skipped_resume"], 2)

            # Re-run with fresh checkpoint still deduplicates via DB
            cp_fresh = td_path / "checkpoint_fresh.jsonl"
            dedup_res = run_bulk_ingest_lampiran(
                str(manifest_json),
                dry_run=False,
                checkpoint_jsonl=str(cp_fresh),
                oversize_csv=str(ov_file),
                workers=1,
                actor_nid="8810001A",
            )
            self.assertEqual(dedup_res["ok"], 0)
            self.assertEqual(dedup_res["skipped_exists"], 2)

            # Also verify XLSX manifest loader
            xlsx_path = td_path / "manifest.xlsx"
            wb = Workbook()
            ws = wb.active
            ws.append(["file_path", "nama_file_asli", "subfolder_ftp", "kategori_lampiran", "tahun"])
            ws.append(["Lampiran_Absensi_CLI.pdf", "Lampiran_Absensi_CLI.pdf", "2024/CLI_BATCH", "Daftar Hadir", 2024])
            wb.save(xlsx_path)
            loaded = load_manifest(str(xlsx_path))
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0]["subfolder_ftp"], "2024/CLI_BATCH")


if __name__ == "__main__":
    unittest.main(verbosity=2)
