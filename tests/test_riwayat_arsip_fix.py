# ============================================================================
# KATEGORI        : TESTING - PERBAIKAN TAMPILAN RIWAYAT & ARSIP (TRACK 1)
# FUNGSI          : Memverifikasi /api/bootstrap (include_archived untuk viewer +
#                   archived_expired_count di pagination.sertifikasi), query
#                   arsip kedaluwarsa > 3 tahun, dan riwayat perpanjangan.
# CARI            : [CARI: test riwayat arsip fix, bootstrap viewer include_archived, archived_expired_count]
# TITIK UBAH UTAMA: TestRiwayatArsipFix
# ============================================================================

import os
import sys
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

from fastapi.testclient import TestClient  # noqa: E402

from config.database import SessionLocal  # noqa: E402
from config.timeutil import now_utc_naive, today_wib  # noqa: E402
from main import app  # noqa: E402
from models import (  # noqa: E402
    KodeJabatan,
    MasterJenisSertifikasi,
    Pegawai,
    RiwayatSertifikasi,
    Sertifikasi,
    User,
)
from services.auth_service import hash_password  # noqa: E402
from services.sertifikasi_service import _archive_cutoff  # noqa: E402

client = TestClient(app)


def _login(nid: str, pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


class TestRiwayatArsipFix(unittest.TestCase):
    created_pegawai_ids = []
    created_user_ids = []
    created_sert_ids = []
    created_riwayat_ids = []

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

            p_viewer = Pegawai(
                nid="T1VIEW01",
                nama_lengkap="Pegawai Viewer Track Satu",
                id_jabatan=jab.id_jabatan,
                unit_kerja="UNIT_T1_VIEWER",
                email_korporat="t1view01@pln.local",
                status_aktif=1,
            )
            p_other = Pegawai(
                nid="T1OTHER1",
                nama_lengkap="Pegawai Lain Track Satu",
                id_jabatan=jab.id_jabatan,
                unit_kerja="UNIT_T1_OTHER",
                email_korporat="t1other1@pln.local",
                status_aktif=1,
            )
            db.add_all([p_viewer, p_other])
            db.flush()
            cls.viewer_peg_id = p_viewer.id_pegawai
            cls.other_peg_id = p_other.id_pegawai
            cls.created_pegawai_ids = [p_viewer.id_pegawai, p_other.id_pegawai]

            u_viewer = User(
                id_pegawai=p_viewer.id_pegawai,
                username_nid="T1VIEW01",
                password_hash=hash_password("pln12345"),
                role="viewer",
                is_active=1,
            )
            db.add(u_viewer)
            db.flush()
            cls.created_user_ids = [u_viewer.id_user]

            s_aktif = Sertifikasi(
                id_pegawai=p_viewer.id_pegawai,
                id_jenis_sertifikasi=master.id_jenis_sertifikasi,
                nomor_sertifikat="T1-AKTIF-001",
                judul_sertifikasi="Sertifikat Aktif Viewer T1",
                tahun_sertifikasi=2025,
                tgl_terbit=date(2025, 1, 10),
                tgl_expired=cls.today + timedelta(days=365),
                status_masa_berlaku="AKTIF",
                perpanjangan_ke=1,
            )
            s_arch_v = Sertifikasi(
                id_pegawai=p_viewer.id_pegawai,
                id_jenis_sertifikasi=master.id_jenis_sertifikasi,
                nomor_sertifikat="T1-ARCH-V01",
                judul_sertifikasi="Sertifikat Arsip >3 Thn Viewer T1",
                tahun_sertifikasi=2018,
                tgl_terbit=date(2015, 1, 1),
                tgl_expired=cls.cutoff - timedelta(days=10),
                status_masa_berlaku="EXPIRED",
            )
            s_arch_o = Sertifikasi(
                id_pegawai=p_other.id_pegawai,
                id_jenis_sertifikasi=master.id_jenis_sertifikasi,
                nomor_sertifikat="T1-ARCH-O01",
                judul_sertifikasi="Sertifikat Arsip >3 Thn Lain T1",
                tahun_sertifikasi=2017,
                tgl_terbit=date(2014, 1, 1),
                tgl_expired=cls.cutoff - timedelta(days=30),
                status_masa_berlaku="EXPIRED",
            )
            db.add_all([s_aktif, s_arch_v, s_arch_o])
            db.flush()
            cls.s_aktif_id = s_aktif.id_sertifikasi
            cls.s_arch_v_id = s_arch_v.id_sertifikasi
            cls.created_sert_ids = [s_aktif.id_sertifikasi, s_arch_v.id_sertifikasi, s_arch_o.id_sertifikasi]

            riw_v = RiwayatSertifikasi(
                id_sertifikasi_asal=s_aktif.id_sertifikasi,
                id_pegawai=p_viewer.id_pegawai,
                id_jenis_sertifikasi=master.id_jenis_sertifikasi,
                nomor_sertifikat_lama="T1-OLD-V01",
                judul_sertifikasi_lama="Sertifikat Lama Perpanjangan Viewer T1",
                tahun_sertifikasi_lama=2022,
                tgl_terbit_lama=date(2022, 1, 10),
                tgl_expired_lama=date(2025, 1, 10),
                perpanjangan_ke=1,
            )
            db.add(riw_v)
            db.flush()
            cls.created_riwayat_ids = [riw_v.id_riwayat]
            db.commit()

        cls.viewer_headers = _login("T1VIEW01")

    @classmethod
    def tearDownClass(cls):
        now = now_utc_naive()
        with SessionLocal() as db:
            if cls.created_sert_ids:
                db.query(Sertifikasi).filter(
                    Sertifikasi.id_sertifikasi.in_(cls.created_sert_ids)
                ).update({"deleted_at": now}, synchronize_session=False)
            if cls.created_user_ids:
                db.query(User).filter(User.id_user.in_(cls.created_user_ids)).update(
                    {"deleted_at": now}, synchronize_session=False
                )
            if cls.created_pegawai_ids:
                db.query(Pegawai).filter(Pegawai.id_pegawai.in_(cls.created_pegawai_ids)).update(
                    {"deleted_at": now}, synchronize_session=False
                )
            db.commit()

    def test_01_bootstrap_viewer_includes_archived_and_count(self):
        r = client.get("/api/bootstrap", headers=self.viewer_headers)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()["data"]

        # Viewer must receive both active and archived_expired (>3y) certificates scoped to self
        sert_ids = [row["id_sertifikasi"] for row in data["sertifikasi"]]
        self.assertIn(self.s_aktif_id, sert_ids)
        self.assertIn(self.s_arch_v_id, sert_ids)
        self.assertTrue(all(row["id_pegawai"] == self.viewer_peg_id for row in data["sertifikasi"]))

        archived_rows = [row for row in data["sertifikasi"] if row["id_sertifikasi"] == self.s_arch_v_id]
        self.assertEqual(len(archived_rows), 1)
        self.assertTrue(archived_rows[0]["is_archived_expired"])

        pag_sert = data["pagination"]["sertifikasi"]
        self.assertIn("archived_expired_count", pag_sert)
        self.assertEqual(pag_sert["archived_expired_count"], 1)

        # Renewal history also present for viewer
        self.assertGreaterEqual(len(data["riwayat"]), 1)
        self.assertTrue(any(row["nomor_sertifikat_lama"] == "T1-OLD-V01" for row in data["riwayat"]))

    def test_02_bootstrap_admin_keeps_archived_excluded_but_reports_count(self):
        r = client.get("/api/bootstrap", headers=self.admin_headers)
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()["data"]

        sert_ids = [row["id_sertifikasi"] for row in data["sertifikasi"]]
        self.assertNotIn(self.s_arch_v_id, sert_ids)

        pag_sert = data["pagination"]["sertifikasi"]
        self.assertIn("archived_expired_count", pag_sert)
        self.assertEqual(
            pag_sert["archived_expired_count"],
            data["dashboard"]["archived_expired_count"],
        )
        self.assertGreaterEqual(pag_sert["archived_expired_count"], 2)

    def test_03_archived_only_and_riwayat_endpoints_support_limit_1_and_personil_bundle(self):
        r_arch = client.get("/api/sertifikasi?archived_only=true&page=1&limit=1", headers=self.admin_headers)
        self.assertEqual(r_arch.status_code, 200, r_arch.text)
        self.assertGreaterEqual(r_arch.json()["total"], 2)
        self.assertLessEqual(len(r_arch.json()["data"]), 1)

        r_riw = client.get("/api/riwayat?page=1&limit=1", headers=self.admin_headers)
        self.assertEqual(r_riw.status_code, 200, r_riw.text)
        self.assertGreaterEqual(r_riw.json()["total"], 1)

        r_bundle = client.get(
            f"/api/sertifikasi?id_pegawai={self.viewer_peg_id}&limit=200&include_archived=true&sort=aktif_dulu",
            headers=self.admin_headers,
        )
        self.assertEqual(r_bundle.status_code, 200, r_bundle.text)
        bundle_ids = [row["id_sertifikasi"] for row in r_bundle.json()["data"]]
        self.assertIn(self.s_aktif_id, bundle_ids)
        self.assertIn(self.s_arch_v_id, bundle_ids)


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=2).result
    sys.exit(0 if result.wasSuccessful() else 1)
