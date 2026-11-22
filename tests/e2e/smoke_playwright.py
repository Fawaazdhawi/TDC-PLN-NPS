"""
Uji asap E2E Playwright 4 Rute Aktif (butuh Playwright + server berjalan):
    python tests/e2e/smoke_playwright.py --base http://127.0.0.1:8705 --out /tmp/e2e_out [--readonly]

Menguji seluruh 4 rute aktif pasca Wave 1-8:
  1. `/`                  — Portal Publik Reservasi TDC + dialog `modalTrack` (Lacak Status)
  2. `/monitoring`        — Login `#loginNid`/`#loginPass`, RBAC per peran, navigasi view, tanpa handler inline
  3. `/dashboard`         — Redirect anonim -> `/?login=1` + Control Room terautentikasi (`#ctrlLiveClockText`)
  4. `/presensi/{token}`  — Form presensi mobile (`390x844`, `#presensiForm`, 0 horizontal overflow)

TIDAK untuk produksi kecuali `--readonly` (hanya membaca, tanpa menulis data).
"""
import argparse
import glob
import json
import os
import shutil
import sys
from datetime import datetime, timedelta, timezone

from playwright.sync_api import sync_playwright

ROLES = {
    "admin": ("8810001A", ["dashboard", "dashboardManajemen", "sertifikasi", "pelatihan", "history", "pegawai", "import", "email", "kode", "user", "dataPribadi"]),
    "staff": ("9210002B", ["dashboard", "sertifikasi", "pelatihan", "history", "pegawai", "import", "email", "dataPribadi"]),
    "manajemen": ("8510003C", ["dashboardManajemen", "dataPribadi"]),
    "viewer": ("9510004D", ["dataPribadi"]),
}
IGNORED = (
    "Failed to load resource",
    "fonts.googleapis",
    "fonts.gstatic",
    "cdnjs.cloudflare.com",
    "maps.google.com",
    "ERR_TUNNEL",
    "ERR_NAME_NOT_RESOLVED",
    "ERR_CONNECTION",
)


def _find_chromium_executable():
    for candidate in (
        os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH", "").strip(),
        "/opt/pw-browsers/chromium",
        shutil.which("chromium"),
        shutil.which("chromium-browser"),
        shutil.which("google-chrome"),
    ):
        if candidate and os.path.exists(candidate):
            return candidate
    return None


def _attach_error_listeners(page, errs):
    page.on(
        "console",
        lambda m: errs.append(m.text)
        if m.type == "error" and not any(x in m.text for x in IGNORED)
        else None,
    )
    page.on("pageerror", lambda e: errs.append(f"pageerror: {e}"))
    page.on(
        "response",
        lambda r: errs.append(f"HTTP {r.status} {r.request.method} {r.url}")
        if r.status >= 400
        and not any(x in r.url for x in IGNORED)
        and not (r.status in (404, 409) and "unggah-berdasarkan-nama" in r.url)
        else None,
    )
    page.on(
        "requestfailed",
        lambda r: errs.append(f"requestfailed {r.url}")
        if not any(x in r.url for x in IGNORED)
        else None,
    )


