# ============================================================================
# KATEGORI        : TESTING - SECURITY HARDENING & ADAPTER ENTERPRISE
# FUNGSI          : Menguji cookie HttpOnly + CSRF, revokasi JTI instan, enkripsi
#                   Fernet + redaksi backup, masking PII track, CSP/SSRF, dan WS tiering.
# CARI            : [CARI: test security hardening, HttpOnly CSRF, Fernet redaksi, PII masking, WebSocket tiering]
# TITIK UBAH UTAMA: TestSecurityHardening
# ============================================================================

"""
Test Suite Security Hardening & Enterprise Pluggable Adapters (Free-Tier Verification)
Menguji seluruh pagar keamanan baru secara terisolasi tanpa menyentuh DB produksi.
"""

import json
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

from fastapi.testclient import TestClient  # noqa: E402
from config.database import SessionLocal  # noqa: E402
from main import app  # noqa: E402
from models.tdc_reservasi import Agenda, Room, Setting  # noqa: E402
from services import ai_copilot_service as cop_svc  # noqa: E402
from services import ai_tools_registry as reg  # noqa: E402
from services.crypto_service import decrypt_secret, encrypt_secret, is_encrypted_secret  # noqa: E402
from services.state_backend import get_state_backend  # noqa: E402
from services.task_queue_backend import CircuitBreaker  # noqa: E402

client = TestClient(app)


