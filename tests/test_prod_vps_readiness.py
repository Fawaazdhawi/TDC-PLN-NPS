# ============================================================================
# KATEGORI        : TESTING - KESIAPAN PRODUKSI VPS & BULK INGEST SKALA BESAR
# FUNGSI          : Menguji subpath CSP + Permissions-Policy camera=(self),
#                   allowlist email reservasi, anti-enumerasi request-account,
#                   reaktivasi soft-deleted user saat approve, backup/restore
#                   account_requests, dispatch storage presensi, CLI bulk ingest
#                   resumable + pre-kompresi >4MB, orphan GC, & Compose/Nginx.
# CARI            : [CARI: test prod readiness, test bulk ingest cli, test subpath csp, test orphan gc]
# TITIK UBAH UTAMA: TestProdVpsReadiness
# ============================================================================

import csv
import io
import json
import os
import sys
import tempfile
import time
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import tests._isolated_env  # noqa: F401, E402

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

import main  # noqa: E402
from config.database import SessionLocal, ensure_tables_and_seed  # noqa: E402
from config.timeutil import now_utc_naive  # noqa: E402
from models import AccountRequest, KodeJabatan, MasterJenisSertifikasi, Pegawai, Sertifikasi, User  # noqa: E402
from models.tdc_reservasi import PortalUserAccess, PresensiMedia  # noqa: E402
from services.auth_service import hash_password  # noqa: E402
from services.backup_monitoring_service import MONITORING_BACKUP_TABLES  # noqa: E402
from services.restore_service import MONITORING_RESTORE_ORDER  # noqa: E402
from services.storage_backend import reset_storage_backend  # noqa: E402


def _make_synthetic_pdf_bytes(num_pages: int = 1, noisy: bool = False, width: int = 1200, height: int = 1600) -> bytes:
    """Bangun PDF valid memakai PyMuPDF untuk menguji kompresi tanpa memotong halaman."""
    import pymupdf

    doc = pymupdf.open()
    for idx in range(num_pages):
        page = doc.new_page(width=595, height=842)
        if noisy:
            raw_pixels = os.urandom(width * height * 3)
            img = Image.frombytes("RGB", (width, height), raw_pixels)
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            page.insert_image(page.rect, stream=buf.getvalue())
        else:
            page.insert_text((72, 72), f"Sertifikat TDC Test Halaman {idx + 1}")
    out = doc.tobytes()
    doc.close()
    return out