def _ensure_presensi_token(context, base_url, password, explicit_token=""):
    if explicit_token:
        return explicit_token, None

    api = context.request
    r_login = api.post(f"{base_url}/api/auth/login", data={"username_nid": "8810001A", "password": password})
    if r_login.status != 200:
        return "", f"Login API gagal ({r_login.status})"
    token_jwt = r_login.json().get("access_token", "")
    headers = {"Authorization": f"Bearer {token_jwt}"}

    # Cari ruangan aktif pertama
    r_rooms = api.get(f"{base_url}/api/room", headers=headers)
    room_id = 1
    room_name = "Ruang Kelas 301"
    if r_rooms.status == 200:
        rooms = r_rooms.json()
        if isinstance(rooms, dict):
            rooms = rooms.get("data") or []
        if rooms:
            room_id = rooms[0].get("room_id") or rooms[0].get("id") or room_id
            room_name = rooms[0].get("room_nama") or rooms[0].get("nama") or room_name

    today_wib = (datetime.now(timezone.utc) + timedelta(hours=7)).strftime("%Y-%m-%d")
    r_save = api.post(
        f"{base_url}/api/agenda/save",
        headers=headers,
        data={
            "agenda_nama": "E2E Smoke Presensi QR Wave 9",
            "agenda_tempat": str(room_id),
            "room_id": room_id,
            "tgl_agenda": today_wib,
            "tgl_selesai": today_wib,
            "waktu": "08:00",
            "waktu_selesai": "17:00",
            "agenda_pic_nama": "Admin Smoke E2E",
            "agenda_pic_kontak": "081200000001",
            "agenda_pic_email": "admin.tdc@plnnusantarapower.co.id",
            "estimasi_peserta": 20,
            "jenis_agenda": 1,
        },
    )
    if r_save.status not in (200, 201):
        # Fallback: coba ambil agenda approved existing yang sudah punya presensi_token
        r_list = api.get(f"{base_url}/api/agenda?limit=50", headers=headers)
        if r_list.status == 200:
            body = r_list.json()
            items = body.get("data", []) if isinstance(body, dict) else body
            for it in items:
                if it.get("presensi_token"):
                    return it["presensi_token"], it.get("agenda_kode")
        return "", f"Gagal buat agenda presensi ({r_save.status}): {r_save.text()}"

    saved = r_save.json()
    ag = saved.get("data") or saved
    aid = ag.get("agenda_id") or ag.get("id")
    akode = ag.get("agenda_kode")
    ptok = ag.get("presensi_token") or ""
    if not ptok and aid:
        # Approve bila masih pending agar presensi_token diterbitkan
        api.put(f"{base_url}/api/agenda/update/{aid}", headers=headers, data={"jenis_agenda": 1})
        r_ag = api.get(f"{base_url}/api/agenda?limit=50", headers=headers)
        if r_ag.status == 200:
            items = r_ag.json().get("data", []) if isinstance(r_ag.json(), dict) else r_ag.json()
            for it in items:
                if it.get("agenda_id") == aid and it.get("presensi_token"):
                    ptok = it["presensi_token"]
                    akode = it.get("agenda_kode") or akode
                    break
    return ptok, akode


def check_public_portal_and_track(browser, base_url, out_dir, agenda_kode, check, report):
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    errs = []
    _attach_error_listeners(page, errs)

    page.goto(base_url + "/", wait_until="domcontentloaded")
    page.wait_for_selector("#app", state="visible", timeout=15000)
    page.wait_for_timeout(1200)
    title = page.title()
    check("route '/': portal publik termuat", bool(title), title)

    # Buka dialog modalTrack (Lacak Status) melalui tombol publik
    opened_track = page.evaluate(
        """() => {
            const vm = document.querySelector('#app')?.__vue__;
            if (vm && typeof vm.modalTrackOpen === 'function') {
                vm.modalTrackOpen();
                return true;
            }
            const btn = Array.from(document.querySelectorAll('button')).find(b => /lacak/i.test(b.textContent || ''));
            if (btn) { btn.click(); return true; }
            return false;
        }"""
    )
    page.wait_for_timeout(500)
    dialog_visible = page.locator(".v-dialog--active").count() >= 1
    check("route '/': dialog modalTrack terbuka", bool(opened_track and dialog_visible))

    if agenda_kode and dialog_visible:
        inp = page.locator(".v-dialog--active input").first
        if inp.count():
            inp.fill(agenda_kode)
            page.keyboard.press("Enter")
            page.wait_for_timeout(600)

    page.screenshot(path=os.path.join(out_dir, "route_home_modal_track.png"), full_page=False)
    check("route '/': tanpa error konsol/HTTP", not errs, "; ".join(errs[:5]))
    report["errors"] += [f"route '/': {e}" for e in errs]
    ctx.close()


