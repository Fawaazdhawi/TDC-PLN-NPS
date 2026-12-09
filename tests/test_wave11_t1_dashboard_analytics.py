# ============================================================================
# KATEGORI        : TESTING - WAVE 11 TRACK 1 (ANALITIK & EKSPOR 3-SHEET)
# FUNGSI          : Menguji analitik 7 hari/15 jam/tujuan tanpa N+1, ekspor Excel
#                   3-sheet aman formula, kategori_pemohon, dan kontrak UI dashboard.
# CARI            : [CARI: test wave 11 track 1, analitik 7 hari, Excel 3 sheet, kategori_pemohon, query budget]
# TITIK UBAH UTAMA: _login_headers, TestWave11T1DashboardAnalytics
# ============================================================================

"""
Test Suite Wave 11 — Track 1 (Dashboard Control Room):
- Analitik 7 hari (Senin-Minggu), distribusi 15 jam, purpose breakdown, & statistik per ruangan (0 N+1)
- Ekspor .xlsx 3-sheet korporat (Summary Analitik, Manajemen Ruangan, Log Lengkap Reservasi) + anti-formula + audit
- Preserved legacy _build_excel_workbook (Wave 5 compatibility)
- Kontrak kategori_pemohon & agenda_pic_instansi di CRUD, list_agenda (<=3 SQL), list_my_agendas, track, & signage/today
- Kontrak UI dashboard.html (Tombol .xlsx, 7-hari/keperluan, TV Smooth Scroll, AI default gemini & clear key, Tombol PDF Presensi)
"""

import io
import os
import re
import shutil
import subprocess
import sys
import unittest

import openpyxl
from sqlalchemy import event

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import tests._isolated_env  # noqa: F401,E402

from fastapi.testclient import TestClient  # noqa: E402
import main  # noqa: E402
from config.database import SessionLocal, engine  # noqa: E402
from config.timeutil import today_wib  # noqa: E402
from models import AuditLog  # noqa: E402
from models.tdc_reservasi import Agenda, PresensiPeserta, Room  # noqa: E402
from services.state_backend import get_state_backend  # noqa: E402

client = TestClient(main.app)


