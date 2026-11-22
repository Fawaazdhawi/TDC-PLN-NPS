"""
Skrip Migrasi Idempoten SQLite TDC (`tdc_database.db`) -> Neon PostgreSQL (`schema reservasi` + `public.users`)
Memindahkan 12 ruangan, 512 agenda, 4 slideshow + BYTEA carousel media, 10 settings, 5 pages,
serta memetakan akun legacy TDC + skenario dual-role SSO ke tabel terpadu.
"""

import os
import sys
import sqlite3
from datetime import datetime

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT_DIR)

from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT_DIR, ".env"))

from sqlalchemy import func, text
from config.database import SessionLocal, engine, init_database
from config.paths import PUBLIC_TDC_DIR
from models import KodeJabatan, Pegawai, User
from models.tdc_reservasi import (
    Room,
    Agenda,
    Slideshow,
    SlideshowMedia,
    Setting,
    Page,
    PortalUserAccess,
)
from services.auth_service import hash_password

from config.settings import settings

SQLITE_SOURCE = settings.sqlite_migration_source or os.path.join(ROOT_DIR, "storage", "tdc_database.db")


def _parse_dt(val):
    if not val:
        return datetime.utcnow()
    s = str(val).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(s[:26], fmt)
        except Exception:
            continue
    return datetime.utcnow()


def run_migration() -> None:
    if not os.path.exists(SQLITE_SOURCE):
        raise FileNotFoundError(f"Sumber SQLite tidak ditemukan: {SQLITE_SOURCE}")

    init_database(force=True)
    src = sqlite3.connect(SQLITE_SOURCE)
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

        # 2. Seed / Upsert Akun Legacy TDC + Skenario Dual-Role tanpa menimpa akun existing Neon
        scenario_specs = [
            # (nid, nama, email, unit, plain_pwd, mon_role, res_role, catatan)
            ("ADMIN", "Administrator Manajemen TDC", "admin.tdc.reservasi@plnnusantarapower.co.id", "Divisi TDC (Reservasi)", "12345678", "admin", "admin", "Superadmin Terpadu (Legacy Admin TDC + Admin Monitoring)"),
            ("99240001", "Pegawai Penguji TDC", "staf.tdc@pln-npservices.com", "Divisi TDC", "user1234", "viewer", "viewer", "Akun Penguji Umum Portal Publik"),
            ("99241001", "Sari Monitoring Admin", "sari.monitoring@plnnusantarapower.co.id", "Divisi SDM & Sertifikasi", "tdcpln2026", "admin", "viewer", "Skenario: Admin di Monitoring saja, Viewer di Manajemen TDC"),
            ("99241002", "Raka Operator Reservasi", "raka.reservasi@plnnusantarapower.co.id", "Sekretariat & Fasilitas TDC", "tdcpln2026", "viewer", "staff", "Skenario: Staff Operator Approval di Manajemen TDC saja, Viewer di Monitoring"),
            ("99241003", "Dina Staf Sertifikasi", "dina.sertifikasi@plnnusantarapower.co.id", "Divisi Operasional Pelatihan", "tdcpln2026", "staff", "viewer", "Skenario: Staff Monitoring Sertifikat saja, Viewer di Reservasi"),
            ("99241004", "Bagus Dual Coordinator", "bagus.coordinator@plnnusantarapower.co.id", "Koordinator Layanan TDC", "tdcpln2026", "staff", "admin", "Skenario: Staff Monitoring + Admin Penuh Manajemen TDC"),
            ("99241005", "Reza Dual Superadmin", "reza.superadmin@plnnusantarapower.co.id", "Lead Koordinator TDC", "tdcpln2026", "admin", "admin", "Skenario: Admin Penuh di Website Monitoring & Manajemen TDC"),
            ("99241006", "Hendra Executive Viewer", "hendra.manajemen@plnnusantarapower.co.id", "Manajemen PT PLN NPS", "tdcpln2026", "manajemen", "manajemen", "Skenario: Manajemen Read-Only Monitoring & Control Room TDC"),
        ]

        nid_to_userid = {}
        for u in db.query(User).all():
            nid_to_userid[u.username_nid.upper()] = u.id_user

        for nid, nama, email, unit, plain_pwd, mon_role, res_role, catatan in scenario_specs:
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
                new_u = User(
                    id_pegawai=peg.id_pegawai,
                    username_nid=nid.upper(),
                    password_hash=hash_password(plain_pwd),
                    role=mon_role,
                    is_active=1,
                )
                db.add(new_u)
                db.flush()
                uid = new_u.id_user
                nid_to_userid[nid.upper()] = uid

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

        # Pastikan seluruh akun Neon existing juga punya baris di portal_user_access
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

        # Mapping SQLite user_id -> Neon id_user
        fallback_admin_uid = nid_to_userid.get("ADMIN") or nid_to_userid.get("8810001A") or 1
        sqlite_uid_map = {
            1: nid_to_userid.get("ADMIN", fallback_admin_uid),
            3: nid_to_userid.get("9924003C", fallback_admin_uid),
            7: nid_to_userid.get("99240001", fallback_admin_uid),
        }

        # 3. Migrasi Rooms (12 baris)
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

        # 7. Migrasi Agenda (512 baris) — batch insert / update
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

        print("=== MIGRASI NEON POSTGRESQL SELESAI ===")
        print("Rooms      :", db.query(Room).count())
        print("Agenda     :", db.query(Agenda).count(), f"(baru: {inserted}, dilewati/ada: {updated})")
        print("Slideshows :", db.query(Slideshow).count(), "| Media BYTEA:", db.query(SlideshowMedia).count())
        print("Settings   :", db.query(Setting).count())
        print("Pages      :", db.query(Page).count())
        print("Users SSO  :", db.query(User).count(), "| PortalAccess:", db.query(PortalUserAccess).count())
    finally:
        db.close()
        src.close()


if __name__ == "__main__":
    run_migration()
