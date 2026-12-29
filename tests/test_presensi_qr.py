# ============================================================================
# KATEGORI        : TESTING - MODUL PRESENSI RUANGAN QR CODE
# FUNGSI          : Menguji 5 jalur ACC token presensi, gate tanggal WIB, validasi
#                   eksternal/honeypot, anti-duplikasi, foto EXIF-strip, ZIP handoff, dan retensi.
# CARI            : [CARI: test presensi QR, gate WIB, foto EXIF-strip, auto-batch ZIP, rotasi token, retensi H+30]
# TITIK UBAH UTAMA: _create_approved_agenda, TestPresensiQR
# ============================================================================

"""
Test Suite Modul Presensi Ruangan via QR Code — Divisi TDC PT PLN Nusantara Power Services.
Mencakup seluruh 13 skenario uji (5 Jalur ACC, Gate Hari-H WIB, Validasi & Eksternal,
Anti-Duplikasi 1/Multi-Hari, Sanitasi Foto EXIF-Strip, Cookie CSRF Publik, CSP Header,
Visibilitas Track, RBAC, Auto-Batching ZIP Handoff, Purge & Audit, Force-Delete 409,
Rotasi Token, Rate Limit, & Retensi Cron H+30).

Berjalan terisolasi penuh melalui `tests._isolated_env`.
"""

import io
import os
import random
import sys
import unittest
import zipfile
from datetime import datetime, timedelta
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from config.database import SessionLocal  # noqa: E402
from config.timeutil import WIB, today_wib  # noqa: E402
from main import app  # noqa: E402
from models import JadwalPelatihanMingguan  # noqa: E402
from models.tdc_reservasi import Agenda, PresensiMedia, PresensiPeserta, Room  # noqa: E402
from services.ai_tools_registry import (  # noqa: E402
    _create_pending_action,
    execute_confirmed_action,
    resolve_copilot_caps,
)
from services.reservasi import bridge_service, presensi_service  # noqa: E402
from services.state_backend import get_state_backend  # noqa: E402

client = TestClient(app)


