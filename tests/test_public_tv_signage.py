# ============================================================================
# KATEGORI        : TESTING - TRACK 3 (PUBLIC TV SIGNAGE /tv & LIVE SYNC)
# FUNGSI          : Menguji rute publik Layar TV (/tv, /tv-jadwal, /signage),
#                   API /api/public/signage/today (anti-PII, rate limit, QR publik,
#                   <= 4 SQL query), subpath /dev/tv, kontrak light-mode & live WS.
# CARI            : [CARI: test public tv signage, /tv, /api/public/signage/today, light mode, live ws]
# TITIK UBAH UTAMA: TestPublicTvSignage
# ============================================================================

import os
import re
import shutil
import subprocess
import sys
import unittest
from datetime import timedelta
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import tests._isolated_env  # noqa: F401,E402

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import event  # noqa: E402

import main  # noqa: E402
from config.database import SessionLocal, engine  # noqa: E402
from config.timeutil import today_wib  # noqa: E402
from models.tdc_reservasi import Agenda, Room  # noqa: E402
from services.state_backend import get_state_backend  # noqa: E402

client = TestClient(main.app)


def _read(rel_path: str) -> str:
    with open(os.path.join(ROOT, rel_path), encoding="utf-8") as fh:
        return fh.read()


def _login_headers(nid: str = "8810001A", pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


class TestPublicTvSignage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        get_state_backend().delete_prefix("rl:")
        cls.admin_hdr = _login_headers("8810001A")

    def test_01_private_signage_remains_401_and_public_signage_works_without_pii(self):
        # Endpoint terautentikasi lama wajib tetap 401 bagi anonim
        r_priv_anon = client.get("/api/reservasi/signage/today")
        self.assertEqual(r_priv_anon.status_code, 401)

        today_dt = today_wib()
        yesterday_str = (today_dt - timedelta(days=1)).isoformat()
        tomorrow_str = (today_dt + timedelta(days=1)).isoformat()
        past_str = (today_dt - timedelta(days=4)).isoformat()

        created_agenda_ids = []
        created_room_id = None
        try:
            with SessionLocal() as db:
                room = Room(
                    room_nama="Ruang Auditorium Publik TV",
                    room_kapasitas="60",
                    room_lantai="1",
                    room_lokasi="Gedung Utama TDC",
                )
                db.add(room)
                db.flush()
                created_room_id = room.room_id

                ag_active = Agenda(
                    agenda_kode="PUBTV-ACTIVE-01",
                    agenda_nama="Pelatihan Sistem Proteksi Digital",
                    agenda_detail="Sesi kelas & praktikum relay proteksi.",
                    agenda_tempat=str(room.room_id),
                    room_id=room.room_id,
                    tgl_agenda=yesterday_str,
                    tgl_selesai=tomorrow_str,
                    waktu="08:00",
                    waktu_selesai="16:30",
                    agenda_pic_nama="Hendra Wijaya",
                    agenda_pic_kontak="081299001122",
                    agenda_pic_email="hendra.rahasia@pln.co.id",
                    agenda_pic_nid="88990011Z",
                    jenis_agenda=1,
                    presensi_token="tok-pubtv-signage-01",
                )
                ag_pending = Agenda(
                    agenda_kode="PUBTV-PENDING-02",
                    agenda_nama="Rapat Pending Rahasia",
                    agenda_tempat=str(room.room_id),
                    room_id=room.room_id,
                    tgl_agenda=today_dt.isoformat(),
                    tgl_selesai=today_dt.isoformat(),
                    waktu="10:00",
                    waktu_selesai="12:00",
                    jenis_agenda=0,
                )
                ag_past = Agenda(
                    agenda_kode="PUBTV-PAST-03",
                    agenda_nama="Briefing Lampau",
                    agenda_tempat=str(room.room_id),
                    room_id=room.room_id,
                    tgl_agenda=past_str,
                    tgl_selesai=past_str,
                    waktu="08:00",
                    waktu_selesai="10:00",
                    jenis_agenda=1,
                )
                db.add_all([ag_active, ag_pending, ag_past])
                db.commit()
                created_agenda_ids = [ag_active.agenda_id, ag_pending.agenda_id, ag_past.agenda_id]

            sql_queries = []

            def _count_sql(_conn, _cursor, statement, _parameters, _context, _executemany):
                sql_queries.append(statement)

            event.listen(engine, "before_cursor_execute", _count_sql)
            try:
                r_pub = client.get("/api/public/signage/today")
            finally:
                event.remove(engine, "before_cursor_execute", _count_sql)

            self.assertEqual(r_pub.status_code, 200, r_pub.text)
            self.assertEqual(r_pub.headers.get("cache-control"), "no-store")
            self.assertLessEqual(len(sql_queries), 4, f"Terlalu banyak SQL query: {len(sql_queries)}")

            body = r_pub.json()
            self.assertTrue(body.get("status"))
            self.assertEqual(body.get("today_wib"), today_dt.isoformat())

            items = body.get("items") or []
            codes = [it.get("agenda_kode") for it in items]
            self.assertIn("PUBTV-ACTIVE-01", codes)
            self.assertNotIn("PUBTV-PENDING-02", codes)
            self.assertNotIn("PUBTV-PAST-03", codes)

            active_item = next(it for it in items if it.get("agenda_kode") == "PUBTV-ACTIVE-01")
            for forbidden_key in ("agenda_pic_kontak", "agenda_pic_email", "agenda_pic_nid"):
                self.assertNotIn(forbidden_key, active_item)
            raw_text = str(body)
            self.assertNotIn("hendra.rahasia@pln.co.id", raw_text)
            self.assertNotIn("081299001122", raw_text)
            self.assertNotIn("88990011Z", raw_text)

            # Mode publik wajib memakai endpoint QR publik berbasis token
            self.assertEqual(active_item["presensi"]["qr_image_url"], "/api/presensi/tok-pubtv-signage-01/qr.png")
            self.assertEqual(active_item["presensi"]["presensi_path"], "/presensi/tok-pubtv-signage-01")

            r_qr = client.get(active_item["presensi"]["qr_image_url"])
            self.assertEqual(r_qr.status_code, 200)
            self.assertEqual(r_qr.headers.get("content-type"), "image/png")

            # Mode private tetap memakai endpoint terautentikasi per agenda_id
            r_priv = client.get("/api/reservasi/signage/today", headers=self.admin_hdr)
            self.assertEqual(r_priv.status_code, 200)
            priv_item = next(it for it in r_priv.json()["items"] if it.get("agenda_kode") == "PUBTV-ACTIVE-01")
            self.assertEqual(
                priv_item["presensi"]["qr_image_url"],
                f"/api/reservasi/presensi/{active_item['agenda_id']}/qr.png",
            )
        finally:
            with SessionLocal() as db:
                if created_agenda_ids:
                    db.query(Agenda).filter(Agenda.agenda_id.in_(created_agenda_ids)).delete(synchronize_session=False)
                if created_room_id is not None:
                    db.query(Room).filter(Room.room_id == created_room_id).delete(synchronize_session=False)
                db.commit()

    def test_02_public_signage_rate_limit_120_per_minute(self):
        get_state_backend().delete_prefix("rl:public_signage:")
        with patch("controllers.reservasi.agenda_controller._safe_client_ip", return_value="10.22.33.44"):
            for _ in range(120):
                r_ok = client.get("/api/public/signage/today")
                self.assertEqual(r_ok.status_code, 200)
            r_429 = client.get("/api/public/signage/today")
            self.assertEqual(r_429.status_code, 429)
        get_state_backend().delete_prefix("rl:public_signage:")

    def test_03_public_tv_html_routes_and_subpath_dev_tv(self):
        for route in ("/tv", "/tv-jadwal", "/signage"):
            res = client.get(route)
            self.assertEqual(res.status_code, 200, f"Gagal buka {route}: {res.status_code}")
            self.assertIn("text/html", res.headers.get("content-type", ""))
            self.assertIn("no-cache", res.headers.get("cache-control", ""))
            self.assertNotIn("__ASSET_VERSION__", res.text)
            self.assertIn('<meta name="tdc-base-path" content="">', res.text)
            self.assertIn("window.__BASE_PATH__", res.text)
            self.assertIn("/assets/images/pln_logo.png", res.text)

        # Uji dukungan subpath /dev/tv
        from controllers.reservasi import agenda_controller

        agenda_controller._TV_TEMPLATE_CACHE.clear()
        with patch.dict(os.environ, {"APP_ROOT_PATH": "/dev"}):
            res_sub = client.get("/dev/tv")
            self.assertEqual(res_sub.status_code, 200, res_sub.text)
            self.assertIn('<meta name="tdc-base-path" content="/dev">', res_sub.text)
            self.assertIn('href="/dev/assets/vendor/fonts.css?v=', res_sub.text)
            self.assertIn('src="/dev/assets/js/vue.min.js?v=', res_sub.text)
            self.assertIn("window.__BASE_PATH__", res_sub.text)
        agenda_controller._TV_TEMPLATE_CACHE.clear()

    def test_04_public_ws_connects_without_token_and_receives_agenda_updated(self):
        from services.reservasi.realtime import realtime_manager

        with client.websocket_connect("/ws") as ws:
            hello = ws.receive_json()
            self.assertEqual(hello.get("event"), "connected")
            self.assertEqual((hello.get("data") or {}).get("tier"), "public")

            # Broadcast event publik agenda_updated diterima oleh client TV publik (ter-sanitasi)
            realtime_manager.broadcast_sync("agenda_updated", {"agenda_id": 999, "secret_note": "jangan-bocor"})
            ev = ws.receive_json()
            self.assertEqual(ev.get("event"), "agenda_updated")
            self.assertEqual(ev.get("data"), {"refresh": True})

    def test_05_tv_signage_and_dashboard_html_ui_and_airgap_contracts(self):
        tv_src = _read("views/reservasi/tv_signage.html")
        self.assertIsNone(re.search(r"https?://(cdn|fonts|cdnjs|unpkg)", tv_src))
        self.assertIsNone(re.search(r"(linear|radial|conic)-gradient", tv_src))

        # Default light mode + query param + live sync + 12/halaman
        self.assertIn("qTheme === 'dark' ? 'dark' : 'light'", tv_src)
        self.assertIn("kioskMode", tv_src)
        self.assertIn("tvPerPage: 12", tv_src)
        self.assertIn("/api/public/signage/today", tv_src)
        self.assertIn("agenda_updated", tv_src)
        self.assertIn("reservation_created", tv_src)
        self.assertIn("reservation_approved", tv_src)
        self.assertIn("reservation_rejected", tv_src)
        self.assertIn("rooms_updated", tv_src)
        self.assertIn("30000", tv_src)
        self.assertIn("visibilitychange", tv_src)
        self.assertIn("wakeLock", tv_src)

        # Dashboard control room default light mode + tombol salin & buka link publik TV
        dash_src = _read("views/reservasi/dashboard.html")
        self.assertIn("tvTheme: 'light'", dash_src)
        self.assertIn("copyPublicTvUrl", dash_src)
        self.assertIn("openPublicTvPage", dash_src)
        self.assertIn("Salin Link Publik TV", dash_src)
        self.assertIn("Buka Layar TV Publik", dash_src)

        node = shutil.which("node")
        if node:
            vm_check = (
                "const fs=require('fs'),vm=require('vm');"
                "const h=fs.readFileSync('views/reservasi/tv_signage.html','utf8');"
                "const m=[...h.matchAll(/<script(?![^>]*src=)[^>]*>([\\s\\S]*?)<\\/script>/g)];"
                "if(!m.length) process.exit(1);"
                "m.forEach((x,i)=>new vm.Script(x[1],{filename:'tv_signage_'+i+'.js'}));"
            )
            res = subprocess.run([node, "-e", vm_check], cwd=ROOT, capture_output=True, text=True, timeout=30)
            self.assertEqual(res.returncode, 0, res.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
