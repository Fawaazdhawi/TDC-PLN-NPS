# ============================================================================
# KATEGORI        : TESTING - PERBAIKAN & GUARD TANGGAL LAHIR SERTIFIKAT
# FUNGSI          : Menguji sanitize_birth_date_issue_date(), integrasi impor
#                   cert-manager, serta skrip idempoten
#                   scripts/fix_1990s_birth_date_certs.py.
# CARI            : [CARI: test birth date cert fix, fix_1990s_birth_date_certs]
# TITIK UBAH UTAMA: TestBirthDateCertFix
# ============================================================================

from datetime import date
import hashlib
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import Workbook  # noqa: E402

from main import app  # noqa: E402
from config.database import SessionLocal  # noqa: E402
from models import (  # noqa: E402
    AuditLog,
    Dokumen,
    KodeJabatan,
    MasterJenisSertifikasi,
    Pegawai,
    Sertifikasi,
)
from scripts.fix_1990s_birth_date_certs import PHASE_A_SPECS, run_fix  # noqa: E402
from services.import_service import sanitize_birth_date_issue_date  # noqa: E402

client = TestClient(app)

CERT_MGR_18_HEAD = [
    "No", "File Asal", "Nama File Baru", "NID", "Nama Pegawai", "Jabatan", "Unit Kerja",
    "Subfolder / Kategori", "Tipe Dokumen", "Judul Sertifikat / Pelatihan", "Level (Khusus SKP)",
    "Peran Kompetensi (Khusus SKP)", "Resource Code", "Nomor Sertifikat",
    "Tanggal Terbit", "Tanggal Expired", "Status Validasi", "Keterangan / Alasan Review",
]


