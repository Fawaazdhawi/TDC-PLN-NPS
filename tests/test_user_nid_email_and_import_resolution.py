"""Hermetic tests for:
1. User NID lookup + verbatim employee name casing + `<UPPERCASE_NID>@pln-npservices.com` default email.
2. Option A email backfill script (`--dry-run`, `--apply`, idempotency, `--rollback-from`).
3. Bulk Import `NON-NID-*` merge lineage (`merged_into_pegawai_id`), 1-to-1 auto-redirect,
   ambiguous name manual selection (`row_overrides`), manually deleted `NON-NID-*` explicit restore,
   and fail-closed `row_overrides` validation.
"""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: E402,F401

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import Workbook  # noqa: E402

from config.database import SessionLocal, init_database  # noqa: E402
from config.timeutil import now_utc_naive  # noqa: E402
from main import app  # noqa: E402
from models import AuditLog, KodeJabatan, MasterJenisSertifikasi, Pegawai, Pelatihan, User  # noqa: E402
from scripts.backfill_employee_nid_email import run_backfill, run_rollback  # noqa: E402
from services.nid_utils import make_synthetic_email, make_synthetic_nid  # noqa: E402
from services.pegawai_import_service import _merge_non_nid_records_into_target  # noqa: E402

client = TestClient(app)


