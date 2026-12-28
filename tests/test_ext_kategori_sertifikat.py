"""Hermetic tests for kategori_sertifikat split on sertifikat_eksternal & classifier rules."""

import os
import sys
import unittest
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import tests._isolated_env as _iso  # noqa: E402, F401
from fastapi.testclient import TestClient  # noqa: E402

from config.database import SessionLocal, ensure_tables_and_seed  # noqa: E402
from main import app  # noqa: E402
from models import KodeJabatan, Pegawai, SertifikatEksternal, User  # noqa: E402
from scripts.reclassify_ext_6027_master_sync import classify_ext_certificate  # noqa: E402
from services.auth_service import create_access_token, hash_password  # noqa: E402


class TestExtKategoriSertifikat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ensure_tables_and_seed()
        cls.client = TestClient(app)
        db = SessionLocal()
        try:
            jab = db.query(KodeJabatan).first()
            if not jab:
                jab = KodeJabatan(kode_jabatan="TST-KAT", nama_jabatan="Staff Test", divisi_unit="TDC")
                db.add(jab)
                db.flush()
            admin_peg = db.query(Pegawai).filter(Pegawai.nid == "ADMINKAT1").first()
            if not admin_peg:
                admin_peg = Pegawai(
                    nid="ADMINKAT1",
                    nama_lengkap="Admin Kategori Test",
                    id_jabatan=jab.id_jabatan,
                    email_korporat="admin.kat@test.local",
                    unit_kerja="TDC",
                    status_aktif=1,
                )
                db.add(admin_peg)
                db.flush()
            admin_user = db.query(User).filter(User.username_nid == "ADMINKAT1").first()
            if not admin_user:
                admin_user = User(
                    id_pegawai=admin_peg.id_pegawai,
                    username_nid="ADMINKAT1",
                    password_hash=hash_password("AdminPass123!"),
                    role="admin",
                    is_active=1,
                )
                db.add(admin_user)
                db.flush()
            cls.admin_headers = {
                "Authorization": f"Bearer {create_access_token({'id_user': admin_user.id_user, 'id_pegawai': admin_peg.id_pegawai, 'username_nid': admin_peg.nid, 'nama_lengkap': admin_peg.nama_lengkap, 'email_korporat': admin_peg.email_korporat, 'unit_kerja': admin_peg.unit_kerja, 'kode_jabatan': jab.kode_jabatan, 'nama_jabatan': jab.nama_jabatan, 'role': 'admin', 'password_hash': admin_user.password_hash})}"
            }

            # Seed 1 SERTIFIKASI and 1 PELATIHAN external certs
            c1 = SertifikatEksternal(
                nomor_sertifikat="EXT-KAT-SERT-001",
                nama_peserta="Peserta Eksternal Sert",
                instansi="PT Mitra Eksternal",
                judul_pelatihan="Ahli K3 Umum",
                tgl_terbit=date(2026, 5, 1),
                masa_berlaku_tahun=3,
                tgl_expired=date(2029, 5, 1),
                status_masa_berlaku="AKTIF",
                kategori_sertifikat="SERTIFIKASI",
            )
            c2 = SertifikatEksternal(
                nomor_sertifikat="EXT-KAT-PEL-001",
                nama_peserta="Peserta Eksternal Pel",
                instansi="PT Mitra Eksternal",
                judul_pelatihan="Workshop Service Excellence",
                tgl_terbit=date(2026, 6, 1),
                masa_berlaku_tahun=0,
                status_masa_berlaku="ALWAYS_ACTIVE",
                kategori_sertifikat="PELATIHAN",
            )
            db.add_all([c1, c2])
            db.commit()
            cls.c1_id = c1.id_sertifikat_eksternal
            cls.c2_id = c2.id_sertifikat_eksternal
        finally:
            db.close()

    def test_01_list_filter_and_kpi_counts(self):
        r_all = self.client.get("/api/sertifikat-eksternal", headers=self.admin_headers)
        self.assertEqual(r_all.status_code, 200, r_all.text)
        data_all = r_all.json()
        self.assertGreaterEqual(data_all["kpi"]["total_sertifikasi"], 1)
        self.assertGreaterEqual(data_all["kpi"]["total_pelatihan"], 1)
        self.assertEqual(
            data_all["kpi"]["total_all_eksternal"],
            data_all["kpi"]["total_sertifikasi"] + data_all["kpi"]["total_pelatihan"],
        )

        r_sert = self.client.get("/api/sertifikat-eksternal?kategori=SERTIFIKASI", headers=self.admin_headers)
        self.assertEqual(r_sert.status_code, 200)
        sert_items = r_sert.json()["items"]
        self.assertTrue(any(it["id_sertifikat_eksternal"] == self.c1_id for it in sert_items))
        self.assertTrue(all(it["kategori_sertifikat"] == "SERTIFIKASI" for it in sert_items))

        r_pel = self.client.get("/api/sertifikat-eksternal?kategori=PELATIHAN", headers=self.admin_headers)
        self.assertEqual(r_pel.status_code, 200)
        pel_items = r_pel.json()["items"]
        self.assertTrue(any(it["id_sertifikat_eksternal"] == self.c2_id for it in pel_items))
        self.assertTrue(all(it["kategori_sertifikat"] == "PELATIHAN" for it in pel_items))

    def test_02_bulk_update_and_export_kategori(self):
        r_patch = self.client.patch(
            "/api/sertifikat-eksternal/bulk-update",
            headers=self.admin_headers,
            json={"ids": [self.c2_id], "kategori_sertifikat": "SERTIFIKASI"},
        )
        self.assertEqual(r_patch.status_code, 200, r_patch.text)
        r_get = self.client.get(f"/api/sertifikat-eksternal/{self.c2_id}", headers=self.admin_headers)
        self.assertEqual(r_get.status_code, 200)
        self.assertEqual(r_get.json()["kategori_sertifikat"], "SERTIFIKASI")

        # Revert back to PELATIHAN
        r_rev = self.client.patch(
            "/api/sertifikat-eksternal/bulk-update",
            headers=self.admin_headers,
            json={"ids": [self.c2_id], "kategori_sertifikat": "PELATIHAN"},
        )
        self.assertEqual(r_rev.status_code, 200)

        # Export filtered Excel succeeds
        r_exp = self.client.get("/api/sertifikat-eksternal/export-excel?kategori=SERTIFIKASI", headers=self.admin_headers)
        self.assertEqual(r_exp.status_code, 200)
        self.assertTrue(r_exp.content.startswith(b"PK"))

    def test_03_classifier_rules(self):
        self.assertEqual(classify_ext_certificate("Ahli K3 Umum")[0], "SERTIFIKASI")
        self.assertEqual(classify_ext_certificate("PELAKSANA MUDA - Membantu mengoperasikan unit PLTU (Level 1)")[0], "SERTIFIKASI")
        self.assertEqual(classify_ext_certificate("PELATIHAN & SERTIFIKASI PERPAJAKAN BREVET A & B TERPADU")[0], "SERTIFIKASI")
        self.assertEqual(classify_ext_certificate("ANALIS MUDA - Mensupervisi Pemeliharaan Pembangkit")[0], "SERTIFIKASI")
        self.assertEqual(classify_ext_certificate("IHT PEMBINAAN DAN SERTIFIKASI K3 OPERATOR ALAT BERAT DUMP TRUCK - KEMNAKER RI")[0], "SERTIFIKASI")
        self.assertEqual(classify_ext_certificate("Workshop Service Excellence")[0], "PELATIHAN")
        self.assertEqual(classify_ext_certificate("Seminar Three Lines of Defense")[0], "PELATIHAN")
        self.assertEqual(classify_ext_certificate("Pelatihan Kedisiplinan dan Wawasan Kebangsaan")[0], "PELATIHAN")
        self.assertEqual(classify_ext_certificate("Laporan Kegiatan Pelaksanaan Pembinaan dan Sertifikasi Ahli K3 Umum")[0], "PELATIHAN")
        self.assertEqual(classify_ext_certificate("In House Training Basic Communication Skill")[0], "PELATIHAN")


if __name__ == "__main__":
    unittest.main()
