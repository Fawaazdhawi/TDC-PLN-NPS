# ============================================================================
# KATEGORI        : TESTING - VALIDASI NAMA PEGAWAI & CLEANUP NON-ORANG
# FUNGSI          : Menguji SSOT validator services/name_validation.py, guard
#                   pada bulk import pegawai/sertifikat/ellipse/CRUD API, serta
#                   siklus dry-run -> apply -> idempotent -> rollback dari
#                   scripts/cleanup_non_person_pegawai.py secara hermetik.
# CARI            : [CARI: test_person_name_validation_and_cleanup, name_validation, cleanup_non_person_pegawai]
# TITIK UBAH UTAMA: TestPersonNameValidationAndCleanup
# ============================================================================

from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import config/main

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import Workbook  # noqa: E402

from config.database import SessionLocal, init_database  # noqa: E402
from main import app  # noqa: E402
from models import (  # noqa: E402
    AuditLog,
    Dokumen,
    KodeJabatan,
    LampiranKegiatan,
    MasterJenisSertifikasi,
    Pegawai,
    Pelatihan,
    Sertifikasi,
    SertifikatEksternal,
    User,
)
from scripts.cleanup_non_person_pegawai import run_cleanup, run_rollback  # noqa: E402
from services.auth_service import create_access_token, hash_password  # noqa: E402
from services.dokumen_service import create_dokumen  # noqa: E402
from services.name_validation import (  # noqa: E402
    extract_compound_nid_name,
    is_invalid_pegawai_nid,
    is_junk_pegawai_name,
    validate_person_name,
)

client = TestClient(app)


def _make_xlsx(headers, rows) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append(headers)
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