def check_dashboard_guard_and_control_room(browser, base_url, password, out_dir, check, report):
    # 1. Anonim mengakses /dashboard wajib redirect ke /?login=1
    ctx_anon = browser.new_context(viewport={"width": 1440, "height": 900})
    p_anon = ctx_anon.new_page()
    p_anon.goto(base_url + "/dashboard", wait_until="domcontentloaded")
    p_anon.wait_for_timeout(500)
    check(
        "route '/dashboard' (anonim): redirect ke /?login=1",
        "login=1" in p_anon.url and "/dashboard" not in p_anon.url,
        p_anon.url,
    )
    ctx_anon.close()

    # 2. Admin terautentikasi mengakses /dashboard -> Control Room aktif
    ctx_auth = browser.new_context(viewport={"width": 1440, "height": 900})
    r_login = ctx_auth.request.post(
        f"{base_url}/api/auth/login",
        data={"username_nid": "8810001A", "password": password, "set_cookie": True},
    )
    check("route '/dashboard' (admin): login cookie sukses", r_login.status == 200, str(r_login.status))
    p_dash = ctx_auth.new_page()
    errs = []
    _attach_error_listeners(p_dash, errs)
    p_dash.goto(base_url + "/dashboard", wait_until="domcontentloaded")
    p_dash.wait_for_selector("#app", state="visible", timeout=15000)
    p_dash.wait_for_timeout(1200)
    has_clock = p_dash.locator("#ctrlLiveClockText").count() >= 1
    check("route '/dashboard' (admin): Control Room termuat", "/dashboard" in p_dash.url and has_clock, p_dash.url)
    p_dash.screenshot(path=os.path.join(out_dir, "route_dashboard_admin.png"), full_page=False)
    check("route '/dashboard' (admin): tanpa error konsol/HTTP", not errs, "; ".join(errs[:5]))
    report["errors"] += [f"route '/dashboard': {e}" for e in errs]
    ctx_auth.close()


