# ============================================================================
# KATEGORI        : TESTING - WAVE 6 (KEAMANAN FRONTEND, CSP & DOMPURIFY)
# FUNGSI          : Menguji guard /dashboard, scoping CSP strict vs Vue 2, cache
#                   Jinja2, DOMPurify, BYOK sessionStorage, sandbox iframe, dan SRI/JS.
# CARI            : [CARI: test wave 6, DOMPurify, CSP scoping, iframe sandbox, guard dashboard, BYOK sessionStorage]
# TITIK UBAH UTAMA: _read, _bearer, TestWave6FrontendSecurity
# ============================================================================

"""
Test Suite Wave 6 — Frontend Security (DOMPurify, CSP Scoping, Iframe Sandbox,
BYOK sessionStorage, Server Guard /dashboard, Jinja2 FileSystemLoader Cache) & Kontrak API.
"""

import glob
import os
import re
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402

from fastapi.testclient import TestClient  # noqa: E402
from main import app  # noqa: E402
from services.state_backend import get_state_backend  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
client = TestClient(app)


def _read(rel_path: str) -> str:
    with open(os.path.join(ROOT, rel_path), encoding="utf-8") as fh:
        return fh.read()


def _bearer(nid: str, pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# Suite keamanan frontend Wave 6: guard server, CSP, DOMPurify, sandbox, dan SRI
class TestWave6FrontendSecurity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        get_state_backend().delete_prefix("rl:")
        cls.admin_hdr = _bearer("8810001A")
        cls.viewer_hdr = _bearer("9510004D")

    def test_01_dashboard_server_guard_anonymous_and_viewer_redirected(self):
        for path in ("/dashboard", "/approvals", "/agenda", "/backup"):
            r_anon = client.get(path, follow_redirects=False)
            self.assertEqual(r_anon.status_code, 302, f"{path} anonim harus redirect 302")
            self.assertEqual(r_anon.headers.get("location"), "/?login=1")
            self.assertEqual(r_anon.headers.get("cache-control"), "no-store")
            self.assertNotIn("Control Room", r_anon.text)

        r_viewer = client.get("/dashboard", headers=self.viewer_hdr, follow_redirects=False)
        self.assertEqual(r_viewer.status_code, 302)
        self.assertEqual(r_viewer.headers.get("location"), "/?login=1")

        r_admin = client.get("/dashboard", headers=self.admin_hdr, follow_redirects=False)
        self.assertEqual(r_admin.status_code, 200)
        self.assertEqual(r_admin.headers.get("cache-control"), "no-store")
        self.assertIn("purify.min.js", r_admin.text)

    def test_02_csp_scoping_strict_vs_vue2_legacy(self):
        # Route strict: /monitoring, /presensi/, /verify/cert/ — BEBAS 'unsafe-inline' & 'unsafe-eval' di script-src
        r_mon = client.get("/monitoring")
        self.assertEqual(r_mon.status_code, 200)
        csp_mon = r_mon.headers.get("content-security-policy", "")
        script_mon = re.search(r"script-src\s+([^;]+)", csp_mon)
        self.assertIsNotNone(script_mon, csp_mon)
        self.assertNotIn("'unsafe-inline'", script_mon.group(1))
        self.assertNotIn("'unsafe-eval'", script_mon.group(1))

        r_pres = client.get("/presensi/token-tidak-ada")
        csp_pres = r_pres.headers.get("content-security-policy", "")
        script_pres = re.search(r"script-src\s+([^;]+)", csp_pres)
        self.assertIsNotNone(script_pres, csp_pres)
        self.assertNotIn("'unsafe-inline'", script_pres.group(1))
        self.assertNotIn("'unsafe-eval'", script_pres.group(1))

        r_ver = client.get("/verify/cert/token-tidak-ada")
        csp_ver = r_ver.headers.get("content-security-policy", "")
        script_ver = re.search(r"script-src\s+([^;]+)", csp_ver)
        self.assertIsNotNone(script_ver, csp_ver)
        self.assertNotIn("'unsafe-inline'", script_ver.group(1))
        self.assertNotIn("'unsafe-eval'", script_ver.group(1))

        # Hard Invariant: rute Vue 2 legacy / & /dashboard tetap menyertakan 'unsafe-eval'
        for path, hdrs in (("/", {}), ("/dashboard", self.admin_hdr)):
            res = client.get(path, headers=hdrs)
            self.assertEqual(res.status_code, 200)
            csp = res.headers.get("content-security-policy", "")
            self.assertIn("'unsafe-eval'", csp, path)

    def test_03_jinja2_filesystem_loader_dompurify_and_verify_bucket_removed(self):
        main_src = _read("main.py")
        pres_src = _read("controllers/reservasi/presensi_controller.py")
        self.assertIn("FileSystemLoader", main_src)
        self.assertIn("FileSystemLoader", pres_src)
        self.assertNotIn("from_string", main_src)
        self.assertNotIn("from_string", pres_src)
        self.assertNotIn("_VERIFY_RATE_BUCKET", main_src)

        r_purify = client.get("/assets/vendor/purify.min.js")
        self.assertEqual(r_purify.status_code, 200)
        self.assertGreater(len(r_purify.content), 1024)

        for html_path in ("views/reservasi/index.html", "views/reservasi/dashboard.html"):
            src = _read(html_path)
            self.assertIn("/assets/vendor/purify.min.js", src)
            self.assertIn("DOMPurify.sanitize", src)
            # Pastikan setiap binding v-html memanggil sanitizer
            vhtml_exprs = re.findall(r'v-html="([^"]+)"', src)
            self.assertGreater(len(vhtml_exprs), 0)
            for expr in vhtml_exprs:
                self.assertTrue(
                    "sanitizeCmsHtml" in expr or "pagePreviewHtml" in expr,
                    f"{html_path}: v-html tidak tersanitasi -> {expr}",
                )

    def test_04_byok_session_storage_and_logout_post_cleanup(self):
        ext_js = _read("public/js/features/sertifikat_eksternal.js")
        self.assertIn("state?.currentUser", ext_js)
        self.assertNotIn("state?.user", ext_js)
        self.assertIn("sessionStorage.getItem", ext_js)
        self.assertIn("sessionStorage.setItem", ext_js)

        sess_js = _read("public/js/core/session.js")
        self.assertIn("method: 'POST'", sess_js)
        self.assertIn("/api/auth/logout", sess_js)
        self.assertIn("pln_tdc_gemini_api_key_", sess_js)

        for html_path in ("views/reservasi/index.html", "views/reservasi/dashboard.html"):
            src = _read(html_path)
            self.assertIn("axios.post('/auth/logout')", src)
            self.assertIn("pln_tdc_gemini_api_key_", src)

    def test_05_email_iframe_sandbox_and_copilot_redirect_lazy_status(self):
        email_js = _read("public/js/features/email.js")
        sandboxes = re.findall(r'<iframe[^>]*sandbox="([^"]*)"', email_js)
        self.assertEqual(len(sandboxes), 1)
        self.assertNotIn("allow-scripts", sandboxes[0])
        self.assertNotIn("allow-same-origin", sandboxes[0])
        self.assertIn('srcdoc="${esc(htmlText)}"', email_js)

        copilot_js = _read("frontend_tdc_public/assets/js/tdc_copilot.js")
        self.assertIn("/^\\/(?!\\/)/", copilot_js)
        self.assertIn("status dimuat lazy", copilot_js)

        node = shutil.which("node")
        if node:
            probe = (
                "const check = (u) => { const s = String(u || '/').trim(); return /^\\/(?!\\/)/.test(s) ? s : '/'; };"
                "const assert = require('assert');"
                "assert.strictEqual(check('javascript:alert(1)'), '/');"
                "assert.strictEqual(check('https://evil.com/phish'), '/');"
                "assert.strictEqual(check('//evil.com/phish'), '/');"
                "assert.strictEqual(check('/monitoring?tab=1'), '/monitoring?tab=1');"
            )
            res = subprocess.run([node, "-e", probe], capture_output=True, text=True, timeout=30)
            self.assertEqual(res.returncode, 0, res.stderr)

    def test_06_viewer_menu_password_policy_sri_a11y_and_dead_code(self):
        sess_js = _read("public/js/core/session.js")
        m_viewer = re.search(r"viewer:\s*\[([^\]]*)\]", sess_js)
        self.assertIsNotNone(m_viewer)
        self.assertNotIn("auditLogSertifikasi", m_viewer.group(1))
        self.assertNotIn("auditLogReservasi", sess_js)

        users_js = _read("public/js/features/users.js")
        self.assertNotIn("123456", users_js)

        xlsx_js = _read("public/js/utils/xlsx_loader.js")
        self.assertIn("integrity", xlsx_js)
        self.assertIn("sha", xlsx_js)

        idx_tdc = _read("views/reservasi/index.html")
        dash_tdc = _read("views/reservasi/dashboard.html")
        for label, src in (("reservasi/index.html", idx_tdc), ("reservasi/dashboard.html", dash_tdc)):
            self.assertNotIn("user-scalable=no", src, label)
            self.assertIn("extractApiError(", src, label)
        for dead_sym in ("loadAdminApprovals", "confirmApprove", "confirmReject", "approvalList"):
            self.assertNotIn(dead_sym, idx_tdc)

    def test_07_js_syntax_vm_script_and_node_tests(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js tidak tersedia")

        js_files = sorted(
            glob.glob(os.path.join(ROOT, "public", "js", "**", "*.js"), recursive=True)
            + glob.glob(os.path.join(ROOT, "frontend_tdc_public", "assets", "js", "**", "*.js"), recursive=True)
        )
        self.assertTrue(js_files)
        for f in js_files:
            res = subprocess.run([node, "--check", f], capture_output=True, text=True, timeout=30)
            self.assertEqual(res.returncode, 0, f"{f}: {res.stderr}")

        vm_script = """
const fs = require("fs");
const vm = require("vm");
const files = [
  "views/index.html",
  "views/reservasi/index.html",
  "views/reservasi/dashboard.html",
  "views/reservasi/presensi.html",
  "views/verify_certificate.html",
];
for (const f of files) {
  const html = fs.readFileSync(f, "utf8");
  const re = /<script\\b([^>]*)>([\\s\\S]*?)<\\/script>/gi;
  let m, idx = 0;
  while ((m = re.exec(html)) !== null) {
    idx++;
    if (/\\bsrc\\s*=/.test(m[1] || "") || !(m[2] || "").trim()) continue;
    new vm.Script(m[2], { filename: `${f}#script-${idx}` });
  }
}
"""
        res_vm = subprocess.run([node, "-e", vm_script], cwd=ROOT, capture_output=True, text=True, timeout=30)
        self.assertEqual(res_vm.returncode, 0, res_vm.stderr)

        mjs_files = sorted(glob.glob(os.path.join(ROOT, "tests", "frontend", "*.test.mjs")))
        res_mjs = subprocess.run([node, "--test", *mjs_files], cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(res_mjs.returncode, 0, res_mjs.stdout + res_mjs.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
