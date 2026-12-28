# ============================================================================
# KATEGORI        : TESTING - AI COPILOT, RBAC 4-TIER & QUOTA
# FUNGSI          : Menguji adapter Omniroute/Gemini BYOK, RBAC 4-tier 20 tool AI,
#                   konfirmasi HitL, reset password non-plaintext, TTL cache, dan 429.
# CARI            : [CARI: test AI copilot, RBAC 4-tier AI, HitL AI, TTL cache AI, handler 429, Omniroute]
# TITIK UBAH UTAMA: _FakeHttpResp, _login_tdc, TestAiCopilotRbacAndQuota
# ============================================================================

"""
Test Suite Terpadu Stage 17: TDC Copilot (Dual-Mode Chat + Agent),
Multi-Provider Adapter (Omniroute + Google Gemini BYOK), Hard 4-Tier RBAC,
HitL Action Confirmation Cards, Non-Plaintext Password Reset + Audit Log,
TTL Read Cache, dan Limitasi Kuota / Handler 429.

Berjalan terisolasi penuh di SQLite sementara via tests/_isolated_env.py.
"""

import json
import os
import sys
import unittest
from datetime import date, timedelta
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

from fastapi.testclient import TestClient  # noqa: E402
from config.database import SessionLocal  # noqa: E402
from main import app  # noqa: E402
from models.fase3 import AuditLog  # noqa: E402
from models.master_sertifikasi import MasterJenisSertifikasi  # noqa: E402
from models.pegawai import Pegawai  # noqa: E402
from models.sertifikasi import Sertifikasi  # noqa: E402
from models.tdc_reservasi import Room  # noqa: E402
from models.user import User  # noqa: E402
from services import ai_copilot_service as cop_svc  # noqa: E402
from services import ai_tools_registry as reg  # noqa: E402

client = TestClient(app)


class _FakeHttpResp:
    def __init__(self, status_code: int, payload=None, text: str = ""):
        self.status_code = status_code
        self._payload = payload
        self.text = text or (json.dumps(payload) if payload is not None else "")

    def json(self):
        return self._payload if self._payload is not None else {}


def _login_tdc(username: str, pw: str = "pln12345"):
    r = client.post("/api/auth/login", json={"username_nid": username, "password": pw})
    client.cookies.clear()
    assert r.status_code == 200 and r.json().get("access_token"), r.text
    return r.json()


