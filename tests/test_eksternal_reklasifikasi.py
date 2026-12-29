# ============================================================================
# KATEGORI        : TESTING - REKLASIFIKASI EKSTERNAL <-> INTERNAL & BULK EDIT
# FUNGSI          : Menguji perlindungan PDF scan saat koreksi metadata, profil
#                   peserta eksternal + pencocokan Pegawai resmi, reklasifikasi
#                   satuan/massal Eksternal -> Internal (savepoint + transfer
#                   Dokumen tanpa orphan + buat Pegawai baru), bulk-update,
#                   demote Internal -> Eksternal, dan round-trip dua arah.
# CARI            : [CARI: test_eksternal_reklasifikasi, reclassify-to-internal, demote-from-internal, bulk-update]
# TITIK UBAH UTAMA: TestEksternalReklasifikasi
# ============================================================================

import hashlib
import json
import os
import sys
import unittest
from datetime import date, timedelta
from unittest.mock import patch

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
    Sertifikasi,
    SertifikatEksternal,
)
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


class TestEksternalReklasifikasi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_database()
        cls.tag = os.urandom(3).hex().upper()
        cls.admin = _login("8810001A")
        cls.staff = _login("9210002B")
        cls.mgt = _login("8510003C")
        cls.viewer = _login("9510004D")

        with SessionLocal() as db:
            jab = db.query(KodeJabatan).first()
            if jab is None:
                jab = KodeJabatan(
                    kode_jabatan=f"JAB-T2-{cls.tag}",
                    nama_jabatan="Engineer Operasi",
                    divisi_unit="Operasi",
                )
                db.add(jab)
                db.flush()
            cls.id_jabatan = int(jab.id_jabatan)

            mj = MasterJenisSertifikasi(
                kode_sertifikasi=f"T2-K3-{cls.tag}",
                nama_sertifikasi=f"Sertifikasi K3 Track2 {cls.tag}",
                masa_berlaku_tahun=3,
                lembaga_penerbit="Kemnaker RI",
            )
            db.add(mj)
            db.commit()
            cls.id_jenis = int(mj.id_jenis_sertifikasi)

    @classmethod
    def tearDownClass(cls):
        with SessionLocal() as db:
            db.query(SertifikatEksternal).filter(
                SertifikatEksternal.nomor_sertifikat.like(f"%{cls.tag}%")
            ).delete(synchronize_session=False)
            db.commit()

    def test_01_protect_original_scan_pdf_and_edit_penyelenggara(self):
        scan_pdf = _make_pdf_bytes(f"ORIGINAL-SCAN-MIGRATED-{self.tag}")
        scan_sha = hashlib.sha256(scan_pdf).hexdigest()

        with SessionLocal() as db:
            ext_mig = SertifikatEksternal(
                nomor_sertifikat=f"T2-MIG-{self.tag}-01",
                nama_peserta=f"Peserta Arsip {self.tag}",
                instansi="UPDK Mahakam",
                judul_pelatihan=f"Kompetensi Boiler {self.tag}",
                penyelenggara="LSP Lama",
                tgl_terbit=date(2025, 4, 1),
                masa_berlaku_tahun=3,
                tgl_expired=date(2028, 4, 1),
                status_masa_berlaku="AKTIF",
                source_origin="MIGRATED_NON_NID_SERTIFIKASI",
            )
            db.add(ext_mig)
            db.flush()
            doc_row, _ = create_dokumen(
                db, "sertifikat_eksternal", ext_mig.id_sertifikat_eksternal, None, f"scan_{self.tag}.pdf", scan_pdf, optimize=False
            )
            ext_mig.id_dokumen = doc_row.id_dokumen
            ext_mig.file_pdf_path = f"/api/sertifikat-eksternal/{ext_mig.id_sertifikat_eksternal}/download-pdf"
            db.commit()
            id_mig = int(ext_mig.id_sertifikat_eksternal)
            id_doc_mig = int(doc_row.id_dokumen)

        # 1. Edit metadata tanpa regenerate_pdf (default False untuk arsip non-Studio)
        r_meta = client.put(
            f"/api/sertifikat-eksternal/{id_mig}",
            json={
                "nomor_sertifikat": f"T2-MIG-{self.tag}-01",
                "nama_peserta": f"Peserta Arsip {self.tag}",
                "nid": "99887766",
                "instansi": "UPDK Mahakam Baru",
                "judul_pelatihan": f"Kompetensi Boiler {self.tag}",
                "penyelenggara": "BNSP / Kemnaker RI",
                "tgl_terbit": "2025-04-01",
                "masa_berlaku_tahun": 3,
            },
            headers=self.staff,
        )
        self.assertEqual(r_meta.status_code, 200, r_meta.text)
        data = r_meta.json()["data"]
        self.assertEqual(data["penyelenggara"], "BNSP / Kemnaker RI")
        self.assertEqual(data["nid"], "99887766")
        self.assertEqual(data["id_dokumen"], id_doc_mig)

        # Scan PDF asli HARUS identik byte-for-byte
        r_dl = client.get(f"/api/sertifikat-eksternal/{id_mig}/download-pdf", headers=self.mgt)
        self.assertEqual(r_dl.status_code, 200)
        self.assertEqual(hashlib.sha256(r_dl.content).hexdigest(), scan_sha)

        # Tolak NON-NID-*
        r_bad_nid = client.put(
            f"/api/sertifikat-eksternal/{id_mig}",
            json={
                "nomor_sertifikat": f"T2-MIG-{self.tag}-01",
                "nama_peserta": f"Peserta Arsip {self.tag}",
                "nid": "NON-NID-123456ABCDEF",
                "judul_pelatihan": f"Kompetensi Boiler {self.tag}",
            },
            headers=self.staff,
        )
        self.assertEqual(r_bad_nid.status_code, 400)

        # 2. Paksa regenerate_pdf=True -> PDF Studio baru menggantikan dokumen
        r_regen = client.put(
            f"/api/sertifikat-eksternal/{id_mig}",
            json={
                "nomor_sertifikat": f"T2-MIG-{self.tag}-01",
                "nama_peserta": f"Peserta Arsip {self.tag}",
                "nid": "99887766",
                "instansi": "UPDK Mahakam Baru",
                "judul_pelatihan": f"Kompetensi Boiler {self.tag}",
                "penyelenggara": "BNSP / Kemnaker RI",
                "tgl_terbit": "2025-04-01",
                "masa_berlaku_tahun": 3,
                "regenerate_pdf": True,
            },
            headers=self.staff,
        )
        self.assertEqual(r_regen.status_code, 200, r_regen.text)
        r_dl2 = client.get(f"/api/sertifikat-eksternal/{id_mig}/download-pdf", headers=self.mgt)
        self.assertEqual(r_dl2.status_code, 200)
        self.assertNotEqual(hashlib.sha256(r_dl2.content).hexdigest(), scan_sha)

        # 3. Studio eksternal dengan regenerate_pdf=False tetap mempertahankan PDF lama
        r_gen = client.post(
            "/api/sertifikat-eksternal/generate",
            json={
                "nama_peserta": f"Peserta Studio {self.tag}",
                "instansi": "PT Mitra",
                "judul_pelatihan": f"Turbin Uap {self.tag}",
                "nomor_sertifikat": f"T2-STD-{self.tag}-01",
                "tgl_terbit": "2026-01-10",
            },
            headers=self.staff,
        )
        self.assertEqual(r_gen.status_code, 200, r_gen.text)
        id_std = r_gen.json()["data"]["id_sertifikat_eksternal"]
        orig_std_bytes = client.get(f"/api/sertifikat-eksternal/{id_std}/download-pdf", headers=self.mgt).content
        r_edit_no_regen = client.put(
            f"/api/sertifikat-eksternal/{id_std}",
            json={
                "nomor_sertifikat": f"T2-STD-{self.tag}-01",
                "nama_peserta": f"Peserta Studio {self.tag} Baru",
                "instansi": "PT Mitra Baru",
                "judul_pelatihan": f"Turbin Uap {self.tag}",
                "penyelenggara": "TDC PLN NPS",
                "regenerate_pdf": False,
            },
            headers=self.staff,
        )
        self.assertEqual(r_edit_no_regen.status_code, 200, r_edit_no_regen.text)
        after_std_bytes = client.get(f"/api/sertifikat-eksternal/{id_std}/download-pdf", headers=self.mgt).content
        self.assertEqual(after_std_bytes, orig_std_bytes)

    def test_02_person_profile_and_official_pegawai_matching(self):
        person_name = f"Rudianto Pratama {self.tag}"
        synth_nid = make_synthetic_nid(person_name)
        official_nid = f"77{self.tag}01"

        with SessionLocal() as db:
            # Pegawai NON-NID (TIDAK boleh muncul di matched_pegawai)
            peg_non = Pegawai(
                nid=synth_nid,
                nama_lengkap=person_name,
                id_jabatan=self.id_jabatan,
                email_korporat=make_synthetic_email(synth_nid),
                unit_kerja="UP Kaltim",
            )
            # Pegawai resmi ber-NID (WAJIB muncul di matched_pegawai)
            peg_off = Pegawai(
                nid=official_nid,
                nama_lengkap=person_name,
                id_jabatan=self.id_jabatan,
                email_korporat=f"rudianto.{self.tag.lower()}@plnnusantarapower.co.id",
                unit_kerja="UP Gresik",
            )
            db.add_all([peg_non, peg_off])
            db.flush()

            c1 = SertifikatEksternal(
                nomor_sertifikat=f"T2-PER-{self.tag}-01",
                nama_peserta=person_name,
                instansi="UP Kaltim",
                judul_pelatihan="Sertifikat A",
                tgl_terbit=date(2024, 5, 1),
                masa_berlaku_tahun=3,
                tgl_expired=date(2027, 5, 1),
                status_masa_berlaku="AKTIF",
                source_origin="MIGRATED_NON_NID_SERTIFIKASI",
            )
            c2 = SertifikatEksternal(
                nomor_sertifikat=f"T2-PER-{self.tag}-02",
                nama_peserta=person_name.upper(),
                instansi="UP Kaltim",
                judul_pelatihan="Pelatihan B",
                tgl_terbit=date(2025, 6, 1),
                masa_berlaku_tahun=0,
                status_masa_berlaku="ALWAYS_ACTIVE",
                source_origin="MIGRATED_NON_NID_PELATIHAN",
            )
            # Orang lain dengan nama sama tapi NID resmi berbeda -> tidak boleh ikut tercampur saat query by NID
            c_other = SertifikatEksternal(
                nomor_sertifikat=f"T2-PER-{self.tag}-03",
                nama_peserta=person_name,
                nid=f"99{self.tag}99",
                instansi="Unit Lain",
                judul_pelatihan="Sertifikat Orang Lain",
                tgl_terbit=date(2025, 1, 1),
                masa_berlaku_tahun=0,
                status_masa_berlaku="ALWAYS_ACTIVE",
            )
            db.add_all([c1, c2, c_other])
            db.commit()
            id_c1 = int(c1.id_sertifikat_eksternal)

        # RBAC check
        self.assertEqual(client.get(f"/api/sertifikat-eksternal/person?id_sertifikat={id_c1}").status_code, 401)
        self.assertEqual(
            client.get(f"/api/sertifikat-eksternal/person?id_sertifikat={id_c1}", headers=self.viewer).status_code,
            403,
        )

        # Manajemen boleh membaca profil peserta
        r_mgt = client.get(f"/api/sertifikat-eksternal/person?id_sertifikat={id_c1}", headers=self.mgt)
        self.assertEqual(r_mgt.status_code, 200, r_mgt.text)
        body = r_mgt.json()
        self.assertEqual(body["person"]["nama_peserta"], person_name)
        item_nos = {it["nomor_sertifikat"] for it in body["items"]}
        self.assertIn(f"T2-PER-{self.tag}-01", item_nos)
        self.assertIn(f"T2-PER-{self.tag}-02", item_nos)

        matched = body["matched_pegawai"]
        self.assertTrue(len(matched) >= 1)
        self.assertTrue(all(not p["nid"].startswith("NON-NID-") for p in matched))
        self.assertEqual(matched[0]["nid"], official_nid)

        # Query langsung pakai nama
        r_by_name = client.get(
            f"/api/sertifikat-eksternal/person?nama={person_name}",
            headers=self.staff,
        )
        self.assertEqual(r_by_name.status_code, 200)
        self.assertGreaterEqual(r_by_name.json()["total"], 2)

        # Query tidak ditemukan
        self.assertEqual(client.get("/api/sertifikat-eksternal/person?id_sertifikat=99999999", headers=self.mgt).status_code, 404)
        self.assertEqual(client.get("/api/sertifikat-eksternal/person", headers=self.mgt).status_code, 400)

    def test_03_reclassify_to_internal_single_bulk_create_pegawai_and_savepoint(self):
        today = today_wib()
        pdf_sert = _make_pdf_bytes(f"SCAN-RECLASS-SERT-{self.tag}")
        pdf_pel = _make_pdf_bytes(f"SCAN-RECLASS-PEL-{self.tag}")

        person_batch = f"Siti Reklasifikasi {self.tag}"
        nid_existing = f"66{self.tag}01"
        nid_new_auto = f"66{self.tag}02"
        qr_tok = f"QR-T2-RECLASS-{self.tag}"

        with SessionLocal() as db:
            peg_existing = Pegawai(
                nid=nid_existing,
                nama_lengkap=person_batch,
                id_jabatan=self.id_jabatan,
                email_korporat=f"siti.reclass.{self.tag.lower()}@plnnusantarapower.co.id",
                unit_kerja="UP Paiton",
            )
            db.add(peg_existing)
            db.flush()

            ext_sert = SertifikatEksternal(
                nomor_sertifikat=f"T2-REC-S-{self.tag}",
                nama_peserta=person_batch,
                instansi="UP Paiton",
                judul_pelatihan=f"Ahli K3 Listrik {self.tag}",
                penyelenggara="Kemnaker RI",
                tgl_terbit=today - timedelta(days=30),
                masa_berlaku_tahun=3,
                tgl_expired=today + timedelta(days=1065),
                status_masa_berlaku="AKTIF",
                source_origin="MIGRATED_NON_NID_SERTIFIKASI",
                source_meta_json=json.dumps({
                    "source_table": "sertifikasi",
                    "source_id": 8801,
                    "nid_sintetis": "NON-NID-TEST01",
                    "resource_code": "R001",
                    "subfolder_ftp": "2026/K3",
                }),
            )
            ext_pel = SertifikatEksternal(
                nomor_sertifikat=f"T2-REC-P-{self.tag}",
                nama_peserta=person_batch,
                instansi="UP Paiton",
                judul_pelatihan=f"Pelatihan Simulator {self.tag}",
                penyelenggara="TDC PLN NPS",
                tgl_pelaksanaan="2026-05-10 s.d. 2026-05-12",
                tgl_terbit=date(2026, 5, 12),
                masa_berlaku_tahun=0,
                status_masa_berlaku="ALWAYS_ACTIVE",
                qr_token=qr_tok,
                source_origin="STUDIO_EKSTERNAL",
            )
            ext_create_peg = SertifikatEksternal(
                nomor_sertifikat=f"T2-REC-NEW-{self.tag}",
                nama_peserta=f"Pegawai Baru {self.tag}",
                instansi="UPDK Keramasan",
                email=f"peg.baru.{self.tag.lower()}@plnnusantarapower.co.id",
                judul_pelatihan=f"Pelatihan Baru {self.tag}",
                penyelenggara="TDC PLN NPS",
                tgl_terbit=date(2026, 6, 1),
                masa_berlaku_tahun=0,
                status_masa_berlaku="ALWAYS_ACTIVE",
            )
            db.add_all([ext_sert, ext_pel, ext_create_peg])
            db.flush()

            doc_s, _ = create_dokumen(
                db, "sertifikat_eksternal", ext_sert.id_sertifikat_eksternal, None, "sert.pdf", pdf_sert, optimize=False
            )
            doc_p, _ = create_dokumen(
                db, "sertifikat_eksternal", ext_pel.id_sertifikat_eksternal, None, "pel.pdf", pdf_pel, optimize=False
            )
            ext_sert.id_dokumen = doc_s.id_dokumen
            ext_pel.id_dokumen = doc_p.id_dokumen
            db.commit()

            id_ext_sert = int(ext_sert.id_sertifikat_eksternal)
            id_ext_pel = int(ext_pel.id_sertifikat_eksternal)
            id_ext_new = int(ext_create_peg.id_sertifikat_eksternal)
            id_doc_s = int(doc_s.id_dokumen)
            id_doc_p = int(doc_p.id_dokumen)
            id_peg_existing = int(peg_existing.id_pegawai)
            doc_count_before = db.query(Dokumen).count()

        # RBAC: Manajemen & Viewer dilarang mutasi
        self.assertEqual(
            client.post(
                "/api/sertifikat-eksternal/reclassify-to-internal",
                json={"ids": [id_ext_sert], "nid": nid_existing},
                headers=self.mgt,
            ).status_code,
            403,
        )
        # Tolak NON-NID-*
        self.assertEqual(
            client.post(
                "/api/sertifikat-eksternal/reclassify-to-internal",
                json={"ids": [id_ext_sert], "nid": "NON-NID-AABBCC112233"},
                headers=self.staff,
            ).status_code,
            400,
        )

        # Reklasifikasi massal seluruh sertifikat milik person_batch (target_type="auto")
        r_rec = client.post(
            "/api/sertifikat-eksternal/reclassify-to-internal",
            json={
                "match_all_for_person": True,
                "source_id": id_ext_sert,
                "nid": nid_existing,
                "target_type": "auto",
                "id_jenis_sertifikasi": self.id_jenis,
            },
            headers=self.staff,
        )
        self.assertEqual(r_rec.status_code, 200, r_rec.text)
        res_rec = r_rec.json()
        self.assertEqual(res_rec["total_berhasil"], 2)
        self.assertEqual(res_rec["total_gagal"], 0)
        by_ext = {it["id_sertifikat_eksternal"]: it for it in res_rec["items"]}
        self.assertEqual(by_ext[id_ext_sert]["target_table"], "sertifikasi")
        self.assertEqual(by_ext[id_ext_pel]["target_table"], "pelatihan")

        new_sert_id = by_ext[id_ext_sert]["target_id"]
        new_pel_id = by_ext[id_ext_pel]["target_id"]

        with SessionLocal() as db:
            # Dokumen TIDAK boleh terduplikasi dan tidak boleh orphan
            self.assertEqual(db.query(Dokumen).count(), doc_count_before)
            d_s = db.query(Dokumen).filter_by(id_dokumen=id_doc_s).one()
            self.assertEqual(d_s.kategori, "sertifikasi")
            self.assertEqual(d_s.ref_id, new_sert_id)
            self.assertEqual(d_s.id_pegawai, id_peg_existing)

            d_p = db.query(Dokumen).filter_by(id_dokumen=id_doc_p).one()
            self.assertEqual(d_p.kategori, "pelatihan")
            self.assertEqual(d_p.ref_id, new_pel_id)
            self.assertEqual(d_p.id_pegawai, id_peg_existing)

            # Baris eksternal ter-soft-delete + jejak promosi di source_meta_json
            old_s = db.query(SertifikatEksternal).filter_by(id_sertifikat_eksternal=id_ext_sert).one()
            self.assertIsNotNone(old_s.deleted_at)
            self.assertIsNone(old_s.id_dokumen)
            meta_s = json.loads(old_s.source_meta_json)
            self.assertEqual(meta_s["promoted_to_table"], "sertifikasi")
            self.assertEqual(meta_s["promoted_to_id"], new_sert_id)
            self.assertEqual(meta_s["promoted_to_nid"], nid_existing)

            # Sertifikasi & Pelatihan aktif dengan metadata lengkap
            s_obj = db.query(Sertifikasi).filter_by(id_sertifikasi=new_sert_id).one()
            self.assertIsNone(s_obj.deleted_at)
            self.assertEqual(s_obj.resource_code, "R001")
            self.assertEqual(s_obj.subfolder_ftp, "2026/K3")

            p_obj = db.query(Pelatihan).filter_by(id_pelatihan=new_pel_id).one()
            self.assertIsNone(p_obj.deleted_at)
            self.assertEqual(p_obj.qr_token, qr_tok)
            self.assertEqual(p_obj.tgl_mulai, date(2026, 5, 10))
            self.assertEqual(p_obj.tgl_selesai, date(2026, 5, 12))

            aud = (
                db.query(AuditLog)
                .filter(
                    AuditLog.aksi == "REKLASIFIKASI_EKSTERNAL_KE_INTERNAL",
                    AuditLog.entitas_id == str(id_ext_sert),
                )
                .first()
            )
            self.assertIsNotNone(aud)

        # Unduh PDF dari endpoint internal & verifikasi QR publik tetap berfungsi
        self.assertEqual(client.get(f"/api/sertifikasi/{new_sert_id}/download-pdf", headers=self.mgt).content, pdf_sert)
        self.assertEqual(client.get(f"/api/pelatihan/{new_pel_id}/download-pdf", headers=self.mgt).content, pdf_pel)
        r_qr = client.get(f"/api/sertifikat-eksternal/verify/{qr_tok}")
        self.assertEqual(r_qr.status_code, 200)
        self.assertEqual(r_qr.json()["data"]["category"], "INTERNAL_PELATIHAN")

        # create_pegawai_if_missing=True membuat Pegawai resmi baru
        r_new_peg = client.post(
            "/api/sertifikat-eksternal/reclassify-to-internal",
            json={
                "ids": [id_ext_new],
                "nid": nid_new_auto,
                "target_type": "pelatihan",
                "create_pegawai_if_missing": True,
                "nama_lengkap": "Pegawai Baru Reklasifikasi",
                "unit_kerja": "UPDK Keramasan",
                "email_korporat": f"peg.baru.{self.tag.lower()}@plnnusantarapower.co.id",
                "id_jabatan": self.id_jabatan,
            },
            headers=self.admin,
        )
        self.assertEqual(r_new_peg.status_code, 200, r_new_peg.text)
        self.assertTrue(r_new_peg.json()["pegawai_created"])
        self.assertEqual(r_new_peg.json()["pegawai"]["nid"], nid_new_auto)

        # Uji isolasi savepoint per item: item-1 gagal di savepoint, item-2 tetap berhasil
        with SessionLocal() as db:
            sp_a = SertifikatEksternal(
                nomor_sertifikat=f"T2-SP-{self.tag}-1",
                nama_peserta="Savepoint Fail",
                instansi="UP Paiton",
                judul_pelatihan=f"Savepoint A {self.tag}",
                tgl_terbit=date(2026, 7, 1),
                masa_berlaku_tahun=0,
                status_masa_berlaku="ALWAYS_ACTIVE",
            )
            sp_b = SertifikatEksternal(
                nomor_sertifikat=f"T2-SP-{self.tag}-2",
                nama_peserta="Savepoint Pass",
                instansi="UP Paiton",
                judul_pelatihan=f"Savepoint B {self.tag}",
                tgl_terbit=date(2026, 7, 2),
                masa_berlaku_tahun=0,
                status_masa_berlaku="ALWAYS_ACTIVE",
            )
            db.add_all([sp_a, sp_b])
            db.commit()
            id_sp_a = int(sp_a.id_sertifikat_eksternal)
            id_sp_b = int(sp_b.id_sertifikat_eksternal)

        import services.sertifikat_eksternal_service as svc

        orig_transfer = svc._transfer_dokumen_to_internal
        call_counter = {"n": 0}

        def _flaky_transfer(*args, **kwargs):
            call_counter["n"] += 1
            if call_counter["n"] == 1:
                raise RuntimeError("Simulasi kegagalan item pertama")
            return orig_transfer(*args, **kwargs)

        with patch.object(svc, "_transfer_dokumen_to_internal", side_effect=_flaky_transfer):
            r_sp = client.post(
                "/api/sertifikat-eksternal/reclassify-to-internal",
                json={
                    "ids": [id_sp_a, id_sp_b],
                    "nid": nid_existing,
                    "target_type": "pelatihan",
                },
                headers=self.staff,
            )
        self.assertEqual(r_sp.status_code, 200, r_sp.text)
        sp_body = r_sp.json()
        self.assertEqual(sp_body["total_berhasil"], 1)
        self.assertEqual(sp_body["total_gagal"], 1)
        with SessionLocal() as db:
            # sp_a masih aktif karena savepoint-nya di-rollback; sp_b berhasil dipindahkan
            self.assertIsNone(db.query(SertifikatEksternal).filter_by(id_sertifikat_eksternal=id_sp_a).one().deleted_at)
            self.assertIsNotNone(db.query(SertifikatEksternal).filter_by(id_sertifikat_eksternal=id_sp_b).one().deleted_at)

    def test_04_bulk_update_metadata_and_demote_two_way_roundtrip(self):
        with SessionLocal() as db:
            b1 = SertifikatEksternal(
                nomor_sertifikat=f"T2-BLK-{self.tag}-1",
                nama_peserta=f"Peserta Bulk {self.tag}",
                instansi="Instansi Lama",
                judul_pelatihan="Bulk Cert 1",
                penyelenggara="Peny Lama",
                tgl_terbit=date(2025, 1, 15),
                masa_berlaku_tahun=0,
                status_masa_berlaku="ALWAYS_ACTIVE",
            )
            b2 = SertifikatEksternal(
                nomor_sertifikat=f"T2-BLK-{self.tag}-2",
                nama_peserta=f"Peserta Bulk {self.tag}",
                instansi="Instansi Lama",
                judul_pelatihan="Bulk Cert 2",
                penyelenggara="Peny Lama",
                tgl_terbit=date(2025, 2, 15),
                masa_berlaku_tahun=0,
                status_masa_berlaku="ALWAYS_ACTIVE",
            )
            db.add_all([b1, b2])
            db.commit()
            id_b1 = int(b1.id_sertifikat_eksternal)
            id_b2 = int(b2.id_sertifikat_eksternal)

        # RBAC check
        self.assertEqual(
            client.patch(
                "/api/sertifikat-eksternal/bulk-update",
                json={"ids": [id_b1, id_b2], "penyelenggara": "X"},
                headers=self.mgt,
            ).status_code,
            403,
        )
        # Tolak NON-NID-*
        self.assertEqual(
            client.patch(
                "/api/sertifikat-eksternal/bulk-update",
                json={"ids": [id_b1], "nid": "NON-NID-BAD"},
                headers=self.staff,
            ).status_code,
            400,
        )

        # Bulk update metadata
        r_blk = client.patch(
            "/api/sertifikat-eksternal/bulk-update",
            json={
                "ids": [id_b1, id_b2],
                "nid": f"55{self.tag}01",
                "nama_peserta": f"Peserta Bulk Updated {self.tag}",
                "instansi": "PT Mitra Baru",
                "penyelenggara": "BNSP Pusat",
                "masa_berlaku_tahun": 3,
            },
            headers=self.staff,
        )
        self.assertEqual(r_blk.status_code, 200, r_blk.text)
        blk_data = r_blk.json()
        self.assertEqual(blk_data["updated_count"], 2)
        self.assertEqual(blk_data["items"][0]["nid"], f"55{self.tag}01")
        self.assertEqual(blk_data["items"][0]["penyelenggara"], "BNSP Pusat")
        self.assertEqual(blk_data["items"][0]["masa_berlaku_tahun"], 3)
        self.assertIsNotNone(blk_data["items"][0]["tgl_expired"])

        # Persiapan Internal -> Demote ke Eksternal -> Reclassify kembali ke Internal (Round-Trip)
        demote_pdf_sert = _make_pdf_bytes(f"DEMOTE-SERT-{self.tag}")
        demote_pdf_pel = _make_pdf_bytes(f"DEMOTE-PEL-{self.tag}")
        demote_qr = f"QR-T2-DEMOTE-{self.tag}"
        nid_rt = f"44{self.tag}01"

        with SessionLocal() as db:
            peg_rt = Pegawai(
                nid=nid_rt,
                nama_lengkap=f"Andi Roundtrip {self.tag}",
                id_jabatan=self.id_jabatan,
                email_korporat=f"andi.rt.{self.tag.lower()}@plnnusantarapower.co.id",
                unit_kerja="UP Cirata",
            )
            db.add(peg_rt)
            db.flush()

            s_rt = Sertifikasi(
                id_pegawai=peg_rt.id_pegawai,
                id_jenis_sertifikasi=self.id_jenis,
                nomor_sertifikat=f"T2-RT-S-{self.tag}",
                judul_sertifikasi=f"Sertifikasi Roundtrip {self.tag}",
                tahun_sertifikasi=2025,
                tgl_terbit=date(2025, 3, 10),
                tgl_expired=date(2028, 3, 10),
                status_masa_berlaku="AKTIF",
                resource_code="RC99",
                subfolder_ftp="2025/RT",
            )
            p_rt = Pelatihan(
                id_pegawai=peg_rt.id_pegawai,
                judul_pelatihan=f"Pelatihan Roundtrip {self.tag}",
                penyelenggara="UDIKLAT Jakarta",
                tahun_pelaksanaan=2025,
                tgl_mulai=date(2025, 8, 1),
                tgl_selesai=date(2025, 8, 3),
                nomor_sertifikat=f"T2-RT-P-{self.tag}",
                qr_token=demote_qr,
                is_non_expired=1,
            )
            db.add_all([s_rt, p_rt])
            db.flush()

            doc_rt_s, _ = create_dokumen(
                db, "sertifikasi", s_rt.id_sertifikasi, peg_rt.id_pegawai, "rt_s.pdf", demote_pdf_sert, optimize=False
            )
            doc_rt_p, _ = create_dokumen(
                db, "pelatihan", p_rt.id_pelatihan, peg_rt.id_pegawai, "rt_p.pdf", demote_pdf_pel, optimize=False
            )
            s_rt.id_dokumen = doc_rt_s.id_dokumen
            p_rt.id_dokumen = doc_rt_p.id_dokumen
            db.commit()

            id_s_rt = int(s_rt.id_sertifikasi)
            id_p_rt = int(p_rt.id_pelatihan)
            id_peg_rt = int(peg_rt.id_pegawai)
            id_doc_rt_s = int(doc_rt_s.id_dokumen)
            id_doc_rt_p = int(doc_rt_p.id_dokumen)
            docs_total_before = db.query(Dokumen).count()

        # RBAC check demote
        self.assertEqual(
            client.post(
                "/api/sertifikat-eksternal/demote-from-internal",
                json={"source_table": "sertifikasi", "source_id": id_s_rt},
                headers=self.mgt,
            ).status_code,
            403,
        )

        # Eksekusi Demote Internal -> Eksternal
        r_dem = client.post(
            "/api/sertifikat-eksternal/demote-from-internal",
            json={
                "items": [
                    {"source_table": "sertifikasi", "source_id": id_s_rt},
                    {"source_table": "pelatihan", "source_id": id_p_rt},
                ],
                "clear_nid": True,
            },
            headers=self.admin,
        )
        self.assertEqual(r_dem.status_code, 200, r_dem.text)
        dem_body = r_dem.json()
        self.assertEqual(dem_body["total_berhasil"], 2)
        ext_by_origin = {it["source_origin"]: it for it in dem_body["items"]}
        ext_s_dem = ext_by_origin["DEMOTED_INTERNAL_SERTIFIKASI"]
        ext_p_dem = ext_by_origin["DEMOTED_INTERNAL_PELATIHAN"]
        self.assertEqual(ext_s_dem["nid"], "")
        self.assertEqual(ext_p_dem["qr_token"], demote_qr)

        with SessionLocal() as db:
            # Pegawai TIDAK boleh ikut terhapus
            self.assertIsNone(db.query(Pegawai).filter_by(id_pegawai=id_peg_rt).one().deleted_at)
            # Sumber internal ter-soft-delete
            self.assertIsNotNone(db.query(Sertifikasi).filter_by(id_sertifikasi=id_s_rt).one().deleted_at)
            self.assertIsNotNone(db.query(Pelatihan).filter_by(id_pelatihan=id_p_rt).one().deleted_at)
            # Dokumen dipindahkan tanpa duplikasi atau orphan
            self.assertEqual(db.query(Dokumen).count(), docs_total_before)
            ds = db.query(Dokumen).filter_by(id_dokumen=id_doc_rt_s).one()
            self.assertEqual(ds.kategori, "sertifikat_eksternal")
            self.assertEqual(ds.ref_id, ext_s_dem["id_sertifikat_eksternal"])
            self.assertIsNone(ds.id_pegawai)

            dp = db.query(Dokumen).filter_by(id_dokumen=id_doc_rt_p).one()
            self.assertEqual(dp.kategori, "sertifikat_eksternal")
            self.assertEqual(dp.ref_id, ext_p_dem["id_sertifikat_eksternal"])
            self.assertIsNone(dp.id_pegawai)

            # Audit trail tercatat
            aud_dem = (
                db.query(AuditLog)
                .filter(
                    AuditLog.aksi == "DEMOTE_INTERNAL_KE_EKSTERNAL",
                    AuditLog.entitas_id == str(ext_s_dem["id_sertifikat_eksternal"]),
                )
                .first()
            )
            self.assertIsNotNone(aud_dem)

        # Download PDF dari Eksternal & verifikasi QR tetap berjalan
        self.assertEqual(
            client.get(f"/api/sertifikat-eksternal/{ext_s_dem['id_sertifikat_eksternal']}/download-pdf", headers=self.mgt).content,
            demote_pdf_sert,
        )
        self.assertEqual(client.get(f"/api/sertifikat-eksternal/verify/{demote_qr}").status_code, 200)

        # Round-trip kembali: Reclassify dari Eksternal -> Internal ke pegawai yang sama (tanpa bentrok UNIQUE)
        r_roundtrip = client.post(
            "/api/sertifikat-eksternal/reclassify-to-internal",
            json={
                "ids": [ext_s_dem["id_sertifikat_eksternal"], ext_p_dem["id_sertifikat_eksternal"]],
                "nid": nid_rt,
                "target_type": "auto",
            },
            headers=self.admin,
        )
        self.assertEqual(r_roundtrip.status_code, 200, r_roundtrip.text)
        rt_data = r_roundtrip.json()
        self.assertEqual(rt_data["total_berhasil"], 2)
        with SessionLocal() as db:
            self.assertEqual(db.query(Dokumen).count(), docs_total_before)
            s_restored = db.query(Sertifikasi).filter_by(id_sertifikasi=id_s_rt).one()
            p_restored = db.query(Pelatihan).filter_by(id_pelatihan=id_p_rt).one()
            self.assertIsNone(s_restored.deleted_at)
            self.assertIsNone(p_restored.deleted_at)
            self.assertEqual(s_restored.id_dokumen, id_doc_rt_s)
            self.assertEqual(p_restored.id_dokumen, id_doc_rt_p)
            self.assertEqual(p_restored.qr_token, demote_qr)

    def test_06_bulk_update_signer_regen_studio_pdf_and_required_signer_guards(self):
        import pymupdf

        # 1. Explicit empty signer fields rejected on single generate
        r_empty_single = client.post(
            "/api/sertifikat-eksternal/generate",
            headers=self.admin,
            json={
                "nama_peserta": f"Peserta Kosong Signer {self.tag}",
                "judul_pelatihan": "Uji Signer Wajib",
                "nama_penandatangan": "",
                "jabatan_penandatangan": "Manager TDC",
            },
        )
        self.assertEqual(r_empty_single.status_code, 400, r_empty_single.text)
        self.assertIn("penandatangan", r_empty_single.json()["detail"].lower())

        # 2. Explicit empty signer fields rejected per-row on bulk generate
        r_empty_bulk = client.post(
            "/api/sertifikat-eksternal/bulk-generate",
            headers=self.admin,
            json={
                "rows": [{"nama_peserta": "Peserta Bulk Kosong", "judul_pelatihan": "Uji Bulk"}],
                "default_meta": {"nama_penandatangan": "", "jabatan_penandatangan": ""},
            },
        )
        self.assertEqual(r_empty_bulk.status_code, 200, r_empty_bulk.text)
        res_bulk = r_empty_bulk.json()["result"]
        self.assertEqual(res_bulk["total_berhasil"], 0)
        self.assertEqual(res_bulk["total_gagal"], 1)
        self.assertIn("penandatangan", res_bulk["errors"][0].lower())

        # 3. Create 1 Studio certificate (with signer) + 1 Scanned archive certificate
        r_studio = client.post(
            "/api/sertifikat-eksternal/generate",
            headers=self.admin,
            json={
                "nama_peserta": f"Peserta Studio Signer {self.tag}",
                "judul_pelatihan": "Pelatihan Studio Signer",
                "tgl_terbit": "2026-06-01",
                "nama_penandatangan": "PEJABAT LAMA",
                "jabatan_penandatangan": "Jabatan Lama",
            },
        )
        self.assertEqual(r_studio.status_code, 200, r_studio.text)
        studio_id = r_studio.json()["data"]["id_sertifikat_eksternal"]

        orig_scan_bytes = _make_pdf_bytes(f"ORIG-SCAN-ARCHIVE-{self.tag}")
        with SessionLocal() as db:
            scan_cert = SertifikatEksternal(
                nomor_sertifikat=f"EXT-SCAN-{self.tag}",
                nama_peserta=f"Peserta Scan Arsip {self.tag}",
                instansi="PT Arsip Scan",
                judul_pelatihan="Sertifikat Scan Arsip",
                tgl_terbit=date(2025, 4, 1),
                masa_berlaku_tahun=0,
                status_masa_berlaku="ALWAYS_ACTIVE",
                source_origin="IMPORT_EKSTERNAL",
                nama_penandatangan="LAMA ARSIP",
                jabatan_penandatangan="Jabatan Arsip Lama",
            )
            db.add(scan_cert)
            db.flush()
            doc_scan, _ = create_dokumen(
                db=db,
                kategori="sertifikat_eksternal",
                ref_id=scan_cert.id_sertifikat_eksternal,
                id_pegawai=None,
                file_name=f"scan_arsip_{self.tag}.pdf",
                raw=orig_scan_bytes,
                uploaded_by=None,
                optimize=False,
            )
            scan_cert.id_dokumen = doc_scan.id_dokumen
            db.commit()
            scan_id = int(scan_cert.id_sertifikat_eksternal)

        # 4. Bulk update signer + regenerate_studio_pdf=True
        r_upd = client.patch(
            "/api/sertifikat-eksternal/bulk-update",
            headers=self.staff,
            json={
                "ids": [studio_id, scan_id],
                "nama_penandatangan": "BUDI SANTOSO",
                "jabatan_penandatangan": "General Manager TDC",
                "regenerate_studio_pdf": True,
            },
        )
        self.assertEqual(r_upd.status_code, 200, r_upd.text)
        upd_data = r_upd.json()
        self.assertEqual(upd_data["updated_count"], 2)
        self.assertEqual(upd_data["regenerated_pdf_count"], 1)
        self.assertEqual(upd_data["preserved_scan_count"], 1)

        # Verify DB fields updated on both
        for item in upd_data["items"]:
            self.assertEqual(item["nama_penandatangan"], "BUDI SANTOSO")
            self.assertEqual(item["jabatan_penandatangan"], "General Manager TDC")

        # Verify Studio PDF was regenerated with new signer text
        r_studio_pdf = client.get(f"/api/sertifikat-eksternal/{studio_id}/download-pdf", headers=self.mgt)
        self.assertEqual(r_studio_pdf.status_code, 200)
        doc_s = pymupdf.open(stream=r_studio_pdf.content, filetype="pdf")
        txt_s = "\n".join(p.get_text("text") for p in doc_s)
        doc_s.close()
        self.assertIn("BUDI SANTOSO", txt_s.upper())
        self.assertIn("General Manager TDC", txt_s)

        # Verify Scanned archive PDF bytes were 100% preserved untouched
        r_scan_pdf = client.get(f"/api/sertifikat-eksternal/{scan_id}/download-pdf", headers=self.mgt)
        self.assertEqual(r_scan_pdf.status_code, 200)
        self.assertEqual(r_scan_pdf.content, orig_scan_bytes)


if __name__ == "__main__":
    unittest.main(verbosity=2)
