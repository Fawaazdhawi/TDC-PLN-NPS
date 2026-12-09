# ============================================================================
# KATEGORI        : TESTING - WAVE 7 (PERFORMA FRONTEND, AIR-GAP & SUBPATH)
# FUNGSI          : Menguji anti-403 storm auth, filter terpisah/debounce, polling
#                   terisolasi, vendor intranet air-gap, APP_ROOT_PATH /tdc, dan /api/v1/.
# CARI            : [CARI: test wave 7, airgap intranet, subpath APP_ROOT_PATH, /api/v1/ parity, debounce tabel]
# TITIK UBAH UTAMA: _read, TestWave7PerfDeploySubpath
# ============================================================================

"""
Test Suite Wave 7: Finalisasi Frontend, Runtime, Aset, Intranet Air-Gap, Subpath & /api/v1/ Parity.
Berjalan di database test terisolasi (tests/_isolated_env.py).
"""
import json
import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import tests._isolated_env  # noqa: F401,E402

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402
import main  # noqa: E402

client = TestClient(main.app)


def _read(rel_path: str) -> str:
    return (ROOT / rel_path).read_text(encoding="utf-8")


# Suite pengujian performa frontend, air-gap intranet, subpath /tdc, dan /api/v1/
class TestWave7PerfDeploySubpath(unittest.TestCase):
    def test_01_auth_session_flag_prevents_403_login_storm(self):
        with mock.patch.dict(os.environ, {"APP_ENV": "test", "ALLOW_PUBLIC_ACCOUNT_DIRECTORY": "0"}):
            for ep in ("/api/auth/session", "/auth/session"):
                res = client.get(ep)
                self.assertEqual(res.status_code, 200, ep)
                self.assertTrue(res.json().get("allow_public_account_directory"), ep)

        with mock.patch.dict(os.environ, {"APP_ENV": "production", "ALLOW_PUBLIC_ACCOUNT_DIRECTORY": "0"}):
            for ep in ("/api/auth/session", "/auth/session"):
                res = client.get(ep)
                self.assertEqual(res.status_code, 200, ep)
                self.assertFalse(res.json().get("allow_public_account_directory"), ep)

        session_js = _read("public/js/core/session.js")
        self.assertIn("/api/auth/session", session_js)
        if "/api/auth/accounts" in session_js:
            self.assertIn("allow_public_account_directory", session_js)
            self.assertIn("accountsDirectoryEnabled === false", session_js)
        else:
            self.assertNotIn("/api/auth/accounts", session_js)

        reservasi_html = _read("views/reservasi/index.html")
        self.assertIn("allowPublicAccountDirectory", reservasi_html)
        self.assertIn("allow_public_account_directory", reservasi_html)

    def test_02_decoupled_table_filters_debounce_and_server_pagination(self):
        index_html = _read("views/index.html")
        self.assertIn('id="mainTableSearch"', index_html)
        self.assertIn('data-input="filterMainDetailTable"', index_html)
        self.assertIn('id="manajemenTableSearch"', index_html)
        self.assertIn('data-input="filterManajemenDetailTable"', index_html)

        for input_id in (
            "mainTableSearch",
            "manajemenTableSearch",
            "sertSearch",
            "latSearch",
            "histSearch",
            "extSearch",
            "pegSearch",
            "kodeSearch",
            "userSearch",
        ):
            m = re.search(rf'<input[^>]*id="{input_id}"[^>]*>', index_html)
            self.assertIsNotNone(m, f"Missing input #{input_id}")
            self.assertIn('data-debounce="250"', m.group(0), f"Missing debounce on #{input_id}")

        audit_js = _read("public/js/features/audit.js")
        self.assertIn("actorsCache", audit_js)
        self.assertIn("limit: '10'", audit_js)

        # Verifikasi endpoint pagination & q search (publik/auth test user via override dependency)
        from services.rbac_middleware import require_any_authenticated

        fake_admin = {"id_user": 1, "nid": "ADM01", "username": "admin", "fullname": "Admin TDC", "role": "admin", "unit": "TDC"}
        main.app.dependency_overrides[require_any_authenticated] = lambda: fake_admin
        try:
            r_boot = client.get("/api/bootstrap?limit=5")
            self.assertEqual(r_boot.status_code, 200)
            pag = ((r_boot.json() or {}).get("data") or {}).get("pagination") or {}
            for key in ("sertifikasi", "pelatihan", "riwayat", "pegawai"):
                self.assertIn(key, pag, f"Missing pagination.{key} in /api/bootstrap")
                self.assertIn("total", pag[key])
                self.assertIn("page", pag[key])
                self.assertIn("limit", pag[key])
                self.assertIn("has_more", pag[key])

            for ep in ("/api/sertifikasi?page=1&limit=5&q=nonexistent_xyz", "/api/riwayat?page=1&limit=5&q=nonexistent_xyz", "/api/pegawai?page=1&limit=5&q=nonexistent_xyz"):
                r = client.get(ep)
                self.assertEqual(r.status_code, 200, ep)
                self.assertEqual(r.json().get("data"), [], ep)
        finally:
            main.app.dependency_overrides.pop(require_any_authenticated, None)

    def test_03_polling_isolation_lazy_imports_single_retry_idle_raf(self):
        reservasi_idx = _read("views/reservasi/index.html")
        self.assertIn("if (!this.isLoggedIn) {", reservasi_idx)
        self.assertIn("90000", reservasi_idx)
        self.assertIn("document.hidden", reservasi_idx)

        reservasi_dash = _read("views/reservasi/dashboard.html")
        self.assertIn("_fetchAgendaShared", reservasi_dash)
        self.assertIn("initIsolatedControlRoomClock", reservasi_dash)
        self.assertIn("ctrlLiveClockText", reservasi_dash)
        self.assertIn("90000", reservasi_dash)
        self.assertLessEqual(reservasi_dash.count("addEventListener('mousemove'"), 1)

        main_js = _read("public/js/main.js")
        static_feature_imports = re.findall(r"^\s*import\s+.+from\s+['\"]\./features/", main_js, re.M)
        self.assertEqual(static_feature_imports, [], f"Static feature imports still present: {static_feature_imports}")
        self.assertTrue(
            "import('./features/sertifikat_eksternal.js')" in main_js
            or (
                "import(`./features/${file}${ASSET_Q}`)" in main_js
                and "importFeature('sertifikat_eksternal.js')" in main_js
            ),
            "Lazy dynamic import for sertifikat_eksternal.js missing in public/js/main.js",
        )

        data_js = _read("public/js/core/data.js")
        self.assertNotIn("fetchWithRetry", data_js)

        api_js = _read("public/js/core/api.js")
        self.assertIn("Math.min", api_js)
        self.assertIn("getBasePath", api_js)

        grid_js = _read("public/js/ui/grid_field.js")
        if "requestAnimationFrame" in grid_js:
            self.assertIn("cancelAnimationFrame", grid_js)
            self.assertIn("document.hidden", grid_js)
            self.assertLessEqual(grid_js.count("addEventListener('mousemove'"), 1)
        else:
            self.assertNotIn("setInterval", grid_js)
            self.assertEqual(grid_js.count("addEventListener('mousemove'"), 0)

    def test_04_vercel_config_asset_cleanup_and_startup_version_cache(self):
        vercel = json.loads(_read("vercel.json"))
        py_build = next(b for b in vercel["builds"] if b["use"] == "@vercel/python")
        inc = py_build["config"]["includeFiles"]
        self.assertIn("data/baseline_demo_snapshot.json.gz", inc)
        self.assertIn("frontend_tdc_public/assets/images/tdc_logo.png", inc)
        self.assertTrue(any(b["use"] == "@vercel/static" for b in vercel["builds"]))

        vercelignore = _read(".vercelignore")
        for pat in ("data/uji/", "data_uji/", "synology_ftp_catalog.json"):
            self.assertIn(pat, vercelignore)

        # Dead assets removed
        for dead in (
            "public/bg_login.jpg",
            "public/pln_logo.png",
            "public/assets",
            "frontend_tdc_public/img",
            "frontend_tdc_public/css",
            "frontend_tdc_public/exports",
            "frontend_tdc_public/assets/scss",
            "frontend_tdc_public/assets/js/vue.js",
            "frontend_tdc_public/assets/js/vuetify.js",
            "frontend_tdc_public/assets/js/quill.min.js",
            "frontend_tdc_public/assets/js/pusher.min.js",
            "frontend_tdc_public/assets/images/logo.png",
        ):
            self.assertFalse((ROOT / dead).exists(), f"Dead asset still exists: {dead}")

        dup_img_dir = ROOT / "frontend_tdc_public/images"
        if dup_img_dir.exists():
            self.assertEqual([p for p in dup_img_dir.rglob("*") if p.is_file()], [])

        self.assertEqual(list((ROOT / "frontend_tdc_public/assets").rglob("*.map")), [])
        partners = sorted(p.name for p in (ROOT / "frontend_tdc_public/assets/images/partners").iterdir())
        self.assertEqual(
            partners,
            [
                "daesang_final.png",
                "geodipa_final.png",
                "kpjb.png",
                "petrokimia.png",
                "pln_holding.png",
                "pln_nusantara_power.png",
                "smk_pgri_3_user.png",
            ],
        )

        logo_path = ROOT / "frontend_tdc_public/assets/images/tdc_logo.png"
        self.assertTrue(logo_path.is_file())
        with Image.open(logo_path) as im:
            self.assertLessEqual(max(im.size), 256)

        # _asset_version() cached without invoking os.walk again
        with mock.patch("main.os.walk", side_effect=AssertionError("os.walk must not run per request")):
            ver = main._asset_version()
            self.assertTrue(bool(ver))

    def test_05_airgap_intranet_vendoring_no_cdn_in_views(self):
        for view_file in (ROOT / "views").rglob("*.html"):
            txt = view_file.read_text(encoding="utf-8")
            self.assertEqual(
                re.findall(r"(fonts\.googleapis|cdnjs\.cloudflare|cdn\.jsdelivr)", txt),
                [],
                f"CDN URL still present in {view_file}",
            )

        for asset_url in (
            "/assets/vendor/fonts.css",
            "/assets/vendor/xlsx.full.min.js",
            "/assets/vendor/pdf.min.js",
            "/assets/vendor/pdf.worker.min.js",
            "/assets/vendor/jspdf.umd.min.js",
            "/assets/fonts/materialdesignicons-webfont.woff2",
        ):
            r = client.get(f"{asset_url}?v={main.ASSET_VERSION}")
            self.assertEqual(r.status_code, 200, asset_url)
            self.assertIn("immutable", r.headers.get("cache-control", ""), asset_url)

        self.assertNotIn("cdn.", _read("public/js/utils/xlsx_loader.js").lower())
        self.assertNotIn("cdnjs", _read("public/js/features/pdf.js").lower())

        for html_route, expected_status in (
            ("/", 200),
            ("/monitoring", 200),
            ("/reservasi", 200),
            ("/verify/cert/invalid-token", 200),
            ("/presensi/invalid-token", 404),
        ):
            r = client.get(html_route)
            self.assertEqual(r.status_code, expected_status, html_route)
            self.assertIn("no-cache", r.headers.get("cache-control", ""), html_route)

    def test_06_subpath_root_path_and_api_v1_parity(self):
        r_h0 = client.get("/api/health")
        r_h1 = client.get("/api/v1/health")
        self.assertEqual(r_h0.status_code, 200)
        self.assertEqual(r_h1.status_code, 200)
        self.assertEqual(r_h0.json(), r_h1.json())

        r_s1 = client.get("/api/v1/auth/session")
        self.assertEqual(r_s1.status_code, 200)
        self.assertIn("allow_public_account_directory", r_s1.json())

        with mock.patch.dict(os.environ, {"APP_ROOT_PATH": "/tdc"}):
            main._INDEX_CACHE.clear()
            try:
                self.assertEqual(client.get("/tdc/api/health").status_code, 200)
                self.assertEqual(client.get("/tdc/api/v1/health").status_code, 200)
                self.assertEqual(client.get("/tdc/public/js/main.js").status_code, 200)
                self.assertEqual(client.get("/tdc/assets/vendor/fonts.css").status_code, 200)

                r_home = client.get("/tdc/")
                self.assertEqual(r_home.status_code, 200)
                self.assertIn('content="/tdc"', r_home.text)
                self.assertIn('"/tdc"', r_home.text)

                r_mon = client.get("/tdc/monitoring")
                self.assertEqual(r_mon.status_code, 200)
                self.assertIn('<meta name="tdc-base-path" content="/tdc">', r_mon.text)

                r_ver = client.get("/tdc/verify/cert/invalid-token-check")
                self.assertEqual(r_ver.status_code, 200)
                self.assertIn('<meta name="tdc-base-path" content="/tdc">', r_ver.text)

                r_pre = client.get("/tdc/presensi/invalid-token-check")
                self.assertEqual(r_pre.status_code, 404)
                self.assertIn('<meta name="tdc-base-path" content="/tdc">', r_pre.text)
            finally:
                main._INDEX_CACHE.clear()


if __name__ == "__main__":
    unittest.main()