# Suite verifikasi lapis pengaman cookie/CSRF, JTI, Fernet, SSRF, StateBackend, dan WS
class TestSecurityHardening(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cop_svc.reset_rate_limits_for_tests()
        get_state_backend().delete_prefix("rl:")
        db = SessionLocal()
        try:
            if db.query(Room).count() == 0:
                db.add(
                    Room(
                        room_nama="Ruang Audit Security Test",
                        room_kapasitas=20,
                        room_lokasi="Lantai 1",
                        room_keterangan="Test Room",
                    )
                )
                db.commit()
            cls.room_id = int(db.query(Room).first().room_id)
        finally:
            db.close()

    def test_01_httponly_cookie_session_and_csrf_double_submit(self):
        c = TestClient(app)
        # Sebelum login -> /api/auth/session 200 dengan authenticated=False
        s0 = c.get("/api/auth/session")
        self.assertEqual(s0.status_code, 200)
        self.assertFalse(s0.json()["authenticated"])

        # Login browser mode -> set HttpOnly access_token + pln_csrf_token
        r_login = c.post(
            "/api/auth/login",
            json={"username_nid": "8810001A", "password": "pln12345", "set_cookie": True},
        )
        self.assertEqual(r_login.status_code, 200, r_login.text)
        set_cookies = "\n".join(r_login.headers.get_list("set-cookie")).lower()
        self.assertIn("httponly", set_cookies)
        self.assertIn("access_token=", set_cookies)
        self.assertIn("pln_csrf_token=", set_cookies)

        csrf_val = c.cookies.get("pln_csrf_token")
        self.assertTrue(csrf_val)

        # GET /api/auth/session aktif membaca HttpOnly cookie
        s1 = c.get("/api/auth/session")
        self.assertEqual(s1.status_code, 200)
        self.assertTrue(s1.json()["authenticated"])
        self.assertEqual(s1.json()["user"]["nid"], "8810001A")

        # Mutasi memakai cookie TANPA X-CSRF-Token wajib ditolak 403
        deny_csrf = c.post(
            "/api/room/save",
            json={"room_nama": "Ruang CSRF Blocked", "room_kapasitas": 10},
        )
        self.assertEqual(deny_csrf.status_code, 403, deny_csrf.text)
        self.assertEqual(deny_csrf.json()["detail"]["error_code"], "CSRF_VALIDATION_FAILED")

        # Mutasi memakai cookie DENGAN Origin asing wajib ditolak 403
        deny_orig = c.post(
            "/api/room/save",
            headers={"X-CSRF-Token": csrf_val, "Origin": "https://evil-attacker.invalid"},
            json={"room_nama": "Ruang Origin Blocked", "room_kapasitas": 10},
        )
        self.assertEqual(deny_orig.status_code, 403, deny_orig.text)
        self.assertEqual(deny_orig.json()["detail"]["error_code"], "CSRF_ORIGIN_MISMATCH")

        # Mutasi memakai cookie + X-CSRF-Token sah berhasil
        ok_csrf = c.post(
            "/api/room/save",
            headers={"X-CSRF-Token": csrf_val},
            json={"room_nama": "Ruang Valid CSRF Temp", "room_kapasitas": 12, "room_lokasi": "Lt 2"},
        )
        self.assertEqual(ok_csrf.status_code, 200, ok_csrf.text)

    def test_02_logout_revokes_jwt_jti_immediately(self):
        r = client.post("/api/auth/login", json={"username_nid": "9210002B", "password": "pln12345"})
        self.assertEqual(r.status_code, 200)
        tok = r.json()["access_token"]
        hdr = {"Authorization": f"Bearer {tok}"}

        self.assertEqual(client.get("/api/auth/me", headers=hdr).status_code, 200)
        lo = client.post("/api/auth/logout", headers=hdr)
        self.assertEqual(lo.status_code, 200)

        # Token yang sama wajib ditolak segera setelah logout (JTI blacklist aktif)
        after = client.get("/api/auth/me", headers=hdr)
        self.assertEqual(after.status_code, 401, after.text)

    def test_03_fernet_secret_encryption_and_backup_redaction(self):
        adm = client.post("/api/auth/login", json={"username_nid": "8810001A", "password": "pln12345"})
        self.assertEqual(adm.status_code, 200)
        adm_hdr = {"Authorization": f"Bearer {adm.json()['access_token']}"}

        # Simpan secret via /api/ai/settings & /api/setting
        r1 = client.post(
            "/api/ai/settings",
            headers=adm_hdr,
            json={"ai_gemini_api_key": "AIzaSy-Secret-Unit-Test-Key-999"},
        )
        self.assertEqual(r1.status_code, 200, r1.text)
        r2 = client.post(
            "/api/settings/save",
            headers=adm_hdr,
            json={"smtp_password": "SuperSecretSmtpPass!2026"},
        )
        self.assertEqual(r2.status_code, 200, r2.text)

        from services.reservasi.email_service import get_smtp_config
        smtp_cfg = get_smtp_config()
        self.assertEqual(smtp_cfg.get("password"), "SuperSecretSmtpPass!2026")

        db = SessionLocal()
        try:
            gem_row = db.query(Setting).filter(Setting.setting_variable == "ai_gemini_api_key").first()
            smtp_row = db.query(Setting).filter(Setting.setting_variable == "smtp_password").first()
            self.assertIsNotNone(gem_row)
            self.assertIsNotNone(smtp_row)
            self.assertTrue(is_encrypted_secret(gem_row.setting_value))
            self.assertTrue(is_encrypted_secret(smtp_row.setting_value))
            self.assertNotIn("AIzaSy-Secret", gem_row.setting_value)
            self.assertNotIn("SuperSecretSmtp", smtp_row.setting_value)
            self.assertEqual(decrypt_secret(gem_row.setting_value), "AIzaSy-Secret-Unit-Test-Key-999")
            self.assertEqual(decrypt_secret(smtp_row.setting_value), "SuperSecretSmtpPass!2026")
        finally:
            db.close()

        # Pastikan backup snapshot tidak pernah membocorkan secret plaintext maupun ciphertext
        cr = client.post("/api/backup/create", headers=adm_hdr)
        self.assertEqual(cr.status_code, 200, cr.text)
        dl_url = cr.json()["data"]["download_url"]
        bkp = client.get(dl_url, headers=adm_hdr)
        self.assertEqual(bkp.status_code, 200, bkp.text)
        raw_dump = bkp.text
        self.assertNotIn("AIzaSy-Secret", raw_dump)
        self.assertNotIn("SuperSecretSmtp", raw_dump)
        self.assertNotIn("enc:v1:", raw_dump)
        payload = json.loads(raw_dump)
        settings_map = {s["setting_variable"]: s["setting_value"] for s in payload.get("settings", [])}
        self.assertEqual(settings_map.get("smtp_password", ""), "")
        self.assertEqual(settings_map.get("ai_gemini_api_key", ""), "")

    def test_04_public_track_pii_masking_and_guest_owner_isolation(self):
        sv = client.post(
            "/api/home/agenda/save",
            json={
                "agenda_nama": "Workshop Masking PII Security",
                "agenda_tempat": self.room_id,
                "tgl_agenda": "2033-08-18",
                "tgl_selesai": "2033-08-18",
                "waktu": "09:00",
                "waktu_selesai": "11:00",
                "agenda_pic_nama": "Ahmad Budi Santoso",
                "agenda_pic_kontak": "081234567890",
                "agenda_pic_email": "ahmad.budi@plnnusantarapower.co.id",
                "agenda_pic_nid": "9988776A",
            },
        )
        self.assertEqual(sv.status_code, 200, sv.text)
        self.assertTrue(sv.json().get("status"), sv.text)
        kode = sv.json()["data"]["agenda_kode"]

        # Guest user_id harus 0 (tidak menempel ke Admin ID=1)
        db = SessionLocal()
        try:
            ag = db.query(Agenda).filter(Agenda.agenda_kode == kode).first()
            self.assertIsNotNone(ag)
            self.assertEqual(ag.user_id, 0)
        finally:
            db.close()

        # Tracking anonim menyamarkan PII
        trk_pub = client.get(f"/api/agenda/track?query={kode}")
        self.assertEqual(trk_pub.status_code, 200)
        row_pub = trk_pub.json()["data"][0]
        self.assertNotEqual(row_pub["agenda_pic_email"], "ahmad.budi@plnnusantarapower.co.id")
        self.assertIn("@", row_pub["agenda_pic_email"])
        self.assertNotEqual(row_pub["agenda_pic_kontak"], "081234567890")
        self.assertNotEqual(row_pub["agenda_pic_nid"], "9988776A")

        # Admin melihat data lengkap tanpa penyamaran
        adm = client.post("/api/auth/login", json={"username_nid": "8810001A", "password": "pln12345"}).json()
        trk_adm = client.get(
            f"/api/agenda/track?query={kode}",
            headers={"Authorization": f"Bearer {adm['access_token']}"},
        )
        self.assertEqual(trk_adm.status_code, 200)
        row_adm = trk_adm.json()["data"][0]
        self.assertEqual(row_adm["agenda_pic_email"], "ahmad.budi@plnnusantarapower.co.id")

    def test_05_csp_cors_headers_and_ssrf_defense(self):
        for route in ("/", "/monitoring", "/api/health"):
            res = client.get(route)
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.headers.get("cross-origin-opener-policy"), "same-origin")
            self.assertEqual(res.headers.get("cross-origin-resource-policy"), "same-origin")
            self.assertEqual(res.headers.get("x-permitted-cross-domain-policies"), "none")
            self.assertIn("content-security-policy", res.headers)

        # Portal monitoring & verifikasi TIDAK boleh mengizinkan 'unsafe-eval'
        mon_csp = client.get("/monitoring").headers.get("content-security-policy", "")
        self.assertNotIn("'unsafe-eval'", mon_csp)

        # Origin asing tidak diizinkan CORS
        cors_bad = client.get("/api/health", headers={"Origin": "https://attacker.evil.com"})
        self.assertNotIn(cors_bad.headers.get("access-control-allow-origin", ""), ("*", "https://attacker.evil.com"))

        # SSRF guard memblokir metadata AWS/GCP, port internal DB/Redis, & IP privat
        for bad_url in (
            "http://169.254.169.254/latest/meta-data",
            "http://metadata.google.internal/computeMetadata/v1",
            "http://10.20.30.40:8080/v1",
            "http://127.0.0.1:5432/v1",
        ):
            with self.assertRaises(cop_svc.AICopilotUpstreamError):
                cop_svc._validate_omniroute_base_url(bad_url)

        # Non-admin tidak bisa membajak base_url ke port lain di localhost
        guest_caps = reg.resolve_copilot_caps(None)
        cfg = cop_svc.resolve_ai_config(
            db=SessionLocal(),
            caps=guest_caps,
            header_provider="omniroute",
            header_base_url="http://127.0.0.1:9999/v1",
        )
        self.assertNotEqual(cfg["omniroute_base_url"], "http://127.0.0.1:9999/v1")

    def test_06_state_backend_hitl_persistence_and_circuit_breaker(self):
        cb = CircuitBreaker(failure_threshold=2, recovery_seconds=10.0)
        self.assertTrue(cb.allow_request())
        cb.record_failure()
        self.assertTrue(cb.allow_request())
        cb.record_failure()
        self.assertFalse(cb.allow_request())
        cb.reset()
        self.assertTrue(cb.allow_request())

        # Simulasikan restart proses: token HitL disimpan di StateBackend & pop single-use
        caps = reg.resolve_copilot_caps({"id_user": 1, "nid": "8810001A", "role": "admin", "reservasi_role": "admin"})
        pa = reg._create_pending_action(
            caps=caps,
            action_type="create_reservation",
            title="Test HitL Restart",
            summary_lines=["Test HitL persistence across worker restarts"],
            payload={
                "room_id": self.room_id,
                "room_nama": "Ruang Audit Security Test",
                "agenda_nama": "Rapat HitL Persisten",
                "agenda_detail": "-",
                "tgl_agenda": "2033-09-21",
                "tgl_selesai": "2033-09-21",
                "waktu": "13:00",
                "waktu_selesai": "15:00",
                "agenda_pic_nama": "Admin",
                "agenda_pic_email": "admin@plnnusantarapower.co.id",
                "agenda_pic_kontak": "08111",
                "agenda_pic_nid": "8810001A",
            },
        )
        self.assertFalse(hasattr(reg, "_PENDING_ACTIONS"))  # SSOT tunggal di StateBackend (ENT-02)

        db = SessionLocal()
        try:
            res = reg.execute_confirmed_action(
                action_id=pa["action_id"],
                decision="confirm",
                db=db,
                caps=caps,
                current_user={"id_user": 1, "nid": "8810001A", "role": "admin"},
            )
            self.assertEqual(res["status"], "executed")

            # Pengulangan token yang sama wajib gagal (single-use)
            with self.assertRaises(ValueError):
                reg.execute_confirmed_action(
                    action_id=pa["action_id"],
                    decision="confirm",
                    db=db,
                    caps=caps,
                    current_user={"id_user": 1, "nid": "8810001A", "role": "admin"},
                )
        finally:
            db.close()

    def test_07_production_gates_and_password_policy(self):
        # Default (ALLOW_PUBLIC_REGISTRATION=0) wajib menolak registrasi mandiri 403
        reg_disabled = client.post(
            "/auth/register",
            json={"nid": "7700111A", "fullname": "User Locked", "email": "locked@pln.co.id", "password": "StrongPass#2026"},
        )
        self.assertEqual(reg_disabled.status_code, 403)

        # Registrasi dengan password lemah wajib ditolak walau ALLOW_PUBLIC_REGISTRATION=1 di dev/test
        with patch.dict(os.environ, {"ALLOW_PUBLIC_REGISTRATION": "1"}):
            weak1 = client.post(
                "/auth/register",
                json={"nid": "7700112A", "fullname": "User Lemah", "email": "lemah1@pln.co.id", "password": "123456"},
            )
            self.assertEqual(weak1.status_code, 200)
            self.assertFalse(weak1.json()["status"])

            weak2 = client.post(
                "/auth/register",
                json={"nid": "7700113B", "fullname": "User Weak Dict", "email": "lemah2@pln.co.id", "password": "password123"},
            )
            self.assertEqual(weak2.status_code, 200)
            self.assertFalse(weak2.json()["status"])

        # Pada mode production, /api/auth/registered-accounts & /db-viewer dikunci
        with patch.dict(os.environ, {"APP_ENV": "production"}):
            reg_acc = client.get("/api/auth/registered-accounts")
            self.assertEqual(reg_acc.status_code, 403)
            dbv = client.get("/db-viewer")
            self.assertEqual(dbv.status_code, 404)

    def test_08_websocket_tiering_and_event_scoping(self):
        from services.reservasi.realtime import realtime_manager

        adm = client.post("/api/auth/login", json={"username_nid": "8810001A", "password": "pln12345"}).json()
        adm_hdr = {"Authorization": f"Bearer {adm['access_token']}"}
        # Wave 2 (F-23/F-54): `?token=` wajib ditolak; gunakan tiket sekali pakai `/api/ws-ticket` atau cookie HttpOnly
        r_tkt = client.post("/api/ws-ticket", headers=adm_hdr)
        self.assertEqual(r_tkt.status_code, 200, r_tkt.text)
        ws_ticket = r_tkt.json()["ticket"]

        with client.websocket_connect("/ws") as ws_pub:
            msg_pub = ws_pub.receive_json()
            self.assertEqual(msg_pub["event"], "connected")
            self.assertEqual(msg_pub["data"]["tier"], "public")

            with client.websocket_connect(f"/ws?ticket={ws_ticket}") as ws_priv:
                msg_priv = ws_priv.receive_json()
                self.assertEqual(msg_priv["event"], "connected")
                self.assertEqual(msg_priv["data"]["tier"], "privileged")

                ws_priv.portal.call(realtime_manager.broadcast, "settings_updated", {"secret": "leak_check"})
                ws_priv.portal.call(
                    realtime_manager.broadcast,
                    "agenda_updated",
                    {"agenda_id": 99, "agenda_pic_email": "rahasia@pln.co.id"},
                )

                priv_1 = ws_priv.receive_json()
                priv_2 = ws_priv.receive_json()
                self.assertEqual(priv_1["event"], "settings_updated")
                self.assertEqual(priv_2["event"], "agenda_updated")
                self.assertEqual(priv_2["data"]["agenda_pic_email"], "rahasia@pln.co.id")

                # Koneksi publik melewati settings_updated & menerima sinyal refresh tanpa PII
                pub_1 = ws_pub.receive_json()
                self.assertEqual(pub_1["event"], "agenda_updated")
                self.assertEqual(pub_1["data"], {"refresh": True})
                self.assertNotIn("agenda_pic_email", pub_1["data"])


if __name__ == "__main__":
    unittest.main()
