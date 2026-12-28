"""Hermetic test suite for Kode Ellipse (MSO765 / For NPS), 1,133 catalog, import_service fix & viewer_all RBAC."""

import io
import os
import sys
import unittest
from datetime import date

import openpyxl

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import tests._isolated_env as _iso  # noqa: E402, F401
from fastapi.testclient import TestClient  # noqa: E402

from config.database import SessionLocal, ensure_tables_and_seed  # noqa: E402
from main import app  # noqa: E402
from models import KodeJabatan, MasterJenisSertifikasi, MasterKodeEllipse, Pegawai, Pelatihan, RiwayatSertifikasi, Sertifikasi, SertifikatEksternal, User  # noqa: E402
from services.auth_service import hash_password  # noqa: E402
from services.import_service import resolve_resource_and_institute  # noqa: E402
from services.kode_ellipse_service import ensure_ellipse_catalog_seeded, is_organic_2letter_nid  # noqa: E402


class TestKodeEllipseAndViewerAll(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ensure_tables_and_seed()
        cls.client = TestClient(app)

        db = SessionLocal()
        try:
            jab = db.query(KodeJabatan).first()
            if not jab:
                jab = KodeJabatan(kode_jabatan="JBT-TST-01", nama_jabatan="Engineer Uji", divisi_unit="TDC", level_struktural="Staf")
                db.add(jab)
                db.flush()

            mj = db.query(MasterJenisSertifikasi).filter(MasterJenisSertifikasi.kode_sertifikasi == "ELL-TEST-01").first()
            if not mj:
                mj = MasterJenisSertifikasi(kode_sertifikasi="ELL-TEST-01", nama_sertifikasi="Sertifikat Uji Ellipse", masa_berlaku_tahun=3, lembaga_penerbit="ESDM", kategori_bidang="Teknik")
                db.add(mj)
                db.flush()

            mj_perm = db.query(MasterJenisSertifikasi).filter(MasterJenisSertifikasi.kode_sertifikasi == "ELL-PERM-01").first()
            if not mj_perm:
                mj_perm = MasterJenisSertifikasi(kode_sertifikasi="ELL-PERM-01", nama_sertifikasi="Sertifikat Permanen Ellipse", masa_berlaku_tahun=0, lembaga_penerbit="Kemnaker", kategori_bidang="K3")
                db.add(mj_perm)
                db.flush()

            def _ensure_user(nid, nama, email, role, unit="UP Gresik"):
                p = db.query(Pegawai).filter(Pegawai.nid == nid).first()
                if not p:
                    p = Pegawai(nid=nid, nama_lengkap=nama, id_jabatan=jab.id_jabatan, email_korporat=email, unit_kerja=unit, status_aktif=1)
                    db.add(p)
                    db.flush()
                u = db.query(User).filter(User.username_nid == nid).first()
                if not u:
                    u = User(id_pegawai=p.id_pegawai, username_nid=nid, password_hash=hash_password("EllPass#2026"), role=role, is_active=1)
                    db.add(u)
                    db.flush()
                else:
                    u.role = role
                    u.password_hash = hash_password("EllPass#2026")
                    u.is_active = 1
                    u.deleted_at = None
                return p, u

            cls.p_admin, _ = _ensure_user("8891001A", "Admin Ellipse", "admin.ell@plnnps.test", "admin")
            cls.p_staff, _ = _ensure_user("8891002B", "Staff Ellipse", "staff.ell@plnnps.test", "staff")
            cls.p_mgmt, _ = _ensure_user("8891003M", "Manajemen Ellipse", "mgmt.ell@plnnps.test", "manajemen")
            cls.p_viewer, _ = _ensure_user("8891004V", "Viewer Biasa", "viewer.ell@plnnps.test", "viewer")
            cls.p_vall, _ = _ensure_user("8891005W", "Viewer Semua", "viewerall.ell@plnnps.test", "viewer_all")
            cls.p_org, _ = _ensure_user("9016033PL", "Budi Organik", "budi.org@plnnps.test", "viewer", unit="UP Paiton")
            cls.p_nonorg, _ = _ensure_user("9620028APN", "Siti Penugasan", "siti.non@plnnps.test", "viewer", unit="UP Brantas")
            cls.p_nonid, _ = _ensure_user("NON-NID-ABCD12345678", "Pegawai Tanpa NID", "nonid.ell@plnnps.test", "viewer", unit="UP Brantas")

            # Seed sample sertifikasi (with RC, missing RC, permanent, soft-deleted, NON-NID, stale inst, duplicate MSO, orphan riwayat)
            del_parent = Sertifikasi(
                id_pegawai=cls.p_org.id_pegawai, id_jenis_sertifikasi=mj.id_jenis_sertifikasi,
                nomor_sertifikat="DEL-ELL-001", judul_sertifikasi="Deleted Sertifikat", tahun_sertifikasi=2024,
                tgl_terbit=date(2024, 1, 1), tgl_expired=date(2027, 1, 1), status_masa_berlaku="AKTIF",
                resource_code="K002", institute_code="D002", deleted_at=date(2026, 1, 1),
            )
            db.add(del_parent)
            db.flush()
            db.add(RiwayatSertifikasi(
                id_sertifikasi_asal=del_parent.id_sertifikasi, id_pegawai=cls.p_org.id_pegawai,
                id_jenis_sertifikasi=mj.id_jenis_sertifikasi, nomor_sertifikat_lama="DEL-RIW-001",
                judul_sertifikasi_lama="Deleted Parent Riwayat", tahun_sertifikasi_lama=2021,
                tgl_terbit_lama=date(2021, 1, 1), tgl_expired_lama=date(2024, 1, 1),
                resource_code="K002", institute_code="D002",
            ))

            db.add_all([
                Sertifikasi(
                    id_pegawai=cls.p_org.id_pegawai, id_jenis_sertifikasi=mj.id_jenis_sertifikasi,
                    nomor_sertifikat="SKP-ELL-001", judul_sertifikasi="Penanggung jawab SMK2", tahun_sertifikasi=2025,
                    tgl_terbit=date(2025, 5, 10), tgl_expired=date(2028, 5, 10), status_masa_berlaku="AKTIF",
                    resource_code="PK21", level_skp=None, institute_code="D001",
                ),
                Sertifikasi(
                    id_pegawai=cls.p_org.id_pegawai, id_jenis_sertifikasi=mj.id_jenis_sertifikasi,
                    nomor_sertifikat="SKP-ELL-002", judul_sertifikasi="Mensupervisi Pengoperasian Pembangkit Tenaga Listrik", tahun_sertifikasi=2025,
                    tgl_terbit=date(2025, 3, 1), tgl_expired=date(2028, 3, 1), status_masa_berlaku="AKTIF",
                    resource_code="AA02", level_skp="Level 4", institute_code="D002",
                ),
                Sertifikasi(
                    id_pegawai=cls.p_nonorg.id_pegawai, id_jenis_sertifikasi=mj_perm.id_jenis_sertifikasi,
                    nomor_sertifikat="K3-ELL-003", judul_sertifikasi="PMK Kelas D - Petugas Peran Kebakaran", tahun_sertifikasi=2026,
                    tgl_terbit=date(2026, 1, 15), tgl_expired=date(9999, 12, 31), status_masa_berlaku="AKTIF",
                    resource_code="E028", level_skp=None, institute_code="D001",
                ),
                Sertifikasi(
                    id_pegawai=cls.p_nonid.id_pegawai, id_jenis_sertifikasi=mj.id_jenis_sertifikasi,
                    nomor_sertifikat="NONID-ELL-001", judul_sertifikasi="Ahli K3 Umum Tanpa NID", tahun_sertifikasi=2025,
                    tgl_terbit=date(2025, 2, 1), tgl_expired=date(2028, 2, 1), status_masa_berlaku="AKTIF",
                    resource_code="E009", level_skp=None, institute_code="D001",
                ),
                Sertifikasi(
                    id_pegawai=cls.p_org.id_pegawai, id_jenis_sertifikasi=mj.id_jenis_sertifikasi,
                    nomor_sertifikat="STALE-BAKK-001", judul_sertifikasi="BAKK Stale D001", tahun_sertifikasi=2025,
                    tgl_terbit=date(2025, 4, 1), tgl_expired=date(2028, 4, 1), status_masa_berlaku="AKTIF",
                    resource_code="BAKK", level_skp="Level 3", institute_code="D001",
                ),
                Sertifikasi(
                    id_pegawai=cls.p_org.id_pegawai, id_jenis_sertifikasi=mj.id_jenis_sertifikasi,
                    nomor_sertifikat="DUP-A100-001", judul_sertifikasi="PLTU Batubara Copy A", tahun_sertifikasi=2025,
                    tgl_terbit=date(2025, 6, 1), tgl_expired=date(2028, 6, 1), status_masa_berlaku="AKTIF",
                    resource_code="A100", level_skp="Level 6", institute_code="D002",
                ),
                Sertifikasi(
                    id_pegawai=cls.p_org.id_pegawai, id_jenis_sertifikasi=mj.id_jenis_sertifikasi,
                    nomor_sertifikat="DUP-A100-002", judul_sertifikasi="PLTU Batubara Copy B", tahun_sertifikasi=2025,
                    tgl_terbit=date(2025, 6, 1), tgl_expired=date(2028, 6, 1), status_masa_berlaku="AKTIF",
                    resource_code="A100", level_skp="Level 6", institute_code="D002",
                ),
                Sertifikasi(
                    id_pegawai=cls.p_org.id_pegawai, id_jenis_sertifikasi=mj.id_jenis_sertifikasi,
                    nomor_sertifikat="MISS-ELL-001", judul_sertifikasi="=cmd|Pembinaan Ahli K3 Umum", tahun_sertifikasi=2026,
                    tgl_terbit=date(2026, 2, 1), tgl_expired=date(2029, 2, 1), status_masa_berlaku="AKTIF",
                    resource_code=None, level_skp=None, institute_code="D001",
                ),
            ])
            db.add(Pelatihan(
                id_pegawai=cls.p_org.id_pegawai, judul_pelatihan="Pelatihan Uji Viewer All",
                penyelenggara="TDC", tahun_pelaksanaan=2026,
            ))
            db.add(SertifikatEksternal(
                nama_peserta="Tamu Uji", instansi="Mitra A", nomor_sertifikat="EXT-VALL-01",
                judul_pelatihan="Workshop Eksternal", tgl_terbit=date(2026, 1, 10),
                masa_berlaku_tahun=0, status_masa_berlaku="ALWAYS_ACTIVE",
            ))
            db.commit()
            cls.id_org_peg = cls.p_org.id_pegawai
            cls.id_vall_peg = cls.p_vall.id_pegawai
        finally:
            db.close()

        cls.admin_hdr = cls._login("8891001A")
        cls.staff_hdr = cls._login("8891002B")
        cls.mgmt_hdr = cls._login("8891003M")
        cls.viewer_hdr = cls._login("8891004V")
        cls.vall_hdr = cls._login("8891005W")

    @classmethod
    def _login(cls, nid):
        r = cls.client.post("/api/auth/login", json={"username_nid": nid, "password": "EllPass#2026"})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    def test_01_official_catalog_and_import_service_fix(self):
        db = SessionLocal()
        try:
            cnt = ensure_ellipse_catalog_seeded(db)
            self.assertEqual(cnt, 1133)
            pk21 = db.query(MasterKodeEllipse).filter_by(resource_code="PK21").first()
            k002 = db.query(MasterKodeEllipse).filter_by(resource_code="K002").first()
            ap02 = db.query(MasterKodeEllipse).filter_by(resource_code="AP02").first()
            e028 = db.query(MasterKodeEllipse).filter_by(resource_code="E028").first()
            self.assertEqual(pk21.judul_kompetensi, "Penanggung jawab SMK2")
            self.assertEqual(pk21.institute_code, "D001")
            self.assertEqual(k002.judul_kompetensi, "Gada Utama")
            self.assertEqual(ap02.judul_kompetensi, "ENGINEER OPERATION PLANNER")
            self.assertEqual(e028.judul_kompetensi, "PMK Kelas D - Petugas Peran Kebakaran")
        finally:
            db.close()

        # Verify fixed import_service mappings match official catalog
        self.assertEqual(resolve_resource_and_institute("Penanggung jawab SMK2 pembangkit"), ("PK21", "D001"))
        self.assertEqual(resolve_resource_and_institute("Ahli K3 Umum"), ("E009", "D001"))
        self.assertEqual(resolve_resource_and_institute("Petugas Peran Kebakaran"), ("E028", "D001"))
        self.assertEqual(resolve_resource_and_institute("Assistant Engineer Reliability Management"), ("N010", "D002"))
        self.assertEqual(resolve_resource_and_institute("Gada Utama"), ("K002", "D002"))
        self.assertTrue(is_organic_2letter_nid("9016033PL"))
        self.assertFalse(is_organic_2letter_nid("9620028APN"))

    def test_02_kode_ellipse_rbac_strict_admin_staff_only(self):
        endpoints = [
            ("GET", "/api/kode-ellipse/summary"),
            ("GET", "/api/kode-ellipse/records"),
            ("GET", "/api/kode-ellipse/catalog"),
            ("GET", "/api/kode-ellipse/missing"),
            ("GET", "/api/kode-ellipse/export-for-nps"),
        ]
        for method, path in endpoints:
            self.assertEqual(self.client.request(method, path).status_code, 401, f"unauth {path}")
            self.assertEqual(self.client.request(method, path, headers=self.admin_hdr).status_code, 200, f"admin {path}")
            self.assertEqual(self.client.request(method, path, headers=self.staff_hdr).status_code, 200, f"staff {path}")
            self.assertEqual(self.client.request(method, path, headers=self.mgmt_hdr).status_code, 403, f"mgmt {path}")
            self.assertEqual(self.client.request(method, path, headers=self.viewer_hdr).status_code, 403, f"viewer {path}")
            self.assertEqual(self.client.request(method, path, headers=self.vall_hdr).status_code, 403, f"viewer_all {path}")

    def test_03_records_filters_pagination_and_soft_delete(self):
        r = self.client.get("/api/kode-ellipse/records?limit=500", headers=self.admin_hdr)
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["limit"], 200)
        codes = {it["resource_code"] for it in body["data"]}
        self.assertIn("PK21", codes)
        self.assertIn("AA02", codes)
        self.assertIn("E028", codes)
        self.assertNotIn("K002", codes)  # soft-deleted excluded

        # Organic vs Non-organic vs Invalid (NON-NID) filter (SQLite parity)
        r_org = self.client.get("/api/kode-ellipse/records?nid_type=organic", headers=self.admin_hdr).json()
        self.assertTrue(all(it["is_organic_nid"] and it["is_valid_mso_nid"] for it in r_org["data"]))
        r_non = self.client.get("/api/kode-ellipse/records?nid_type=non_organic", headers=self.admin_hdr).json()
        self.assertTrue(all(not it["is_organic_nid"] and it["is_valid_mso_nid"] for it in r_non["data"]))
        self.assertTrue(any(it["resource_code"] == "E028" and it["exp_date"] is None for it in r_non["data"]))
        r_inv = self.client.get("/api/kode-ellipse/records?nid_type=invalid", headers=self.admin_hdr).json()
        self.assertTrue(any(it["nid"] == "NON-NID-ABCD12345678" and not it["is_valid_mso_nid"] for it in r_inv["data"]))

        # Canonical MasterKodeEllipse institute_code overrides stale D001 on BAKK -> D002
        r_bakk = self.client.get("/api/kode-ellipse/records?resource_code=BAKK&institute_code=D002", headers=self.admin_hdr).json()
        self.assertEqual(r_bakk["total"], 1)
        self.assertEqual(r_bakk["data"][0]["institute_code"], "D002")
        r_bakk_old = self.client.get("/api/kode-ellipse/records?resource_code=BAKK&institute_code=D001", headers=self.admin_hdr).json()
        self.assertEqual(r_bakk_old["total"], 0)

        # Soft-deleted parent's RiwayatSertifikasi excluded even when include_riwayat=true
        r_riw = self.client.get("/api/kode-ellipse/records?include_riwayat=true&resource_code=K002", headers=self.admin_hdr).json()
        self.assertEqual(r_riw["total"], 0)

        # Summary KPI tracks invalid_nid_count separately
        kpi = self.client.get("/api/kode-ellipse/summary", headers=self.admin_hdr).json()["kpi"]
        self.assertEqual(kpi["invalid_nid_count"], 1)
        self.assertEqual(kpi["organic_2letter_count"] + kpi["non_organic_count"] + kpi["invalid_nid_count"], kpi["total_with_code"])

        # Verify 10 MSO765 fields
        aa02 = next(it for it in r_org["data"] if it["resource_code"] == "AA02")
        self.assertEqual(aa02["resource_class"], "C")
        self.assertEqual(aa02["competency_level"], 4)
        self.assertEqual(aa02["effective_date"], 20250301)
        self.assertEqual(aa02["gained_date"], 20250301)
        self.assertEqual(aa02["exp_date"], 20280301)
        self.assertEqual(aa02["institute_code"], "D002")
        self.assertEqual(aa02["primary"], "N")

    def test_04_export_for_nps_and_formula_safety(self):
        r = self.client.get("/api/kode-ellipse/export-for-nps?sheet_mode=by_institute&include_missing=true&include_riwayat=true", headers=self.staff_hdr)
        self.assertEqual(r.status_code, 200)
        self.assertIn("For_NPS_", r.headers.get("content-disposition", ""))
        wb = openpyxl.load_workbook(io.BytesIO(r.content), data_only=True)
        self.assertIn("DJK", wb.sheetnames)
        self.assertIn("K3 & BNSP", wb.sheetnames)
        self.assertIn("K3 & BNSP (Bukan 2 Huruf)", wb.sheetnames)
        self.assertIn("Tidak ada NID", wb.sheetnames)
        self.assertIn("Tidak ada Resource Code", wb.sheetnames)

        # NON-NID-* MUST NOT appear in any MSO765 upload sheet
        for sn in ("DJK", "K3 & BNSP", "DJK (Bukan 2 Huruf)", "K3 & BNSP (Bukan 2 Huruf)"):
            if sn not in wb.sheetnames:
                continue
            nids = [str(row[0].value or "") for row in wb[sn].iter_rows(min_row=2)]
            self.assertFalse(any(n.startswith("NON-NID") for n in nids), f"NON-NID leaked into {sn}")

        # NON-NID-* MUST appear in 'Tidak ada NID'
        no_nid_vals = [str(row[1].value or "") for row in wb["Tidak ada NID"].iter_rows(min_row=2)]
        self.assertIn("NON-NID-ABCD12345678", no_nid_vals)

        # Canonical SSOT institute_code: BAKK must be in DJK with D002 (NOT K3 & BNSP)
        ws_djk = wb["DJK"]
        djk_rows = [list(c.value for c in row) for row in ws_djk.iter_rows(min_row=2)]
        bakk_rows = [row for row in djk_rows if row[2] == "BAKK"]
        self.assertEqual(len(bakk_rows), 1)
        self.assertEqual(bakk_rows[0][8], "D002")
        k3_codes = [row[2].value for row in wb["K3 & BNSP"].iter_rows(min_row=2)]
        self.assertNotIn("BAKK", k3_codes)

        # Duplicate exact 10-col MSO765 rows (DUP-A100-001 & DUP-A100-002) deduplicated to 1 row
        a100_rows = [row for row in djk_rows if row[2] == "A100"]
        self.assertEqual(len(a100_rows), 1)

        # Soft-deleted parent's RiwayatSertifikasi (K002) excluded from export
        self.assertFalse(any(row[2] == "K002" for row in djk_rows))

        headers = [c.value for c in next(ws_djk.iter_rows(min_row=1, max_row=1))]
        self.assertEqual(headers, [
            "NID", "RESOURCE CLASS", "RESOURCE CODE", "COMPETENCY LEVEL",
            "EFFECTIVE DATE", "GAINED DATE", "EXP DATE", "REQ TYPE", "INSTITUTE CODE", "PRIMARY",
        ])
        ws_miss = wb["Tidak ada Resource Code"]
        miss_titles = [row[0].value for row in ws_miss.iter_rows(min_row=2)]
        self.assertTrue(any(str(t).startswith("'=cmd|") for t in miss_titles if t))
        wb.close()

        # Verify q filter is honored on include_missing=true
        r_q = self.client.get("/api/kode-ellipse/export-for-nps?q=NO_MATCH_XYZ_999&include_missing=true", headers=self.staff_hdr)
        self.assertEqual(r_q.status_code, 200)
        wb_q = openpyxl.load_workbook(io.BytesIO(r_q.content), data_only=True)
        self.assertNotIn("Tidak ada Resource Code", wb_q.sheetnames)
        wb_q.close()

        # Verify summary exposes full used_codes list sorted by resource_code
        summary = self.client.get("/api/kode-ellipse/summary", headers=self.staff_hdr).json()
        used_codes = [c["resource_code"] for c in summary["filter_options"]["used_codes"]]
        self.assertIn("A100", used_codes)
        self.assertIn("BAKK", used_codes)
        self.assertEqual(used_codes, sorted(used_codes))

        # Verify multi-code filter works on both records and export (and omits 'Tidak ada Resource Code')
        r_multi = self.client.get("/api/kode-ellipse/records?resource_code=A100,BAKK", headers=self.staff_hdr).json()
        self.assertEqual({it["resource_code"] for it in r_multi["data"]}, {"A100", "BAKK"})

        r_exp_multi = self.client.get(
            "/api/kode-ellipse/export-for-nps?resource_code=A100,BAKK&include_missing=true",
            headers=self.staff_hdr,
        )
        self.assertEqual(r_exp_multi.status_code, 200)
        self.assertIn("A100_BAKK", r_exp_multi.headers.get("content-disposition", ""))
        wb_m = openpyxl.load_workbook(io.BytesIO(r_exp_multi.content), data_only=True)
        self.assertIn("DJK", wb_m.sheetnames)
        self.assertNotIn("Tidak ada Resource Code", wb_m.sheetnames)
        exported_codes = {row[2].value for row in wb_m["DJK"].iter_rows(min_row=2)}
        self.assertEqual(exported_codes, {"A100", "BAKK"})
        wb_m.close()

        # Verify filtered export by unit + year + status + nid_type
        r_exp_f = self.client.get(
            "/api/kode-ellipse/export-for-nps?unit_kerja=UP+Brantas&tahun=2026&status=ALWAYS_ACTIVE&nid_type=non_organic&include_missing=true",
            headers=self.staff_hdr,
        )
        self.assertEqual(r_exp_f.status_code, 200)
        cd = r_exp_f.headers.get("content-disposition", "")
        self.assertIn("For_NPS_", cd)
        self.assertIn("2026", cd)
        wb_f = openpyxl.load_workbook(io.BytesIO(r_exp_f.content), data_only=True)
        self.assertIn("K3 & BNSP (Bukan 2 Huruf)", wb_f.sheetnames)
        self.assertNotIn("DJK", wb_f.sheetnames)
        wb_f.close()

        # Verify unfiltered export keeps clean default filename For_NPS_MMYY.xlsx
        r_exp_all = self.client.get("/api/kode-ellipse/export-for-nps", headers=self.staff_hdr)
        self.assertEqual(r_exp_all.status_code, 200)
        self.assertRegex(r_exp_all.headers.get("content-disposition", ""), r"For_NPS_\d{4}\.xlsx")

    def test_05_catalog_upsert_and_missing_auto_suggest_assign(self):
        # Catalog CRUD
        rc_new = "TST99"
        r_add = self.client.post("/api/kode-ellipse/catalog", headers=self.admin_hdr, json={
            "resource_code": rc_new, "bidang_kode": "E", "judul_kompetensi": "Uji Kompetensi K3 Baru", "institute_code": "D001",
        })
        self.assertEqual(r_add.status_code, 201, r_add.text)
        r_cat = self.client.get(f"/api/kode-ellipse/catalog?q={rc_new}", headers=self.admin_hdr).json()
        self.assertEqual(r_cat["total"], 1)

        # Missing list + auto-suggest
        r_miss = self.client.get("/api/kode-ellipse/missing?q=Ahli+K3", headers=self.admin_hdr).json()
        target = next((it for it in r_miss["data"] if it["nomor_sertifikat"] == "MISS-ELL-001"), None)
        self.assertIsNotNone(target)
        self.assertIsNotNone(target["suggestion"])
        self.assertEqual(target["suggestion"]["suggested_code"], "E009")

        # Assign code
        r_asg = self.client.post("/api/kode-ellipse/assign", headers=self.staff_hdr, json={
            "assignments": [{"id_sertifikasi": target["id_sertifikasi"], "resource_code": "E009"}],
        })
        self.assertEqual(r_asg.status_code, 200, r_asg.text)
        self.assertEqual(r_asg.json()["updated_count"], 1)
        r_rec = self.client.get("/api/kode-ellipse/records?resource_code=E009", headers=self.admin_hdr).json()
        self.assertTrue(any(it["nomor_sertifikat"] == "MISS-ELL-001" and it["institute_code"] == "D001" for it in r_rec["data"]))

    def test_06_viewer_all_read_only_vs_viewer_self_only(self):
        # viewer_all CAN read all certificates, pelatihan, pegawai, riwayat, eksternal
        r_sert_all = self.client.get("/api/sertifikasi", headers=self.vall_hdr)
        self.assertEqual(r_sert_all.status_code, 200)
        self.assertTrue(any(x["id_pegawai"] == self.id_org_peg for x in r_sert_all.json()["data"]))

        r_lat_all = self.client.get("/api/pelatihan", headers=self.vall_hdr)
        self.assertEqual(r_lat_all.status_code, 200)
        self.assertTrue(any(x["id_pegawai"] == self.id_org_peg for x in r_lat_all.json()["data"]))

        r_peg_all = self.client.get("/api/pegawai", headers=self.vall_hdr)
        self.assertEqual(r_peg_all.status_code, 200)
        self.assertGreater(r_peg_all.json()["total"], 1)

        r_ext_all = self.client.get("/api/sertifikat-eksternal", headers=self.vall_hdr)
        self.assertEqual(r_ext_all.status_code, 200)
        self.assertGreaterEqual(r_ext_all.json()["total"], 1)

        # viewer_all CANNOT mutate, export, access kode ellipse, admin, ftp, audit, dashboard, or other's ZIP
        for method, path in [
            ("GET", "/api/dashboard/summary"),
            ("GET", "/api/kode-ellipse/summary"),
            ("GET", "/api/sertifikat-eksternal/export-excel"),
            ("GET", "/api/export/excel"),
            ("GET", "/api/audit-log"),
            ("GET", "/api/ftp-catalog/search?q=Budi"),
            ("GET", "/api/users"),
            ("POST", f"/api/pegawai/{self.id_org_peg}/download-zip"),
            ("DELETE", "/api/sertifikasi/1"),
        ]:
            resp = self.client.request(method, path, headers=self.vall_hdr)
            self.assertEqual(resp.status_code, 403, f"viewer_all should be forbidden on {method} {path}, got {resp.status_code}")

        # viewer (old role) MUST remain self-only!
        r_v_sert = self.client.get("/api/sertifikasi", headers=self.viewer_hdr)
        self.assertEqual(r_v_sert.status_code, 200)
        self.assertTrue(all(x["id_pegawai"] != self.id_org_peg for x in r_v_sert.json()["data"]))
        self.assertEqual(self.client.get(f"/api/pegawai/{self.id_org_peg}", headers=self.viewer_hdr).status_code, 403)
        self.assertEqual(self.client.get("/api/sertifikat-eksternal", headers=self.viewer_hdr).status_code, 403)

        # Admin can create a new viewer_all user cleanly
        r_new = self.client.post("/api/users", headers=self.admin_hdr, json={
            "nid": "8891999X", "fullname": "Akun Viewer All Baru", "email": "vallnew@plnnps.test",
            "monitoring_role": "viewer_all", "password": "StrongPass#2026",
        })
        self.assertEqual(r_new.status_code, 201, r_new.text)
        self.assertEqual(r_new.json()["data"]["monitoring_role"], "viewer_all")
        self.assertEqual(r_new.json()["data"]["reservasi_role"], "viewer")


if __name__ == "__main__":
    unittest.main()
