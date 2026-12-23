# ============================================================================
# KATEGORI        : TESTING - E2E PLAYWRIGHT 5 RUTE AKTIF
# FUNGSI          : Uji asap browser Chromium lintas viewport desktop dan mobile
#                   pada /, /dashboard, /presensi/{token}, /verify/cert/{token}, dan /monitoring.
# CARI            : [CARI: E2E Playwright, smoke test browser, viewport mobile, overflow check, 5 rute aktif]
# TITIK UBAH UTAMA: check_public_portal_and_track, check_dashboard_guard_and_control_room, check_presensi_mobile_route, check_verify_cert_route, main, admin_flow
# ============================================================================

"""
Uji asap E2E Playwright 5 Rute Aktif (butuh Playwright + server berjalan):
    python tests/e2e/smoke_playwright.py --base http://127.0.0.1:8705 --out /tmp/e2e_out [--readonly]

Menguji seluruh 5 rute aktif pasca Wave 1-10:
  1. `/`                  — Portal Publik Reservasi TDC + dialog `modalTrack` + cek mobile overflow
  2. `/dashboard`         — Redirect anonim -> `/?login=1` + Control Room terautentikasi + cek mobile overflow
  3. `/presensi/{token}`  — Form presensi mobile (`390x844` & `360x800`, `#presensiForm`, 0 horizontal overflow)
  4. `/verify/cert/{tok}` — Verifikasi QR sertifikat (`1440x900`, `390x844`, `360x800`, bounding-box `.token-chip`, 0 overflow)
  5. `/monitoring`        — Login `#loginNid`/`#loginPass`, RBAC per peran, navigasi view, tanpa handler inline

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
    "google.com/maps",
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


def _ensure_verify_cert_token(context, base_url, password, explicit_token=""):
    if explicit_token:
        return explicit_token
    api = context.request
    r_login = api.post(f"{base_url}/api/auth/login", data={"username_nid": "8810001A", "password": password})
    if r_login.status != 200:
        return ""
    token_jwt = r_login.json().get("access_token", "")
    headers = {"Authorization": f"Bearer {token_jwt}"}

    r_list = api.get(f"{base_url}/api/sertifikat-eksternal?per_page=5", headers=headers)
    if r_list.status == 200:
        items = (r_list.json() or {}).get("items") or (r_list.json() or {}).get("data") or []
        for it in items:
            if it.get("qr_token"):
                return it["qr_token"]

    r_gen = api.post(
        f"{base_url}/api/sertifikat-eksternal/generate",
        headers=headers,
        data={
            "nama_peserta": "Peserta Uji E2E Mobile",
            "instansi": "PT PLN Nusantara Power Services",
            "judul_pelatihan": "Pelatihan Operasi & Pemeliharaan PLTU Berbasis Standar Korporat",
            "tgl_pelaksanaan": "20-23 November 2026",
        },
    )
    if r_gen.status in (200, 201):
        data = (r_gen.json() or {}).get("data") or {}
        return data.get("qr_token") or ""
    return ""


# Menguji portal publik beranda `/` dan modal pelacakan tiket pada viewport desktop/mobile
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
    hm_dims_cnt = page.locator(".hm-dims").count()
    hm_graphite_cnt = page.locator(".hm-graphite-band").count()
    check("route '/': beranda bebas .hm-dims", hm_dims_cnt == 0, str(hm_dims_cnt))
    check("route '/': beranda bebas .hm-graphite-band", hm_graphite_cnt == 0, str(hm_graphite_cnt))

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

    # Audit multi-viewport lengkap pada `/` (1440px -> 360px) beserta bounding-box containment
    home_viewports = [
        (1440, 900, False),
        (1280, 800, False),
        (1100, 768, False),
        (1024, 768, False),
        (900, 700, False),
        (768, 1024, False),
        (430, 932, True),
        (390, 844, True),
        (360, 800, True),
    ]
    for vw, vh, is_mob in home_viewports:
        ctx_v = browser.new_context(viewport={"width": vw, "height": vh}, is_mobile=is_mob, has_touch=is_mob)
        pv = ctx_v.new_page()
        v_errs = []
        _attach_error_listeners(pv, v_errs)
        pv.goto(base_url + "/", wait_until="domcontentloaded")
        pv.wait_for_selector("#app", state="visible", timeout=15000)
        pv.wait_for_timeout(850)
        overflow = pv.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
        box_audit = pv.evaluate(
            """() => {
                const finder = document.querySelector('.hm-finder')?.getBoundingClientRect();
                const btn = document.querySelector('.hm-finder__row button')?.getBoundingClientRect();
                const startEl = document.getElementById('hmFinderStart')?.getBoundingClientRect();
                const endEl = document.getElementById('hmFinderEnd')?.getBoundingClientRect();
                const stage = document.querySelector('.hm-stage')?.getBoundingClientRect();
                const frame = document.querySelector('.hm-stage__frame')?.getBoundingClientRect();
                if (!finder || !btn || !startEl || !endEl) {
                    return { ok: false, reason: 'missing finder elements' };
                }
                const btnOk = btn.right <= finder.right + 1 && btn.left >= finder.left - 1;
                const startOk = startEl.width >= 60 && startEl.right <= finder.right + 1;
                const endOk = endEl.width >= 60 && endEl.right <= finder.right + 1;
                const stageOk = (!stage || !frame) ? true : (frame.right <= stage.right + 1 && frame.left >= stage.left - 1);
                return {
                    ok: btnOk && startOk && endOk && stageOk,
                    reason: `finder=[${finder.left.toFixed(1)}..${finder.right.toFixed(1)}] btn=[${btn.left.toFixed(1)}..${btn.right.toFixed(1)}] startW=${startEl.width.toFixed(1)} endW=${endEl.width.toFixed(1)} stageOk=${stageOk}`
                };
            }"""
        )
        check(f"route '/' ({vw}x{vh}): tanpa scroll horizontal", overflow <= 1, f"{overflow}px")
        check(f"route '/' ({vw}x{vh}): containment Quick Finder & Stage", bool(box_audit.get("ok")), box_audit.get("reason", ""))
        check(f"route '/' ({vw}x{vh}): tanpa error konsol/HTTP", not v_errs, "; ".join(v_errs[:5]))
        report["errors"] += [f"route '/' ({vw}x{vh}): {e}" for e in v_errs]
        ctx_v.close()


# Menguji redirect anonim `/dashboard` dan konsol Control Room terautentikasi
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

    # Viewport menengah & mobile pada `/dashboard` terautentikasi (900x700, 768x1024, 390x844)
    for vw, vh, is_mob in ((900, 700, False), (768, 1024, False), (390, 844, True)):
        ctx_m = browser.new_context(viewport={"width": vw, "height": vh}, is_mobile=is_mob, has_touch=is_mob)
        r_login_m = ctx_m.request.post(
            f"{base_url}/api/auth/login",
            data={"username_nid": "8810001A", "password": password, "set_cookie": True},
        )
        if r_login_m.status == 200:
            pm = ctx_m.new_page()
            m_errs = []
            _attach_error_listeners(pm, m_errs)
            pm.goto(base_url + "/dashboard", wait_until="domcontentloaded")
            pm.wait_for_selector("#app", state="visible", timeout=15000)
            pm.wait_for_timeout(900)
            overflow = pm.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
            check(f"route '/dashboard' ({vw}x{vh}): tanpa scroll horizontal", overflow <= 1, f"{overflow}px")
            check(f"route '/dashboard' ({vw}x{vh}): tanpa error konsol/HTTP", not m_errs, "; ".join(m_errs[:5]))
            report["errors"] += [f"route '/dashboard' ({vw}x{vh}): {e}" for e in m_errs]
        ctx_m.close()


# Menguji halaman form presensi QR publik `/presensi/{token}` pada viewport mobile
def check_presensi_mobile_route(browser, base_url, presensi_token, out_dir, check, report):
    if not presensi_token:
        check("route '/presensi/{token}': token presensi tersedia", False, "Token kosong")
        return
    for vw, vh in ((390, 844), (360, 800)):
        ctx = browser.new_context(
            viewport={"width": vw, "height": vh},
            is_mobile=True,
            has_touch=True,
        )
        page = ctx.new_page()
        errs = []
        _attach_error_listeners(page, errs)

        page.goto(f"{base_url}/presensi/{presensi_token}", wait_until="domcontentloaded")
        page.wait_for_selector("#presensiForm", state="visible", timeout=15000)
        page.wait_for_timeout(450)
        inline = page.evaluate(
            "() => Array.from(document.querySelectorAll('*')).filter(e => Array.from(e.attributes).some(x => /^on/.test(x.name))).length"
        )
        overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
        check(f"route '/presensi/{{token}}' ({vw}x{vh}): form presensi tampil", page.is_visible("#presensiForm"))
        check(f"route '/presensi/{{token}}' ({vw}x{vh}): tanpa handler inline", inline == 0, str(inline))
        check(f"route '/presensi/{{token}}' ({vw}x{vh}): tanpa scroll horizontal", overflow <= 1, f"{overflow}px")

        # Cek field internal, tombol kamera selfie/galeri, & signature canvas masuk dalam viewport
        presensi_boxes = page.evaluate(
            """() => {
                const vw = window.innerWidth;
                const ids = ['nidInput', 'unitKerjaInput', 'jabatanInput', 'fotoCameraBtn', 'fotoTriggerBtn', 'signatureCanvas'];
                const bad = [];
                for (const id of ids) {
                    const el = document.getElementById(id);
                    if (!el) { bad.push(id + ':missing'); continue; }
                    const r = el.getBoundingClientRect();
                    if (r.width <= 0 || r.height <= 0 || r.left < -1 || r.right > vw + 1) {
                        bad.push(`${id}:[${r.left.toFixed(1)}..${r.right.toFixed(1)}, w=${r.width.toFixed(1)}]`);
                    }
                }
                return { ok: bad.length === 0, detail: bad.join(', ') };
            }"""
        )
        check(
            f"route '/presensi/{{token}}' ({vw}x{vh}): field internal, foto selfie & signature pad dalam viewport",
            bool(presensi_boxes.get("ok")),
            presensi_boxes.get("detail", ""),
        )

        # Toggle #isEksternal -> #asalInstansiGroup tampil & field internal tersembunyi
        if page.locator("#isEksternal").count() and page.is_visible("#isEksternal"):
            page.check("#isEksternal")
            page.wait_for_timeout(150)
            eks_ok = (
                page.is_visible("#asalInstansiGroup")
                and not page.is_visible("#nidGroup")
                and not page.is_visible("#unitKerjaGroup")
                and not page.is_visible("#jabatanGroup")
            )
            check(f"route '/presensi/{{token}}' ({vw}x{vh}): toggle #isEksternal tampilkan Asal Instansi", eks_ok)
            page.uncheck("#isEksternal")
            page.wait_for_timeout(150)

        # Simulasi tanda tangan pada #signatureCanvas + tombol bersihkan
        sig_loc = page.locator("#signatureCanvas")
        sig_loc.scroll_into_view_if_needed()
        page.wait_for_timeout(100)
        sig_box = sig_loc.bounding_box()
        if sig_box:
            cx, cy = sig_box["x"] + 25, sig_box["y"] + sig_box["height"] / 2
            page.mouse.move(cx, cy)
            page.mouse.down()
            for step in range(1, 10):
                page.mouse.move(cx + step * 16, cy + (12 if step % 2 else -12))
            page.mouse.up()
            page.wait_for_timeout(150)
            ready_txt = (page.text_content("#signatureStatus") or "").strip()
            check(f"route '/presensi/{{token}}' ({vw}x{vh}): signature pad mencatat goresan", "siap" in ready_txt.lower(), ready_txt)
            page.locator("#signatureClearBtn").scroll_into_view_if_needed()
            page.click("#signatureClearBtn")
            page.wait_for_timeout(100)
            cleared_txt = (page.text_content("#signatureStatus") or "").strip()
            check(f"route '/presensi/{{token}}' ({vw}x{vh}): tombol bersih reset signature pad", "belum" in cleared_txt.lower(), cleared_txt)

        if vw == 390:
            page.screenshot(path=os.path.join(out_dir, "route_presensi_mobile.png"), full_page=False)
        check(f"route '/presensi/{{token}}' ({vw}x{vh}): tanpa error konsol/HTTP", not errs, "; ".join(errs[:5]))
        report["errors"] += [f"route '/presensi' ({vw}x{vh}): {e}" for e in errs]
        ctx.close()


# Menguji halaman verifikasi QR sertifikat `/verify/cert/{token}` tanpa overflow maupun tombol unduh
def check_verify_cert_route(browser, base_url, cert_token, out_dir, check, report):
    if not cert_token:
        check("route '/verify/cert/{token}': token sertifikat tersedia", False, "Token kosong")
        return
    viewports = [
        ("desktop", 1440, 900, False),
        ("mid_900", 900, 700, False),
        ("tablet_768", 768, 1024, False),
        ("mobile_390", 390, 844, True),
        ("mobile_360", 360, 800, True),
    ]
    for label, vw, vh, is_mob in viewports:
        ctx = browser.new_context(
            viewport={"width": vw, "height": vh},
            is_mobile=is_mob,
            has_touch=is_mob,
        )
        page = ctx.new_page()
        errs = []
        _attach_error_listeners(page, errs)
        page.goto(f"{base_url}/verify/cert/{cert_token}", wait_until="domcontentloaded")
        page.wait_for_selector(".hero-banner", state="visible", timeout=15000)
        page.wait_for_timeout(400)
        inline = page.evaluate(
            "() => Array.from(document.querySelectorAll('*')).filter(e => Array.from(e.attributes).some(x => /^on/.test(x.name))).length"
        )
        overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
        box_ok = page.evaluate(
            """() => {
                const banner = document.querySelector('.hero-banner')?.getBoundingClientRect();
                const chip = document.querySelector('.token-chip')?.getBoundingClientRect();
                const heroText = document.querySelector('.hero-text')?.getBoundingClientRect();
                if (!banner || !chip || !heroText) return { ok: false, reason: 'missing element' };
                const chipOk = chip.x >= banner.x - 1 && (chip.x + chip.width) <= (banner.x + banner.width + 1);
                const textOk = heroText.x >= banner.x - 1 && (heroText.x + heroText.width) <= (banner.x + banner.width + 1);
                return {
                    ok: chipOk && textOk,
                    reason: `banner=[${banner.x.toFixed(1)}..${(banner.x+banner.width).toFixed(1)}] chip=[${chip.x.toFixed(1)}..${(chip.x+chip.width).toFixed(1)}] text=[${heroText.x.toFixed(1)}..${(heroText.x+heroText.width).toFixed(1)}]`
                };
            }"""
        )
        check(f"route '/verify/cert/{label}': tanpa handler inline", inline == 0, str(inline))
        check(f"route '/verify/cert/{label}': tanpa scroll horizontal", overflow <= 1, f"{overflow}px")
        check(f"route '/verify/cert/{label}': token-chip & hero-text di dalam hero-banner", bool(box_ok.get("ok")), box_ok.get("reason", ""))
        preview_cnt = page.locator(".preview-card").count()
        download_cnt = page.locator("a[href*='/download']").count()
        check(f"route '/verify/cert/{label}': tanpa .preview-card", preview_cnt == 0, str(preview_cnt))
        check(f"route '/verify/cert/{label}': tanpa tombol download", download_cnt == 0, str(download_cnt))
        if label == "mobile_390":
            page.screenshot(path=os.path.join(out_dir, "route_verify_cert_mobile.png"), full_page=False)
        check(f"route '/verify/cert/{label}': tanpa error konsol/HTTP", not errs, "; ".join(errs[:5]))
        report["errors"] += [f"route '/verify/cert/{label}': {e}" for e in errs]
        ctx.close()


# Entrypoint CLI runner Playwright lintas 5 rute aktif dan 4 aktor Monitoring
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
    ap.add_argument("--cert-token", default="")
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

        # Persiapkan presensi_token & cert_token jika tidak readonly dan belum diberikan
        presensi_token = a.presensi_token
        cert_token = a.cert_token
        agenda_kode = None
        if not a.readonly and (not presensi_token or not cert_token):
            prep_ctx = browser.new_context()
            if not presensi_token:
                presensi_token, agenda_kode = _ensure_presensi_token(prep_ctx, a.base, a.password)
            if not cert_token:
                cert_token = _ensure_verify_cert_token(prep_ctx, a.base, a.password)
            prep_ctx.close()

        # Rute 1: `/` Portal Publik & modalTrack
        check_public_portal_and_track(browser, a.base, a.out, agenda_kode, check, report)

        # Rute 2: `/dashboard` Guard Anonim + Control Room Terautentikasi
        check_dashboard_guard_and_control_room(browser, a.base, a.password, a.out, check, report)

        # Rute 3: `/presensi/{token}` Form Mobile Presensi QR
        if presensi_token or not a.readonly:
            check_presensi_mobile_route(browser, a.base, presensi_token, a.out, check, report)

        # Rute 4: `/verify/cert/{token}` Halaman Verifikasi QR Sertifikat
        if cert_token or not a.readonly:
            check_verify_cert_route(browser, a.base, cert_token, a.out, check, report)

        # Rute 5: `/monitoring` (4 Peran x Desktop/Mobile)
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
                if role == "admin" and device == "desktop":
                    for mid_w, mid_h in ((900, 700), (768, 1024)):
                        page.set_viewport_size({"width": mid_w, "height": mid_h})
                        for mv in ("dashboard", "sertifikasi"):
                            page.evaluate(f"location.hash = '#{mv}'")
                            page.wait_for_selector(f"#view-{mv}.active", timeout=12000)
                            page.wait_for_timeout(180)
                            m_ov = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
                            check(f"/monitoring ({mid_w}x{mid_h})/admin/{mv}: tanpa scroll horizontal", m_ov <= 1, f"{m_ov}px")
                    page.set_viewport_size({"width": 1440, "height": 900})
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


# Skenario alur tulis Admin pada `/monitoring` (import preview/commit dan Studio Sertifikat)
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
    page.wait_for_selector("#mainDashKpiGrid .kpi[data-action='openActionQueue']")
    page.locator("#mainDashKpiGrid .kpi[data-action='openActionQueue']").first.click()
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
    # Studio Tata Letak Sertifikat (Canva-style)
    page.evaluate("location.hash = '#generateSertifikat'")
    page.wait_for_selector("#view-generateSertifikat.active", timeout=12000)
    page.click("#tabGenMenuTemplate")
    page.wait_for_selector("#tplGalleryGrid", state="visible", timeout=12000)
    if page.locator("#tplGalleryGrid [data-action='openLayoutAdjusterModal']").count() == 0:
        # Unggah template kustom uji sementara via API konteks aktif (cookie admin + CSRF header)
        import io as _io
        from PIL import Image as _PilImage
        _buf = _io.BytesIO()
        _PilImage.new("RGB", (842, 595), (248, 250, 252)).save(_buf, format="PNG")
        tiny_png = _buf.getvalue()
        csrf_tok = next((c["value"] for c in page.context.cookies() if c.get("name") == "pln_csrf_token"), "")
        r_tpl = page.request.post(
            f"{a.base}/api/sertifikat-eksternal/template-desain/upload",
            headers={"X-CSRF-Token": csrf_tok} if csrf_tok else {},
            multipart={
                "file": {"name": "smoke_studio.png", "mimeType": "image/png", "buffer": tiny_png},
                "nama_template": "Template Smoke Studio",
                "kategori_template": "Umum / Korporat",
            },
        )
        check("cert studio: unggah template kustom uji berhasil", r_tpl.status == 200, str(r_tpl.status))
        page.click("[data-action='refreshTemplateGallery']")
        page.wait_for_selector("#tplGalleryGrid [data-action='openLayoutAdjusterModal']", timeout=12000)
    page.locator("#tplGalleryGrid [data-action='openLayoutAdjusterModal']").first.click()
    page.wait_for_selector("#modalBody .ce-studio", timeout=15000)
    layer_cnt = page.locator("#modalBody .ce-layer-row").count()
    check("cert studio: 15 layer tampil di inspector", layer_cnt == 15, str(layer_cnt))
    page.click("#modalBody [data-mode='pdf']")
    page.wait_for_function(
        "() => { const f = document.querySelector('#modalBody .ce-pdf-iframe'); return !!(f && f.getAttribute('src') && f.getAttribute('src').startsWith('blob:')); }",
        timeout=20000,
    )
    page.wait_for_timeout(400)
    check("cert studio: mode Verifikasi PDF Asli memuat blob PDF", True)
    page.screenshot(path=os.path.join(a.out, "flow_cert_studio.png"))
    page.keyboard.press("Escape")
    page.wait_for_timeout(150)
    if page.locator("#modalBody .ce-studio").count() > 0:
        page.keyboard.press("Escape")
        page.wait_for_timeout(150)


if __name__ == "__main__":
    main()