def _login_headers(nid: str = "8810001A", pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _read(rel_path: str) -> str:
    with open(os.path.join(ROOT, rel_path), encoding="utf-8") as fh:
        return fh.read()


# Suite pengujian Control Room Track 1: analitik 7 hari, Excel 3-sheet, dan kategori agenda
class TestWave11T1DashboardAnalytics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        get_state_backend().delete_prefix("rl:")
        cls.admin_hdr = _login_headers("8810001A")
        cls.viewer_hdr = _login_headers("9510004D")

    def _count_queries(self, fn):
        executed = []

        def before_cursor_execute(_conn, _cursor, statement, _parameters, _context, _executemany):
            executed.append(statement)

        event.listen(engine, "before_cursor_execute", before_cursor_execute)
        try:
            res = fn()
        finally:
            event.remove(engine, "before_cursor_execute", before_cursor_execute)
        return res, executed

    def test_01_analytics_7day_purpose_room_metrics_and_no_n1(self):
        # Anonim ditolak 401, viewer ditolak 403
        self.assertEqual(client.get("/api/dashboard/analytics").status_code, 401)
        self.assertEqual(client.get("/api/dashboard/analytics", headers=self.viewer_hdr).status_code, 403)

        created_ag_ids = []
        with SessionLocal() as db:
            rm = Room(
                room_nama="Ruang Uji Wave11 Analitik",
                room_kapasitas="30",
                room_lantai="2",
                room_kategori="Kelas & Auditorium",
            )
            db.add(rm)
            db.flush()
            rm_id = rm.room_id

            # Sabtu 2026-07-04 & Minggu 2026-07-05 + Senin 2026-07-06
            ag_sat = Agenda(
                agenda_kode="W11-T1-SAT",
                agenda_nama="Workshop Simulator Turbin Gas",
                agenda_detail="Praktikum operator",
                agenda_tempat=str(rm_id),
                room_id=rm_id,
                tgl_agenda="2026-07-04",
                tgl_selesai="2026-07-05",
                waktu="09:00",
                waktu_selesai="12:00",
                jenis_agenda=1,
                kategori_pemohon="INTERNAL",
                user_id=1,
            )
            ag_mon = Agenda(
                agenda_kode="W11-T1-MON",
                agenda_nama="Sertifikasi Kompetensi K3 Listrik",
                agenda_detail="Uji kompetensi resmi",
                agenda_tempat=str(rm_id),
                room_id=rm_id,
                tgl_agenda="2026-07-06",
                tgl_selesai="2026-07-06",
                waktu="18:00",
                waktu_selesai="20:00",
                jenis_agenda=0,
                kategori_pemohon="EKSTERNAL",
                agenda_pic_instansi="PT Mitra Energi",
                user_id=1,
            )
            ag_rej = Agenda(
                agenda_kode="W11-T1-REJ",
                agenda_nama="Rapat Koordinasi Ditolak",
                agenda_tempat=str(rm_id),
                room_id=rm_id,
                tgl_agenda="2026-07-06",
                tgl_selesai="2026-07-06",
                waktu="10:00",
                waktu_selesai="11:00",
                jenis_agenda=2,
                user_id=1,
            )
            db.add_all([ag_sat, ag_mon, ag_rej])
            db.flush()
            created_ag_ids = [ag_sat.agenda_id, ag_mon.agenda_id, ag_rej.agenda_id]

            db.add_all([
                PresensiPeserta(
                    agenda_id=ag_sat.agenda_id,
                    tgl_presensi="2026-07-04",
                    nama_lengkap="Peserta Analitik 1",
                    nid="8810001A",
                    nid_norm="8810001A",
                    is_eksternal=0,
                    unit_bidang="TDC",
                    email="p1@pln.co.id",
                    email_norm="p1@pln.co.id",
                    no_hp="08120000001",
                ),
                PresensiPeserta(
                    agenda_id=ag_sat.agenda_id,
                    tgl_presensi="2026-07-04",
                    nama_lengkap="Peserta Analitik 2",
                    nid="8810002B",
                    nid_norm="8810002B",
                    is_eksternal=0,
                    unit_bidang="TDC",
                    email="p2@pln.co.id",
                    email_norm="p2@pln.co.id",
                    no_hp="08120000002",
                ),
            ])
            db.commit()

        try:
            r, stmts = self._count_queries(
                lambda: client.get(
                    "/api/dashboard/analytics?start_date=2026-07-04&end_date=2026-07-07",
                    headers=self.admin_hdr,
                )
            )
            self.assertEqual(r.status_code, 200, r.text)
            domain_stmts = [s for s in stmts if "sys_security_state" not in s and "FROM users" not in s and "portal_user_access" not in s]
            self.assertLessEqual(len(domain_stmts), 5, f"Terlalu banyak domain SQL (N+1?): {domain_stmts}")

            data = r.json()["data"]
            self.assertEqual(len(data["heatmap"]["matrix"]), 5)
            self.assertEqual(len(data["heatmap"]["matrix"][0]), 11)

            day_dist = data["day_distribution"]
            self.assertEqual([d["day_name"] for d in day_dist], ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"])
            sat_entry = next(d for d in day_dist if d["day_name"] == "Sabtu")
            sun_entry = next(d for d in day_dist if d["day_name"] == "Minggu")
            self.assertGreaterEqual(sat_entry["booking_count"], 1)
            self.assertGreaterEqual(sun_entry["booking_count"], 1)

            hour_dist = data["hour_distribution"]
            self.assertEqual(len(hour_dist), 15)
            self.assertEqual(hour_dist[0]["hour_label"], "07:00")
            self.assertEqual(hour_dist[-1]["hour_label"], "21:00")
            h18 = next(h for h in hour_dist if h["hour_label"] == "18:00")
            self.assertGreaterEqual(h18["session_count"], 1)

            purp_map = {p["purpose"]: p for p in data["purpose_breakdown"]}
            self.assertGreaterEqual(purp_map["Workshop / Praktikum"]["count"], 1)
            self.assertGreaterEqual(purp_map["Sertifikasi / Asesmen"]["count"], 1)

            rm_stat = next((u for u in data["rooms_utilization"] if u["room_id"] == rm_id), None)
            self.assertIsNotNone(rm_stat)
            self.assertEqual(rm_stat["room_lantai"], "2")
            self.assertEqual(rm_stat["approved_count"], 1)
            self.assertEqual(rm_stat["pending_count"], 1)
            self.assertEqual(rm_stat["rejected_count"], 1)
            self.assertEqual(rm_stat["total_presensi_peserta"], 2)
            self.assertNotEqual(rm_stat["peak_hour_room"], "-")
            self.assertNotEqual(rm_stat["busiest_day_room"], "-")
            self.assertNotEqual(rm_stat["top_purpose"], "-")

            self.assertIn("busiest_day_all", data["insights"])
            self.assertIn("top_purpose", data["insights"])
            self.assertGreaterEqual(data["insights"]["total_presensi_peserta"], 2)
        finally:
            with SessionLocal() as db:
                db.query(PresensiPeserta).filter(PresensiPeserta.agenda_id.in_(created_ag_ids)).delete(synchronize_session=False)
                db.query(Agenda).filter(Agenda.agenda_id.in_(created_ag_ids)).delete(synchronize_session=False)
                db.query(Room).filter(Room.room_id == rm_id).delete()
                db.commit()

    def test_02_three_sheet_xlsx_export_formula_safe_audit_and_wave5_compat(self):
        # 1. RBAC
        self.assertEqual(client.get("/api/reservasi/rooms/export-excel").status_code, 401)
        self.assertEqual(client.get("/api/reservasi/rooms/export-excel", headers=self.viewer_hdr).status_code, 403)

        # 2. Seed agenda dengan payload formula injection berbahaya
        with SessionLocal() as db:
            rm = Room(room_nama="Ruang Ekspor Uji W11", room_kapasitas="25", room_lantai="3")
            db.add(rm)
            db.flush()
            ag = Agenda(
                agenda_kode="W11-XLSX-01",
                agenda_nama='=HYPERLINK("http://evil.invalid","Klik")',
                agenda_detail="+DetailFormula",
                agenda_tempat=str(rm.room_id),
                room_id=rm.room_id,
                tgl_agenda="2026-08-10",
                tgl_selesai="2026-08-10",
                waktu="08:00",
                waktu_selesai="12:00",
                agenda_pic_nama="@AdminEvil",
                agenda_pic_kontak="+628123456789",
                agenda_pic_email="pic@pln.co.id",
                agenda_pic_nid="-cmd",
                kategori_pemohon="EKSTERNAL",
                agenda_pic_instansi="PT Eksternal Jaya",
                estimasi_peserta=18,
                jenis_agenda=1,
                user_id=1,
            )
            db.add(ag)
            db.commit()
            rm_id, ag_id = rm.room_id, ag.agenda_id

        try:
            # 3. GET /api/reservasi/rooms/export-excel dengan filter
            r_exp = client.get(
                f"/api/reservasi/rooms/export-excel?start_date=2026-08-01&end_date=2026-08-31&room_id={rm_id}&status=approved",
                headers=self.admin_hdr,
            )
            self.assertEqual(r_exp.status_code, 200, r_exp.text)
            self.assertIn("spreadsheetml.sheet", r_exp.headers.get("content-type", ""))
            self.assertIn("attachment;", r_exp.headers.get("content-disposition", ""))

            wb = openpyxl.load_workbook(io.BytesIO(r_exp.content))
            self.assertEqual(wb.sheetnames, ["Summary Analitik", "Manajemen Ruangan", "Log Lengkap Reservasi"])

            ws3 = wb["Log Lengkap Reservasi"]
            headers = [ws3.cell(row=1, column=c).value for c in range(1, 22)]
            self.assertEqual(len(headers), 21)
            self.assertEqual(headers[5], "Kategori Pemohon")
            self.assertEqual(headers[19], "Realisasi Hadir")
            self.assertEqual(headers[20], "Status")

            self.assertIsInstance(ws3.cell(row=2, column=1).value, int)
            self.assertTrue(str(ws3.cell(row=2, column=4).value).startswith("'=HYPERLINK"))
            self.assertEqual(ws3.cell(row=2, column=5).value, "'+DetailFormula")
            self.assertEqual(ws3.cell(row=2, column=6).value, "EKSTERNAL")
            self.assertEqual(ws3.cell(row=2, column=14).value, "'@AdminEvil")
            self.assertEqual(ws3.cell(row=2, column=15).value, "'-CMD")
            self.assertEqual(ws3.cell(row=2, column=16).value, "PT Eksternal Jaya")
            self.assertIsInstance(ws3.cell(row=2, column=19).value, int)
            wb.close()

            # 4. Audit log tercatat
            with SessionLocal() as db:
                aud = (
                    db.query(AuditLog)
                    .filter(AuditLog.aksi == "EXPORT_LAPORAN_RUANGAN_XLSX")
                    .order_by(AuditLog.id_audit.desc())
                    .first()
                )
                self.assertIsNotNone(aud)

            # 5. POST & GET /api/excel/exporttoexcel memakai builder 3-sheet + audit
            r_post = client.post("/api/excel/exporttoexcel", headers=self.admin_hdr, json={})
            self.assertEqual(r_post.status_code, 200)
            wb_p = openpyxl.load_workbook(io.BytesIO(r_post.content))
            self.assertEqual(wb_p.sheetnames, ["Summary Analitik", "Manajemen Ruangan", "Log Lengkap Reservasi"])
            wb_p.close()

            r_get = client.get("/api/excel/exporttoexcel", headers=self.admin_hdr)
            self.assertEqual(r_get.status_code, 200)
            wb_g = openpyxl.load_workbook(io.BytesIO(r_get.content))
            self.assertEqual(wb_g.sheetnames, ["Summary Analitik", "Manajemen Ruangan", "Log Lengkap Reservasi"])
            wb_g.close()

            # 6. Legacy _build_excel_workbook tetap utuh untuk Wave 5
            from controllers.reservasi.agenda_controller import _build_excel_workbook

            wb_leg = _build_excel_workbook([{"agenda_id": 1, "agenda_nama": "Legacy", "agenda_tempat": "1"}], {"1": "Ruang 1"})
            buf = io.BytesIO()
            wb_leg.save(buf)
            wb_leg.close()
            wb_l2 = openpyxl.load_workbook(io.BytesIO(buf.getvalue()))
            self.assertIn("Daftar Reservasi TDC", wb_l2.sheetnames)
            wb_l2.close()
        finally:
            with SessionLocal() as db:
                db.query(Agenda).filter(Agenda.agenda_id == ag_id).delete()
                db.query(Room).filter(Room.room_id == rm_id).delete()
                db.commit()

    def test_03_kategori_pemohon_crud_serializers_signage_and_query_budget(self):
        today_s = today_wib().isoformat()
        with SessionLocal() as db:
            rm = Room(room_nama="Ruang Uji Kategori W11", room_kapasitas="20")
            db.add(rm)
            db.commit()
            db.refresh(rm)
            rm_id = rm.room_id

        r_save = client.post(
            "/api/agenda/save",
            headers=self.admin_hdr,
            json={
                "agenda_nama": "Diklat Mitra Eksternal W11",
                "agenda_tempat": str(rm_id),
                "tgl_agenda": today_s,
                "tgl_selesai": today_s,
                "waktu": "09:00",
                "waktu_selesai": "11:00",
                "agenda_pic_nama": "Siti Mitra",
                "agenda_pic_kontak": "08123456000",
                "agenda_pic_email": "siti.mitra@mitra.co.id",
                "kategori_pemohon": "eksternal",
                "agenda_pic_instansi": "PT Mitra Pembangkitan",
                "jenis_agenda": 1,
            },
        )
        self.assertEqual(r_save.status_code, 200, r_save.text)
        body_save = r_save.json()
        self.assertTrue(body_save["status"], body_save)
        d_save = body_save["data"]
        aid = d_save["agenda_id"]
        kode = d_save["agenda_kode"]
        self.assertEqual(d_save["kategori_pemohon"], "EKSTERNAL")
        self.assertEqual(d_save["agenda_pic_instansi"], "PT Mitra Pembangkitan")

        try:
            # list_agenda <= 3 domain SQL queries + mengembalikan kategori_pemohon & agenda_pic_instansi
            r_list, stmts = self._count_queries(lambda: client.get(f"/api/agenda?page=1&limit=20&room_id={rm_id}", headers=self.admin_hdr))
            self.assertEqual(r_list.status_code, 200)
            domain_stmts = [s for s in stmts if "sys_security_state" not in s]
            self.assertLessEqual(len(domain_stmts), 3, f"list_agenda SQL overflow: {domain_stmts}")
            row = next((x for x in r_list.json()["data"] if x["agenda_id"] == aid), None)
            self.assertIsNotNone(row)
            self.assertEqual(row["kategori_pemohon"], "EKSTERNAL")
            self.assertEqual(row["agenda_pic_instansi"], "PT Mitra Pembangkitan")

            # list_my_agendas & track_agenda
            r_my = client.get("/api/agenda/my", headers=self.admin_hdr)
            self.assertEqual(r_my.status_code, 200)
            my_row = next((x for x in r_my.json()["data"] if x["agenda_id"] == aid), None)
            self.assertIsNotNone(my_row)
            self.assertEqual(my_row["kategori_pemohon"], "EKSTERNAL")
            self.assertEqual(my_row["agenda_pic_instansi"], "PT Mitra Pembangkitan")

            r_trk = client.get("/api/agenda/track", params={"query": kode}, headers=self.admin_hdr)
            self.assertEqual(r_trk.status_code, 200)
            trk_row = next((x for x in r_trk.json()["data"] if x["agenda_id"] == aid), None)
            self.assertIsNotNone(trk_row)
            self.assertEqual(trk_row["kategori_pemohon"], "EKSTERNAL")
            self.assertEqual(trk_row["agenda_pic_instansi"], "PT Mitra Pembangkitan")

            # signage/today mengembalikan kategori_pemohon tanpa membocorkan PII
            r_sig = client.get("/api/reservasi/signage/today", headers=self.admin_hdr)
            self.assertEqual(r_sig.status_code, 200)
            sig_row = next((x for x in r_sig.json()["items"] if x["agenda_id"] == aid), None)
            self.assertIsNotNone(sig_row)
            self.assertEqual(sig_row["kategori_pemohon"], "EKSTERNAL")
            self.assertEqual(sig_row["agenda_pic_instansi"], "PT Mitra Pembangkitan")
            for forbidden in ("agenda_pic_kontak", "agenda_pic_email", "agenda_pic_nid"):
                self.assertNotIn(forbidden, sig_row)

            # update_agenda mengubah ke INTERNAL
            r_upd = client.put(
                f"/api/agenda/update/{aid}",
                headers=self.admin_hdr,
                json={"kategori_pemohon": "INTERNAL", "agenda_pic_instansi": "Divisi TDC"},
            )
            self.assertEqual(r_upd.status_code, 200)
            self.assertEqual(r_upd.json()["kategori_pemohon"], "INTERNAL")
            self.assertEqual(r_upd.json()["agenda_pic_instansi"], "Divisi TDC")
        finally:
            client.delete(f"/api/agenda/delete/{aid}?force=1", headers=self.admin_hdr)
            with SessionLocal() as db:
                db.query(Room).filter(Room.room_id == rm_id).delete()
                db.commit()

    def test_04_dashboard_html_ui_contracts_and_security_hygiene(self):
        dash_src = _read("views/reservasi/dashboard.html")

        # 1. Tombol export xlsx, filter periode, widget 7 hari & keperluan, chip favorit
        self.assertIn("Unduh Laporan Ruangan (.xlsx)", dash_src)
        self.assertIn("/api/reservasi/rooms/export-excel", dash_src)
        self.assertIn("Distribusi Pemakaian 7 Hari", dash_src)
        self.assertIn("Keperluan Pemakaian Ruangan", dash_src)
        self.assertIn("Jam Favorit:", dash_src)
        self.assertIn("Hari Favorit:", dash_src)
        self.assertIn("analyticsPeriodOptions", dash_src)

        # 2. TV Signage Smooth Scroll + toggle paginasi 12/hal
        self.assertIn("tvDisplayMode", dash_src)
        self.assertIn("tvSignageBody", dash_src)
        self.assertIn("requestAnimationFrame", dash_src)
        self.assertIn("tvPerPage: 12", dash_src)
        self.assertIn("overflow-y: auto;", dash_src)

        # 3. Agenda kategori_pemohon + instansi
        self.assertIn("agendaForm.kategori_pemohon", dash_src)
        self.assertIn("agendaForm.agenda_pic_instansi", dash_src)

        # 4. AI settings default gemini + clear override key
        self.assertIn("d.ai_provider || 'gemini'", dash_src)
        self.assertIn("Hapus Override API Key", dash_src)
        self.assertIn("clear_ai_api_key: true", dash_src)

        # 5. Tombol Unduh Daftar Hadir (PDF) di .prs-handoff-bar
        self.assertIn("Unduh Daftar Hadir (PDF)", dash_src)
        self.assertIn("/export-pdf", dash_src)

        # 6. Zero CDN URL & zero CSS gradient
        self.assertIsNone(re.search(r"https?://(cdn|fonts|cdnjs|unpkg)", dash_src))
        self.assertIsNone(re.search(r"(linear|radial|conic)-gradient", dash_src))

        # 7. Node vm.Script syntax check pada semua inline <script>
        node = shutil.which("node")
        if node:
            vm_check = (
                "const fs=require('fs'),vm=require('vm');"
                "const h=fs.readFileSync('views/reservasi/dashboard.html','utf8');"
                "const m=[...h.matchAll(/<script(?![^>]*src=)[^>]*>([\\s\\S]*?)<\\/script>/g)];"
                "if(!m.length) process.exit(1);"
                "m.forEach((x,i)=>new vm.Script(x[1],{filename:'dash_'+i+'.js'}));"
            )
            res = subprocess.run([node, "-e", vm_check], cwd=ROOT, capture_output=True, text=True, timeout=30)
            self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
