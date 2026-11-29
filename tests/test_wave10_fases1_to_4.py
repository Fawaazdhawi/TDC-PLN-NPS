# ============================================================================
# KATEGORI        : TESTING - WAVE 10 FASE 1-4 (CMS, MOBILE, KONTAK & TV SIGNAGE)
# FUNGSI          : Menguji pelacakan aset vendor, responsivitas mobile verify/presensi,
#                   CMS direktori kontak 01-04, serta endpoint TV signage hari ini.
# CARI            : [CARI: test wave 10, vendor purify, CMS kontak 01-04, TV signage today, mobile verify]
# TITIK UBAH UTAMA: _login_headers, TestWave10Fases1To4
# ============================================================================

"""
Test Suite Wave 10 (Fase 1 - Fase 4):
- Fase 1: Aset vendor (`purify.min.js`, `fonts.css`), `.gitignore`, & `/api/home/pages`
- Fase 2: Responsivitas mobile `/verify/cert/{token}` & `/presensi/{token}`
- Fase 3: CMS Direktori Kontak 01-04 (`POST /api/settings/save`, `GET /api/setting`, validasi URL/WA, RBAC, Audit)
- Fase 4: Mode Layar TV Signage (`GET /api/reservasi/signage/today`, RBAC, filter multi-hari, anti-PII, anti-N+1)
"""

import os
import subprocess
import sys
import unittest
from datetime import timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import tests._isolated_env  # noqa: F401,E402

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import event  # noqa: E402

import main  # noqa: E402
from config.database import SessionLocal, engine  # noqa: E402
from config.timeutil import today_wib  # noqa: E402
from models import AuditLog  # noqa: E402
from models.tdc_reservasi import Agenda, Room  # noqa: E402
from services.state_backend import get_state_backend  # noqa: E402

client = TestClient(main.app)


def _read(rel_path: str) -> str:
    with open(os.path.join(ROOT, rel_path), encoding="utf-8") as fh:
        return fh.read()


