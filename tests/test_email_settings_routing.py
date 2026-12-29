# ============================================================================
# KATEGORI        : TESTING - SMTP TERPADU, GOOGLE OAUTH & ROUTING EMAIL
# FUNGSI          : Menguji proteksi prefix smtp_/email_routing_, prioritas DB vs .env,
#                   multi-penerima CC/kontak, serta alur Fernet Google OAuth email.
# CARI            : [CARI: test SMTP terpadu, routing email, Google OAuth email, proteksi setting email]
# TITIK UBAH UTAMA: _login, _create_room, TestUnifiedEmailSettingsAndRouting
# ============================================================================

"""
Test Suite Pengaturan SMTP Terpadu & Routing Penerima Email — Divisi TDC PT PLN NPS.
Menguji:
1. Proteksi prefix `email_routing_*` & `smtp_*` tidak bocor di endpoint publik `/api/setting` + RBAC khusus Admin.
2. Validasi & normalisasi multi-alamat email (koma/titik koma/duplikat) + audit trail `UPDATE_EMAIL_SETTINGS`.
3. Prioritas SMTP DB (`reservasi.settings`) vs `.env` pada KEDUA layanan email (Reservasi + Monitoring Sertifikasi)
   serta isolasi default saat `PLN_TESTING=1`.
4. Bugfix `POST /api/settings/test-email`: password form kosong tetap mewarisi password terenkripsi dari DB/env.
5. Routing multi-penerima: `Kontak Kami`, notifikasi internal Admin/Sekretaris saat reservasi Pending baru,
   dan `CC Tim Perencanaan TDC` pada Monitoring Sertifikasi.
"""

import base64
import json
import os
import sys
import unittest
import urllib.parse
from datetime import timedelta
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402

from fastapi.testclient import TestClient  # noqa: E402
from config.database import SessionLocal  # noqa: E402
from config.timeutil import today_wib  # noqa: E402
from main import app  # noqa: E402
from models.tdc_reservasi import Room, Setting  # noqa: E402
from services import email_service as monitoring_mail  # noqa: E402
from services.reservasi import email_service as reservasi_mail  # noqa: E402

client = TestClient(app)


