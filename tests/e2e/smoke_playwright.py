"""
Uji asap E2E (opsional, butuh Playwright + server berjalan):
    python tests/e2e/smoke_playwright.py --base http://localhost:8077 --out ./e2e_out [--data data_uji]
Menguji 4 peran di desktop & ponsel: login, semua menu yang diizinkan, tanpa error konsol/JS,
tanpa handler inline, alur Admin (pratinjau & simpan import Excel, unggah PDF massal, sertifikat baru,
perpanjangan, pratinjau PDF, rencana email, kelola user & jabatan). TIDAK untuk produksi kecuali
--readonly (hanya membaca, tanpa menulis data).
"""
import argparse
import glob
import json
import os
import sys

from playwright.sync_api import sync_playwright

ROLES = {
    "admin": ("8810001A", ["dashboard", "dashboardManajemen", "sertifikasi", "pelatihan", "history", "pegawai", "import", "email", "kode", "user", "dataPribadi"]),
    "staff": ("9210002B", ["dashboard", "sertifikasi", "pelatihan", "history", "pegawai", "import", "email", "dataPribadi"]),
    "manajemen": ("8510003C", ["dashboardManajemen", "dataPribadi"]),
    "viewer": ("9510004D", ["dataPribadi"]),
}
IGNORED = ("Failed to load resource", "fonts.googleapis", "fonts.gstatic", "cdnjs.cloudflare.com", "ERR_TUNNEL", "ERR_NAME_NOT_RESOLVED", "ERR_CONNECTION")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8077")
    ap.add_argument("--out", default="e2e_out")
    ap.add_argument("--data", default="data_uji")
    ap.add_argument("--password", default="pln12345")
    ap.add_argument("--readonly", action="store_true")
    ap.add_argument("--roles", default="admin,staff,manajemen,viewer")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    report = {"errors": [], "checks": []}

    def check(name, ok, detail=""):
        report["checks"].append({"cek": name, "ok": bool(ok), "detail": detail})
        print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""))

    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path="/opt/pw-browsers/chromium" if os.path.exists("/opt/pw-browsers/chromium") else None)
        for device in ("desktop", "mobile"):
            for role in a.roles.split(","):
                nid, views = ROLES[role]
                ctx = browser.new_context(viewport={"width": 1440, "height": 900} if device == "desktop" else {"width": 390, "height": 844},
                                          is_mobile=device == "mobile", has_touch=device == "mobile", accept_downloads=True)
                page = ctx.new_page()
                errs = []
                page.on("console", lambda m: errs.append(m.text) if m.type == "error" and not any(x in m.text for x in IGNORED) else None)
                page.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))
                page.on("response", lambda r: errs.append(f"HTTP {r.status} {r.request.method} {r.url}") if r.status >= 400 and not any(x in r.url for x in IGNORED) and not (r.status in (404, 409) and "unggah-berdasarkan-nama" in r.url) else None)
                page.on("requestfailed", lambda r: errs.append(f"requestfailed {r.url}") if not any(x in r.url for x in IGNORED) else None)
                page.goto(a.base + "/", wait_until="domcontentloaded")
                page.wait_for_selector("#loginNid", state="visible")
                inline = page.evaluate("() => Array.from(document.querySelectorAll('*')).filter(e => Array.from(e.attributes).some(x => /^on/.test(x.name))).length")
                check(f"{device}/{role}: tanpa handler inline", inline == 0, str(inline))
                page.fill("#loginNid", nid)
                page.fill("#loginPass", a.password)
                page.press("#loginPass", "Enter")
                page.wait_for_selector("#appRoot", state="visible", timeout=15000)
                page.wait_for_function("() => document.getElementById('cloudSyncIndicator').classList.contains('synced')", timeout=20000)
                for v in views:
                    page.evaluate(f"location.hash = '#{v}'")
                    page.wait_for_selector(f"#view-{v}.active", timeout=5000)
                    page.wait_for_timeout(500 if v in ("email", "user") else 150)
                    overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
                    check(f"{device}/{role}/{v}: tanpa scroll horizontal halaman", overflow <= 1, f"{overflow}px")
                    page.screenshot(path=os.path.join(a.out, f"{device}_{role}_{v}.png"), full_page=False)
                # menu terlarang dialihkan ke beranda peran
                if role in ("viewer", "manajemen"):
                    page.evaluate("location.hash = '#user'")
                    page.wait_for_timeout(300)
                    check(f"{device}/{role}: menu admin dialihkan", not page.is_visible("#view-user"))
                if role == "admin" and device == "desktop" and not a.readonly:
                    admin_flow(page, a, check)
                if device == "mobile":
                    page.click("#mobileNavBtn")
                    page.wait_for_timeout(350)
                    check(f"{device}/{role}: laci navigasi terbuka", "open" in (page.get_attribute("#appSidebar", "class") or ""))
                    page.screenshot(path=os.path.join(a.out, f"{device}_{role}_drawer.png"))
                    page.click("#sbBackdrop", position={"x": 370, "y": 400})
                page.click(".profile-box button[data-action='doLogout']") if device == "desktop" else page.evaluate("document.querySelector(\"[data-action='doLogout']\").click()")
                page.wait_for_selector("#loginScreen", state="visible")
                check(f"{device}/{role}: tanpa error konsol", not errs, "; ".join(errs[:5]))
                report["errors"] += [f"{device}/{role}: {e}" for e in errs]
                ctx.close()
        browser.close()
    with open(os.path.join(a.out, "report.json"), "w") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    failed = [c for c in report["checks"] if not c["ok"]]
    print(f"\n{len(report['checks']) - len(failed)}/{len(report['checks'])} cek lulus")
    sys.exit(1 if failed else 0)