def _login_headers(nid: str, pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# Suite regresi Wave 10 Fase 1-4: vendor, mobile polish, kontak 01-04, dan TV signage
class TestWave10Fases1To4(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        get_state_backend().delete_prefix("rl:")
        cls.admin_hdr = _login_headers("8810001A")
        cls.viewer_hdr = _login_headers("9510004D")

    def test_01_fase1_vendor_assets_gitignore_and_cms_pages(self):
        proc = subprocess.run(
            ["git", "check-ignore", "frontend_tdc_public/assets/vendor/purify.min.js"],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 1, f"purify.min.js masih di-ignore git: {proc.stdout}")

        r_pur = client.get("/assets/vendor/purify.min.js")
        self.assertEqual(r_pur.status_code, 200)
        self.assertIn("DOMPurify", r_pur.text)

        r_fnt = client.get("/assets/vendor/fonts.css")
        self.assertEqual(r_fnt.status_code, 200)

        r_pages = client.get("/api/home/pages")
        self.assertEqual(r_pages.status_code, 200)
        pages = (r_pages.json() or {}).get("data") or {}
        for slug in ("terms", "privacy"):
            if slug in pages and pages[slug].get("body"):
                self.assertNotIn("&lt;p&gt;", pages[slug]["body"])

        dash_src = _read("views/reservasi/dashboard.html")
        self.assertNotIn("Minimal 6 Karakter", dash_src)
        self.assertIn("Minimal 8 Karakter", dash_src)

    def test_02_fase2_mobile_verify_cert_and_presensi_markup(self):
        verify_src = _read("views/verify_certificate.html")
        self.assertIn("@media (max-width: 640px)", verify_src)
        self.assertIn("overflow-wrap: anywhere;", verify_src)
        self.assertIn("grid-template-columns: 1fr;", verify_src)
        self.assertNotIn("preview-card", verify_src)
        self.assertNotIn("Unduh Sertifikat PDF Resmi", verify_src)
        self.assertIn("Training &amp; Development Center (TDC)", verify_src)
        self.assertNotIn("Talent Development Center", verify_src)

        presensi_src = _read("views/reservasi/presensi.html")
        self.assertNotIn('capture="environment"', presensi_src)
        self.assertIn("@media (max-width: 380px)", presensi_src)

    def test_03_fase3_contact_directory_settings_rbac_validation_and_audit(self):
        # Anonim & non-admin ditolak
        r_anon = client.post("/api/settings/save", json={"contact_pic_name": "X"})
        self.assertEqual(r_anon.status_code, 401)
        r_view = client.post("/api/settings/save", headers=self.viewer_hdr, json={"contact_pic_name": "X"})
        self.assertEqual(r_view.status_code, 403)

        # Tolak URL berbahaya
        r_bad_url = client.post(
            "/api/settings/save",
            headers=self.admin_hdr,
            json={"company_website": "javascript:alert(1)"},
        )
        self.assertEqual(r_bad_url.status_code, 400)

        # Simpan direktori kontak 01-04
        payload = {
            "contact_pic_name": "Budi Sekretariat",
            "contact_pic_role": "Koordinator Layanan TDC",
            "contact_whatsapp_display": "0812 9988 7766",
            "contact_whatsapp_number": "0812-9988-7766",
            "contact_email_primary": "sekretariat.tdc@pln-npservices.com",
            "contact_email_marketing": "marketing.tdc@pln-npservices.com",
            "contact_email_general": "info.tdc@pln-npservices.com",
            "company_address": "Jl. Raya Bandara Juanda No. 17, Sidoarjo",
            "company_telp": "031-8548391",
            "contact_fax": "031-85483060",
            "contact_jakarta_address": "Jl. Tebet Utara IV No. 6A, Jakarta Selatan",
            "operational_hours": "Senin - Jumat: 07.30 - 16.30 WIB",
            "company_website": "pln-npservices.com",
        }
        r_save = client.post("/api/settings/save", headers=self.admin_hdr, json=payload)
        self.assertEqual(r_save.status_code, 200, r_save.text)

        r_pub = client.get("/api/setting")
        self.assertEqual(r_pub.status_code, 200)
        data = (r_pub.json() or {}).get("data") or {}
        self.assertEqual(data.get("contact_pic_name"), "Budi Sekretariat")
        self.assertEqual(data.get("contact_whatsapp_number"), "6281299887766")
        self.assertEqual(data.get("company_website"), "https://pln-npservices.com")
        self.assertEqual(data.get("contact_jakarta_address"), "Jl. Tebet Utara IV No. 6A, Jakarta Selatan")

        with SessionLocal() as db:
            aud = (
                db.query(AuditLog)
                .filter(AuditLog.aksi == "UPDATE_SYSTEM_SETTINGS")
                .order_by(AuditLog.id_audit.desc())
                .first()
            )
            self.assertIsNotNone(aud)

    def test_04_fase4_tv_signage_today_rbac_privacy_multiday_and_query_count(self):
        # Anonim ditolak 401
        r_anon = client.get("/api/reservasi/signage/today")
        self.assertEqual(r_anon.status_code, 401)

        today_dt = today_wib()
        yesterday_str = (today_dt - timedelta(days=1)).isoformat()
        tomorrow_str = (today_dt + timedelta(days=1)).isoformat()
        past_str = (today_dt - timedelta(days=5)).isoformat()

        with SessionLocal() as db:
            room = db.query(Room).first()
            if not room:
                room = Room(room_nama="Auditorium Uji Signage", room_kapasitas="40", room_lantai="2")
                db.add(room)
                db.flush()

            # Agenda multi-hari approved yang mencakup hari ini
            ag_active = Agenda(
                agenda_kode="SIGN-TEST-ACTIVE",
                agenda_nama="Diklat Operator Turbin Multi-Hari",
                agenda_detail="Materi pengoperasian aman.",
                agenda_tempat=str(room.room_id),
                room_id=room.room_id,
                tgl_agenda=yesterday_str,
                tgl_selesai=tomorrow_str,
                waktu="08:00",
                waktu_selesai="16:30",
                agenda_pic_nama="Instruktur Uji",
                agenda_pic_kontak="081234567899",
                agenda_pic_email="rahasia.pic@pln.co.id",
                agenda_pic_nid="99112233A",
                jenis_agenda=1,
                presensi_token="tok-signage-test-001",
            )
            # Agenda pending hari ini (TIDAK boleh muncul)
            ag_pending = Agenda(
                agenda_kode="SIGN-TEST-PENDING",
                agenda_nama="Rapat Pending Tidak Tampil",
                agenda_tempat=str(room.room_id),
                room_id=room.room_id,
                tgl_agenda=today_dt.isoformat(),
                tgl_selesai=today_dt.isoformat(),
                waktu="09:00",
                waktu_selesai="11:00",
                jenis_agenda=0,
            )
            # Agenda lampau approved (TIDAK boleh muncul)
            ag_past = Agenda(
                agenda_kode="SIGN-TEST-PAST",
                agenda_nama="Workshop Lampau",
                agenda_tempat=str(room.room_id),
                room_id=room.room_id,
                tgl_agenda=past_str,
                tgl_selesai=past_str,
                waktu="08:00",
                waktu_selesai="15:00",
                jenis_agenda=1,
            )
            db.add_all([ag_active, ag_pending, ag_past])
            db.commit()

        sql_queries = []

        def _count_sql(_conn, _cursor, statement, _parameters, _context, _executemany):
            sql_queries.append(statement)

        event.listen(engine, "before_cursor_execute", _count_sql)
        try:
            r_ok = client.get("/api/reservasi/signage/today", headers=self.admin_hdr)
        finally:
            event.remove(engine, "before_cursor_execute", _count_sql)

        self.assertEqual(r_ok.status_code, 200, r_ok.text)
        body = r_ok.json()
        self.assertTrue(body.get("status"))
        self.assertEqual(body.get("today_wib"), today_dt.isoformat())
        self.assertLessEqual(len(sql_queries), 4, f"Terlalu banyak SQL query (potensi N+1): {len(sql_queries)}")

        items = body.get("items") or []
        codes = [it.get("agenda_kode") for it in items]
        self.assertIn("SIGN-TEST-ACTIVE", codes)
        self.assertNotIn("SIGN-TEST-PENDING", codes)
        self.assertNotIn("SIGN-TEST-PAST", codes)

        active_item = next(it for it in items if it.get("agenda_kode") == "SIGN-TEST-ACTIVE")
        # Pastikan tidak ada PII sensitif
        for forbidden_key in ("agenda_pic_kontak", "agenda_pic_email", "agenda_pic_nid"):
            self.assertNotIn(forbidden_key, active_item)
        self.assertNotIn("rahasia.pic@pln.co.id", str(body))
        self.assertNotIn("081234567899", str(body))
        self.assertTrue(active_item["presensi"]["has_token"])
        self.assertEqual(active_item["presensi"]["presensi_path"], "/presensi/tok-signage-test-001")
        self.assertIn(active_item["time_status"], ("ongoing", "upcoming_soon", "upcoming", "finished"))


if __name__ == "__main__":
    unittest.main()
