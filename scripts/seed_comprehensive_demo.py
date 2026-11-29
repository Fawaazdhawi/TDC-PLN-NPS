# ============================================================================
# KATEGORI        : SCRIPTS - SEEDER DATA DEMO KOMPREHENSIF
# FUNGSI          : Mengisi skenario demo terintegrasi (agenda disetujui/pending/
#                   ditolak, bridge pelatihan, CMS pages, dan sertifikat eksternal).
# CARI            : [CARI: seed demo, data demo reservasi, bridge jadwal demo, seed_demo]
# TITIK UBAH UTAMA: _guard_seed_execution, seed_demo
# ============================================================================

"""
Seeder Data Demo Komprehensif (Idempoten) untuk Manajemen TDC & Control Room.

Tujuan:
1. Membersihkan artefak uji coba tidak valid ('huh', 'mukbang', duplikat room_id='1' tanpa ruangan).
2. Mengisi skenario realistis pada tanggal target (bawaan: hari ini WIB / 2026-11-15) & sepekan ke depan
   sehingga seluruh status dapat diuji & dipresentasikan secara nyata:
   - Disetujui (Sedang Berlangsung, Akan Datang, Selesai)
   - Menunggu Persetujuan / Pending Approval (termasuk presisi :30)
   - Ditolak (tetap tampil di Kalender/Daftar/Dashboard namun slot matriks tetap tersedia)
   - Integrasi Bridge Jadwal Pelatihan Mingguan (`id_jadwal_pelatihan`)

Jalankan manual:
    .venv/bin/python scripts/seed_comprehensive_demo.py
    .venv/bin/python scripts/seed_comprehensive_demo.py --date 2026-11-15
"""

import argparse
import os
import sys
from datetime import date, datetime, timedelta

from sqlalchemy import func

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from config.database import SessionLocal, engine  # noqa: E402
from config.settings import is_strict_env, settings  # noqa: E402
from models import JadwalPelatihanMingguan, SertifikatEksternal, User  # noqa: E402
from models.tdc_reservasi import Agenda, Page, Room  # noqa: E402
from services.sertifikat_eksternal_service import create_single_certificate  # noqa: E402


JUNK_CODES = (
    "REV-20261112-0511",  # mukbang bebek goreng
    "REV-20261112-0512",  # mukbang pop mie
    "REV-20261115-0778",  # huh / olo
    "REV-20261111-0033",  # duplikat room_id=1
)


def _guard_seed_execution(auto_confirm: bool = False) -> None:
    if is_strict_env():
        raise PermissionError(
            f"DITOLAK: seed_comprehensive_demo.py dilarang dijalankan saat APP_ENV={settings.app_env} (staging/production)."
        )
    if not auto_confirm and engine.dialect.name != "sqlite":
        ans = input(
            f"Seeder demo akan memodifikasi database non-SQLite ({engine.url.host}). Ketik 'YA' untuk lanjut: "
        ).strip()
        if ans != "YA":
            print("Dibatalkan.")
            sys.exit(1)


