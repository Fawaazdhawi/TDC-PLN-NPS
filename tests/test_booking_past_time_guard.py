# ============================================================================
# KATEGORI        : TESTING - BLOKIR RESERVASI WAKTU LAMPAU & UNDUH PANDUAN PDF
# FUNGSI          : Menguji pencegahan booking tanggal/jam yang sudah lewat (WIB)
#                   pada API publik/non-operator/check-availability serta akses
#                   unduhan Panduan_Google_OAuth_TDC_PLN.pdf dan marker UI.
# ============================================================================

import os
import sys
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402

from fastapi.testclient import TestClient  # noqa: E402
from config.database import SessionLocal  # noqa: E402
from config.timeutil import WIB, today_wib  # noqa: E402
from main import app  # noqa: E402
from models.tdc_reservasi import Room  # noqa: E402

client = TestClient(app)


def _login(nid: str, password: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": password})
    assert r.status_code == 200, r.text
    token = r.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _create_room(name: str) -> int:
    db = SessionLocal()
    try:
        rm = Room(room_nama=name, room_kapasitas="20 Orang", room_lokasi="Lantai 1")
        db.add(rm)
        db.commit()
        db.refresh(rm)
        return int(rm.room_id)
    finally:
        db.close()


class TestBookingPastTimeGuardAndOAuthPdf(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin_hdr = _login("8810001A")
        cls.viewer_hdr = _login("9510004D")
        cls.room_id = _create_room("Ruang Guard Waktu Lampau")
        cls.today = today_wib()
        cls.today_str = cls.today.isoformat()
        cls.yesterday_str = (cls.today - timedelta(days=1)).isoformat()
        cls.tomorrow_str = (cls.today + timedelta(days=1)).isoformat()
        cls.fake_now_2000 = datetime(cls.today.year, cls.today.month, cls.today.day, 20, 0, tzinfo=WIB)

    def _payload(self, tgl: str, w_start: str, w_end: str, nama: str = "Rapat Uji Waktu"):
        return {
            "agenda_nama": nama,
            "agenda_tempat": str(self.room_id),
            "tgl_agenda": tgl,
            "tgl_selesai": tgl,
            "waktu": w_start,
            "waktu_selesai": w_end,
            "agenda_pic_nama": "Pemohon Test",
            "agenda_pic_kontak": "081234567890",
            "agenda_pic_email": "pemohon@pln-npservices.com",
        }

    def test_01_public_portal_blocks_past_date_and_past_hour_for_all_roles(self):
        with patch("controllers.reservasi.agenda_controller.now_wib", return_value=self.fake_now_2000):
            # Tanggal kemarin (tamu, viewer, maupun admin lewat portal publik) wajib 400
            for hdr in (None, self.viewer_hdr, self.admin_hdr):
                r_y = client.post(
                    "/api/home/agenda/save",
                    headers=hdr or {},
                    json=self._payload(self.yesterday_str, "09:00", "11:00"),
                )
                self.assertEqual(r_y.status_code, 400, r_y.text)
                self.assertIn("berlalu", r_y.json()["detail"].lower())

            # Hari ini jam 08:00 saat pukul 20:00 WIB -> wajib 400
            r_past_h = client.post(
                "/api/home/agenda/save",
                headers=self.viewer_hdr,
                json=self._payload(self.today_str, "08:00", "10:00"),
            )
            self.assertEqual(r_past_h.status_code, 400, r_past_h.text)
            self.assertIn("sudah lewat", r_past_h.json()["detail"].lower())

            # Hari ini jam tepat 20:00 saat pukul 20:00 WIB -> wajib 400
            r_eq = client.post(
                "/api/home/agenda/save",
                headers=self.viewer_hdr,
                json=self._payload(self.today_str, "20:00", "21:00"),
            )
            self.assertEqual(r_eq.status_code, 400, r_eq.text)

            # Non-operator mencoba bypass via /api/agenda/save -> tetap wajib 400
            r_bypass = client.post(
                "/api/agenda/save",
                headers=self.viewer_hdr,
                json=self._payload(self.today_str, "08:00", "10:00"),
            )
            self.assertEqual(r_bypass.status_code, 400, r_bypass.text)

            # Hari ini jam 21:00–22:00 saat pukul 20:00 WIB -> DIIZINKAN (200)
            r_ok_today = client.post(
                "/api/home/agenda/save",
                headers=self.viewer_hdr,
                json=self._payload(self.today_str, "21:00", "22:00", "Rapat Malam Valid"),
            )
            self.assertEqual(r_ok_today.status_code, 200, r_ok_today.text)
            self.assertTrue(r_ok_today.json()["status"])

            # Besok pagi 08:00–10:00 -> DIIZINKAN (200)
            r_ok_tmr = client.post(
                "/api/home/agenda/save",
                headers=self.viewer_hdr,
                json=self._payload(self.tomorrow_str, "08:00", "10:00", "Rapat Besok Valid"),
            )
            self.assertEqual(r_ok_tmr.status_code, 200, r_ok_tmr.text)
            self.assertTrue(r_ok_tmr.json()["status"])

    def test_02_check_availability_and_update_guard_and_admin_retroactive(self):
        with patch("controllers.reservasi.agenda_controller.now_wib", return_value=self.fake_now_2000):
            # check-availability tanggal kemarin
            r_av_y = client.get(
                "/api/agenda/check-availability",
                params={
                    "room_id": str(self.room_id),
                    "tgl_agenda": self.yesterday_str,
                    "waktu": "09:00",
                    "waktu_selesai": "11:00",
                },
            )
            self.assertEqual(r_av_y.status_code, 200, r_av_y.text)
            self.assertFalse(r_av_y.json()["available"])
            self.assertTrue(r_av_y.json().get("is_past"))

            # check-availability hari ini jam 08:00 pada 20:00 WIB
            r_av_h = client.get(
                "/api/agenda/check-availability",
                params={
                    "room_id": str(self.room_id),
                    "tgl_agenda": self.today_str,
                    "waktu": "08:00",
                    "waktu_selesai": "10:00",
                },
            )
            self.assertEqual(r_av_h.status_code, 200, r_av_h.text)
            self.assertFalse(r_av_h.json()["available"])
            self.assertTrue(r_av_h.json().get("is_past"))

            # Buat agenda pending besok oleh viewer, lalu coba geser ke waktu lewat -> wajib 400
            r_new = client.post(
                "/api/home/agenda/save",
                headers=self.viewer_hdr,
                json=self._payload(self.tomorrow_str, "13:00", "15:00", "Agenda Pending Uji Geser"),
            )
            self.assertEqual(r_new.status_code, 200, r_new.text)
            aid = r_new.json()["data"]["agenda_id"]
            r_upd = client.put(
                f"/api/agenda/update/{aid}",
                headers=self.viewer_hdr,
                json={"tgl_agenda": self.today_str, "tgl_selesai": self.today_str, "waktu": "08:00", "waktu_selesai": "10:00"},
            )
            self.assertEqual(r_upd.status_code, 400, r_upd.text)

            # Admin Control Room lewat /api/agenda/save tetap boleh pencatatan retroaktif
            r_adm = client.post(
                "/api/agenda/save",
                headers=self.admin_hdr,
                json=self._payload(self.today_str, "08:00", "10:00", "Pencatatan Admin Retroaktif"),
            )
            self.assertEqual(r_adm.status_code, 200, r_adm.text)
            self.assertTrue(r_adm.json()["status"])

    def test_03_oauth_guide_pdf_download_and_ui_markers(self):
        r_pdf = client.get("/assets/docs/Panduan_Google_OAuth_TDC_PLN.pdf")
        self.assertEqual(r_pdf.status_code, 200)
        self.assertIn("application/pdf", r_pdf.headers.get("content-type", ""))
        self.assertTrue(r_pdf.content.startswith(b"%PDF-"))
        self.assertGreater(len(r_pdf.content), 1_000_000)

        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "views", "reservasi", "dashboard.html"), encoding="utf-8") as f:
            dash_html = f.read()
        self.assertIn("Panduan_Google_OAuth_TDC_PLN.pdf", dash_html)
        self.assertIn("Unduh Panduan Bergambar (PDF)", dash_html)
        self.assertIn("Panduan 6 Langkah Ambil Client ID", dash_html)

        with open(os.path.join(root, "views", "reservasi", "index.html"), encoding="utf-8") as f:
            idx_html = f.read()
        for marker in ("_hmIsStartInPastWib", "minBookingDate", "isMatrixSlotPast", "hm-slot-cell--past"):
            self.assertIn(marker, idx_html)


if __name__ == "__main__":
    unittest.main()
