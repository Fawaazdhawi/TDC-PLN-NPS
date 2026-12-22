# ============================================================================
# KATEGORI        : TESTING - KATALOG PELATIHAN TDC & KNOWLEDGE AI COPILOT
# FUNGSI          : Menguji tabel & seeder idempoten reservasi.tdc_training_catalog
#                   (41 program, 7 kategori, Terms & Custom), endpoint publik
#                   /api/home/training-catalog, akses Guest + semua tier ke tool
#                   search_tdc_training_catalog & get_tdc_website_info, pencegahan
#                   kebocoran secret, routing intent, & aset air-gap PDF/DOCX/MP4.
# CARI            : [CARI: test training catalog, test copilot knowledge, test website info]
# TITIK UBAH UTAMA: TestTrainingCatalogAndCopilotKnowledge
# ============================================================================

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402

from fastapi.testclient import TestClient  # noqa: E402
from main import app  # noqa: E402
from config.database import SessionLocal  # noqa: E402
from models.tdc_reservasi import Setting, TdcTrainingCatalog  # noqa: E402
from services import ai_copilot_service as cop_svc  # noqa: E402
from services import ai_tools_registry as reg  # noqa: E402
from services.crypto_service import encrypt_secret  # noqa: E402
from services.reservasi.training_catalog_service import ensure_training_catalog_seeded  # noqa: E402
from services.ttl_cache import invalidate_cache  # noqa: E402

client = TestClient(app)


