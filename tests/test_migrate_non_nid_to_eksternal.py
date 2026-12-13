# ============================================================================
# KATEGORI        : TESTING - MIGRASI DATA TANPA NID KE SERTIFIKAT EKSTERNAL
# FUNGSI          : Menguji migrasi idempoten & 100% reversibel pegawai NON-NID-*
#                   (sertifikasi normal/permanen/kosong/duplikat, pelatihan,
#                   riwayat_sertifikasi) ke sertifikat_eksternal, pointer PDF
#                   tanpa duplikasi, filter source_origin, isolasi GET /api/riwayat,
#                   idempotensi re-run, serta rollback & re-commit penuh.
# CARI            : [CARI: test_migrate_non_nid_to_eksternal, MIGRASI_NON_NID_KE_EKSTERNAL]
# TITIK UBAH UTAMA: TestMigrateNonNidToEksternal
# ============================================================================

import json
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta

import pymupdf

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

from fastapi.testclient import TestClient  # noqa: E402

from config.database import SessionLocal, init_database  # noqa: E402
from config.timeutil import today_wib  # noqa: E402
from main import app  # noqa: E402
from models import (  # noqa: E402
    AuditLog,
    Dokumen,
    KodeJabatan,
    MasterJenisSertifikasi,
    Pegawai,
    Pelatihan,
    RiwayatSertifikasi,
    Sertifikasi,
    SertifikatEksternal,
)
from scripts.migrate_non_nid_to_eksternal import rollback_migration, run_migration  # noqa: E402
from services.dokumen_service import create_dokumen  # noqa: E402
from services.nid_utils import make_synthetic_email, make_synthetic_nid  # noqa: E402

client = TestClient(app)


