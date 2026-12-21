# ============================================================================
# KATEGORI        : TESTING - WAVE 11 TRACK 2 (BERANDA, GLOBAL AI KEY & VERIFY QR)
# FUNGSI          : Menguji pewarisan DB Admin AI key vs BYOK, auto-detect AIza,
#                   tool AI kategori_pemohon, cleanup beranda, dan halaman verify 1 kolom.
# CARI            : [CARI: test wave 11 track 2, global admin AI key, auto-detect AIza, verify QR 1 kolom, beranda clean]
# TITIK UBAH UTAMA: _FakeHttpResp, TestWave11Track2PortalAiVerify
# ============================================================================

"""
Test Suite Wave 11 Track 2 (Portal Beranda Cleanup, Global Admin AI Key, Tool Kategori Pemohon & Verify QR 1-Col):
- Poin 4: /verify/cert/{token} 1 kolom penuh tanpa .preview-card / #zoomModal / tombol unduh, namun endpoint backend tetap utuh
- Poin 7 & 8: Beranda `/` bebas .hm-dims / .hm-ops-metrics / .hm-graphite-band / Matriks Slot / Cek Matriks
- Poin 9: resolve_ai_config mengabaikan header_provider & header_model saat X-AI-Api-Key kosong (warisi penuh DB Admin),
          BYOK tetap menang bila terisi, smart auto-detect AIza... -> gemini, clear_ai_api_key, audit request, 0 leak
- Poin 10: Modal reservasi publik & AI tool create_reservation mendukung kategori_pemohon (INTERNAL/EKSTERNAL) & agenda_pic_instansi
"""

import json
import os
import sys
import unittest
from datetime import date, timedelta
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import tests._isolated_env  # noqa: F401,E402

from fastapi.testclient import TestClient  # noqa: E402
from main import app  # noqa: E402
from config.database import SessionLocal  # noqa: E402
from models import AuditLog  # noqa: E402
from models.tdc_reservasi import Agenda, Room, Setting  # noqa: E402
from services import ai_copilot_service as cop_svc  # noqa: E402
from services import ai_tools_registry as reg  # noqa: E402
from services.state_backend import get_state_backend  # noqa: E402

client = TestClient(app)


class _FakeHttpResp:
    def __init__(self, status_code: int, payload=None, text: str = ""):
        self.status_code = status_code
        self._payload = payload
        self.text = text or (json.dumps(payload) if payload is not None else "")

    def json(self):
        return self._payload if self._payload is not None else {}


def _read(rel_path: str) -> str:
    with open(os.path.join(ROOT, rel_path), encoding="utf-8") as fh:
        return fh.read()