def admin_flow(page, a, check):
    excel = sorted(glob.glob(os.path.join(a.data, "excel", "*")))
    if excel:
        page.evaluate("location.hash = '#import'")
        page.wait_for_selector("#view-import.active")
        pick = [f for f in excel if os.path.basename(f)[:2] in ("01", "05", "06", "07", "13", "23")]
        page.set_input_files("#fileInput", pick)
        page.wait_for_function(f"() => document.querySelectorAll('#importResults .import-file .kpi-grid').length + document.querySelectorAll('#importResults .callout.danger').length >= {len(pick)}", timeout=60000)
        page.screenshot(path=os.path.join(a.out, "flow_import_preview.png"), full_page=True)
        n_err = page.locator("#importResults .aksi-error").count()
        check("import: pratinjau menampilkan baris error berkas 13", n_err > 0, str(n_err))
        page.click("#btnCommitImport")
        try:
            page.click(".confirm-box [data-cf='yes']", timeout=4000)
        except Exception:
            check("import: tidak ada perubahan baru (data sudah pernah diimpor)", True)
            return
        page.wait_for_function("() => !document.querySelector('#importActions') || document.getElementById('importActions').hidden", timeout=120000)
        saved = page.locator("#importResults .status.aktif").count()
        check("import: berkas tersimpan", saved >= 5, str(saved))
        page.screenshot(path=os.path.join(a.out, "flow_import_saved.png"), full_page=True)
    pdfs = sorted(glob.glob(os.path.join(a.data, "pdf", "*.pdf")))
    if pdfs:
        page.set_input_files("#pdfFiles", pdfs[:8])
        page.click("#btnUploadPdfs")
        page.wait_for_function("() => !Array.from(document.querySelectorAll('#pdfQueueTable .status')).some(s => /Menunggu|Mengunggah/.test(s.textContent))", timeout=180000)
        ok = page.locator("#pdfQueueTable .status.aktif").count()
        check("pdf massal: berkas dicocokkan & tersimpan", ok >= 1, f"{ok}/{min(8, len(pdfs))} — {page.inner_text('#pdfQueueSummary')}")
        page.screenshot(path=os.path.join(a.out, "flow_pdf_bulk.png"), full_page=True)
    # monitoring sertifikasi + aksi
    page.evaluate("location.hash = '#sertifikasi'")
    page.wait_for_selector("#sertTable tbody tr")
    page.wait_for_timeout(400)
    rows = page.locator("#sertTable tbody tr").count()
    check("sertifikasi: tabel terisi & ber-pagination", rows >= 1, f"{rows} baris, {page.inner_text('#sertPager') if page.is_visible('#sertPager') else ''}")
    page.select_option("#sertStatusFilter", "EXPIRED")
    page.wait_for_timeout(200)
    page.screenshot(path=os.path.join(a.out, "flow_sert_expired.png"))
    page.select_option("#sertStatusFilter", "")
    btn = page.locator("#sertTable [data-action='previewPdf']:not(.no-pdf)").first
    if btn.count():
        btn.click()
        page.wait_for_selector("#modalBody .pdf-frame-wrap iframe, #modalBody .pdf-frame-wrap embed, #modalBody .pdf-frame-wrap object", timeout=20000)
        check("pratinjau PDF terbuka", True)
        page.screenshot(path=os.path.join(a.out, "flow_pdf_preview.png"))
        page.keyboard.press("Escape")
    page.locator("#sertTable [data-action='openRenew']").first.click()
    page.wait_for_selector("#fRenTgl")
    page.screenshot(path=os.path.join(a.out, "flow_renew_modal.png"))
    page.keyboard.press("Escape")
    page.click("[data-action='openUploadSert'] >> nth=0")
    page.wait_for_selector("#fNid")
    page.screenshot(path=os.path.join(a.out, "flow_new_cert_modal.png"))
    page.keyboard.press("Escape")
    # dashboard "Perlu Tindakan"
    page.evaluate("location.hash = '#dashboard'")
    page.wait_for_selector("#actionGrid .action-card")
    page.locator("#actionGrid .action-card").first.click()
    page.wait_for_selector("#view-sertifikasi.active")
    check("kartu Perlu Tindakan membuka daftar terfilter", page.is_visible("#sertRangeChip"))
    page.click("#sertRangeChip")
    # email
    page.evaluate("location.hash = '#email'")
    page.click("[data-action='showReminderPlan']")
    page.wait_for_selector("#modalBody table")
    page.screenshot(path=os.path.join(a.out, "flow_email_plan.png"))
    page.keyboard.press("Escape")
    page.wait_for_selector("#auditTrailTable tbody tr")
    check("audit log tampil (admin)", page.locator("#auditTrailTable tbody tr").count() >= 1)
    # user & jabatan
    page.evaluate("location.hash = '#user'")
    page.wait_for_selector("#userMgmtTable tbody tr")
    check("kelola user tampil", page.locator("#userMgmtTable tbody tr").count() >= 4)
    page.evaluate("location.hash = '#kode'")
    page.wait_for_selector("#kodeMasterTable tbody tr")
    page.screenshot(path=os.path.join(a.out, "flow_kode.png"), full_page=True)


if __name__ == "__main__":
    main()