def _login(nid: str, pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _make_pdf_bytes(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    raw = doc.tobytes()
    doc.close()
    return raw


class TestMigrateNonNidToEksternal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_database()
        cls.tag = os.urandom(3).hex().upper()
        cls.admin_headers = _login("8810001A")

    def test_01_full_migration_filters_pdf_idempotency_and_rollback_roundtrip(self):
        today = today_wib()
        pdf_sert_bytes = _make_pdf_bytes(f"SERT-NON-NID-{self.tag}")
        pdf_pel_bytes = _make_pdf_bytes(f"PEL-NON-NID-{self.tag}")
        pdf_riw_bytes = _make_pdf_bytes(f"RIW-NON-NID-{self.tag}")

        with SessionLocal() as db:
            jab = db.query(KodeJabatan).first()
            if jab is None:
                jab = KodeJabatan(kode_jabatan=f"JAB-{self.tag}", nama_jabatan="Operator")
                db.add(jab)
                db.flush()

            jenis_exp = MasterJenisSertifikasi(
                kode_sertifikasi=f"MIG-EXP-{self.tag}",
                nama_sertifikasi="Ahli K3 Listrik",
                masa_berlaku_tahun=3,
                lembaga_penerbit="Kemnaker RI",
            )
            jenis_perm = MasterJenisSertifikasi(
                kode_sertifikasi=f"MIG-PRM-{self.tag}",
                nama_sertifikasi="Sertifikat Kompetensi Tetap",
                masa_berlaku_tahun=0,
                lembaga_penerbit="BNSP RI",
            )
            db.add_all([jenis_exp, jenis_perm])
            db.flush()

            # Existing Studio certificate to test duplicate number collision
            dup_num = f"DUP-NUM-{self.tag}"
            studio_cert = SertifikatEksternal(
                nomor_sertifikat=dup_num,
                nama_peserta=f"Peserta Studio {self.tag}",
                instansi="PT Mitra Studio",
                judul_pelatihan="Workshop Studio Asli",
                tgl_terbit=today,
                masa_berlaku_tahun=0,
                tgl_expired=None,
                status_masa_berlaku="ALWAYS_ACTIVE",
                qr_token=f"QR-STUDIO-{self.tag}",
                source_origin=None,
            )
            db.add(studio_cert)
            db.flush()

            # 1) Pegawai NON-NID-*
            nama_non_nid = f"Budi Tanpa NID {self.tag}"
            nid_synth = make_synthetic_nid(nama_non_nid)
            email_synth = make_synthetic_email(nid_synth)
            peg_non_nid = Pegawai(
                nid=nid_synth,
                nama_lengkap=nama_non_nid,
                id_jabatan=jab.id_jabatan,
                email_korporat=email_synth,
                unit_kerja="UPDK Mahakam",
            )
            # 2) Pegawai resmi ber-NID (MUST NOT be touched)
            peg_official = Pegawai(
                nid=f"99{self.tag}88",
                nama_lengkap=f"Andi Resmi {self.tag}",
                id_jabatan=jab.id_jabatan,
                email_korporat=f"andi.resmi.{self.tag.lower()}@plnnusantarapower.co.id",
                unit_kerja="Kantor Pusat",
            )
            db.add_all([peg_non_nid, peg_official])
            db.flush()

            # Docs for NON-NID records
            doc_sert, _ = create_dokumen(
                db, "sertifikasi", 90001, peg_non_nid.id_pegawai, f"sert_{self.tag}.pdf", pdf_sert_bytes
            )
            doc_pel, _ = create_dokumen(
                db, "pelatihan", 90002, peg_non_nid.id_pegawai, f"pel_{self.tag}.pdf", pdf_pel_bytes
            )
            doc_riw, _ = create_dokumen(
                db, "riwayat", 90003, peg_non_nid.id_pegawai, f"riw_{self.tag}.pdf", pdf_riw_bytes
            )

            # Sertifikasi 1: Normal 3 tahun + PDF + duplicate number
            sert_normal = Sertifikasi(
                id_pegawai=peg_non_nid.id_pegawai,
                id_jenis_sertifikasi=jenis_exp.id_jenis_sertifikasi,
                nomor_sertifikat=dup_num,
                judul_sertifikasi=f"Sertifikasi Normal {self.tag}",
                tahun_sertifikasi=today.year,
                tgl_terbit=today - timedelta(days=30),
                tgl_expired=today + timedelta(days=1065),
                status_masa_berlaku="AKTIF",
                id_dokumen=doc_sert.id_dokumen,
                file_pdf_path="/api/sertifikasi/90001/download-pdf",
                resource_code="RC01",
                level_skp="Level 3",
                peran_skp="Teknisi",
                institute_code="D001",
                subfolder_ftp="2026/K3_LISTRIK",
            )
            # Sertifikasi 2: Permanen 9999 + nomor kosong "-"
            sert_perm = Sertifikasi(
                id_pegawai=peg_non_nid.id_pegawai,
                id_jenis_sertifikasi=jenis_perm.id_jenis_sertifikasi,
                nomor_sertifikat="-",
                judul_sertifikasi=f"Sertifikasi Permanen {self.tag}",
                tahun_sertifikasi=2024,
                tgl_terbit=date(2024, 5, 1),
                tgl_expired=date(9999, 12, 31),
                status_masa_berlaku="AKTIF",
            )
            # Sertifikasi 3: Official employee (MUST stay untouched)
            sert_official = Sertifikasi(
                id_pegawai=peg_official.id_pegawai,
                id_jenis_sertifikasi=jenis_exp.id_jenis_sertifikasi,
                nomor_sertifikat=f"OFFICIAL-SERT-{self.tag}",
                judul_sertifikasi=f"Sertifikasi Resmi {self.tag}",
                tahun_sertifikasi=2025,
                tgl_terbit=date(2025, 2, 1),
                tgl_expired=today + timedelta(days=400),
                status_masa_berlaku="AKTIF",
            )
            db.add_all([sert_normal, sert_perm, sert_official])
            db.flush()

            # Riwayat for NON-NID and Official
            riw_non_nid = RiwayatSertifikasi(
                id_sertifikasi_asal=sert_normal.id_sertifikasi,
                id_pegawai=peg_non_nid.id_pegawai,
                id_jenis_sertifikasi=jenis_exp.id_jenis_sertifikasi,
                nomor_sertifikat_lama=f"RIW-OLD-{self.tag}",
                judul_sertifikasi_lama=f"Riwayat Lama NON-NID {self.tag}",
                tahun_sertifikasi_lama=2021,
                tgl_terbit_lama=date(2021, 3, 10),
                tgl_expired_lama=date(2024, 3, 10),
                id_dokumen=doc_riw.id_dokumen,
                file_pdf_lama_path="/api/riwayat/90003/download-pdf",
            )
            riw_official = RiwayatSertifikasi(
                id_sertifikasi_asal=sert_official.id_sertifikasi,
                id_pegawai=peg_official.id_pegawai,
                id_jenis_sertifikasi=jenis_exp.id_jenis_sertifikasi,
                nomor_sertifikat_lama=f"RIW-OFF-{self.tag}",
                judul_sertifikasi_lama=f"Riwayat Lama Resmi {self.tag}",
                tahun_sertifikasi_lama=2020,
                tgl_terbit_lama=date(2020, 1, 15),
                tgl_expired_lama=date(2023, 1, 15),
            )
            db.add_all([riw_non_nid, riw_official])

            # Pelatihan NON-NID & Official
            pel_non_nid = Pelatihan(
                id_pegawai=peg_non_nid.id_pegawai,
                judul_pelatihan=f"Pelatihan Non NID {self.tag}",
                penyelenggara="UDIKLAT Surabaya",
                tahun_pelaksanaan=2025,
                tgl_mulai=date(2025, 6, 10),
                tgl_selesai=date(2025, 6, 12),
                id_dokumen=doc_pel.id_dokumen,
                file_sertifikat_path="/api/pelatihan/90002/download-pdf",
                nomor_sertifikat="",
                is_non_expired=1,
            )
            pel_official = Pelatihan(
                id_pegawai=peg_official.id_pegawai,
                judul_pelatihan=f"Pelatihan Resmi {self.tag}",
                penyelenggara="PLN Pusharlis",
                tahun_pelaksanaan=2025,
                is_non_expired=1,
            )
            db.add_all([pel_non_nid, pel_official])
            db.commit()

            id_peg_non_nid = int(peg_non_nid.id_pegawai)
            id_peg_official = int(peg_official.id_pegawai)
            id_sert_normal = int(sert_normal.id_sertifikasi)
            id_sert_perm = int(sert_perm.id_sertifikasi)
            id_pel_non_nid = int(pel_non_nid.id_pelatihan)
            id_riw_non_nid = int(riw_non_nid.id_riwayat)
            id_doc_sert = int(doc_sert.id_dokumen)
            id_studio = int(studio_cert.id_sertifikat_eksternal)
            total_docs_before = db.query(Dokumen).count()

        batch_id = f"test_batch_{self.tag}"
        with tempfile.TemporaryDirectory() as tmpdir:
            report_path = os.path.join(tmpdir, "mig_report.json")

            # A. Dry-run must not mutate DB
            with SessionLocal() as db:
                dry = run_migration(db, commit=False, actor_nid="8810001A", batch_id=batch_id)
                self.assertEqual(dry["mode"], "dry_run")
                self.assertEqual(dry["error_count"], 0)
                self.assertGreaterEqual(dry["sertifikasi_candidates"], 2)
                self.assertGreaterEqual(dry["pelatihan_candidates"], 1)
                self.assertGreaterEqual(dry["riwayat_candidates"], 1)
                self.assertEqual(dry["migrated_count"], 0)

            # B. Commit migration
            with SessionLocal() as db:
                res = run_migration(
                    db,
                    commit=True,
                    actor_nid="8810001A",
                    batch_id=batch_id,
                    report_out=report_path,
                )
                self.assertEqual(res["mode"], "commit")
                self.assertEqual(res["error_count"], 0)
                self.assertGreaterEqual(res["migrated_count"], 4)
                self.assertTrue(os.path.isfile(report_path))
                with open(report_path, encoding="utf-8") as fh:
                    report_data = json.load(fh)
                self.assertEqual(report_data["batch_id"], batch_id)

                # Document rows MUST NOT be duplicated
                self.assertEqual(db.query(Dokumen).count(), total_docs_before)

                # Internal NON-NID rows soft-deleted; Official untouched
                p_nn = db.query(Pegawai).filter_by(id_pegawai=id_peg_non_nid).one()
                p_of = db.query(Pegawai).filter_by(id_pegawai=id_peg_official).one()
                self.assertIsNotNone(p_nn.deleted_at)
                self.assertIsNone(p_of.deleted_at)

                s1 = db.query(Sertifikasi).filter_by(id_sertifikasi=id_sert_normal).one()
                s2 = db.query(Sertifikasi).filter_by(id_sertifikasi=id_sert_perm).one()
                pel1 = db.query(Pelatihan).filter_by(id_pelatihan=id_pel_non_nid).one()
                self.assertIsNotNone(s1.deleted_at)
                self.assertIsNotNone(s2.deleted_at)
                self.assertIsNotNone(pel1.deleted_at)

                # Verify AuditLog recorded
                audit = (
                    db.query(AuditLog)
                    .filter(
                        AuditLog.aksi == "MIGRASI_NON_NID_KE_EKSTERNAL",
                        AuditLog.entitas_id == batch_id,
                    )
                    .first()
                )
                self.assertIsNotNone(audit)

                # Check migrated SertifikatEksternal rows
                ext_s1 = (
                    db.query(SertifikatEksternal)
                    .filter(
                        SertifikatEksternal.source_origin == "MIGRATED_NON_NID_SERTIFIKASI",
                        SertifikatEksternal.judul_pelatihan == f"Sertifikasi Normal {self.tag}",
                    )
                    .one()
                )
                self.assertIsNone(ext_s1.nid)
                self.assertIsNone(ext_s1.email)  # placeholder .invalid stripped
                self.assertIsNone(ext_s1.qr_token)
                self.assertEqual(ext_s1.penyelenggara, "Kemnaker RI")
                self.assertEqual(ext_s1.id_dokumen, id_doc_sert)
                self.assertEqual(ext_s1.masa_berlaku_tahun, 3)
                self.assertNotEqual(ext_s1.nomor_sertifikat, dup_num)  # collision disambiguated
                self.assertIn(f"[S{id_sert_normal}]", ext_s1.nomor_sertifikat)
                meta1 = json.loads(ext_s1.source_meta_json)
                self.assertEqual(meta1["nomor_sertifikat_asli"], dup_num)
                self.assertEqual(meta1["nid_sintetis"], nid_synth)
                self.assertEqual(meta1["email_asli"], email_synth)
                self.assertEqual(meta1["subfolder_ftp"], "2026/K3_LISTRIK")

                ext_s2 = (
                    db.query(SertifikatEksternal)
                    .filter(
                        SertifikatEksternal.source_origin == "MIGRATED_NON_NID_SERTIFIKASI",
                        SertifikatEksternal.judul_pelatihan == f"Sertifikasi Permanen {self.tag}",
                    )
                    .one()
                )
                self.assertEqual(ext_s2.nomor_sertifikat, f"EXT-S{id_sert_perm}")
                self.assertEqual(ext_s2.masa_berlaku_tahun, 0)
                self.assertIsNone(ext_s2.tgl_expired)
                self.assertEqual(ext_s2.status_masa_berlaku, "ALWAYS_ACTIVE")

                ext_pel = (
                    db.query(SertifikatEksternal)
                    .filter(
                        SertifikatEksternal.source_origin == "MIGRATED_NON_NID_PELATIHAN",
                        SertifikatEksternal.judul_pelatihan == f"Pelatihan Non NID {self.tag}",
                    )
                    .one()
                )
                self.assertEqual(ext_pel.nomor_sertifikat, f"EXT-P{id_pel_non_nid}")
                self.assertEqual(ext_pel.masa_berlaku_tahun, 0)
                self.assertEqual(ext_pel.status_masa_berlaku, "ALWAYS_ACTIVE")
                self.assertEqual(ext_pel.penyelenggara, "UDIKLAT Surabaya")

                ext_riw = (
                    db.query(SertifikatEksternal)
                    .filter(
                        SertifikatEksternal.source_origin == "MIGRATED_NON_NID_RIWAYAT",
                        SertifikatEksternal.judul_pelatihan == f"Riwayat Lama NON-NID {self.tag}",
                    )
                    .one()
                )
                self.assertEqual(ext_riw.nomor_sertifikat, f"RIW-OLD-{self.tag}")
                meta_riw = json.loads(ext_riw.source_meta_json)
                self.assertEqual(meta_riw["source_id"], id_riw_non_nid)
                self.assertEqual(meta_riw["id_sertifikasi_asal"], id_sert_normal)

                id_ext_s1 = int(ext_s1.id_sertifikat_eksternal)

        # C. API checks: download PDF + source_origin filters + GET /api/riwayat isolation
        r_pdf = client.get(f"/api/sertifikat-eksternal/{id_ext_s1}/download-pdf", headers=self.admin_headers)
        self.assertEqual(r_pdf.status_code, 200, r_pdf.text)
        self.assertEqual(r_pdf.content, pdf_sert_bytes)

        r_studio = client.get(
            f"/api/sertifikat-eksternal?source_origin=STUDIO_EKSTERNAL&q={self.tag}",
            headers=self.admin_headers,
        )
        self.assertEqual(r_studio.status_code, 200)
        studio_ids = {it["id_sertifikat_eksternal"] for it in r_studio.json()["items"]}
        self.assertIn(id_studio, studio_ids)
        self.assertNotIn(id_ext_s1, studio_ids)

        r_mig_all = client.get(
            f"/api/sertifikat-eksternal?source_origin=MIGRATED_NON_NID&q={self.tag}",
            headers=self.admin_headers,
        )
        self.assertEqual(r_mig_all.status_code, 200)
        self.assertEqual(r_mig_all.json()["total"], 4)

        r_mig_pel = client.get(
            f"/api/sertifikat-eksternal?source_origin=MIGRATED_NON_NID_PELATIHAN&q={self.tag}",
            headers=self.admin_headers,
        )
        self.assertEqual(r_mig_pel.status_code, 200)
        self.assertEqual(r_mig_pel.json()["total"], 1)

        r_riw = client.get(f"/api/riwayat?q={self.tag}", headers=self.admin_headers)
        self.assertEqual(r_riw.status_code, 200, r_riw.text)
        riw_titles = [it["judul_sertifikasi_lama"] for it in r_riw.json()["data"]]
        self.assertNotIn(f"Riwayat Lama NON-NID {self.tag}", riw_titles)
        self.assertIn(f"Riwayat Lama Resmi {self.tag}", riw_titles)

        # D. Idempotency re-run: 0 candidates remaining
        with SessionLocal() as db:
            rerun = run_migration(db, commit=True, actor_nid="8810001A", batch_id=f"{batch_id}_rerun")
            self.assertEqual(rerun["pegawai_non_nid_candidates"], 0)
            self.assertEqual(rerun["total_eksternal_candidates"], 0)
            self.assertEqual(rerun["migrated_count"], 0)

        # E. Full rollback round-trip
        with SessionLocal() as db:
            rb = rollback_migration(db, batch_id=batch_id, actor_nid="8810001A")
            self.assertGreaterEqual(rb["soft_deleted_eksternal_count"], 4)
            self.assertGreaterEqual(rb["restored_pegawai_count"], 1)
            self.assertGreaterEqual(rb["restored_sertifikasi_count"], 2)
            self.assertGreaterEqual(rb["restored_pelatihan_count"], 1)

            self.assertIsNone(db.query(Pegawai).filter_by(id_pegawai=id_peg_non_nid).one().deleted_at)
            self.assertIsNone(db.query(Sertifikasi).filter_by(id_sertifikasi=id_sert_normal).one().deleted_at)
            self.assertIsNone(db.query(Pelatihan).filter_by(id_pelatihan=id_pel_non_nid).one().deleted_at)
            self.assertIsNotNone(db.query(SertifikatEksternal).filter_by(id_sertifikat_eksternal=id_ext_s1).one().deleted_at)

            rb_audit = (
                db.query(AuditLog)
                .filter(
                    AuditLog.aksi == "ROLLBACK_MIGRASI_NON_NID",
                    AuditLog.entitas_id == batch_id,
                )
                .first()
            )
            self.assertIsNotNone(rb_audit)

        # Soft-deleted eksternal must return 404 on download & be absent from list
        r_dl_404 = client.get(f"/api/sertifikat-eksternal/{id_ext_s1}/download-pdf", headers=self.admin_headers)
        self.assertEqual(r_dl_404.status_code, 404)
        r_after_rb = client.get(
            f"/api/sertifikat-eksternal?source_origin=MIGRATED_NON_NID&q={self.tag}",
            headers=self.admin_headers,
        )
        self.assertEqual(r_after_rb.status_code, 200)
        self.assertEqual(r_after_rb.json()["total"], 0)

        # Restored NON-NID riwayat appears again in GET /api/riwayat
        r_riw_restored = client.get(f"/api/riwayat?q={self.tag}", headers=self.admin_headers)
        self.assertEqual(r_riw_restored.status_code, 200)
        riw_titles_restored = [it["judul_sertifikasi_lama"] for it in r_riw_restored.json()["data"]]
        self.assertIn(f"Riwayat Lama NON-NID {self.tag}", riw_titles_restored)

        # F. Re-commit after rollback must succeed without UNIQUE constraint collision
        with SessionLocal() as db:
            recommit = run_migration(db, commit=True, actor_nid="8810001A", batch_id=f"{batch_id}_recommit")
            self.assertEqual(recommit["error_count"], 0)
            self.assertGreaterEqual(recommit["migrated_count"], 4)


if __name__ == "__main__":
    unittest.main(verbosity=2)
