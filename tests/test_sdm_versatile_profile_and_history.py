"""
Hermetic Tests for:
1. Versatile SDM Sync (.xlsx, multi-sheet .xlsm, custom arbitrary headers, pegawai.xls, no fake emails).
2. Manual email entry & Tambah Pengguna seamlessly attaching email to existing Master SDM pegawai.
3. Self-service Profile Change Request (email, nama, NID/username) for ALL roles + Admin approval/rejection.
4. Daftar Reservasi Saya full history (pending, approved, rejected, soft-cancelled jenis_agenda=3, & audit_log recovery).
"""

import io
import os
import unittest
from datetime import timedelta

import openpyxl
from fastapi.testclient import TestClient

import tests._isolated_env  # noqa: F401, E402
from config.database import SessionLocal, ensure_tables_and_seed  # noqa: E402
from config.timeutil import today_wib  # noqa: E402
from main import app  # noqa: E402
from models import AuditLog, KodeJabatan, Pegawai, ProfileChangeRequest, User  # noqa: E402
from models.tdc_reservasi import Agenda, Room  # noqa: E402
from services.ellipse_sync_service import read_sdm_best_sheet_rows  # noqa: E402
from services.nid_utils import is_placeholder_email  # noqa: E402

client = TestClient(app)


def _make_workbook_bytes(sheets: dict) -> bytes:
    wb = openpyxl.Workbook()
    first = True
    for sname, rows in sheets.items():
        ws = wb.active if first else wb.create_sheet(title=sname)
        ws.title = sname
        first = False
        for r in rows:
            ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class TestSdmVersatileProfileAndHistory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ensure_tables_and_seed()
        r_admin = client.post("/api/auth/login", json={"nid": "8810001A", "password": "pln12345"})
        assert r_admin.status_code == 200, r_admin.text
        cls.admin_hdr = {"Authorization": f"Bearer {r_admin.json()['access_token']}"}

        r_viewer = client.post("/api/auth/login", json={"nid": "9510004D", "password": "pln12345"})
        assert r_viewer.status_code == 200, r_viewer.text
        cls.viewer_hdr = {"Authorization": f"Bearer {r_viewer.json()['access_token']}"}

        db = SessionLocal()
        try:
            rm = db.query(Room).order_by(Room.room_id.asc()).first()
            if not rm:
                rm = Room(room_nama="Ruang Test Versatile", room_kapasitas="20", room_lantai="1")
                db.add(rm)
                db.commit()
                db.refresh(rm)
            cls.room_id = rm.room_id
            cls.room_nama = rm.room_nama
            jab = db.query(KodeJabatan).order_by(KodeJabatan.id_jabatan.asc()).first()
            cls.id_jabatan = jab.id_jabatan
        finally:
            db.close()

    def test_01_versatile_sdm_multi_sheet_xlsm_and_custom_headers_no_fake_email(self):
        # Multi-sheet workbook: sheet 1 adalah DASHBOARD, data sebenarnya di DATABASE
        xlsm_bytes = _make_workbook_bytes({
            "DASHBOARD": [["HR ENGINE"], ["TOTAL PEGAWAI", 2]],
            "DATABASE": [
                ["NID", "NAMA", "UNIT KERJA", "STATUS", "KDJABATAN", "JABATAN", "JENJANG JABATAN", "DIREKTORAT/SATUAN", "UNIT ELLIPSE"],
                ["9901001V", "Andi Pratama Wijaya", "PLTU TEST", "ORGANIK", "KPB10001", "OPERATOR TURBIN", "G2", "O&M", "UP PAITON"],
            ],
        })
        r_sync = client.post(
            "/api/pegawai/sync-sdm?dry_run=false",
            headers=self.admin_hdr,
            files={"file": ("Master_31Okt.xlsm", xlsm_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(r_sync.status_code, 200, r_sync.text)
        body = r_sync.json()
        self.assertEqual(body["detected_sheet"], "DATABASE")
        self.assertEqual(body["added_count"], 1)
        self.assertEqual(body["added"][0]["email_korporat"], "9901001V@pln-npservices.com")

        # Pastikan di DB tersimpan email bawaan <UPPERCASE_NID>@pln-npservices.com
        db = SessionLocal()
        try:
            p = db.query(Pegawai).filter(Pegawai.nid == "9901001V").first()
            self.assertIsNotNone(p)
            self.assertEqual(p.email_korporat, "9901001V@pln-npservices.com")
            self.assertEqual(p.unit_kerja, "UP PAITON")
        finally:
            db.close()

        # Custom arbitrary headers (bukan template Ellipse maupun pegawai.xls)
        custom_xlsx = _make_workbook_bytes({
            "Daftar Staf Baru": [
                ["Laporan Daftar Karyawan Terbaru"],
                [],
                ["No Induk", "Nama Karyawan", "Posisi Kerja", "Unit Organisasi", "Surel"],
                ["9901002V", "Bima Saputra", "TEKNISI LISTRIK", "UP GRESIK", ""],
                ["9901001V", "Andi Pratama Wijaya", "SUPERVISOR TURBIN", "UP REMBANG", "andi.wijaya@example.com"],
            ],
        })
        r_cust = client.post(
            "/api/pegawai/sync-sdm?dry_run=false",
            headers=self.admin_hdr,
            files={"file": ("data_acak_hr.xlsx", custom_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(r_cust.status_code, 200, r_cust.text)
        cb = r_cust.json()
        self.assertEqual(cb["detected_sheet"], "Daftar Staf Baru")
        self.assertEqual(cb["header_row"], 3)
        self.assertEqual(cb["added_count"], 1)
        self.assertEqual(cb["mutated_count"], 1)
        self.assertEqual(cb["added"][0]["email_korporat"], "9901002V@pln-npservices.com")

        db = SessionLocal()
        try:
            p1 = db.query(Pegawai).filter(Pegawai.nid == "9901001V").first()
            p2 = db.query(Pegawai).filter(Pegawai.nid == "9901002V").first()
            self.assertEqual(p1.unit_kerja, "UP REMBANG")
            self.assertEqual(p1.email_korporat, "andi.wijaya@example.com")
            self.assertEqual(p2.email_korporat, "9901002V@pln-npservices.com")
        finally:
            db.close()

    def test_02_downloads_real_files_parse_read_only(self):
        xlsm_path = os.path.expanduser(
            "~/Downloads/Data Master_V9 (database)_31 Oktober 2026_submit Talenta R1_publish.xlsm"
        )
        xls_path = os.path.expanduser("~/Downloads/pegawai.xls")
        if os.path.exists(xlsm_path):
            raw = open(xlsm_path, "rb").read()
            rows, meta = read_sdm_best_sheet_rows(raw, os.path.basename(xlsm_path))
            self.assertEqual(meta["detected_sheet"], "DATABASE")
            self.assertEqual(meta["detected_format"], "xlsm")
            self.assertGreater(len(rows), 4000)
        if os.path.exists(xls_path):
            raw = open(xls_path, "rb").read()
            rows, meta = read_sdm_best_sheet_rows(raw, os.path.basename(xls_path))
            self.assertEqual(meta["detected_format"], "xls")
            self.assertGreater(len(rows), 5000)

    def test_03_manual_email_on_create_pegawai_and_add_user(self):
        # Tambah pegawai tanpa email -> sukses & placeholder internal
        r_peg = client.post(
            "/api/pegawai",
            headers=self.admin_hdr,
            json={
                "nid": "9902001M",
                "nama_lengkap": "Citra Kirana Dewi",
                "id_jabatan": self.id_jabatan,
                "email_korporat": "",
                "unit_kerja": "Divisi TDC",
            },
        )
        self.assertEqual(r_peg.status_code, 201, r_peg.text)

        # Tambah pengguna untuk pegawai yang sudah ada di Master SDM dengan email manual -> langsung tersimpan
        r_usr = client.post(
            "/api/users",
            headers=self.admin_hdr,
            json={
                "nid": "9902001M",
                "fullname": "Citra Kirana Dewi",
                "email": "citra.manual@pln-npservices.com",
                "role": "viewer",
                "password": "PasswordKuat99!",
            },
        )
        self.assertEqual(r_usr.status_code, 201, r_usr.text)
        self.assertEqual(r_usr.json()["data"]["email"], "citra.manual@pln-npservices.com")

        # Via Control Room /api/user/save untuk pegawai tanpa email (9901002V dari test_01)
        r_tdc = client.post(
            "/api/user/save",
            headers=self.admin_hdr,
            json={
                "nid": "9901002V",
                "fullname": "Bima Saputra",
                "email": "bima.manual@pln-npservices.com",
                "password": "PasswordKuat99!",
                "monitoring_role": "viewer",
                "reservasi_role": "viewer",
            },
        )
        self.assertEqual(r_tdc.status_code, 200, r_tdc.text)

        db = SessionLocal()
        try:
            p2 = db.query(Pegawai).filter(Pegawai.nid == "9901002V").first()
            self.assertEqual(p2.email_korporat, "bima.manual@pln-npservices.com")
        finally:
            db.close()

    def test_04_self_service_profile_change_request_and_admin_approval(self):
        # Buat viewer uji tanpa email dulu
        r_u = client.post(
            "/api/users",
            headers=self.admin_hdr,
            json={
                "nid": "9903001P",
                "fullname": "Dina Viewer Awal",
                "email": "",
                "role": "viewer",
                "password": "PasswordKuat99!",
            },
        )
        self.assertEqual(r_u.status_code, 201, r_u.text)
        self.assertEqual(r_u.json()["data"]["email"], "9903001P@pln-npservices.com")

        r_log = client.post("/api/auth/login", json={"nid": "9903001P", "password": "PasswordKuat99!"})
        self.assertEqual(r_log.status_code, 200, r_log.text)
        self.assertEqual(r_log.json()["user"]["email"], "9903001P@pln-npservices.com")
        v_hdr = {"Authorization": f"Bearer {r_log.json()['access_token']}"}

        # Viewer mengajukan perubahan Email + Nama + NID/username sendiri
        r_req = client.post(
            "/api/auth/profile-change-requests",
            headers=v_hdr,
            json={
                "requested_email": "dina.pribadi@gmail.com",
                "requested_nama": "Dina Viewer Baru",
                "requested_nid": "9903002P",
                "alasan": "Kaitkan email pribadi & perbarui NID",
            },
        )
        self.assertEqual(r_req.status_code, 200, r_req.text)
        req_id = r_req.json()["data"]["id"]
        self.assertEqual(r_req.json()["data"]["status"], "pending")

        # Viewer tidak boleh menyetujui sendiri
        r_forbid = client.post(f"/api/users/profile-requests/{req_id}/approve", headers=v_hdr, json={})
        self.assertEqual(r_forbid.status_code, 403)

        # Admin menyetujui perubahan profil
        r_app = client.post(
            f"/api/users/profile-requests/{req_id}/approve",
            headers=self.admin_hdr,
            json={"catatan": "Sesuai data HR"},
        )
        self.assertEqual(r_app.status_code, 200, r_app.text)

        # Verifikasi perubahan langsung aktif di Pegawai & User
        db = SessionLocal()
        try:
            u = db.query(User).filter(User.username_nid == "9903002P").first()
            p = db.query(Pegawai).filter(Pegawai.nid == "9903002P").first()
            pr = db.query(ProfileChangeRequest).filter(ProfileChangeRequest.id == req_id).first()
            self.assertIsNotNone(u)
            self.assertIsNotNone(p)
            self.assertEqual(p.nama_lengkap, "Dina Viewer Baru")
            self.assertEqual(p.email_korporat, "dina.pribadi@gmail.com")
            self.assertEqual(pr.status, "approved")
        finally:
            db.close()

        # Login dengan NID baru berhasil
        r_log2 = client.post("/api/auth/login", json={"nid": "9903002P", "password": "PasswordKuat99!"})
        self.assertEqual(r_log2.status_code, 200, r_log2.text)
        self.assertEqual(r_log2.json()["user"]["email"], "dina.pribadi@gmail.com")

    def test_05_my_bookings_soft_cancel_and_audit_recovery(self):
        tomorrow = (today_wib() + timedelta(days=3)).isoformat()
        # 1) Viewer buat reservasi #1 lalu batalkan via PUT /api/agenda/cancel/{id}
        r1 = client.post(
            "/api/home/agenda/save",
            headers=self.viewer_hdr,
            json={
                "agenda_nama": "Rapat Uji Riwayat Soft Cancel",
                "agenda_tempat": self.room_id,
                "tgl_agenda": tomorrow,
                "tgl_selesai": tomorrow,
                "waktu": "09:00",
                "waktu_selesai": "11:00",
                "agenda_pic_nama": "Viewer Test",
                "agenda_pic_kontak": "081234567890",
                "agenda_pic_email": "viewer.riwayat@pln.co.id",
            },
        )
        self.assertEqual(r1.status_code, 200, r1.text)
        self.assertTrue(r1.json()["status"], r1.text)
        aid1 = r1.json()["data"]["agenda_id"]
        kode1 = r1.json()["data"]["agenda_kode"]

        r_cancel = client.put(f"/api/agenda/cancel/{aid1}", headers=self.viewer_hdr)
        self.assertEqual(r_cancel.status_code, 200, r_cancel.text)

        # Slot langsung kosong lagi dan bisa dibooking ulang
        r_avail = client.get(
            f"/api/agenda/check-availability?room_id={self.room_id}&tgl_agenda={tomorrow}&waktu=09:00&waktu_selesai=11:00"
        )
        self.assertTrue(r_avail.json()["available"])

        # 2) Viewer buat reservasi #2 lalu batalkan via legacy DELETE /api/agenda/delete/{id} -> tetap soft-cancel
        r2 = client.post(
            "/api/home/agenda/save",
            headers=self.viewer_hdr,
            json={
                "agenda_nama": "Rapat Uji Delete Soft Cancel",
                "agenda_tempat": self.room_id,
                "tgl_agenda": tomorrow,
                "tgl_selesai": tomorrow,
                "waktu": "13:00",
                "waktu_selesai": "15:00",
                "agenda_pic_nama": "Viewer Test",
                "agenda_pic_kontak": "081234567890",
                "agenda_pic_email": "viewer.riwayat@pln.co.id",
            },
        )
        self.assertEqual(r2.status_code, 200, r2.text)
        aid2 = r2.json()["data"]["agenda_id"]
        kode2 = r2.json()["data"]["agenda_kode"]
        r_del_legacy = client.delete(f"/api/agenda/delete/{aid2}", headers=self.viewer_hdr)
        self.assertEqual(r_del_legacy.status_code, 200, r_del_legacy.text)

        # 3) Viewer buat reservasi #3 lalu Admin hard-delete -> GET /api/agenda/my tetap pulihkan dari audit_log
        r3 = client.post(
            "/api/home/agenda/save",
            headers=self.viewer_hdr,
            json={
                "agenda_nama": "Testing Recovery Audit",
                "agenda_tempat": self.room_id,
                "tgl_agenda": tomorrow,
                "tgl_selesai": tomorrow,
                "waktu": "15:30",
                "waktu_selesai": "16:30",
                "agenda_pic_nama": "Viewer Test",
                "agenda_pic_kontak": "081234567890",
                "agenda_pic_email": "viewer.riwayat@pln.co.id",
            },
        )
        self.assertEqual(r3.status_code, 200, r3.text)
        aid3 = r3.json()["data"]["agenda_id"]
        kode3 = r3.json()["data"]["agenda_kode"]
        r_adm_del = client.delete(f"/api/agenda/delete/{aid3}?force=1", headers=self.admin_hdr)
        self.assertEqual(r_adm_del.status_code, 200, r_adm_del.text)

        r_my = client.get("/api/agenda/my", headers=self.viewer_hdr)
        self.assertEqual(r_my.status_code, 200, r_my.text)
        my_data = r_my.json()["data"]
        by_code = {row["agenda_kode"]: row for row in my_data}

        self.assertIn(kode1, by_code)
        self.assertEqual(by_code[kode1]["jenis_agenda"], 3)
        self.assertEqual(by_code[kode1]["status_label"], "Dibatalkan")

        self.assertIn(kode2, by_code)
        self.assertEqual(by_code[kode2]["jenis_agenda"], 3)
        self.assertEqual(by_code[kode2]["status_label"], "Dibatalkan")

        self.assertIn(kode3, by_code)
        self.assertTrue(by_code[kode3]["is_archived_history"])
        self.assertEqual(by_code[kode3]["jenis_agenda"], 3)
        self.assertEqual(by_code[kode3]["status_label"], "Dibatalkan")
        self.assertGreaterEqual(r_my.json()["counts"]["cancelled"], 3)


if __name__ == "__main__":
    unittest.main()
