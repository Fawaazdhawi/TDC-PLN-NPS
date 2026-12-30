# ============================================================================
# KATEGORI        : TESTING - WAVE 3 (ALEMBIC 0004, PARITAS SKEMA & SOFT-DELETE)
# FUNGSI          : Menguji siklus fresh/dirty Alembic 0004, PRAGMA SQLite FK/WAL,
#                   preservasi soft-delete, audit trail terindeks, dan constraint unik agenda.
# CARI            : [CARI: test wave 3, Alembic 0004, SQLite PRAGMA FK, soft-delete kepatuhan, constraint unik]
# TITIK UBAH UTAMA: _login_headers, _cleanup_sqlite, TestWave3SchemaIntegrity
# ============================================================================

"""
Test Suite Wave 3 — Konsolidasi Alembic `0004`, Schema/Constraints/Indexes,
SQLite/PG Parity, Soft-Delete Kepatuhan, Audit Trail Terindeks, & Integrity Guards.
"""

import inspect
import os
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import date

import tests._isolated_env  # noqa: F401 — WAJIB paling atas (isolasi DB & SMTP)

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, inspect as sa_inspect, text
from sqlalchemy.exc import IntegrityError

from main import app

client = TestClient(app)


def _login_headers(nid: str = "8810001A", password: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _cleanup_sqlite(path: str) -> None:
    for suf in ("", "-wal", "-shm"):
        p = path + suf
        if os.path.exists(p):
            try:
                os.remove(p)
            except OSError:
                pass


# Suite integritas skema Wave 3: migrasi 0004, PRAGMA FK, soft-delete, dan audit
class TestWave3SchemaIntegrity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin_hdr = _login_headers("8810001A", "pln12345")
        cls.staff_hdr = _login_headers("9210002B", "pln12345")

    # ------------------------------------------------------------------
    # 1. Fresh DB: 0001 -> 0004 -> downgrade -1 -> upgrade head + boot AUTO_MIGRATE=0
    # ------------------------------------------------------------------
    def test_01_fresh_db_alembic_0004_cycle_and_boot_without_automigrate(self):
        from alembic import command
        from alembic.config import Config

        fd, db_path = tempfile.mkstemp(prefix="w3_fresh_", suffix=".sqlite")
        os.close(fd)
        eng = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})

        @event.listens_for(eng, "connect")
        def _on_conn(dbapi_conn, _rec):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA busy_timeout=5000")
            cur.close()

        root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cfg = Config()
        cfg.set_main_option("script_location", os.path.join(root_dir, "migrations"))

        try:
            with eng.connect() as conn:
                cfg.attributes["connection"] = conn
                command.upgrade(cfg, "head")
                ver = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
                self.assertEqual(ver, "0013_pegawai_merged_lineage")

                insp = sa_inspect(conn)
                tables = set(insp.get_table_names())
                expected_tables = {
                    # Baseline + Fase 3 + Fase 4
                    "kode_jabatan", "pegawai", "users", "master_jenis_sertifikasi",
                    "sertifikasi", "riwayat_sertifikasi", "pelatihan", "log_notifikasi_email",
                    "dokumen", "audit_log", "login_attempt", "kpi_snapshot", "ellipse_sync_config",
                    # 5 public tables consolidated in 0004 + 0006 + 0007
                    "jadwal_pelatihan_mingguan", "sertifikat_eksternal",
                    "template_sertifikat_eksternal", "sys_security_state", "sys_rate_limit",
                    "account_requests", "lampiran_kegiatan",
                    # 9 reservasi tables + email_log_reservasi
                    "room", "agenda", "presensi_peserta", "presensi_media",
                    "slideshow", "slideshow_media", "pages", "settings",
                    "portal_user_access", "email_log_reservasi", "tdc_training_catalog",
                    "master_kode_ellipse", "profile_change_requests",
                }
                missing = expected_tables - tables
                self.assertEqual(missing, set(), f"Tabel hilang setelah upgrade 0004: {missing}")

                # Cek nullable isi/isi_bytes + kolom storage_backend/storage_key
                dok_cols = {c["name"]: c for c in insp.get_columns("dokumen")}
                self.assertTrue(dok_cols["isi"]["nullable"])
                self.assertIn("storage_backend", dok_cols)
                self.assertIn("storage_key", dok_cols)

                tpl_cols = {c["name"]: c for c in insp.get_columns("template_sertifikat_eksternal")}
                self.assertTrue(tpl_cols["isi_bytes"]["nullable"])
                self.assertIn("storage_backend", tpl_cols)
                self.assertIn("storage_key", tpl_cols)

                # Cek 5 FKs hilang kini terpasang
                fk_sert = {tuple(fk["constrained_columns"]) for fk in insp.get_foreign_keys("sertifikasi")}
                self.assertIn(("id_dokumen",), fk_sert)
                fk_ext = {tuple(fk["constrained_columns"]) for fk in insp.get_foreign_keys("sertifikat_eksternal")}
                self.assertIn(("id_template",), fk_ext)
                fk_ag = {tuple(fk["constrained_columns"]) for fk in insp.get_foreign_keys("agenda")}
                self.assertIn(("room_id",), fk_ag)
                fk_pua = {tuple(fk["constrained_columns"]) for fk in insp.get_foreign_keys("portal_user_access")}
                self.assertIn(("id_user",), fk_pua)
                fk_riw = {tuple(fk["constrained_columns"]) for fk in insp.get_foreign_keys("riwayat_sertifikasi")}
                self.assertIn(("id_jenis_sertifikasi",), fk_riw)

                # Cek 8 composite/FK indexes + unique indexes + drop redundant PK index
                sert_idx = {i["name"] for i in insp.get_indexes("sertifikasi")}
                self.assertIn("ix_sertifikasi_jenis_pegawai_exp", sert_idx)
                self.assertIn("ix_sertifikasi_deleted_at", sert_idx)
                self.assertNotIn("ix_sertifikasi_id_sertifikasi", sert_idx)

                ag_idx = {i["name"]: i for i in insp.get_indexes("agenda")}
                self.assertIn("ix_agenda_tempat_status_tgl", ag_idx)
                self.assertIn("ix_agenda_pic_email_created", ag_idx)
                self.assertTrue(ag_idx["uq_agenda_agenda_kode"]["unique"])
                self.assertTrue(ag_idx["uq_agenda_id_jadwal_pelatihan"]["unique"])

                set_idx = {i["name"]: i for i in insp.get_indexes("settings")}
                self.assertTrue(set_idx["uq_settings_setting_variable"]["unique"])

                self.assertIn("ix_pegawai_unit_deleted_jabatan", {i["name"] for i in insp.get_indexes("pegawai")})
                self.assertIn("ix_log_email_pegawai_waktu_status", {i["name"] for i in insp.get_indexes("log_notifikasi_email")})
                self.assertIn("uq_email_periode", {i["name"] for i in insp.get_indexes("log_notifikasi_email")})
                self.assertIn("ix_riwayat_id_pegawai", {i["name"] for i in insp.get_indexes("riwayat_sertifikasi")})
                self.assertIn("ix_pelatihan_tahun_pelaksanaan", {i["name"] for i in insp.get_indexes("pelatihan")})
                self.assertIn("ix_audit_log_entitas_nid_modul", {i["name"] for i in insp.get_indexes("audit_log")})

                # Cek kolom, FK, dan composite unique Wave 11 (0005)
                ag_cols = {c["name"] for c in insp.get_columns("agenda")}
                self.assertTrue({"kategori_pemohon", "agenda_pic_instansi"}.issubset(ag_cols))
                self.assertIn("ix_agenda_kategori_pemohon", ag_idx)
                pp_cols = {c["name"] for c in insp.get_columns("presensi_peserta")}
                self.assertTrue(
                    {"unit_kerja", "jabatan", "asal_instansi", "has_ttd", "ttd_mime", "ttd_size_bytes"}.issubset(pp_cols)
                )
                pm_cols = {c["name"] for c in insp.get_columns("presensi_media")}
                self.assertIn("jenis_media", pm_cols)
                pm_uqs = [tuple(u.get("column_names") or []) for u in insp.get_unique_constraints("presensi_media")]
                self.assertNotIn(("presensi_id",), pm_uqs)
                self.assertIn(("presensi_id", "jenis_media"), pm_uqs)
                self.assertIn("id_dokumen_ttd", {c["name"] for c in insp.get_columns("template_sertifikat_eksternal")})
                self.assertIn(("id_dokumen_ttd",), {tuple(fk["constrained_columns"]) for fk in insp.get_foreign_keys("template_sertifikat_eksternal")})
                self.assertIn("id_dokumen_ttd", {c["name"] for c in insp.get_columns("sertifikat_eksternal")})
                self.assertIn("id_dokumen_ttd", {c["name"] for c in insp.get_columns("pelatihan")})
                ext_cols = {c["name"] for c in insp.get_columns("sertifikat_eksternal")}
                self.assertTrue({"source_origin", "source_meta_json", "deleted_at"}.issubset(ext_cols))

                # Downgrade -1 -> 0012_profile_change_requests
                command.downgrade(cfg, "-1")
                ver_down_0012 = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
                self.assertEqual(ver_down_0012, "0012_profile_change_requests")
                self.assertNotIn("merged_into_pegawai_id", {c["name"] for c in sa_inspect(conn).get_columns("pegawai")})

                # Downgrade -1 -> 0011_ext_kategori_sertifikat
                command.downgrade(cfg, "-1")
                ver_down_0011 = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
                self.assertEqual(ver_down_0011, "0011_ext_kategori_sertifikat")
                self.assertNotIn("profile_change_requests", set(sa_inspect(conn).get_table_names()))

                # Downgrade -1 -> 0010_ellipse_and_viewer_all
                command.downgrade(cfg, "-1")
                ver_down_0010 = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
                self.assertEqual(ver_down_0010, "0010_ellipse_and_viewer_all")
                self.assertNotIn("kategori_sertifikat", {c["name"] for c in sa_inspect(conn).get_columns("sertifikat_eksternal")})

                # Downgrade -1 -> 0009_tdc_training_catalog
                command.downgrade(cfg, "-1")
                ver_down_0009 = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
                self.assertEqual(ver_down_0009, "0009_tdc_training_catalog")
                self.assertNotIn("master_kode_ellipse", set(sa_inspect(conn).get_table_names()))

                # Downgrade -1 -> 0008_eksternal_source_memory
                command.downgrade(cfg, "-1")
                ver_down_0008 = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
                self.assertEqual(ver_down_0008, "0008_eksternal_source_memory")
                self.assertNotIn("tdc_training_catalog", set(sa_inspect(conn).get_table_names()))

                # Downgrade -1 -> 0007_lampiran_kegiatan
                command.downgrade(cfg, "-1")
                ver_down_0007 = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
                self.assertEqual(ver_down_0007, "0007_lampiran_kegiatan")
                self.assertNotIn("source_origin", {c["name"] for c in sa_inspect(conn).get_columns("sertifikat_eksternal")})

                # Downgrade -1 -> 0006_account_requests
                command.downgrade(cfg, "-1")
                ver_down_0006 = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
                self.assertEqual(ver_down_0006, "0006_account_requests")
                self.assertNotIn("lampiran_kegiatan", set(sa_inspect(conn).get_table_names()))

                # Downgrade -1 -> 0005_wave11_presensi_sertifikat
                command.downgrade(cfg, "-1")
                ver_down_0005 = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
                self.assertEqual(ver_down_0005, "0005_wave11_presensi_sertifikat")
                self.assertNotIn("account_requests", set(sa_inspect(conn).get_table_names()))

                # Downgrade -1 -> 0004_enterprise_consolidation
                command.downgrade(cfg, "-1")
                ver_down_0004 = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
                self.assertEqual(ver_down_0004, "0004_enterprise_consolidation")
                self.assertNotIn("jenis_media", {c["name"] for c in sa_inspect(conn).get_columns("presensi_media")})

                # Downgrade -1 -> 0003_fase4
                command.downgrade(cfg, "-1")
                ver_down = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
                self.assertEqual(ver_down, "0003_fase4")
                tables_down = set(sa_inspect(conn).get_table_names())
                self.assertNotIn("email_log_reservasi", tables_down)
                self.assertNotIn("jadwal_pelatihan_mingguan", tables_down)

                # Upgrade kembali ke head -> 0013_pegawai_merged_lineage
                command.upgrade(cfg, "head")
                ver_up2 = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
                self.assertEqual(ver_up2, "0013_pegawai_merged_lineage")
                self.assertEqual(conn.execute(text("PRAGMA foreign_keys")).scalar(), 1)
                self.assertEqual(conn.execute(text("PRAGMA foreign_key_check")).fetchall(), [])

            eng.dispose()

            # Boot app dalam subprocess terisolasi dengan AUTO_MIGRATE_ON_STARTUP=0
            env = os.environ.copy()
            env["PLN_TESTING"] = "1"
            env["APP_ENV"] = "test"
            env["DATABASE_URL"] = f"sqlite:///{db_path}"
            env["AUTO_MIGRATE_ON_STARTUP"] = "0"
            env["SEED_DEMO_DATA"] = "0"
            probe = (
                "from fastapi.testclient import TestClient; "
                "from main import app; "
                "c = TestClient(app); "
                "r = c.get('/api/health'); "
                "assert r.status_code == 200 and r.json()['database']['connected'] is True, r.text; "
                "print('BOOT_NO_AUTOMIGRATE_OK')"
            )
            res = subprocess.run([sys.executable, "-c", probe], cwd=root_dir, env=env, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
            self.assertIn("BOOT_NO_AUTOMIGRATE_OK", res.stdout)
        finally:
            eng.dispose()
            _cleanup_sqlite(db_path)

    # ------------------------------------------------------------------
    # 2. Dirty DB 0003 dengan sebagian tabel manual, orphan FK, & duplikat
    # ------------------------------------------------------------------
    def test_02_upgrade_0004_from_dirty_0003_with_partial_tables(self):
        from alembic import command
        from alembic.config import Config

        fd, db_path = tempfile.mkstemp(prefix="w3_dirty0003_", suffix=".sqlite")
        os.close(fd)
        eng = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
        root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        cfg = Config()
        cfg.set_main_option("script_location", os.path.join(root_dir, "migrations"))

        try:
            with eng.connect() as conn:
                cfg.attributes["connection"] = conn
                command.upgrade(cfg, "0003_fase4")
                if conn.in_transaction():
                    conn.commit()

                # Simulasikan sebagian tabel & data kotor pra-0004
                conn.execute(text("INSERT INTO kode_jabatan (kode_jabatan, nama_jabatan, divisi_unit) VALUES ('J1', 'Staff', 'TDC')"))
                conn.execute(text("INSERT INTO pegawai (nid, nama_lengkap, id_jabatan, email_korporat, unit_kerja, status_aktif) VALUES ('N100', 'Budi', 1, 'budi@x.co', 'TDC', 1)"))
                conn.execute(text("INSERT INTO users (id_pegawai, username_nid, password_hash, role, is_active) VALUES (1, 'N100', 'hash', 'admin', 1)"))
                conn.execute(text("INSERT INTO master_jenis_sertifikasi (kode_sertifikasi, nama_sertifikasi, masa_berlaku_tahun) VALUES ('M1', 'K3', 3)"))
                conn.execute(text("INSERT INTO sertifikasi (id_pegawai, id_jenis_sertifikasi, nomor_sertifikat, judul_sertifikasi, tahun_sertifikasi, tgl_terbit, tgl_expired, status_masa_berlaku, id_dokumen) VALUES (1, 1, 'NO-1', 'K3', 2025, '2025-01-01', '2028-01-01', 'AKTIF', 7777)"))
                conn.execute(text("INSERT INTO audit_log (aksi, entitas, entitas_id, rincian) VALUES ('BUAT_RESERVASI', 'Agenda', 'REV-1', 'Booking lama')"))

                # Buat sebagian tabel secara manual dengan skema lama (kolom belum lengkap)
                conn.execute(text("""
                    CREATE TABLE room (
                        room_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        room_nama VARCHAR(255) NOT NULL,
                        room_kapasitas VARCHAR(100)
                    )
                """))
                conn.execute(text("INSERT INTO room (room_id, room_nama, room_kapasitas) VALUES (9, 'Ruang 9', '20')"))
                conn.execute(text("""
                    CREATE TABLE agenda (
                        agenda_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        agenda_kode VARCHAR(50),
                        agenda_nama VARCHAR(255) NOT NULL,
                        agenda_tempat VARCHAR(100) NOT NULL,
                        tgl_agenda VARCHAR(50) NOT NULL,
                        tgl_selesai VARCHAR(50),
                        jenis_agenda INTEGER DEFAULT 0,
                        agenda_pic_email VARCHAR(255),
                        created_at DATETIME
                    )
                """))
                conn.execute(text("INSERT INTO agenda (agenda_kode, agenda_nama, agenda_tempat, tgl_agenda) VALUES ('REV-DUP', 'A1', '9', '2026-11-22')"))
                conn.execute(text("INSERT INTO agenda (agenda_kode, agenda_nama, agenda_tempat, tgl_agenda) VALUES ('REV-DUP', 'A2', '9', '2026-11-23')"))

                conn.execute(text("""
                    CREATE TABLE settings (
                        setting_id INTEGER PRIMARY KEY AUTOINCREMENT,
                        setting_group VARCHAR(100),
                        setting_variable VARCHAR(100) NOT NULL,
                        setting_value TEXT
                    )
                """))
                conn.execute(text("INSERT INTO settings (setting_variable, setting_value) VALUES ('site_title', 'OLD')"))
                conn.execute(text("INSERT INTO settings (setting_variable, setting_value) VALUES ('site_title', 'NEW')"))

                conn.execute(text("""
                    CREATE TABLE portal_user_access (
                        id_access INTEGER PRIMARY KEY AUTOINCREMENT,
                        id_user INTEGER NOT NULL UNIQUE,
                        username_nid VARCHAR(30) NOT NULL UNIQUE,
                        reservasi_role VARCHAR(20) NOT NULL DEFAULT 'viewer'
                    )
                """))
                conn.execute(text("INSERT INTO portal_user_access (id_user, username_nid, reservasi_role) VALUES (99999, 'ORPHAN', 'viewer')"))

                conn.execute(text("""
                    CREATE TABLE template_sertifikat_eksternal (
                        id_template INTEGER PRIMARY KEY AUTOINCREMENT,
                        nama_template VARCHAR(200) NOT NULL,
                        file_name VARCHAR(255) NOT NULL,
                        mime_type VARCHAR(100) NOT NULL,
                        ukuran_bytes INTEGER NOT NULL,
                        isi_bytes BLOB NOT NULL
                    )
                """))
                conn.execute(text("""
                    CREATE TABLE sertifikat_eksternal (
                        id_sertifikat_eksternal INTEGER PRIMARY KEY AUTOINCREMENT,
                        nomor_sertifikat VARCHAR(100) NOT NULL UNIQUE,
                        nama_peserta VARCHAR(200) NOT NULL,
                        instansi VARCHAR(200) NOT NULL,
                        judul_pelatihan VARCHAR(255) NOT NULL,
                        tgl_terbit DATE NOT NULL,
                        masa_berlaku_tahun INTEGER NOT NULL DEFAULT 0,
                        status_masa_berlaku VARCHAR(20) NOT NULL DEFAULT 'AKTIF',
                        id_template INTEGER
                    )
                """))
                conn.execute(text("INSERT INTO sertifikat_eksternal (nomor_sertifikat, nama_peserta, instansi, judul_pelatihan, tgl_terbit, id_template) VALUES ('EXT-1', 'Tamu', 'PT X', 'Diklat', '2026-01-01', 888)"))
                conn.commit()

                # Upgrade 0003 -> 0004 (idempoten + sanitasi orphan/duplikat)
                command.upgrade(cfg, "head")
                if conn.in_transaction():
                    conn.commit()

                # Verifikasi hasil sanitasi & backfill
                self.assertIsNone(conn.execute(text("SELECT id_dokumen FROM sertifikasi WHERE id_sertifikasi=1")).scalar())
                self.assertIsNone(conn.execute(text("SELECT id_template FROM sertifikat_eksternal WHERE id_sertifikat_eksternal=1")).scalar())
                self.assertEqual(conn.execute(text("SELECT COUNT(*) FROM portal_user_access")).scalar(), 0)
                self.assertEqual(conn.execute(text("SELECT setting_value FROM settings WHERE setting_variable='site_title'")).scalar(), "NEW")
                self.assertEqual(conn.execute(text("SELECT modul FROM audit_log LIMIT 1")).scalar(), "reservasi")
                kodes = [r[0] for r in conn.execute(text("SELECT agenda_kode FROM agenda ORDER BY agenda_id")).fetchall()]
                self.assertEqual(len(set(kodes)), 2)
                room_ids = [r[0] for r in conn.execute(text("SELECT room_id FROM agenda ORDER BY agenda_id")).fetchall()]
                self.assertEqual(room_ids, [9, 9])
                self.assertEqual(conn.execute(text("PRAGMA foreign_key_check")).fetchall(), [])

                # Idempoten saat dijalankan ulang
                command.upgrade(cfg, "head")
        finally:
            eng.dispose()
            _cleanup_sqlite(db_path)

    # ------------------------------------------------------------------
    # 3. SQLite PRAGMA foreign_keys=1, journal_mode=wal, busy_timeout=5000
    # ------------------------------------------------------------------
    def test_03_sqlite_pragmas_active_and_fk_enforced(self):
        from config.database import engine, SessionLocal
        from models.tdc_reservasi import PortalUserAccess

        with engine.connect() as conn:
            if engine.dialect.name == "sqlite":
                self.assertEqual(conn.execute(text("PRAGMA foreign_keys")).scalar(), 1)
                self.assertEqual(str(conn.execute(text("PRAGMA journal_mode")).scalar()).lower(), "wal")
                self.assertEqual(conn.execute(text("PRAGMA busy_timeout")).scalar(), 5000)
            else:
                self.assertEqual(str(conn.execute(text("SHOW timezone")).scalar()).upper(), "UTC")

        db = SessionLocal()
        try:
            db.add(PortalUserAccess(id_user=999999, username_nid="GHOST_FK", reservasi_role="viewer"))
            with self.assertRaises(IntegrityError):
                db.flush()
            db.rollback()
        finally:
            db.close()

    # ------------------------------------------------------------------
    # 4. Soft-Delete Kepatuhan: Sertifikasi, Pelatihan, & User
    # ------------------------------------------------------------------
    def test_04_soft_delete_preserves_riwayat_email_log_and_dokumen(self):
        from config.database import SessionLocal
        from models import Sertifikasi, RiwayatSertifikasi, LogNotifikasiEmail, Dokumen, Pelatihan, Pegawai, User

        # Buat sertifikasi baru + PDF + perpanjangan + log email
        r_create = client.post(
            "/api/sertifikasi",
            headers=self.admin_hdr,
            json={
                "id_pegawai": 4,
                "id_jenis_sertifikasi": 1,
                "nomor_sertifikat": "W3-SOFTDEL-001",
                "judul_sertifikasi": "Sertifikasi Uji Soft Delete Wave 3",
                "tahun_sertifikasi": 2023,
                "tgl_terbit": "2023-01-10",
            },
        )
        self.assertIn(r_create.status_code, (200, 201), r_create.text)
        sid = r_create.json()["data"]["id_sertifikasi"]

        pdf_bytes = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
        r_pdf = client.post(
            f"/api/sertifikasi/{sid}/upload-pdf",
            headers=self.admin_hdr,
            files={"file": ("w3_test.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(r_pdf.status_code, 200, r_pdf.text)

        r_ren = client.post(
            f"/api/sertifikasi/{sid}/renew",
            headers=self.admin_hdr,
            json={
                "nomor_sertifikat_baru": "W3-SOFTDEL-002",
                "tahun_sertifikasi_baru": 2026,
                "tgl_terbit_baru": "2026-01-10",
            },
        )
        self.assertEqual(r_ren.status_code, 200, r_ren.text)

        db = SessionLocal()
        try:
            db.add(LogNotifikasiEmail(
                id_sertifikasi=sid,
                id_pegawai=4,
                email_tujuan="budi.santoso@plnnusantarapower.co.id",
                tipe_pengingat="H-30",
                status_kirim="SENT",
                periode_key="2029-01-10|H30|W0",
            ))
            db.commit()
        finally:
            db.close()

        # Soft-delete sertifikasi
        r_del = client.delete(f"/api/sertifikasi/{sid}", headers=self.admin_hdr)
        self.assertEqual(r_del.status_code, 200, r_del.text)

        # Tidak muncul lagi di daftar aktif
        r_list = client.get("/api/sertifikasi?q=W3-SOFTDEL-002", headers=self.admin_hdr)
        self.assertEqual(r_list.json()["total"], 0)

        # Riwayat, LogNotifikasiEmail, & Dokumen tetap utuh di DB!
        db = SessionLocal()
        try:
            s_row = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == sid).first()
            self.assertIsNotNone(s_row)
            self.assertIsNotNone(s_row.deleted_at)
            self.assertGreaterEqual(db.query(RiwayatSertifikasi).filter(RiwayatSertifikasi.id_sertifikasi_asal == sid).count(), 1)
            self.assertGreaterEqual(db.query(LogNotifikasiEmail).filter(LogNotifikasiEmail.id_sertifikasi == sid).count(), 1)
            self.assertGreaterEqual(db.query(Dokumen).filter(Dokumen.kategori == "sertifikasi", Dokumen.ref_id == sid).count(), 1)
        finally:
            db.close()

        # Soft-delete pelatihan mempertahankan Dokumen
        r_pel = client.post(
            "/api/pelatihan",
            headers=self.admin_hdr,
            json={
                "id_pegawai": 4,
                "judul_pelatihan": "Pelatihan Uji Soft Delete Wave 3",
                "penyelenggara": "TDC",
                "tahun_pelaksanaan": 2026,
                "tgl_mulai": "2026-02-01",
                "tgl_selesai": "2026-02-03",
            },
        )
        self.assertIn(r_pel.status_code, (200, 201), r_pel.text)
        pid = r_pel.json()["data"]["id_pelatihan"]
        r_ppdf = client.post(
            f"/api/pelatihan/{pid}/upload-pdf",
            headers=self.admin_hdr,
            files={"file": ("pel_w3.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(r_ppdf.status_code, 200, r_ppdf.text)
        self.assertEqual(client.delete(f"/api/pelatihan/{pid}", headers=self.admin_hdr).status_code, 200)
        self.assertEqual(client.get("/api/pelatihan?q=Pelatihan+Uji+Soft+Delete+Wave+3", headers=self.admin_hdr).json()["total"], 0)

        db = SessionLocal()
        try:
            p_row = db.query(Pelatihan).filter(Pelatihan.id_pelatihan == pid).first()
            self.assertIsNotNone(p_row.deleted_at)
            self.assertGreaterEqual(db.query(Dokumen).filter(Dokumen.kategori == "pelatihan", Dokumen.ref_id == pid).count(), 1)
        finally:
            db.close()

        # Soft-delete user: buat pegawai & user baru, login, soft-delete, cek token & login ditolak 401
        r_peg = client.post(
            "/api/pegawai",
            headers=self.admin_hdr,
            json={
                "nid": "9988776W",
                "nama_lengkap": "User Uji Soft Delete",
                "id_jabatan": 2,
                "email_korporat": "user.softdel.w3@plnnusantarapower.co.id",
                "unit_kerja": "Divisi TDC",
            },
        )
        self.assertEqual(r_peg.status_code, 201, r_peg.text)
        r_u = client.post(
            "/api/users",
            headers=self.admin_hdr,
            json={"nid": "9988776W", "role": "viewer", "password": "StrongPassW3!99"},
        )
        self.assertEqual(r_u.status_code, 201, r_u.text)
        u_hdr = _login_headers("9988776W", "StrongPassW3!99")

        r_udel = client.delete("/api/users/9988776W", headers=self.admin_hdr)
        self.assertEqual(r_udel.status_code, 200, r_udel.text)
        self.assertTrue(r_udel.json().get("soft_delete"))
        # Token lama langsung ditolak 401 & login ulang ditolak 401
        self.assertEqual(client.get("/api/auth/me", headers=u_hdr).status_code, 401)
        self.assertEqual(
            client.post("/api/auth/login", json={"username_nid": "9988776W", "password": "StrongPassW3!99"}).status_code,
            401,
        )
        db = SessionLocal()
        try:
            u_row = db.query(User).filter(User.username_nid == "9988776W").first()
            self.assertIsNotNone(u_row)
            self.assertIsNotNone(u_row.deleted_at)
            self.assertEqual(u_row.is_active, 0)
        finally:
            db.close()

    # ------------------------------------------------------------------
    # 5. Audit Trail Lengkap, Indexed `modul` (0x ILIKE) & Admin-Only `ip`
    # ------------------------------------------------------------------
    def test_05_audit_trail_indexed_modul_ip_and_auth_room_events(self):
        from services import audit_service

        # Pastikan _apply_modul_filter bebas pemanggilan .ilike(
        src = inspect.getsource(audit_service._apply_modul_filter)
        self.assertNotIn(".ilike(", src.lower(), "_apply_modul_filter tidak boleh memakai .ilike( lagi")

        # Trigger LOGIN_GAGAL + CRUD room + LOGOUT
        client.post("/api/auth/login", json={"username_nid": "8810001A", "password": "salah-banget-99"})
        r_rm = client.post(
            "/api/room/save",
            headers=self.admin_hdr,
            json={"room_nama": "Ruang Audit Wave 3", "room_kapasitas": "15"},
        )
        self.assertEqual(r_rm.status_code, 200, r_rm.text)
        rid = r_rm.json()["data"]["room_id"]
        self.assertEqual(
            client.put(f"/api/room/update/{rid}", headers=self.admin_hdr, json={"room_nama": "Ruang Audit Wave 3 Updated"}).status_code,
            200,
        )
        self.assertEqual(client.delete(f"/api/room/delete/{rid}", headers=self.admin_hdr).status_code, 200)

        # Cek modul=reservasi menampilkan SIMPAN_RUANG, UBAH_RUANG, HAPUS_RUANG & Admin mendapat field ip
        r_res_aud = client.get("/api/audit-log?modul=reservasi&page_size=50", headers=self.admin_hdr)
        self.assertEqual(r_res_aud.status_code, 200)
        rows_res = r_res_aud.json()["data"]
        aksi_res = {r["aksi"] for r in rows_res}
        self.assertTrue({"SIMPAN_RUANG", "UBAH_RUANG", "HAPUS_RUANG"}.issubset(aksi_res), aksi_res)
        for row in rows_res:
            self.assertEqual(row["modul"], "reservasi")
            self.assertIn("ip", row)

        # Cek LOGIN_SUKSES & LOGIN_GAGAL tercatat di modul=sertifikasi
        r_auth_aud = client.get("/api/audit-log?modul=sertifikasi&page_size=100", headers=self.admin_hdr)
        aksi_auth = {r["aksi"] for r in r_auth_aud.json()["data"]}
        self.assertIn("LOGIN_SUKSES", aksi_auth)
        self.assertIn("LOGIN_GAGAL", aksi_auth)

        # Staff mengakses /aktivitas-pengguna -> IP wajib ter-redaksi (None)
        r_staff_aud = client.get("/api/audit-log/aktivitas-pengguna?page_size=20", headers=self.staff_hdr)
        self.assertEqual(r_staff_aud.status_code, 200)
        for row in r_staff_aud.json()["data"]:
            self.assertIsNone(row.get("ip"))

    # ------------------------------------------------------------------
    # 6. Generator `agenda_kode` Unik & DB UNIQUE Enforcement
    # ------------------------------------------------------------------
    def test_06_unique_agenda_kode_generator_and_db_constraint(self):
        from config.database import SessionLocal
        from models.tdc_reservasi import Agenda

        r1 = client.post(
            "/api/agenda/save",
            headers=self.admin_hdr,
            json={
                "agenda_nama": "Rapat Uji Unik 1",
                "agenda_tempat": "9",
                "tgl_agenda": "2027-06-10",
                "tgl_selesai": "2027-06-10",
                "waktu": "09:00",
                "waktu_selesai": "11:00",
                "agenda_pic_nama": "PIC Satu",
                "agenda_pic_email": "pic1@plnnusantarapower.co.id",
            },
        )
        self.assertEqual(r1.status_code, 200, r1.text)
        kode1 = r1.json()["data"]["agenda_kode"]
        self.assertRegex(kode1, r"^REV-\d{8}-[0-9A-F]{6}$")

        # Cek room_id FK terisi & duplikasi agenda_kode ditolak DB UNIQUE
        db = SessionLocal()
        try:
            ag1 = db.query(Agenda).filter(Agenda.agenda_kode == kode1).first()
            self.assertIsNotNone(ag1)
            self.assertEqual(ag1.room_id, 9)

            dup = Agenda(
                agenda_kode=kode1,
                agenda_nama="Duplikat Kode",
                agenda_tempat="10",
                room_id=10,
                tgl_agenda="2027-06-11",
                tgl_selesai="2027-06-11",
                waktu="09:00",
                waktu_selesai="10:00",
                user_id=1,
            )
            db.add(dup)
            with self.assertRaises(IntegrityError):
                db.flush()
            db.rollback()
        finally:
            db.close()

    # ------------------------------------------------------------------
    # 7. Sync NID -> User/PortalUserAccess, Ref-Check, Jadwal Gate & Import Clean
    # ------------------------------------------------------------------
    def test_07_nid_sync_doc_ref_check_jadwal_gate_and_clean_import(self):
        from config.database import SessionLocal
        from models import User, Dokumen, SertifikatEksternal, JadwalPelatihanMingguan
        from models.tdc_reservasi import PortalUserAccess
        from services.dokumen_service import _doc_still_referenced
        from controllers.sertifikasi_controller import _ensure_jadwal_mingguan_table_and_seed

        # 1. Buat pegawai + akun lalu ubah NID pegawai -> User.username_nid & PortalUserAccess ikut sinkron
        r_p = client.post(
            "/api/pegawai",
            headers=self.admin_hdr,
            json={
                "nid": "9911223A",
                "nama_lengkap": "Pegawai Sync NID",
                "id_jabatan": 2,
                "email_korporat": "sync.nid.w3@plnnusantarapower.co.id",
                "unit_kerja": "TDC",
            },
        )
        self.assertEqual(r_p.status_code, 201, r_p.text)
        pid = r_p.json()["data"]["id_pegawai"]
        r_u = client.post(
            "/api/users",
            headers=self.admin_hdr,
            json={"nid": "9911223A", "role": "viewer", "password": "SyncPassW3!12"},
        )
        self.assertEqual(r_u.status_code, 201, r_u.text)
        uid = r_u.json()["data"]["id_user"]

        db = SessionLocal()
        try:
            db.add(PortalUserAccess(id_user=uid, username_nid="9911223A", reservasi_role="viewer"))
            db.commit()
        finally:
            db.close()

        r_upd = client.put(f"/api/pegawai/{pid}", headers=self.admin_hdr, json={"nid": "9911223B"})
        self.assertEqual(r_upd.status_code, 200, r_upd.text)

        db = SessionLocal()
        try:
            u_sync = db.query(User).filter(User.id_user == uid).first()
            pua_sync = db.query(PortalUserAccess).filter(PortalUserAccess.id_user == uid).first()
            self.assertEqual(u_sync.username_nid, "9911223B")
            self.assertEqual(pua_sync.username_nid, "9911223B")

            # 2. _doc_still_referenced mengecek SertifikatEksternal
            from sqlalchemy import func
            from models import Sertifikasi, RiwayatSertifikasi, Pelatihan

            max_used_doc_id = max(
                int(db.query(func.coalesce(func.max(Dokumen.id_dokumen), 0)).scalar() or 0),
                int(db.query(func.coalesce(func.max(Sertifikasi.id_dokumen), 0)).scalar() or 0),
                int(db.query(func.coalesce(func.max(RiwayatSertifikasi.id_dokumen), 0)).scalar() or 0),
                int(db.query(func.coalesce(func.max(Pelatihan.id_dokumen), 0)).scalar() or 0),
                int(db.query(func.coalesce(func.max(SertifikatEksternal.id_dokumen), 0)).scalar() or 0),
            )
            doc = Dokumen(
                id_dokumen=max_used_doc_id + 100,
                kategori="sertifikat_eksternal",
                ref_id=1,
                file_name="ext_ref.pdf",
                mime_type="application/pdf",
                isi=b"%PDF-1.4\n%%EOF",
                ukuran=14,
                sha256="a" * 64,
            )
            db.add(doc)
            db.flush()
            ext = SertifikatEksternal(
                nomor_sertifikat="EXT-REF-W3-001",
                nama_peserta="Peserta Ref",
                instansi="PT Mitra",
                judul_pelatihan="Training Ref",
                tgl_terbit=date(2026, 5, 1),
                id_dokumen=doc.id_dokumen,
            )
            db.add(ext)
            db.flush()
            self.assertTrue(_doc_still_referenced(db, doc.id_dokumen))
            self.assertFalse(_doc_still_referenced(db, doc.id_dokumen, except_table="sertifikat_eksternal", except_id=ext.id_sertifikat_eksternal))
            db.rollback()

            # 3. _ensure_jadwal_mingguan_table_and_seed tidak menyisipkan demo pada APP_ENV=production
            db.query(JadwalPelatihanMingguan).delete()
            db.commit()
            old_env = os.environ.get("APP_ENV")
            try:
                os.environ["APP_ENV"] = "production"
                _ensure_jadwal_mingguan_table_and_seed(db)
                self.assertEqual(db.query(JadwalPelatihanMingguan).count(), 0)
            finally:
                if old_env is None:
                    os.environ.pop("APP_ENV", None)
                else:
                    os.environ["APP_ENV"] = old_env
        finally:
            db.close()

        # 4. import_service.py bebas cabang hardcode fixture uji
        import services.import_service as imp_mod
        imp_src = inspect.getsource(imp_mod)
        for bad_tok in ("Email Bentrok", "Pemilik Email Bentrok", "JBT-ZZZ", "JBT-TIDAK-ADA", "TIDAK-ADA"):
            self.assertNotIn(bad_tok, imp_src, f"Token fixture uji masih ada di import_service.py: {bad_tok}")


if __name__ == "__main__":
    unittest.main()
