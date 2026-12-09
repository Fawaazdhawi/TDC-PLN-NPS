# ============================================================================
# KATEGORI        : TESTING - WAVE 2 (HARDENING RESERVASI, CMS, SMTP & STATE)
# FUNGSI          : Menguji penutupan panen token/PII publik, sanitasi CMS nh3,
#                   anti-spoofing XFF, anti-exfil SMTP, StateBackend atomik, dan broker WS.
# CARI            : [CARI: test wave 2, panen token PII, sanitasi nh3, anti-exfil SMTP, StateBackend atomik, WS broker]
# TITIK UBAH UTAMA: _login, TestWave2Hardening
# ============================================================================

"""
Test Suite Verifikasi Wave 2 (FINALIZATION_PLAN.md):
1. Penutupan panen `presensi_token` & PII publik (`matrix`, `display`, `check-availability`, `track`).
2. Sanitasi CMS berbasis `nh3`, filter `active==1` publik, & allowlist `/api/setting` + `/api/settings/save`.
3. Rate-limit `/api/contact/send`, honeypot, max_length, CRLF sanitization, & anti-spoofing XFF (`_client_ip`).
4. Anti-exfiltration `SMTP_PASSWORD` & SSRF guard `POST /api/settings/test-email`.
5. Audit trail nyata (`save_agenda` + 12× sertifikat eksternal) & fix 2 crash runtime (`upload_sertifikat_eksternal_pdf`, `_tool_get_audit_logs_admin`, `can_view_audit`).
6. Atomic `DatabaseStateBackend` (`ON CONFLICT`, no L1 negative cache `revoked_jti:`, lazy `redis` + Lua scripts).
7. Booking conflict guard (multi-day time validation, invalid time 400, reject bypass, `bridge_service` Pending check) & pencabutan `can_approve_reservasi`.
8. WebSocket `/ws` hardening (tolak `?token=`, Origin check, cookie & single-use `/api/ws-ticket`), `RealtimeBroker`, OAuth popup nonce, static `MAX_IMAGE_PIXELS`, purge lock, `PUBLIC_BASE_URL`, & Hard Invariant presensi publik.
"""

import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402

import pymupdf  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402
from sqlalchemy import text  # noqa: E402
from starlette.websockets import WebSocketDisconnect  # noqa: E402

from config.database import SessionLocal, engine  # noqa: E402
from main import app  # noqa: E402
from models import AuditLog, JadwalPelatihanMingguan, User  # noqa: E402
from models.tdc_reservasi import Agenda, Page, PortalUserAccess, Room, Setting  # noqa: E402
from services import ai_copilot_service as cop_svc  # noqa: E402
from services import ai_tools_registry as reg  # noqa: E402
from services import sertifikasi_service as sert_svc  # noqa: E402
from services import sertifikat_eksternal_service as ext_svc  # noqa: E402
from services.audit_service import _client_ip  # noqa: E402
from services.auth_service import resolve_reservasi_access  # noqa: E402
from services.rbac_middleware import invalidate_account_cache  # noqa: E402
from services.reservasi import bridge_service  # noqa: E402
from services.reservasi import email_service as res_email  # noqa: E402
from services.reservasi import google_oauth_email as oauth_svc  # noqa: E402
from services.reservasi import presensi_service  # noqa: E402
from services.reservasi.realtime import InMemoryBroker, RealtimeBroker, RedisPubSubBroker, realtime_manager  # noqa: E402
from services.state_backend import DatabaseStateBackend, RedisStateBackend, get_state_backend  # noqa: E402

client = TestClient(app)