def _xlsx_bytes(rows):
    wb = Workbook()
    ws = wb.active
    ws.append([
        "NID", "Nama_Pegawai", "Email_Korporat", "Kode_Jabatan",
        "Kategori_Data", "Kode_Sertifikasi", "Nomor_Sertifikat",
        "Judul_Sertifikasi_Atau_Pelatihan", "Tahun", "Tanggal_Terbit_Atau_Mulai",
    ])
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class TestUserNidEmailAndImportResolution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_database()
        db = SessionLocal()
        try:
            jab = db.query(KodeJabatan).filter(KodeJabatan.kode_jabatan == "JBT-RES-01").first()
            if not jab:
                jab = KodeJabatan(
                    kode_jabatan="JBT-RES-01",
                    nama_jabatan="Teknisi Instrumentasi",
                    divisi_unit="UP Gresik",
                )
                db.add(jab)
                db.flush()
            cls.id_jab = jab.id_jabatan

            m = db.query(MasterJenisSertifikasi).filter(MasterJenisSertifikasi.kode_sertifikasi == "SKT-RES-01").first()
            if not m:
                m = MasterJenisSertifikasi(
                    kode_sertifikasi="SKT-RES-01",
                    nama_sertifikasi="Sertifikasi Uji Resolusi",
                    masa_berlaku_tahun=3,
                )
                db.add(m)
                db.flush()

            admin_u = db.query(User).filter(User.username_nid == "8810001A").first()
            if not admin_u:
                from services.auth_service import hash_password
                p_adm = Pegawai(
                    nid="8810001A",
                    nama_lengkap="Admin Utama TDC",
                    id_jabatan=jab.id_jabatan,
                    email_korporat="admin.tdc@pln-npservices.com",
                    unit_kerja="Divisi TDC",
                    status_aktif=1,
                )
                db.add(p_adm)
                db.flush()
                admin_u = User(
                    id_pegawai=p_adm.id_pegawai,
                    username_nid="8810001A",
                    password_hash=hash_password("AdminTDC2026!"),
                    role="admin",
                    is_active=1,
                )
                db.add(admin_u)
            db.commit()
        finally:
            db.close()

        from services.auth_service import create_access_token
        db = SessionLocal()
        try:
            adm = db.query(User).filter(User.username_nid == "8810001A").first()
            peg_adm = adm.pegawai
            tok = create_access_token({
                "id_user": adm.id_user,
                "id_pegawai": adm.id_pegawai,
                "username_nid": adm.username_nid,
                "nama_lengkap": peg_adm.nama_lengkap if peg_adm else adm.username_nid,
                "email_korporat": peg_adm.email_korporat if peg_adm else "",
                "unit_kerja": peg_adm.unit_kerja if peg_adm else "Divisi TDC",
                "kode_jabatan": peg_adm.jabatan.kode_jabatan if (peg_adm and peg_adm.jabatan) else "JBT-RES-01",
                "nama_jabatan": peg_adm.jabatan.nama_jabatan if (peg_adm and peg_adm.jabatan) else "Admin TDC",
                "password_hash": adm.password_hash,
                "role": "admin",
                "monitoring_role": "admin",
                "reservasi_role": "admin",
            })
        finally:
            db.close()
        cls.admin_hdr = {"Authorization": f"Bearer {tok}"}

    def test_01_lookup_verbatim_name_and_uppercase_nid_email(self):
        db = SessionLocal()
        try:
            p = Pegawai(
                nid="9500101B",
                nama_lengkap="BUDI HARTONO CAPS",
                id_jabatan=self.id_jab,
                email_korporat="nid.9500101b@no-email.invalid",
                unit_kerja="UP PAITON",
                status_aktif=1,
            )
            db.add(p)
            db.commit()
        finally:
            db.close()

        # Both /api/users/lookup-pegawai and /api/user/lookup-pegawai work & preserve ALL CAPS
        for url in ("/api/users/lookup-pegawai", "/api/user/lookup-pegawai"):
            r = client.get(url, params={"nid": "9500101b", "suggest": True}, headers=self.admin_hdr)
            self.assertEqual(r.status_code, 200, r.text)
            body = r.json()
            self.assertTrue(body["found"])
            self.assertEqual(body["pegawai"]["nama_lengkap"], "BUDI HARTONO CAPS")
            self.assertEqual(body["pegawai"]["default_email"], "9500101B@pln-npservices.com")
            self.assertEqual(body["pegawai"]["email_korporat"], "")

        # Synthetic NID rejected gracefully
        rs = client.get("/api/users/lookup-pegawai", params={"nid": "NON-NID-1234567890AB"}, headers=self.admin_hdr)
        self.assertEqual(rs.status_code, 200)
        self.assertTrue(rs.json()["is_synthetic"])
        self.assertFalse(rs.json()["found"])

        # Create user without passing email or fullname -> keeps ALL CAPS + sets UPPERCASE NID email
        rc = client.post(
            "/api/users",
            headers=self.admin_hdr,
            json={"nid": "9500101b", "role": "viewer", "password": "PasswordKuat99!"},
        )
        self.assertEqual(rc.status_code, 201, rc.text)
        data = rc.json()["data"]
        self.assertEqual(data["nama_lengkap"], "BUDI HARTONO CAPS")
        self.assertEqual(data["email"], "9500101B@pln-npservices.com")

        # Case-insensitive duplicate email check blocks another employee from taking lowercase version
        dup = client.post(
            "/api/pegawai",
            headers=self.admin_hdr,
            json={
                "nid": "9500102B",
                "nama_lengkap": "Sari Uji",
                "id_jabatan": self.id_jab,
                "email_korporat": "9500101b@pln-npservices.com",
                "unit_kerja": "UP PAITON",
            },
        )
        self.assertEqual(dup.status_code, 409, dup.text)

    def test_02_backfill_option_a_idempotent_and_rollback(self):
        db = SessionLocal()
        try:
            p_ph = Pegawai(
                nid="9600101C",
                nama_lengkap="Pegawai Placeholder",
                id_jabatan=self.id_jab,
                email_korporat="nid.9600101c@no-email.invalid",
                unit_kerja="UP Gresik",
                status_aktif=1,
            )
            p_old = Pegawai(
                nid="9600102C",
                nama_lengkap="Pegawai Legacy",
                id_jabatan=self.id_jab,
                email_korporat="pegawai.legacy@plnnusantarapower.co.id",
                unit_kerja="UP Gresik",
                status_aktif=1,
            )
            p_low = Pegawai(
                nid="9600103C",
                nama_lengkap="Pegawai Lower",
                id_jabatan=self.id_jab,
                email_korporat="9600103c@pln-npservices.com",
                unit_kerja="UP Gresik",
                status_aktif=1,
            )
            p_man = Pegawai(
                nid="9600104C",
                nama_lengkap="Pegawai Manual",
                id_jabatan=self.id_jab,
                email_korporat="pribadi.asli@gmail.com",
                unit_kerja="UP Gresik",
                status_aktif=1,
            )
            syn_nid = make_synthetic_nid("Orang Tanpa Nid Backfill")
            p_syn = Pegawai(
                nid=syn_nid,
                nama_lengkap="Orang Tanpa Nid Backfill",
                id_jabatan=self.id_jab,
                email_korporat=make_synthetic_email(syn_nid),
                unit_kerja="Belum Ditentukan",
                status_aktif=1,
            )
            db.add_all([p_ph, p_old, p_low, p_man, p_syn])
            db.commit()

            with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tf:
                rb_path = tf.name
            try:
                dry = run_backfill(db, apply=False)
                self.assertGreaterEqual(dry["updated_count"], 3)

                app_res = run_backfill(db, apply=True, rollback_out=rb_path, actor_nid="8810001A")
                self.assertGreaterEqual(app_res["updated_count"], 3)

                db.expire_all()
                self.assertEqual(db.query(Pegawai).filter(Pegawai.nid == "9600101C").first().email_korporat, "9600101C@pln-npservices.com")
                self.assertEqual(db.query(Pegawai).filter(Pegawai.nid == "9600102C").first().email_korporat, "9600102C@pln-npservices.com")
                self.assertEqual(db.query(Pegawai).filter(Pegawai.nid == "9600103C").first().email_korporat, "9600103C@pln-npservices.com")
                self.assertEqual(db.query(Pegawai).filter(Pegawai.nid == "9600104C").first().email_korporat, "pribadi.asli@gmail.com")
                self.assertTrue(db.query(Pegawai).filter(Pegawai.nid == syn_nid).first().email_korporat.endswith("@no-email.invalid"))

                # Idempotent re-run
                dry2 = run_backfill(db, apply=False)
                self.assertEqual(dry2["updated_count"], 0)

                # Audit recorded
                audit_row = db.query(AuditLog).filter(AuditLog.aksi == "BACKFILL_EMAIL_NID_TEMPLATE").first()
                self.assertIsNotNone(audit_row)

                # Rollback restores exact prior emails
                rb_res = run_rollback(db, rb_path, actor_nid="8810001A")
                self.assertEqual(rb_res["restored_count"], app_res["updated_count"])
                db.expire_all()
                self.assertEqual(db.query(Pegawai).filter(Pegawai.nid == "9600102C").first().email_korporat, "pegawai.legacy@plnnusantarapower.co.id")
            finally:
                if os.path.exists(rb_path):
                    os.remove(rb_path)
        finally:
            db.close()

    def test_03_merge_lineage_auto_redirects_even_with_homonyms(self):
        nama_dup = "Raka Pratama Lineage"
        syn_nid = make_synthetic_nid(nama_dup)
        db = SessionLocal()
        try:
            t1 = Pegawai(nid="9700101D", nama_lengkap=nama_dup, id_jabatan=self.id_jab, email_korporat="9700101D@pln-npservices.com", unit_kerja="UP Paiton", status_aktif=1)
            t2 = Pegawai(nid="9700102D", nama_lengkap=nama_dup, id_jabatan=self.id_jab, email_korporat="9700102D@pln-npservices.com", unit_kerja="UP Rembang", status_aktif=1)
            src = Pegawai(nid=syn_nid, nama_lengkap=nama_dup, id_jabatan=self.id_jab, email_korporat=make_synthetic_email(syn_nid), unit_kerja="Belum Ditentukan", status_aktif=1)
            db.add_all([t1, t2, src])
            db.flush()
            _merge_non_nid_records_into_target(db, src, t2, actor_user_id=1, now=now_utc_naive())
            db.commit()
            self.assertEqual(src.merged_into_pegawai_id, t2.id_pegawai)
            t2_id = t2.id_pegawai
        finally:
            db.close()

        # Import blank-NID row for homonym -> lineage wins deterministically and routes to 9700102D
        xlsx = _xlsx_bytes([
            ["-", nama_dup, "", "JBT-RES-01", "PELATIHAN", "", "PLT-LIN-1", "Pelatihan Lineage Test", 2025, "2025-05-10"],
        ])
        res = client.post(
            "/api/import/excel?dry_run=false",
            headers=self.admin_hdr,
            files={"file": ("lineage.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["error_count"], 0, body)
        self.assertEqual(body["inserted_count"], 1)
        self.assertEqual(body["rows"][0]["nid"], "9700102D")
        self.assertIn("riwayat penggabungan", body["rows"][0]["pesan"])

        db = SessionLocal()
        try:
            pel = db.query(Pelatihan).filter(Pelatihan.judul_pelatihan == "Pelatihan Lineage Test").first()
            self.assertIsNotNone(pel)
            self.assertEqual(pel.id_pegawai, t2_id)
        finally:
            db.close()

    def test_04_unique_match_auto_redirect_for_new_and_legacy_soft_deleted(self):
        nama_uniq = "Dewi Kartika Unik"
        syn_nid = make_synthetic_nid(nama_uniq)
        db = SessionLocal()
        try:
            off = Pegawai(nid="9700201E", nama_lengkap=nama_uniq.upper(), id_jabatan=self.id_jab, email_korporat="9700201E@pln-npservices.com", unit_kerja="UP Gresik", status_aktif=1)
            # Legacy soft-deleted NON-NID without merged_into_pegawai_id
            old_syn = Pegawai(nid=syn_nid, nama_lengkap=nama_uniq, id_jabatan=self.id_jab, email_korporat=make_synthetic_email(syn_nid), unit_kerja="Belum Ditentukan", status_aktif=0, deleted_at=now_utc_naive(), merged_into_pegawai_id=None)
            db.add_all([off, old_syn])
            db.commit()
        finally:
            db.close()

        xlsx = _xlsx_bytes([
            ["-", nama_uniq, "", "", "PELATIHAN", "", "PLT-UNQ-1", "Pelatihan Auto Unique", 2025, "2025-06-01"],
        ])
        res = client.post(
            "/api/import/excel?dry_run=false",
            headers=self.admin_hdr,
            files={"file": ("unique.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["error_count"], 0, body)
        self.assertEqual(body["inserted_count"], 1)
        self.assertEqual(body["rows"][0]["nid"], "9700201E")
        self.assertIn("cocok nama unik", body["rows"][0]["pesan"])

    def test_05_ambiguous_name_returns_candidates_and_manual_override_commits(self):
        nama_amb = "Fajar Nugroho Kembar"
        db = SessionLocal()
        try:
            db.add_all([
                Pegawai(nid="9700301F", nama_lengkap=nama_amb, id_jabatan=self.id_jab, email_korporat="9700301F@pln-npservices.com", unit_kerja="UP Gresik", status_aktif=1),
                Pegawai(nid="9700302F", nama_lengkap=nama_amb, id_jabatan=self.id_jab, email_korporat="9700302F@pln-npservices.com", unit_kerja="UP Paiton", status_aktif=1),
            ])
            db.commit()
        finally:
            db.close()

        xlsx = _xlsx_bytes([
            ["-", nama_amb, "", "", "PELATIHAN", "", "PLT-AMB-1", "Pelatihan Ambigu Test", 2025, "2025-07-01"],
        ])
        prev = client.post(
            "/api/import/excel/preview",
            headers=self.admin_hdr,
            files={"file": ("ambig.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(prev.status_code, 200, prev.text)
        pb = prev.json()
        self.assertEqual(pb["error_count"], 1)
        row0 = pb["rows"][0]
        self.assertEqual(row0["needs_resolution"], "AMBIGUOUS_NAME")
        cand_nids = {c["nid"] for c in row0["candidates"]}
        self.assertEqual(cand_nids, {"9700301F", "9700302F"})

        # Send manual override picking 9700302F
        overrides = json.dumps({str(row0["baris"]): "9700302F"})
        prev2 = client.post(
            "/api/import/excel/preview",
            headers=self.admin_hdr,
            files={"file": ("ambig.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"row_overrides": overrides},
        )
        self.assertEqual(prev2.status_code, 200, prev2.text)
        self.assertEqual(prev2.json()["error_count"], 0)
        self.assertEqual(prev2.json()["rows"][0]["nid"], "9700302F")

        com = client.post(
            "/api/import/excel?dry_run=false",
            headers=self.admin_hdr,
            files={"file": ("ambig.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"row_overrides": overrides},
        )
        self.assertEqual(com.status_code, 200, com.text)
        self.assertEqual(com.json()["inserted_count"], 1)
        self.assertIn("Dipilih manual", com.json()["rows"][0]["pesan"])

    def test_06_deleted_non_nid_manual_restore_and_audit(self):
        nama_del = "Gita Purnama Terhapus"
        syn_nid = make_synthetic_nid(nama_del)
        db = SessionLocal()
        try:
            db.add(Pegawai(
                nid=syn_nid,
                nama_lengkap=nama_del,
                id_jabatan=self.id_jab,
                email_korporat=make_synthetic_email(syn_nid),
                unit_kerja="Belum Ditentukan",
                status_aktif=0,
                deleted_at=now_utc_naive(),
                merged_into_pegawai_id=None,
            ))
            db.commit()
        finally:
            db.close()

        xlsx = _xlsx_bytes([
            ["-", nama_del, "", "", "PELATIHAN", "", "PLT-DEL-1", "Pelatihan Restore Test", 2025, "2025-08-01"],
        ])
        prev = client.post(
            "/api/import/excel/preview",
            headers=self.admin_hdr,
            files={"file": ("del.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(prev.status_code, 200, prev.text)
        self.assertEqual(prev.json()["error_count"], 1)
        row0 = prev.json()["rows"][0]
        self.assertEqual(row0["needs_resolution"], "DELETED_NON_NID")

        overrides = json.dumps({str(row0["baris"]): "__RESTORE_NON_NID__"})
        prev2 = client.post(
            "/api/import/excel/preview",
            headers=self.admin_hdr,
            files={"file": ("del.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"row_overrides": overrides},
        )
        self.assertEqual(prev2.status_code, 200, prev2.text)
        self.assertEqual(prev2.json()["error_count"], 0)
        self.assertIn("akan dipulihkan", prev2.json()["rows"][0]["pesan"])

        # Preview must NOT have restored DB row
        db = SessionLocal()
        try:
            self.assertIsNotNone(db.query(Pegawai).filter(Pegawai.nid == syn_nid).first().deleted_at)
        finally:
            db.close()

        com = client.post(
            "/api/import/excel?dry_run=false",
            headers=self.admin_hdr,
            files={"file": ("del.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"row_overrides": overrides},
        )
        self.assertEqual(com.status_code, 200, com.text)
        self.assertEqual(com.json()["inserted_count"], 1)

        db = SessionLocal()
        try:
            p = db.query(Pegawai).filter(Pegawai.nid == syn_nid).first()
            self.assertIsNone(p.deleted_at)
            self.assertEqual(p.status_aktif, 1)
            aud = db.query(AuditLog).filter(AuditLog.aksi == "PULIHKAN_PEGAWAI", AuditLog.entitas_id == syn_nid).first()
            self.assertIsNotNone(aud)
        finally:
            db.close()

    def test_07_merge_endpoint_sets_lineage_and_restore_clears_it(self):
        syn_nid = make_synthetic_nid("Hendra Wijaya MergeApi")
        db = SessionLocal()
        try:
            src = Pegawai(nid=syn_nid, nama_lengkap="Hendra Wijaya MergeApi", id_jabatan=self.id_jab, email_korporat=make_synthetic_email(syn_nid), unit_kerja="Belum Ditentukan", status_aktif=1)
            tgt = Pegawai(nid="9700401G", nama_lengkap="Hendra Wijaya MergeApi", id_jabatan=self.id_jab, email_korporat="9700401G@pln-npservices.com", unit_kerja="UP Gresik", status_aktif=1)
            db.add_all([src, tgt])
            db.commit()
            src_id, tgt_id = src.id_pegawai, tgt.id_pegawai
        finally:
            db.close()

        rm = client.post(f"/api/pegawai/{src_id}/merge-to/{tgt_id}", headers=self.admin_hdr)
        self.assertEqual(rm.status_code, 200, rm.text)
        db = SessionLocal()
        try:
            self.assertEqual(db.query(Pegawai).filter(Pegawai.id_pegawai == src_id).first().merged_into_pegawai_id, tgt_id)
        finally:
            db.close()

        rr = client.post(f"/api/pegawai/{src_id}/restore", headers=self.admin_hdr)
        self.assertEqual(rr.status_code, 200, rr.text)
        db = SessionLocal()
        try:
            p = db.query(Pegawai).filter(Pegawai.id_pegawai == src_id).first()
            self.assertIsNone(p.deleted_at)
            self.assertIsNone(p.merged_into_pegawai_id)
        finally:
            db.close()

    def test_08_invalid_row_overrides_fail_closed(self):
        xlsx = _xlsx_bytes([])
        for bad in (
            "not-json",
            "[]",
            json.dumps({"abc": "9700101D"}),
            json.dumps({"2": "NON-NID-ABCDEF123456"}),
            json.dumps({"2": 12345}),
        ):
            r = client.post(
                "/api/import/excel/preview",
                headers=self.admin_hdr,
                files={"file": ("bad.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
                data={"row_overrides": bad},
            )
            self.assertEqual(r.status_code, 400, f"Expected 400 for {bad}, got {r.status_code}: {r.text}")


if __name__ == "__main__":
    unittest.main()
