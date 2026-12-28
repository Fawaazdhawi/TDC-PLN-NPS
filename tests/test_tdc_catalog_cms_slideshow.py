# ============================================================================
# KATEGORI        : TESTING - KATALOG RUANGAN, SLIDESHOW, CMS & BOOTSTRAP
# FUNGSI          : Menguji kustomisasi gambar/warna katalog ruangan dan sinkronisasi
#                   kalender, CRUD slideshow, sanitasi CMS pages, dan bootstrap sesi tunggal.
# CARI            : [CARI: test katalog ruangan, test slideshow, test CMS pages, bootstrap TDC]
# TITIK UBAH UTAMA: _login, _make_png_bytes, TestCatalogCmsSlideshow
# ============================================================================

"""
Test Suite Kustomisasi Katalog Ruangan, Slideshow, CMS Pages, & Bootstrap Tunggal.
Berjalan terisolasi penuh melalui tests/_isolated_env.py.
"""

import io
import os
import sys
import unittest
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402

from fastapi.testclient import TestClient  # noqa: E402
from main import app  # noqa: E402
from config.database import SessionLocal  # noqa: E402
from models.tdc_reservasi import Agenda, Page, SlideshowMedia  # noqa: E402

client = TestClient(app)


def _login(nid: str, pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _make_png_bytes(color=(0, 90, 156)) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (120, 80), color=color)
    img.save(buf, format="PNG")
    return buf.getvalue()