# Menjalankan pembersihan data uji usang dan menyemai skenario demo secara idempoten (non-strict only)
def seed_demo(target_date_str: str, auto_confirm: bool = False) -> None:
    _guard_seed_execution(auto_confirm=auto_confirm)
    db = SessionLocal()
    try:
        base_dt = datetime.strptime(target_date_str, "%Y-%m-%d").date()
        d0 = base_dt.strftime("%Y-%m-%d")
        d1 = (base_dt + timedelta(days=1)).strftime("%Y-%m-%d")
        d2 = (base_dt + timedelta(days=2)).strftime("%Y-%m-%d")
        d3 = (base_dt + timedelta(days=3)).strftime("%Y-%m-%d")

        # 1. Rapikan data dummy rusak / room_id='1' yang tidak memetakan ruangan valid (9..20)
        deleted_junk = (
            db.query(Agenda)
            .filter(Agenda.agenda_kode.in_(JUNK_CODES))
            .delete(synchronize_session=False)
        )
        deleted_e2e = (
            db.query(Agenda)
            .filter(
                Agenda.agenda_nama.ilike("%(Guest Test)%")
                | Agenda.agenda_nama.ilike("%(User Login Test)%")
            )
            .delete(synchronize_session=False)
        )
        deleted_junk += deleted_e2e

        # Remap sisa orphan room_id='1' ke ruangan nyata yang sesuai
        orphan_map = {
            "REV-20261111-0032": "18",
            "REV-20261111-0506": "19",
            "REV-20261111-0034": "20",
        }
        remapped = 0
        for kode, new_room in orphan_map.items():
            row = db.query(Agenda).filter(Agenda.agenda_kode == kode).first()
            if row and str(row.agenda_tempat) != new_room:
                row.agenda_tempat = new_room
                remapped += 1

        # Rapikan judul generik REV-20261115-0771 jika masih 'Rapat'
        r771 = db.query(Agenda).filter(Agenda.agenda_kode == "REV-20261115-0771").first()
        if r771 and (r771.agenda_nama or "").strip() == "Rapat":
            r771.agenda_nama = "Rapat Evaluasi Kesiapan Operasi & Keselamatan K3 TDC"
            r771.agenda_detail = "Koordinasi tindak lanjut inspeksi ruang kelas dan simulator."

        # 2. Cari pemilik user_id standar
        users = {
            u.username_nid.upper(): u.id_user
            for u in db.query(User).all()
        }
        uid_admin = users.get("ADMIN") or users.get("8810001A") or 1
        uid_staff = users.get("99241002") or uid_admin
        uid_coord = users.get("99241004") or uid_admin

        # Pastikan room ids eksis
        valid_rooms = {int(r.room_id) for r in db.query(Room).all()}
        if not valid_rooms:
            raise RuntimeError("Tabel reservasi.room kosong; jalankan migrasi ruangan terlebih dahulu.")

        def _pick_room(preferred: int) -> str:
            if preferred in valid_rooms:
                return str(preferred)
            return str(min(valid_rooms))

        specs = [
            {
                "agenda_kode": "DEMO-TDC-TODAY-DONE-01",
                "agenda_nama": "Briefing Pagi & Audit Peralatan Proteksi Tegangan Tinggi",
                "agenda_detail": "Pengecekan panel proteksi, interlock keselamatan, dan kesiapan praktik bengkel listrik.",
                "agenda_tempat": _pick_room(10),
                "tgl_agenda": d0,
                "tgl_selesai": d0,
                "waktu": "07:30",
                "waktu_selesai": "09:00",
                "jenis_agenda": 1,
                "agenda_pic_nama": "Sari Monitoring Admin",
                "agenda_pic_kontak": "081234560001",
                "agenda_pic_email": "sari.monitoring@plnnusantarapower.co.id",
                "agenda_pic_nid": "99241001",
                "user_id": uid_admin,
                "id_jadwal_pelatihan": None,
            },
            {
                "agenda_kode": "DEMO-TDC-TODAY-ONGOING-01",
                "agenda_nama": "Simulasi Tanggap Darurat & Keselamatan Ketenagalistrikan (K2/K3)",
                "agenda_detail": "Pelatihan terpadu penanggulangan bahaya listrik, SOP LOTO, dan asesmen ruang kontrol.",
                "agenda_tempat": _pick_room(13),
                "tgl_agenda": d0,
                "tgl_selesai": d0,
                "waktu": "09:30",
                "waktu_selesai": "16:30",
                "jenis_agenda": 1,
                "agenda_pic_nama": "Reza Dual Superadmin",
                "agenda_pic_kontak": "081234560005",
                "agenda_pic_email": "reza.superadmin@plnnusantarapower.co.id",
                "agenda_pic_nid": "99241005",
                "user_id": uid_admin,
                "id_jadwal_pelatihan": None,
            },
            {
                "agenda_kode": "DEMO-TDC-TODAY-ONGOING-02",
                "agenda_nama": "Asesmen Praktik Operator Simulator Boiler PLTU Batch IV",
                "agenda_detail": "Evaluasi manuver start-up/shut-down boiler PLTU berbasis skenario gangguan beban.",
                "agenda_tempat": _pick_room(14),
                "tgl_agenda": d0,
                "tgl_selesai": d0,
                "waktu": "08:30",
                "waktu_selesai": "15:30",
                "jenis_agenda": 1,
                "agenda_pic_nama": "Bagus Dual Coordinator",
                "agenda_pic_kontak": "081234560004",
                "agenda_pic_email": "bagus.coordinator@plnnusantarapower.co.id",
                "agenda_pic_nid": "99241004",
                "user_id": uid_coord,
                "id_jadwal_pelatihan": 2,
            },
            {
                "agenda_kode": "DEMO-TDC-TODAY-PEND-01",
                "agenda_nama": "Workshop Evaluasi Kesiapan Transformator & Relai Proteksi",
                "agenda_detail": "Usulan kelas diskusi teknik pemeliharaan gardu induk (menunggu approval Sekretariat TDC).",
                "agenda_tempat": _pick_room(15),
                "tgl_agenda": d0,
                "tgl_selesai": d0,
                "waktu": "10:00",
                "waktu_selesai": "13:00",
                "jenis_agenda": 0,
                "agenda_pic_nama": "Raka Operator Reservasi",
                "agenda_pic_kontak": "081234560002",
                "agenda_pic_email": "raka.reservasi@plnnusantarapower.co.id",
                "agenda_pic_nid": "99241002",
                "user_id": uid_staff,
                "id_jadwal_pelatihan": None,
            },
            {
                "agenda_kode": "DEMO-TDC-TODAY-UPCOMING-01",
                "agenda_nama": "Rapat Sinkronisasi Kurikulum Sertifikasi BNSP & ESDM 2027",
                "agenda_detail": "Penyelarasan matriks kompetensi Level 1-9 SKP serta kebutuhan simulator tahun anggaran baru.",
                "agenda_tempat": _pick_room(16),
                "tgl_agenda": d0,
                "tgl_selesai": d0,
                "waktu": "14:00",
                "waktu_selesai": "17:00",
                "jenis_agenda": 1,
                "agenda_pic_nama": "Dina Staf Sertifikasi",
                "agenda_pic_kontak": "081234560003",
                "agenda_pic_email": "dina.sertifikasi@plnnusantarapower.co.id",
                "agenda_pic_nid": "99241003",
                "user_id": uid_admin,
                "id_jadwal_pelatihan": None,
            },
            {
                "agenda_kode": "DEMO-TDC-TODAY-UPCOMING-PEND",
                "agenda_nama": "Simulasi Manuver Start-Up Mesin PLTMG Unit Induk",
                "agenda_detail": "Pengajuan uji praktik malam oleh tim engineering operasi (menunggu konfirmasi instruktur).",
                "agenda_tempat": _pick_room(17),
                "tgl_agenda": d0,
                "tgl_selesai": d0,
                "waktu": "14:30",
                "waktu_selesai": "17:00",
                "jenis_agenda": 0,
                "agenda_pic_nama": "Pegawai Penguji TDC",
                "agenda_pic_kontak": "081234560099",
                "agenda_pic_email": "staf.tdc@pln-npservices.com",
                "agenda_pic_nid": "99240001",
                "user_id": uid_staff,
                "id_jadwal_pelatihan": None,
            },
            {
                "agenda_kode": "DEMO-TDC-TODAY-REJ-01",
                "agenda_nama": "Permohonan Peminjaman Ruang Non-Kediklatan (Ditolak)",
                "agenda_detail": "Ditolak karena prioritas penggunaan dialihkan untuk persiapan asesmen sertifikasi resmi.",
                "agenda_tempat": _pick_room(12),
                "tgl_agenda": d0,
                "tgl_selesai": d0,
                "waktu": "11:00",
                "waktu_selesai": "13:30",
                "jenis_agenda": 2,
                "agenda_pic_nama": "Vendor Eksternal Demo",
                "agenda_pic_kontak": "081299990001",
                "agenda_pic_email": "vendor.demo@example.com",
                "agenda_pic_nid": "8810002",
                "user_id": uid_admin,
                "id_jadwal_pelatihan": None,
            },
            {
                "agenda_kode": "DEMO-TDC-NEXT-PEND-01",
                "agenda_nama": "Kick-Off Pembinaan Kompetensi Engineer Pembangkitan 2027",
                "agenda_detail": "Menunggu verifikasi ketersediaan sound system dan tata letak auditorium oleh Admin TDC.",
                "agenda_tempat": _pick_room(13),
                "tgl_agenda": d1,
                "tgl_selesai": d1,
                "waktu": "08:30",
                "waktu_selesai": "11:30",
                "jenis_agenda": 0,
                "agenda_pic_nama": "Bagus Dual Coordinator",
                "agenda_pic_kontak": "081234560004",
                "agenda_pic_email": "bagus.coordinator@plnnusantarapower.co.id",
                "agenda_pic_nid": "99241004",
                "user_id": uid_coord,
                "id_jadwal_pelatihan": None,
            },
            {
                "agenda_kode": "DEMO-TDC-NEXT-MULTI-01",
                "agenda_nama": "Pembinaan Sertifikasi Operator Pembangkit Terpadu (Bridge TDC)",
                "agenda_detail": "Sinkronisasi langsung dari Jadwal Pelatihan Mingguan — sesi pagi hingga siang.",
                "agenda_tempat": _pick_room(17),
                "tgl_agenda": d1,
                "tgl_selesai": d3,
                "waktu": "08:00",
                "waktu_selesai": "12:00",
                "jenis_agenda": 1,
                "agenda_pic_nama": "Mas Risanto",
                "agenda_pic_kontak": "081234560010",
                "agenda_pic_email": "tdc@plnnusantarapower.co.id",
                "agenda_pic_nid": "8810001A",
                "user_id": uid_admin,
                "id_jadwal_pelatihan": 1,
            },
            {
                "agenda_kode": "DEMO-TDC-NEXT-REJ-01",
                "agenda_nama": "Reservasi Uji Coba Kelas Eksternal (Ditolak Sekretariat)",
                "agenda_detail": "Ditolak: peserta belum memenuhi kelengkapan dokumen administrasi diklat.",
                "agenda_tempat": _pick_room(19),
                "tgl_agenda": d2,
                "tgl_selesai": d2,
                "waktu": "13:00",
                "waktu_selesai": "16:00",
                "jenis_agenda": 2,
                "agenda_pic_nama": "Raka Operator Reservasi",
                "agenda_pic_kontak": "081234560002",
                "agenda_pic_email": "raka.reservasi@plnnusantarapower.co.id",
                "agenda_pic_nid": "99241002",
                "user_id": uid_staff,
                "id_jadwal_pelatihan": None,
            },
        ]

        created_cnt, updated_cnt = 0, 0
        for spec in specs:
            existing = (
                db.query(Agenda)
                .filter(func.upper(Agenda.agenda_kode) == spec["agenda_kode"].upper())
                .first()
            )
            if existing:
                for k, v in spec.items():
                    setattr(existing, k, v)
                updated_cnt += 1
            else:
                db.add(Agenda(**spec))
                created_cnt += 1

        db.commit()

        # 3. Rapikan halaman statis placeholder/junk (`privacy`, `today`) tanpa menyentuh `terms`, `about`, `contact`
        pages_updated = 0
        privacy_page = db.query(Page).filter(Page.slug == "privacy").first()
        if privacy_page and (not privacy_page.page_body or len(privacy_page.page_body.strip()) < 40 or "..." in privacy_page.page_body):
            privacy_page.page_title = "Kebijakan Privasi Layanan TDC PLN"
            privacy_page.page_title_en = "Privacy Policy"
            privacy_page.page_body = (
                "<p><strong>Kebijakan Privasi Portal Reservasi &amp; Pelatihan Divisi TDC PT PLN Nusantara Power Services</strong></p>"
                "<p>Seluruh data pemohon reservasi (Nama Lengkap, NID, Email Korporat, Nomor WhatsApp, dan rincian kegiatan) "
                "digunakan secara terbatas untuk keperluan penjadwalan fasilitas Training Development Center, validasi bentrok slot, "
                "serta pengiriman notifikasi persetujuan resmi oleh Administrator Divisi TDC.</p>"
                "<p>Kami menjaga kerahasiaan data peserta dan tidak membagikan informasi pribadi kepada pihak di luar ekosistem PT PLN Nusantara Power Services.</p>"
            )
            pages_updated += 1

        today_page = db.query(Page).filter(Page.slug == "today").first()
        if today_page and (not today_page.page_body or "aaaaa" in (today_page.page_body or "").lower()):
            today_page.page_title = "Agenda Harian Resmi TDC"
            today_page.page_title_en = "Today's Agenda"
            today_page.page_body = (
                "<p>Daftar resmi agenda pelatihan, simulasi pembangkit, sertifikasi kompetensi, dan rapat kerja yang "
                "berlangsung hari ini di seluruh fasilitas Training Development Center PT PLN Nusantara Power Services.</p>"
            )
            pages_updated += 1

        # 4. Tambahkan 2 Jadwal Pelatihan Mingguan terkini agar Bridge & Monitoring tampak hidup
        jadwal_specs = [
            {
                "periode_minggu": "Minggu III November 2026 (16–20 Nov 2026)",
                "judul_pelatihan": "Sertifikasi Operator Simulator PLTMG & Kontrol Beban",
                "tanggal_pelaksanaan": "16 – 18 November 2026",
                "lokasi_metode": "Offline — Ruang Simulator PLTMG - Lantai 3",
                "pic_tdc": "Mas Risanto",
                "estimasi_peserta": 14,
                "status_pelaksanaan": "Lanjut",
                "catatan": "Sesi praktik simulator operasi start-up, sinkronisasi generator, dan penanganan trip.",
            },
            {
                "periode_minggu": "Minggu III November 2026 (16–20 Nov 2026)",
                "judul_pelatihan": "Workshop Relay Proteksi Gardu Induk & SCADA",
                "tanggal_pelaksanaan": "19 – 20 November 2026",
                "lokasi_metode": "Offline — Workshop Listrik - Lantai 1",
                "pic_tdc": "Mas Rahman",
                "estimasi_peserta": 18,
                "status_pelaksanaan": "Menunggu Konfirmasi",
                "catatan": "Menunggu daftar final teknisi pemeliharaan dari Unit Induk.",
            },
        ]
        jadwal_added = 0
        for js in jadwal_specs:
            exists_j = (
                db.query(JadwalPelatihanMingguan)
                .filter(JadwalPelatihanMingguan.judul_pelatihan == js["judul_pelatihan"])
                .first()
            )
            if not exists_j:
                db.add(JadwalPelatihanMingguan(**js))
                jadwal_added += 1

        # 5. Rapikan & lengkapi Sertifikat Eksternal agar Portal Monitoring > Sertifikat Eksternal lengkap
        ext_updated = 0
        junk_cert = db.query(SertifikatEksternal).filter(SertifikatEksternal.id_sertifikat_eksternal == 2).first()
        if junk_cert and ((junk_cert.nama_peserta or "").strip().lower() == "ada" or (junk_cert.instansi or "").strip().lower() == "tra"):
            junk_cert.nama_peserta = "Budi Santoso"
            junk_cert.instansi = "PT PLN (Persero) UIP JBTB"
            junk_cert.judul_pelatihan = "Pembinaan & Sertifikasi Operator Boiler PLTU"
            junk_cert.email = "budi.santoso@pln.co.id"
            junk_cert.no_telepon = "081231002202"
            junk_cert.tgl_pelaksanaan = "2 – 5 November 2026"
            junk_cert.predikat = "Lulus Kompeten"
            ext_updated += 1

        db.commit()

        ext_specs = [
            {
                "nomor_sertifikat": "3/TDC/PLN-NPS/XI/2026",
                "nama_peserta": "Andi Prasetyo",
                "instansi": "PT PLN Indonesia Power",
                "judul_pelatihan": "High Voltage Protection & Switchgear Maintenance",
                "tgl_pelaksanaan": "2 – 4 November 2026",
                "tgl_terbit": d0,
                "masa_berlaku_tahun": 3,
                "predikat": "Lulus Sangat Baik",
                "email": "andi.prasetyo@plnindonesiapower.co.id",
                "no_telepon": "081234500103",
            },
            {
                "nomor_sertifikat": "4/TDC/PLN-NPS/XI/2026",
                "nama_peserta": "Rina Kusumawati",
                "instansi": "PT Petrokimia Gresik",
                "judul_pelatihan": "Ahli K3 Listrik & Lock-Out Tag-Out (LOTO) Industri",
                "tgl_pelaksanaan": "4 – 6 November 2026",
                "tgl_terbit": d0,
                "masa_berlaku_tahun": 5,
                "predikat": "Lulus Kompeten",
                "email": "rina.k@petrokimia-gresik.com",
                "no_telepon": "081234500104",
            },
            {
                "nomor_sertifikat": "5/TDC/PLN-NPS/XI/2026",
                "nama_peserta": "Hendra Wijaya",
                "instansi": "PT Semen Indonesia (Persero) Tbk",
                "judul_pelatihan": "Vibration Analysis & Balancing Rotating Machinery",
                "tgl_pelaksanaan": "5 – 8 November 2026",
                "tgl_terbit": (base_dt - timedelta(days=5)).strftime("%Y-%m-%d"),
                "masa_berlaku_tahun": 0,  # ALWAYS_ACTIVE
                "predikat": "Lulus Kompeten",
                "email": "hendra.wijaya@sig.id",
                "no_telepon": "081234500105",
            },
            {
                "nomor_sertifikat": "6/TDC/PLN-NPS/XI/2026",
                "nama_peserta": "Dewi Kartika Sari",
                "instansi": "PT Pertamina Kilang Internasional",
                "judul_pelatihan": "Turbine Control System & AVR Instrumentation",
                "tgl_pelaksanaan": "9 – 11 November 2026",
                "tgl_terbit": (base_dt - timedelta(days=3)).strftime("%Y-%m-%d"),
                "masa_berlaku_tahun": 3,
                "predikat": "Lulus Sangat Baik",
                "email": "dewi.kartika@pertamina.com",
                "no_telepon": "081234500106",
            },
            {
                "nomor_sertifikat": "7/TDC/PLN-NPS/XI/2026",
                "nama_peserta": "Fajar Ramadhan",
                "instansi": "PT Jawa Power (Paiton Unit 5 & 6)",
                "judul_pelatihan": "CFB Boiler & Ultra Super Critical Plant Operation",
                "tgl_pelaksanaan": "10 – 13 November 2026",
                "tgl_terbit": (base_dt - timedelta(days=2)).strftime("%Y-%m-%d"),
                "masa_berlaku_tahun": 3,
                "predikat": "Lulus Kompeten",
                "email": "fajar.ramadhan@jawapower.co.id",
                "no_telepon": "081234500107",
            },
            {
                "nomor_sertifikat": "8/TDC/PLN-NPS/XI/2026",
                "nama_peserta": "Nadia Permatasari",
                "instansi": "PT PJB Services",
                "judul_pelatihan": "Heat Recovery Steam Generator (HRSG) Performance",
                "tgl_pelaksanaan": "12 – 14 November 2026",
                "tgl_terbit": (base_dt - timedelta(days=1)).strftime("%Y-%m-%d"),
                "masa_berlaku_tahun": 0,  # ALWAYS_ACTIVE
                "predikat": "Lulus Kompeten",
                "email": "nadia.p@pjbservices.com",
                "no_telepon": "081234500108",
            },
            {
                "nomor_sertifikat": "9/TDC/PLN-NPS/XI/2023",
                "nama_peserta": "Wahyu Hidayatullah",
                "instansi": "PT Pupuk Kalimantan Timur",
                "judul_pelatihan": "Keselamatan Operasi Pembangkit & Valve Calibration",
                "tgl_pelaksanaan": "12 – 14 Oktober 2023",
                "tgl_terbit": (base_dt - timedelta(days=365 * 3 + 30)).strftime("%Y-%m-%d"),
                "masa_berlaku_tahun": 2,  # EXPIRED (habis 2025)
                "predikat": "Lulus Kompeten",
                "email": "wahyu.h@pupukkaltim.com",
                "no_telepon": "081234500109",
            },
            {
                "nomor_sertifikat": "10/TDC/PLN-NPS/XI/2026",
                "nama_peserta": "Satria Nugroho",
                "instansi": "PT PLN (Persero) Pusharlis",
                "judul_pelatihan": "Overhaul Generator & Diagnostic Testing",
                "tgl_pelaksanaan": "14 – 15 November 2026",
                "tgl_terbit": d0,
                "masa_berlaku_tahun": 2,
                "predikat": "Lulus Sangat Baik",
                "email": "satria.nugroho@pln.co.id",
                "no_telepon": "081234500110",
            },
        ]
        ext_created = 0
        admin_ctx = {"id_user": uid_admin, "username_nid": "ADMIN"}
        for ep in ext_specs:
            exists_ext = (
                db.query(SertifikatEksternal.id_sertifikat_eksternal)
                .filter(SertifikatEksternal.nomor_sertifikat == ep["nomor_sertifikat"])
                .first()
            )
            if not exists_ext:
                create_single_certificate(db, ep, current_user=admin_ctx)
                ext_created += 1

        print(
            f"[OK] Seed komprehensif selesai untuk target {d0}..{d3}: "
            f"agenda_created={created_cnt}, agenda_updated={updated_cnt}, junk_removed={deleted_junk}, remapped={remapped}, "
            f"pages_updated={pages_updated}, jadwal_added={jadwal_added}, ext_updated={ext_updated}, ext_created={ext_created}"
        )
    finally:
        db.close()


if __name__ == "__main__":
    if is_strict_env():
        print(f"DITOLAK: seed_comprehensive_demo.py diblokir saat APP_ENV={settings.app_env}.", file=sys.stderr)
        sys.exit(1)
    parser = argparse.ArgumentParser(description="Seed demo data komprehensif Manajemen TDC")
    parser.add_argument("--date", default=date.today().strftime("%Y-%m-%d"), help="Tanggal hari ini YYYY-MM-DD")
    parser.add_argument("--yes", action="store_true", help="Lewati konfirmasi interaktif di environment dev/test")
    args = parser.parse_args()
    seed_demo(args.date, auto_confirm=args.yes)