def _login(nid: str, pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return r.json()


def _make_sample_pdf() -> bytes:
    doc = pymupdf.open()
    pg = doc.new_page(width=400, height=200)
    pg.insert_text((40, 80), "Sertifikat Uji Wave 2")
    raw = doc.tobytes()
    doc.close()
    return raw


# Suite hardening Wave 2 pada portal reservasi, CMS nh3, SMTP, dan StateBackend/WS
class TestWave2Hardening(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin_login = _login("8810001A")
        cls.staff_login = _login("9210002B")
        cls.viewer_login = _login("9510004D")
        cls.admin_hdr = {"Authorization": f"Bearer {cls.admin_login['access_token']}"}
        cls.staff_hdr = {"Authorization": f"Bearer {cls.staff_login['access_token']}"}
        cls.viewer_hdr = {"Authorization": f"Bearer {cls.viewer_login['access_token']}"}

        db = SessionLocal()
        try:
            rm = Room(room_nama="Ruang Wave 2 Audit", room_kapasitas="25 Orang")
            db.add(rm)
            db.commit()
            db.refresh(rm)
            cls.room_id = rm.room_id
        finally:
            db.close()

    def test_01_public_pii_and_presensi_token_harvesting_blocked(self):
        # Buat 1 agenda Approved dan 1 agenda Pending pada tanggal unik
        r_app = client.post(
            "/api/agenda/save",
            headers=self.admin_hdr,
            json={
                "agenda_nama": "Rapat Strategis Approved W2",
                "agenda_detail": "Detail rahasia internal TDC",
                "agenda_tempat": str(self.room_id),
                "tgl_agenda": "2035-06-10",
                "tgl_selesai": "2035-06-10",
                "waktu": "09:00",
                "waktu_selesai": "11:00",
                "agenda_pic_nama": "Budi Rahasia",
                "agenda_pic_kontak": "081299990001",
                "agenda_pic_email": "budi.rahasia@pln.co.id",
                "jenis_agenda": 1,
            },
        )
        self.assertEqual(r_app.status_code, 200, r_app.text)
        app_data = r_app.json()["data"]
        app_kode = app_data["agenda_kode"]
        self.assertTrue(app_data["presensi_token"])

        r_pend = client.post(
            "/api/agenda/save",
            json={
                "agenda_nama": "Rapat Rahasia Pending W2",
                "agenda_detail": "Catatan pending rahasia",
                "agenda_tempat": str(self.room_id),
                "tgl_agenda": "2035-06-10",
                "tgl_selesai": "2035-06-10",
                "waktu": "13:00",
                "waktu_selesai": "15:00",
                "agenda_pic_nama": "Siti Pending",
                "agenda_pic_kontak": "081299990002",
                "agenda_pic_email": "siti.pending@pln.co.id",
            },
        )
        self.assertEqual(r_pend.status_code, 200, r_pend.text)

        # 1. /api/agenda/matrix anonim: ZERO agenda_kode & Pending disamarkan
        m_pub = client.get("/api/agenda/matrix?target_date=2035-06-10").json()
        rm_pub = [x for x in m_pub["data"] if x["room_id"] == self.room_id][0]
        slot_09 = [s for s in rm_pub["slots"] if s["hour"] == "09:00"][0]
        slot_13 = [s for s in rm_pub["slots"] if s["hour"] == "13:00"][0]
        self.assertNotIn("agenda_kode", slot_09)
        self.assertNotIn("agenda_kode", slot_13)
        self.assertNotIn("Rahasia Pending", slot_13["agenda_nama"])
        self.assertNotEqual(slot_13["pic_nama"], "Siti Pending")

        # Operator melihat agenda_kode pada matrix
        m_adm = client.get("/api/agenda/matrix?target_date=2035-06-10", headers=self.admin_hdr).json()
        rm_adm = [x for x in m_adm["data"] if x["room_id"] == self.room_id][0]
        slot_09_adm = [s for s in rm_adm["slots"] if s["hour"] == "09:00"][0]
        self.assertEqual(slot_09_adm["agenda_kode"], app_kode)

        # 2. /api/display/agenda anonim: ZERO pic_kontak, ZERO person, ZERO details
        disp = client.get("/api/display/agenda").json()["data"]
        ev = [e for e in disp if e["name"] == "Rapat Strategis Approved W2"][0]
        self.assertNotIn("pic_kontak", ev)
        self.assertNotIn("person", ev)
        self.assertNotIn("details", ev)

        # 3. /api/agenda/check-availability anonim pada bentrok Pending: agenda_nama & pic_nama disamarkan
        ca_pub = client.get(
            "/api/agenda/check-availability",
            params={
                "room_id": str(self.room_id),
                "tgl_agenda": "2035-06-10",
                "waktu": "13:30",
                "waktu_selesai": "14:30",
            },
        ).json()
        self.assertFalse(ca_pub["available"])
        self.assertNotIn("Rahasia Pending", ca_pub["conflict"]["agenda_nama"])
        self.assertNotIn("Rahasia Pending", ca_pub["message"])
        self.assertNotEqual(ca_pub["conflict"]["pic_nama"], "Siti Pending")

        # 4. /api/agenda/track anonim: wildcard HP/PIC/judul ditolak ([]), kode persis TIDAK bocorkan presensi_token
        self.assertEqual(client.get("/api/agenda/track", params={"query": "081299990001"}).json()["data"], [])
        self.assertEqual(client.get("/api/agenda/track", params={"query": "Budi Rahasia"}).json()["data"], [])
        trk_exact = client.get("/api/agenda/track", params={"query": app_kode}).json()["data"]
        self.assertEqual(len(trk_exact), 1)
        self.assertIsNone(trk_exact[0]["presensi_token"])
        self.assertIsNone(trk_exact[0]["presensi_url"])
        self.assertTrue(trk_exact[0]["presensi_locked_hint"])

        # Operator terautentikasi menerima presensi_token & presensi_url
        trk_adm = client.get("/api/agenda/track", params={"query": app_kode}, headers=self.admin_hdr).json()["data"]
        self.assertEqual(trk_adm[0]["presensi_token"], app_data["presensi_token"])
        self.assertFalse(trk_adm[0]["presensi_locked_hint"])

    def test_02_cms_nh3_sanitization_active_filter_and_setting_allowlist(self):
        xss_html = (
            '<p>Halo <strong>TDC</strong></p>'
            '<img src="x" onerror="alert(1)">'
            '<svg onload="alert(2)"></svg>'
            '<a href="javascript:alert(3)">Jahat</a>'
            '<img src="data:image/png;base64,iVBORw0KGgo=">'
            '<a href="https://pln.co.id">Resmi</a>'
        )
        r_save = client.post(
            "/api/page/save",
            headers=self.admin_hdr,
            json={
                "page_title": "Halaman Uji XSS nh3",
                "slug": "uji-xss-nh3-w2",
                "page_body": xss_html,
                "active": 1,
            },
        )
        self.assertEqual(r_save.status_code, 200, r_save.text)
        pg = client.get("/api/page/uji-xss-nh3-w2").json()["data"]
        body = pg["body"]
        self.assertNotIn("onerror", body.lower())
        self.assertNotIn("onload", body.lower())
        self.assertNotIn("javascript:", body.lower())
        self.assertNotIn("<svg", body.lower())
        self.assertNotIn("data:image", body.lower())
        self.assertIn("https://pln.co.id", body)
        self.assertIn("<strong>TDC</strong>", body)

        # Halaman nonaktif disembunyikan dari publik /api/pages & /api/page/{slug}
        r_draft = client.post(
            "/api/page/save",
            headers=self.admin_hdr,
            json={
                "page_title": "Draft Internal W2",
                "slug": "draft-internal-w2",
                "page_body": "<p>Rahasia Draft</p>",
                "active": 0,
            },
        )
        self.assertEqual(r_draft.status_code, 200, r_draft.text)
        pub_slugs = [p["slug"] for p in client.get("/api/pages").json()["data"]]
        self.assertNotIn("draft-internal-w2", pub_slugs)
        self.assertEqual(client.get("/api/page/draft-internal-w2").status_code, 404)
        adm_slugs = [p["slug"] for p in client.get("/api/pages", headers=self.admin_hdr).json()["data"]]
        self.assertIn("draft-internal-w2", adm_slugs)

        # Allowlist /api/setting tidak membocorkan key non-allowlist dari DB
        db = SessionLocal()
        try:
            db.add(Setting(setting_variable="internal_secret_token", setting_value="DO_NOT_LEAK_W2"))
            db.add(Setting(setting_variable="app_name", setting_value="TDC PLN NPS"))
            db.commit()
        finally:
            db.close()
        pub_settings = client.get("/api/setting").json()["data"]
        self.assertNotIn("internal_secret_token", pub_settings)
        self.assertEqual(pub_settings.get("app_name"), "TDC PLN NPS")

        # POST /api/settings/save menolak key arbitrer di luar allowlist
        r_bad_key = client.post(
            "/api/settings/save",
            headers=self.admin_hdr,
            json={"arbitrary_injected_key": "evil"},
        )
        self.assertEqual(r_bad_key.status_code, 400)

    def test_03_contact_send_rate_limit_honeypot_crlf_and_xff_anti_spoof(self):
        sb = get_state_backend()
        sb.delete_prefix("rl:contact_send:")

        # Honeypot terisi -> 400
        r_bot = client.post(
            "/api/contact/send",
            json={
                "nama": "Bot",
                "kontak": "081200000001",
                "pesan": "Spam bot",
                "website": "https://spam.example",
            },
        )
        self.assertEqual(r_bot.status_code, 400)

        # Pesan > 2000 karakter -> 422
        r_big = client.post(
            "/api/contact/send",
            json={"nama": "Tester", "kontak": "081200000001", "pesan": "A" * 2005},
        )
        self.assertEqual(r_big.status_code, 422)

        # Rate-limit 5x sukses, ke-6 wajib 429; spoofed XFF TIDAK boleh mem-bypass limit!
        statuses = []
        for idx in range(6):
            r = client.post(
                "/api/contact/send",
                headers={"X-Forwarded-For": f"198.51.100.{idx + 1}"},
                json={
                    "nama": f"Pengguna\r\nInjected-{idx}",
                    "kontak": "081200000001",
                    "subjek": "Uji\nCRLF",
                    "pesan": f"Pertanyaan ke-{idx}",
                },
            )
            statuses.append(r.status_code)
        self.assertEqual(statuses[:5], [200, 200, 200, 200, 200])
        self.assertEqual(statuses[5], 429)
        sb.delete_prefix("rl:contact_send:")

        # Uji _client_ip: rightmost hop di luar FORWARDED_ALLOW_IPS (anti-spoofing leftmost XFF)
        fake_req = SimpleNamespace(
            client=SimpleNamespace(host="10.0.0.1"),
            headers={"x-forwarded-for": "1.2.3.4, 203.0.113.77, 10.0.0.2"},
        )
        with patch.dict(os.environ, {"TRUST_PROXY_HEADERS": "1", "FORWARDED_ALLOW_IPS": "10.0.0.0/8"}):
            self.assertEqual(_client_ip(fake_req), "203.0.113.77")
        with patch.dict(os.environ, {"TRUST_PROXY_HEADERS": "0", "FORWARDED_ALLOW_IPS": "10.0.0.0/8"}):
            self.assertEqual(_client_ip(fake_req), "10.0.0.1")

    def test_04_test_email_anti_exfil_and_ssrf_guard(self):
        client.post(
            "/api/settings/save",
            headers=self.admin_hdr,
            json={
                "smtp_host": "smtp.gmail.com",
                "smtp_port": 587,
                "smtp_user": "sender.w2@gmail.com",
                "smtp_password": "UltraSecretSmtpPassW2!",
            },
        )
        # Anti-exfiltration: ubah host tanpa password eksplisit -> HTTP 400 & get_smtp_config tidak warisi password
        r_exfil = client.post(
            "/api/settings/test-email",
            headers=self.admin_hdr,
            json={
                "to_email": "victim@pln.co.id",
                "host": "evil-smtp.example.org",
                "port": 587,
                "user": "sender.w2@gmail.com",
                "password": "",
            },
        )
        self.assertEqual(r_exfil.status_code, 400, r_exfil.text)
        cfg_diff = res_email.get_smtp_config({"host": "evil-smtp.example.org", "port": 587, "user": "sender.w2@gmail.com"})
        self.assertEqual(cfg_diff["password"], "")

        # SSRF guard: tolak loopback, link-local metadata, private IP, & port non-SMTP
        for bad_host, bad_port in (
            ("127.0.0.1", 587),
            ("169.254.169.254", 587),
            ("10.10.10.10", 587),
            ("smtp.gmail.com", 6379),
        ):
            r_ssrf = client.post(
                "/api/settings/test-email",
                headers=self.admin_hdr,
                json={
                    "to_email": "target@pln.co.id",
                    "host": bad_host,
                    "port": bad_port,
                    "user": "u@x.com",
                    "password": "explicit-password",
                },
            )
            self.assertEqual(r_ssrf.status_code, 400, f"Gagal blokir {bad_host}:{bad_port}")

    def test_05_audit_trail_and_runtime_crash_fixes(self):
        # 1. save_agenda menulis baris nyata ke audit_log
        r_ag = client.post(
            "/api/agenda/save",
            headers=self.admin_hdr,
            json={
                "agenda_nama": "Agenda Audit Persistence W2",
                "agenda_tempat": str(self.room_id),
                "tgl_agenda": "2035-07-01",
                "tgl_selesai": "2035-07-01",
                "waktu": "08:00",
                "waktu_selesai": "10:00",
                "agenda_pic_nama": "Audit Tester",
                "agenda_pic_email": "audit.tester@pln.co.id",
            },
        )
        self.assertEqual(r_ag.status_code, 200, r_ag.text)
        kode_ag = r_ag.json()["data"]["agenda_kode"]

        db = SessionLocal()
        try:
            audit_ag = (
                db.query(AuditLog)
                .filter(AuditLog.aksi == "BUAT_RESERVASI", AuditLog.entitas_id == kode_ag)
                .first()
            )
            self.assertIsNotNone(audit_ag, "save_agenda wajib menulis baris BUAT_RESERVASI ke audit_log")

            # 2. CRUD sertifikat eksternal menulis baris nyata ke audit_log (12x log_audit -> record_audit)
            cert = ext_svc.create_single_certificate(
                db,
                {
                    "nama_peserta": "Peserta Audit W2",
                    "instansi": "PT PLN NPS",
                    "judul_pelatihan": "Pelatihan Audit Trail W2",
                    "tgl_pelaksanaan": "10 Mei 2026",
                },
                current_user={"id_user": 1, "nid": "8810001A", "nama_lengkap": "Admin", "role": "admin"},
            )
            cid = cert["id_sertifikat_eksternal"]
            audit_create = (
                db.query(AuditLog)
                .filter(AuditLog.aksi == "CREATE", AuditLog.entitas == "sertifikat_eksternal", AuditLog.entitas_id == str(cid))
                .first()
            )
            self.assertIsNotNone(audit_create, "create_certificate wajib menulis audit CREATE")

            # 3. upload_sertifikat_eksternal_pdf lulus tanpa NameError record_audit
            up_res = sert_svc.upload_sertifikat_eksternal_pdf(
                cid,
                _make_sample_pdf(),
                user={"id_user": 1, "nid": "8810001A", "nama_lengkap": "Admin", "role": "admin"},
            )
            self.assertIn("download_url", up_res)
            audit_up = (
                db.query(AuditLog)
                .filter(AuditLog.aksi == "UNGGAH_PDF_EKSTERNAL", AuditLog.entitas_id == str(cid))
                .first()
            )
            self.assertIsNotNone(audit_up)

            # 4. _tool_get_audit_logs_admin tidak crash ValueError & can_view_audit aktif di caps
            adm_caps = reg.resolve_copilot_caps({"id_user": 1, "nid": "8810001A", "role": "admin", "reservasi_role": "admin"})
            self.assertTrue(adm_caps["can_view_audit"])
            viewer_caps = reg.resolve_copilot_caps({"id_user": 4, "nid": "9510004D", "role": "viewer", "reservasi_role": "viewer"})
            self.assertFalse(viewer_caps["can_view_audit"])
            self.assertEqual(cop_svc.classify_auto_intent("tampilkan log aktivitas audit terbaru", [], "monitoring", adm_caps), ("chat", "admin_ops"))

            tool_res = reg._tool_get_audit_logs_admin(db, adm_caps, None, {"aksi": "BUAT_RESERVASI"})
            self.assertGreaterEqual(tool_res["total_matched"], 1)
            self.assertIsInstance(tool_res["items"], list)
        finally:
            db.close()

    def test_06_state_backend_atomic_no_neg_cache_jti_and_lazy_redis(self):
        sb = DatabaseStateBackend()
        sb.delete_prefix("w2_test:")

        # Negative cache dimatikan untuk prefix revoked_jti:
        jti_key = "revoked_jti:w2-cross-worker-check"
        self.assertIsNone(sb.get_json(jti_key))
        self.assertNotIn(jti_key, sb._l1_kv)

        # Atomic upsert + single-use pop
        sb.set_json("w2_test:k1", {"v": 1}, ttl_seconds=60)
        sb.set_json("w2_test:k1", {"v": 2}, ttl_seconds=60)
        self.assertEqual(sb.pop_json("w2_test:k1"), {"v": 2})
        self.assertIsNone(sb.pop_json("w2_test:k1"))

        # Atomic rate limit exact boundary
        bkey = "w2_test:rl_atomic"
        results = [sb.check_and_increment_rate_limit(bkey, limit=3, window_seconds=60)[0] for _ in range(4)]
        self.assertEqual(results, [True, True, True, False])
        sb.delete_prefix("w2_test:")

        # Lazy redis check: module loaded cleanly & RedisStateBackend class available
        self.assertEqual(RedisStateBackend.name, "redis_enterprise")

    def test_07_booking_conflict_guard_bridge_and_can_approve_revocation(self):
        # 1. Multi-day dengan waktu selesai <= waktu mulai wajib ditolak 400
        r_bad_multi = client.post(
            "/api/agenda/save",
            headers=self.admin_hdr,
            json={
                "agenda_nama": "Multi Day Invalid Time",
                "agenda_tempat": str(self.room_id),
                "tgl_agenda": "2035-08-01",
                "tgl_selesai": "2035-08-03",
                "waktu": "16:00",
                "waktu_selesai": "09:00",
                "agenda_pic_nama": "Tester",
                "agenda_pic_email": "tester@pln.co.id",
            },
        )
        self.assertEqual(r_bad_multi.status_code, 400)

        # 2. check-availability dengan format jam rusak wajib 400 (tidak silently return available=True)
        r_bad_ca = client.get(
            "/api/agenda/check-availability",
            params={"room_id": str(self.room_id), "tgl_agenda": "2035-08-05", "waktu": "99:99", "waktu_selesai": "10:00"},
        )
        self.assertEqual(r_bad_ca.status_code, 400)

        # 3. update_agenda status Ditolak (jenis_agenda=2) melewati cek bentrok
        r1 = client.post(
            "/api/agenda/save",
            headers=self.admin_hdr,
            json={
                "agenda_nama": "Slot Utama W2",
                "agenda_tempat": str(self.room_id),
                "tgl_agenda": "2035-08-10",
                "tgl_selesai": "2035-08-10",
                "waktu": "09:00",
                "waktu_selesai": "11:00",
                "agenda_pic_nama": "P1",
                "agenda_pic_email": "p1@pln.co.id",
                "jenis_agenda": 1,
            },
        ).json()["data"]
        r2 = client.post(
            "/api/agenda/save",
            headers=self.admin_hdr,
            json={
                "agenda_nama": "Slot Kedua Untuk Ditolak W2",
                "agenda_tempat": str(self.room_id),
                "tgl_agenda": "2035-08-10",
                "tgl_selesai": "2035-08-10",
                "waktu": "13:00",
                "waktu_selesai": "15:00",
                "agenda_pic_nama": "P2",
                "agenda_pic_email": "p2@pln.co.id",
                "jenis_agenda": 0,
            },
        ).json()["data"]
        # Pindah jam r2 ke jam yang sama dengan r1 sambil set status Ditolak (2) -> HARUS sukses!
        r_rej = client.put(
            f"/api/agenda/update/{r2['agenda_id']}",
            headers=self.admin_hdr,
            json={"waktu": "09:00", "waktu_selesai": "11:00", "jenis_agenda": 2},
        )
        self.assertEqual(r_rej.status_code, 200, r_rej.text)
        self.assertTrue(r_rej.json()["status"])

        # 4. bridge_service mendeteksi bentrok dengan agenda Pending (jenis_agenda=0)
        r_pend_br = client.post(
            "/api/agenda/save",
            json={
                "agenda_nama": "Pending Penghalang Bridge",
                "agenda_tempat": str(self.room_id),
                "tgl_agenda": "2035-08-15",
                "tgl_selesai": "2035-08-15",
                "waktu": "09:00",
                "waktu_selesai": "12:00",
                "agenda_pic_nama": "Pemohon",
                "agenda_pic_email": "pemohon@pln.co.id",
            },
        )
        self.assertEqual(r_pend_br.status_code, 200)
        db = SessionLocal()
        try:
            jw = JadwalPelatihanMingguan(
                periode_minggu="W2-Test",
                judul_pelatihan="Training Bentrok Pending W2",
                tanggal_pelaksanaan="2035-08-15",
                lokasi_metode="Offline",
                pic_tdc="TDC",
                estimasi_peserta=15,
            )
            db.add(jw)
            db.commit()
            db.refresh(jw)
            with self.assertRaises(ValueError):
                bridge_service.sync_jadwal_mingguan_to_agenda(
                    db=db,
                    id_jadwal=jw.id_jadwal,
                    room_id=self.room_id,
                    waktu="10:00",
                    waktu_selesai="11:30",
                    current_user={"id_user": 1, "nid": "8810001A", "role": "admin"},
                )
        finally:
            db.close()

        # 5. Pencabutan `can_approve_reservasi=0` pada Staff dihormati
        db = SessionLocal()
        try:
            staff_u = db.query(User).filter(User.username_nid == "9210002B").first()
            acc = db.query(PortalUserAccess).filter(PortalUserAccess.id_user == staff_u.id_user).first()
            orig_flag = acc.can_approve_reservasi if acc else 1
            if acc:
                acc.can_approve_reservasi = 0
            else:
                acc = PortalUserAccess(
                    id_user=staff_u.id_user,
                    username_nid=staff_u.username_nid,
                    reservasi_role="staff",
                    can_approve_reservasi=0,
                    can_manage_master=0,
                )
                db.add(acc)
            db.commit()
            invalidate_account_cache(staff_u.id_user)
            try:
                resolved = resolve_reservasi_access(db, staff_u.id_user, staff_u.username_nid, staff_u.role)
                self.assertFalse(resolved["can_approve_reservasi"])
                r_forbid = client.put(f"/api/agenda/setapprove/{r2['agenda_id']}", headers=self.staff_hdr, json={})
                self.assertEqual(r_forbid.status_code, 403)
            finally:
                acc.can_approve_reservasi = orig_flag
                db.commit()
                invalidate_account_cache(staff_u.id_user)
        finally:
            db.close()

    def test_08_ws_hardening_broker_oauth_nonce_pixels_purge_lock_and_public_base_url(self):
        # 1. /ws?token=... ditolak (1008)
        with self.assertRaises(WebSocketDisconnect) as ctx:
            with client.websocket_connect(f"/ws?token={self.admin_login['access_token']}") as ws:
                ws.receive_text()
        self.assertEqual(ctx.exception.code, 1008)

        # 2. /ws dengan Origin asing atau Origin: null ditolak (1008)
        for bad_origin in ("https://attacker.evil.com", "null"):
            with self.assertRaises(WebSocketDisconnect) as ctx_o:
                with client.websocket_connect("/ws", headers={"Origin": bad_origin}) as ws:
                    ws.receive_text()
            self.assertEqual(ctx_o.exception.code, 1008)

        # 3. /ws dengan Cookie HttpOnly + Origin valid terhubung sebagai privileged
        cookie_client = TestClient(app)
        r_ck = cookie_client.post(
            "/api/auth/login",
            json={"username_nid": "8810001A", "password": "pln12345", "set_cookie": True},
        )
        self.assertEqual(r_ck.status_code, 200)
        with cookie_client.websocket_connect("/ws", headers={"Origin": "http://testserver"}) as ws_ck:
            hello = ws_ck.receive_json()
            self.assertEqual(hello["event"], "connected")
            self.assertEqual(hello["data"]["tier"], "privileged")

        # 4. /ws?ticket=... single-use (pakai ke-2 ditolak 1008)
        tkt = client.post("/api/ws-ticket", headers=self.admin_hdr).json()["ticket"]
        with client.websocket_connect(f"/ws?ticket={tkt}", headers={"Origin": "http://testserver"}) as ws_t1:
            self.assertEqual(ws_t1.receive_json()["data"]["tier"], "privileged")
        with self.assertRaises(WebSocketDisconnect) as ctx_reuse:
            with client.websocket_connect(f"/ws?ticket={tkt}", headers={"Origin": "http://testserver"}) as ws_t2:
                ws_t2.receive_text()
        self.assertEqual(ctx_reuse.exception.code, 1008)

        # 5. RealtimeBroker ABC
        self.assertIsInstance(realtime_manager.broker, RealtimeBroker)
        self.assertIsInstance(realtime_manager.broker, InMemoryBroker)
        self.assertTrue(issubclass(RedisPubSubBroker, RealtimeBroker))

        # 6. OAuth popup nonce validation (F-56)
        self.assertEqual(client.get("/oauth-popup-result?oauth=connected&email=spoof@evil.com").status_code, 400)
        self.assertEqual(client.get("/oauth-popup-result?nonce=invalid-nonce-xyz").status_code, 400)
        get_state_backend().set_json(
            "oauth_popup:valid-nonce-w2",
            {"status": "connected", "email": "real.admin@pln.co.id", "reason": ""},
            ttl_seconds=60,
        )
        r_pop_ok = client.get("/oauth-popup-result?nonce=valid-nonce-w2")
        self.assertEqual(r_pop_ok.status_code, 200)
        self.assertIn("real.admin@pln.co.id", r_pop_ok.text)
        # Nonce single-use -> akses ke-2 wajib 400
        self.assertEqual(client.get("/oauth-popup-result?nonce=valid-nonce-w2").status_code, 400)

        # 7. Static MAX_IMAGE_PIXELS (F-46)
        self.assertEqual(Image.MAX_IMAGE_PIXELS, presensi_service.MAX_IMAGE_PIXELS_GUARD)

        # 8. Purge lock (ENT-27): jika lock sedang dipegang (advisory lock di PG / local lock di SQLite), skip bersih
        if engine.dialect.name == "postgresql":
            with engine.connect() as lock_conn:
                acquired = lock_conn.execute(
                    text("SELECT pg_try_advisory_lock(:k)"),
                    {"k": presensi_service._PURGE_ADVISORY_LOCK_KEY},
                ).scalar()
                self.assertTrue(acquired)
                try:
                    skip_res = presensi_service.run_presensi_photo_retention_purge(retention_days=30)
                    self.assertTrue(skip_res.get("skipped"))
                    self.assertEqual(skip_res.get("reason"), "purge_already_running")
                finally:
                    lock_conn.execute(
                        text("SELECT pg_advisory_unlock(:k)"),
                        {"k": presensi_service._PURGE_ADVISORY_LOCK_KEY},
                    )
        else:
            acquired = presensi_service._PURGE_LOCAL_LOCK.acquire(blocking=False)
            self.assertTrue(acquired)
            try:
                skip_res = presensi_service.run_presensi_photo_retention_purge(retention_days=30)
                self.assertTrue(skip_res.get("skipped"))
                self.assertEqual(skip_res.get("reason"), "purge_already_running")
            finally:
                presensi_service._PURGE_LOCAL_LOCK.release()

        # 9. PUBLIC_BASE_URL canonical priority (F-47)
        with patch.dict(os.environ, {"PUBLIC_BASE_URL": "https://tdc.pln-nps.co.id"}):
            self.assertEqual(
                presensi_service.get_presensi_url("tok123", base_url="https://evil.host"),
                "https://tdc.pln-nps.co.id/presensi/tok123",
            )
            self.assertEqual(
                ext_svc.get_verification_url("tok123", base_url="https://evil.host"),
                "https://tdc.pln-nps.co.id/verify/cert/tok123",
            )
            fake_req = SimpleNamespace(base_url="https://evil.host/", url=SimpleNamespace(hostname="evil.host"))
            self.assertEqual(
                oauth_svc.resolve_redirect_uri(fake_req),
                "https://tdc.pln-nps.co.id/api/settings/email-oauth/callback",
            )

        # 10. Hard Invariant: /presensi/{token} & /api/presensi/* tetap bebas get_tdc_user_optional
        for route in app.routes:
            r_path = getattr(route, "path", "")
            if r_path.startswith(("/presensi/", "/api/presensi/")):
                dependant = getattr(route, "dependant", None)
                dep_names = [getattr(d.call, "__name__", "") for d in (dependant.dependencies if dependant else [])]
                self.assertNotIn("get_tdc_user_optional", dep_names, f"Pelanggaran Hard Invariant di {r_path}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