# Suite pengujian kustomisasi ruang, slideshow, halaman CMS, dan bootstrap tunggal
class TestCatalogCmsSlideshow(unittest.TestCase):
    def test_01_room_custom_catalog_image_color_and_calendar_sync(self):
        admin_hdr = _login("8810001A")
        viewer_hdr = _login("9510004D")

        # Non-admin ditolak upload gambar ruangan
        png = _make_png_bytes((20, 120, 210))
        r_forbid = client.post(
            "/api/room/upload-image",
            headers=viewer_hdr,
            files={"image": ("vip.png", png, "image/png")},
        )
        self.assertEqual(r_forbid.status_code, 403)

        # Admin unggah gambar ruangan kustom
        r_up = client.post(
            "/api/room/upload-image",
            headers=admin_hdr,
            files={"image": ("vip.png", png, "image/png")},
        )
        self.assertEqual(r_up.status_code, 200, r_up.text)
        img_url = r_up.json()["data"]["url"]
        self.assertTrue(img_url.startswith("/images/rooms/"))

        # Gambar dapat diakses via HTTP 200
        r_img = client.get(img_url)
        self.assertEqual(r_img.status_code, 200)

        # Buat ruangan baru di Lantai 4 dengan kategori baru & warna kustom
        r_create = client.post(
            "/api/room/save",
            headers=admin_hdr,
            json={
                "room_nama": "Ruang Rapat Eksekutif 402",
                "room_kapasitas": "30",
                "room_lantai": "4",
                "room_kategori": "Ruang Eksekutif",
                "room_gambar": img_url,
                "room_warna": "#E11D48",
                "room_fasilitas": "Video Conference, Smartboard 4K, Wi-Fi PLN",
            },
        )
        self.assertEqual(r_create.status_code, 200, r_create.text)
        created = r_create.json()["data"]
        rid = created["room_id"]
        self.assertEqual(created["room_lantai"], "4")
        self.assertEqual(created["room_kategori"], "Ruang Eksekutif")
        self.assertEqual(created["room_warna"], "#E11D48")
        self.assertEqual(created["room_gambar"], img_url)

        # Daftar ruangan publik menyertakan kategori baru, lantai 4, dan ruangan baru
        r_list = client.get("/api/home/room")
        self.assertEqual(r_list.status_code, 200)
        body = r_list.json()
        self.assertIn("Ruang Eksekutif", body["categories"])
        self.assertIn("4", body["floors"])
        matched = [x for x in body["data"] if x["room_id"] == rid]
        self.assertEqual(len(matched), 1)
        self.assertEqual(matched[0]["room_gambar"], img_url)

        # Matriks menyertakan metadata lantai/gambar/warna ruangan baru
        r_mat = client.get("/api/agenda/matrix?tgl=2026-11-22")
        self.assertEqual(r_mat.status_code, 200)
        mat_room = [x for x in r_mat.json()["data"] if x["room_id"] == rid][0]
        self.assertEqual(mat_room["room_lantai"], "4")
        self.assertEqual(mat_room["room_warna"], "#E11D48")

        # Agenda Disetujui di ruangan baru memakai warna ruangan kustom pada kalender
        db = SessionLocal()
        try:
            ag = Agenda(
                agenda_kode="REV-CAT-TEST",
                agenda_nama="Rapat Koordinasi Lt. 4",
                agenda_detail="Uji warna kustom",
                agenda_tempat=str(rid),
                tgl_agenda="2026-11-22",
                tgl_selesai="2026-11-22",
                waktu="09:00",
                waktu_selesai="11:00",
                jenis_agenda=1,
                user_id=1,
            )
            db.add(ag)
            db.commit()
            ag_id = ag.agenda_id
        finally:
            db.close()

        r_disp = client.get("/api/display/agenda")
        self.assertEqual(r_disp.status_code, 200)
        ev = [e for e in r_disp.json()["data"] if e["id"] == str(ag_id)][0]
        self.assertEqual(ev["color"], "#E11D48")
        self.assertEqual(ev["room_warna"], "#E11D48")
        self.assertEqual(ev["room_id"], rid)

        # Update warna ruangan dan pastikan kalender ikut berubah
        r_upd = client.put(
            f"/api/room/update/{rid}",
            headers=admin_hdr,
            json={"room_warna": "#0F766E"},
        )
        self.assertEqual(r_upd.status_code, 200)
        r_disp2 = client.get("/api/display/agenda")
        ev2 = [e for e in r_disp2.json()["data"] if e["id"] == str(ag_id)][0]
        self.assertEqual(ev2["color"], "#0F766E")
        self.assertEqual(ev2["room_warna"], "#0F766E")

        # Bersihkan agenda lalu hapus ruangan beserta media orphan
        db = SessionLocal()
        try:
            db.query(Agenda).filter(Agenda.agenda_id == ag_id).delete()
            db.commit()
        finally:
            db.close()

        r_del = client.delete(f"/api/room/delete/{rid}", headers=admin_hdr)
        self.assertEqual(r_del.status_code, 200, r_del.text)
        self.assertEqual(client.get(img_url).status_code, 404)

    def test_02_slideshow_upload_edit_toggle_delete_cleanup(self):
        admin_hdr = _login("8810001A")
        png = _make_png_bytes((255, 204, 0))
        r_up = client.post(
            "/api/slideshow/upload",
            headers=admin_hdr,
            files={"image": ("banner.png", png, "image/png")},
        )
        self.assertEqual(r_up.status_code, 200, r_up.text)
        fn = r_up.json()["data"]["filename"]
        img_url = r_up.json()["data"]["url"]
        self.assertEqual(client.get(img_url).status_code, 200)

        r_save = client.post(
            "/api/slideshow/save",
            headers=admin_hdr,
            json={
                "title_slide": "Slide Uji Baru",
                "deskripsi_slide": "Deskripsi awal",
                "image_slide": f"images/carousels/{fn}",
                "status": 1,
            },
        )
        self.assertEqual(r_save.status_code, 200)
        sid = r_save.json()["data"]["slideshow_id"]

        # Edit slide
        r_edit = client.put(
            f"/api/slideshow/update/{sid}",
            headers=admin_hdr,
            json={"title_slide": "Slide Uji Diedit", "deskripsi_slide": "Sudah diupdate"},
        )
        self.assertEqual(r_edit.status_code, 200)

        # Toggle nonaktif & aktif kembali
        r_tog = client.put(f"/api/slideshow/setaktif/{sid}", headers=admin_hdr)
        self.assertEqual(r_tog.status_code, 200)
        self.assertEqual(r_tog.json()["new_status"], 0)

        # Hapus slide & pastikan media orphan di DB dibersihkan
        r_del = client.delete(f"/api/slideshow/delete/{sid}", headers=admin_hdr)
        self.assertEqual(r_del.status_code, 200)
        db = SessionLocal()
        try:
            left = db.query(SlideshowMedia).filter(SlideshowMedia.filename == fn).count()
            self.assertEqual(left, 0)
        finally:
            db.close()

    def test_03_cms_pages_sanitize_base64_and_crud(self):
        admin_hdr = _login("8810001A")
        db = SessionLocal()
        try:
            db.add(Page(
                page_title="Tentang Kami",
                slug="about",
                page_body='<p>Profil TDC resmi.</p><p><img src="data:image/jpeg;base64,/9j/AAAA"/></p><script>alert(1)</script>',
                active=1,
            ))
            db.commit()
        finally:
            db.close()

        r_pub = client.get("/api/home/pages")
        self.assertEqual(r_pub.status_code, 200)
        about_data = r_pub.json()["data"]["about"]
        self.assertIn("Profil TDC resmi.", about_data["body"])
        self.assertNotIn("data:image/jpeg;base64", about_data["body"])
        self.assertNotIn("<script>", about_data["body"])

        # Buat halaman kustom baru & cek muncul di custom_pages
        r_new = client.post(
            "/api/page/save",
            headers=admin_hdr,
            json={
                "page_title": "Panduan Peserta Diklat",
                "slug": "panduan-diklat",
                "page_body": "<p>Peserta wajib membawa identitas pegawai.</p>",
                "active": 1,
            },
        )
        self.assertEqual(r_new.status_code, 200, r_new.text)
        pid = r_new.json()["data"]["page_id"]

        r_pub2 = client.get("/api/home/pages")
        custom_slugs = [p["slug"] for p in r_pub2.json()["custom_pages"]]
        self.assertIn("panduan-diklat", custom_slugs)

        # Halaman sistem 'about' tidak boleh dihapus
        about_id = about_data["page_id"]
        self.assertEqual(client.delete(f"/api/page/delete/{about_id}", headers=admin_hdr).status_code, 400)

        # Halaman kustom bisa dihapus
        self.assertEqual(client.delete(f"/api/page/delete/{pid}", headers=admin_hdr).status_code, 200)

    def test_04_bootstrap_single_session_returns_all_datasets(self):
        admin_hdr = _login("8810001A")
        r = client.get("/api/bootstrap", headers=admin_hdr)
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()["data"]
        for key in ("master", "pegawai", "sertifikasi", "pelatihan", "riwayat", "dashboard", "jabatan"):
            self.assertIn(key, d)

    def test_05_room_floor_location_sync_capacity_validation_and_full_fasilitas(self):
        admin_hdr = _login("8810001A")

        # Kapasitas tidak valid harus ditolak 400
        for bad_cap in ("0", "-5", "abc"):
            r_bad = client.post(
                "/api/room/save",
                headers=admin_hdr,
                json={"room_nama": "Ruang Uji Cap Invalid", "room_kapasitas": bad_cap},
            )
            self.assertEqual(r_bad.status_code, 400, f"Expected 400 for {bad_cap}: {r_bad.text}")

        full_fac = "AC, Proyektor, Kursi, Meja, Flipchart, Papan Tulis, Pointer, dan Akses WIFI, & Instruktur Simulator"
        r_create = client.post(
            "/api/room/save",
            headers=admin_hdr,
            json={
                "room_nama": "Ruang Uji Sinkron 101",
                "room_kapasitas": "25",
                "room_lantai": "1",
                "room_kategori": "Workshop",
                "room_fasilitas": full_fac,
            },
        )
        self.assertEqual(r_create.status_code, 200, r_create.text)
        created = r_create.json()["data"]
        rid = created["room_id"]
        self.assertEqual(created["room_lokasi"], "Lantai 1 · Gedung TDC")
        self.assertEqual(created["room_fasilitas"], full_fac)

        # Ubah lantai sambil tetap mengirim lokasi default lama -> auto-sync ke Lantai 3
        r_upd1 = client.put(
            f"/api/room/update/{rid}",
            headers=admin_hdr,
            json={
                "room_lantai": "3",
                "room_lokasi": "Lantai 1 · Gedung TDC",
            },
        )
        self.assertEqual(r_upd1.status_code, 200, r_upd1.text)
        self.assertEqual(r_upd1.json()["data"]["room_lantai"], "3")
        self.assertEqual(r_upd1.json()["data"]["room_lokasi"], "Lantai 3 · Gedung TDC")

        # Lokasi kustom tetap dipertahankan meski lantai berubah
        r_upd2 = client.put(
            f"/api/room/update/{rid}",
            headers=admin_hdr,
            json={
                "room_lantai": "4",
                "room_lokasi": "Sayap Timur Gedung Utama",
            },
        )
        self.assertEqual(r_upd2.status_code, 200, r_upd2.text)
        self.assertEqual(r_upd2.json()["data"]["room_lantai"], "4")
        self.assertEqual(r_upd2.json()["data"]["room_lokasi"], "Sayap Timur Gedung Utama")

        # Kapasitas update invalid ditolak 400
        r_upd_bad = client.put(
            f"/api/room/update/{rid}",
            headers=admin_hdr,
            json={"room_kapasitas": "0"},
        )
        self.assertEqual(r_upd_bad.status_code, 400)

        # Bersihkan ruangan uji
        r_del = client.delete(f"/api/room/delete/{rid}", headers=admin_hdr)
        self.assertEqual(r_del.status_code, 200, r_del.text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
