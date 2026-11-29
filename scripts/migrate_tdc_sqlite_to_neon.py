# ============================================================================
# KATEGORI        : SCRIPTS - MIGRASI SQLITE KE NEON POSTGRESQL
# FUNGSI          : Memigrasikan data ruangan, agenda, slideshow BYTEA, settings,
#                   pages, dan akun dual-role SSO dari SQLite TDC ke PostgreSQL.
# CARI            : [CARI: migrasi sqlite ke neon, PortalUserAccess, SlideshowMedia, run_migration]
# TITIK UBAH UTAMA: _resolve_sqlite_source, _confirm_migration, run_migration
# ============================================================================

"""
Skrip Migrasi Idempoten SQLite TDC -> PostgreSQL (`schema reservasi` + `public.users`)
Memindahkan ruangan, agenda, slideshow + carousel media, settings, pages,
serta memetakan akun dual-role SSO ke tabel terpadu.

Hardening Keamanan (Wave 8):
- Wajib menyertakan `--sqlite-source <path>` atau env `SQLITE_MIGRATION_SOURCE`.
- Tidak menyimpan password plaintext lemah: seluruh akun baru dibuat dengan password acak kuat (>= 16 char).
- Catatan operasional: seluruh akun seed awal pada Neon produksi wajib dirotasi berkala melalui kontrol admin/reset password resmi.
"""

import argparse
import os
import secrets
import sqlite3
import string
import sys
from datetime import datetime

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)

from dotenv import load_dotenv

load_dotenv(os.path.join(ROOT_DIR, ".env"))

from sqlalchemy import func, text  # noqa: E402
from config.database import SessionLocal, engine, init_database  # noqa: E402
from config.paths import PUBLIC_TDC_DIR  # noqa: E402
from config.settings import is_strict_env, settings  # noqa: E402
from config.timeutil import now_utc_naive  # noqa: E402
from models import KodeJabatan, Pegawai, User  # noqa: E402
from models.tdc_reservasi import (  # noqa: E402
    Agenda,
    Page,
    PortalUserAccess,
    Room,
    Setting,
    Slideshow,
    SlideshowMedia,
)
from services.auth_service import hash_password  # noqa: E402


def _generate_strong_password(length: int = 16) -> str:
    upper = string.ascii_uppercase
    lower = string.ascii_lowercase
    digits = string.digits
    symbols = "!@#$%^&*-_"
    alphabet = upper + lower + digits + symbols
    while True:
        chars = [
            secrets.choice(upper),
            secrets.choice(lower),
            secrets.choice(digits),
            secrets.choice(symbols),
            *(secrets.choice(alphabet) for _ in range(max(12, length) - 4)),
        ]
        secrets.SystemRandom().shuffle(chars)
        return "".join(chars)


def _parse_dt(val) -> datetime:
    if not val:
        return now_utc_naive()
    s = str(val).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:26], fmt)
        except Exception:
            continue
    return now_utc_naive()


def _resolve_sqlite_source(cli_source: str = "") -> str:
    src = (cli_source or settings.sqlite_migration_source or "").strip()
    if not src:
        raise ValueError(
            "Sumber SQLite wajib ditentukan via `--sqlite-source <path>` atau env `SQLITE_MIGRATION_SOURCE`."
        )
    if not os.path.isfile(src):
        raise FileNotFoundError(f"Sumber SQLite tidak ditemukan: {src}")
    return src


def _confirm_migration(sqlite_source: str) -> None:
    if is_strict_env():
        raise PermissionError(
            "DITOLAK: Skrip migrasi ad-hoc tidak diizinkan saat APP_ENV=staging/production. "
            "Jalankan di environment maintenance terkontrol dengan APP_ENV=development."
        )
    if engine.dialect.name == "postgresql":
        ans = input(
            f"Migrasi akan menulis dari '{sqlite_source}' ke PostgreSQL ({engine.url.host}). Ketik 'MIGRASI' untuk lanjut: "
        ).strip()
        if ans != "MIGRASI":
            print("Migrasi dibatalkan.")
            sys.exit(1)


