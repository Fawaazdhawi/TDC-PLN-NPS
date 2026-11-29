# ============================================================================
# KATEGORI        : TESTING - WAVE 10 FASE 6 (CONTROLLED DATABASE RESTORE & DR)
# FUNGSI          : Menguji feature flag ALLOW_WEB_DB_RESTORE, step-up password,
#                   anti-gzip-bomb, immutability audit, rollback atomik, dan CLI dry-run.
# CARI            : [CARI: test wave 10 restore, ALLOW_WEB_DB_RESTORE, anti-gzip-bomb, rollback atomik, CLI DR]
# TITIK UBAH UTAMA: _login_headers, _gzip_json, TestWave10Restore
# ============================================================================

"""
Test Suite Wave 10 (Fase 6 — Controlled Database Restore + CLI Disaster Recovery):
1. RBAC & Feature Flag ALLOW_WEB_DB_RESTORE (nonaktif default di strict env, 403 saat 0)
2. Step-up password (403), frasa konfirmasi ("PULIHKAN DATABASE"), single-use token, sha256 match
3. Anti-gzip-bomb & validasi struktur schema/allowlist
4. Immutability audit_log & login_attempt + perlindungan [REDACTED] / enc:v1: / [BINARY_OMITTED] + XSS _clean_page_body
5. Atomisitas transaksi (rollback penuh saat SQLAlchemyError di tengah proses)
6. Round-trip penuh Monitoring (.json.gz) & Reservasi (.json) + CLI restore_snapshot.py --dry-run
"""

import gzip
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import tests._isolated_env  # noqa: F401,E402

import main  # noqa: F401,E402
from config.database import SessionLocal  # noqa: E402
from config.settings import settings  # noqa: E402
from models import AuditLog, Dokumen, KodeJabatan, LoginAttempt, MasterJenisSertifikasi, Pegawai, Sertifikasi, User  # noqa: E402
from models.tdc_reservasi import Agenda, Page, Room, Setting  # noqa: E402
from services import backup_monitoring_service, restore_service  # noqa: E402
from services.crypto_service import encrypt_secret  # noqa: E402
from services.state_backend import get_state_backend  # noqa: E402

client = TestClient(main.app)


