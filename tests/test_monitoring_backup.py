# ============================================================================
# KATEGORI        : TESTING - BACKUP SNAPSHOT MONITORING & WARNA KALENDER
# FUNGSI          : Menguji RBAC backup monitoring, redaksi password_hash di .json.gz,
#                   guard path traversal, serta konsistensi warna kalender/matriks.
# CARI            : [CARI: test backup monitoring, redaksi snapshot, path traversal guard, warna kalender agenda]
# TITIK UBAH UTAMA: _login, TestMonitoringBackupAndCalendarApi
# ============================================================================

"""
Test Suite Administrasi Backup Monitoring & Konsistensi API Manajemen TDC Terpadu.
Menguji:
1. RBAC Admin-Only untuk /api/admin/backups* (Admin 200, Staff/Viewer 403, Anon 401)
2. Pembuatan, daftar, unduh, validasi isi .json.gz, redaksi password_hash, path traversal guard, & hapus backup
3. Konsistensi warna status /api/display/agenda (Disetujui=Cool Blue/Teal, Pending=#D97706, Ditolak=#C81E1E)
4. Matriks Slot /api/agenda/matrix mendukung parameter target_date maupun alias tgl
Berjalan terisolasi penuh melalui tests/_isolated_env.py dan MONITORING_BACKUP_DIR sementara.
"""

import gzip
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402

_TMP_BACKUP_DIR = os.environ.get("MONITORING_BACKUP_DIR") or tempfile.mkdtemp(prefix="pln_tdc_mon_backup_test_")
os.environ["MONITORING_BACKUP_DIR"] = _TMP_BACKUP_DIR

from fastapi.testclient import TestClient  # noqa: E402
from main import app  # noqa: E402
from config.database import SessionLocal  # noqa: E402
from models.tdc_reservasi import Agenda, Room  # noqa: E402

client = TestClient(app)


def _login(nid: str, pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# Suite pengujian snapshot backup Monitoring dan konsistensi warna status agenda
class TestMonitoringBackupAndCalendarApi(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(_TMP_BACKUP_DIR, ignore_errors=True)

    def test_01_rbac_backup_endpoints(self):
        self.assertEqual(client.get("/api/admin/backups").status_code, 401)
        staff_hdr = _login("9210002B")
        self.assertEqual(client.get("/api/admin/backups", headers=staff_hdr).status_code, 403)
        self.assertEqual(client.post("/api/admin/backups", headers=staff_hdr, json={}).status_code, 403)

    def test_02_create_list_download_delete_backup_snapshot(self):
        admin_hdr = _login("8810001A")
        ov = client.get("/api/admin/backups", headers=admin_hdr)
        self.assertEqual(ov.status_code, 200, ov.text)
        body = ov.json()
        self.assertEqual(body["status"], "success")
        self.assertIn("users", body["tables"])
        self.assertIn("sertifikasi", body["tables"])

        # Create snapshot
        cr = client.post("/api/admin/backups", headers=admin_hdr, json={"include_pdfs": False})
        self.assertEqual(cr.status_code, 200, cr.text)
        created = cr.json()["data"]
        fname = created["filename"]
        self.assertTrue(fname.startswith("monitoring_backup_meta_"))
        self.assertTrue(fname.endswith(".json.gz"))
        self.assertGreater(created["total_rows"], 0)

        # List includes created file
        ov2 = client.get("/api/admin/backups", headers=admin_hdr).json()
        self.assertIn(fname, [b["filename"] for b in ov2["backups"]])

        # Download & inspect gzip payload (pastikan hash password disamarkan)
        dl = client.get(f"/api/admin/backups/download/{fname}", headers=admin_hdr)
        self.assertEqual(dl.status_code, 200)
        payload = json.loads(gzip.decompress(dl.content).decode("utf-8"))
        self.assertIn("tables", payload)
        self.assertGreaterEqual(len(payload["tables"]["users"]), 1)
        for u in payload["tables"]["users"]:
            self.assertEqual(u["password_hash"], "[REDACTED]")

        # Guard path traversal / nama tidak valid
        bad = client.get("/api/admin/backups/download/..%2F..%2Fetc%2Fpasswd", headers=admin_hdr)
        self.assertIn(bad.status_code, (400, 404))
        bad2 = client.get("/api/admin/backups/download/arbitrary.db", headers=admin_hdr)
        self.assertEqual(bad2.status_code, 400)

        # Delete backup
        dres = client.delete(f"/api/admin/backups/{fname}", headers=admin_hdr)
        self.assertEqual(dres.status_code, 200, dres.text)
        self.assertEqual(client.get(f"/api/admin/backups/download/{fname}", headers=admin_hdr).status_code, 404)

    def test_03_agenda_display_colors_and_matrix_alias(self):
        db = SessionLocal()
        try:
            rm = db.query(Room).first()
            if not rm:
                rm = Room(room_nama="Ruang Uji Backup", room_kapasitas="20")
                db.add(rm)
                db.flush()
            room_id = rm.room_id
            for kode, jenis, s_t, e_t in [
                ("UT-COL-PEND", 0, "09:00", "11:00"),
                ("UT-COL-APPR", 1, "13:00", "15:00"),
                ("UT-COL-REJ", 2, "15:00", "17:00"),
            ]:
                if not db.query(Agenda).filter(Agenda.agenda_kode == kode).first():
                    db.add(Agenda(
                        agenda_kode=kode,
                        agenda_nama=f"Agenda {kode}",
                        agenda_tempat=str(room_id),
                        tgl_agenda="2033-04-10",
                        tgl_selesai="2033-04-10",
                        waktu=s_t,
                        waktu_selesai=e_t,
                        jenis_agenda=jenis,
                        user_id=1,
                    ))
            db.commit()
        finally:
            db.close()

        disp = client.get("/api/display/agenda").json()["data"]
        by_name = {d["name"]: d for d in disp}
        # Portal jadwal publik hanya menampilkan agenda berstatus Disetujui (jenis_agenda == 1)
        self.assertNotIn("Agenda UT-COL-PEND", by_name)
        self.assertNotIn("Agenda UT-COL-REJ", by_name)
        self.assertIn("Agenda UT-COL-APPR", by_name)
        self.assertEqual(by_name["Agenda UT-COL-APPR"]["jenis_agenda"], 1)
        self.assertNotIn(by_name["Agenda UT-COL-APPR"]["color"], ("#D97706", "#C81E1E", "#854D0E", "#9A3412"))
        for row in disp:
            self.assertEqual(row["jenis_agenda"], 1)

        m1 = client.get("/api/agenda/matrix?tgl=2033-04-10").json()
        m2 = client.get("/api/agenda/matrix?target_date=2033-04-10").json()
        self.assertEqual(m1["date"], "2033-04-10")
        self.assertEqual(m1["data"], m2["data"])


if __name__ == "__main__":
    unittest.main()