# Memvalidasi source SQLite, memblokir env strict, dan menyalin seluruh entitas reservasi + reset sequence
def run_migration(sqlite_source: str = "", force_confirm: bool = False) -> None:
    source_path = _resolve_sqlite_source(sqlite_source)
    if not force_confirm:
        _confirm_migration(source_path)

    init_database(force=True)
    src = sqlite3.connect(source_path)
    src.row_factory = sqlite3.Row
    db = SessionLocal()

    try:
        # 1. Pastikan KodeJabatan default tersedia
        j_default = db.query(KodeJabatan).order_by(KodeJabatan.id_jabatan.asc()).first()
        if not j_default:
            j_default = KodeJabatan(
                kode_jabatan="JBT-TDC-01",
                nama_jabatan="Administrator & Pengelola Sistem TDC",
                divisi_unit="Divisi TDC",
                level_struktural="Supervisor",
            )
            db.add(j_default)
            db.flush()

        # 2. Seed / Upsert Akun Legacy TDC + Skenario Dual-Role tanpa menimpa akun existing (password acak kuat)
        scenario_specs = [
            # (nid, nama, email, unit, mon_role, res_role, catatan)
            ("ADMIN", "Administrator Manajemen TDC", "admin.tdc.reservasi@plnnusantarapower.co.id", "Divisi TDC (Reservasi)", "admin", "admin", "Superadmin Terpadu (Legacy Admin TDC + Admin Monitoring)"),
            ("99240001", "Pegawai Penguji TDC", "staf.tdc@pln-npservices.com", "Divisi TDC", "viewer", "viewer", "Akun Penguji Umum Portal Publik"),
            ("99241001", "Sari Monitoring Admin", "sari.monitoring@plnnusantarapower.co.id", "Divisi SDM & Sertifikasi", "admin", "viewer", "Skenario: Admin di Monitoring saja, Viewer di Manajemen TDC"),
            ("99241002", "Raka Operator Reservasi", "raka.reservasi@plnnusantarapower.co.id", "Sekretariat & Fasilitas TDC", "viewer", "staff", "Skenario: Staff Operator Approval di Manajemen TDC saja, Viewer di Monitoring"),
            ("99241003", "Dina Staf Sertifikasi", "dina.sertifikasi@plnnusantarapower.co.id", "Divisi Operasional Pelatihan", "staff", "viewer", "Skenario: Staff Monitoring Sertifikat saja, Viewer di Reservasi"),
            ("99241004", "Bagus Dual Coordinator", "bagus.coordinator@plnnusantarapower.co.id", "Koordinator Layanan TDC", "staff", "admin", "Skenario: Staff Monitoring + Admin Penuh Manajemen TDC"),
            ("99241005", "Reza Dual Superadmin", "reza.superadmin@plnnusantarapower.co.id", "Lead Koordinator TDC", "admin", "admin", "Skenario: Admin Penuh di Website Monitoring & Manajemen TDC"),
            ("99241006", "Hendra Executive Viewer", "hendra.manajemen@plnnusantarapower.co.id", "Manajemen PT PLN NPS", "manajemen", "manajemen", "Skenario: Manajemen Read-Only Monitoring & Control Room TDC"),
        ]

        nid_to_userid = {}
        for u in db.query(User).all():
            nid_to_userid[u.username_nid.upper()] = u.id_user

        created_accounts = []
        for nid, nama, email, unit, mon_role, res_role, catatan in scenario_specs:
            existing_u = db.query(User).filter(func.upper(User.username_nid) == nid.upper()).first()
            if existing_u:
                nid_to_userid[nid.upper()] = existing_u.id_user
                uid = existing_u.id_user
            else:
                peg = db.query(Pegawai).filter(func.upper(Pegawai.nid) == nid.upper()).first()
                if not peg:
                    peg = Pegawai(
                        nid=nid.upper(),
                        nama_lengkap=nama,
                        id_jabatan=j_default.id_jabatan,
                        email_korporat=email,
                        unit_kerja=unit,
                        status_aktif=1,
                    )
                    db.add(peg)
                    db.flush()
                strong_pwd = _generate_strong_password()
                new_u = User(
                    id_pegawai=peg.id_pegawai,
                    username_nid=nid.upper(),
                    password_hash=hash_password(strong_pwd),
                    role=mon_role,
                    is_active=1,
                )
                db.add(new_u)
                db.flush()
                uid = new_u.id_user
                nid_to_userid[nid.upper()] = uid
                created_accounts.append(nid.upper())

            acc = db.query(PortalUserAccess).filter(PortalUserAccess.id_user == uid).first()
            if acc:
                acc.reservasi_role = res_role
                acc.can_approve_reservasi = 1 if res_role in ("admin", "staff") else 0
                acc.can_manage_master = 1 if res_role == "admin" else 0
                acc.catatan_skenario = catatan
            else:
                db.add(PortalUserAccess(
                    id_user=uid,
                    username_nid=nid.upper(),
                    reservasi_role=res_role,
                    can_approve_reservasi=1 if res_role in ("admin", "staff") else 0,
                    can_manage_master=1 if res_role == "admin" else 0,
                    catatan_skenario=catatan,
                ))
        db.flush()

        # Pastikan seluruh akun existing juga punya baris di portal_user_access
        for u in db.query(User).all():
            if not db.query(PortalUserAccess).filter(PortalUserAccess.id_user == u.id_user).first():
                r_role = u.role if u.role in ("admin", "staff", "manajemen", "viewer") else "viewer"
                label_map = {
                    "admin": "Full Admin di Monitoring & Manajemen TDC",
                    "staff": "Staff Operasional di Monitoring & Operator Approval TDC",
                    "manajemen": "Manajemen Executive Read-Only Lintas Portal",
                    "viewer": "Pegawai / Viewer Lintas Portal",
                }
                db.add(PortalUserAccess(
                    id_user=u.id_user,
                    username_nid=u.username_nid,
                    reservasi_role=r_role,
                    can_approve_reservasi=1 if r_role in ("admin", "staff") else 0,
                    can_manage_master=1 if r_role == "admin" else 0,
                    catatan_skenario=label_map.get(r_role, "Akun Existing Terpadu"),
                ))
        db.flush()

        # Mapping SQLite user_id -> PostgreSQL id_user
        fallback_admin_uid = nid_to_userid.get("ADMIN") or nid_to_userid.get("8810001A") or 1
        sqlite_uid_map = {
            1: nid_to_userid.get("ADMIN", fallback_admin_uid),
            3: nid_to_userid.get("9924003C", fallback_admin_uid),
            7: nid_to_userid.get("99240001", fallback_admin_uid),
        }

        # 3. Migrasi Rooms
        for row in src.execute("SELECT * FROM room ORDER BY room_id ASC").fetchall():
            existing = db.query(Room).filter(Room.room_id == row["room_id"]).first()
            if existing:
                existing.room_nama = row["room_nama"]
                existing.room_kapasitas = str(row["room_kapasitas"] or "20")
            else:
                db.add(Room(
                    room_id=row["room_id"],
                    room_nama=row["room_nama"],
                    room_kapasitas=str(row["room_kapasitas"] or "20"),
                    created_at=_parse_dt(row["created_at"]),
                    updated_at=_parse_dt(row["updated_at"]),
                ))
        db.flush()

        # 4. Migrasi Slideshow & Carousel Media BYTEA
        for row in src.execute("SELECT * FROM slideshow ORDER BY slideshow_id ASC").fetchall():
            existing = db.query(Slideshow).filter(Slideshow.slideshow_id == row["slideshow_id"]).first()
            if existing:
                existing.title_slide = row["title_slide"]
                existing.deskripsi_slide = row["deskripsi_slide"]
                existing.image_slide = row["image_slide"]
                existing.status = row["status"]
            else:
                db.add(Slideshow(
                    slideshow_id=row["slideshow_id"],
                    title_slide=row["title_slide"],
                    deskripsi_slide=row["deskripsi_slide"],
                    image_slide=row["image_slide"],
                    status=row["status"],
                    created_at=_parse_dt(row["created_at"]),
                    updated_at=_parse_dt(row["updated_at"]),
                ))
        car_dir = os.path.join(PUBLIC_TDC_DIR, "images", "carousels")
        if os.path.isdir(car_dir):
            for fname in sorted(os.listdir(car_dir)):
                fpath = os.path.join(car_dir, fname)
                if not os.path.isfile(fpath):
                    continue
                with open(fpath, "rb") as f:
                    raw = f.read()
                ext = os.path.splitext(fname)[1].lower()
                mime = "image/png" if ext == ".png" else ("image/webp" if ext == ".webp" else "image/jpeg")
                m = db.query(SlideshowMedia).filter(SlideshowMedia.filename == fname).first()
                if m:
                    m.isi, m.ukuran, m.mime_type = raw, len(raw), mime
                else:
                    db.add(SlideshowMedia(filename=fname, mime_type=mime, isi=raw, ukuran=len(raw)))

        # 5. Migrasi Settings
        for row in src.execute("SELECT * FROM settings ORDER BY setting_id ASC").fetchall():
            existing = db.query(Setting).filter(Setting.setting_variable == row["setting_variable"]).first()
            if existing:
                existing.setting_group = row["setting_group"]
                existing.setting_value = row["setting_value"]
                existing.setting_description = row["setting_description"]
            else:
                db.add(Setting(
                    setting_id=row["setting_id"],
                    setting_group=row["setting_group"],
                    setting_variable=row["setting_variable"],
                    setting_value=row["setting_value"],
                    setting_description=row["setting_description"],
                    updated_at=_parse_dt(row["updated_at"]),
                ))

        # 6. Migrasi Pages
        for row in src.execute("SELECT * FROM pages ORDER BY page_id ASC").fetchall():
            existing = db.query(Page).filter(Page.slug == row["slug"]).first()
            if existing:
                existing.page_title = row["page_title"]
                existing.page_title_en = row["page_title_en"]
                existing.page_body = row["page_body"]
                existing.page_body_en = row["page_body_en"]
                existing.active = row["active"]
            else:
                db.add(Page(
                    page_id=row["page_id"],
                    page_title=row["page_title"],
                    page_title_en=row["page_title_en"],
                    page_body=row["page_body"],
                    page_body_en=row["page_body_en"],
                    active=row["active"],
                    slug=row["slug"],
                    user_id=sqlite_uid_map.get(row["user_id"], fallback_admin_uid),
                    created_at=_parse_dt(row["created_at"]),
                    updated_at=_parse_dt(row["updated_at"]),
                ))

        # 7. Migrasi Agenda
        existing_ids = {r[0] for r in db.query(Agenda.agenda_id).all()}
        src_agendas = src.execute("SELECT * FROM agenda ORDER BY agenda_id ASC").fetchall()
        inserted, updated = 0, 0
        for row in src_agendas:
            mapped_uid = sqlite_uid_map.get(row["user_id"], fallback_admin_uid)
            if row["agenda_id"] in existing_ids:
                updated += 1
                continue
            db.add(Agenda(
                agenda_id=row["agenda_id"],
                agenda_kode=row["agenda_kode"],
                agenda_nama=row["agenda_nama"],
                agenda_detail=row["agenda_detail"],
                agenda_tempat=str(row["agenda_tempat"] or ""),
                tgl_agenda=str(row["tgl_agenda"] or ""),
                tgl_selesai=row["tgl_selesai"],
                waktu=row["waktu"],
                waktu_selesai=row["waktu_selesai"],
                jenis_agenda=row["jenis_agenda"] if row["jenis_agenda"] is not None else 0,
                agenda_pic_nama=row["agenda_pic_nama"],
                agenda_pic_kontak=row["agenda_pic_kontak"],
                agenda_pic_email=row["agenda_pic_email"],
                agenda_pic_nid=row["agenda_pic_nid"],
                user_id=mapped_uid,
                created_at=_parse_dt(row["created_at"]),
                updated_at=_parse_dt(row["updated_at"]),
            ))
            inserted += 1

        db.commit()

        # 8. Reset sequence PostgreSQL agar autoincrement berikutnya bebas bentrok
        if engine.dialect.name == "postgresql":
            seq_targets = [
                ("reservasi.room", "room_id"),
                ("reservasi.agenda", "agenda_id"),
                ("reservasi.slideshow", "slideshow_id"),
                ("reservasi.slideshow_media", "media_id"),
                ("reservasi.settings", "setting_id"),
                ("reservasi.pages", "page_id"),
                ("reservasi.portal_user_access", "id_access"),
            ]
            with engine.connect() as conn:
                for tbl, pk in seq_targets:
                    conn.execute(text(
                        f"SELECT setval(pg_get_serial_sequence('{tbl}', '{pk}'), COALESCE((SELECT MAX({pk}) FROM {tbl}), 1), true)"
                    ))
                conn.commit()

        print("=== MIGRASI POSTGRESQL SELESAI ===")
        print("Rooms      :", db.query(Room).count())
        print("Agenda     :", db.query(Agenda).count(), f"(baru: {inserted}, dilewati/ada: {updated})")
        print("Slideshows :", db.query(Slideshow).count(), "| Media BYTEA:", db.query(SlideshowMedia).count())
        print("Settings   :", db.query(Setting).count())
        print("Pages      :", db.query(Page).count())
        print("Users SSO  :", db.query(User).count(), "| PortalAccess:", db.query(PortalUserAccess).count())
        if created_accounts:
            print(
                f"[SECURITY] {len(created_accounts)} akun baru dibuat dengan password acak kuat (redaksi stdout): "
                + ", ".join(created_accounts)
            )
            print("[SECURITY] Tetapkan ulang password tiap akun melalui `python manage_users.py set-password <NID>` sebelum serah terima.")
    finally:
        db.close()
        src.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Migrasi idempoten SQLite TDC ke PostgreSQL")
    parser.add_argument("--sqlite-source", default="", help="Path file sumber SQLite TDC (atau set SQLITE_MIGRATION_SOURCE)")
    args = parser.parse_args()
    run_migration(sqlite_source=args.sqlite_source)