def _login_headers(nid: str, pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _gzip_json(obj: dict) -> bytes:
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb") as gz:
        gz.write(json.dumps(obj).encode("utf-8"))
    return buf.getvalue()


# Suite pengujian 8 lapis pengaman restore DB web dan CLI disaster recovery
class TestWave10Restore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        get_state_backend().delete_prefix("rl:")
        cls.admin_hdr = _login_headers("8810001A")
        cls.staff_hdr = _login_headers("9210002B")
        cls.viewer_hdr = _login_headers("9510004D")

    def tearDown(self):
        os.environ.pop("ALLOW_WEB_DB_RESTORE", None)

    def test_01_rbac_and_feature_flag_gates(self):
        sample_res = json.dumps({"schema": "reservasi", "rooms": []}).encode("utf-8")
        sample_mon = _gzip_json({"meta": {"schema": "public"}, "tables": {"kode_jabatan": []}})

        for ep, fname, raw in (
            ("/api/backup/restore/preview", "snap.json", sample_res),
            ("/api/admin/backups/restore/preview", "snap.json.gz", sample_mon),
        ):
            r_anon = client.post(ep, files={"file": (fname, raw, "application/octet-stream")})
            self.assertEqual(r_anon.status_code, 401, ep)
            r_view = client.post(ep, headers=self.viewer_hdr, files={"file": (fname, raw, "application/octet-stream")})
            self.assertEqual(r_view.status_code, 403, ep)
            r_staff = client.post(ep, headers=self.staff_hdr, files={"file": (fname, raw, "application/octet-stream")})
            self.assertEqual(r_staff.status_code, 403, ep)

        os.environ["ALLOW_WEB_DB_RESTORE"] = "0"
        self.assertFalse(settings.allow_web_db_restore)
        r_flag_res = client.post(
            "/api/backup/restore/preview",
            headers=self.admin_hdr,
            files={"file": ("snap.json", sample_res, "application/json")},
        )
        self.assertEqual(r_flag_res.status_code, 403)
        r_flag_mon = client.post(
            "/api/admin/backups/restore/preview",
            headers=self.admin_hdr,
            files={"file": ("snap.json.gz", sample_mon, "application/gzip")},
        )
        self.assertEqual(r_flag_mon.status_code, 403)
        self.assertFalse(client.get("/api/backup", headers=self.admin_hdr).json()["restore_enabled"])
        self.assertFalse(client.get("/api/admin/backups", headers=self.admin_hdr).json()["restore_enabled"])

        # Di strict env (production) default OFF jika env flag tidak diset
        os.environ.pop("ALLOW_WEB_DB_RESTORE", None)
        with patch.dict(os.environ, {"APP_ENV": "production"}, clear=False):
            os.environ.pop("ALLOW_WEB_DB_RESTORE", None)
            self.assertFalse(settings.allow_web_db_restore)

    def test_02_step_up_password_confirmation_and_single_use_token(self):
        snap_res = json.dumps({"schema": "reservasi", "rooms": []}).encode("utf-8")
        r_prev = client.post(
            "/api/backup/restore/preview",
            headers=self.admin_hdr,
            files={"file": ("snap.json", snap_res, "application/json")},
        )
        self.assertEqual(r_prev.status_code, 200, r_prev.text)
        tok = r_prev.json()["data"]["preview_token"]

        # Konfirmasi salah -> 400
        r_bad_conf = client.post(
            "/api/backup/restore/execute",
            headers=self.admin_hdr,
            files={"file": ("snap.json", snap_res, "application/json")},
            data={"preview_token": tok, "password": "pln12345", "konfirmasi": "SALAH"},
        )
        self.assertEqual(r_bad_conf.status_code, 400)

        # Password step-up salah -> 403 (bukan 401 agar UI tidak auto-logout)
        r_bad_pw = client.post(
            "/api/backup/restore/execute",
            headers=self.admin_hdr,
            files={"file": ("snap.json", snap_res, "application/json")},
            data={"preview_token": tok, "password": "wrong_password", "konfirmasi": "PULIHKAN DATABASE"},
        )
        self.assertEqual(r_bad_pw.status_code, 403)

        # File diubah setelah preview -> sha256 mismatch -> 400
        tampered = json.dumps({"schema": "reservasi", "rooms": [{"room_id": 999, "room_nama": "X"}]}).encode("utf-8")
        r_tamper = client.post(
            "/api/backup/restore/execute",
            headers=self.admin_hdr,
            files={"file": ("snap.json", tampered, "application/json")},
            data={"preview_token": tok, "password": "pln12345", "konfirmasi": "PULIHKAN DATABASE"},
        )
        self.assertEqual(r_tamper.status_code, 400)

        # Token telah terpakai oleh pop_json pada check sebelumnya -> reuse ditolak 400
        r_reuse = client.post(
            "/api/backup/restore/execute",
            headers=self.admin_hdr,
            files={"file": ("snap.json", snap_res, "application/json")},
            data={"preview_token": tok, "password": "pln12345", "konfirmasi": "PULIHKAN DATABASE"},
        )
        self.assertEqual(r_reuse.status_code, 400)

    def test_03_gzip_bomb_and_invalid_payload_rejected(self):
        # 2.5 MB spasi -> terkompresi sangat kecil (< 5 KB), rasio > 500x -> ditolak 400/413
        bomb_json = b'{"meta":{"schema":"public"},"tables":{"kode_jabatan":[]}}' + (b" " * (2 * 1024 * 1024))
        buf = io.BytesIO()
        with gzip.GzipFile(fileobj=buf, mode="wb") as gz:
            gz.write(bomb_json)
        bomb_gz = buf.getvalue()
        self.assertLess(len(bomb_gz), 30 * 1024)

        r_bomb = client.post(
            "/api/admin/backups/restore/preview",
            headers=self.admin_hdr,
            files={"file": ("bomb.json.gz", bomb_gz, "application/gzip")},
        )
        self.assertIn(r_bomb.status_code, (400, 413), r_bomb.text)

        # Unknown table di Monitoring snapshot
        bad_tbl_gz = _gzip_json({"meta": {"schema": "public"}, "tables": {"drop_me_evil": []}})
        r_bad_tbl = client.post(
            "/api/admin/backups/restore/preview",
            headers=self.admin_hdr,
            files={"file": ("bad.json.gz", bad_tbl_gz, "application/gzip")},
        )
        self.assertEqual(r_bad_tbl.status_code, 400)

        # Unknown schema di Reservasi snapshot
        bad_res = json.dumps({"schema": "other", "rooms": []}).encode("utf-8")
        r_bad_res = client.post(
            "/api/backup/restore/preview",
            headers=self.admin_hdr,
            files={"file": ("bad.json", bad_res, "application/json")},
        )
        self.assertEqual(r_bad_res.status_code, 400)

    def test_04_audit_immutability_redacted_secrets_binary_and_xss_protection(self):
        with SessionLocal() as db:
            jab = db.query(KodeJabatan).first()
            assert jab is not None
            peg = Pegawai(
                nid="7710999Z",
                nama_lengkap="Pegawai Uji Restore",
                id_jabatan=jab.id_jabatan,
                email_korporat="uji.restore999@plnnusantarapower.co.id",
                unit_kerja="TDC",
                status_aktif=1,
            )
            db.add(peg)
            db.flush()

            doc = Dokumen(
                kategori="sertifikasi",
                ref_id=999,
                id_pegawai=peg.id_pegawai,
                file_name="uji_restore.pdf",
                mime_type="application/pdf",
                isi=b"%PDF-1.4\n%restore-binary-keep\n",
                ukuran=28,
                sha256="a" * 64,
            )
            db.add(doc)

            enc_secret = encrypt_secret("rahasia_smtp_super_aman")
            s_row = db.query(Setting).filter_by(setting_variable="smtp_password").first()
            if s_row:
                s_row.setting_value = enc_secret
            else:
                db.add(Setting(setting_group="email", setting_variable="smtp_password", setting_value=enc_secret))

            db.commit()
            peg_id = peg.id_pegawai
            doc_id = doc.id_dokumen
            admin_row = db.query(User).filter_by(username_nid="8810001A").first()
            orig_admin_hash = admin_row.password_hash
            orig_audit_count = db.query(AuditLog).count()
            orig_login_attempt_count = db.query(LoginAttempt).count()

        # Buat snapshot Monitoring meta-only (users.password_hash == "[REDACTED]", dokumen.isi == "[BINARY_OMITTED]")
        with SessionLocal() as db:
            b_info = backup_monitoring_service.create_monitoring_backup(db, created_by="TEST", include_pdfs=False)
            b_path = backup_monitoring_service.resolve_backup_path(b_info["filename"])
        with gzip.open(b_path, "rb") as gz:
            mon_obj = json.loads(gz.read().decode("utf-8"))

        # Sisipkan user baru ber-password [REDACTED] + audit_log palsu yang harus diabaikan
        mon_obj["tables"]["users"].append({
            "id_user": 99988,
            "id_pegawai": peg_id,
            "username_nid": "7710999Z",
            "password_hash": "[REDACTED]",
            "role": "admin",
            "is_active": 1,
        })
        mon_obj["tables"]["audit_log"].append({
            "id_audit": 1,
            "aksi": "TAMPERED_AUDIT",
            "entitas": "Evil",
            "rincian": "Harus diabaikan",
        })
        mon_gz = _gzip_json(mon_obj)

        r_prev_mon = client.post(
            "/api/admin/backups/restore/preview",
            headers=self.admin_hdr,
            files={"file": ("mon.json.gz", mon_gz, "application/gzip")},
        )
        self.assertEqual(r_prev_mon.status_code, 200, r_prev_mon.text)
        tok_mon = r_prev_mon.json()["preview_token"]
        r_exec_mon = client.post(
            "/api/admin/backups/restore/execute",
            headers=self.admin_hdr,
            files={"file": ("mon.json.gz", mon_gz, "application/gzip")},
            data={"preview_token": tok_mon, "password": "pln12345", "konfirmasi": "PULIHKAN DATABASE"},
        )
        self.assertEqual(r_exec_mon.status_code, 200, r_exec_mon.text)

        # Sekarang buat snapshot Reservasi ber-XSS di pages dan smtp_password "" (teredaksi)
        res_snap = {
            "schema": "reservasi",
            "settings": [{"setting_group": "email", "setting_variable": "smtp_password", "setting_value": ""}],
            "pages": [{"slug": "uji-restore-xss", "page_title": "Halaman Uji", "page_body": '<p>Aman</p><script>alert(1)</script><img src="javascript:alert(1)">', "active": 1}],
        }
        res_bytes = json.dumps(res_snap).encode("utf-8")
        r_prev_res = client.post(
            "/api/backup/restore/preview",
            headers=self.admin_hdr,
            files={"file": ("res.json", res_bytes, "application/json")},
        )
        self.assertEqual(r_prev_res.status_code, 200, r_prev_res.text)
        tok_res = r_prev_res.json()["data"]["preview_token"]
        r_exec_res = client.post(
            "/api/backup/restore/execute",
            headers=self.admin_hdr,
            files={"file": ("res.json", res_bytes, "application/json")},
            data={"preview_token": tok_res, "password": "pln12345", "konfirmasi": "PULIHKAN DATABASE"},
        )
        self.assertEqual(r_exec_res.status_code, 200, r_exec_res.text)

        with SessionLocal() as db:
            # 1. Admin hash utuh
            admin_after = db.query(User).filter_by(username_nid="8810001A").first()
            self.assertEqual(admin_after.password_hash, orig_admin_hash)

            # 2. User baru dari backup redacted nonaktif & hash terkunci
            new_u = db.query(User).filter_by(username_nid="7710999Z").first()
            self.assertIsNotNone(new_u)
            self.assertEqual(new_u.is_active, 0)
            self.assertTrue(new_u.password_hash.startswith("!LOCKED_"))

            # 3. Dokumen.isi tidak tertimpa [BINARY_OMITTED]
            doc_after = db.query(Dokumen).filter_by(id_dokumen=doc_id).first()
            self.assertEqual(doc_after.isi, b"%PDF-1.4\n%restore-binary-keep\n")

            # 4. audit_log lama tidak tertimpa & hanya bertambah log RESTORE_DATABASE_*
            self.assertEqual(db.query(AuditLog).filter_by(aksi="TAMPERED_AUDIT").count(), 0)
            self.assertGreaterEqual(db.query(AuditLog).count(), orig_audit_count + 2)
            self.assertEqual(db.query(LoginAttempt).count(), orig_login_attempt_count)

            # 5. smtp_password terenkripsi di reservasi.settings utuh
            s_after = db.query(Setting).filter_by(setting_variable="smtp_password").first()
            self.assertEqual(s_after.setting_value, enc_secret)

            # 6. XSS di pages dibersihkan oleh _clean_page_body()
            p_after = db.query(Page).filter_by(slug="uji-restore-xss").first()
            self.assertIsNotNone(p_after)
            self.assertIn("<p>Aman</p>", p_after.page_body)
            self.assertNotIn("<script>", p_after.page_body)
            self.assertNotIn("javascript:", p_after.page_body)

        # User redacted baru tidak bisa login
        r_bad_login = client.post("/api/auth/login", json={"username_nid": "7710999Z", "password": "[REDACTED]"})
        self.assertIn(r_bad_login.status_code, (401, 403))

    def test_05_transaction_atomicity_rollback(self):
        snap = {
            "schema": "reservasi",
            "rooms": [{"room_id": 8801, "room_nama": "Ruang Atomik Rollback", "room_kapasitas": "20"}],
            "agendas": [{"agenda_id": 8801, "agenda_kode": "RES-RB-01", "agenda_nama": "Agenda Rollback", "agenda_tempat": "8801", "tgl_agenda": "2026-12-01", "user_id": 1}],
        }
        snap_bytes = json.dumps(snap).encode("utf-8")
        r_prev = client.post(
            "/api/backup/restore/preview",
            headers=self.admin_hdr,
            files={"file": ("rb.json", snap_bytes, "application/json")},
        )
        tok = r_prev.json()["data"]["preview_token"]

        orig_upsert = restore_service._upsert_table_rows
        call_count = {"n": 0}

        def failing_upsert(*args, **kwargs):
            call_count["n"] += 1
            if call_count["n"] == 2:
                raise SQLAlchemyError("Simulated mid-restore DB failure")
            return orig_upsert(*args, **kwargs)

        with patch.object(restore_service, "_upsert_table_rows", side_effect=failing_upsert):
            r_exec = client.post(
                "/api/backup/restore/execute",
                headers=self.admin_hdr,
                files={"file": ("rb.json", snap_bytes, "application/json")},
                data={"preview_token": tok, "password": "pln12345", "konfirmasi": "PULIHKAN DATABASE"},
            )
            self.assertEqual(r_exec.status_code, 400)

        with SessionLocal() as db:
            self.assertIsNone(db.query(Room).filter_by(room_id=8801).first())
            self.assertIsNone(db.query(Agenda).filter_by(agenda_id=8801).first())

    def test_06_full_round_trip_monitoring_reservasi_and_cli_dry_run(self):
        # 1. Buat data operasional baru di Monitoring & Reservasi
        with SessionLocal() as db:
            jab = db.query(KodeJabatan).first()
            mst = db.query(MasterJenisSertifikasi).first()
            peg = Pegawai(
                nid="6610777Q",
                nama_lengkap="Round Trip Pegawai",
                id_jabatan=jab.id_jabatan,
                email_korporat="roundtrip777@plnnusantarapower.co.id",
                unit_kerja="TDC",
                status_aktif=1,
            )
            db.add(peg)
            db.flush()
            sert = Sertifikasi(
                id_pegawai=peg.id_pegawai,
                id_jenis_sertifikasi=mst.id_jenis_sertifikasi,
                nomor_sertifikat="RT-2026-001",
                judul_sertifikasi="Sertifikasi Round Trip",
                tahun_sertifikasi=2026,
                tgl_terbit=date(2026, 1, 10),
                tgl_expired=date(2029, 1, 10),
                status_masa_berlaku="AKTIF",
            )
            db.add(sert)
            room = Room(room_nama="Ruang Round Trip 99", room_kapasitas="25")
            db.add(room)
            db.flush()
            ag = Agenda(
                agenda_kode="RES-RT-99",
                agenda_nama="Agenda Round Trip",
                agenda_tempat=str(room.room_id),
                room_id=room.room_id,
                tgl_agenda="2026-12-15",
                jenis_agenda=1,
                user_id=1,
            )
            db.add(ag)
            db.commit()
            peg_id, sert_id = peg.id_pegawai, sert.id_sertifikasi
            room_id, ag_id = room.room_id, ag.agenda_id

        # 2. Export snapshot Monitoring (.json.gz) & Reservasi (.json)
        with SessionLocal() as db:
            mon_info = backup_monitoring_service.create_monitoring_backup(db, created_by="RT", include_pdfs=False)
            with open(backup_monitoring_service.resolve_backup_path(mon_info["filename"]), "rb") as fh:
                mon_gz_bytes = fh.read()
        r_res_stream = client.post("/api/backup/run", headers=self.admin_hdr)
        self.assertEqual(r_res_stream.status_code, 200)
        res_json_bytes = r_res_stream.content

        # 3. Simulasikan kehilangan baris operasional
        with SessionLocal() as db:
            db.query(Sertifikasi).filter_by(id_sertifikasi=sert_id).delete()
            db.query(Pegawai).filter_by(id_pegawai=peg_id).delete()
            db.query(Agenda).filter_by(agenda_id=ag_id).delete()
            db.query(Room).filter_by(room_id=room_id).delete()
            db.commit()

        # 4. Dry-Run + Execute Monitoring
        r_pm = client.post(
            "/api/admin/backups/restore/preview",
            headers=self.admin_hdr,
            files={"file": ("rt.json.gz", mon_gz_bytes, "application/gzip")},
        )
        self.assertEqual(r_pm.status_code, 200, r_pm.text)
        self.assertGreaterEqual(r_pm.json()["totals"]["to_insert"], 2)
        r_em = client.post(
            "/api/admin/backups/restore/execute",
            headers=self.admin_hdr,
            files={"file": ("rt.json.gz", mon_gz_bytes, "application/gzip")},
            data={"preview_token": r_pm.json()["preview_token"], "password": "pln12345", "konfirmasi": "PULIHKAN DATABASE"},
        )
        self.assertEqual(r_em.status_code, 200, r_em.text)

        # 5. Dry-Run + Execute Reservasi
        r_pr = client.post(
            "/api/backup/restore/preview",
            headers=self.admin_hdr,
            files={"file": ("rt.json", res_json_bytes, "application/json")},
        )
        self.assertEqual(r_pr.status_code, 200, r_pr.text)
        self.assertGreaterEqual(r_pr.json()["data"]["totals"]["to_insert"], 2)
        r_er = client.post(
            "/api/backup/restore/execute",
            headers=self.admin_hdr,
            files={"file": ("rt.json", res_json_bytes, "application/json")},
            data={"preview_token": r_pr.json()["data"]["preview_token"], "password": "pln12345", "konfirmasi": "PULIHKAN DATABASE"},
        )
        self.assertEqual(r_er.status_code, 200, r_er.text)

        # 6. Verifikasi 100% pulih & insert record baru pasca-restore berhasil
        with SessionLocal() as db:
            self.assertIsNotNone(db.query(Pegawai).filter_by(nid="6610777Q").first())
            self.assertIsNotNone(db.query(Sertifikasi).filter_by(nomor_sertifikat="RT-2026-001").first())
            self.assertIsNotNone(db.query(Room).filter_by(room_id=room_id).first())
            self.assertIsNotNone(db.query(Agenda).filter_by(agenda_kode="RES-RT-99").first())
            new_room = Room(room_nama="Ruang Pasca Restore", room_kapasitas="12")
            db.add(new_room)
            db.commit()
            self.assertGreater(new_room.room_id, room_id)

        # 7. Uji CLI scripts/restore_snapshot.py --dry-run
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tf:
            tf.write(res_json_bytes)
            tmp_path = tf.name
        try:
            env = dict(os.environ)
            env["APP_ENV"] = "test"
            env["PLN_TESTING"] = "1"
            proc = subprocess.run(
                [sys.executable, os.path.join(ROOT, "scripts", "restore_snapshot.py"), "--scope", "reservasi", "--file", tmp_path, "--dry-run"],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("DRY-RUN PREVIEW RESTORE", proc.stdout)
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=2).result
    sys.exit(0 if result.wasSuccessful() else 1)