def _login(nid: str, pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _create_room(name: str) -> int:
    db = SessionLocal()
    try:
        rm = Room(room_nama=name, room_kapasitas="20 Orang", room_lantai="2", room_kategori="Kelas")
        db.add(rm)
        db.commit()
        db.refresh(rm)
        return int(rm.room_id)
    finally:
        db.close()


# Suite pengujian pengaturan SMTP terpadu, routing multi-penerima, dan OAuth Gmail
class TestUnifiedEmailSettingsAndRouting(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin_hdr = _login("8810001A")
        cls.staff_hdr = _login("9210002B")
        cls.manajemen_hdr = _login("8510003C")
        cls.viewer_hdr = _login("9510004D")

    def _clear_email_settings(self):
        db = SessionLocal()
        try:
            rows = db.query(Setting).all()
            for r in rows:
                var = str(r.setting_variable or "")
                if (
                    var.startswith("smtp_")
                    or var.startswith("email_routing_")
                    or var.startswith("google_oauth_")
                    or var.startswith("email_transport_")
                ):
                    db.delete(r)
            db.commit()
        finally:
            db.close()

    def setUp(self):
        self._clear_email_settings()

    def test_01_public_setting_hides_routing_and_admin_rbac(self):
        """Key email_routing_* & smtp_* tersembunyi dari /api/setting publik; Settings khusus Admin."""
        r_save = client.post(
            "/api/settings/save",
            headers=self.admin_hdr,
            json={
                "smtp_host": "smtp.gmail.com",
                "smtp_port": 587,
                "smtp_user": "tdc.sender@gmail.com",
                "smtp_password": "abcd efgh ijkl mnop",
                "smtp_from_email": "tdc.sender@gmail.com",
                "email_routing_contact_to": "sekretariat@pln-npservices.com; layanan@pln-npservices.com",
                "email_routing_booking_notify_to": "admin.tdc@pln-npservices.com",
                "email_routing_cert_cc": "perencanaan1@pln.co.id, perencanaan2@pln.co.id",
            },
        )
        self.assertEqual(r_save.status_code, 200, r_save.text)

        # Endpoint publik tidak boleh membocorkan smtp_* atau email_routing_*
        r_pub = client.get("/api/setting")
        self.assertEqual(r_pub.status_code, 200)
        pub_data = r_pub.json()["data"]
        for k in pub_data.keys():
            self.assertFalse(k.startswith("smtp_"), f"Bocoran publik: {k}")
            self.assertFalse(k.startswith("email_routing_"), f"Bocoran publik: {k}")
            self.assertFalse(k.startswith("ai_"), f"Bocoran publik: {k}")

        # Endpoint admin mengembalikan routing & masking password
        r_adm = client.get("/api/settings", headers=self.admin_hdr)
        self.assertEqual(r_adm.status_code, 200)
        adm_data = r_adm.json()["data"]
        self.assertTrue(adm_data["has_smtp_password"])
        self.assertEqual(adm_data["smtp_password"], "")
        self.assertEqual(
            adm_data["email_routing_contact_to"],
            "sekretariat@pln-npservices.com, layanan@pln-npservices.com",
        )
        self.assertEqual(adm_data["email_routing_booking_notify_to"], "admin.tdc@pln-npservices.com")
        self.assertEqual(
            adm_data["email_routing_cert_cc"],
            "perencanaan1@pln.co.id, perencanaan2@pln.co.id",
        )

        # Non-admin ditolak (403)
        for hdr in (self.staff_hdr, self.manajemen_hdr, self.viewer_hdr):
            self.assertEqual(client.get("/api/settings", headers=hdr).status_code, 403)
            self.assertEqual(client.post("/api/settings/save", headers=hdr, json={"smtp_host": "x"}).status_code, 403)
            self.assertEqual(client.get("/api/settings/email-status", headers=hdr).status_code, 403)
            self.assertEqual(
                client.post("/api/settings/test-email", headers=hdr, json={"to_email": "a@b.com"}).status_code,
                403,
            )

    def test_02_routing_validation_normalization_and_audit(self):
        """Format email invalid pada email_routing_* ditolak 400; duplikat & pemisah ';' dinormalisasi + dicatat audit."""
        r_bad = client.post(
            "/api/settings/save",
            headers=self.admin_hdr,
            json={"email_routing_contact_to": "bukan-email-valid"},
        )
        self.assertEqual(r_bad.status_code, 400)

        r_ok = client.post(
            "/api/settings/save",
            headers=self.admin_hdr,
            json={
                "email_routing_cert_cc": "Tim A <tim.a@pln.co.id>; tim.b@pln.co.id, TIM.A@pln.co.id",
                "smtp_password": "MyUltraSecretSmtpPassword99!",
            },
        )
        self.assertEqual(r_ok.status_code, 200, r_ok.text)
        r_adm = client.get("/api/settings", headers=self.admin_hdr)
        self.assertEqual(r_adm.json()["data"]["email_routing_cert_cc"], "tim.a@pln.co.id, tim.b@pln.co.id")

        # Cek audit log mencatat perubahan tanpa membocorkan password
        r_aud = client.get("/api/audit-log", params={"aksi": "UPDATE_EMAIL_SETTINGS"}, headers=self.admin_hdr)
        self.assertEqual(r_aud.status_code, 200)
        self.assertGreaterEqual(r_aud.json()["total"], 1)
        latest_detail = str(r_aud.json()["data"][0].get("detail") or "")
        self.assertNotIn("MyUltraSecretSmtpPassword99!", latest_detail)

    def test_03_unified_smtp_priority_db_vs_env_both_services(self):
        """Kedua service email (Reservasi & Monitoring) memprioritaskan DB Settings, fallback .env, dan terisolasi saat PLN_TESTING=1."""
        env_patch = {
            "SMTP_HOST": "smtp.env.example.com",
            "SMTP_PORT": "2525",
            "SMTP_USER": "env.user@example.com",
            "SMTP_PASSWORD": "env-password-123",
            "SMTP_FROM_EMAIL": "env.from@example.com",
        }
        with patch.dict(os.environ, env_patch):
            # Sebelum DB dikonfigurasi -> keduanya baca .env
            rc = reservasi_mail.get_smtp_config()
            mc = monitoring_mail.smtp_config(allow_db=True)
            self.assertEqual(rc["source"], "env")
            self.assertEqual(rc["host"], "smtp.env.example.com")
            self.assertEqual(mc["source"], "env")
            self.assertEqual(mc["host"], "smtp.env.example.com")
            self.assertEqual(mc["password"], "env-password-123")

            # Simpan SMTP di DB -> keduanya beralih ke db_settings
            r_save = client.post(
                "/api/settings/save",
                headers=self.admin_hdr,
                json={
                    "smtp_host": "smtp.office365.com",
                    "smtp_port": 587,
                    "smtp_user": "db.sender@pln-npservices.com",
                    "smtp_password": "db-secret-password",
                    "smtp_from_email": "db.sender@pln-npservices.com",
                    "smtp_use_tls": True,
                    "smtp_use_ssl": False,
                },
            )
            self.assertEqual(r_save.status_code, 200)

            rc_db = reservasi_mail.get_smtp_config()
            mc_db = monitoring_mail.smtp_config(allow_db=True)
            self.assertEqual(rc_db["source"], "db_settings")
            self.assertEqual(rc_db["host"], "smtp.office365.com")
            self.assertEqual(rc_db["password"], "db-secret-password")
            self.assertEqual(mc_db["source"], "db_settings")
            self.assertEqual(mc_db["host"], "smtp.office365.com")
            self.assertEqual(mc_db["user"], "db.sender@pln-npservices.com")
            self.assertEqual(mc_db["password"], "db-secret-password")

            # Default PLN_TESTING=1 di Monitoring tetap skip DB agar test eksisting terisolasi
            mc_isolated = monitoring_mail.smtp_config()
            self.assertEqual(mc_isolated["source"], "env")
            self.assertEqual(mc_isolated["host"], "smtp.env.example.com")

    def test_04_test_email_inherits_stored_password_when_blank(self):
        """POST /api/settings/test-email dengan password kosong/masked wajib memakai password tersimpan di DB."""
        client.post(
            "/api/settings/save",
            headers=self.admin_hdr,
            json={
                "smtp_host": "smtp.gmail.com",
                "smtp_port": 587,
                "smtp_user": "tdc.app@gmail.com",
                "smtp_password": "savedapppassword16",
                "smtp_from_email": "tdc.app@gmail.com",
            },
        )

        captured_cfg = {}

        def _fake_test_conn(to_email, custom_config=None):
            captured_cfg.clear()
            captured_cfg.update(reservasi_mail.get_smtp_config(custom_config))
            return True, "OK"

        with patch("controllers.reservasi.setting_controller.test_smtp_connection", side_effect=_fake_test_conn):
            r_test = client.post(
                "/api/settings/test-email",
                headers=self.admin_hdr,
                json={
                    "to_email": "target@pln-npservices.com",
                    "host": "smtp.gmail.com",
                    "port": 587,
                    "user": "tdc.app@gmail.com",
                    "password": "",
                    "use_tls": True,
                    "use_ssl": False,
                    "from_email": "tdc.app@gmail.com",
                },
            )
            self.assertEqual(r_test.status_code, 200, r_test.text)
            self.assertTrue(r_test.json()["status"])
            self.assertEqual(captured_cfg["password"], "savedapppassword16")
            self.assertEqual(captured_cfg["user"], "tdc.app@gmail.com")

        # Cek /api/settings/email-status menyertakan config.source & routing
        r_st = client.get("/api/settings/email-status", headers=self.admin_hdr)
        self.assertEqual(r_st.status_code, 200)
        body = r_st.json()
        self.assertEqual(body["config"]["source"], "db_settings")
        self.assertTrue(body["config"]["has_password"])
        self.assertTrue(body["config"]["has_db_password"])
        self.assertIn("routing", body)

    def test_05_multi_recipient_routing_contact_booking_and_cert_cc(self):
        """Kontak Kami, Reservasi Pending Baru, dan CC Sertifikasi memakai routing multi-penerima dari DB."""
        client.post(
            "/api/settings/save",
            headers=self.admin_hdr,
            json={
                "email_routing_contact_to": "cs1@pln-npservices.com, cs2@pln-npservices.com",
                "email_routing_booking_notify_to": "ops1@pln-npservices.com; ops2@pln-npservices.com",
                "email_routing_cert_cc": "plan1@pln-npservices.com, plan2@pln-npservices.com",
            },
        )

        # 1. Kontak Kami -> multi-penerima + Reply-To
        sent_contact = []

        def _cap_contact(to_email, subject, html_body, **kwargs):
            sent_contact.append((to_email, subject, kwargs.get("reply_to")))
            return True, "SIMULATED"

        with patch("controllers.reservasi.setting_controller.send_email_message", side_effect=_cap_contact):
            rc = client.post(
                "/api/contact/send",
                json={
                    "nama": "Pengunjung Uji",
                    "email": "pengunjung@mitra.co.id",
                    "kontak": "081234567890",
                    "unit": "PT Mitra",
                    "subjek": "Tanya Kelas",
                    "pesan": "Apakah ruangan tersedia minggu depan?",
                },
            )
            self.assertEqual(rc.status_code, 200, rc.text)
        self.assertEqual(len(sent_contact), 1)
        self.assertEqual(sent_contact[0][0], ["cs1@pln-npservices.com", "cs2@pln-npservices.com"])
        self.assertEqual(sent_contact[0][2], "pengunjung@mitra.co.id")

        # 2. Pengajuan Reservasi Pending -> kirim ke pemohon + notifikasi internal Admin/Sekretaris
        rm = _create_room("Ruang Uji Notify Routing")
        tgl = (today_wib() + timedelta(days=7)).isoformat()
        sent_booking = []

        def _cap_booking(to_email, subject, html_body, **kwargs):
            sent_booking.append((to_email, subject, kwargs.get("reply_to")))
            return True, "SIMULATED"

        with patch("services.reservasi.email_service.send_email_message", side_effect=_cap_booking):
            rb = client.post(
                "/api/home/agenda/save",
                json={
                    "agenda_nama": "Rapat Uji Routing Admin",
                    "agenda_tempat": str(rm),
                    "tgl_agenda": tgl,
                    "waktu": "09:00",
                    "waktu_selesai": "11:00",
                    "agenda_pic_nama": "Pemohon Uji",
                    "agenda_pic_kontak": "081299990000",
                    "agenda_pic_email": "pemohon.uji@pln-npservices.com",
                },
            )
            self.assertEqual(rb.status_code, 200, rb.text)
            self.assertTrue(rb.json()["status"])

        self.assertEqual(len(sent_booking), 2)
        self.assertEqual(sent_booking[0][0], "pemohon.uji@pln-npservices.com")
        self.assertEqual(sent_booking[1][0], ["ops1@pln-npservices.com", "ops2@pln-npservices.com"])
        self.assertIn("Pengajuan Reservasi Baru", sent_booking[1][1])
        self.assertEqual(sent_booking[1][2], "pemohon.uji@pln-npservices.com")

        # 3. CC Tim Perencanaan TDC di Monitoring Sertifikasi & endpoint /api/notifications/email/logs
        self.assertEqual(
            monitoring_mail.get_cc_tim_perencanaan_tdc(allow_db=True),
            "plan1@pln-npservices.com, plan2@pln-npservices.com",
        )
        with patch.dict(os.environ, {"PLN_ALLOW_DB_SMTP_IN_TEST": "1"}):
            r_logs = client.get("/api/notifications/email/logs", headers=self.admin_hdr)
            self.assertEqual(r_logs.status_code, 200)
            self.assertEqual(
                r_logs.json()["cc_tim_perencanaan_default"],
                "plan1@pln-npservices.com, plan2@pln-npservices.com",
            )

    def test_06_google_oauth_admin_only_rbac_and_unauthenticated_blocked(self):
        """Seluruh endpoint Google OAuth & pengaturan pengirim email wajib khusus Admin (staff/manajemen/viewer 403; guest 401)."""
        for hdr in (self.staff_hdr, self.manajemen_hdr, self.viewer_hdr):
            self.assertEqual(
                client.post(
                    "/api/settings/email-oauth/app-config",
                    headers=hdr,
                    json={"client_id": "cid", "client_secret": "csec"},
                ).status_code,
                403,
            )
            self.assertEqual(client.post("/api/settings/email-oauth/start", headers=hdr).status_code, 403)
            self.assertEqual(
                client.get("/api/settings/email-oauth/callback", params={"code": "x", "state": "y"}, headers=hdr, follow_redirects=False).status_code,
                403,
            )
            self.assertEqual(client.post("/api/settings/email-oauth/disconnect", headers=hdr).status_code, 403)
            self.assertEqual(client.get("/api/settings/email-status", headers=hdr).status_code, 403)
            self.assertEqual(
                client.post("/api/settings/test-email", headers=hdr, json={"to_email": "x@y.com", "mode": "google_oauth"}).status_code,
                403,
            )

        # Guest tanpa auth -> 401
        self.assertEqual(
            client.post("/api/settings/email-oauth/app-config", json={"client_id": "cid", "client_secret": "csec"}).status_code,
            401,
        )
        self.assertEqual(client.post("/api/settings/email-oauth/start").status_code, 401)
        self.assertEqual(
            client.get("/api/settings/email-oauth/callback", params={"code": "x", "state": "y"}, follow_redirects=False).status_code,
            401,
        )
        self.assertEqual(client.post("/api/settings/email-oauth/disconnect").status_code, 401)

    def test_07_google_oauth_flow_fernet_gmail_api_backup_redaction_and_disconnect(self):
        """Uji penuh Google OAuth 2.0 (mock httpx): PKCE state, anti-tamper, Fernet DB, zero public leak, backup redaksi, Gmail API send (2 service), & disconnect."""
        oauth_env = {
            "GOOGLE_OAUTH_CLIENT_ID": "test-client-id.apps.googleusercontent.com",
            "GOOGLE_OAUTH_CLIENT_SECRET": "test-client-secret-xyz",
            "APP_BASE_URL": "http://127.0.0.1:8090",
        }
        gmail_sent_payloads = []

        class _FakeResp:
            def __init__(self, status_code, body):
                self.status_code = status_code
                self._body = body
                self.text = json.dumps(body)

            def json(self):
                return self._body

        class _FakeHttpxClient:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def post(self, url, data=None, json=None, headers=None):
                if "oauth2.googleapis.com/token" in url:
                    grant = (data or {}).get("grant_type")
                    if grant == "authorization_code":
                        return _FakeResp(200, {
                            "access_token": "ya29.mock-access-token-1",
                            "refresh_token": "1//mock-refresh-token-secret",
                            "expires_in": 3600,
                        })
                    if grant == "refresh_token":
                        return _FakeResp(200, {
                            "access_token": "ya29.mock-access-token-refreshed",
                            "expires_in": 3600,
                        })
                if "oauth2.googleapis.com/revoke" in url:
                    return _FakeResp(200, {})
                if "gmail.googleapis.com/gmail/v1/users/me/messages/send" in url:
                    gmail_sent_payloads.append({"url": url, "headers": headers, "json": json})
                    return _FakeResp(200, {"id": "mock-gmail-msg-1", "labelIds": ["SENT"]})
                return _FakeResp(404, {"error": "unexpected_url"})

            def get(self, url, headers=None):
                if "googleapis.com/oauth2/v2/userinfo" in url:
                    return _FakeResp(200, {"email": "tdc.oauth.sender@gmail.com", "verified_email": True})
                return _FakeResp(404, {"error": "unexpected_url"})

        from services.crypto_service import decrypt_secret, is_encrypted_secret
        from services.reservasi.google_oauth_email import clear_google_oauth_token_cache

        clear_google_oauth_token_cache()

        with patch.dict(os.environ, oauth_env), patch("services.reservasi.google_oauth_email.httpx.Client", _FakeHttpxClient):
            # 1. Start OAuth flow sebagai Admin
            r_start = client.post("/api/settings/email-oauth/start", headers=self.admin_hdr)
            self.assertEqual(r_start.status_code, 200, r_start.text)
            auth_url = r_start.json()["auth_url"]
            parsed_url = urllib.parse.urlparse(auth_url)
            q_params = urllib.parse.parse_qs(parsed_url.query)
            self.assertEqual(parsed_url.netloc, "accounts.google.com")
            self.assertEqual(q_params["code_challenge_method"][0], "S256")
            self.assertIn("https://www.googleapis.com/auth/gmail.send", q_params["scope"][0])
            self.assertIn("https://www.googleapis.com/auth/userinfo.email", q_params["scope"][0])
            self.assertNotIn("gmail.readonly", q_params["scope"][0])
            state_tok = q_params["state"][0]

            # 2. Callback menolak state palsu & menolak replay
            r_bad_state = client.get(
                "/api/settings/email-oauth/callback",
                params={"code": "fake", "state": "forged-state-xyz"},
                headers=self.admin_hdr,
                follow_redirects=False,
            )
            self.assertEqual(r_bad_state.status_code, 400)

            # 2b. Callback menolak state yang terikat pada admin_user_id berbeda (anti-session-fixation)
            from services.state_backend import get_state_backend
            get_state_backend().set_json(
                "google_oauth_email:other-admin-state",
                {
                    "admin_user_id": 999999,
                    "admin_nid": "OTHER_ADMIN",
                    "code_verifier": "verifier",
                    "redirect_uri": "http://127.0.0.1:8090/api/settings/email-oauth/callback",
                },
                ttl_seconds=120,
            )
            r_diff_uid = client.get(
                "/api/settings/email-oauth/callback",
                params={"code": "auth-code-valid-123", "state": "other-admin-state"},
                headers=self.admin_hdr,
                follow_redirects=False,
            )
            self.assertEqual(r_diff_uid.status_code, 400)

            # 3. Callback sah dengan state valid -> 302 redirect ke settings
            r_cb = client.get(
                "/api/settings/email-oauth/callback",
                params={"code": "auth-code-valid-123", "state": state_tok},
                headers=self.admin_hdr,
                follow_redirects=False,
            )
            self.assertEqual(r_cb.status_code, 302, r_cb.text)
            self.assertIn("/dashboard?view=settings&oauth=connected#settings", r_cb.headers["location"])

            # State single-use tidak bisa dipakai ulang
            r_replay = client.get(
                "/api/settings/email-oauth/callback",
                params={"code": "auth-code-valid-123", "state": state_tok},
                headers=self.admin_hdr,
                follow_redirects=False,
            )
            self.assertEqual(r_replay.status_code, 400)

            # 4. Cek token terenkripsi Fernet di DB & tersembunyi di /api/setting + /api/settings
            db = SessionLocal()
            try:
                rows = {r.setting_variable: r.setting_value for r in db.query(Setting).all()}
                self.assertEqual(rows.get("email_transport_mode"), "google_oauth")
                self.assertEqual(rows.get("google_oauth_email"), "tdc.oauth.sender@gmail.com")
                self.assertTrue(is_encrypted_secret(rows.get("google_oauth_refresh_token")))
                self.assertEqual(decrypt_secret(rows.get("google_oauth_refresh_token")), "1//mock-refresh-token-secret")
            finally:
                db.close()

            r_pub = client.get("/api/setting")
            self.assertEqual(r_pub.status_code, 200)
            for k in r_pub.json()["data"].keys():
                self.assertFalse(k.startswith("google_oauth_"), f"Bocoran publik: {k}")
                self.assertFalse(k.startswith("email_transport_"), f"Bocoran publik: {k}")

            r_adm = client.get("/api/settings", headers=self.admin_hdr)
            self.assertEqual(r_adm.status_code, 200)
            adm_d = r_adm.json()["data"]
            self.assertTrue(adm_d["has_google_oauth_token"])
            self.assertEqual(adm_d["google_oauth_refresh_token"], "")
            self.assertEqual(adm_d["google_oauth_access_token"], "")

            r_st = client.get("/api/settings/email-status", headers=self.admin_hdr)
            self.assertEqual(r_st.status_code, 200)
            st_json = r_st.json()
            self.assertEqual(st_json["transport_mode"], "google_oauth")
            self.assertTrue(st_json["oauth"]["connected"])
            self.assertEqual(st_json["oauth"]["email"], "tdc.oauth.sender@gmail.com")

            # 5. Backup snapshot wajib me-redaksi token OAuth
            r_bkp = client.post("/api/backup/create", headers=self.admin_hdr)
            self.assertEqual(r_bkp.status_code, 200, r_bkp.text)
            dl_url = r_bkp.json()["data"]["download_url"]
            r_dl = client.get(dl_url, headers=self.admin_hdr)
            self.assertEqual(r_dl.status_code, 200)
            snap_text = r_dl.content.decode("utf-8")
            self.assertNotIn("1//mock-refresh-token-secret", snap_text)
            self.assertNotIn("ya29.mock-access-token", snap_text)

            # 6. Kirim email via Gmail API di KEDUA service (Reservasi & Monitoring)
            with patch.dict(os.environ, {"PLN_ALLOW_OAUTH_IN_TEST": "1", "PLN_ALLOW_DB_SMTP_IN_TEST": "1"}):
                r_test_res = client.post(
                    "/api/settings/test-email",
                    headers=self.admin_hdr,
                    json={"to_email": "ahmaddafa1017@gmail.com", "mode": "google_oauth"},
                )
                self.assertEqual(r_test_res.status_code, 200, r_test_res.text)
                self.assertTrue(r_test_res.json()["status"], r_test_res.json())
                self.assertEqual(r_test_res.json()["mode"], "google_oauth")

                self.assertTrue(monitoring_mail.smtp_enabled(allow_db=True))
                mon_res = monitoring_mail.send_test_email("ahmaddafa1017@gmail.com", tipe="H-30")
                self.assertTrue(mon_res["terkirim"], mon_res)
                self.assertEqual(mon_res["mode"], "LIVE_GMAIL_OAUTH_SENT")

            self.assertEqual(len(gmail_sent_payloads), 2)
            raw_mime = base64.urlsafe_b64decode(gmail_sent_payloads[0]["json"]["raw"].encode("ascii")).decode("utf-8", errors="ignore")
            self.assertIn("tdc.oauth.sender@gmail.com", raw_mime)

            # 7. Disconnect menghapus token & kembali ke mode smtp
            r_disc = client.post("/api/settings/email-oauth/disconnect", headers=self.admin_hdr)
            self.assertEqual(r_disc.status_code, 200, r_disc.text)
            r_st2 = client.get("/api/settings/email-status", headers=self.admin_hdr)
            self.assertEqual(r_st2.json()["transport_mode"], "smtp")
            self.assertFalse(r_st2.json()["oauth"]["connected"])

    def test_08_google_oauth_db_app_config_and_popup_flow_without_env(self):
        """Simpan Client ID & Client Secret langsung dari Dashboard (tanpa .env), Fernet DB, backup redaksi, & pop-up callback."""
        class _FakeResp2:
            def __init__(self, status_code, body):
                self.status_code = status_code
                self._body = body
                self.text = json.dumps(body)

            def json(self):
                return self._body

        class _FakeHttpx2:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def post(self, url, data=None, json=None, headers=None):
                if "oauth2.googleapis.com/token" in url:
                    return _FakeResp2(200, {
                        "access_token": "ya29.db-app-access",
                        "refresh_token": "1//db-app-refresh",
                        "expires_in": 3600,
                    })
                if "oauth2.googleapis.com/revoke" in url:
                    return _FakeResp2(200, {})
                return _FakeResp2(404, {})

            def get(self, url, headers=None):
                if "googleapis.com/oauth2/v2/userinfo" in url:
                    return _FakeResp2(200, {"email": "db.oauth.admin@gmail.com", "verified_email": True})
                return _FakeResp2(404, {})

        from services.crypto_service import decrypt_secret, is_encrypted_secret
        from services.reservasi.google_oauth_email import clear_google_oauth_token_cache

        clear_google_oauth_token_cache()
        empty_env = {"GOOGLE_OAUTH_CLIENT_ID": "", "GOOGLE_OAUTH_CLIENT_SECRET": ""}

        with patch.dict(os.environ, empty_env), patch("services.reservasi.google_oauth_email.httpx.Client", _FakeHttpx2):
            # 1. Simpan Client ID & Client Secret langsung via endpoint Dashboard
            r_app = client.post(
                "/api/settings/email-oauth/app-config",
                headers=self.admin_hdr,
                json={
                    "client_id": "ui-saved-client.apps.googleusercontent.com",
                    "client_secret": "GOCSPX-ui-super-secret-999",
                },
            )
            self.assertEqual(r_app.status_code, 200, r_app.text)
            self.assertTrue(r_app.json()["data"]["configured_app"])

            # Verifikasi terenkripsi Fernet di DB, tidak bocor di /api/setting, ter-masking di /api/settings, ter-redaksi di backup
            db = SessionLocal()
            try:
                rows = {r.setting_variable: r.setting_value for r in db.query(Setting).all()}
                self.assertEqual(rows.get("google_oauth_client_id"), "ui-saved-client.apps.googleusercontent.com")
                self.assertTrue(is_encrypted_secret(rows.get("google_oauth_client_secret")))
                self.assertEqual(decrypt_secret(rows.get("google_oauth_client_secret")), "GOCSPX-ui-super-secret-999")
            finally:
                db.close()

            r_pub = client.get("/api/setting")
            for k in r_pub.json()["data"].keys():
                self.assertFalse(k.startswith("google_oauth_"), f"Bocoran publik: {k}")

            r_adm = client.get("/api/settings", headers=self.admin_hdr).json()["data"]
            self.assertTrue(r_adm["has_google_oauth_client_secret"])
            self.assertEqual(r_adm["google_oauth_client_secret"], "")

            r_bkp = client.post("/api/backup/create", headers=self.admin_hdr)
            snap_txt = client.get(r_bkp.json()["data"]["download_url"], headers=self.admin_hdr).content.decode("utf-8")
            self.assertNotIn("GOCSPX-ui-super-secret-999", snap_txt)

            # 2. Start OAuth dalam mode popup=True -> callback redirect ke /oauth-popup-result
            r_start = client.post("/api/settings/email-oauth/start", headers=self.admin_hdr, json={"popup": True})
            self.assertEqual(r_start.status_code, 200, r_start.text)
            q_params = urllib.parse.parse_qs(urllib.parse.urlparse(r_start.json()["auth_url"]).query)
            self.assertEqual(q_params["client_id"][0], "ui-saved-client.apps.googleusercontent.com")
            state_tok = q_params["state"][0]

            r_cb = client.get(
                "/api/settings/email-oauth/callback",
                params={"code": "popup-code-123", "state": state_tok},
                headers=self.admin_hdr,
                follow_redirects=False,
            )
            self.assertEqual(r_cb.status_code, 302)
            loc = r_cb.headers["location"]
            self.assertTrue(loc.startswith("/oauth-popup-result?oauth=connected"), loc)

            r_pop = client.get(loc)
            self.assertEqual(r_pop.status_code, 200)
            self.assertIn("tdc_google_oauth_done", r_pop.text)
            self.assertIn("db.oauth.admin@gmail.com", r_pop.text)

            # 3. Disconnect akun tetap mempertahankan Client ID & Client Secret tersimpan
            r_disc = client.post("/api/settings/email-oauth/disconnect", headers=self.admin_hdr)
            self.assertEqual(r_disc.status_code, 200)
            r_st = client.get("/api/settings/email-status", headers=self.admin_hdr).json()["oauth"]
            self.assertFalse(r_st["connected"])
            self.assertTrue(r_st["configured_app"])
            self.assertEqual(r_st["client_id"], "ui-saved-client.apps.googleusercontent.com")

    def test_09_google_oauth_popup_access_denied_and_dashboard_ux(self):
        client = TestClient(app)
        oauth_env = {
            "GOOGLE_OAUTH_CLIENT_ID": "ux-check-client.apps.googleusercontent.com",
            "GOOGLE_OAUTH_CLIENT_SECRET": "GOCSPX-ux-check-secret",
        }
        with patch.dict(os.environ, oauth_env):
            r_start = client.post("/api/settings/email-oauth/start", headers=self.admin_hdr, json={"popup": True})
            self.assertEqual(r_start.status_code, 200, r_start.text)
            q_params = urllib.parse.parse_qs(urllib.parse.urlparse(r_start.json()["auth_url"]).query)
            state_tok = q_params["state"][0]

            r_cb = client.get(
                "/api/settings/email-oauth/callback",
                params={"error": "access_denied", "state": state_tok},
                headers=self.admin_hdr,
                follow_redirects=False,
            )
            self.assertEqual(r_cb.status_code, 302)
            loc = r_cb.headers["location"]
            self.assertTrue(loc.startswith("/oauth-popup-result?oauth=error&nonce="), loc)

            r_pop = client.get(loc)
            self.assertEqual(r_pop.status_code, 200)
            self.assertIn("access_denied", r_pop.text)
            self.assertIn("Google Workspace", r_pop.text)

        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        dashboard_path = os.path.join(project_root, "views", "reservasi", "dashboard.html")
        with open(dashboard_path, "r", encoding="utf-8") as fh:
            html = fh.read()
        self.assertIn("Ganti Akun Google (Pop-up)", html)
        self.assertIn("Hubungkan Akun Google (1-Klik Pop-up)", html)
        self.assertIn("oauthRedirectUriDisplay", html)
        self.assertIn("Lanjutan (Advanced)", html)
        self.assertIn("Publish App (In Production)", html)
        self.assertNotIn("'http://127.0.0.1:8090/api/settings/email-oauth/callback'", html)


if __name__ == "__main__":
    unittest.main()