def _login(nid: str, pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _make_jpeg_with_exif(width: int = 960, height: int = 720, seed: int = 42) -> bytes:
    """Bangun JPEG ber-EXIF (Make, Model, GPSInfo) & tekstur acak agar uji kompresi realistis."""
    rng = random.Random(seed)
    img = Image.new("RGB", (width, height))
    pixels = []
    # Buat pola blok warna semi-kompleks (realistis tanpa terlalu lambat)
    block_colors = [
        (rng.randint(20, 235), rng.randint(20, 235), rng.randint(20, 235))
        for _ in range(64)
    ]
    for y in range(height):
        by = (y // 90) % 8
        for x in range(width):
            bx = (x // 120) % 8
            c = block_colors[by * 8 + bx]
            pixels.append(((c[0] + (x % 17)) % 256, (c[1] + (y % 19)) % 256, c[2]))
    img.putdata(pixels)

    exif = img.getexif()
    exif[271] = "TestCameraCorp"        # Make
    exif[272] = "TDC-Phone-Pro"         # Model
    exif[305] = "GPS-Spyware-Software"  # Software
    exif[34853] = {1: "S", 2: (7.0, 20.0, 15.0), 3: "E", 4: (112.0, 45.0, 10.0)}  # GPSInfo

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=92, exif=exif.tobytes())
    return buf.getvalue()


def _create_room(name: str, kapasitas: str = "30 Orang") -> int:
    db = SessionLocal()
    try:
        rm = Room(room_nama=name, room_kapasitas=kapasitas, room_lantai="2", room_kategori="Kelas")
        db.add(rm)
        db.commit()
        db.refresh(rm)
        return int(rm.room_id)
    finally:
        db.close()


def _create_approved_agenda(
    admin_hdr: dict,
    *,
    room_id: int,
    nama: str,
    tgl_start: str,
    tgl_end: str = "",
    waktu: str = "08:00",
    waktu_selesai: str = "16:00",
    wajib_foto: bool = False,
) -> dict:
    r = client.post(
        "/api/agenda/save",
        headers=admin_hdr,
        json={
            "agenda_nama": nama,
            "agenda_detail": "Uji Presensi QR",
            "agenda_tempat": str(room_id),
            "tgl_agenda": tgl_start,
            "tgl_selesai": tgl_end or tgl_start,
            "waktu": waktu,
            "waktu_selesai": waktu_selesai,
            "agenda_pic_nama": "PIC Presensi",
            "agenda_pic_kontak": "081200001111",
            "agenda_pic_email": "pic.presensi@pln-npservices.com",
            "agenda_pic_nid": "8810001A",
            "jenis_agenda": 1,
            "presensi_wajib_foto": wajib_foto,
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body.get("status") is True, body
    return body["data"]


# Suite pengujian 15 skenario siklus penuh presensi QR ruangan TDC
class TestPresensiQR(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = SessionLocal()
        try:
            if db.bind is not None and getattr(db.bind.dialect, "name", "") == "postgresql":
                db.execute(
                    text(
                        "SELECT setval("
                        "pg_get_serial_sequence('reservasi.room', 'room_id'), "
                        "COALESCE((SELECT MAX(room_id) FROM reservasi.room), 1), true)"
                    )
                )
                db.commit()
        finally:
            db.close()

        cls.admin_hdr = _login("8810001A")
        cls.staff_hdr = _login("9210002B")
        cls.manajemen_hdr = _login("8510003C")
        cls.viewer_hdr = _login("9510004D")
        cls.today = today_wib()
        cls.today_str = cls.today.isoformat()

    def test_01_five_approval_paths_generate_token(self):
        """Seluruh 5 jalur approval wajib menghasilkan token 192-bit unik dan presensi_url valid."""
        r1 = _create_room("Ruang Path 1")
        r2 = _create_room("Ruang Path 2")
        r3 = _create_room("Ruang Path 3")
        r4 = _create_room("Ruang Path 4")
        r5 = _create_room("Ruang Path 5")
        tgl = (self.today + timedelta(days=5)).isoformat()
        tokens = []

        # Jalur #1: Pending -> PUT /api/agenda/setapprove/{id}
        res_p1 = client.post(
            "/api/agenda/save",
            headers=self.viewer_hdr,
            json={
                "agenda_nama": "Jalur 1 SetApprove",
                "agenda_tempat": str(r1),
                "tgl_agenda": tgl,
                "waktu": "08:00",
                "waktu_selesai": "10:00",
                "agenda_pic_email": "p1@pln-npservices.com",
            },
        )
        self.assertEqual(res_p1.status_code, 200, res_p1.text)
        aid1 = res_p1.json()["data"]["agenda_id"]
        self.assertIsNone(res_p1.json()["data"].get("presensi_token"))

        res_acc1 = client.put(
            f"/api/agenda/setapprove/{aid1}",
            headers=self.staff_hdr,
            json={"presensi_wajib_foto": True},
        )
        self.assertEqual(res_acc1.status_code, 200, res_acc1.text)
        tok1 = res_acc1.json().get("presensi_token")
        self.assertTrue(tok1 and len(tok1) >= 28)
        self.assertIn(f"/presensi/{tok1}", res_acc1.json().get("presensi_url", ""))
        self.assertTrue(res_acc1.json().get("presensi_wajib_foto"))
        tokens.append(tok1)

        # Jalur #2: Operator POST /api/agenda/save langsung jenis_agenda=1
        ag2 = _create_approved_agenda(self.admin_hdr, room_id=r2, nama="Jalur 2 Direct Save", tgl_start=tgl)
        tok2 = ag2.get("presensi_token")
        self.assertTrue(tok2 and len(tok2) >= 28)
        self.assertIn(f"/presensi/{tok2}", ag2.get("presensi_url", ""))
        tokens.append(tok2)

        # Jalur #3: Pending -> Operator PUT /api/agenda/update/{id} dengan jenis_agenda=1
        res_p3 = client.post(
            "/api/agenda/save",
            headers=self.viewer_hdr,
            json={
                "agenda_nama": "Jalur 3 Update Approve",
                "agenda_tempat": str(r3),
                "tgl_agenda": tgl,
                "waktu": "10:00",
                "waktu_selesai": "12:00",
                "agenda_pic_email": "p3@pln-npservices.com",
            },
        )
        aid3 = res_p3.json()["data"]["agenda_id"]
        res_u3 = client.put(
            f"/api/agenda/update/{aid3}",
            headers=self.admin_hdr,
            json={"jenis_agenda": 1},
        )
        self.assertEqual(res_u3.status_code, 200, res_u3.text)
        tok3 = res_u3.json().get("presensi_token")
        self.assertTrue(tok3 and len(tok3) >= 28)
        tokens.append(tok3)

        # Jalur #4: bridge_service.sync_jadwal_mingguan_to_agenda()
        db = SessionLocal()
        try:
            j = JadwalPelatihanMingguan(
                judul_pelatihan="Jalur 4 Bridge Diklat",
                tanggal_pelaksanaan=f"{(self.today + timedelta(days=5)).isoformat()} s/d {(self.today + timedelta(days=6)).isoformat()}",
                estimasi_peserta=25,
                pic_tdc="Tim TDC",
                lokasi_metode="Offline",
            )
            db.add(j)
            db.commit()
            db.refresh(j)
            br = bridge_service.sync_jadwal_mingguan_to_agenda(
                db=db,
                id_jadwal=j.id_jadwal,
                room_id=r4,
                waktu="08:00",
                waktu_selesai="16:30",
                current_user={"id_user": 1, "nid": "8810001A", "nama_lengkap": "Admin TDC"},
            )
            tok4 = br.get("presensi_token")
            self.assertTrue(tok4 and len(tok4) >= 28)
            tokens.append(tok4)
        finally:
            db.close()

        # Jalur #5: ai_tools_registry.batch_approve_agendas
        res_p5 = client.post(
            "/api/agenda/save",
            headers=self.viewer_hdr,
            json={
                "agenda_nama": "Jalur 5 Copilot Batch Approve",
                "agenda_tempat": str(r5),
                "tgl_agenda": tgl,
                "waktu": "13:00",
                "waktu_selesai": "15:00",
                "agenda_pic_email": "p5@pln-npservices.com",
            },
        )
        aid5 = res_p5.json()["data"]["agenda_id"]
        db = SessionLocal()
        try:
            admin_user = {"id_user": 1, "nid": "8810001A", "role": "admin", "reservasi_role": "admin", "can_approve_reservasi": 1}
            caps = resolve_copilot_caps(admin_user)
            pending = _create_pending_action(
                caps=caps,
                action_type="batch_approve_agendas",
                title="Approve Batch",
                summary_lines=["Approve 1 agenda"],
                payload={"agenda_ids": [aid5]},
            )
            execute_confirmed_action(
                action_id=pending["action_id"],
                decision="approve",
                db=db,
                caps=caps,
                current_user=admin_user,
                background_tasks=None,
            )
            ag5 = db.query(Agenda).filter(Agenda.agenda_id == aid5).first()
            self.assertIsNotNone(ag5)
            self.assertEqual(ag5.jenis_agenda, 1)
            tok5 = ag5.presensi_token
            self.assertTrue(tok5 and len(tok5) >= 28)
            tokens.append(tok5)
        finally:
            db.close()

        # Semua 5 token unik
        self.assertEqual(len(set(tokens)), 5)

    def test_02_reschedule_preserves_token_and_reject_closes_gate(self):
        """Reschedule & pindah ruang mempertahankan token; Reject menutup gate tanpa menghapus histori."""
        r_old = _create_room("Ruang Lama Resched")
        r_new = _create_room("Ruang Baru Resched")
        ag = _create_approved_agenda(self.admin_hdr, room_id=r_old, nama="Rapat Reschedule", tgl_start=self.today_str)
        aid = ag["agenda_id"]
        orig_token = ag["presensi_token"]

        # Pindah ruangan & ubah jam
        r_upd = client.put(
            f"/api/agenda/update/{aid}",
            headers=self.admin_hdr,
            json={"agenda_tempat": str(r_new), "waktu": "09:00", "waktu_selesai": "17:00"},
        )
        self.assertEqual(r_upd.status_code, 200, r_upd.text)
        self.assertEqual(r_upd.json().get("presensi_token"), orig_token)

        info = client.get(f"/api/presensi/{orig_token}/info")
        self.assertEqual(info.status_code, 200)
        self.assertEqual(info.json()["room_nama"], "Ruang Baru Resched")
        self.assertEqual(info.json()["waktu"], "09:00")

        # Submit 1 kehadiran sebelum reject
        r_sub = client.post(
            f"/api/presensi/{orig_token}/submit",
            data={
                "nama_lengkap": "Peserta Sebelum Reject",
                "is_eksternal": "0",
                "nid": "9900112A",
                "unit_bidang": "Divisi Operasi",
                "email": "sebelum.reject@pln-npservices.com",
                "no_hp": "081234567890",
            },
        )
        self.assertEqual(r_sub.status_code, 201, r_sub.text)

        # Reject agenda -> gate tertutup (403), tapi histori tetap utuh
        r_rej = client.put(f"/api/agenda/setreject/{aid}", headers=self.admin_hdr, json={"reason": "Dibatalkan"})
        self.assertEqual(r_rej.status_code, 200)

        info_after = client.get(f"/api/presensi/{orig_token}/info")
        self.assertEqual(info_after.status_code, 200)
        self.assertEqual(info_after.json()["gate_status"], "inactive")

        r_sub_blocked = client.post(
            f"/api/presensi/{orig_token}/submit",
            data={
                "nama_lengkap": "Peserta Setelah Reject",
                "is_eksternal": "0",
                "nid": "9900113B",
                "unit_bidang": "Divisi Operasi",
                "email": "setelah.reject@pln-npservices.com",
                "no_hp": "081234567891",
            },
        )
        self.assertEqual(r_sub_blocked.status_code, 403)

        rekap = client.get(f"/api/reservasi/presensi/{aid}/rekap", headers=self.admin_hdr)
        self.assertEqual(rekap.status_code, 200)
        rekap_json = rekap.json()
        self.assertEqual(rekap_json["summary"]["total_hadir"], 1)
        self.assertIn("room_lantai", rekap_json["agenda"])
        self.assertIn("room_lokasi", rekap_json["agenda"])

    def test_03_wib_date_gate_enforcement(self):
        """Gate Hari-H WIB: tolak besok (upcoming), tolak kemarin (closed), izinkan Hari-H 1 hari & multi-hari."""
        rm = _create_room("Ruang Gate WIB")
        tomorrow_str = (self.today + timedelta(days=1)).isoformat()
        yesterday_str = (self.today - timedelta(days=1)).isoformat()

        ag_up = _create_approved_agenda(self.admin_hdr, room_id=rm, nama="Agenda Besok", tgl_start=tomorrow_str)
        ag_cl = _create_approved_agenda(self.admin_hdr, room_id=rm, nama="Agenda Kemarin", tgl_start=yesterday_str)
        rm2 = _create_room("Ruang Gate Multi")
        ag_multi = _create_approved_agenda(
            self.admin_hdr,
            room_id=rm2,
            nama="Agenda Multi Hari",
            tgl_start=yesterday_str,
            tgl_end=tomorrow_str,
        )

        # Upcoming -> 403
        self.assertEqual(client.get(f"/api/presensi/{ag_up['presensi_token']}/info").json()["gate_status"], "upcoming")
        r1 = client.post(
            f"/api/presensi/{ag_up['presensi_token']}/submit",
            data={"nama_lengkap": "Test Up", "nid": "8811223A", "unit_bidang": "TDC", "email": "up@pln.co.id", "no_hp": "081234567890"},
        )
        self.assertEqual(r1.status_code, 403)

        # Closed -> 403
        self.assertEqual(client.get(f"/api/presensi/{ag_cl['presensi_token']}/info").json()["gate_status"], "closed")
        r2 = client.post(
            f"/api/presensi/{ag_cl['presensi_token']}/submit",
            data={"nama_lengkap": "Test Cl", "nid": "8811224A", "unit_bidang": "TDC", "email": "cl@pln.co.id", "no_hp": "081234567890"},
        )
        self.assertEqual(r2.status_code, 403)

        # Multi-hari aktif hari ini -> 201
        self.assertEqual(client.get(f"/api/presensi/{ag_multi['presensi_token']}/info").json()["gate_status"], "open")
        r3 = client.post(
            f"/api/presensi/{ag_multi['presensi_token']}/submit",
            data={"nama_lengkap": "Test Multi", "nid": "8811225A", "unit_bidang": "TDC", "email": "multi@pln.co.id", "no_hp": "081234567890"},
        )
        self.assertEqual(r3.status_code, 201, r3.text)

    def test_04_validation_external_checkbox_and_honeypot(self):
        """Validasi 5 field, tolak NID PLN invalid, terima eksternal kosong -> EKSTERNAL/NULL, tolak honeypot."""
        rm = _create_room("Ruang Validasi")
        ag = _create_approved_agenda(self.admin_hdr, room_id=rm, nama="Agenda Validasi", tgl_start=self.today_str)
        tok = ag["presensi_token"]

        # Field kosong -> 400
        r_empty = client.post(f"/api/presensi/{tok}/submit", data={"nama_lengkap": ""})
        self.assertEqual(r_empty.status_code, 400)

        # NID PLN "-" atau terlalu pendek "12" -> 400
        for bad_nid in ("-", "12", "0000", "EKSTERNAL"):
            r_bad = client.post(
                f"/api/presensi/{tok}/submit",
                data={
                    "nama_lengkap": "Pegawai Test",
                    "is_eksternal": "0",
                    "nid": bad_nid,
                    "unit_bidang": "TDC",
                    "email": "badnid@pln.co.id",
                    "no_hp": "081234567890",
                },
            )
            self.assertEqual(r_bad.status_code, 400, f"Should reject NID={bad_nid}")

        # Honeypot terisi -> 400
        r_hp = client.post(
            f"/api/presensi/{tok}/submit",
            data={
                "nama_lengkap": "Bot Spam",
                "is_eksternal": "0",
                "nid": "9988776A",
                "unit_bidang": "Bot",
                "email": "bot@spam.example",
                "no_hp": "081234567890",
                "website": "https://spam.example",
            },
        )
        self.assertEqual(r_hp.status_code, 400)

        # Peserta eksternal tanpa NID -> diterima sebagai EKSTERNAL dengan nid_norm=None
        r_eks = client.post(
            f"/api/presensi/{tok}/submit",
            data={
                "nama_lengkap": "Tamu Vendor Eksternal",
                "is_eksternal": "1",
                "nid": "",
                "unit_bidang": "PT Mitra Vendor",
                "email": "tamu@vendor.co.id",
                "no_hp": "+6281234567890",
            },
        )
        self.assertEqual(r_eks.status_code, 201, r_eks.text)
        pid = r_eks.json()["data"]["presensi_id"]
        self.assertEqual(r_eks.json()["data"]["nid"], "EKSTERNAL")
        self.assertTrue(r_eks.json()["data"]["is_eksternal"])

        db = SessionLocal()
        try:
            row = db.query(PresensiPeserta).filter(PresensiPeserta.presensi_id == pid).first()
            self.assertEqual(row.nid, "EKSTERNAL")
            self.assertIsNone(row.nid_norm)
            self.assertEqual(row.is_eksternal, 1)
        finally:
            db.close()

    def test_05_deduplication_single_and_multi_day(self):
        """Anti-duplikasi email & NID harian, izinkan 2 eksternal tanpa NID, izinkan absen hari ke-2."""
        rm = _create_room("Ruang Dedup")
        day2 = self.today + timedelta(days=1)
        ag = _create_approved_agenda(
            self.admin_hdr,
            room_id=rm,
            nama="Diklat 2 Hari",
            tgl_start=self.today_str,
            tgl_end=day2.isoformat(),
        )
        tok = ag["presensi_token"]

        # Peserta PLN #1 hari ke-1 -> 201
        r1 = client.post(
            f"/api/presensi/{tok}/submit",
            data={
                "nama_lengkap": "Andi PLN",
                "is_eksternal": "0",
                "nid": "7700112A",
                "unit_bidang": "Unit Pembangkit",
                "email": "andi.pln@pln-npservices.com",
                "no_hp": "081211112222",
            },
        )
        self.assertEqual(r1.status_code, 201, r1.text)

        # Duplikat email sama hari sama -> 409
        r_dup_email = client.post(
            f"/api/presensi/{tok}/submit",
            data={
                "nama_lengkap": "Andi Lain",
                "is_eksternal": "0",
                "nid": "7700999Z",
                "unit_bidang": "Unit Pembangkit",
                "email": "ANDI.PLN@pln-npservices.com",
                "no_hp": "081211112223",
            },
        )
        self.assertEqual(r_dup_email.status_code, 409)

        # Duplikat NID PLN sama dengan email berbeda hari sama -> 409
        r_dup_nid = client.post(
            f"/api/presensi/{tok}/submit",
            data={
                "nama_lengkap": "Andi Email Beda",
                "is_eksternal": "0",
                "nid": "7700112a",
                "unit_bidang": "Unit Pembangkit",
                "email": "andi.alt@pln-npservices.com",
                "no_hp": "081211112224",
            },
        )
        self.assertEqual(r_dup_nid.status_code, 409)

        # Dua peserta eksternal tanpa NID berbeda email pada hari sama -> keduanya 201!
        for idx in (1, 2):
            re = client.post(
                f"/api/presensi/{tok}/submit",
                data={
                    "nama_lengkap": f"Eksternal {idx}",
                    "is_eksternal": "1",
                    "nid": "",
                    "unit_bidang": "PT Tamu",
                    "email": f"eksternal.{idx}@mitra.id",
                    "no_hp": f"08130000000{idx}",
                },
            )
            self.assertEqual(re.status_code, 201, re.text)

        # Hari ke-2: peserta PLN #1 boleh absen kembali -> 201!
        with patch("services.reservasi.presensi_service.today_wib", return_value=day2):
            r_day2 = client.post(
                f"/api/presensi/{tok}/submit",
                data={
                    "nama_lengkap": "Andi PLN",
                    "is_eksternal": "0",
                    "nid": "7700112A",
                    "unit_bidang": "Unit Pembangkit",
                    "email": "andi.pln@pln-npservices.com",
                    "no_hp": "081211112222",
                },
            )
            self.assertEqual(r_day2.status_code, 201, r_day2.text)
            self.assertEqual(r_day2.json()["data"]["tgl_presensi"], day2.isoformat())

    def test_06_photo_sanitization_exif_strip_and_limits(self):
        """Kompresi foto Pillow <= 60 KB, EXIF/GPS bersih total, tolak non-gambar 415, >2MB 413, & wajib foto."""
        rm = _create_room("Ruang Foto")
        ag = _create_approved_agenda(self.admin_hdr, room_id=rm, nama="Agenda Uji Foto", tgl_start=self.today_str)
        aid = ag["agenda_id"]
        tok = ag["presensi_token"]

        # 1. Upload JPEG ber-EXIF -> sukses, ukuran <= 60 KB, EXIF hilang total
        jpeg_exif = _make_jpeg_with_exif(960, 720, seed=101)
        with Image.open(io.BytesIO(jpeg_exif)) as orig_im:
            self.assertTrue(len(orig_im.getexif()) > 0, "Input JPEG harus punya EXIF untuk uji strip")

        r_ok = client.post(
            f"/api/presensi/{tok}/submit",
            data={
                "nama_lengkap": "Peserta Dengan Foto",
                "is_eksternal": "0",
                "nid": "8800331A",
                "unit_bidang": "TDC",
                "email": "foto.ok@pln-npservices.com",
                "no_hp": "081299887766",
            },
            files={"foto": ("kamera_hp.jpg", jpeg_exif, "image/jpeg")},
        )
        self.assertEqual(r_ok.status_code, 201, r_ok.text)
        pdata = r_ok.json()["data"]
        self.assertTrue(pdata["has_foto"])
        self.assertLessEqual(pdata["foto_size_bytes"], 60 * 1024)

        # Ambil biner via endpoint preview dan pastikan EXIF/GPS 0
        r_photo = client.get(f"/api/reservasi/presensi/foto/{pdata['presensi_id']}", headers=self.admin_hdr)
        self.assertEqual(r_photo.status_code, 200)
        self.assertLessEqual(len(r_photo.content), 60 * 1024)
        with Image.open(io.BytesIO(r_photo.content)) as out_im:
            self.assertEqual(len(out_im.getexif()), 0)
            self.assertNotIn("exif", out_im.info)

        db = SessionLocal()
        try:
            m = db.query(PresensiMedia).filter(PresensiMedia.presensi_id == pdata["presensi_id"]).first()
            self.assertIsNotNone(m)
            self.assertEqual(m.storage_backend, "database_bytea")
        finally:
            db.close()

        # 2. Tolak file teks ber-ekstensi .jpg -> 415
        r_fake = client.post(
            f"/api/presensi/{tok}/submit",
            data={
                "nama_lengkap": "Fake Image",
                "is_eksternal": "0",
                "nid": "8800332A",
                "unit_bidang": "TDC",
                "email": "fake@pln-npservices.com",
                "no_hp": "081299887767",
            },
            files={"foto": ("malware.jpg", b"<html>not an image</html>", "image/jpeg")},
        )
        self.assertEqual(r_fake.status_code, 415)

        # 3. Tolak payload > 2 MB -> 413
        big_bytes = b"\xff\xd8\xff" + (b"\x00" * (2 * 1024 * 1024 + 512))
        r_big = client.post(
            f"/api/presensi/{tok}/submit",
            data={
                "nama_lengkap": "Big Image",
                "is_eksternal": "0",
                "nid": "8800333A",
                "unit_bidang": "TDC",
                "email": "big@pln-npservices.com",
                "no_hp": "081299887768",
            },
            files={"foto": ("big.jpg", big_bytes, "image/jpeg")},
        )
        self.assertEqual(r_big.status_code, 413)

        # 4. Aktifkan presensi_wajib_foto=True -> tolak submit tanpa foto (400)
        r_set = client.patch(
            f"/api/reservasi/presensi/{aid}/settings",
            headers=self.admin_hdr,
            json={"presensi_wajib_foto": True},
        )
        self.assertEqual(r_set.status_code, 200)
        self.assertTrue(r_set.json()["presensi_wajib_foto"])

        r_nofoto = client.post(
            f"/api/presensi/{tok}/submit",
            data={
                "nama_lengkap": "Tanpa Foto",
                "is_eksternal": "0",
                "nid": "8800334A",
                "unit_bidang": "TDC",
                "email": "nofoto@pln-npservices.com",
                "no_hp": "081299887769",
            },
        )
        self.assertIn(r_nofoto.status_code, (400, 422))

    def test_07_public_submit_with_logged_in_httponly_cookie_no_csrf_403(self):
        """Browser dengan cookie HttpOnly login (tanpa header X-CSRF-Token) tetap sukses submit presensi publik."""
        rm = _create_room("Ruang Cookie CSRF")
        ag = _create_approved_agenda(self.admin_hdr, room_id=rm, nama="Agenda Cookie Test", tgl_start=self.today_str)
        tok = ag["presensi_token"]

        cookie_client = TestClient(app)
        r_login = cookie_client.post(
            "/api/auth/login",
            json={"username_nid": "8810001A", "password": "pln12345", "set_cookie": True},
        )
        self.assertEqual(r_login.status_code, 200)
        self.assertIn("access_token", cookie_client.cookies)

        # Submit ke endpoint publik TANPA header X-CSRF-Token -> wajib 201 (bukan 403!)
        r_sub = cookie_client.post(
            f"/api/presensi/{tok}/submit",
            data={
                "nama_lengkap": "Admin Mengisi Form Publik",
                "is_eksternal": "0",
                "nid": "8810001A",
                "unit_bidang": "Divisi TDC",
                "email": "admin.public.submit@pln-npservices.com",
                "no_hp": "081255556666",
            },
        )
        self.assertEqual(r_sub.status_code, 201, r_sub.text)

    def test_08_security_headers_and_csp_presensi_page(self):
        """GET /presensi/{token} wajib punya Cache-Control no-store dan CSP ketat tanpa 'unsafe-eval'."""
        rm = _create_room("Ruang CSP")
        ag = _create_approved_agenda(self.admin_hdr, room_id=rm, nama="Agenda CSP Check", tgl_start=self.today_str)
        tok = ag["presensi_token"]

        r = client.get(f"/presensi/{tok}")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Agenda CSP Check", r.text)
        cc = r.headers.get("cache-control", "").lower()
        self.assertIn("no-store", cc)
        csp = r.headers.get("content-security-policy", "")
        self.assertNotIn("unsafe-eval", csp)
        self.assertIn("blob:", csp)
        self.assertIn("data:", csp)
        self.assertIn("connect-src 'self'", csp)

        # Token tidak valid -> 404 HTML ramah + header aman
        r_404 = client.get("/presensi/token_tidak_terdaftar_xyz")
        self.assertEqual(r_404.status_code, 404)
        self.assertNotIn("unsafe-eval", r_404.headers.get("content-security-policy", ""))

    def test_09_track_visibility_exact_code_vs_keyword(self):
        """Di /api/agenda/track (F-05/F-19): anonim tidak boleh menerima presensi_token & hanya boleh cari kode persis; pemilik/operator terautentikasi menerima presensi_url."""
        rm = _create_room("Ruang Track Vis")
        ag = _create_approved_agenda(
            self.admin_hdr,
            room_id=rm,
            nama="Workshop Rahasia Kriptografi Unik99",
            tgl_start=self.today_str,
        )
        kode = ag["agenda_kode"]
        tok = ag["presensi_token"]

        # Anonim via kata kunci nama rapat (wildcard) -> dinonaktifkan (F-19), tidak mengembalikan data
        r_kw = client.get("/api/agenda/track", params={"query": "Kriptografi Unik99"})
        self.assertEqual(r_kw.status_code, 200)
        self.assertEqual(r_kw.json()["data"], [])

        # Anonim via kode reservasi persis (case-insensitive) -> agenda tampil, namun token tetap terkunci (F-05)
        r_exact = client.get("/api/agenda/track", params={"query": kode.lower()})
        self.assertEqual(r_exact.status_code, 200)
        item_ex = r_exact.json()["data"][0]
        self.assertIsNone(item_ex["presensi_token"])
        self.assertIsNone(item_ex["presensi_url"])
        self.assertTrue(item_ex["presensi_locked_hint"])

        # Login pemilik/admin via keyword -> token & url tampil
        r_auth = client.get("/api/agenda/track", params={"query": "Kriptografi Unik99"}, headers=self.admin_hdr)
        self.assertEqual(r_auth.status_code, 200)
        item_auth = r_auth.json()["data"][0]
        self.assertEqual(item_auth["presensi_token"], tok)
        self.assertIn(f"/presensi/{tok}", item_auth["presensi_url"])
        self.assertFalse(item_auth["presensi_locked_hint"])

    def test_10_rbac_rekap_photo_preview_and_exports(self):
        """Matriks RBAC: Anon/Viewer ditolak, Manajemen read-only, Staff operator, Admin penuh."""
        rm = _create_room("Ruang RBAC Presensi")
        ag = _create_approved_agenda(self.admin_hdr, room_id=rm, nama="Agenda RBAC", tgl_start=self.today_str)
        aid = ag["agenda_id"]
        tok = ag["presensi_token"]

        jpeg = _make_jpeg_with_exif(400, 300, seed=7)
        r_sub = client.post(
            f"/api/presensi/{tok}/submit",
            data={"nama_lengkap": "RBAC User", "nid": "8877661A", "unit_bidang": "TDC", "email": "rbac@pln.co.id", "no_hp": "081277778888"},
            files={"foto": ("p.jpg", jpeg, "image/jpeg")},
        )
        self.assertEqual(r_sub.status_code, 201)
        pid = r_sub.json()["data"]["presensi_id"]

        # Anon -> 401
        self.assertEqual(client.get(f"/api/reservasi/presensi/{aid}/rekap").status_code, 401)
        self.assertEqual(client.get(f"/api/reservasi/presensi/foto/{pid}").status_code, 401)

        # Viewer -> 403 di seluruh endpoint rekap/export/operator
        for path in (
            f"/api/reservasi/presensi/{aid}/rekap",
            f"/api/reservasi/presensi/foto/{pid}",
            f"/api/reservasi/presensi/{aid}/export-excel",
            f"/api/reservasi/presensi/{aid}/handoff-zip",
        ):
            self.assertEqual(client.get(path, headers=self.viewer_hdr).status_code, 403, path)
        self.assertEqual(client.post(f"/api/reservasi/presensi/{aid}/purge-photos", headers=self.viewer_hdr).status_code, 403)
        self.assertEqual(client.post(f"/api/reservasi/presensi/{aid}/regenerate-token", headers=self.viewer_hdr).status_code, 403)

        # Manajemen -> boleh baca rekap/foto/excel/csv/zip, ditolak saat mutasi operator/admin
        self.assertEqual(client.get(f"/api/reservasi/presensi/{aid}/rekap", headers=self.manajemen_hdr).status_code, 200)
        self.assertEqual(client.get(f"/api/reservasi/presensi/foto/{pid}", headers=self.manajemen_hdr).status_code, 200)
        self.assertEqual(client.get(f"/api/reservasi/presensi/{aid}/export-excel", headers=self.manajemen_hdr).status_code, 200)
        self.assertEqual(client.get(f"/api/reservasi/presensi/{aid}/export-csv", headers=self.manajemen_hdr).status_code, 200)
        self.assertEqual(client.get(f"/api/reservasi/presensi/{aid}/handoff-zip", headers=self.manajemen_hdr).status_code, 200)
        self.assertEqual(client.patch(f"/api/reservasi/presensi/{aid}/settings", headers=self.manajemen_hdr, json={"presensi_wajib_foto": True}).status_code, 403)
        self.assertEqual(client.post(f"/api/reservasi/presensi/{aid}/purge-photos", headers=self.manajemen_hdr).status_code, 403)
        self.assertEqual(client.post(f"/api/reservasi/presensi/{aid}/regenerate-token", headers=self.manajemen_hdr).status_code, 403)

        # Staff -> boleh settings & bulk ditolak (admin only)
        self.assertEqual(client.patch(f"/api/reservasi/presensi/{aid}/settings", headers=self.staff_hdr, json={"presensi_wajib_foto": False}).status_code, 200)
        self.assertEqual(client.post("/api/reservasi/presensi/purge-photos-bulk", headers=self.staff_hdr, json={"older_than_days": 30}).status_code, 403)

        # Admin -> boleh purge-photos-bulk
        self.assertEqual(client.post("/api/reservasi/presensi/purge-photos-bulk", headers=self.admin_hdr, json={"older_than_days": 30}).status_code, 200)

    def test_11_handoff_zip_autobatching_and_purge_preserves_text(self):
        """Verifikasi ZIP handoff valid, split multi-part deterministik, & purge foto tanpa hapus teks hadir + audit."""
        rm = _create_room("Ruang ZIP Handoff")
        ag = _create_approved_agenda(self.admin_hdr, room_id=rm, nama="Agenda ZIP Handoff", tgl_start=self.today_str)
        aid = ag["agenda_id"]
        tok = ag["presensi_token"]

        pids = []
        for idx in range(1, 4):
            jpg = _make_jpeg_with_exif(800, 600, seed=500 + idx)
            r_sub = client.post(
                f"/api/presensi/{tok}/submit",
                data={
                    "nama_lengkap": f"Peserta ZIP {idx}",
                    "is_eksternal": "0",
                    "nid": f"886600{idx}A",
                    "unit_bidang": "Divisi TDC",
                    "email": f"zip{idx}@pln-npservices.com",
                    "no_hp": f"08120000100{idx}",
                },
                files={"foto": (f"f{idx}.jpg", jpg, "image/jpeg")},
            )
            self.assertEqual(r_sub.status_code, 201, r_sub.text)
            pids.append(r_sub.json()["data"]["presensi_id"])

        # Normal 1 part (<= 3.5 MB)
        r_info = client.get(f"/api/reservasi/presensi/{aid}/handoff-info", headers=self.admin_hdr)
        self.assertEqual(r_info.status_code, 200)
        self.assertEqual(r_info.json()["total_parts"], 1)
        self.assertEqual(r_info.json()["active_photos"], 3)

        r_zip = client.get(f"/api/reservasi/presensi/{aid}/handoff-zip?part=1", headers=self.admin_hdr)
        self.assertEqual(r_zip.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(r_zip.content), "r") as zf:
            names = zf.namelist()
            self.assertTrue(any(n.endswith(".xlsx") for n in names))
            self.assertTrue(any(n.endswith(".csv") for n in names))
            self.assertIn("README_HANDOFF.txt", names)
            readme_txt = zf.read("README_HANDOFF.txt").decode("utf-8")
            self.assertIn("foto kehadiran/", readme_txt)
            foto_entries = [n for n in names if n.startswith("foto kehadiran/")]
            self.assertEqual(len(foto_entries), 3)
            self.assertIn("foto kehadiran/Peserta ZIP 1.jpg", foto_entries)
            self.assertIn("foto kehadiran/Peserta ZIP 2.jpg", foto_entries)
            self.assertIn("foto kehadiran/Peserta ZIP 3.jpg", foto_entries)
            # Pastikan foto pakai ZIP_STORED, format JPEG valid (\xff\xd8\xff), dan dokumen pakai ZIP_DEFLATED
            for fn in foto_entries:
                self.assertTrue(fn.endswith(".jpg"))
                self.assertEqual(zf.getinfo(fn).compress_type, zipfile.ZIP_STORED)
                raw_jpg = zf.read(fn)
                self.assertTrue(raw_jpg.startswith(b"\xff\xd8\xff"), f"{fn} wajib JPEG valid")
                with Image.open(io.BytesIO(raw_jpg)) as jim:
                    self.assertEqual(jim.format, "JPEG")
            self.assertEqual(zf.getinfo("README_HANDOFF.txt").compress_type, zipfile.ZIP_DEFLATED)

        # Uji split multi-part dengan monkeypatch HANDOFF_ZIP_MAX_BYTES kecil
        total_photo_bytes = r_info.json()["total_photo_bytes"]
        small_limit = max(8192, (total_photo_bytes // 2) + 2048)
        with patch.object(presensi_service, "HANDOFF_ZIP_MAX_BYTES", small_limit):
            r_info_split = client.get(f"/api/reservasi/presensi/{aid}/handoff-info", headers=self.admin_hdr)
            split_data = r_info_split.json()
            self.assertGreaterEqual(split_data["total_parts"], 2)

            collected_photos = []
            for p_num in range(1, split_data["total_parts"] + 1):
                rz = client.get(f"/api/reservasi/presensi/{aid}/handoff-zip?part={p_num}", headers=self.admin_hdr)
                self.assertEqual(rz.status_code, 200)
                with zipfile.ZipFile(io.BytesIO(rz.content), "r") as zf:
                    collected_photos.extend([n for n in zf.namelist() if n.startswith("foto kehadiran/")])
            self.assertEqual(len(collected_photos), 3)

        # Purge foto -> biner foto terhapus (404), tapi seluruh 3 baris teks hadir 100% utuh + audit tercatat
        r_purge = client.post(f"/api/reservasi/presensi/{aid}/purge-photos", headers=self.staff_hdr)
        self.assertEqual(r_purge.status_code, 200, r_purge.text)
        self.assertEqual(r_purge.json()["purged_count"], 3)
        self.assertGreater(r_purge.json()["freed_bytes"], 0)

        for pid in pids:
            self.assertEqual(client.get(f"/api/reservasi/presensi/foto/{pid}", headers=self.admin_hdr).status_code, 404)

        rekap_after = client.get(f"/api/reservasi/presensi/{aid}/rekap", headers=self.admin_hdr).json()
        self.assertEqual(rekap_after["summary"]["total_hadir"], 3)
        self.assertEqual(rekap_after["summary"]["foto_aktif_count"], 0)
        self.assertEqual(rekap_after["summary"]["foto_purged_count"], 3)
        self.assertEqual(len(rekap_after["records"]), 3)

        # Verifikasi audit PURGE_FOTO_PRESENSI muncul di filter modul=reservasi
        r_aud = client.get("/api/audit-log", params={"modul": "reservasi", "aksi": "PURGE_FOTO_PRESENSI"}, headers=self.admin_hdr)
        self.assertEqual(r_aud.status_code, 200)
        self.assertGreaterEqual(r_aud.json()["total"], 1)

    def test_12_delete_agenda_409_guard_and_force_cascade(self):
        """DELETE agenda ber-presensi ditolak 409; ?force=1 oleh Operator cascade-delete bersih."""
        rm = _create_room("Ruang Force Delete")
        ag = _create_approved_agenda(self.admin_hdr, room_id=rm, nama="Agenda Force Delete", tgl_start=self.today_str)
        aid = ag["agenda_id"]
        tok = ag["presensi_token"]

        jpg = _make_jpeg_with_exif(320, 240, seed=99)
        r_sub = client.post(
            f"/api/presensi/{tok}/submit",
            data={"nama_lengkap": "Korban Cascade", "nid": "8844112A", "unit_bidang": "TDC", "email": "cas@pln.co.id", "no_hp": "081244445555"},
            files={"foto": ("c.jpg", jpg, "image/jpeg")},
        )
        self.assertEqual(r_sub.status_code, 201)

        # Tanpa force -> 409 Conflict
        r_del_block = client.delete(f"/api/agenda/delete/{aid}", headers=self.admin_hdr)
        self.assertEqual(r_del_block.status_code, 409)

        # Dengan force=1 oleh Operator -> 200 & bersih total di DB
        r_del_force = client.delete(f"/api/agenda/delete/{aid}?force=1", headers=self.admin_hdr)
        self.assertEqual(r_del_force.status_code, 200, r_del_force.text)

        db = SessionLocal()
        try:
            self.assertIsNone(db.query(Agenda).filter(Agenda.agenda_id == aid).first())
            self.assertEqual(db.query(PresensiPeserta).filter(PresensiPeserta.agenda_id == aid).count(), 0)
            self.assertEqual(db.query(PresensiMedia).filter(PresensiMedia.agenda_id == aid).count(), 0)
        finally:
            db.close()

    def test_13_token_rotation_rate_limit_and_cron_retention(self):
        """Rotasi token menonaktifkan link lama, rate limit 2 lapis menolak spam 429, & retensi H+30 purge foto lama."""
        rm = _create_room("Ruang Rotasi RL Cron")
        ag = _create_approved_agenda(self.admin_hdr, room_id=rm, nama="Agenda Rotasi", tgl_start=self.today_str)
        aid = ag["agenda_id"]
        old_tok = ag["presensi_token"]

        # Submit 1 peserta + foto sebelum rotasi
        jpg = _make_jpeg_with_exif(320, 240, seed=123)
        r_sub = client.post(
            f"/api/presensi/{old_tok}/submit",
            data={"nama_lengkap": "Peserta Pra Rotasi", "nid": "8833221A", "unit_bidang": "TDC", "email": "rotasi@pln.co.id", "no_hp": "081233334444"},
            files={"foto": ("r.jpg", jpg, "image/jpeg")},
        )
        self.assertEqual(r_sub.status_code, 201)

        # Rotasi token
        r_rot = client.post(f"/api/reservasi/presensi/{aid}/regenerate-token", headers=self.staff_hdr)
        self.assertEqual(r_rot.status_code, 200, r_rot.text)
        new_tok = r_rot.json()["presensi_token"]
        self.assertNotEqual(new_tok, old_tok)

        # Token lama 404, token baru 200, data hadir lama tetap utuh
        self.assertEqual(client.get(f"/api/presensi/{old_tok}/info").status_code, 404)
        self.assertEqual(client.get(f"/presensi/{old_tok}").status_code, 404)
        self.assertEqual(client.get(f"/api/presensi/{new_tok}/info").status_code, 200)
        self.assertEqual(client.get(f"/api/presensi/{new_tok}/qr.png").status_code, 200)
        rekap = client.get(f"/api/reservasi/presensi/{aid}/rekap", headers=self.admin_hdr).json()
        self.assertEqual(rekap["summary"]["total_hadir"], 1)

        # Rate limit 2 lapis via HTTP (TRUST_PROXY_HEADERS=1 + FORWARDED_ALLOW_IPS=* untuk proxy testclient)
        sb = get_state_backend()
        sb.delete_prefix("rl:presensi_")
        with patch.dict(os.environ, {"TRUST_PROXY_HEADERS": "1", "FORWARDED_ALLOW_IPS": "*"}):
            rl_headers = {"X-Forwarded-For": "203.0.113.55"}
            statuses = []
            for _ in range(6):
                # Email duplikat/percobaan berulang 6x dalam 60 detik -> ke-6 wajib 429!
                rr = client.post(
                    f"/api/presensi/{new_tok}/submit",
                    headers=rl_headers,
                    data={
                        "nama_lengkap": "Spam Email",
                        "is_eksternal": "0",
                        "nid": "8833229A",
                        "unit_bidang": "TDC",
                        "email": "rotasi@pln.co.id",
                        "no_hp": "081233334444",
                    },
                )
                statuses.append(rr.status_code)
            self.assertEqual(statuses[:5], [409, 409, 409, 409, 409])
            self.assertEqual(statuses[5], 429)
        sb.delete_prefix("rl:presensi_")

        # Retensi Cron H+30: buat agenda selesai 45 hari lalu beserta foto -> ter-purge, teks utuh, foto agenda hari ini aman
        past_date = (self.today - timedelta(days=45)).isoformat()
        rm_old = _create_room("Ruang Arsip Lama")
        ag_old = _create_approved_agenda(self.admin_hdr, room_id=rm_old, nama="Agenda 45 Hari Lalu", tgl_start=past_date)
        old_aid = ag_old["agenda_id"]
        db = SessionLocal()
        try:
            rec_old = PresensiPeserta(
                agenda_id=old_aid,
                tgl_presensi=past_date,
                nama_lengkap="Peserta Arsip Lama",
                nid="7711223A",
                nid_norm="7711223A",
                is_eksternal=0,
                unit_bidang="TDC",
                email="arsip@pln.co.id",
                email_norm="arsip@pln.co.id",
                no_hp="081200009999",
                has_foto=1,
                foto_mime="image/webp",
                foto_size_bytes=len(jpg),
            )
            db.add(rec_old)
            db.flush()
            presensi_service.save_presensi_photo(db, old_aid, rec_old.presensi_id, jpg, "image/webp", "webp")
            db.commit()
            old_pid = rec_old.presensi_id
        finally:
            db.close()

        ret_res = presensi_service.run_presensi_photo_retention_purge(retention_days=30)
        self.assertGreaterEqual(ret_res["purged_agendas"], 1)
        self.assertGreaterEqual(ret_res["purged_photos"], 1)

        db = SessionLocal()
        try:
            # Agenda lama: foto terhapus, teks utuh
            rec_check = db.query(PresensiPeserta).filter(PresensiPeserta.presensi_id == old_pid).first()
            self.assertIsNotNone(rec_check)
            self.assertEqual(rec_check.nama_lengkap, "Peserta Arsip Lama")
            self.assertEqual(rec_check.has_foto, 0)
            self.assertEqual(rec_check.foto_purged_by, "CRON_RETENTION")
            self.assertEqual(db.query(PresensiMedia).filter(PresensiMedia.agenda_id == old_aid).count(), 0)
            # Agenda hari ini: foto tetap aman
            self.assertEqual(db.query(PresensiMedia).filter(PresensiMedia.agenda_id == aid).count(), 1)
        finally:
            db.close()

    def test_14_zip_photo_collision_naming_and_agenda_gate_status(self):
        """Resolusi tabrakan nama ZIP (sama hari & multi-hari), sanitasi karakter ilegal, & gate_status di /api/agenda."""
        rm = _create_room("Ruang ZIP Collision")
        day2 = self.today + timedelta(days=1)
        day2_str = day2.isoformat()
        ag = _create_approved_agenda(
            self.admin_hdr,
            room_id=rm,
            nama="Diklat Multi Hari Collision",
            tgl_start=self.today_str,
            tgl_end=day2_str,
        )
        aid = ag["agenda_id"]
        tok = ag["presensi_token"]
        jpg = _make_jpeg_with_exif(400, 300, seed=701)

        # 2 orang berbeda bernama sama 'Budi Santoso' pada hari ke-1 + 1 orang nama unik berkarakter ilegal
        sub_list = [
            ("Budi Santoso", "8811101A", "budi1@pln.co.id"),
            ("Budi Santoso", "8811102A", "budi2@pln.co.id"),
            ("Siti / Rahma: *Admin*?", "8811103A", "siti@pln.co.id"),
        ]
        for nama, nid, em in sub_list:
            r_sub = client.post(
                f"/api/presensi/{tok}/submit",
                data={
                    "nama_lengkap": nama,
                    "is_eksternal": "0",
                    "nid": nid,
                    "unit_bidang": "TDC",
                    "email": em,
                    "no_hp": "081200007777",
                },
                files={"foto": ("u.jpg", jpg, "image/jpeg")},
            )
            self.assertEqual(r_sub.status_code, 201, r_sub.text)

        # Hari ke-2: Budi Santoso hadir lagi
        with patch("services.reservasi.presensi_service.today_wib", return_value=day2):
            r_day2 = client.post(
                f"/api/presensi/{tok}/submit",
                data={
                    "nama_lengkap": "Budi Santoso",
                    "is_eksternal": "0",
                    "nid": "8811101A",
                    "unit_bidang": "TDC",
                    "email": "budi1@pln.co.id",
                    "no_hp": "081200007777",
                },
                files={"foto": ("u2.jpg", jpg, "image/jpeg")},
            )
            self.assertEqual(r_day2.status_code, 201, r_day2.text)

        # Cek isi ZIP: nama deterministik + JPEG valid
        rz = client.get(f"/api/reservasi/presensi/{aid}/handoff-zip?part=1", headers=self.admin_hdr)
        self.assertEqual(rz.status_code, 200, rz.text)
        with zipfile.ZipFile(io.BytesIO(rz.content), "r") as zf:
            fotos = sorted(n for n in zf.namelist() if n.startswith("foto kehadiran/"))
            expected = sorted([
                f"foto kehadiran/Budi Santoso ({self.today_str}).jpg",
                f"foto kehadiran/Budi Santoso ({self.today_str}) - 2.jpg",
                f"foto kehadiran/Budi Santoso ({day2_str}).jpg",
                "foto kehadiran/Siti Rahma Admin.jpg",
            ])
            self.assertEqual(fotos, expected)
            for fn in fotos:
                raw = zf.read(fn)
                self.assertTrue(raw.startswith(b"\xff\xd8\xff"))
                self.assertEqual(zf.getinfo(fn).compress_type, zipfile.ZIP_STORED)

        # Cek /api/agenda menyertakan gate_status & presensi_foto_count tanpa N+1
        r_list = client.get("/api/agenda", params={"search": "Diklat Multi Hari Collision"}, headers=self.manajemen_hdr)
        self.assertEqual(r_list.status_code, 200, r_list.text)
        rows = [x for x in r_list.json()["data"] if x["agenda_id"] == aid]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["gate_status"], "open")
        self.assertEqual(rows[0]["presensi_count"], 4)
        self.assertEqual(rows[0]["presensi_foto_count"], 4)

    def test_15_estimasi_peserta_save_approve_rekap_excel_zip_and_fallback(self):
        """Paket A: estimasi_peserta 17 di ruang 20 -> 17 hadir = 100%, fallback kapasitas bila kosong, & tolak <= 0."""
        rm = _create_room("Ruang Uji Estimasi 20", kapasitas="20 Orang")

        # Validasi <= 0 atau > 2000 ditolak 400
        for bad_val in (0, -3, 2001, "bukan_angka"):
            r_bad = client.post(
                "/api/home/agenda/save",
                json={
                    "agenda_nama": "Agenda Invalid Estimasi",
                    "agenda_tempat": str(rm),
                    "tgl_agenda": self.today_str,
                    "tgl_selesai": self.today_str,
                    "waktu": "08:00",
                    "waktu_selesai": "10:00",
                    "agenda_pic_nama": "Pemohon Test",
                    "agenda_pic_kontak": "081234567890",
                    "agenda_pic_email": "pemohon@pln-npservices.com",
                    "estimasi_peserta": bad_val,
                },
            )
            self.assertEqual(r_bad.status_code, 400, f"Val {bad_val} harus 400: {r_bad.text}")

        # Ajukan reservasi dengan estimasi_peserta = 17 (pakai jam simulasi 07:00 WIB agar deterministik kapan saja)
        morning_wib = datetime(self.today.year, self.today.month, self.today.day, 7, 0, tzinfo=WIB)
        with patch("controllers.reservasi.agenda_controller.now_wib", return_value=morning_wib):
            r_save = client.post(
                "/api/home/agenda/save",
                headers=self.viewer_hdr,
                json={
                    "agenda_nama": "Pelatihan Target 17 Orang",
                    "agenda_tempat": str(rm),
                    "tgl_agenda": self.today_str,
                    "tgl_selesai": self.today_str,
                    "waktu": "08:00",
                    "waktu_selesai": "12:00",
                    "agenda_pic_nama": "Pemohon Estimasi",
                    "agenda_pic_kontak": "081234567891",
                    "agenda_pic_email": "pemohon.est@pln-npservices.com",
                    "estimasi_peserta": 17,
                },
            )
        self.assertEqual(r_save.status_code, 200, r_save.text)
        saved_data = r_save.json()["data"]
        aid = saved_data["agenda_id"]
        kode = saved_data["agenda_kode"]
        self.assertEqual(saved_data["estimasi_peserta"], 17)

        # Cek /api/agenda/my & /api/agenda/track mengembalikan estimasi_peserta
        r_my = client.get("/api/agenda/my", headers=self.viewer_hdr)
        self.assertEqual(r_my.status_code, 200)
        my_match = [x for x in r_my.json()["data"] if x["agenda_id"] == aid]
        self.assertEqual(my_match[0]["estimasi_peserta"], 17)

        r_trk = client.get("/api/agenda/track", params={"query": kode})
        self.assertEqual(r_trk.status_code, 200)
        self.assertEqual(r_trk.json()["data"][0]["estimasi_peserta"], 17)

        # Setujui dengan konfirmasi estimasi_peserta = 17
        r_app = client.put(
            f"/api/agenda/setapprove/{aid}",
            headers=self.staff_hdr,
            json={"presensi_wajib_foto": False, "estimasi_peserta": 17},
        )
        self.assertEqual(r_app.status_code, 200, r_app.text)
        tok = r_app.json()["presensi_token"]
        self.assertEqual(r_app.json()["estimasi_peserta"], 17)

        # Submit 17 peserta unik -> rasio harus 100.0% (17 / 17), bukan 85.0% (17 / 20)
        for i in range(1, 18):
            r_sub = client.post(
                f"/api/presensi/{tok}/submit",
                data={
                    "nama_lengkap": f"Peserta Target {i}",
                    "is_eksternal": "1",
                    "nid": "",
                    "unit_bidang": "Mitra PLN",
                    "email": f"target{i}@mitra.co.id",
                    "no_hp": f"08120000{i:04d}",
                },
            )
            self.assertEqual(r_sub.status_code, 201, r_sub.text)

        r_rekap = client.get(f"/api/reservasi/presensi/{aid}/rekap", headers=self.manajemen_hdr)
        self.assertEqual(r_rekap.status_code, 200, r_rekap.text)
        sm = r_rekap.json()["summary"]
        self.assertEqual(sm["estimasi_peserta"], 17)
        self.assertEqual(sm["kapasitas_ruangan"], 20)
        self.assertEqual(sm["rasio_kapasitas_pct"], 100.0)

        # Cek Excel Ringkasan & README_HANDOFF.txt di ZIP
        import openpyxl
        r_xls = client.get(f"/api/reservasi/presensi/{aid}/export-excel", headers=self.admin_hdr)
        self.assertEqual(r_xls.status_code, 200)
        wb = openpyxl.load_workbook(io.BytesIO(r_xls.content))
        ws_sum = wb["Ringkasan"]
        sum_map = {ws_sum.cell(r, 1).value: ws_sum.cell(r, 2).value for r in range(2, ws_sum.max_row + 1)}
        self.assertEqual(sum_map["Target / Estimasi Peserta"], 17)
        self.assertEqual(sum_map["Kapasitas Ruangan"], 20)

        r_zip = client.get(f"/api/reservasi/presensi/{aid}/handoff-zip?part=1", headers=self.admin_hdr)
        self.assertEqual(r_zip.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(r_zip.content), "r") as zf:
            readme_txt = zf.read("README_HANDOFF.txt").decode("utf-8")
            self.assertIn("Target Peserta : 17 orang", readme_txt)
            self.assertIn("Kapasitas Ruang: 20 orang", readme_txt)

        # Uji fallback kapasitas saat estimasi_peserta kosong (None)
        ag_no_est = _create_approved_agenda(
            self.admin_hdr,
            room_id=rm,
            nama="Pelatihan Tanpa Estimasi",
            tgl_start=self.today_str,
            waktu="13:00",
            waktu_selesai="17:00",
        )
        aid2 = ag_no_est["agenda_id"]
        tok2 = ag_no_est["presensi_token"]
        for i in range(1, 11):
            r_sub2 = client.post(
                f"/api/presensi/{tok2}/submit",
                data={
                    "nama_lengkap": f"Peserta Fallback {i}",
                    "is_eksternal": "1",
                    "nid": "",
                    "unit_bidang": "Mitra",
                    "email": f"fb{i}@mitra.co.id",
                    "no_hp": f"08130000{i:04d}",
                },
            )
            self.assertEqual(r_sub2.status_code, 201)
        r_rekap2 = client.get(f"/api/reservasi/presensi/{aid2}/rekap", headers=self.admin_hdr)
        self.assertEqual(r_rekap2.status_code, 200)
        sm2 = r_rekap2.json()["summary"]
        self.assertIsNone(sm2["estimasi_peserta"])
        self.assertEqual(sm2["kapasitas_ruangan"], 20)
        self.assertEqual(sm2["rasio_kapasitas_pct"], 50.0)


if __name__ == "__main__":
    unittest.main()