# Suite pengujian dual-mode AI Copilot, filter tool RBAC 4-tier, HitL, dan kuota
class TestAiCopilotRbacAndQuota(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cop_svc.reset_rate_limits_for_tests()
        reg.invalidate_copilot_cache()

        adm = _login_tdc("8810001A", "pln12345")
        cls.admin_hdr = {"Authorization": f"Bearer {adm['access_token']}"}
        cls.staff_hdr = {"Authorization": f"Bearer {_login_tdc('9210002B', 'pln12345')['access_token']}"}
        cls.mgmt_hdr = {"Authorization": f"Bearer {_login_tdc('8510003C', 'pln12345')['access_token']}"}
        cls.viewer_hdr = {"Authorization": f"Bearer {_login_tdc('9510004D', 'pln12345')['access_token']}"}

        # Seed pegawai & sertifikat pihak lain agar isolasi NID Viewer dapat diuji ketat
        db = SessionLocal()
        try:
            if db.query(Room).count() == 0:
                db.add(
                    Room(
                        room_nama="Ruang Copilot Test A",
                        room_kapasitas=25,
                        room_lokasi="Lantai 1",
                        room_keterangan="Proyektor & Audio",
                    )
                )

            ref_peg = db.query(Pegawai).first()
            ref_jabatan_id = ref_peg.id_jabatan if ref_peg else 1

            other_peg = db.query(Pegawai).filter(Pegawai.nid == "7799001Z").first()
            if not other_peg:
                other_peg = Pegawai(
                    nid="7799001Z",
                    nama_lengkap="Zaki Rahasia Lain",
                    id_jabatan=ref_jabatan_id,
                    unit_kerja="Unit Proteksi",
                    email_korporat="zaki.lain@pln-npservices.com",
                )
                db.add(other_peg)
                db.flush()

            mj = db.query(MasterJenisSertifikasi).first()
            if not mj:
                mj = MasterJenisSertifikasi(
                    kode_sertifikasi="COP-TEST-03",
                    nama_sertifikasi="Uji Copilot 3 Tahun",
                    masa_berlaku_tahun=3,
                )
                db.add(mj)
                db.flush()

            if db.query(Sertifikasi).filter(Sertifikasi.id_pegawai == other_peg.id_pegawai).count() == 0:
                today = date.today()
                db.add(
                    Sertifikasi(
                        id_pegawai=other_peg.id_pegawai,
                        id_jenis_sertifikasi=mj.id_jenis_sertifikasi,
                        nomor_sertifikat="CERT-PRIV-999",
                        judul_sertifikasi="Rahasia Milik Zaki Saja",
                        tahun_sertifikasi=today.year,
                        tgl_terbit=today - timedelta(days=30),
                        tgl_expired=today + timedelta(days=300),
                        status_masa_berlaku="AKTIF",
                    )
                )

            # Sertifikat khusus Viewer 9510004D bila belum ada
            v_peg = db.query(Pegawai).filter(Pegawai.nid == "9510004D").first()
            if v_peg and db.query(Sertifikasi).filter(Sertifikasi.id_pegawai == v_peg.id_pegawai).count() == 0:
                today = date.today()
                db.add(
                    Sertifikasi(
                        id_pegawai=v_peg.id_pegawai,
                        id_jenis_sertifikasi=mj.id_jenis_sertifikasi,
                        nomor_sertifikat="CERT-BUDI-101",
                        judul_sertifikasi="Sertifikat Milik Budi Sendiri",
                        tahun_sertifikasi=today.year,
                        tgl_terbit=today - timedelta(days=15),
                        tgl_expired=today + timedelta(days=200),
                        status_masa_berlaku="AKTIF",
                    )
                )

            db.commit()
        finally:
            db.close()

        # Pastikan target akun reset password khusus ada (7799002R) — di luar transaksi db terbuka agar tidak lock SQLite
        client.post(
            "/api/user/save",
            headers=cls.admin_hdr,
            json={
                "nid": "7799002R",
                "username": "7799002R",
                "fullname": "Target Reset Password",
                "email": "target.reset@pln-npservices.com",
                "unit_kerja": "Unit Uji",
                "monitoring_role": "viewer",
                "reservasi_role": "user",
                "password": "OldPassword99!",
                "is_active": 1,
            },
        )

    def setUp(self):
        client.cookies.clear()
        cop_svc.reset_rate_limits_for_tests()
        reg.invalidate_copilot_cache()

    def test_01_public_and_admin_settings_never_leak_api_keys(self):
        # Non-admin ditolak untuk mengakses /api/ai/settings
        self.assertIn(client.get("/api/ai/settings").status_code, (401, 403))
        self.assertIn(client.get("/api/ai/settings", headers=self.staff_hdr).status_code, (401, 403))
        self.assertIn(client.get("/api/ai/settings", headers=self.viewer_hdr).status_code, (401, 403))

        secret_key = "AIzaSyTestSuperSecretKeyNeverLeak007"
        res_save = client.post(
            "/api/ai/settings",
            headers=self.admin_hdr,
            json={
                "ai_provider": "gemini",
                "ai_gemini_model": "gemini-3.5-flash-lite",
                "ai_api_key": secret_key,
            },
        )
        self.assertEqual(res_save.status_code, 200, res_save.text)

        # Endpoint publik /api/setting tidak boleh membocorkan var ai_* ataupun SMTP
        pub = client.get("/api/setting")
        self.assertEqual(pub.status_code, 200)
        pub_raw = pub.text
        self.assertNotIn(secret_key, pub_raw)
        self.assertNotIn("ai_api_key", pub_raw)
        self.assertNotIn("smtp_password", pub_raw)

        # Admin GET /api/ai/settings harus masked & flag has_ai_api_key=True
        adm_ai = client.get("/api/ai/settings", headers=self.admin_hdr)
        self.assertEqual(adm_ai.status_code, 200, adm_ai.text)
        self.assertNotIn(secret_key, adm_ai.text)
        self.assertTrue(adm_ai.json()["data"]["has_ai_api_key"])

        # Endpoint admin /api/settings legacy juga tetap masking
        adm_gen = client.get("/api/settings", headers=self.admin_hdr)
        self.assertEqual(adm_gen.status_code, 200)
        self.assertNotIn(secret_key, adm_gen.text)

        # Status AI publik juga tidak boleh pernah membocorkan key
        st = client.get("/api/ai/status")
        self.assertEqual(st.status_code, 200)
        self.assertNotIn(secret_key, st.text)

        # Provider non-Gemini (mis. omniroute) wajib ditolak 400
        res_bad_prov = client.post(
            "/api/ai/settings",
            headers=self.admin_hdr,
            json={"ai_provider": "omniroute"},
        )
        self.assertEqual(res_bad_prov.status_code, 400, res_bad_prov.text)

        # Kembalikan default ke gemini untuk skenario uji lain
        client.post(
            "/api/ai/settings",
            headers=self.admin_hdr,
            json={"ai_provider": "gemini", "ai_gemini_model": "gemini-3.5-flash-lite"},
        )

    def test_02_rbac_tier_status_and_tool_filtering(self):
        guest_st = client.get("/api/ai/status").json()
        self.assertEqual(guest_st["tier"], "guest")
        self.assertFalse(guest_st["can_access_dashboard"])
        self.assertEqual(
            set(guest_st["tools_chat"]),
            {
                "get_tdc_facility_and_rules",
                "search_tdc_training_catalog",
                "get_tdc_website_info",
                "find_free_slots",
                "track_reservation",
                "generate_ui_navigation_action",
            },
        )
        self.assertNotIn("search_monitoring_overview", guest_st["tools_agent"])
        self.assertNotIn("reset_user_password_admin", guest_st["tools_agent"])

        viewer_st = client.get("/api/ai/status", headers=self.viewer_hdr).json()
        self.assertEqual(viewer_st["tier"], "viewer")
        self.assertIn("search_tdc_training_catalog", viewer_st["tools_chat"])
        self.assertIn("get_tdc_website_info", viewer_st["tools_chat"])
        self.assertIn("get_my_certificates_summary", viewer_st["tools_chat"])
        self.assertIn("get_my_reservations", viewer_st["tools_chat"])
        self.assertIn("create_reservation_preview", viewer_st["tools_agent"])
        self.assertIn("cancel_own_booking", viewer_st["tools_agent"])
        self.assertNotIn("search_monitoring_overview", viewer_st["tools_agent"])
        self.assertNotIn("preview_batch_approval", viewer_st["tools_agent"])

        mgmt_st = client.get("/api/ai/status", headers=self.mgmt_hdr).json()
        self.assertEqual(mgmt_st["tier"], "manajemen")
        self.assertIn("search_monitoring_overview", mgmt_st["tools_chat"])
        self.assertIn("get_compliance_kpi", mgmt_st["tools_chat"])
        self.assertIn("search_agendas_or_bookings", mgmt_st["tools_chat"])
        self.assertNotIn("preview_batch_approval", mgmt_st["tools_agent"])
        self.assertNotIn("reject_agenda", mgmt_st["tools_agent"])
        self.assertNotIn("bridge_jadwal_sync", mgmt_st["tools_agent"])
        self.assertNotIn("reset_user_password_admin", mgmt_st["tools_agent"])

        staff_st = client.get("/api/ai/status", headers=self.staff_hdr).json()
        self.assertEqual(staff_st["tier"], "staff")
        self.assertIn("preview_batch_approval", staff_st["tools_agent"])
        self.assertIn("reject_agenda", staff_st["tools_agent"])
        self.assertIn("bridge_jadwal_sync", staff_st["tools_agent"])
        self.assertNotIn("list_user_accounts_admin", staff_st["tools_agent"])
        self.assertNotIn("reset_user_password_admin", staff_st["tools_agent"])

        admin_st = client.get("/api/ai/status", headers=self.admin_hdr).json()
        self.assertEqual(admin_st["tier"], "admin")
        self.assertIn("list_user_accounts_admin", admin_st["tools_chat"])
        self.assertIn("reset_user_password_admin", admin_st["tools_agent"])

    def test_03_backend_hard_guard_and_viewer_nid_scoping(self):
        db = SessionLocal()
        try:
            guest_caps = reg.resolve_copilot_caps(None, "127.0.0.1")
            res_g = reg.execute_tool_call("search_monitoring_overview", {}, db, guest_caps, None, "agent")
            self.assertTrue(res_g.get("forbidden"))

            mgmt_caps = reg.resolve_copilot_caps(
                {"id_user": 3, "nid": "8510003C", "monitoring_role": "manajemen", "reservasi_role": "manajemen"},
                "u3",
            )
            res_m = reg.execute_tool_call("preview_batch_approval", {"approve_all": True}, db, mgmt_caps, None, "agent")
            self.assertTrue(res_m.get("forbidden"))

            staff_caps = reg.resolve_copilot_caps(
                {"id_user": 2, "nid": "9210002B", "monitoring_role": "staff", "reservasi_role": "staff", "can_approve_reservasi": True},
                "u2",
            )
            res_s = reg.execute_tool_call("reset_user_password_admin", {"nid": "9510004D"}, db, staff_caps, None, "agent")
            self.assertTrue(res_s.get("forbidden"))

            viewer_caps = reg.resolve_copilot_caps(
                {"id_user": 4, "nid": "9510004D", "monitoring_role": "viewer", "reservasi_role": "user"},
                "u4",
            )
            res_v = reg.execute_tool_call("get_my_certificates_summary", {}, db, viewer_caps, None, "chat")
            self.assertEqual(res_v["pegawai"]["nid"], "9510004D")
            raw_json = json.dumps(res_v)
            self.assertNotIn("7799001Z", raw_json)
            self.assertNotIn("CERT-PRIV-999", raw_json)
        finally:
            db.close()

    def test_04_gemini_only_and_thinking_config_adapters(self):
        captured = []

        async def _fake_post(url, payload, headers, timeout=35.0):
            captured.append((url, payload, headers))
            return _FakeHttpResp(
                200,
                {
                    "candidates": [{"content": {"parts": [{"text": "Ringkasan Gemini siap."}]}}],
                    "usageMetadata": {"totalTokenCount": 42},
                },
            )

        with patch.object(cop_svc, "_post_json_with_ipv4_fallback", side_effect=_fake_post):
            # 1) Provider omniroute / non-Gemini ditolak 400
            r_omni = client.post(
                "/api/ai/chat",
                headers={
                    **self.viewer_hdr,
                    "X-AI-Provider": "omniroute",
                    "X-AI-Model": "Agent",
                    "X-AI-Api-Key": "sk-test-omni",
                },
                json={"message": "Halo copilot", "mode": "chat", "portal": "reservasi", "history": []},
            )
            self.assertEqual(r_omni.status_code, 400, r_omni.text)

            # 2) Gemini Chat -> thinkingLevel minimal, maxOutputTokens 768
            r_gem_chat = client.post(
                "/api/ai/chat",
                headers={
                    **self.viewer_hdr,
                    "X-AI-Provider": "gemini",
                    "X-AI-Model": "gemini-3.5-flash-lite",
                    "X-AI-Api-Key": "AIzaClientByok123",
                },
                json={"message": "Status sertifikat saya", "mode": "chat", "portal": "monitoring", "history": []},
            )
            self.assertEqual(r_gem_chat.status_code, 200, r_gem_chat.text)
            self.assertEqual(r_gem_chat.json()["thinking_level"], "minimal")
            gem_chat_url, gem_chat_payload, gem_chat_hdr = captured[-1]
            self.assertIn("gemini-3.5-flash-lite:generateContent", gem_chat_url)
            self.assertEqual(gem_chat_hdr.get("x-goog-api-key"), "AIzaClientByok123")
            self.assertEqual(gem_chat_payload["generationConfig"]["thinkingConfig"]["thinkingLevel"], "minimal")
            self.assertEqual(gem_chat_payload["generationConfig"]["maxOutputTokens"], 768)

            # 3) Gemini Agent -> thinkingLevel medium, maxOutputTokens 1536
            r_gem_agent = client.post(
                "/api/ai/chat",
                headers={
                    **self.viewer_hdr,
                    "X-AI-Provider": "gemini",
                    "X-AI-Model": "gemini-3.5-flash-lite",
                    "X-AI-Api-Key": "AIzaClientByok123",
                },
                json={"message": "Buka daftar sertifikat saya", "mode": "agent", "portal": "monitoring", "history": []},
            )
            self.assertEqual(r_gem_agent.status_code, 200, r_gem_agent.text)
            self.assertEqual(r_gem_agent.json()["thinking_level"], "medium")
            _, gem_agent_payload, _ = captured[-1]
            self.assertEqual(gem_agent_payload["generationConfig"]["thinkingConfig"]["thinkingLevel"], "medium")
            self.assertEqual(gem_agent_payload["generationConfig"]["maxOutputTokens"], 1536)

    def test_05_agent_hitl_admin_password_reset_and_audit(self):
        step_counter = {"n": 0}

        async def _fake_agent_reset(url, payload, headers, timeout=35.0):
            step_counter["n"] += 1
            if step_counter["n"] == 1:
                return _FakeHttpResp(
                    200,
                    {
                        "candidates": [
                            {
                                "content": {
                                    "parts": [
                                        {
                                            "functionCall": {
                                                "name": "reset_user_password_admin",
                                                "args": {"nid": "7799002R"},
                                            }
                                        }
                                    ]
                                }
                            }
                        ],
                        "usageMetadata": {"totalTokenCount": 55},
                    },
                )
            return _FakeHttpResp(
                200,
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"text": "Kartu konfirmasi reset password akun 7799002R telah disiapkan."}
                                ]
                            }
                        }
                    ],
                    "usageMetadata": {"totalTokenCount": 30},
                },
            )

        with patch.object(cop_svc, "_post_json_with_ipv4_fallback", side_effect=_fake_agent_reset):
            res_chat = client.post(
                "/api/ai/chat",
                headers={
                    **self.admin_hdr,
                    "X-AI-Provider": "gemini",
                    "X-AI-Api-Key": "AIzaAdminResetTest",
                },
                json={"message": "Reset password akun 7799002R", "mode": "agent", "portal": "dashboard", "history": []},
            )
        self.assertEqual(res_chat.status_code, 200, res_chat.text)
        body = res_chat.json()
        self.assertEqual(len(body["pending_actions"]), 1)
        pa = body["pending_actions"][0]
        self.assertEqual(pa["action_type"], "reset_user_password")
        self.assertNotIn("OldPassword99!", json.dumps(pa))

        # Staff mencoba konfirmasi action milik Admin -> WAJIB 403
        res_cross = client.post(
            "/api/ai/agent/confirm",
            headers=self.staff_hdr,
            json={"action_id": pa["action_id"], "decision": "confirm"},
        )
        self.assertEqual(res_cross.status_code, 403, res_cross.text)

        # Admin mengonfirmasi -> password bcrypt diperbarui + 1x temp password + audit log
        res_ok = client.post(
            "/api/ai/agent/confirm",
            headers=self.admin_hdr,
            json={"action_id": pa["action_id"], "decision": "confirm"},
        )
        self.assertEqual(res_ok.status_code, 200, res_ok.text)
        ok_data = res_ok.json()
        self.assertEqual(ok_data["status"], "executed")
        temp_pw = ok_data.get("one_time_temp_password")
        self.assertTrue(temp_pw and len(temp_pw) >= 8)

        # Password lama gagal login (/api/auth/login -> 401, /auth/login -> status False), password sementara berhasil
        old_strict = client.post("/api/auth/login", json={"username_nid": "7799002R", "password": "OldPassword99!"})
        self.assertEqual(old_strict.status_code, 401)
        old_login = client.post("/auth/login", json={"username": "7799002R", "password": "OldPassword99!"})
        self.assertFalse(old_login.json().get("status"))
        new_login = client.post("/auth/login", json={"username": "7799002R", "password": temp_pw})
        client.cookies.clear()
        self.assertEqual(new_login.status_code, 200, new_login.text)
        self.assertTrue(new_login.json().get("status"))

        # Single-use token: replay dengan action_id sama harus 400
        res_replay = client.post(
            "/api/ai/agent/confirm",
            headers=self.admin_hdr,
            json={"action_id": pa["action_id"], "decision": "confirm"},
        )
        self.assertEqual(res_replay.status_code, 400)

        db = SessionLocal()
        try:
            aud = (
                db.query(AuditLog)
                .filter(AuditLog.aksi == "RESET_PASSWORD_AI", AuditLog.entitas_id == "7799002R")
                .first()
            )
            self.assertIsNotNone(aud)
            self.assertNotIn(temp_pw, aud.rincian or "")
        finally:
            db.close()

    def test_06_ttl_cache_reuse_invalidation_and_quota_429_handler(self):
        db = SessionLocal()
        try:
            guest_caps = reg.resolve_copilot_caps(None, "127.0.0.1")
            tomorrow = (date.today() + timedelta(days=1)).isoformat()
            r1 = reg.execute_tool_call("find_free_slots", {"date": tomorrow}, db, guest_caps, None, "chat")
            r2 = reg.execute_tool_call("find_free_slots", {"date": tomorrow}, db, guest_caps, None, "chat")
            self.assertIs(r1, r2)
            self.assertGreaterEqual(len(reg._READ_CACHE), 1)
            reg.invalidate_copilot_cache()
            self.assertEqual(len(reg._READ_CACHE), 0)
            r3 = reg.execute_tool_call("find_free_slots", {"date": tomorrow}, db, guest_caps, None, "chat")
            self.assertIsNot(r1, r3)
        finally:
            db.close()

        # Simulasi upstream 429 menghasilkan error 429 yang ramah bahasa Indonesia
        async def _fake_429(url, payload, headers, timeout=35.0):
            return _FakeHttpResp(429, {"error": {"message": "RESOURCE_EXHAUSTED"}})

        with patch.object(cop_svc, "_post_json_with_ipv4_fallback", side_effect=_fake_429):
            res_429 = client.post(
                "/api/ai/chat",
                headers={
                    **self.viewer_hdr,
                    "X-AI-Provider": "gemini",
                    "X-AI-Api-Key": "AIzaClient429",
                },
                json={"message": "Halo", "mode": "chat", "portal": "reservasi", "history": []},
            )
            self.assertEqual(res_429.status_code, 429)
            self.assertIn("Kuota/Rate Limit", res_429.json()["detail"])
            self.assertIn("BYOK", res_429.json()["detail"])

        # Uji enforcement kuota Guest per-menit
        async def _fake_ok(url, payload, headers, timeout=35.0):
            return _FakeHttpResp(
                200,
                {
                    "candidates": [{"content": {"parts": [{"text": "OK"}]}}],
                    "usageMetadata": {"totalTokenCount": 5},
                },
            )

        with patch.object(cop_svc, "_post_json_with_ipv4_fallback", side_effect=_fake_ok):
            for _ in range(8):
                ok_g = client.post(
                    "/api/ai/chat",
                    headers={"X-AI-Provider": "gemini", "X-AI-Api-Key": "AIzaGuestRateLimitTest"},
                    json={"message": "Cek jadwal", "mode": "chat", "portal": "reservasi", "history": []},
                )
                self.assertEqual(ok_g.status_code, 200)
            blocked_g = client.post(
                "/api/ai/chat",
                headers={"X-AI-Provider": "gemini", "X-AI-Api-Key": "AIzaGuestRateLimitTest"},
                json={"message": "Ke-9", "mode": "chat", "portal": "reservasi", "history": []},
            )
            self.assertEqual(blocked_g.status_code, 429)

    def test_07_unified_auto_intent_routing_and_safe_json_pruning(self):
        guest_caps = reg.resolve_copilot_caps(None, "127.0.0.1")
        admin_caps = reg.resolve_copilot_caps(
            {"user_id": 1, "role": "admin", "reservasi_role": "admin", "is_reservasi_admin": True, "can_res_approve": True},
            "127.0.0.1",
        )

        # Intent classifier: guidance & read -> chat, write/draft -> agent
        m1, g1 = cop_svc.classify_auto_intent("Bagaimana cara mengajukan reservasi manual?", [], "reservasi", guest_caps)
        self.assertEqual((m1, g1), ("chat", "guidance"))

        m2, g2 = cop_svc.classify_auto_intent("Ruangan apa saja yang tersedia besok jam 09:00?", [], "reservasi", guest_caps)
        self.assertEqual((m2, g2), ("chat", "reservasi_read"))

        m3, g3 = cop_svc.classify_auto_intent("Tolong buatkan draft reservasi Ruang 301 besok jam 09:00-11:00", [], "reservasi", guest_caps)
        self.assertEqual((m3, g3), ("agent", "reservasi_action"))

        # Intent-scoped schema shrinking saves input tokens vs full 20-tool dump
        guidance_tools = reg.get_allowed_tools_for_intent(admin_caps, "chat", "guidance")
        self.assertEqual(set(guidance_tools.keys()), {"get_tdc_facility_and_rules", "generate_ui_navigation_action"})
        self.assertLess(len(reg.get_allowed_tools_for_intent(admin_caps, "chat", "reservasi_read")), len(reg.get_allowed_tools(admin_caps, "agent")))

        # Safe JSON pruning MUST remain parseable even under tight max_chars
        huge = {"items": [{"nama": "Peserta_" + ("X" * 500), "idx": i} for i in range(25)]}
        pruned = reg.prune_tool_output_for_llm(huge, max_chars=900)
        self.assertLessEqual(len(pruned), 900)
        parsed = json.loads(pruned)
        self.assertIsInstance(parsed, dict)

        # UI deep-link actions for self-service booking & tracking
        db = SessionLocal()
        try:
            nav_book = reg.execute_tool_call("generate_ui_navigation_action", {"target_portal": "reservasi", "view": "book"}, db, guest_caps, None, "chat")
            self.assertEqual(nav_book["ui_action"]["url"], "/?open_add=1")
            nav_track = reg.execute_tool_call("generate_ui_navigation_action", {"target_portal": "reservasi", "view": "track"}, db, guest_caps, None, "chat")
            self.assertEqual(nav_track["ui_action"]["url"], "/?open_track=1")
        finally:
            db.close()

        # Status & Unified auto chat API endpoint checks
        st = client.get("/api/ai/status", headers=self.admin_hdr).json()
        self.assertTrue(st.get("unified"))
        self.assertEqual(st.get("default_mode"), "auto")
        self.assertGreaterEqual(len(st.get("tools_unified") or []), 18)

        async def _fake_gemini_ok(url, payload, headers, timeout=35.0):
            return _FakeHttpResp(
                200,
                {
                    "candidates": [{"content": {"parts": [{"text": "Panduan langkah manual reservasi siap."}]}}],
                    "usageMetadata": {"totalTokenCount": 42},
                },
            )

        with patch.object(cop_svc, "_post_json_with_ipv4_fallback", side_effect=_fake_gemini_ok):
            r_guide = client.post(
                "/api/ai/chat",
                headers={**self.viewer_hdr, "X-AI-Provider": "gemini", "X-AI-Api-Key": "AIzaUnifiedTest"},
                json={"message": "Bagaimana cara mengajukan reservasi manual?", "mode": "auto", "portal": "reservasi", "history": []},
            )
            self.assertEqual(r_guide.status_code, 200, r_guide.text)
            self.assertEqual(r_guide.json()["mode"], "chat")
            self.assertEqual(r_guide.json()["thinking_level"], "minimal")

            r_act = client.post(
                "/api/ai/chat",
                headers={**self.viewer_hdr, "X-AI-Provider": "gemini", "X-AI-Api-Key": "AIzaUnifiedTest"},
                json={"message": "Buatkan draft reservasi Ruang 301 besok jam 09:00-11:00", "mode": "auto", "portal": "reservasi", "history": []},
            )
            self.assertEqual(r_act.status_code, 200, r_act.text)
            self.assertEqual(r_act.json()["mode"], "agent")
            self.assertEqual(r_act.json()["thinking_level"], "medium")

    def test_08_multi_turn_sticky_router_sanitizer_tool_loop_and_peserta(self):
        admin_caps = reg.resolve_copilot_caps(
            {"id_user": 1, "nid": "8810001A", "role": "admin", "reservasi_role": "admin", "can_approve_reservasi": True},
            "127.0.0.1",
        )

        # 1) Kata kerja informal Indonesia & skenario multi-turn Ruang 201 + 202 tetap sticky di agent
        self.assertEqual(
            cop_svc.classify_auto_intent("tolong mesein ruangan 201 dan 202 hari ini jam 12-14", [], "reservasi", admin_caps),
            ("agent", "reservasi_action"),
        )
        self.assertEqual(
            cop_svc.classify_auto_intent("kok kamu ga buatin reservasinya?", [], "reservasi", admin_caps),
            ("agent", "reservasi_action"),
        )

        hist_turn1 = [
            {"role": "user", "content": "Tolong pesankan ruang 201 internal 10 org Test Internal ADMIN dan 202 eksternal 9 org Test External ADMIN hari ini jam 12-14"},
            {
                "role": "assistant",
                "content": (
                    "Draf reservasi untuk Ruangan 201 telah disiapkan.\n"
                    "Namun untuk Ruangan 202 dengan kategori EKSTERNAL, data Asal Instansi/Perusahaan belum disertakan.\n"
                    '[Info Sistem: Kartu "Ajukan Reservasi: Ruang 201" (DIEKSEKUSI: Reservasi REV-20261201-95DB54 berhasil dibuat)]'
                ),
            },
        ]
        self.assertEqual(
            cop_svc.classify_auto_intent("untk yang 202 pemohonnya juga ADMIN", hist_turn1, "reservasi", admin_caps),
            ("agent", "reservasi_action"),
        )
        self.assertEqual(
            cop_svc.classify_auto_intent(
                "lho untuk yang 202 itu kan hari ini dan jam 12-14 wib juga. terus kategorinya untuk yang 202 itu eksternal dan nama kegiatannya adalah Test External",
                hist_turn1,
                "reservasi",
                admin_caps,
            ),
            ("agent", "reservasi_action"),
        )

        hist_turn3 = hist_turn1 + [
            {"role": "user", "content": "untuk yang 202 eksternal nama kegiatan Test External"},
            {
                "role": "assistant",
                "content": "Baik, data Ruang 202 lengkap kecuali Asal Instansi: (Mohon sebutkan nama instansi/perusahaan eksternal pengaju).",
            },
        ]
        self.assertEqual(
            cop_svc.classify_auto_intent("PT pertamnia", hist_turn3, "reservasi", admin_caps),
            ("agent", "reservasi_action"),
        )

        # Pivot bersih ke chat setelah kartu selesai tanpa pertanyaan lanjutan atau saat pindah topik
        hist_done = [
            {"role": "user", "content": "Buatkan reservasi ruang 201"},
            {"role": "assistant", "content": 'Kartu disiapkan.\n[Info Sistem: Kartu "Ajukan Reservasi: Ruang 201" (DIEKSEKUSI: Reservasi REV-1 berhasil dibuat)]'},
        ]
        self.assertEqual(
            cop_svc.classify_auto_intent("Ruangan mana yang kosong besok?", hist_done, "reservasi", admin_caps),
            ("chat", "reservasi_read"),
        )
        self.assertEqual(
            cop_svc.classify_auto_intent("Berapa sertifikat expired saat ini?", hist_turn3, "reservasi", admin_caps),
            ("chat", "monitoring_read"),
        )
        self.assertEqual(
            cop_svc.classify_auto_intent("terima kasih", hist_turn3, "reservasi", admin_caps)[0],
            "chat",
        )

        # 2) Output sanitizer & history cleaner menghapus raw HTML button & JSON internal
        dirty = (
            "Data lengkap:\n- Ruangan: Ruang 202\n\n"
            "```json\n{\"target_portal\": \"reservasi\", \"view\": \"book\"}\n```\n"
            '<div style="display: flex; gap: 10px;">\n'
            '<button onclick="window.location.href=\'/?view=book\'" style="background: #0066cc;">Buka Form Reservasi</button>\n'
            "</div>"
        )
        cleaned = cop_svc._sanitize_copilot_reply(dirty)
        self.assertIn("- Ruangan: Ruang 202", cleaned)
        self.assertNotIn("<div", cleaned.lower())
        self.assertNotIn("<button", cleaned.lower())
        self.assertNotIn("onclick=", cleaned.lower())
        self.assertNotIn("target_portal", cleaned)

        trimmed = cop_svc._trim_history([{"role": "assistant", "content": dirty}], "agent")
        self.assertEqual(len(trimmed), 1)
        self.assertNotIn("<button", trimmed[0]["content"])
        self.assertNotIn("target_portal", trimmed[0]["content"])

        # 3) System prompt melarang raw HTML/JSON & mengizinkan ADMIN membuat reservasi EKSTERNAL
        sp = cop_svc._build_system_prompt("reservasi", "agent", admin_caps, True)
        self.assertIn("DILARANG KERAS menulis tag HTML", sp)
        self.assertIn("TETAP BOLEH mengajukan reservasi kategori `EKSTERNAL`", sp)

        # 4) Loop Gemini v1beta: mode NONE pada langkah final, forbidden tool tidak masuk tools_used, & error spesifik muncul
        captured_payloads = []

        async def _fake_max_iters_chat(url, payload, headers, timeout=35.0):
            captured_payloads.append(payload)
            if len(captured_payloads) == 1:
                return _FakeHttpResp(
                    200,
                    {
                        "candidates": [{"content": {"parts": [{"functionCall": {"name": "create_reservation", "args": {}}}]}}],
                        "usageMetadata": {"totalTokenCount": 20},
                    },
                )
            if len(captured_payloads) == 2:
                return _FakeHttpResp(
                    200,
                    {
                        "candidates": [{"content": {"parts": [{"functionCall": {"name": "find_free_slots", "args": {"date": "2030-01-01"}}}]}}],
                        "usageMetadata": {"totalTokenCount": 20},
                    },
                )
            # Step 3 (last step chat max_iters=3): harus menerima tools + toolConfig NONE; return text kosong -> harus tampilkan error spesifik
            return _FakeHttpResp(
                200,
                {
                    "candidates": [{"content": {"parts": []}}],
                    "usageMetadata": {"totalTokenCount": 10},
                },
            )

        with patch.object(cop_svc, "_post_json_with_ipv4_fallback", side_effect=_fake_max_iters_chat):
            r_loop = client.post(
                "/api/ai/chat",
                headers={**self.admin_hdr, "X-AI-Provider": "gemini", "X-AI-Api-Key": "AIzaLoopTestKey"},
                json={"message": "Cek slot besok", "mode": "chat", "portal": "reservasi", "history": []},
            )
        self.assertEqual(r_loop.status_code, 200, r_loop.text)
        body_loop = r_loop.json()
        self.assertNotIn("create_reservation", body_loop["tools_used"])
        self.assertIn("find_free_slots", body_loop["tools_used"])
        self.assertIn("Akses ditolak", body_loop["reply"])
        self.assertNotEqual(body_loop["reply"], "Permintaan telah diproses berdasarkan data sistem TDC.")
        self.assertEqual(len(captured_payloads), 3)
        self.assertIn("tools", captured_payloads[-1])
        self.assertEqual(captured_payloads[-1]["toolConfig"]["functionCallingConfig"]["mode"], "NONE")

        # 5) create_reservation_preview mendukung jumlah_peserta + fallback email ADMIN saat kategori EKSTERNAL
        target_day = (date.today() + timedelta(days=9)).isoformat()
        with SessionLocal() as db:
            rm = db.query(Room).first()
            self.assertIsNotNone(rm)
            prev_ext = reg.execute_tool_call(
                "create_reservation_preview",
                {
                    "room_id_or_name": str(rm.room_id),
                    "agenda_nama": "Test External",
                    "tgl_agenda": target_day,
                    "waktu": "12:00",
                    "waktu_selesai": "14:00",
                    "agenda_pic_nama": "ADMIN",
                    "agenda_pic_email": "ADMIN",
                    "kategori_pemohon": "EKSTERNAL",
                    "agenda_pic_instansi": "PT Pertamina",
                    "jumlah_peserta": 999,
                },
                db,
                admin_caps,
                {"id_user": 1, "nid": "8810001A", "email": "admin.tdc@plnnusantarapower.co.id"},
                "agent",
            )
            self.assertEqual(prev_ext.get("status"), "awaiting_confirmation", prev_ext)
            pa_ext = prev_ext["pending_action"]
            joined_sum = "\n".join(pa_ext["summary_lines"])
            self.assertIn("EKSTERNAL (PT Pertamina)", joined_sum)
            self.assertIn("Peserta: 999 orang", joined_sum)
            self.assertTrue(pa_ext.get("warnings"), "Harus ada peringatan kapasitas jika peserta > kapasitas ruangan")

    def test_09_anti_hallucination_grounding_and_contact_redirect(self):
        guest_caps = reg.resolve_copilot_caps(None, "127.0.0.1")

        # 1) System prompt wajib berisi aturan anti-halusinasi & kalimat penolakan persis + redirect Kontak Kami
        for mode in ("chat", "agent"):
            sp = cop_svc._build_system_prompt("reservasi", mode, guest_caps, True)
            self.assertIn("ATURAN ANTI-HALUSINASI", sp)
            self.assertIn(cop_svc.FALLBACK_REFUSAL_REPLY, sp)
            self.assertIn("view='contact'", sp)
            self.assertIn("DILARANG KERAS berhalusinasi", sp)

        # 2) Pertanyaan seputar resepsionis/kontak/jam layanan diarahkan ke training_info (memiliki get_tdc_website_info)
        for q in (
            "Bagaimana jam kerja resepsionis TDC?",
            "Nomor telepon kantor TDC berapa?",
            "Hubungi siapa untuk info pelatihan?",
        ):
            self.assertEqual(
                cop_svc.classify_auto_intent(q, [], "reservasi", guest_caps),
                ("chat", "training_info"),
                q,
            )

        # 3) generate_ui_navigation_action mendukung view='contact' -> /?view=contact
        with SessionLocal() as db:
            nav_contact = reg.execute_tool_call(
                "generate_ui_navigation_action",
                {"target_portal": "reservasi", "view": "contact"},
                db,
                guest_caps,
                None,
                "chat",
            )
            self.assertTrue(nav_contact["allowed"])
            self.assertEqual(nav_contact["ui_action"]["url"], "/?view=contact")
            self.assertEqual(nav_contact["ui_action"]["view"], "contact")
            self.assertEqual(nav_contact["ui_action"]["label"], "Buka Halaman Kontak Kami")

        # 4) Temperature wajib 0.0 (deterministik) & respons kosong mengembalikan kalimat penolakan + tombol Kontak Kami
        captured = []

        async def _fake_empty(url, payload, headers, timeout=35.0):
            captured.append(payload)
            return _FakeHttpResp(
                200,
                {"candidates": [{"content": {"parts": []}}], "usageMetadata": {"totalTokenCount": 8}},
            )

        with patch.object(cop_svc, "_post_json_with_ipv4_fallback", side_effect=_fake_empty):
            r_empty = client.post(
                "/api/ai/chat",
                headers={"X-AI-Provider": "gemini", "X-AI-Api-Key": "AIzaAntiHallucinationTest"},
                json={"message": "Siapa presiden saat ini?", "mode": "chat", "portal": "reservasi", "history": []},
            )
        self.assertEqual(r_empty.status_code, 200, r_empty.text)
        body_empty = r_empty.json()
        self.assertEqual(captured[-1]["generationConfig"]["temperature"], 0.0)
        self.assertEqual(body_empty["reply"], cop_svc.FALLBACK_REFUSAL_REPLY)
        self.assertTrue(
            any(a.get("portal") == "reservasi" and a.get("view") == "contact" for a in body_empty["ui_actions"]),
            body_empty["ui_actions"],
        )

        # 5) Jika LLM menolak menjawab tanpa memanggil tool contact, backend tetap otomatis menambahkan tombol Kontak Kami
        async def _fake_refusal(url, payload, headers, timeout=35.0):
            captured.append(payload)
            return _FakeHttpResp(
                200,
                {
                    "candidates": [
                        {"content": {"parts": [{"text": cop_svc.FALLBACK_REFUSAL_REPLY}]}}
                    ],
                    "usageMetadata": {"totalTokenCount": 12},
                },
            )

        with patch.object(cop_svc, "_post_json_with_ipv4_fallback", side_effect=_fake_refusal):
            r_ref = client.post(
                "/api/ai/chat",
                headers={"X-AI-Provider": "gemini", "X-AI-Api-Key": "AIzaAntiHallucinationTest"},
                json={"message": "Berapa harga pelatihan PLC dalam rupiah?", "mode": "agent", "portal": "reservasi", "history": []},
            )
        self.assertEqual(r_ref.status_code, 200, r_ref.text)
        body_ref = r_ref.json()
        self.assertEqual(captured[-1]["generationConfig"]["temperature"], 0.0)
        contact_btns = [a for a in body_ref["ui_actions"] if a.get("portal") == "reservasi" and a.get("view") == "contact"]
        self.assertEqual(len(contact_btns), 1, body_ref["ui_actions"])

        # 6) Jika LLM sudah memanggil generate_ui_navigation_action(view='contact'), tombol tidak boleh duplikat
        step_n = {"i": 0}

        async def _fake_refusal_with_nav(url, payload, headers, timeout=35.0):
            step_n["i"] += 1
            if step_n["i"] == 1:
                return _FakeHttpResp(
                    200,
                    {
                        "candidates": [
                            {
                                "content": {
                                    "parts": [
                                        {
                                            "functionCall": {
                                                "name": "generate_ui_navigation_action",
                                                "args": {"target_portal": "reservasi", "view": "contact"},
                                            }
                                        }
                                    ]
                                }
                            }
                        ],
                        "usageMetadata": {"totalTokenCount": 15},
                    },
                )
            return _FakeHttpResp(
                200,
                {
                    "candidates": [
                        {"content": {"parts": [{"text": cop_svc.FALLBACK_REFUSAL_REPLY}]}}
                    ],
                    "usageMetadata": {"totalTokenCount": 10},
                },
            )

        with patch.object(cop_svc, "_post_json_with_ipv4_fallback", side_effect=_fake_refusal_with_nav):
            r_dup = client.post(
                "/api/ai/chat",
                headers={"X-AI-Provider": "gemini", "X-AI-Api-Key": "AIzaAntiHallucinationTest"},
                json={"message": "Siapa nama trainer minggu depan?", "mode": "chat", "portal": "reservasi", "history": []},
            )
        self.assertEqual(r_dup.status_code, 200, r_dup.text)
        contact_btns_dup = [a for a in r_dup.json()["ui_actions"] if a.get("portal") == "reservasi" and a.get("view") == "contact"]
        self.assertEqual(len(contact_btns_dup), 1, r_dup.json()["ui_actions"])

        # 7) Jawaban faktual yang memuat kata "kontak" tidak boleh salah memicu tombol penolakan
        non_refusal_actions = []
        cop_svc._ensure_contact_redirect_action(
            "Berikut kontak resmi sekretariat TDC: 0812 3486 9737.",
            non_refusal_actions,
        )
        self.assertEqual(non_refusal_actions, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
