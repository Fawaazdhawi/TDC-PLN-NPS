# ============================================================================
# KATEGORI        : TESTING - DASHBOARD AKTIF-SENTRIS, MULTI-UNIT & ARSIP > 3 THN
# FUNGSI          : Menguji filter arsip kedaluwarsa > 3 tahun, multi-unit
#                   checklist, filter status BERLAKU, urutan aktif_dulu (SQL),
#                   serta urutan aktif-sentris per_unit pada /api/dashboard/summary.
# CARI            : [CARI: test aktif sentris, arsip 3 tahun, multi unit checklist, status BERLAKU]
# TITIK UBAH UTAMA: TestDashboardActiveCentricAndArchive
# ============================================================================

import os
import sys
import unittest
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import event  # noqa: E402

from config.database import SessionLocal, engine  # noqa: E402
from config.timeutil import now_utc_naive, today_wib  # noqa: E402
from main import app  # noqa: E402
from models import KodeJabatan, MasterJenisSertifikasi, Pegawai, Sertifikasi  # noqa: E402
from services.sertifikasi_service import _archive_cutoff  # noqa: E402

client = TestClient(app)


def _login(nid: str, pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


class TestDashboardActiveCentricAndArchive(unittest.TestCase):
    created_pegawai_ids = []
    created_sert_ids = []

    @classmethod
    def setUpClass(cls):
        cls.mgt_headers = _login("8510003C")
        cls.admin_headers = _login("8810001A")
        cls.today = today_wib()
        cls.cutoff = _archive_cutoff(cls.today)
        cls.unit_a = "UNIT_ACT_A_TEST"
        cls.unit_b = "UNIT_ACT_B_TEST"

        with SessionLocal() as db:
            master = db.query(MasterJenisSertifikasi).first()
            jab = db.query(KodeJabatan).first()
            assert master is not None
            assert jab is not None

            p_a = Pegawai(
                nid="ACTA001",
                nama_lengkap="Pegawai Aktif Sentris A",
                id_jabatan=jab.id_jabatan,
                unit_kerja=cls.unit_a,
                email_korporat="acta001@pln.local",
                status_aktif=1,
            )
            p_b = Pegawai(
                nid="ACTB001",
                nama_lengkap="Pegawai Aktif Sentris B",
                id_jabatan=jab.id_jabatan,
                unit_kerja=cls.unit_b,
                email_korporat="actb001@pln.local",
                status_aktif=1,
            )
            db.add_all([p_a, p_b])
            db.flush()
            cls.p_a_id = p_a.id_pegawai
            cls.p_b_id = p_b.id_pegawai
            cls.created_pegawai_ids = [p_a.id_pegawai, p_b.id_pegawai]

            certs = [
                Sertifikasi(
                    id_pegawai=p_a.id_pegawai,
                    id_jenis_sertifikasi=master.id_jenis_sertifikasi,
                    nomor_sertifikat="ACT-PERM-A1",
                    judul_sertifikasi="Sertifikat Tetap Unit A",
                    tahun_sertifikasi=2025,
                    tgl_terbit=date(2025, 1, 10),
                    tgl_expired=date(9999, 12, 31),
                    status_masa_berlaku="AKTIF",
                ),
                Sertifikasi(
                    id_pegawai=p_a.id_pegawai,
                    id_jenis_sertifikasi=master.id_jenis_sertifikasi,
                    nomor_sertifikat="ACT-AKTIF-A2",
                    judul_sertifikasi="Sertifikat Aktif Unit A",
                    tahun_sertifikasi=2026,
                    tgl_terbit=date(2026, 2, 1),
                    tgl_expired=cls.today + timedelta(days=500),
                    status_masa_berlaku="AKTIF",
                ),
                Sertifikasi(
                    id_pegawai=p_a.id_pegawai,
                    id_jenis_sertifikasi=master.id_jenis_sertifikasi,
                    nomor_sertifikat="ACT-WARN-A3",
                    judul_sertifikasi="Sertifikat Warning Unit A",
                    tahun_sertifikasi=2023,
                    tgl_terbit=date(2023, 2, 1),
                    tgl_expired=cls.today + timedelta(days=20),
                    status_masa_berlaku="WARNING",
                ),
                Sertifikasi(
                    id_pegawai=p_a.id_pegawai,
                    id_jenis_sertifikasi=master.id_jenis_sertifikasi,
                    nomor_sertifikat="ACT-EXPREC-A4",
                    judul_sertifikasi="Sertifikat Expired 1 Thn Unit A",
                    tahun_sertifikasi=2022,
                    tgl_terbit=date(2022, 1, 1),
                    tgl_expired=cls.today - timedelta(days=365),
                    status_masa_berlaku="EXPIRED",
                ),
                Sertifikasi(
                    id_pegawai=p_a.id_pegawai,
                    id_jenis_sertifikasi=master.id_jenis_sertifikasi,
                    nomor_sertifikat="ACT-ARCH-A5",
                    judul_sertifikasi="Sertifikat Arsip >3 Thn Unit A",
                    tahun_sertifikasi=2018,
                    tgl_terbit=date(2018, 1, 1),
                    tgl_expired=cls.cutoff - timedelta(days=1),
                    status_masa_berlaku="EXPIRED",
                ),
                Sertifikasi(
                    id_pegawai=p_b.id_pegawai,
                    id_jenis_sertifikasi=master.id_jenis_sertifikasi,
                    nomor_sertifikat="ACT-EXP-B1",
                    judul_sertifikasi="Sertifikat Expired 2 Thn Unit B",
                    tahun_sertifikasi=2021,
                    tgl_terbit=date(2021, 5, 1),
                    tgl_expired=cls.today - timedelta(days=700),
                    status_masa_berlaku="EXPIRED",
                ),
                Sertifikasi(
                    id_pegawai=p_b.id_pegawai,
                    id_jenis_sertifikasi=master.id_jenis_sertifikasi,
                    nomor_sertifikat="ACT-AKTIF-B2",
                    judul_sertifikasi="Sertifikat Aktif Unit B",
                    tahun_sertifikasi=2026,
                    tgl_terbit=date(2026, 3, 1),
                    tgl_expired=cls.today + timedelta(days=250),
                    status_masa_berlaku="AKTIF",
                ),
            ]
            db.add_all(certs)
            db.flush()
            cls.created_sert_ids = [c.id_sertifikasi for c in certs]
            db.commit()

    @classmethod
    def tearDownClass(cls):
        now = now_utc_naive()
        with SessionLocal() as db:
            db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi.in_(cls.created_sert_ids)).update(
                {"deleted_at": now}, synchronize_session=False
            )
            db.query(Pegawai).filter(Pegawai.id_pegawai.in_(cls.created_pegawai_ids)).update(
                {"deleted_at": now}, synchronize_session=False
            )
            db.commit()

    def test_01_archive_cutoff_and_archived_only_endpoint(self):
        r_sum = client.get(
            f"/api/dashboard/summary?include_detail=false&unit_kerja={self.unit_a}",
            headers=self.mgt_headers,
        )
        self.assertEqual(r_sum.status_code, 200, r_sum.text)
        body = r_sum.json()
        # Unit A memiliki: 1 permanent + 1 aktif = 2 AKTIF, 1 WARNING, 1 expired (<3y), 1 arsip (>3y)
        self.assertEqual(body["status_counts"], {"AKTIF": 2, "WARNING": 1, "EXPIRED": 1})
        self.assertEqual(body["archived_expired_count"], 1)

        r_default = client.get(
            f"/api/sertifikasi?unit_kerja={self.unit_a}&limit=50",
            headers=self.admin_headers,
        )
        self.assertEqual(r_default.status_code, 200, r_default.text)
        titles_default = [x["judul_sertifikasi"] for x in r_default.json()["data"]]
        self.assertNotIn("Sertifikat Arsip >3 Thn Unit A", titles_default)
        self.assertIn("Sertifikat Tetap Unit A", titles_default)
        self.assertIn("Sertifikat Expired 1 Thn Unit A", titles_default)

        r_arch = client.get(
            f"/api/sertifikasi?unit_kerja={self.unit_a}&archived_only=true&limit=50",
            headers=self.admin_headers,
        )
        self.assertEqual(r_arch.status_code, 200, r_arch.text)
        titles_arch = [x["judul_sertifikasi"] for x in r_arch.json()["data"]]
        self.assertEqual(titles_arch, ["Sertifikat Arsip >3 Thn Unit A"])
        self.assertTrue(r_arch.json()["data"][0]["is_archived_expired"])

        r_inc = client.get(
            f"/api/sertifikasi?unit_kerja={self.unit_a}&include_archived=true&limit=50",
            headers=self.admin_headers,
        )
        self.assertEqual(r_inc.status_code, 200, r_inc.text)
        self.assertEqual(len(r_inc.json()["data"]), 5)

    def test_02_multi_unit_checklist_and_active_centric_per_unit(self):
        r_multi = client.get(
            f"/api/dashboard/summary?include_detail=false&unit_kerja={self.unit_a}&unit_kerja={self.unit_b}",
            headers=self.mgt_headers,
        )
        self.assertEqual(r_multi.status_code, 200, r_multi.text)
        d = r_multi.json()
        # Unit A (2 AKTIF, 1 WARN, 1 EXP -> BERLAKU=3) + Unit B (1 AKTIF, 0 WARN, 1 EXP -> BERLAKU=1)
        self.assertEqual(d["status_counts"], {"AKTIF": 3, "WARNING": 1, "EXPIRED": 2})
        self.assertEqual(d["archived_expired_count"], 1)
        self.assertEqual(len(d["per_unit"]), 2)
        self.assertEqual(d["per_unit"][0]["unit_kerja"], self.unit_a)
        self.assertEqual(d["per_unit"][0]["BERLAKU"], 3)
        self.assertEqual(d["per_unit"][1]["unit_kerja"], self.unit_b)
        self.assertEqual(d["per_unit"][1]["BERLAKU"], 1)

        r_list = client.get(
            f"/api/sertifikasi?unit_kerja={self.unit_a}&unit_kerja={self.unit_b}&limit=50",
            headers=self.admin_headers,
        )
        self.assertEqual(r_list.status_code, 200, r_list.text)
        self.assertEqual(r_list.json()["total"], 6)

    def test_03_filter_berlaku_and_aktif_dulu_sort_query_budget(self):
        r_berlaku = client.get(
            f"/api/sertifikasi?unit_kerja={self.unit_a}&status_masa_berlaku=BERLAKU&limit=50",
            headers=self.admin_headers,
        )
        self.assertEqual(r_berlaku.status_code, 200, r_berlaku.text)
        statuses_b = [x["status_masa_berlaku"] for x in r_berlaku.json()["data"]]
        self.assertEqual(statuses_b, ["ALWAYS_ACTIVE", "AKTIF", "WARNING"])

        stmts = []

        def _before(conn, cursor, statement, parameters, context, executemany):
            stmts.append(statement)

        event.listen(engine, "before_cursor_execute", _before)
        try:
            r_sorted = client.get(
                f"/api/sertifikasi?unit_kerja={self.unit_a}&sort=aktif_dulu&limit=50",
                headers=self.admin_headers,
            )
        finally:
            event.remove(engine, "before_cursor_execute", _before)

        self.assertEqual(r_sorted.status_code, 200, r_sorted.text)
        self.assertLessEqual(len(stmts), 3, f"query_sertifikasi aktif_dulu ran {len(stmts)} SQLs")
        statuses_s = [x["status_masa_berlaku"] for x in r_sorted.json()["data"]]
        self.assertEqual(statuses_s, ["ALWAYS_ACTIVE", "AKTIF", "WARNING", "EXPIRED"])


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=2).result
    sys.exit(0 if result.wasSuccessful() else 1)
