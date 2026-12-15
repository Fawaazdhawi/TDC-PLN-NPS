# ============================================================================
# KATEGORI        : TESTING - AGREGASI DASHBOARD, PELATIHAN & PAGINASI (>50)
# FUNGSI          : Menguji filter unit_kerja (termasuk Tanpa Unit), tahun_mulai/
#                   tahun_selesai pada /api/dashboard/summary & /api/sertifikasi,
#                   pelatihan_stats, available_years, available_units, pegawai_count,
#                   recent_sertifikasi, serta eksklusi soft-delete (deleted_at).
# CARI            : [CARI: test dashboard summary, pelatihan_stats, tahun_mulai, Tanpa Unit, pagination]
# TITIK UBAH UTAMA: TestDashboardPelatihanPaginationSummary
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
from models import KodeJabatan, MasterJenisSertifikasi, Pegawai, Pelatihan, RiwayatSertifikasi, Sertifikasi  # noqa: E402

client = TestClient(app)


def _login(nid: str, pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


class TestDashboardPelatihanPaginationSummary(unittest.TestCase):
    created_pegawai_ids = []
    created_sert_ids = []
    created_pel_ids = []

    @classmethod
    def setUpClass(cls):
        cls.mgt_headers = _login("8510003C")
        cls.viewer_headers = _login("9510004D")
        cls.today = today_wib()
        cls.unit_alpha = "UNIT_PAG_ALPHA_TEST"

        with SessionLocal() as db:
            master = db.query(MasterJenisSertifikasi).first()
            jab = db.query(KodeJabatan).first()
            assert master is not None
            assert jab is not None
            cls.id_jenis = master.id_jenis_sertifikasi
            cls.id_jabatan = jab.id_jabatan

            p1 = Pegawai(
                nid="PAGSUM001",
                nama_lengkap="Pegawai Summary Alpha 1",
                id_jabatan=cls.id_jabatan,
                unit_kerja=cls.unit_alpha,
                email_korporat="pagsum001@pln.local",
                status_aktif=1,
            )
            p2 = Pegawai(
                nid="PAGSUM002",
                nama_lengkap="Pegawai Summary Tanpa Unit",
                id_jabatan=cls.id_jabatan,
                unit_kerja="",
                email_korporat="pagsum002@pln.local",
                status_aktif=1,
            )
            p_del = Pegawai(
                nid="PAGSUM999",
                nama_lengkap="Pegawai Summary Deleted",
                id_jabatan=cls.id_jabatan,
                unit_kerja=cls.unit_alpha,
                email_korporat="pagsum999@pln.local",
                status_aktif=0,
                deleted_at=now_utc_naive(),
            )
            db.add_all([p1, p2, p_del])
            db.flush()
            cls.p1_id = p1.id_pegawai
            cls.p2_id = p2.id_pegawai
            cls.created_pegawai_ids = [p1.id_pegawai, p2.id_pegawai, p_del.id_pegawai]

            s_aktif_2026 = Sertifikasi(
                id_pegawai=p1.id_pegawai,
                id_jenis_sertifikasi=cls.id_jenis,
                nomor_sertifikat="PAG-CERT-2026-A",
                judul_sertifikasi="Sertifikat Aktif 2026 Alpha",
                tahun_sertifikasi=2026,
                tgl_terbit=date(2026, 1, 10),
                tgl_expired=cls.today + timedelta(days=365),
                status_masa_berlaku="AKTIF",
            )
            s_warn_2025 = Sertifikasi(
                id_pegawai=p1.id_pegawai,
                id_jenis_sertifikasi=cls.id_jenis,
                nomor_sertifikat="PAG-CERT-2025-W",
                judul_sertifikasi="Sertifikat Warning 2025 Alpha",
                tahun_sertifikasi=2025,
                tgl_terbit=date(2022, 2, 1),
                tgl_expired=cls.today + timedelta(days=15),
                status_masa_berlaku="WARNING",
            )
            exp_recent_dt = cls.today - timedelta(days=750)
            s_exp_recent = Sertifikasi(
                id_pegawai=p1.id_pegawai,
                id_jenis_sertifikasi=cls.id_jenis,
                nomor_sertifikat="PAG-CERT-REC-E",
                judul_sertifikasi="Sertifikat Expired Baru Alpha",
                tahun_sertifikasi=exp_recent_dt.year,
                tgl_terbit=exp_recent_dt - timedelta(days=1095),
                tgl_expired=exp_recent_dt,
                status_masa_berlaku="EXPIRED",
            )
            s_exp_2012 = Sertifikasi(
                id_pegawai=p1.id_pegawai,
                id_jenis_sertifikasi=cls.id_jenis,
                nomor_sertifikat="PAG-CERT-2012-E",
                judul_sertifikasi="Sertifikat Expired 2012 Alpha",
                tahun_sertifikasi=2012,
                tgl_terbit=date(2012, 3, 1),
                tgl_expired=date(2015, 3, 1),
                status_masa_berlaku="EXPIRED",
            )
            s_tanpa_unit = Sertifikasi(
                id_pegawai=p2.id_pegawai,
                id_jenis_sertifikasi=cls.id_jenis,
                nomor_sertifikat="PAG-CERT-NONE-U",
                judul_sertifikasi="Sertifikat Tanpa Unit 2021",
                tahun_sertifikasi=2021,
                tgl_terbit=date(2021, 5, 1),
                tgl_expired=date(2024, 5, 1),
                status_masa_berlaku="EXPIRED",
            )
            s_deleted = Sertifikasi(
                id_pegawai=p1.id_pegawai,
                id_jenis_sertifikasi=cls.id_jenis,
                nomor_sertifikat="PAG-CERT-DEL",
                judul_sertifikasi="Sertifikat Deleted Alpha",
                tahun_sertifikasi=2026,
                tgl_terbit=date(2026, 1, 1),
                tgl_expired=cls.today + timedelta(days=400),
                status_masa_berlaku="AKTIF",
                deleted_at=now_utc_naive(),
            )
            db.add_all([s_aktif_2026, s_warn_2025, s_exp_recent, s_exp_2012, s_tanpa_unit, s_deleted])
            db.flush()
            cls.created_sert_ids = [
                s_aktif_2026.id_sertifikasi,
                s_warn_2025.id_sertifikasi,
                s_exp_recent.id_sertifikasi,
                s_exp_2012.id_sertifikasi,
                s_tanpa_unit.id_sertifikasi,
                s_deleted.id_sertifikasi,
            ]

            pel1 = Pelatihan(
                id_pegawai=p1.id_pegawai,
                judul_pelatihan="Workshop Grid Paginated 2026",
                penyelenggara="PLN Corpu",
                tahun_pelaksanaan=cls.today.year,
                tgl_mulai=cls.today - timedelta(days=10),
                tgl_selesai=cls.today - timedelta(days=9),
            )
            pel2 = Pelatihan(
                id_pegawai=p1.id_pegawai,
                judul_pelatihan="Workshop Turbin Historis 2014",
                penyelenggara="PLN Corpu",
                tahun_pelaksanaan=2014,
                tgl_mulai=date(2014, 6, 1),
                tgl_selesai=date(2014, 6, 2),
            )
            pel_del = Pelatihan(
                id_pegawai=p1.id_pegawai,
                judul_pelatihan="Workshop Terhapus",
                penyelenggara="PLN Corpu",
                tahun_pelaksanaan=cls.today.year,
                deleted_at=now_utc_naive(),
            )
            db.add_all([pel1, pel2, pel_del])
            db.flush()
            cls.created_pel_ids = [pel1.id_pelatihan, pel2.id_pelatihan, pel_del.id_pelatihan]

            r1 = RiwayatSertifikasi(
                id_sertifikasi_asal=s_aktif_2026.id_sertifikasi,
                id_pegawai=p1.id_pegawai,
                id_jenis_sertifikasi=cls.id_jenis,
                nomor_sertifikat_lama="PAG-RIW-P1-2020",
                judul_sertifikasi_lama="Riwayat Alpha P1 2020",
                tahun_sertifikasi_lama=2020,
                tgl_terbit_lama=date(2020, 1, 10),
                tgl_expired_lama=date(2023, 1, 10),
                perpanjangan_ke=0,
            )
            r2 = RiwayatSertifikasi(
                id_sertifikasi_asal=s_tanpa_unit.id_sertifikasi,
                id_pegawai=p2.id_pegawai,
                id_jenis_sertifikasi=cls.id_jenis,
                nomor_sertifikat_lama="PAG-RIW-P2-2019",
                judul_sertifikasi_lama="Riwayat Tanpa Unit P2 2019",
                tahun_sertifikasi_lama=2019,
                tgl_terbit_lama=date(2019, 5, 1),
                tgl_expired_lama=date(2022, 5, 1),
                perpanjangan_ke=0,
            )
            db.add_all([r1, r2])
            db.flush()
            db.commit()

    @classmethod
    def tearDownClass(cls):
        now = now_utc_naive()
        with SessionLocal() as db:
            db.query(Pelatihan).filter(Pelatihan.id_pelatihan.in_(cls.created_pel_ids)).update(
                {"deleted_at": now}, synchronize_session=False
            )
            db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi.in_(cls.created_sert_ids)).update(
                {"deleted_at": now}, synchronize_session=False
            )
            db.query(Pegawai).filter(Pegawai.id_pegawai.in_(cls.created_pegawai_ids)).update(
                {"deleted_at": now}, synchronize_session=False
            )
            db.commit()

    def test_01_summary_global_fields_and_soft_delete_exclusion(self):
        r = client.get("/api/dashboard/summary?include_detail=false", headers=self.mgt_headers)
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()

        self.assertIn("pelatihan_stats", body)
        self.assertIn("available_years", body)
        self.assertIn("available_units", body)
        self.assertIn("recent_sertifikasi", body)

        self.assertIn(self.unit_alpha, body["available_units"])
        self.assertIn("Tanpa Unit", body["available_units"])
        self.assertIn(2012, body["available_years"])
        self.assertIn(2026, body["available_years"])

        ps = body["pelatihan_stats"]
        self.assertGreaterEqual(ps["total"], 2)
        self.assertGreaterEqual(ps["program_berbeda"], 2)
        self.assertGreaterEqual(ps["tahun_ini"], 1)
        self.assertGreaterEqual(ps["personil_terlatih"], 1)
        self.assertIn(2014, ps["daftar_tahun"])
        self.assertIn(self.today.year, ps["daftar_tahun"])

        recent_titles = [x["judul_sertifikasi"] for x in body["recent_sertifikasi"]]
        self.assertNotIn("Sertifikat Deleted Alpha", recent_titles)

    def test_02_summary_filter_by_unit_and_range(self):
        r_unit = client.get(
            f"/api/dashboard/summary?include_detail=false&unit_kerja={self.unit_alpha}",
            headers=self.mgt_headers,
        )
        self.assertEqual(r_unit.status_code, 200, r_unit.text)
        u_data = r_unit.json()
        self.assertEqual(u_data["status_counts"], {"AKTIF": 1, "WARNING": 1, "EXPIRED": 1})
        self.assertEqual(u_data["total_sertifikasi"], 3)
        self.assertEqual(u_data["archived_expired_count"], 1)
        self.assertEqual(u_data["antrian_tindakan"]["expired"], 1)
        self.assertEqual(u_data["antrian_tindakan"]["d30"], 1)
        self.assertEqual(len(u_data["per_unit"]), 1)
        self.assertEqual(u_data["per_unit"][0]["unit_kerja"], self.unit_alpha)
        self.assertEqual(u_data["per_unit"][0]["pegawai_count"], 1)
        self.assertEqual(u_data["pelatihan_stats"]["total"], 2)
        self.assertEqual(u_data["pelatihan_stats"]["tahun_ini"], 1)
        self.assertEqual(u_data["pelatihan_stats"]["personil_terlatih"], 1)

        r_range = client.get(
            f"/api/dashboard/summary?include_detail=false&unit_kerja={self.unit_alpha}&tahun_mulai=2025&tahun_selesai=2027",
            headers=self.mgt_headers,
        )
        self.assertEqual(r_range.status_code, 200, r_range.text)
        rng = r_range.json()
        self.assertEqual(rng["status_counts"], {"AKTIF": 1, "WARNING": 1, "EXPIRED": 0})
        self.assertEqual(rng["total_sertifikasi"], 2)

        r_single_default = client.get(
            f"/api/dashboard/summary?include_detail=false&unit_kerja={self.unit_alpha}&tahun=2012",
            headers=self.mgt_headers,
        )
        self.assertEqual(r_single_default.status_code, 200, r_single_default.text)
        self.assertEqual(r_single_default.json()["status_counts"], {"AKTIF": 0, "WARNING": 0, "EXPIRED": 0})
        self.assertEqual(r_single_default.json()["archived_expired_count"], 1)

        r_single = client.get(
            f"/api/dashboard/summary?include_detail=false&include_archived=true&unit_kerja={self.unit_alpha}&tahun=2012",
            headers=self.mgt_headers,
        )
        self.assertEqual(r_single.status_code, 200, r_single.text)
        self.assertEqual(r_single.json()["status_counts"], {"AKTIF": 0, "WARNING": 0, "EXPIRED": 1})

    def test_03_summary_and_query_tanpa_unit_and_tahun_range(self):
        r_none = client.get(
            "/api/dashboard/summary?include_detail=false&unit_kerja=Tanpa%20Unit",
            headers=self.mgt_headers,
        )
        self.assertEqual(r_none.status_code, 200, r_none.text)
        d_none = r_none.json()
        self.assertGreaterEqual(d_none["status_counts"]["EXPIRED"], 1)
        self.assertTrue(any(u["unit_kerja"] == "Tanpa Unit" and u["pegawai_count"] >= 1 for u in d_none["per_unit"]))

        r_list = client.get(
            "/api/sertifikasi?unit_kerja=Tanpa%20Unit&tahun_mulai=2021&tahun_selesai=2021",
            headers=self.mgt_headers,
        )
        self.assertEqual(r_list.status_code, 200, r_list.text)
        titles = [row["judul_sertifikasi"] for row in r_list.json()["data"]]
        self.assertIn("Sertifikat Tanpa Unit 2021", titles)

        r_alpha_range = client.get(
            f"/api/sertifikasi?unit_kerja={self.unit_alpha}&tahun_mulai=2025&tahun_selesai=2026",
            headers=self.mgt_headers,
        )
        self.assertEqual(r_alpha_range.status_code, 200, r_alpha_range.text)
        alpha_titles = {row["judul_sertifikasi"] for row in r_alpha_range.json()["data"]}
        self.assertEqual(alpha_titles, {"Sertifikat Aktif 2026 Alpha", "Sertifikat Warning 2025 Alpha"})

    def test_04_riwayat_filter_by_id_pegawai_and_viewer_isolation(self):
        r_p1 = client.get(f"/api/riwayat?id_pegawai={self.p1_id}&limit=200", headers=self.mgt_headers)
        self.assertEqual(r_p1.status_code, 200, r_p1.text)
        p1_rows = r_p1.json()["data"]
        p1_nums = {row["nomor_sertifikat_lama"] for row in p1_rows}
        self.assertIn("PAG-RIW-P1-2020", p1_nums)
        self.assertNotIn("PAG-RIW-P2-2019", p1_nums)
        self.assertTrue(all(int(row["id_pegawai"]) == self.p1_id for row in p1_rows))

        r_p2 = client.get(f"/api/riwayat?id_pegawai={self.p2_id}&limit=200", headers=self.mgt_headers)
        self.assertEqual(r_p2.status_code, 200, r_p2.text)
        p2_rows = r_p2.json()["data"]
        p2_nums = {row["nomor_sertifikat_lama"] for row in p2_rows}
        self.assertIn("PAG-RIW-P2-2019", p2_nums)
        self.assertNotIn("PAG-RIW-P1-2020", p2_nums)
        self.assertTrue(all(int(row["id_pegawai"]) == self.p2_id for row in p2_rows))

        r_viewer = client.get(f"/api/riwayat?id_pegawai={self.p1_id}&limit=200", headers=self.viewer_headers)
        self.assertEqual(r_viewer.status_code, 200, r_viewer.text)
        viewer_rows = r_viewer.json()["data"]
        viewer_nums = {row["nomor_sertifikat_lama"] for row in viewer_rows}
        self.assertNotIn("PAG-RIW-P1-2020", viewer_nums)
        self.assertNotIn("PAG-RIW-P2-2019", viewer_nums)
        me = client.get("/api/auth/me", headers=self.viewer_headers)
        self.assertEqual(me.status_code, 200, me.text)
        viewer_id_pegawai = me.json().get("id_pegawai")
        if viewer_id_pegawai is not None:
            self.assertTrue(all(int(row["id_pegawai"]) == int(viewer_id_pegawai) for row in viewer_rows))


if __name__ == "__main__":
    unittest.main()