class TestProdVpsReadiness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ensure_tables_and_seed()
        cls.client = TestClient(main.app)

    def _login(self, nid: str, password: str) -> str:
        r = self.client.post("/api/auth/login", json={"nid": nid, "password": password})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["access_token"]

    def test_01_subpath_security_headers_and_presensi_camera_policy(self):
        r_mon = self.client.get("/monitoring")
        self.assertEqual(r_mon.status_code, 200)
        self.assertEqual(r_mon.headers.get("permissions-policy"), "camera=(), microphone=(), geolocation=()")

        with mock.patch.dict(os.environ, {"APP_ROOT_PATH": "/dev"}):
            r_dev_mon = self.client.get("/dev/monitoring")
            self.assertEqual(r_dev_mon.status_code, 200)
            self.assertEqual(r_dev_mon.headers.get("cache-control"), "no-cache")
            csp_dev = r_dev_mon.headers.get("content-security-policy", "")
            self.assertIn("script-src 'self'", csp_dev)
            self.assertNotIn("'unsafe-eval'", csp_dev)

            r_dev_health = self.client.get("/dev/api/health")
            self.assertEqual(r_dev_health.status_code, 200)
            self.assertEqual(r_dev_health.headers.get("cache-control"), "no-store")
            self.assertIn("default-src 'none'", r_dev_health.headers.get("content-security-policy", ""))

            r_dev_pres = self.client.get("/dev/presensi/token-tidak-ada")
            self.assertIn(r_dev_pres.status_code, (200, 404))
            self.assertEqual(
                r_dev_pres.headers.get("permissions-policy"),
                "camera=(self), microphone=(), geolocation=()",
            )

        r_v1 = self.client.get("/api/v1/health")
        self.assertEqual(r_v1.status_code, 200)
        self.assertEqual(r_v1.headers.get("cache-control"), "no-store")

        r_pres = self.client.get("/presensi/token-tidak-ada")
        self.assertIn(r_pres.status_code, (200, 404))
        self.assertEqual(
            r_pres.headers.get("permissions-policy"),
            "camera=(self), microphone=(), geolocation=()",
        )

    def test_02_reservasi_email_allowlist_guard(self):
        from services.reservasi.email_service import send_email_message

        with mock.patch.dict(os.environ, {"EMAIL_RECIPIENT_ALLOWLIST": "tester@pln-npservices.com"}):
            with mock.patch("services.reservasi.email_service.get_smtp_config") as mock_cfg:
                ok, msg = send_email_message(
                    to_email="pegawai.asli@pln-npservices.com",
                    subject="Uji Staging",
                    html_body="<p>Tes</p>",
                    jenis_email="test_allowlist",
                )
                self.assertFalse(ok)
                self.assertIn("EMAIL_RECIPIENT_ALLOWLIST", msg)
                mock_cfg.assert_not_called()

            with mock.patch(
                "services.reservasi.email_service.get_smtp_config",
                return_value={
                    "mock_mode": True,
                    "from_name": "TDC",
                    "from_email": "tdc@pln-npservices.com",
                    "host": "localhost",
                    "port": 587,
                    "user": "",
                    "password": "",
                    "use_tls": True,
                    "use_ssl": False,
                },
            ):
                ok_mix, _ = send_email_message(
                    to_email=["pegawai.asli@pln-npservices.com", "tester@pln-npservices.com"],
                    subject="Uji Mixed",
                    html_body="<p>Tes</p>",
                    jenis_email="test_allowlist",
                )
                self.assertTrue(ok_mix)

    def test_03_account_request_anti_enumeration_and_soft_delete_reactivation(self):
        suf = uuid.uuid4().hex[:4].upper()
        nid_new = f"9977{suf}X"
        nid_alt = f"9977{suf}Y"
        nid_sd = f"9977{suf}Z"
        email_new = f"dina.{suf.lower()}@pln-npservices.com"
        email_ex = f"ex.{suf.lower()}@pln-npservices.com"
        email_reaktif = f"reaktif.{suf.lower()}@pln-npservices.com"

        payload_new = {
            "nid": nid_new,
            "fullname": "Dina Pengaju",
            "email": email_new,
            "unit_kerja": "Unit Gresik",
            "password": "StrongPass2026!",
        }
        r1 = self.client.post("/auth/request-account", json=payload_new)
        self.assertEqual(r1.status_code, 200, r1.text)
        self.assertTrue(r1.json()["status"])
        generic_msg = r1.json()["message"]

        # Duplikat NID pending -> pesan & status harus identik (anti-enumerasi)
        r_dup_nid = self.client.post("/auth/request-account", json=payload_new)
        self.assertEqual(r_dup_nid.status_code, 200)
        self.assertTrue(r_dup_nid.json()["status"])
        self.assertEqual(r_dup_nid.json()["message"], generic_msg)

        # Duplikat email pending dengan NID berbeda -> pesan & status harus identik
        r_dup_email = self.client.post(
            "/auth/request-account",
            json={**payload_new, "nid": nid_alt},
        )
        self.assertEqual(r_dup_email.status_code, 200)
        self.assertTrue(r_dup_email.json()["status"])
        self.assertEqual(r_dup_email.json()["message"], generic_msg)

        # NID sudah punya akun aktif -> pesan & status tetap identik
        r_existing_user = self.client.post(
            "/auth/request-account",
            json={**payload_new, "nid": "8810001A", "email": f"other.{suf.lower()}@pln-npservices.com"},
        )
        self.assertEqual(r_existing_user.status_code, 200)
        self.assertTrue(r_existing_user.json()["status"])
        self.assertEqual(r_existing_user.json()["message"], generic_msg)

        # Pastikan tidak ada baris duplikat tercipta di DB
        db = SessionLocal()
        try:
            cnt = db.query(AccountRequest).filter(AccountRequest.nid == nid_new).count()
            self.assertEqual(cnt, 1)

            # Siapkan pegawai & user soft-deleted + PortalUserAccess lama untuk uji reaktivasi saat approve
            jab = db.query(KodeJabatan).first()
            peg_sd = Pegawai(
                nid=nid_sd,
                nama_lengkap="Ex Pegawai",
                id_jabatan=jab.id_jabatan,
                email_korporat=email_ex,
                unit_kerja="Unit Lama",
                status_aktif=0,
                deleted_at=now_utc_naive(),
            )
            db.add(peg_sd)
            db.flush()
            u_sd = User(
                id_pegawai=peg_sd.id_pegawai,
                username_nid=nid_sd,
                password_hash=hash_password("OldPass123!"),
                role="viewer",
                is_active=0,
                deleted_at=now_utc_naive(),
            )
            db.add(u_sd)
            db.flush()
            db.add(
                PortalUserAccess(
                    id_user=u_sd.id_user,
                    username_nid=nid_sd,
                    reservasi_role="viewer",
                    can_approve_reservasi=0,
                    can_manage_master=0,
                )
            )
            db.commit()
        finally:
            db.close()

        # Ajukan request baru untuk NID soft-deleted tersebut & approve sebagai admin
        r_sd_req = self.client.post(
            "/auth/request-account",
            json={
                "nid": nid_sd,
                "fullname": "Pegawai Reaktif",
                "email": email_reaktif,
                "unit_kerja": "Unit Baru",
                "password": "NewStrongPass2026!",
            },
        )
        self.assertEqual(r_sd_req.status_code, 200)

        admin_tok = self._login("8810001A", "pln12345")
        r_list = self.client.get(
            "/api/users/requests?status_filter=pending",
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
        self.assertEqual(r_list.status_code, 200)
        target = next((x for x in r_list.json()["data"] if x["nid"] == nid_sd), None)
        self.assertIsNotNone(target)

        r_app = self.client.post(
            f"/api/users/requests/{target['id']}/approve",
            json={"role": "staff"},
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
        self.assertEqual(r_app.status_code, 200, r_app.text)
        self.assertEqual(r_app.json()["data"]["role"], "staff")

        r_login = self.client.post(
            "/api/auth/login",
            json={"nid": nid_sd, "password": "NewStrongPass2026!"},
        )
        self.assertEqual(r_login.status_code, 200, r_login.text)

    def test_04_backup_restore_and_presensi_storage_dispatch(self):
        self.assertIn("account_requests", MONITORING_BACKUP_TABLES)
        self.assertIn("account_requests", MONITORING_RESTORE_ORDER)

        from services.reservasi.presensi_service import _safe_delete_external_media, load_presensi_photo_bytes

        fake_adapter = mock.MagicMock()
        fake_adapter.get_bytes.return_value = b"img-bytes"
        fake_media = SimpleNamespace(storage_backend="s3_compatible", storage_key="presensi/agenda_1/p_1.jpg", isi=None)

        with mock.patch("services.reservasi.presensi_service.get_storage_backend_for_name", return_value=fake_adapter) as m_get:
            got = load_presensi_photo_bytes(fake_media)
            self.assertEqual(got, b"img-bytes")
            _safe_delete_external_media([fake_media])
            self.assertEqual(m_get.call_count, 2)
            fake_adapter.delete.assert_called_once_with("presensi/agenda_1/p_1.jpg")

    def test_05_bulk_ingest_cli_dry_run_resume_and_oversize_compression(self):
        from scripts.audit_local_fs_orphans import audit_local_fs_orphans
        from scripts.bulk_ingest_migration import run_bulk_ingest

        suf = uuid.uuid4().hex[:6].upper()
        judul_cli = f"Sertifikasi CLI Migrasi {suf}"
        db = SessionLocal()
        try:
            peg = db.query(Pegawai).filter(Pegawai.deleted_at.is_(None)).first()
            mjs = db.query(MasterJenisSertifikasi).first()
            sert = Sertifikasi(
                id_pegawai=peg.id_pegawai,
                id_jenis_sertifikasi=mjs.id_jenis_sertifikasi,
                nomor_sertifikat=f"CLI-TEST-{suf}",
                judul_sertifikasi=judul_cli,
                tahun_sertifikasi=2025,
                tgl_terbit=now_utc_naive().date(),
                tgl_expired=now_utc_naive().date(),
                status_masa_berlaku="AKTIF",
            )
            db.add(sert)
            db.commit()
            db.refresh(sert)
            pdf_name_small = f"{peg.nid}_{peg.nama_lengkap}_{judul_cli}.pdf"
            sert_id = sert.id_sertifikasi
        finally:
            db.close()

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            nas_dir = tmp / "nas_docs"
            batch_dir = tmp / "batch"
            batch_dir.mkdir(parents=True)
            manifest = tmp / "checkpoint.jsonl"
            oversize_csv = tmp / "oversize.csv"
            unmatched_csv = tmp / "unmatched.csv"

            # 1) PDF normal cocok
            (batch_dir / pdf_name_small).write_bytes(_make_synthetic_pdf_bytes(num_pages=1))
            # 2) PDF tidak cocok
            (batch_dir / "0000000X_Tidak_Ada_Judul.pdf").write_bytes(_make_synthetic_pdf_bytes(num_pages=1))

            with mock.patch.dict(
                os.environ,
                {"STORAGE_BACKEND": "local_fs", "STORAGE_NAS_DIR": str(nas_dir)},
            ):
                reset_storage_backend()
                try:
                    dry = run_bulk_ingest(
                        str(batch_dir),
                        dry_run=True,
                        manifest_jsonl=str(manifest),
                        oversize_csv=str(oversize_csv),
                        unmatched_csv=str(unmatched_csv),
                        workers=1,
                    )
                    self.assertEqual(dry["dry_run_match"], 1)
                    self.assertEqual(dry["unmatched"], 1)
                    self.assertTrue(unmatched_csv.is_file())

                    real = run_bulk_ingest(
                        str(batch_dir),
                        dry_run=False,
                        manifest_jsonl=str(manifest),
                        oversize_csv=str(oversize_csv),
                        unmatched_csv=str(unmatched_csv),
                        workers=1,
                    )
                    self.assertEqual(real["ok"], 1)

                    # Re-run pada checkpoint yang sama -> langsung resume skip
                    resumed = run_bulk_ingest(
                        str(batch_dir),
                        dry_run=False,
                        manifest_jsonl=str(manifest),
                        oversize_csv=str(oversize_csv),
                        unmatched_csv=str(unmatched_csv),
                        workers=1,
                    )
                    self.assertEqual(resumed["skipped_resume"], 1)
                    self.assertEqual(resumed["ok"], 0)

                    # Pastikan tersimpan di local_fs bukan BYTEA
                    db = SessionLocal()
                    try:
                        s_row = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == sert_id).first()
                        self.assertIsNotNone(s_row.id_dokumen)
                        from models import Dokumen

                        d_row = db.query(Dokumen).filter(Dokumen.id_dokumen == s_row.id_dokumen).first()
                        self.assertEqual(d_row.storage_backend, "local_filesystem_nas")
                        self.assertIsNone(d_row.isi)
                        self.assertTrue((nas_dir / d_row.storage_key).is_file())
                    finally:
                        db.close()

                    # Uji kompresi > 4 MB tanpa memotong halaman (3 halaman noisy > 4 MB)
                    big_pdf = _make_synthetic_pdf_bytes(num_pages=3, noisy=True, width=900, height=1200)
                    if len(big_pdf) > 4 * 1024 * 1024:
                        big_path = batch_dir / f"timpa_{pdf_name_small}"
                        big_name_path = batch_dir / pdf_name_small
                        big_name_path.write_bytes(big_pdf)
                        over = run_bulk_ingest(
                            str(batch_dir),
                            timpa=True,
                            dry_run=False,
                            manifest_jsonl=str(manifest),
                            oversize_csv=str(oversize_csv),
                            unmatched_csv=str(unmatched_csv),
                            workers=1,
                        )
                        self.assertEqual(over["ok"] + over["oversize"], 1)

                    # Uji audit orphan local_fs (read-only lalu --delete)
                    orphan_file = nas_dir / "ab" / "cd" / "orphan_test.pdf"
                    orphan_file.parent.mkdir(parents=True, exist_ok=True)
                    orphan_file.write_bytes(b"%PDF-1.4\norphan")
                    old_ts = time.time() - 48 * 3600
                    os.utime(orphan_file, (old_ts, old_ts))

                    rep_ro = audit_local_fs_orphans(str(nas_dir), delete=False, min_age_hours=24.0)
                    self.assertEqual(rep_ro["orphan_count"], 1)
                    self.assertTrue(orphan_file.is_file())

                    rep_del = audit_local_fs_orphans(str(nas_dir), delete=True, min_age_hours=24.0)
                    self.assertEqual(rep_del["deleted_count"], 1)
                    self.assertFalse(orphan_file.is_file())
                finally:
                    reset_storage_backend()

    def test_06_compose_nginx_and_schema_static_invariants(self):
        compose_main = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        compose_dev = (ROOT / "docker-compose.dev.yml").read_text(encoding="utf-8")
        nginx_conf = (ROOT / "nginx.conf").read_text(encoding="utf-8")
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        schema_sql = (ROOT / "database_schema.sql").read_text(encoding="utf-8")

        self.assertIn("redis:7-alpine", compose_main)
        self.assertIn("--maxmemory-policy", compose_main)
        self.assertIn("noeviction", compose_main)
        self.assertIn("nginx:1.28-alpine", compose_main)
        self.assertIn("172.28.0.0/24", compose_main)
        self.assertIn("mem_limit:", compose_main)
        self.assertIn("/srv/tdc/docs}:/mnt/tdc-docs", compose_main)

        self.assertNotIn("pln-nps-monitoring-tdc_tdc_net", compose_dev)
        self.assertIn("tdc_proxy_net", compose_dev)
        self.assertIn("/srv/tdc/docs-dev}:/mnt/tdc-docs", compose_dev)
        self.assertIn("mem_limit:", compose_dev)

        self.assertIn("requirements-enterprise.txt", dockerfile)
        self.assertIn("/mnt/tdc-docs", dockerfile)

        self.assertIn("server_tokens off;", nginx_conf)
        self.assertIn("proxy_read_timeout 3600s;", nginx_conf)
        self.assertIn("proxy_read_timeout 180s;", nginx_conf)
        self.assertIn("limit_req_zone", nginx_conf)
        self.assertIn("set $dev_upstream http://app-dev:8000;", nginx_conf)

        self.assertIn("CREATE TABLE IF NOT EXISTS public.account_requests", schema_sql)
        self.assertIn("id SERIAL PRIMARY KEY", schema_sql)
        self.assertIn("CREATE INDEX IF NOT EXISTS ix_account_requests_nid", schema_sql)


if __name__ == "__main__":
    unittest.main()
