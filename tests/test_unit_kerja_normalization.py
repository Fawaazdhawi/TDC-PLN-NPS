# ============================================================================
# KATEGORI        : TESTING - SANITASI & NORMALISASI UNIT KERJA IMPOR & DB
# FUNGSI          : Menguji normalize_unit_kerja(), perlindungan unit Ellipse
#                   saat impor cert-manager, standar 10-kolom, serta skrip
#                   pembersihan idempoten scripts/cleanup_unit_kerja.py.
# CARI            : [CARI: test unit kerja normalization, ocr noise, cleanup_unit_kerja]
# TITIK UBAH UTAMA: TestUnitKerjaNormalization
# ============================================================================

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
from config.timeutil import today_wib  # noqa: E402
from models import KodeJabatan, Pegawai  # noqa: E402
from scripts.cleanup_unit_kerja import run_cleanup  # noqa: E402
from services.import_service import (  # noqa: E402
    DEFAULT_INTERNAL_UNIT_FALLBACK,
    normalize_unit_kerja,
)

client = TestClient(app)

CERT_MGR_17_HEAD = [
    "No", "File Asal", "Nama File Baru", "NID", "Nama Pegawai", "Jabatan", "Unit Kerja",
    "Tipe Dokumen", "Judul Sertifikat / Pelatihan", "Level (Khusus SKP)", "Peran Kompetensi (Khusus SKP)",
    "Resource Code", "Nomor Sertifikat", "Tanggal Terbit", "Tanggal Expired",
    "Status Validasi", "Keterangan / Alasan Review",
]
STD_HEAD = [
    "NID", "Nama_Pegawai", "Email_Korporat", "Kode_Jabatan", "Kategori_Data",
    "Kode_Sertifikasi", "Nomor_Sertifikat", "Judul_Sertifikasi_Atau_Pelatihan",
    "Tahun", "Tanggal_Terbit_Atau_Mulai", "Unit_Kerja",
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


def _import_xlsx(headers, rows, head, mode="internal", dry_run=False, fname="import.xlsx"):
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


class TestUnitKerjaNormalization(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tag = "".join(chr(65 + (b % 26)) for b in os.urandom(4))
        cls.staff = _login("9210002B")

    def test_01_normalize_unit_kerja_rejects_noise_and_canonicalizes_aliases(self):
        known = {
            "pltu ropa": "PLTU ROPA",
            "pltu rembang": "PLTU REMBANG",
            "pltu indramayu": "PLTU INDRAMAYU",
            "pltu paiton": "PLTU PAITON",
            "pltmg sumbawa": "PLTMG SUMBAWA",
            "pltmg arun": "PLTMG ARUN",
        }
        fb = DEFAULT_INTERNAL_UNIT_FALLBACK

        # Sampah OCR, nama orang, angka murni, nomor surat, typo PJB Academy
        garbage_cases = [
            ("10", "MARINA R. ROMPAS"),
            ("ABDU RAZZAAQ", "ABDU RAZZAAQ"),
            ("DenikPutri Perdani", "KUSTIANSYAH REZA RAMDHANI"),
            ("BAHARUDIN", "Multiple Participants (12)"),
            ("NO:302/334/PJAC/IV/2019", "A DJATI PRASETYO"),
            ("Place, date of birth", "ABDUL AZIS TABA, S.E."),
            ("Plan", "8210144RB - Dwi Nur Rochim - PMKDC"),
            ("FTP", "NAUFAL FAADHILAH"),
            ("Sertifikasi", "Sertifikasi"),
            ("Services", "Kolektif (8 Peserta)"),
            ("FJ3 ACAOEMY", "HILMAN AZIZ TAMIMI"),
            ("PJB ACADEMY", "MUHAMMAD BARDAN"),
            ("PJBACADEMY", "DEDY"),
            ("PJBACABEMY", "MUHAMMAD PRAMONO"),
            ("PJr AN", "HENDRA IRAWAN"),
            ("PJB SEM", "ADITYA DANISWORO"),
            ("UJLJ", "NAMA"),
            ("PLTD Besar", "NAMA"),
            ("PLTD kecil", "NAMA"),
            ("PLTU 600 MW", "NAMA"),
        ]
        for raw_u, nama in garbage_cases:
            with self.subTest(raw_u=raw_u):
                self.assertEqual(
                    normalize_unit_kerja(raw_u, nama_pegawai=nama, known_units_ci=known, strict_ocr=True, fallback=fb),
                    fb,
                )

        # Kanonisasi alias & kapitalisasi
        alias_cases = [
            ("PLTU Ropa", "PLTU ROPA"),
            ("UBJOM PLTU REMBANG", "PLTU REMBANG"),
            ("PLTU 3x330 MW Indramayu", "PLTU INDRAMAYU"),
            ("PLTMG Sumbawa Batch 1", "PLTMG SUMBAWA"),
            ("PLTMG ARUN EKSISTING", "PLTMG ARUN"),
            ("PT. PJB Services", DEFAULT_INTERNAL_UNIT_FALLBACK),
            ("PT. PEMBANGKITAN JAWA BALI SERVICES", DEFAULT_INTERNAL_UNIT_FALLBACK),
            ("PLTU batu bara", "PLTU BATUBARA"),
            ("PLTMG Sumbagut", "PLTMG SUMBAGUT"),
            ("Divisi TDC Pusat", "Divisi TDC Pusat"),
            ("Umum / Eksternal", "Umum / Eksternal"),
            ("NON BSO", "NON BSO"),
        ]
        for raw_u, expected in alias_cases:
            with self.subTest(raw_u=raw_u):
                self.assertEqual(
                    normalize_unit_kerja(raw_u, known_units_ci=known, strict_ocr=True, fallback=fb),
                    expected,
                )

    def test_02_import_sanitizes_cert_manager_and_protects_ellipse_unit(self):
        tag = self._tag
        this_yr = today_wib().year
        ellipse_nid = f"99EL{tag}1"
        std_nid = f"99ST{tag}1"

        db = SessionLocal()
        try:
            jab = db.query(KodeJabatan).first()
            self.assertIsNotNone(jab)
            peg_ellipse = Pegawai(
                nid=ellipse_nid,
                nama_lengkap=f"Pegawai Ellipse {tag}",
                id_jabatan=jab.id_jabatan,
                email_korporat=f"ellipse.{tag.lower()}@plnnusantarapower.co.id",
                unit_kerja="PLTU PAITON",
                direktorat="DIT O&M",
                status_aktif=1,
            )
            db.add(peg_ellipse)
            db.commit()
        finally:
            db.close()

        # 1. Impor Cert-Manager dengan Unit Kerja sampah + percobaan timpa unit pegawai Ellipse tahun berjalan
        rows_cm = [
            [1, "f1.pdf", "f1.pdf", "-", f"Abdu Razzaaq {tag}", "Staff", f"Abdu Razzaaq {tag}",
             "Pelatihan", f"Diklat Boiler {tag}", "-", "-", "", f"NOM-{tag}-1", f"{this_yr}-03-01", "", "VALID", ""],
            [2, "f2.pdf", "f2.pdf", f"99OC{tag}2", f"Marina {tag}", "Staff", "10",
             "Pelatihan", f"Diklat Turbin {tag}", "-", "-", "", f"NOM-{tag}-2", f"{this_yr}-03-02", "", "VALID", ""],
            [3, "f3.pdf", "f3.pdf", f"99OC{tag}3", f"Hilman {tag}", "Staff", "FJ3 ACAOEMY",
             "Pelatihan", f"Diklat K3 {tag}", "-", "-", "", f"NOM-{tag}-3", f"{this_yr}-03-03", "", "VALID", ""],
            [4, "f4.pdf", "f4.pdf", ellipse_nid, f"Pegawai Ellipse {tag}", "Staff", "PJB ACADEMY",
             "Pelatihan", f"Diklat Operasi {tag}", "-", "-", "", f"NOM-{tag}-4", f"{this_yr}-03-04", "", "VALID", ""],
        ]
        res_cm = _import_xlsx(self.staff, rows_cm, CERT_MGR_17_HEAD, mode="internal", dry_run=False)
        self.assertEqual(res_cm.status_code, 200, res_cm.text)
        self.assertEqual(res_cm.json().get("error_count", 0), 0, res_cm.json())

        # 2. Impor template baku 10 kolom dengan unit sah "UP Gresik" tetap terjaga
        rows_std = [
            [std_nid, f"Pegawai Standar {tag}", f"std.{tag.lower()}@plnnusantarapower.co.id",
             "JBT-KIT-01", "PELATIHAN", "", f"STD-{tag}-1", f"Pelatihan Baku {tag}",
             this_yr, f"{this_yr}-02-10", "UP Gresik"],
        ]
        res_std = _import_xlsx(self.staff, rows_std, STD_HEAD, mode="internal", dry_run=False)
        self.assertEqual(res_std.status_code, 200, res_std.text)
        self.assertEqual(res_std.json().get("error_count", 0), 0, res_std.json())

        db = SessionLocal()
        try:
            p_abdu = db.query(Pegawai).filter(Pegawai.nama_lengkap == f"Abdu Razzaaq {tag}", Pegawai.deleted_at.is_(None)).first()
            p_marina = db.query(Pegawai).filter(Pegawai.nid == f"99OC{tag}2", Pegawai.deleted_at.is_(None)).first()
            p_hilman = db.query(Pegawai).filter(Pegawai.nid == f"99OC{tag}3", Pegawai.deleted_at.is_(None)).first()
            p_ell = db.query(Pegawai).filter(Pegawai.nid == ellipse_nid, Pegawai.deleted_at.is_(None)).first()
            p_std = db.query(Pegawai).filter(Pegawai.nid == std_nid, Pegawai.deleted_at.is_(None)).first()

            self.assertEqual(p_abdu.unit_kerja, DEFAULT_INTERNAL_UNIT_FALLBACK)
            self.assertEqual(p_marina.unit_kerja, DEFAULT_INTERNAL_UNIT_FALLBACK)
            self.assertEqual(p_hilman.unit_kerja, DEFAULT_INTERNAL_UNIT_FALLBACK)
            self.assertEqual(p_ell.unit_kerja, "PLTU PAITON")
            self.assertEqual(p_std.unit_kerja, "UP Gresik")
        finally:
            db.close()

    def test_03_cleanup_script_merges_plan_and_normalizes_idempotently(self):
        tag = self._tag
        official_nid = f"99PL{tag}1"
        db = SessionLocal()
        try:
            jab = db.query(KodeJabatan).first()
            p_real = Pegawai(
                nid=official_nid,
                nama_lengkap=f"Dwi Rochim {tag}",
                id_jabatan=jab.id_jabatan,
                email_korporat=f"real.{tag.lower()}@plnnusantarapower.co.id",
                unit_kerja="WORKSHOP BALIKPAPAN",
                direktorat="DIT O&M",
                status_aktif=1,
            )
            p_dup_plan = Pegawai(
                nid=f"NON-NID-{tag}0001",
                nama_lengkap=f"{official_nid} - Dwi Rochim {tag} - PMKDC",
                id_jabatan=jab.id_jabatan,
                email_korporat=f"non-nid.{tag.lower()}@no-email.invalid",
                unit_kerja="Plan",
                status_aktif=1,
            )
            p_dirty = Pegawai(
                nid=f"NON-NID-{tag}0002",
                nama_lengkap=f"Pegawai Kotor {tag}",
                id_jabatan=jab.id_jabatan,
                email_korporat=f"non-nid.{tag.lower()}2@no-email.invalid",
                unit_kerja="PJBACADEMY",
                status_aktif=1,
            )
            db.add_all([p_real, p_dup_plan, p_dirty])
            db.commit()

            dry = run_cleanup(db, commit=False, actor_nid="ADMIN")
            self.assertTrue(any(m["target_nid"] == official_nid for m in dry["planned_merges"]))
            self.assertGreaterEqual(dry["unit_updates_count"], 1)

            res = run_cleanup(db, commit=True, actor_nid="ADMIN")
            self.assertGreaterEqual(res["merged_count"], 1)
            self.assertGreaterEqual(res["unit_updates_count"], 1)

            db.refresh(p_dup_plan)
            db.refresh(p_dirty)
            db.refresh(p_real)
            self.assertIsNotNone(p_dup_plan.deleted_at)
            self.assertEqual(p_dirty.unit_kerja, DEFAULT_INTERNAL_UNIT_FALLBACK)
            self.assertEqual(p_real.unit_kerja, "WORKSHOP BALIKPAPAN")

            again = run_cleanup(db, commit=False, actor_nid="ADMIN")
            self.assertEqual(again["plan_candidates_found"], 0)
            self.assertEqual(again["unit_updates_count"], 0)
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