def _login(nid: str, pw: str = "pln12345"):
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _xlsx(rows, head):
    wb = Workbook()
    ws = wb.active
    ws.append(head)
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _import_xlsx(headers, rows, head, mode="internal", dry_run=False, fname="import_dob.xlsx"):
    files = {
        "file": (
            fname,
            _xlsx(rows, head),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    }
    return client.post(
        f"/api/import/excel?dry_run={'true' if dry_run else 'false'}&mode={mode}",
        files=files,
        headers=headers,
    )


class TestBirthDateCertFix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tag = "".join(chr(65 + (b % 26)) for b in os.urandom(4))
        cls.staff = _login("9210002B")

    def test_01_sanitize_birth_date_issue_date_rules(self):
        # 1. Auto-repair kartu Lisensi K3 Kemnaker dari nomor sertifikat
        new_tgl, new_yr, err = sanitize_birth_date_issue_date(
            tgl=date(1990, 10, 27),
            tgl_selesai=date(2031, 6, 5),
            tahun=1990,
            nomor="5/0332050626/AS.01.04.9.19/VI/2026",
            judul="Lisensi K3 Pesawat Angkat dan Pesawat Angkut - Juru Ikat (Rigger)",
            institute_code="D001",
            subfolder_ftp="Sertifikat-Sertifikasi/2026",
            is_cert_manager=True,
        )
        self.assertIsNone(err)
        self.assertEqual(new_tgl, date(2026, 6, 5))
        self.assertEqual(new_yr, 2026)

        # 2. Tolak fragmen sisi belakang kartu LSP Migas ('ister' + tahun < 2005)
        _, _, err_ister = sanitize_birth_date_issue_date(
            tgl=date(1990, 3, 13),
            tgl_selesai=None,
            tahun=1990,
            nomor="ister",
            judul="Sertifikat Kompetensi Kerja LSP PPSDM Migas",
            subfolder_ftp="Sertifikat-Sertifikasi/2021/Pressure Relief Device",
            is_cert_manager=True,
        )
        self.assertIsNotNone(err_ister)
        self.assertEqual(err_ister[0], "Nomor_Sertifikat")

        # 3. Tolak tahun < 2005 yang terpaut >= 15 tahun dari folder FTP asal
        _, _, err_ftp = sanitize_birth_date_issue_date(
            tgl=date(1993, 8, 17),
            tgl_selesai=None,
            tahun=1993,
            nomor="34.000008.19",
            judul="Sertifikat Kompetensi Kerja LSP PPT Migas",
            subfolder_ftp="Sertifikat-Sertifikasi/2019/OPERATOR GAS ALAM NON PIPA",
            is_cert_manager=True,
        )
        self.assertIsNotNone(err_ftp)
        self.assertEqual(err_ftp[0], "Tanggal_Terbit_Atau_Mulai")

        # 4. Pertahankan sertifikat valid 10 tahun (mis. Vibration Analysis 2018-2028)
        ok_tgl, ok_yr, err_10y = sanitize_birth_date_issue_date(
            tgl=date(2018, 1, 2),
            tgl_selesai=date(2028, 1, 2),
            tahun=2018,
            nomor="M-129763-02",
            judul="Vibration Analysis Category II",
            is_cert_manager=True,
        )
        self.assertIsNone(err_10y)
        self.assertEqual(ok_tgl, date(2018, 1, 2))
        self.assertEqual(ok_yr, 2018)

        # 5. Pertahankan sertifikat permanen (9999-12-31)
        perm_tgl, perm_yr, err_perm = sanitize_birth_date_issue_date(
            tgl=date(2020, 5, 1),
            tgl_selesai=date(9999, 12, 31),
            tahun=2020,
            nomor="PERM-01",
            judul="Sertifikat Kompetensi Tetap",
            is_cert_manager=True,
        )
        self.assertIsNone(err_perm)
        self.assertEqual(perm_tgl, date(2020, 5, 1))
        self.assertEqual(perm_yr, 2020)

    def test_02_import_excel_auto_repairs_kemnaker_and_blocks_backside_cards(self):
        tag = self._tag
        nid_ok = f"99KM{tag}1"
        nid_bad1 = f"99IS{tag}2"
        nid_bad2 = f"99FT{tag}3"

        rows = [
            [
                1, "kemnaker.pdf", "kemnaker.pdf", nid_ok, f"Pegawai Kemnaker {tag}", "Operator",
                "PLTU REMBANG", "Sertifikat-Sertifikasi/2026", "SERTIFIKASI",
                f"Lisensi K3 Operator Crane {tag}", "", "", "",
                "5/0332050626/AS.01.04.9.19/VI/2026", "1990-10-27", "2031-06-05", "VALID", "",
            ],
            [
                2, "back_ister.pdf", "back_ister.pdf", nid_bad1, f"Pegawai Ister {tag}", "Teknisi",
                "PLTU PAITON", "Sertifikat-Sertifikasi/2021/Pressure Relief Device", "SERTIFIKASI",
                f"Sertifikat Migas {tag}", "", "", "",
                "ister", "1990-03-13", "", "VALID", "",
            ],
            [
                3, "back_ftp.pdf", "back_ftp.pdf", nid_bad2, f"Pegawai FTP {tag}", "Operator",
                "CNG MUARA TAWAR", "Sertifikat-Sertifikasi/2019/OPERATOR GAS", "SERTIFIKASI",
                f"Sertifikat PPT Migas {tag}", "", "", "",
                "34.000008.19", "1993-08-17", "", "VALID", "",
            ],
        ]
        res = _import_xlsx(self.staff, rows, CERT_MGR_18_HEAD, mode="internal", dry_run=False)
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["inserted_count"], 1, body)
        self.assertEqual(body["error_count"], 2, body)

        db = SessionLocal()
        try:
            cert_ok = (
                db.query(Sertifikasi)
                .join(Pegawai, Pegawai.id_pegawai == Sertifikasi.id_pegawai)
                .filter(Pegawai.nid == nid_ok, Sertifikasi.deleted_at.is_(None))
                .first()
            )
            self.assertIsNotNone(cert_ok)
            self.assertEqual(cert_ok.tahun_sertifikasi, 2026)
            self.assertEqual(cert_ok.tgl_terbit, date(2026, 6, 5))
            self.assertEqual(cert_ok.tgl_expired, date(2031, 6, 5))
        finally:
            db.close()

    def test_03_fix_script_dry_run_commit_and_idempotency(self):
        tag = self._tag
        db = SessionLocal()
        try:
            jab = db.query(KodeJabatan).first()
            master = db.query(MasterJenisSertifikasi).first()
            self.assertIsNotNone(jab)
            self.assertIsNotNone(master)

            def _make_peg(nid_val: str, nama_val: str, unit_val: str = "PLTU REMBANG") -> Pegawai:
                existing_p = db.query(Pegawai).filter(Pegawai.nid == nid_val).first()
                if existing_p is not None:
                    existing_p.deleted_at = None
                    return existing_p
                p = Pegawai(
                    nid=nid_val,
                    nama_lengkap=nama_val,
                    id_jabatan=jab.id_jabatan,
                    email_korporat=f"{nid_val.lower()}.{tag.lower()}@plnnusantarapower.co.id",
                    unit_kerja=unit_val,
                    status_aktif=1,
                )
                db.add(p)
                db.flush()
                return p

            p_sup_non = _make_peg("NON-NID-2B9AE0325CF7", "SUPRIYANTO", "PT PLN Nusantara Power Services")
            p_sup_real = _make_peg("9013828RB", "SUPRIYANTO", "PLTU REMBANG")
            phase_a_nids = [
                ("9013831RB", "SYFAN PARTIYAS AKBAR", date(1990, 10, 15)),
                ("9013035RB", "EKO MARDIYANTO", date(1990, 10, 27)),
                ("9113042RB", "DIKO ALDILA AGUSTA", date(1991, 8, 29)),
                ("9315095RB", "ANDIK SETIYONO", date(1993, 10, 12)),
                ("9415105RB", "MOHAMAD SYAIFUL EFENDI", date(1994, 2, 28)),
                ("9413013RB", "ADITYA TRI ANGGORO PUTRO", date(1994, 2, 8)),
            ]

            # Sertifikat lain milik p_sup_non yang HARUS tetap pada p_sup_non
            other_non_cert = Sertifikasi(
                id_pegawai=p_sup_non.id_pegawai,
                id_jenis_sertifikasi=master.id_jenis_sertifikasi,
                nomor_sertifikat=f"PLTMH-{tag}",
                judul_sertifikasi=f"PELAKSANA UTAMA - unit PLTMH {tag}",
                tahun_sertifikasi=2025,
                tgl_terbit=date(2025, 6, 5),
                tgl_expired=date(2028, 6, 5),
                status_masa_berlaku="AKTIF",
            )
            db.add(other_non_cert)

            # Seed 7 Phase A
            spec0 = PHASE_A_SPECS[0]
            cert_43433 = Sertifikasi(
                id_pegawai=p_sup_non.id_pegawai,
                id_jenis_sertifikasi=master.id_jenis_sertifikasi,
                nomor_sertifikat=spec0["nomor_sertifikat"],
                judul_sertifikasi="Lisensi K3 Pesawat Angkat dan Pesawat Angkut - Operator Overhead Crane Kelas 3",
                tahun_sertifikasi=1990,
                tgl_terbit=date(1990, 9, 29),
                tgl_expired=spec0["tgl_expired"],
                status_masa_berlaku="AKTIF",
            )
            db.add(cert_43433)
            db.flush()

            dok_43433 = Dokumen(
                kategori="sertifikasi",
                ref_id=cert_43433.id_sertifikasi,
                id_pegawai=p_sup_non.id_pegawai,
                file_name="SUPRIYANTO_Lisensi_K3.pdf",
                mime_type="application/pdf",
                isi=b"%PDF-1.4\ntest\n",
                storage_backend="database",
                ukuran=14,
                ukuran_asli=14,
                sha256=hashlib.sha256(b"%PDF-1.4\ntest\n").hexdigest(),
            )
            db.add(dok_43433)
            db.flush()
            cert_43433.id_dokumen = dok_43433.id_dokumen

            seeded_a = [cert_43433]
            for spec, (nid_a, nama_a, dob_a) in zip(PHASE_A_SPECS[1:], phase_a_nids):
                peg_a = _make_peg(nid_a, nama_a)
                c = Sertifikasi(
                    id_pegawai=peg_a.id_pegawai,
                    id_jenis_sertifikasi=master.id_jenis_sertifikasi,
                    nomor_sertifikat=spec["nomor_sertifikat"],
                    judul_sertifikasi=f"Lisensi K3 {nid_a} {tag}",
                    tahun_sertifikasi=dob_a.year,
                    tgl_terbit=dob_a,
                    tgl_expired=spec["tgl_expired"],
                    status_masa_berlaku="AKTIF",
                )
                db.add(c)
                seeded_a.append(c)

            # Seed 5 Phase B + dokumen yang tidak boleh ikut terhapus
            p_ferd = _make_peg("9016043UJ", "FERDIAN YUNANDA")
            p_riz = _make_peg("9016046UJ", "RIZKI RISDIONO")
            p_ari = _make_peg("9313022KP", "ARI AGUS PRASETO")

            seeded_b = []
            for idx_b, (peg_b, judul_b, nom_b, thn_b, dob_b) in enumerate([
                (p_ferd, "Sertifikat Kompetensi Kerja LSP PPSDM Migas", "ister", 1990, date(1990, 3, 13)),
                (p_ferd, "Sertifikat Kompetensi Kerja LSP PPSDM Migas Bagian 2", "ister", 1990, date(1990, 3, 13)),
                (p_riz, "Sertifikat Kompetensi LSP PPSDM Migas", "ister", 1990, date(1990, 11, 1)),
                (p_riz, "Sertifikat Kompetensi LSP PPSDM Migas Bagian 2", "ister", 1990, date(1990, 11, 1)),
                (p_ari, "Sertifikat Kompetensi Kerja LSP PPT Migas", "34.000008.19", 1993, date(1993, 8, 17)),
            ]):
                cb = Sertifikasi(
                    id_pegawai=peg_b.id_pegawai,
                    id_jenis_sertifikasi=master.id_jenis_sertifikasi,
                    nomor_sertifikat=nom_b,
                    judul_sertifikasi=judul_b,
                    tahun_sertifikasi=thn_b,
                    tgl_terbit=dob_b,
                    tgl_expired=date(thn_b + 3, dob_b.month, dob_b.day),
                    status_masa_berlaku="EXPIRED",
                )
                db.add(cb)
                db.flush()
                db_dok = Dokumen(
                    kategori="sertifikasi",
                    ref_id=cb.id_sertifikasi,
                    id_pegawai=peg_b.id_pegawai,
                    file_name=f"migas_{idx_b}.pdf",
                    mime_type="application/pdf",
                    isi=b"%PDF-1.4\nmigas\n",
                    storage_backend="database",
                    ukuran=15,
                    ukuran_asli=15,
                    sha256=hashlib.sha256(f"migas_{idx_b}".encode()).hexdigest(),
                )
                db.add(db_dok)
                db.flush()
                cb.id_dokumen = db_dok.id_dokumen
                seeded_b.append((cb, db_dok))

            # Seed 1 Phase C (2006 Log Book tanpa PDF)
            p_eko = _make_peg("8813801RB", "EKO WAHYUDI")
            cert_2006 = Sertifikasi(
                id_pegawai=p_eko.id_pegawai,
                id_jenis_sertifikasi=master.id_jenis_sertifikasi,
                nomor_sertifikat="REG-8813801RB-DA37-2006",
                judul_sertifikasi="Log Book Kegiatan Coating Inspector",
                tahun_sertifikasi=2006,
                tgl_terbit=date(2006, 9, 1),
                tgl_expired=date(2011, 9, 1),
                status_masa_berlaku="EXPIRED",
                id_dokumen=None,
            )
            db.add(cert_2006)
            db.commit()

            # 1. Dry-run tidak mengubah database
            dry = run_fix(db, commit=False, actor_nid="ADMIN")
            self.assertEqual(dry["phase_a_count"], 7, dry)
            self.assertEqual(dry["phase_b_count"], 5, dry)
            self.assertEqual(dry["phase_c_count"], 1, dry)
            self.assertEqual(dry["total_candidates"], 13, dry)
            self.assertEqual(dry["blockers"], [], dry)

            db.refresh(cert_43433)
            self.assertEqual(cert_43433.tahun_sertifikasi, 1990)
            self.assertEqual(cert_43433.id_pegawai, p_sup_non.id_pegawai)
            for cb, _ in seeded_b:
                db.refresh(cb)
                self.assertIsNone(cb.deleted_at)
            db.refresh(cert_2006)
            self.assertIsNone(cert_2006.deleted_at)

            # 2. Commit menerapkan seluruh fase atomik
            res = run_fix(db, commit=True, actor_nid="ADMIN")
            self.assertEqual(res["mode"], "commit")
            self.assertEqual(res["phase_a_count"], 7)
            self.assertEqual(res["phase_b_count"], 5)
            self.assertEqual(res["phase_c_count"], 1)

            for cert_a, spec in zip(seeded_a, PHASE_A_SPECS):
                db.refresh(cert_a)
                self.assertIsNone(cert_a.deleted_at)
                self.assertEqual(cert_a.tahun_sertifikasi, 2026)
                self.assertEqual(cert_a.tgl_terbit, spec["tgl_terbit"])
                self.assertEqual(cert_a.tgl_expired, spec["tgl_expired"])
                self.assertEqual(cert_a.status_masa_berlaku, "AKTIF")

            db.refresh(cert_43433)
            db.refresh(dok_43433)
            db.refresh(other_non_cert)
            self.assertEqual(cert_43433.id_pegawai, p_sup_real.id_pegawai)
            self.assertEqual(dok_43433.id_pegawai, p_sup_real.id_pegawai)
            self.assertTrue(dok_43433.file_name.startswith("9013828RB_"))
            # Sertifikat lain milik NON-NID tetap utuh
            self.assertEqual(other_non_cert.id_pegawai, p_sup_non.id_pegawai)
            self.assertIsNone(other_non_cert.deleted_at)

            for cb, db_dok in seeded_b:
                db.refresh(cb)
                self.assertIsNotNone(cb.deleted_at)
                self.assertIsNotNone(
                    db.query(Dokumen).filter(Dokumen.id_dokumen == db_dok.id_dokumen).first()
                )

            db.refresh(cert_2006)
            self.assertIsNotNone(cert_2006.deleted_at)

            audit = (
                db.query(AuditLog)
                .filter(AuditLog.aksi == "PERBAIKAN_SERTIFIKAT_TTL_1990AN")
                .order_by(AuditLog.id_audit.desc())
                .first()
            )
            self.assertIsNotNone(audit)

            # 3. Idempotent: run kedua melaporkan 0 kandidat
            again = run_fix(db, commit=False, actor_nid="ADMIN")
            self.assertEqual(again["total_candidates"], 0, again)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