def _login(nid: str, pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


class TestTrainingCatalogAndCopilotKnowledge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin_hdr = _login("8810001A")
        cls.guest_caps = reg.resolve_copilot_caps(None, "127.0.0.1")
        cls.viewer_caps = reg.resolve_copilot_caps(
            {"id_user": 2, "nid": "8510002B", "monitoring_role": "viewer", "reservasi_role": "viewer"},
            "u2",
        )
        cls.admin_caps = reg.resolve_copilot_caps(
            {"id_user": 1, "nid": "ADMIN", "monitoring_role": "admin", "reservasi_role": "admin", "is_admin": True},
            "u1",
        )

    def setUp(self):
        reg.invalidate_copilot_cache()
        invalidate_cache("training_catalog:")
        invalidate_cache("portal_cms:")

    def test_01_seed_idempotent_41_programs_7_categories(self):
        db = SessionLocal()
        try:
            inserted_first = ensure_training_catalog_seeded(db)
            total_first = db.query(TdcTrainingCatalog).count()
            inserted_second = ensure_training_catalog_seeded(db)
            total_second = db.query(TdcTrainingCatalog).count()
            self.assertEqual(total_first, 41)
            self.assertEqual(total_second, 41)
            self.assertEqual(inserted_second, 0)
            self.assertGreaterEqual(inserted_first, 0)
        finally:
            db.close()

    def test_02_public_training_catalog_endpoint_and_filters(self):
        r_all = client.get("/api/home/training-catalog")
        self.assertEqual(r_all.status_code, 200, r_all.text)
        data = r_all.json()["data"]
        self.assertEqual(data["total_programs"], 41)
        self.assertEqual(data["total_categories"], 7)
        self.assertEqual(len(data["terms_and_conditions"]), 7)
        self.assertIn("custom", data["custom_training_note"].lower())
        self.assertTrue(data["document"]["pdf_url"].endswith(".pdf"))
        self.assertTrue(data["document"]["docx_url"].endswith(".docx"))

        # Filter kategori Simulator -> 5 program
        r_sim = client.get("/api/home/training-catalog", params={"category": "Simulator"})
        self.assertEqual(r_sim.status_code, 200)
        self.assertEqual(r_sim.json()["data"]["total_programs"], 5)

        # Pencarian Yokogawa -> SCADA / DCS Yokogawa
        r_yok = client.get("/api/home/training-catalog", params={"q": "Yokogawa"})
        self.assertEqual(r_yok.status_code, 200)
        names_yok = [x["nama_pelatihan"] for x in r_yok.json()["data"]["items"]]
        self.assertIn("SCADA / DCS Yokogawa", names_yok)

        # Sinonim/typo Reliability -> cocok Realiability Management
        r_rel = client.get("/api/home/training-catalog", params={"q": "Reliability"})
        self.assertEqual(r_rel.status_code, 200)
        names_rel = [x["nama_pelatihan"] for x in r_rel.json()["data"]["items"]]
        self.assertIn("Realiability Management", names_rel)

    def test_03_copilot_training_catalog_tool_guest_and_all_tiers(self):
        db = SessionLocal()
        try:
            for caps in (self.guest_caps, self.viewer_caps, self.admin_caps):
                res_ov = reg.execute_tool_call("search_tdc_training_catalog", {}, db, caps, None, "chat")
                self.assertNotIn("forbidden", res_ov)
                self.assertEqual(res_ov["total_programs"], 41)
                self.assertEqual(res_ov["total_categories"], 7)
                self.assertEqual(len(res_ov["categories"]), 7)
                # Pastikan JSON pruning 4500 char tetap valid & semua kategori utuh
                pruned = reg.prune_tool_output_for_llm(res_ov, max_chars=4500)
                parsed = json.loads(pruned)
                self.assertEqual(len(parsed["categories"]), 7)

            res_pltmg = reg.execute_tool_call(
                "search_tdc_training_catalog",
                {"query": "PLTMG"},
                db,
                self.guest_caps,
                None,
                "chat",
            )
            self.assertGreaterEqual(res_pltmg["total_matched"], 3)
            self.assertTrue(any("Advanced" in p["nama"] and p["durasi"] == "7 Days" for p in res_pltmg["programs"]))

            res_fire = reg.execute_tool_call(
                "search_tdc_training_catalog",
                {"query": "Fire Rescue"},
                db,
                self.guest_caps,
                None,
                "chat",
            )
            self.assertGreaterEqual(res_fire["total_matched"], 1)
            self.assertIn("Vertical Rescue", res_fire["programs"][0]["materi"])

            res_solar = reg.execute_tool_call(
                "search_tdc_training_catalog",
                {"query": "PLTS"},
                db,
                self.guest_caps,
                None,
                "chat",
            )
            self.assertTrue(any(p["nama"] == "Solar Energy" for p in res_solar["programs"]))

            res_biaya = reg.execute_tool_call(
                "search_tdc_training_catalog",
                {"query": "biaya dan akomodasi training"},
                db,
                self.guest_caps,
                None,
                "chat",
            )
            self.assertIn("terms_and_conditions", res_biaya)
            self.assertGreaterEqual(len(res_biaya["terms_and_conditions"]), 7)
        finally:
            db.close()

    def test_04_copilot_website_info_live_updates_and_zero_secret_leak(self):
        fake_smtp_secret = "SUPER_SECRET_SMTP_PASS_XYZ_987"
        fake_ai_secret = "AIzaSyFAKE_SECRET_KEY_MUST_NOT_LEAK_123"
        db = SessionLocal()
        try:
            for k, v in (
                ("smtp_password", encrypt_secret(fake_smtp_secret)),
                ("ai_gemini_api_key", encrypt_secret(fake_ai_secret)),
            ):
                row = db.query(Setting).filter(Setting.setting_variable == k).first()
                if row:
                    row.setting_value = v
                else:
                    db.add(Setting(setting_group="test", setting_variable=k, setting_value=v))
            db.commit()

            # Ambil info website sebagai Guest -> tidak boleh membocorkan secret
            info_g = reg.execute_tool_call("get_tdc_website_info", {"section": "all"}, db, self.guest_caps, None, "chat")
            self.assertNotIn("forbidden", info_g)
            dump_g = json.dumps(info_g, ensure_ascii=False)
            self.assertNotIn(fake_smtp_secret, dump_g)
            self.assertNotIn(fake_ai_secret, dump_g)
            self.assertIn("beranda", info_g)
            self.assertIn("fasilitas", info_g)
            self.assertIn("mitra", info_g)
            self.assertIn("halaman_cms", info_g)
        finally:
            db.close()

        # Edit CMS Beranda hero_lead -> AI harus langsung membaca teks terbaru!
        orig_cms = client.get("/api/admin/portal-cms", headers=self.admin_hdr).json()["data"]
        orig_lead = orig_cms["about"]["hero_lead"]
        new_lead = "Tagline Uji Live Website Knowledge TDC 2026"
        try:
            patched = json.loads(json.dumps(orig_cms))
            patched["about"]["hero_lead"] = new_lead
            r_put = client.put("/api/admin/portal-cms", headers=self.admin_hdr, json=patched)
            self.assertEqual(r_put.status_code, 200, r_put.text)

            db2 = SessionLocal()
            try:
                info_after = reg.execute_tool_call(
                    "get_tdc_website_info",
                    {"section": "beranda"},
                    db2,
                    self.guest_caps,
                    None,
                    "chat",
                )
                self.assertEqual(info_after["beranda"]["tagline"], new_lead)
            finally:
                db2.close()
        finally:
            orig_cms["about"]["hero_lead"] = orig_lead
            client.put("/api/admin/portal-cms", headers=self.admin_hdr, json=orig_cms)

    def test_05_intent_routing_and_catalog_doc_navigation(self):
        self.assertEqual(
            cop_svc.classify_auto_intent("Apa saja program pelatihan Simulator di katalog TDC?", [], "reservasi", self.guest_caps),
            ("chat", "training_info"),
        )
        self.assertEqual(
            cop_svc.classify_auto_intent("Apa saja informasi tentang kami dan mitra TDC?", [], "reservasi", self.guest_caps),
            ("chat", "training_info"),
        )
        self.assertEqual(
            cop_svc.classify_auto_intent("Bagaimana cara mengajukan reservasi manual?", [], "reservasi", self.guest_caps),
            ("chat", "guidance"),
        )

        db = SessionLocal()
        try:
            nav = reg.execute_tool_call(
                "generate_ui_navigation_action",
                {"target_portal": "reservasi", "view": "training_catalog"},
                db,
                self.guest_caps,
                None,
                "chat",
            )
            self.assertTrue(nav["allowed"])
            self.assertEqual(nav["ui_action"]["url"], "/?open_catalog=1")
            self.assertEqual(nav["ui_action"]["view"], "training_catalog")
        finally:
            db.close()

    def test_06_airgap_static_documents_and_hero_video(self):
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        docx_path = os.path.join(repo_root, "frontend_tdc_public", "assets", "docs", "Katalog_Pelatihan_TDC_PLN_NPS.docx")
        pdf_path = os.path.join(repo_root, "frontend_tdc_public", "assets", "docs", "Katalog_Pelatihan_TDC_PLN_NPS.pdf")
        mp4_path = os.path.join(repo_root, "frontend_tdc_public", "assets", "media", "tdc_beranda_hero.mp4")
        poster_path = os.path.join(repo_root, "frontend_tdc_public", "assets", "media", "tdc_beranda_hero_poster.jpg")

        for p in (docx_path, pdf_path, mp4_path, poster_path):
            self.assertTrue(os.path.isfile(p), f"Missing asset: {p}")
            self.assertGreater(os.path.getsize(p), 10_000, f"Asset too small: {p}")

        with open(pdf_path, "rb") as fh:
            self.assertTrue(fh.read(5).startswith(b"%PDF-"))
        with open(mp4_path, "rb") as fh:
            hdr = fh.read(16)
            self.assertEqual(hdr[4:8], b"ftyp")


if __name__ == "__main__":
    unittest.main()