class TestPersonNameValidationAndCleanup(unittest.TestCase):
    @classmethod
    def _ensure_admin_header(cls):
        init_database()
        db = SessionLocal()
        try:
            jab = db.query(KodeJabatan).first()
            if not jab:
                jab = KodeJabatan(
                    kode_jabatan="BELUM-DITENTUKAN",
                    nama_jabatan="Belum Ditentukan",
                    divisi_unit="TDC",
                )
                db.add(jab)
                db.flush()
            cls.jab_id = int(jab.id_jabatan)

            mj = db.query(MasterJenisSertifikasi).first()
            if not mj:
                mj = MasterJenisSertifikasi(
                    kode_sertifikasi="TEST-K3-01",
                    nama_sertifikasi="Sertifikasi K3 Uji",
                    masa_berlaku_tahun=3,
                    lembaga_penerbit="Kemnaker",
                )
                db.add(mj)
                db.flush()
            cls.mj_id = int(mj.id_jenis_sertifikasi)

            admin_nid = "7899001A"
            p = db.query(Pegawai).filter(Pegawai.nid == admin_nid).first()
            if not p:
                p = Pegawai(
                    nid=admin_nid,
                    nama_lengkap="Admin Name Guard",
                    id_jabatan=cls.jab_id,
                    email_korporat="admin.nameguard@plnnps.test",
                    unit_kerja="TDC",
                    status_aktif=1,
                )
                db.add(p)
                db.flush()
            elif p.deleted_at is not None:
                p.deleted_at = None
                p.status_aktif = 1
            u = db.query(User).filter(User.username_nid == admin_nid).first()
            if not u:
                u = User(
                    id_pegawai=p.id_pegawai,
                    username_nid=admin_nid,
                    password_hash=hash_password("Guard#2026"),
                    role="admin",
                    is_active=1,
                )
                db.add(u)
                db.flush()
            else:
                u.deleted_at = None
                u.is_active = 1
                u.role = "admin"
            db.commit()
            token = create_access_token({
                "id_user": u.id_user,
                "id_pegawai": p.id_pegawai,
                "username_nid": p.nid,
                "nama_lengkap": p.nama_lengkap,
                "email_korporat": p.email_korporat,
                "unit_kerja": p.unit_kerja,
                "kode_jabatan": jab.kode_jabatan,
                "nama_jabatan": jab.nama_jabatan,
                "role": "admin",
                "password_hash": u.password_hash,
            })
            return {"Authorization": f"Bearer {token}"}
        finally:
            db.close()

    @classmethod
    def setUpClass(cls):
        cls.admin_hdr = cls._ensure_admin_header()

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tag = "".join(chr(65 + (b % 26)) for b in os.urandom(4))
        self.admin_hdr = self._ensure_admin_header()

    def test_01_validate_person_name_rejects_junk_and_accepts_real_names(self):
        junk_samples = [
            "00 MATERI POPAL",
            "01 MATERI",
            "019 - Logic Diagram MED A - For Comm",
            "01_4dd79ed5",
            "SCAN0950_be3ae829",
            "2015_01_30_13_02_31",
            "urp forklift",
            "urp forklift_Part28",
            "wiring diagram mcc chlorination",
            "dapat terselesaikan dengan baik",
            "tanda tangani",
            "nam a",
            "t\\fializa t\\4anik",
            "????? ?????? ???",
            "?AJI PRASTYO",
            "Safe control and operational system",
            "Safe operation",
            "Jakarta, 17 September 1988",
            "MALANG,18-09-1993",
            "Swiss-BelHotelPangkalPinang",
            "Rina Febyanasari; Therry Widya Laksmi",
            "Hendra Widiyanto, Renjani Ilham Supriatna",
            "PT PJB SERVICES",
            "Tidak Ada",
            "Tidak Tercantum",
            "Peserta DJK",
            "8816093TN - Asrul Sani - K3 Muda Lingkungan Kerja",
            "Dedy Lukito - Petugas K3 Kimia",
            "ANDI PURN0M0",
            "WOttertanto",
            "pEKERJA sELAM kELAS 1",
            "1. SISI BELAKANG LISENSI",
            "IMG_20240617_125340_dd7d49e3",
            "9013016KP_SUTANTO_KOMPETENSI_KERJA_DGANP",
            "Report Date : 2016-08-10 14:00:08.0",
        ]
        for s in junk_samples:
            val, err = validate_person_name(s, allow_hr_disambiguator=False, strict_digits=True)
            self.assertIsNone(val, f"Harusnya ditolak: {s!r}")
            self.assertIsNotNone(err, f"Harusnya ada pesan error untuk: {s!r}")

        valid_samples = [
            "Zulkifli",
            "Agus Rifa'i",
            "SAMRO'I",
            "HARI PURWANTO",
            "Wa Ode Mahyatun Fitria",
            "PRIMA UTAMA SISWANDANI",
            "Muda Irwandi",
            "Yogi Pratama",
            "Budi Santoso, S.T.",
            "Muhammad Al Bashir, S.T., M.Sc.",
            "Dr. Yoan Nursari Simanjuntak, S.H., M.Hum",
            "R. ARYO WAHYU RASIANTO",
            "SAMSUL BAHRI ABD. JAMAL DG MAT",
            "Ahmad Al-Farisi",
        ]
        for s in valid_samples:
            val, err = validate_person_name(s, allow_hr_disambiguator=False, strict_digits=True)
            self.assertIsNone(err, f"Nama valid ditolak: {s!r} -> {err}")
            self.assertEqual(val, s)

        # HR disambiguator from pegawai.xls
        for hr in [
            "MOH FAISOL (PTN)",
            "EGI SAPUTRA 61",
            "HERMANSYAH '80",
            "SAIFUDIN K3",
            "SUGIANTO ( OPR. DAY TIME )",
        ]:
            _, err_off = validate_person_name(hr, allow_hr_disambiguator=True, strict_digits=True)
            self.assertIsNone(err_off, f"HR disambiguator seharusnya lolos: {hr!r} -> {err_off}")
            _, err_strict = validate_person_name(hr, allow_hr_disambiguator=False, strict_digits=True)
            self.assertIsNotNone(err_strict, f"HR disambiguator seharusnya ditolak saat strict: {hr!r}")

        # strict_digits=False allows test names like Fase5 while rejecting embedded digits like PURN0M0
        self.assertIsNone(is_junk_pegawai_name("Pegawai Expired Fase5", "9299002E", allow_hr_disambiguator=True, strict_digits=False))
        self.assertIsNotNone(is_junk_pegawai_name("ANDI PURN0M0", "8026026NDY", allow_hr_disambiguator=True, strict_digits=False))

        # Compound extraction
        self.assertEqual(
            extract_compound_nid_name("8816093TN - Asrul Sani - K3 Muda Lingkungan Kerja"),
            ("8816093TN", "Asrul Sani", "K3 Muda Lingkungan Kerja"),
        )
        self.assertIsNone(extract_compound_nid_name("Asrul Sani"))

        # Invalid NID checks
        for bad in ("XXXX", "13-APR-15", "19590412198603", "19710922NB997031002", "DUMMY1"):
            self.assertIsNotNone(is_invalid_pegawai_nid(bad), f"NID buruk harusnya ditolak: {bad!r}")
        for ok in ("8816093TN", "9510004D", "05N20066357", "8208010-CC", "107D22"):
            self.assertIsNone(is_invalid_pegawai_nid(ok), f"NID valid ditolak: {ok!r}")

    def test_02_pegawai_bulk_import_rejects_junk_and_accepts_hr(self):
        xlsx = _make_xlsx(
            ["NID", "NAMA", "UNIT", "JABATAN", "EMAIL"],
            [
                [f"78{self.tag}1", "00 MATERI POPAL", "UP TEST", "OP", ""],
                [f"78{self.tag}2", "01_4dd79ed5", "UP TEST", "OP", ""],
                [f"78{self.tag}3", "8816093TN - Asrul Sani - K3", "UP TEST", "OP", ""],
                [f"78{self.tag}4", "t\\fializa t\\4anik", "UP TEST", "OP", ""],
                [f"78{self.tag}5", "????? ?????? ???", "UP TEST", "OP", ""],
                [f"78{self.tag}6", "Zulkifli", "UP TEST", "OP", ""],
                [f"78{self.tag}7", "MOH FAISOL (PTN)", "UP TEST", "OP", ""],
            ],
        )
        r = client.post(
            "/api/pegawai/import/preview",
            headers=self.admin_hdr,
            files={"file": ("guard_peg.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual(body["error_count"], 5)
        self.assertEqual(body["inserted_count"], 2)

    def test_03_cert_bulk_import_blocks_junk_and_extracts_compound_nid(self):
        off_nid_ext = "8816093TN"
        xlsx = _make_xlsx(
            [
                "NID", "Nama_Pegawai", "Email_Korporat", "Kode_Jabatan", "Kategori_Data",
                "Kode_Sertifikasi", "Nomor_Sertifikat", "Judul_Sertifikasi_Atau_Pelatihan",
                "Tahun", "Tanggal_Terbit_Atau_Mulai",
            ],
            [
                ["", "00 MATERI POPAL", "", "", "PELATIHAN", "", "N-1", "Pelatihan Uji Satu", 2025, "2025-02-01"],
                ["", "01_4dd79ed5", "", "", "PELATIHAN", "", "N-2", "Pelatihan Uji Dua", 2025, "2025-02-01"],
                ["", f"{off_nid_ext} - Asrul Sani - K3 Muda", f"asrul.{self.tag.lower()}@plnnps.test", "", "PELATIHAN", "", "N-3", "Pelatihan K3 Muda", 2025, "2025-02-01"],
            ],
        )
        r = client.post(
            "/api/import/excel?dry_run=false&mode=internal",
            headers=self.admin_hdr,
            files={"file": ("cert_guard.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(r.status_code, 200, r.text)
        db = SessionLocal()
        try:
            self.assertIsNone(db.query(Pegawai).filter(Pegawai.nama_lengkap == "00 MATERI POPAL").first())
            self.assertIsNone(db.query(Pegawai).filter(Pegawai.nama_lengkap == "01_4dd79ed5").first())
            extracted = db.query(Pegawai).filter(Pegawai.nid == off_nid_ext).first()
            self.assertIsNotNone(extracted, r.text)
            self.assertEqual(extracted.nama_lengkap, "Asrul Sani")
        finally:
            db.close()

    def test_04_api_pegawai_post_and_put_reject_junk(self):
        r_bad_post = client.post(
            "/api/pegawai",
            headers=self.admin_hdr,
            json={
                "nid": f"79{self.tag}1",
                "nama_lengkap": "wiring diagram mcc chlorination",
                "id_jabatan": self.jab_id,
                "email_korporat": f"bad.{self.tag.lower()}@plnnps.test",
                "unit_kerja": "TDC",
            },
        )
        self.assertEqual(r_bad_post.status_code, 400)

        r_ok_post = client.post(
            "/api/pegawai",
            headers=self.admin_hdr,
            json={
                "nid": f"79{self.tag}2",
                "nama_lengkap": "Zulkifli",
                "id_jabatan": self.jab_id,
                "email_korporat": f"zul.{self.tag.lower()}@plnnps.test",
                "unit_kerja": "TDC",
            },
        )
        self.assertEqual(r_ok_post.status_code, 201, r_ok_post.text)
        pid = r_ok_post.json()["data"]["id_pegawai"]

        r_bad_put = client.put(
            f"/api/pegawai/{pid}",
            headers=self.admin_hdr,
            json={"nama_lengkap": "t\\fializa t\\4anik"},
        )
        self.assertEqual(r_bad_put.status_code, 400)

    def test_05_cleanup_script_dry_run_apply_idempotent_rollback(self):
        db = SessionLocal()
        try:
            # Official target for Phase A compound merge
            off_nid = "8816099TN"
            p_off = Pegawai(
                nid=off_nid,
                nama_lengkap="ASRUL SANI MAULANA",
                id_jabatan=self.jab_id,
                email_korporat=f"asrul.{self.tag.lower()}@plnnps.test",
                unit_kerja="UP TEST",
                status_aktif=1,
            )
            db.add(p_off)
            db.flush()

            # Official typo for Phase B1
            p_typo = Pegawai(
                nid="8026026NDY",
                nama_lengkap="ANDI PURN0M0",
                id_jabatan=self.jab_id,
                email_korporat=f"andi.{self.tag.lower()}@plnnps.test",
                unit_kerja="UP TEST",
                status_aktif=1,
            )
            db.add(p_typo)
            db.flush()

            # Phase A source NON-NID
            p_comp = Pegawai(
                nid=f"NON-NID-COMP{self.tag}",
                nama_lengkap=f"{off_nid} - Asrul Sani - K3 Muda",
                id_jabatan=self.jab_id,
                email_korporat=f"comp.{self.tag.lower()}@no-email.invalid",
                unit_kerja="UP TEST",
                status_aktif=1,
            )
            db.add(p_comp)
            db.flush()
            s_comp = Sertifikasi(
                id_pegawai=p_comp.id_pegawai,
                id_jenis_sertifikasi=self.mj_id,
                nomor_sertifikat=f"COMP-{self.tag}",
                judul_sertifikasi="K3 Muda Lingkungan Kerja",
                tahun_sertifikasi=2025,
                tgl_terbit=date(2025, 1, 1),
                tgl_expired=date(2028, 1, 1),
                status_masa_berlaku="AKTIF",
            )
            db.add(s_comp)
            db.flush()

            # Phase B2 source `t\fializa t\4anik` + target Maliza Manik
            p_mal = Pegawai(
                nid=f"NON-NID-MAL{self.tag}",
                nama_lengkap="Maliza Manik",
                id_jabatan=self.jab_id,
                email_korporat=f"mal.{self.tag.lower()}@no-email.invalid",
                unit_kerja="UP TEST",
                status_aktif=1,
            )
            p_ocr_mal = Pegawai(
                nid=f"NON-NID-OML{self.tag}",
                nama_lengkap="t\\fializa t\\4anik",
                id_jabatan=self.jab_id,
                email_korporat=f"oml.{self.tag.lower()}@no-email.invalid",
                unit_kerja="UP TEST",
                status_aktif=1,
            )
            db.add_all([p_mal, p_ocr_mal])
            db.flush()
            pl_ocr = Pelatihan(
                id_pegawai=p_ocr_mal.id_pegawai,
                judul_pelatihan="ISO 22301 Uji",
                penyelenggara="TDC",
                tahun_pelaksanaan=2025,
            )
            db.add(pl_ocr)

            # Phase C document -> LampiranKegiatan
            p_mat = Pegawai(
                nid=f"NON-NID-MAT{self.tag}",
                nama_lengkap="00 MATERI POPAL",
                id_jabatan=self.jab_id,
                email_korporat=f"mat.{self.tag.lower()}@no-email.invalid",
                unit_kerja="UP TEST",
                status_aktif=1,
            )
            db.add(p_mat)
            db.flush()
            pl_mat = Pelatihan(
                id_pegawai=p_mat.id_pegawai,
                judul_pelatihan="Materi POPAL",
                penyelenggara="TDC",
                tahun_pelaksanaan=2024,
            )
            db.add(pl_mat)
            db.flush()
            dok_mat, _ = create_dokumen(
                db,
                "pelatihan",
                int(pl_mat.id_pelatihan),
                int(p_mat.id_pegawai),
                "materi_popal.pdf",
                b"%PDF-1.4\n%materi\n",
                optimize=False,
            )
            pl_mat.id_dokumen = int(dok_mat.id_dokumen)

            # Phase D pure junk
            p_junk = Pegawai(
                nid=f"NON-NID-JNK{self.tag}",
                nama_lengkap="01_4dd79ed5",
                id_jabatan=self.jab_id,
                email_korporat=f"jnk.{self.tag.lower()}@no-email.invalid",
                unit_kerja="UP TEST",
                status_aktif=1,
            )
            db.add(p_junk)
            db.flush()
            s_junk = Sertifikasi(
                id_pegawai=p_junk.id_pegawai,
                id_jenis_sertifikasi=self.mj_id,
                nomor_sertifikat=f"JNK-{self.tag}",
                judul_sertifikasi="Open Water Uji",
                tahun_sertifikasi=2024,
                tgl_terbit=date(2024, 1, 1),
                tgl_expired=date(2027, 1, 1),
                status_masa_berlaku="AKTIF",
            )
            db.add(s_junk)

            # Phase E external non-person
            ext_bad = SertifikatEksternal(
                nomor_sertifikat=f"EXTBAD-{self.tag}",
                nama_peserta="BAGIAN BELAKANG",
                instansi="PT Test",
                judul_pelatihan="Belakang Uji",
                penyelenggara="TDC",
                tgl_terbit=date(2024, 1, 1),
                masa_berlaku_tahun=0,
                status_masa_berlaku="ALWAYS_ACTIVE",
                qr_token=f"qr-bad-{self.tag}",
            )
            db.add(ext_bad)
            db.commit()

            # 1) Dry-run
            c_dry, _ = run_cleanup(db, commit=False, batch_id=f"test_clean_{self.tag}")
            self.assertEqual(c_dry["phase_a_compound_merged"], 1)
            self.assertEqual(c_dry["phase_b_renamed"], 1)
            self.assertEqual(c_dry["phase_b_merged"], 1)
            self.assertEqual(c_dry["phase_c_lampiran_created"], 1)
            self.assertEqual(c_dry["phase_d_junk_pegawai_deleted"], 1)
            self.assertEqual(c_dry["phase_e_ext_soft_deleted"], 1)

            # Ensure dry-run made zero changes
            db.refresh(p_junk)
            self.assertIsNone(p_junk.deleted_at)

            # 2) Apply
            c_app, snap = run_cleanup(db, commit=True, batch_id=f"test_clean_{self.tag}")
            snap_path = Path(self._tmp.name) / "rb.json"
            snap_data = {k: v for k, v in snap.items() if k != "plan_lines"}
            snap_path.write_text(__import__("json").dumps(snap_data), encoding="utf-8")

            self.assertEqual(c_app["phase_a_compound_merged"], 1)
            db.refresh(p_comp)
            db.refresh(s_comp)
            db.refresh(p_typo)
            db.refresh(p_ocr_mal)
            db.refresh(pl_ocr)
            db.refresh(p_mat)
            db.refresh(dok_mat)
            db.refresh(p_junk)
            db.refresh(ext_bad)

            self.assertIsNotNone(p_comp.deleted_at)
            self.assertEqual(s_comp.id_pegawai, p_off.id_pegawai)
            self.assertEqual(p_typo.nama_lengkap, "ANDI PURNOMO")
            self.assertIsNotNone(p_ocr_mal.deleted_at)
            self.assertEqual(pl_ocr.id_pegawai, p_mal.id_pegawai)
            self.assertIsNotNone(p_mat.deleted_at)
            self.assertEqual(dok_mat.kategori, "lampiran_kegiatan")
            self.assertIsNone(dok_mat.id_pegawai)
            self.assertIsNotNone(p_junk.deleted_at)
            self.assertIsNotNone(ext_bad.deleted_at)
            self.assertIsNone(ext_bad.qr_token)
            self.assertTrue(db.query(LampiranKegiatan).filter(LampiranKegiatan.id_dokumen == dok_mat.id_dokumen, LampiranKegiatan.deleted_at.is_(None)).count() == 1)
            self.assertIsNotNone(db.query(AuditLog).filter(AuditLog.aksi == "CLEANUP_NON_PERSON_PEGAWAI").first())

            # 3) Idempotent dry-run
            c_re, _ = run_cleanup(db, commit=False, batch_id=f"test_clean_{self.tag}")
            self.assertEqual(c_re["phase_a_compound_merged"], 0)
            self.assertEqual(c_re["phase_b_renamed"], 0)
            self.assertEqual(c_re["phase_b_merged"], 0)
            self.assertEqual(c_re["phase_c_pegawai_promoted"], 0)
            self.assertEqual(c_re["phase_d_junk_pegawai_deleted"], 0)
            self.assertEqual(c_re["phase_e_ext_soft_deleted"], 0)

            # 4) Rollback restores full state
            run_rollback(db, snap_path)
            db.refresh(p_comp)
            db.refresh(s_comp)
            db.refresh(p_typo)
            db.refresh(p_ocr_mal)
            db.refresh(pl_ocr)
            db.refresh(p_mat)
            db.refresh(dok_mat)
            db.refresh(p_junk)
            db.refresh(ext_bad)

            self.assertIsNone(p_comp.deleted_at)
            self.assertEqual(s_comp.id_pegawai, p_comp.id_pegawai)
            self.assertEqual(p_typo.nama_lengkap, "ANDI PURN0M0")
            self.assertIsNone(p_ocr_mal.deleted_at)
            self.assertEqual(pl_ocr.id_pegawai, p_ocr_mal.id_pegawai)
            self.assertIsNone(p_mat.deleted_at)
            self.assertEqual(dok_mat.kategori, "pelatihan")
            self.assertIsNone(p_junk.deleted_at)
            self.assertIsNone(ext_bad.deleted_at)
            self.assertEqual(ext_bad.qr_token, f"qr-bad-{self.tag}")

            # Clean up synthetic test records so shared pytest SQLite stays clean for subsequent modules
            db.query(LampiranKegiatan).filter(LampiranKegiatan.id_dokumen == dok_mat.id_dokumen).delete()
            db.query(Dokumen).filter(Dokumen.id_dokumen == dok_mat.id_dokumen).delete()
            db.delete(ext_bad)
            db.delete(s_junk)
            db.delete(s_comp)
            db.delete(pl_mat)
            db.delete(pl_ocr)
            db.delete(p_junk)
            db.delete(p_mat)
            db.delete(p_ocr_mal)
            db.delete(p_mal)
            db.delete(p_comp)
            db.delete(p_typo)
            db.delete(p_off)
            db.commit()
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
