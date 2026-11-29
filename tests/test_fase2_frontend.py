# ============================================================================
# KATEGORI        : TESTING - MODULARITAS FRONTEND ES MODULES (FASE 2)
# FUNGSI          : Memvalidasi views/index.html bebas handler inline, validitas
#                   import/ekspor ES modules, registrasi aksi, ID DOM, dan node:test.
# CARI            : [CARI: test frontend ES module, validasi data-action, cek ID DOM, cache aset, Fase 2]
# TITIK UBAH UTAMA: _registered_actions, TestFase2Frontend
# ============================================================================

"""
Test Suite Fase 2: Modularisasi Frontend (ES modules tanpa bundler)
- Satu halaman views/index.html tanpa handler inline (onclick/onchange/...), tanpa data dummy
- Semua import relatif antar modul mengarah ke berkas & ekspor yang ada
- Semua data-action/data-change/data-input/data-enter terdaftar di modul
- ID elemen yang dicari modul (byId) tersedia di halaman atau dibuat oleh modul itu sendiri
- Aset disajikan dengan versi cache-busting & header cache yang benar
- Unit test node:test (format nama berkas, tanggal WIB, escape HTML) bila Node tersedia
Berjalan di database test terisolasi (tests/_isolated_env.py).
"""
import glob
import os
import re
import shutil
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

from fastapi.testclient import TestClient  # noqa: E402
from main import app, ASSET_VERSION  # noqa: E402

client = TestClient(app)
JS_DIR = os.path.join(ROOT, "public", "js")
INDEX = os.path.join(ROOT, "views", "index.html")


def _read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def _js_files():
    return sorted(glob.glob(os.path.join(JS_DIR, "**", "*.js"), recursive=True))


def _registered_actions():
    names = set()
    for f in _js_files():
        for blk in re.findall(r"registerActions\(\{(.*?)\}\);", _read(f), re.S):
            names |= set(re.findall(r"(?:^|[\s,{])([A-Za-z_]\w*)\s*(?=[:,}\n]|$)", blk))
    return names


# Suite statis dan integrasi modul ES frontend Monitoring + runner node:test
class TestFase2Frontend(unittest.TestCase):
    def test_01_halaman_tanpa_handler_inline_dan_versi_aset(self):
        r_tdc = client.get("/")
        self.assertEqual(r_tdc.status_code, 200)
        self.assertEqual(r_tdc.headers.get("cache-control"), "no-cache")

        r = client.get("/monitoring")
        self.assertEqual(r.status_code, 200)
        html = r.text
        self.assertNotIn("__ASSET_VERSION__", html)
        self.assertIn(f"/public/js/main.js?v={ASSET_VERSION}", html)
        self.assertIn('type="module"', html)
        self.assertEqual(r.headers.get("cache-control"), "no-cache")
        inline = re.findall(r"\son[a-z]+\s*=", html)
        self.assertEqual(inline, [], f"Masih ada handler inline: {inline[:5]}")
        self.assertNotIn("javascript:", html)
        # tanpa sisa mode demo / data palsu
        for kata in ("demoRoleSwitch", "switchRoleDemo", "PLN_LOGO_DATA_URI", "dummy"):
            self.assertNotIn(kata, html)
        # modul juga tidak boleh menulis handler inline
        for f in _js_files():
            self.assertEqual(re.findall(r"\son(?:click|change|input|submit|keydown|error|load)\s*=", _read(f)), [], f)

    def test_02_import_antar_modul_valid(self):
        exports = {}
        for f in _js_files():
            s = _read(f)
            names = set(re.findall(r"export (?:async )?(?:function|const|class|let) ([\w$]+)", s))
            for g in re.findall(r"export \{([^}]+)\}", s):
                names |= {x.strip().split(" as ")[-1] for x in g.split(",") if x.strip()}
            exports[os.path.normpath(f)] = names
        for f in _js_files():
            for names, src in re.findall(r"import \{([^}]+)\} from '([^']+)'", _read(f)):
                target = os.path.normpath(os.path.join(os.path.dirname(f), src))
                self.assertIn(target, exports, f"{f}: modul {src} tidak ada")
                for n in names.split(","):
                    n = n.strip().split(" as ")[0]
                    if n:
                        self.assertIn(n, exports[target], f"{f}: '{n}' tidak diekspor oleh {src}")

    def test_03_semua_aksi_terdaftar(self):
        reg = _registered_actions()
        sources = [INDEX] + _js_files()
        used = set()
        for f in sources:
            used |= set(re.findall(r'data-(?:action|change|input|enter)="([A-Za-z]+)"', _read(f)))
        used.discard("nama")  # contoh di komentar actions.js
        self.assertEqual(sorted(used - reg), [], "Aksi dipakai di markup tetapi tidak didaftarkan")

    def test_04_id_elemen_tersedia(self):
        standalone_views = {
            "verify_certificate.js": os.path.join(ROOT, "views", "verify_certificate.html"),
        }
        page_ids = set(re.findall(r'\bid="([\w-]+)"', _read(INDEX)))
        dyn_ids = set()
        used = set()
        for f in _js_files():
            s = _read(f)
            base = os.path.basename(f)
            if base in standalone_views:
                target_ids = set(re.findall(r'\bid="([\w-]+)"', _read(standalone_views[base])))
                target_used = set(re.findall(r"byId\('([\w-]+)'\)", s)) | set(re.findall(r"getElementById\('([\w-]+)'\)", s))
                missing_standalone = sorted(i for i in target_used if i not in target_ids)
                self.assertEqual(missing_standalone, [], f"ID tidak ditemukan di {standalone_views[base]}: {missing_standalone}")
                continue
            dyn_ids |= set(re.findall(r'\bid="([\w-]+)"', s))
            used |= set(re.findall(r"byId\('([\w-]+)'\)", s))
            used |= set(re.findall(r"getElementById\('([\w-]+)'\)", s))
        missing = sorted(i for i in used if i not in page_ids and i not in dyn_ids)
        self.assertEqual(missing, [], f"ID tidak ditemukan di halaman/modul: {missing}")
        # ID halaman harus unik
        all_ids = re.findall(r'\bid="([\w-]+)"', _read(INDEX))
        dup = sorted({i for i in all_ids if all_ids.count(i) > 1})
        self.assertEqual(dup, [], f"ID ganda: {dup}")

    def test_05_aset_statis_dan_header_cache(self):
        r = client.get("/public/js/main.js")
        self.assertEqual(r.status_code, 200)
        self.assertIn("javascript", r.headers.get("content-type", ""))
        self.assertEqual(r.headers.get("cache-control"), "public, max-age=0, must-revalidate")
        r = client.get("/public/css/app.css")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers.get("cache-control"), "public, max-age=86400")
        for path in ("/public/img/pln_logo.png", "/pln_logo.png", "/favicon.ico", "/bg_login.jpg"):
            self.assertEqual(client.get(path).status_code, 200, path)
        self.assertEqual(client.get("/api/health").headers.get("cache-control"), "no-store")
        # semua CSS yang dirujuk halaman ada
        for href in re.findall(r'href="(/public/css/[^"?]+)', _read(INDEX)):
            self.assertEqual(client.get(href).status_code, 200, href)

    def test_06_unit_test_node(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("Node.js tidak tersedia — unit test frontend dijalankan di CI")
        files = sorted(glob.glob(os.path.join(ROOT, "tests", "frontend", "*.test.mjs")))
        self.assertTrue(files)
        res = subprocess.run([node, "--test", *files], capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stdout[-3000:] + res.stderr[-2000:])


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=2).result
    sys.exit(0 if result.wasSuccessful() else 1)