def _login_headers(nid: str, pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    client.cookies.clear()
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# Suite pengujian portal beranda clean, global Admin AI key, dan verify sertifikat 1 kolom
class TestWave11Track2PortalAiVerify(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        get_state_backend().delete_prefix("rl:")
        cop_svc.reset_rate_limits_for_tests()
        reg.invalidate_copilot_cache()
        cls.admin_hdr = _login_headers("8810001A")
        cls.viewer_hdr = _login_headers("9510004D")

        with SessionLocal() as db:
            if db.query(Room).count() == 0:
                db.add(
                    Room(
                        room_nama="Ruang Track2 Test",
                        room_kapasitas=30,
                        room_lokasi="Lantai 2",
                        room_keterangan="Proyektor",
                    )
                )
                db.commit()

    def setUp(self):
        client.cookies.clear()
        cop_svc.reset_rate_limits_for_tests()
        cop_svc.invalidate_ai_settings_cache()
        reg.invalidate_copilot_cache()

    def tearDown(self):
        # Bersihkan override AI settings agar tidak memengaruhi suite lain
        client.post("/api/ai/settings", headers=self.admin_hdr, json={"clear_ai_api_key": True})
        cop_svc.invalidate_ai_settings_cache()

    def test_01_guest_and_viewer_inherit_admin_db_key_despite_stale_headers_and_byok_wins(self):
        secret_global = "AIzaGlobalAdminKeyShouldInherit99"
        r_save = client.post(
            "/api/ai/settings",
            headers=self.admin_hdr,
            json={
                "ai_provider": "gemini",
                "ai_gemini_model": "gemini-4-hydrogen",
                "ai_api_key": secret_global,
            },
        )
        self.assertEqual(r_save.status_code, 200, r_save.text)

        # Guest & Viewer mengirim header lama yang bertentangan TANPA X-AI-Api-Key
        stale_headers = {
            "X-AI-Provider": "omniroute",
            "X-AI-Model": "Agent",
            "X-AI-Base-URL": "http://127.0.0.1:20129/v1",
        }
        st_guest = client.get("/api/ai/status", headers=stale_headers)
        self.assertEqual(st_guest.status_code, 200, st_guest.text)
        self.assertNotIn(secret_global, st_guest.text)
        g_data = st_guest.json()
        self.assertTrue(g_data["configured"])
        self.assertEqual(g_data["provider"], "gemini")
        self.assertEqual(g_data["model"], "gemini-4-hydrogen")
        self.assertEqual(g_data["key_source"], "database")

        st_viewer = client.get("/api/ai/status", headers={**self.viewer_hdr, **stale_headers})
        self.assertEqual(st_viewer.status_code, 200)
        self.assertNotIn(secret_global, st_viewer.text)
        v_data = st_viewer.json()
        self.assertEqual(v_data["provider"], "gemini")
        self.assertEqual(v_data["model"], "gemini-4-hydrogen")
        self.assertEqual(v_data["key_source"], "database")

        captured = []

        async def _fake_post(url, payload, headers, timeout=35.0):
            captured.append((url, payload, headers))
            return _FakeHttpResp(
                200,
                {
                    "candidates": [{"content": {"parts": [{"text": "Jawaban via Gemini."}]}}],
                    "usageMetadata": {"totalTokenCount": 21},
                },
            )

        with patch.object(cop_svc, "_post_json_with_ipv4_fallback", side_effect=_fake_post):
            # 1) Tanpa BYOK key -> wajib memakai Gemini DB + model DB meskipun header omniroute dikirim
            r_chat_db = client.post(
                "/api/ai/chat",
                headers={**self.viewer_hdr, **stale_headers},
                json={"message": "Apa saja ruangan yang ada?", "mode": "chat", "portal": "reservasi", "history": []},
            )
            self.assertEqual(r_chat_db.status_code, 200, r_chat_db.text)
            self.assertEqual(r_chat_db.json()["provider"], "gemini")
            self.assertEqual(r_chat_db.json()["model"], "gemini-4-hydrogen")
            url1, _, hdr1 = captured[-1]
            self.assertIn("generativelanguage.googleapis.com/v1beta/models/gemini-4-hydrogen:generateContent", url1)
            self.assertEqual(hdr1.get("x-goog-api-key"), secret_global)

            # 2) Dengan BYOK Gemini key terisi -> prioritas 1 BYOK menang
            r_chat_byok = client.post(
                "/api/ai/chat",
                headers={
                    **self.viewer_hdr,
                    "X-AI-Provider": "gemini",
                    "X-AI-Model": "gemini-3.5-flash-lite",
                    "X-AI-Api-Key": "AIzaPersonalByokKey777",
                },
                json={"message": "Halo BYOK", "mode": "chat", "portal": "reservasi", "history": []},
            )
            self.assertEqual(r_chat_byok.status_code, 200, r_chat_byok.text)
            self.assertEqual(r_chat_byok.json()["provider"], "gemini")
            self.assertEqual(r_chat_byok.json()["model"], "gemini-3.5-flash-lite")
            url2, _, hdr2 = captured[-1]
            self.assertIn("generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent", url2)
            self.assertEqual(hdr2.get("x-goog-api-key"), "AIzaPersonalByokKey777")

            # 3) Regresi production: sisa ai_omniroute_base_url='http://127.0.0.1:20129/v1' di DB
            #    saat APP_ENV=production TIDAK boleh memblokir Gemini ataupun membuat /api/ai/status 500
            with SessionLocal() as db:
                db.add(
                    Setting(
                        setting_group="ai",
                        setting_variable="ai_omniroute_base_url",
                        setting_value="http://127.0.0.1:20129/v1",
                    )
                )
                db.commit()
            cop_svc.invalidate_ai_settings_cache()

            with patch.dict(os.environ, {"APP_ENV": "production"}):
                st_admin_prod = client.get("/api/ai/status", headers=self.admin_hdr)
                self.assertEqual(st_admin_prod.status_code, 200, st_admin_prod.text)
                st_json = st_admin_prod.json()
                self.assertEqual(st_json["tier"], "admin")
                self.assertTrue(st_json["is_authenticated"])
                self.assertEqual(st_json["provider"], "gemini")
                self.assertTrue(st_json["configured"])
                self.assertEqual(st_json["available_providers"], ["gemini"])

                adm_set_prod = client.get("/api/ai/settings", headers=self.admin_hdr)
                self.assertEqual(adm_set_prod.status_code, 200, adm_set_prod.text)
                self.assertEqual(adm_set_prod.json()["data"]["ai_provider"], "gemini")

                chat_prod = client.post(
                    "/api/ai/chat",
                    headers=self.admin_hdr,
                    json={"message": "Halo di production", "mode": "chat", "portal": "dashboard", "history": []},
                )
                self.assertEqual(chat_prod.status_code, 200, chat_prod.text)
                self.assertEqual(chat_prod.json()["provider"], "gemini")

    def test_02_admin_ai_gemini_only_validation_cleanup_and_audit(self):
        # Simpan sisa baris legacy omniroute di DB untuk memastikan save /api/ai/settings membersihkannya
        with SessionLocal() as db:
            db.add(
                Setting(
                    setting_group="ai",
                    setting_variable="ai_omniroute_base_url",
                    setting_value="http://127.0.0.1:20129/v1",
                )
            )
            db.commit()

        # Provider omniroute dan key sk-... wajib ditolak 400
        r_bad_prov = client.post(
            "/api/ai/settings",
            headers=self.admin_hdr,
            json={"ai_provider": "omniroute"},
        )
        self.assertEqual(r_bad_prov.status_code, 400, r_bad_prov.text)

        r_bad_key = client.post(
            "/api/ai/settings",
            headers=self.admin_hdr,
            json={"ai_provider": "gemini", "ai_api_key": "sk-not-google-key"},
        )
        self.assertEqual(r_bad_key.status_code, 400, r_bad_key.text)

        # Admin mengirim AIza... dengan provider gemini -> sukses & membersihkan sisa omniroute DB
        auto_key = "AIzaSmartAutoDetectKey001122"
        r_save = client.post(
            "/api/ai/settings",
            headers=self.admin_hdr,
            json={
                "ai_provider": "gemini",
                "ai_gemini_model": "gemini-3.5-flash-lite",
                "ai_api_key": auto_key,
            },
        )
        self.assertEqual(r_save.status_code, 200, r_save.text)

        adm_get = client.get("/api/ai/settings", headers=self.admin_hdr)
        self.assertEqual(adm_get.status_code, 200)
        self.assertNotIn(auto_key, adm_get.text)
        data = adm_get.json()["data"]
        self.assertEqual(data["ai_provider"], "gemini")
        self.assertTrue(data["has_gemini_api_key"])
        self.assertEqual(data["effective_key_source"], "database")

        st_guest = client.get("/api/ai/status")
        self.assertEqual(st_guest.status_code, 200)
        self.assertNotIn(auto_key, st_guest.text)
        self.assertEqual(st_guest.json()["provider"], "gemini")
        self.assertEqual(st_guest.json()["key_source"], "database")

        with SessionLocal() as db:
            legacy_rows = (
                db.query(Setting)
                .filter(Setting.setting_variable.in_(["ai_omniroute_base_url", "ai_omniroute_model", "ai_omniroute_api_key"]))
                .all()
            )
            self.assertEqual(len(legacy_rows), 0)

        # Audit log SIMPAN_AI_CONFIG terekam
        with SessionLocal() as db:
            aud = (
                db.query(AuditLog)
                .filter(AuditLog.aksi == "SIMPAN_AI_CONFIG")
                .order_by(AuditLog.id_audit.desc())
                .first()
            )
            self.assertIsNotNone(aud)

        # Hapus Global Override
        r_clear = client.post(
            "/api/ai/settings",
            headers=self.admin_hdr,
            json={"clear_ai_api_key": True},
        )
        self.assertEqual(r_clear.status_code, 200, r_clear.text)

        adm_after = client.get("/api/ai/settings", headers=self.admin_hdr).json()["data"]
        self.assertFalse(adm_after["has_ai_api_key"])
        self.assertFalse(adm_after["has_gemini_api_key"])
        self.assertNotEqual(adm_after["effective_key_source"], "database")

        with SessionLocal() as db:
            rem = (
                db.query(Setting)
                .filter(Setting.setting_variable.in_(["ai_api_key", "ai_omniroute_api_key", "ai_gemini_api_key"]))
                .all()
            )
            self.assertEqual(len(rem), 0)

    def test_03_ai_tools_registry_supports_kategori_pemohon_and_instansi(self):
        schema_props = reg.TOOL_SPECS["create_reservation_preview"]["parameters"]["properties"]
        self.assertIn("kategori_pemohon", schema_props)
        self.assertIn("agenda_pic_instansi", schema_props)
        self.assertEqual(schema_props["kategori_pemohon"]["enum"], ["INTERNAL", "EKSTERNAL"])

        viewer_caps = reg.resolve_copilot_caps(
            {"id_user": 4, "nid": "9510004D", "monitoring_role": "viewer", "reservasi_role": "user"},
            "u4",
        )
        prompt_txt = cop_svc._build_system_prompt("reservasi", "agent", viewer_caps, True)
        self.assertIn("INTERNAL", prompt_txt)
        self.assertIn("EKSTERNAL", prompt_txt)

        target_day = (date.today() + timedelta(days=7)).isoformat()
        with SessionLocal() as db:
            rm = db.query(Room).first()
            self.assertIsNotNone(rm)

            # 1) EKSTERNAL tanpa agenda_pic_instansi harus ditolak dengan pesan jelas
            err_res = reg.execute_tool_call(
                "create_reservation_preview",
                {
                    "room_id_or_name": str(rm.room_id),
                    "agenda_nama": "Workshop Eksternal Tanpa Instansi",
                    "tgl_agenda": target_day,
                    "waktu": "09:00",
                    "waktu_selesai": "11:00",
                    "agenda_pic_nama": "Sari Mitra",
                    "agenda_pic_email": "sari@mitra.co.id",
                    "kategori_pemohon": "EKSTERNAL",
                },
                db,
                viewer_caps,
                {"id_user": 4, "nid": "9510004D"},
                "agent",
            )
            self.assertIn("error", err_res)
            self.assertIn("agenda_pic_instansi", err_res["error"])

            # 2) EKSTERNAL lengkap -> preview + execute_confirmed_action tersimpan ke DB
            ok_prev = reg.execute_tool_call(
                "create_reservation_preview",
                {
                    "room_id_or_name": str(rm.room_id),
                    "agenda_nama": "Sosialisasi K3 Mitra",
                    "tgl_agenda": target_day,
                    "waktu": "09:00",
                    "waktu_selesai": "11:00",
                    "agenda_pic_nama": "Sari Mitra",
                    "agenda_pic_email": "sari@mitra.co.id",
                    "kategori_pemohon": "EKSTERNAL",
                    "agenda_pic_instansi": "PT Mitra Energi Nusantara",
                },
                db,
                viewer_caps,
                {"id_user": 4, "nid": "9510004D"},
                "agent",
            )
            self.assertEqual(ok_prev.get("status"), "awaiting_confirmation", ok_prev)
            pa = ok_prev["pending_action"]

            exec_res = reg.execute_confirmed_action(
                action_id=pa["action_id"],
                decision="confirm",
                db=db,
                caps=viewer_caps,
                current_user={"id_user": 4, "nid": "9510004D"},
            )
            self.assertEqual(exec_res.get("status"), "executed", exec_res)
            created_id = exec_res["data"]["agenda_id"]
            saved_ag = db.query(Agenda).filter(Agenda.agenda_id == created_id).first()
            self.assertIsNotNone(saved_ag)
            self.assertEqual(saved_ag.kategori_pemohon, "EKSTERNAL")
            self.assertEqual(saved_ag.agenda_pic_instansi, "PT Mitra Energi Nusantara")
            db.delete(saved_ag)
            db.commit()

    def test_04_portal_beranda_cleanup_copilot_js_and_modal_kategori(self):
        r_home = client.get("/")
        self.assertEqual(r_home.status_code, 200)
        home_html = r_home.text

        for removed in (
            "hm-dims",
            "hm-ops-metrics",
            "hm-graphite-band",
            "14 UNIT",
            "10–58 peserta",
            "openMatrixFromFinder",
        ):
            self.assertNotIn(removed, home_html)

        # Pastikan elemen Poin 7 & 8 tidak ada di view Facility Booking (ex-Beranda)
        home_start = home_html.find("v-show=\"activeView === 'facility-booking'\"")
        home_end = home_html.find("v-show=\"activeView === 'home'\"", home_start)
        self.assertGreater(home_start, 0)
        self.assertGreater(home_end, home_start)
        home_section = home_html[home_start:home_end]
        for removed_home in ("58 KURSI", "08:00–16:00 WIB", "Cek Matriks", "Matriks Slot"):
            self.assertNotIn(removed_home, home_section)
        self.assertIn("Cari Ruangan Tersedia", home_section)
        self.assertIn("Sesuai kapasitas ruang", home_section)
        self.assertIn("Tanggal &amp; durasi acara", home_section)

        # Modal pengajuan reservasi memiliki kategori_pemohon & agenda_pic_instansi
        for expected in (
            "kategoriPemohon",
            "agendaPicInstansi",
            "Internal PLN Group",
            "Eksternal / Mitra / Umum",
            "Asal Instansi / Perusahaan",
            "kategori_pemohon",
            "agenda_pic_instansi",
        ):
            self.assertIn(expected, home_html)

        copilot_js = _read("frontend_tdc_public/assets/js/tdc_copilot.js")
        for expected_js in (
            "(Aktif via Server TDC)",
            "Konfigurasi Global Server (Admin)",
            "Terapkan sebagai Default Global untuk Semua User & Tamu",
            "Hapus Global Override",
            "clear_ai_api_key",
            "X-CSRF-Token",
        ):
            self.assertIn(expected_js, copilot_js)

    def test_05_verify_cert_1_column_ui_and_backend_pdf_routes_intact(self):
        payload = {
            "nama_peserta": "PESERTA VERIFY 1COL",
            "instansi": "PT PLN Nusantara Power Services",
            "judul_pelatihan": "Audit Keandalan Pembangkit",
            "tgl_pelaksanaan": "25 November 2026",
            "tgl_terbit": "2026-11-25",
            "kota_terbit": "Sidoarjo",
            "masa_berlaku_tahun": 3,
        }
        r_gen = client.post("/api/sertifikat-eksternal/generate", json=payload, headers=self.admin_hdr)
        self.assertEqual(r_gen.status_code, 200, r_gen.text)
        cert = r_gen.json()["data"]
        cert_id = cert["id_sertifikat_eksternal"]
        token = cert["qr_token"]

        try:
            r_html = client.get(f"/verify/cert/{token}")
            self.assertEqual(r_html.status_code, 200)
            html = r_html.text

            self.assertIn("grid-template-columns: 1fr;", html)
            self.assertIn("repeat(2, minmax(0, 1fr))", html)
            self.assertIn("copy-cert-btn", html)
            self.assertIn("Salin", html)

            for absent in (
                "preview-card",
                "zoomModal",
                "preview.png",
                "/download",
                "Unduh Sertifikat PDF Resmi",
                "btnCopyVerifyUrl",
                "btnPrintVerify",
                "Buka Dokumen PDF di Tab Baru",
                "onclick=",
                "linear-gradient",
                "radial-gradient",
                "conic-gradient",
            ):
                self.assertNotIn(absent, html)

            # Kontrak backend PDF/Preview di main.py tetap utuh
            r_png = client.get(f"/verify/cert/{token}/preview.png")
            self.assertEqual(r_png.status_code, 200)
            self.assertTrue(r_png.content.startswith(b"\x89PNG"))

            r_pdf = client.get(f"/verify/cert/{token}/download")
            self.assertEqual(r_pdf.status_code, 200)
            self.assertTrue(r_pdf.content.startswith(b"%PDF-"))
        finally:
            client.delete(f"/api/sertifikat-eksternal/{cert_id}", headers=self.admin_hdr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