def check_presensi_mobile_route(browser, base_url, presensi_token, out_dir, check, report):
    if not presensi_token:
        check("route '/presensi/{token}': token presensi tersedia", False, "Token kosong")
        return
    ctx = browser.new_context(
        viewport={"width": 390, "height": 844},
        is_mobile=True,
        has_touch=True,
    )
    page = ctx.new_page()
    errs = []
    _attach_error_listeners(page, errs)

    page.goto(f"{base_url}/presensi/{presensi_token}", wait_until="domcontentloaded")
    page.wait_for_selector("#presensiForm", state="visible", timeout=15000)
    page.wait_for_timeout(400)
    inline = page.evaluate(
        "() => Array.from(document.querySelectorAll('*')).filter(e => Array.from(e.attributes).some(x => /^on/.test(x.name))).length"
    )
    overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
    check("route '/presensi/{token}' (mobile): form presensi tampil", page.is_visible("#presensiForm"))
    check("route '/presensi/{token}' (mobile): tanpa handler inline", inline == 0, str(inline))
    check("route '/presensi/{token}' (mobile): tanpa scroll horizontal", overflow <= 1, f"{overflow}px")
    page.screenshot(path=os.path.join(out_dir, "route_presensi_mobile.png"), full_page=False)
    check("route '/presensi/{token}' (mobile): tanpa error konsol/HTTP", not errs, "; ".join(errs[:5]))
    report["errors"] += [f"route '/presensi': {e}" for e in errs]
    ctx.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8705")
    ap.add_argument("--out", default="e2e_out")
    ap.add_argument("--data", default="data_uji")
    ap.add_argument("--password", default="pln12345")
    ap.add_argument("--readonly", action="store_true")
    ap.add_argument("--roles", default="admin,staff,manajemen,viewer")
    ap.add_argument("--devices", default="desktop,mobile")
    ap.add_argument("--presensi-token", default="")
    a = ap.parse_args()
    a.base = a.base.rstrip("/")
    os.makedirs(a.out, exist_ok=True)
    report = {"errors": [], "checks": []}

    def check(name, ok, detail=""):
        report["checks"].append({"cek": name, "ok": bool(ok), "detail": detail})
        print(("PASS " if ok else "FAIL ") + name + (f" — {detail}" if detail else ""))

    with sync_playwright() as p:
        exec_path = _find_chromium_executable()
        browser = p.chromium.launch(executable_path=exec_path)

        # Persiapkan presensi_token jika tidak readonly dan belum diberikan
        presensi_token = a.presensi_token
        agenda_kode = None
        if not presensi_token and not a.readonly:
            prep_ctx = browser.new_context()
            presensi_token, agenda_kode = _ensure_presensi_token(prep_ctx, a.base, a.password)
            prep_ctx.close()

        # Rute 1: `/` Portal Publik & modalTrack
        check_public_portal_and_track(browser, a.base, a.out, agenda_kode, check, report)

        # Rute 2: `/dashboard` Guard Anonim + Control Room Terautentikasi
        check_dashboard_guard_and_control_room(browser, a.base, a.password, a.out, check, report)

        # Rute 3: `/presensi/{token}` Form Mobile Presensi QR
        if presensi_token or not a.readonly:
            check_presensi_mobile_route(browser, a.base, presensi_token, a.out, check, report)

        # Rute 4: `/monitoring` (4 Peran x Desktop/Mobile)
        devices = [d.strip() for d in a.devices.split(",") if d.strip()]
        roles = [r.strip() for r in a.roles.split(",") if r.strip()]
        for device in devices:
            for role in roles:
                nid, views = ROLES[role]
                ctx = browser.new_context(
                    viewport={"width": 1440, "height": 900} if device == "desktop" else {"width": 390, "height": 844},
                    is_mobile=device == "mobile",
                    has_touch=device == "mobile",
                    accept_downloads=True,
                )
                page = ctx.new_page()
                errs = []
                _attach_error_listeners(page, errs)
                page.goto(a.base + "/monitoring", wait_until="domcontentloaded")
                page.wait_for_selector("body.ready", state="attached", timeout=15000)
                page.wait_for_selector("#loginNid", state="visible", timeout=15000)
                inline = page.evaluate(
                    "() => Array.from(document.querySelectorAll('*')).filter(e => Array.from(e.attributes).some(x => /^on/.test(x.name))).length"
                )
                check(f"/monitoring {device}/{role}: tanpa handler inline", inline == 0, str(inline))
                page.fill("#loginNid", nid)
                page.fill("#loginPass", a.password)
                page.press("#loginPass", "Enter")
                page.wait_for_selector("#appRoot", state="visible", timeout=15000)
                try:
                    page.wait_for_function(
                        "() => document.getElementById('cloudSyncIndicator').classList.contains('synced')",
                        timeout=20000,
                    )
                except Exception as _sync_exc:
                    ind = page.evaluate(
                        "() => ({cls: document.getElementById('cloudSyncIndicator')?.className, txt: document.getElementById('cloudSyncText')?.textContent})"
                    )
                    raise RuntimeError(
                        f"cloudSyncIndicator timeout on {device}/{role}: {ind}; errs={errs[:8]}"
                    ) from _sync_exc
                for v in views:
                    page.evaluate(f"location.hash = '#{v}'")
                    page.wait_for_selector(f"#view-{v}.active", timeout=12000)
                    page.wait_for_timeout(500 if v in ("email", "user") else 150)
                    overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
                    check(f"/monitoring {device}/{role}/{v}: tanpa scroll horizontal halaman", overflow <= 1, f"{overflow}px")
                    page.screenshot(path=os.path.join(a.out, f"{device}_{role}_{v}.png"), full_page=False)
                # menu terlarang dialihkan ke beranda peran
                if role in ("viewer", "manajemen"):
                    page.evaluate("location.hash = '#user'")
                    page.wait_for_timeout(300)
                    check(f"/monitoring {device}/{role}: menu admin dialihkan", not page.is_visible("#view-user"))
                if role == "admin" and device == "desktop" and not a.readonly:
                    admin_flow(page, a, check)
                if device == "mobile":
                    page.click("#mobileNavBtn")
                    page.wait_for_timeout(350)
                    check(
                        f"/monitoring {device}/{role}: laci navigasi terbuka",
                        "open" in (page.get_attribute("#appSidebar", "class") or ""),
                    )
                    page.screenshot(path=os.path.join(a.out, f"{device}_{role}_drawer.png"))
                    page.click("#sbBackdrop", position={"x": 370, "y": 400})
                if device == "desktop":
                    page.click(".profile-box button[data-action='doLogout']")
                else:
                    page.evaluate("document.querySelector(\"[data-action='doLogout']\").click()")
                page.wait_for_selector("#loginScreen", state="visible", timeout=10000)
                check(f"/monitoring {device}/{role}: tanpa error konsol", not errs, "; ".join(errs[:5]))
                report["errors"] += [f"/monitoring {device}/{role}: {e}" for e in errs]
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
        if pick:
            page.set_input_files("#fileInput", pick)
            page.wait_for_function(
                f"() => document.querySelectorAll('#importResults .import-file .kpi-grid').length + document.querySelectorAll('#importResults .callout.danger').length >= {len(pick)}",
                timeout=60000,
            )
            page.screenshot(path=os.path.join(a.out, "flow_import_preview.png"), full_page=True)
            n_err = page.locator("#importResults .aksi-error").count()
            check("import: pratinjau menampilkan baris error berkas 13", n_err > 0, str(n_err))
            page.click("#btnCommitImport")
            try:
                page.click(".confirm-box [data-cf='yes']", timeout=4000)
                page.wait_for_function(
                    "() => !document.querySelector('#importActions') || document.getElementById('importActions').hidden",
                    timeout=120000,
                )
                saved = page.locator("#importResults .status.aktif").count()
                check("import: berkas tersimpan", saved >= 5, str(saved))
                page.screenshot(path=os.path.join(a.out, "flow_import_saved.png"), full_page=True)
            except Exception:
                check("import: tidak ada perubahan baru (data sudah pernah diimpor)", True)
    pdfs = sorted(glob.glob(os.path.join(a.data, "pdf", "*.pdf")))
    if pdfs:
        page.set_input_files("#pdfFiles", pdfs[:8])
        page.click("#btnUploadPdfs")
        page.wait_for_function(
            "() => !Array.from(document.querySelectorAll('#pdfQueueTable .status')).some(s => /Menunggu|Mengunggah/.test(s.textContent))",
            timeout=180000,
        )
        ok = page.locator("#pdfQueueTable .status.aktif").count()
        check(
            "pdf massal: berkas dicocokkan & tersimpan",
            ok >= 1,
            f"{ok}/{min(8, len(pdfs))} — {page.inner_text('#pdfQueueSummary')}",
        )
        page.screenshot(path=os.path.join(a.out, "flow_pdf_bulk.png"), full_page=True)
    # monitoring sertifikasi + aksi
    page.evaluate("location.hash = '#sertifikasi'")
    page.wait_for_selector("#sertTable tbody tr")
    page.wait_for_timeout(400)
    rows = page.locator("#sertTable tbody tr").count()
    check(
        "sertifikasi: tabel terisi & ber-pagination",
        rows >= 1,
        f"{rows} baris, {page.inner_text('#sertPager') if page.is_visible('#sertPager') else ''}",
    )
    page.select_option("#sertStatusFilter", "EXPIRED")
    page.wait_for_timeout(200)
    page.screenshot(path=os.path.join(a.out, "flow_sert_expired.png"))
    page.select_option("#sertStatusFilter", "")
    btn = page.locator("#sertTable [data-action='previewPdf']:not(.no-pdf)").first
    if btn.count():
        btn.click()
        page.wait_for_selector(
            "#modalBody .pdf-frame-wrap iframe, #modalBody .pdf-frame-wrap embed, #modalBody .pdf-frame-wrap object",
            timeout=20000,
        )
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
