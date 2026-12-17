# ============================================================================
# KATEGORI        : TESTING - AUDIT, PERBAIKAN & GUARD METADATA SERTIFIKAT
# FUNGSI          : Menguji sanitize_cert_title(), sanitize_penyelenggara(),
#                   integrasi guard impor internal/eksternal, serta siklus
#                   penuh fix_cert_metadata_anomalies.py (dry-run -> commit ->
#                   idempoten -> rollback).
# CARI            : [CARI: test cert metadata fix, guard boilerplate, rollback]
# TITIK UBAH UTAMA: TestCertMetadataFixAndGuard
# ============================================================================

from datetime import date
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import Workbook  # noqa: E402

from main import app  # noqa: E402
from config.database import SessionLocal  # noqa: E402
from models import (  # noqa: E402
    AuditLog,
    KodeJabatan,
    MasterJenisSertifikasi,
    Pegawai,
    Pelatihan,
    Sertifikasi,
)
from models.sertifikat_eksternal import SertifikatEksternal  # noqa: E402
from scripts.audit_cert_metadata_anomalies import classify_lembaga_anomalies, classify_title_anomalies  # noqa: E402
from scripts.fix_cert_metadata_anomalies import apply_fixes, rollback_fixes  # noqa: E402
from services.import_service import (  # noqa: E402
    is_boilerplate_or_junk_title,
    sanitize_cert_title,
    sanitize_penyelenggara,
)

client = TestClient(app)

INTERNAL_HEAD = [
    "NID", "Nama_Pegawai", "Email_Korporat", "Unit_Kerja", "Kategori_Data",
    "Kode_Sertifikasi", "Nomor_Sertifikat", "Judul_Sertifikasi_Atau_Pelatihan",
    "Penyelenggara", "Tahun", "Tanggal_Terbit_Atau_Mulai", "Tanggal_Selesai",
    "File_Asal",
]

EKSTERNAL_HEAD = [
    "Nama_Peserta", "Instansi", "Judul_Sertifikasi_Atau_Pelatihan",
    "Penyelenggara", "Nomor_Sertifikat", "Tanggal_Terbit_Atau_Mulai",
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


class TestCertMetadataFixAndGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tag = "".join(chr(65 + (b % 26)) for b in os.urandom(4))
        cls.staff = _login("9210002B")

    def test_01_sanitize_title_and_penyelenggara_unit(self):
        # Boilerplate ditolak bila tidak ada fallback valid
        for bad in (
            "Has successfully followed",
            "Has successfully attended",
            "Sebagai Peserta Pelatihan & Sertifikasi:",
            "Online Training. On April 29 - 30 and May 2, 2024",
            "Certificate af Competence",
            "LISENSI K3",
            "Blank Page (Reverse of Certificate)",
            "Meilan Agustin",
        ):
            nama_peg = "Meilan Agustin" if bad == "Meilan Agustin" else "Pegawai Uji"
            self.assertTrue(is_boilerplate_or_junk_title(bad, nama_pegawai=nama_peg), bad)
            _, err = sanitize_cert_title(bad, nama_pegawai=nama_peg)
            if bad == "Meilan Agustin":
                self.assertIsNotNone(err)
            elif bad != "Meilan Agustin":
                self.assertIsNotNone(err, bad)

        # Pemulihan dari File_Asal yang valid
        clean, err = sanitize_cert_title(
            "Has successfully followed",
            file_asal="9013828RB_Budi Santoso_Pembinaan Teknik K3 Ruang Terbatas.pdf",
            nama_pegawai="Budi Santoso",
        )
        self.assertIsNone(err)
        self.assertEqual(clean, "Pembinaan Teknik K3 Ruang Terbatas")

        # Pembersihan prefix boilerplate yang diikuti judul
        clean2, err2 = sanitize_cert_title(
            "Sebagai Peserta Pelatihan & Sertifikasi: Manajer Energi",
            nama_pegawai="Budi Santoso",
        )
        self.assertIsNone(err2)
        self.assertEqual(clean2, "Manajer Energi")

        # Normalisasi lembaga boilerplate/terpotong
        self.assertEqual(
            sanitize_penyelenggara(
                "Dengan ini menerangkan bahwa PT. SERTIFIKASI KOMPETENSI PEMBANGKITAN TENAGA LISTRIK sebagai Lembaga Sertifikasi"
            ),
            "PT. Sertifikasi Kompetensi Pembangkitan Tenaga Listrik",
        )
        self.assertEqual(
            sanitize_penyelenggara("DIREKTORAT JENDERAL PEMBINAAN PENGAWASAN KETENAGAKERJAAN DAN"),
            "Kementerian Ketenagakerjaan RI",
        )
        self.assertEqual(
            sanitize_penyelenggara("Offered by Dasindo Media, PT"),
            "Dale Carnegie Indonesia / PT. Dasindo Media",
        )
        self.assertEqual(sanitize_penyelenggara("Cash/Bank Receipt"), "")

    def test_02_audit_classifiers_detect_anomalies(self):
        self.assertIn("TITLE_BOILERPLATE_PHRASE", classify_title_anomalies("Has successfully attended"))
        self.assertIn("TITLE_DATE_AS_TITLE", classify_title_anomalies("Online Training. On April 29 - 30 and May 2, 2024"))
        self.assertIn("TITLE_GENERIC_PREFIX", classify_title_anomalies("Certificate af Competence"))
        self.assertIn("TITLE_TRAILING_STOPWORD", classify_title_anomalies("Petugas Pertolongan Pertama Pada Kecelakaan (P3K) di"))
        self.assertIn(
            "LEMBAGA_TRUNCATED_STOPWORD",
            classify_lembaga_anomalies("DIREKTORAT JENDERAL PEMBINAAN PENGAWASAN KETENAGAKERJAAN DAN"),
        )

    def test_03_import_guard_blocks_boilerplate_and_normalizes_lembaga(self):
        nid_ok = f"99{self._tag}01"
        nid_bad = f"99{self._tag}02"
        rows = [
            [
                nid_bad, "Uji Boilerplate", f"bad.{self._tag.lower()}@plnnps.co.id", "Kantor Pusat",
                "SERTIFIKASI", "", "REG-BAD-1", "Has successfully followed",
                "DIREKTORAT JENDERAL PEMBINAAN PENGAWASAN KETENAGAKERJAAN DAN",
                2025, "2025-05-01", "2028-05-01", "Has successfully followed.pdf",
            ],
            [
                nid_ok, "Uji Valid Guard", f"ok.{self._tag.lower()}@plnnps.co.id", "Kantor Pusat",
                "SERTIFIKASI", "", "ister", "Ahli K3 Umum Terverifikasi",
                "DIREKTORAT JENDERAL PEMBINAAN PENGAWASAN KETENAGAKERJAAN DAN",
                2025, "2025-05-01", "2028-05-01", "",
            ],
        ]
        res = client.post(
            "/api/import/excel?dry_run=false&mode=internal",
            files={"file": ("guard_test.xlsx", _xlsx(rows, INTERNAL_HEAD), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=self.staff,
        )
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(len(body.get("errors") or []), 1)
        self.assertIn("boilerplate", body["errors"][0]["pesan"].lower())
        self.assertEqual(body.get("inserted_count"), 1)

        db = SessionLocal()
        try:
            bad_master = (
                db.query(MasterJenisSertifikasi)
                .filter(MasterJenisSertifikasi.kode_sertifikasi.ilike("%HASSUCCESSFULLY%"))
                .first()
            )
            self.assertIsNone(bad_master)
            ok_cert = (
                db.query(Sertifikasi)
                .join(Pegawai, Pegawai.id_pegawai == Sertifikasi.id_pegawai)
                .filter(Pegawai.nid == nid_ok, Sertifikasi.deleted_at.is_(None))
                .first()
            )
            self.assertIsNotNone(ok_cert)
            self.assertNotEqual(ok_cert.nomor_sertifikat, "ister")
            self.assertEqual(ok_cert.master_jenis.lembaga_penerbit, "Kementerian Ketenagakerjaan RI")
        finally:
            db.close()

        # Uji guard pada import eksternal
        ext_rows = [
            ["Peserta Eksternal Uji", "PT Eksternal", "Sebagai Peserta Pelatihan:", "Dasindo Media, PT", f"EXT-BAD-{self._tag}", "2025-06-01"],
        ]
        res_ext = client.post(
            "/api/import/excel?dry_run=false&mode=eksternal",
            files={"file": ("guard_ext.xlsx", _xlsx(ext_rows, EKSTERNAL_HEAD), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=self.staff,
        )
        self.assertEqual(res_ext.status_code, 200, res_ext.text)
        self.assertEqual(len(res_ext.json().get("errors") or []), 1)

    def test_04_fix_script_dry_run_commit_idempotent_and_rollback(self):
        db = SessionLocal()
        try:
            jab = db.query(KodeJabatan).first()
            self.assertIsNotNone(jab)
            peg = Pegawai(
                nid=f"98{self._tag}99",
                nama_lengkap="Pegawai Fix Uji",
                id_jabatan=jab.id_jabatan,
                email_korporat=f"fix.{self._tag.lower()}@plnnps.co.id",
                unit_kerja="Kantor Pusat",
                status_aktif=1,
            )
            db.add(peg)
            db.flush()

            bad_master = MasterJenisSertifikasi(
                kode_sertifikasi=f"SKT-HASSUCCESSFULLYFOLLOWED-{self._tag}",
                nama_sertifikasi="Has successfully followed",
                masa_berlaku_tahun=3,
                lembaga_penerbit="DIREKTORAT JENDERAL PEMBINAAN PENGAWASAN KETENAGAKERJAAN DAN",
                kategori_bidang="K3",
            )
            db.add(bad_master)
            db.flush()

            sert = Sertifikasi(
                id_pegawai=peg.id_pegawai,
                id_jenis_sertifikasi=bad_master.id_jenis_sertifikasi,
                nomor_sertifikat="ister",
                judul_sertifikasi="Has successfully followed",
                tahun_sertifikasi=2024,
                tgl_terbit=date(2024, 3, 10),
                tgl_expired=date(2027, 3, 10),
                status_masa_berlaku="AKTIF",
            )
            pel = Pelatihan(
                id_pegawai=peg.id_pegawai,
                judul_pelatihan="Meilan Agustin",
                penyelenggara="Offered by Dasindo Media, PT",
                tahun_pelaksanaan=2025,
                tgl_mulai=date(2025, 7, 21),
                tgl_selesai=date(2025, 7, 22),
            )
            ext = SertifikatEksternal(
                nomor_sertifikat=f"EXT-FIX-{self._tag}",
                nama_peserta="Peserta Fix Eksternal",
                instansi="PT Luar",
                judul_pelatihan="Certificate af Competence",
                penyelenggara="Dengan ini menerangkan bahwa PT. SERTIFIKASI KOMPETENSI PEMBANGKITAN TENAGA LISTRIK sebagai Lembaga Sertifikasi",
                tgl_terbit=date(2024, 1, 10),
                masa_berlaku_tahun=3,
                tgl_expired=date(2027, 1, 10),
                status_masa_berlaku="AKTIF",
            )
            db.add_all([sert, pel, ext])
            db.commit()

            sert_m = [{
                "id_sertifikasi": sert.id_sertifikasi,
                "judul_baru_usulan": "Pembinaan Teknik K3 Ruang Terbatas - Petugas K3 Madya Ruang Terbatas",
                "kode_baru_usulan": f"SKT-PEMBINAANK3RUANGTERBATAS-{self._tag}",
                "lembaga_baru_usulan": "Kementerian Ketenagakerjaan RI",
                "nomor_baru_usulan": f"1624/PK3-CS.MDY/X/2024-{self._tag}",
                "confidence": "HIGH",
            }]
            pel_m = [{
                "id_pelatihan": pel.id_pelatihan,
                "judul_baru_usulan": "Training Attendance of Service Excellence",
                "lembaga_baru_usulan": "Dale Carnegie Indonesia / PT. Dasindo Media",
                "confidence": "HIGH",
            }]
            ext_m = [{
                "id_sertifikat_eksternal": ext.id_sertifikat_eksternal,
                "judul_baru_usulan": "Qualified Risk Management Officer (QRMO)",
                "lembaga_baru_usulan": "LSP Mitra Kalyana Sejahtera",
                "confidence": "MEDIUM",
            }]

            with tempfile.TemporaryDirectory() as tmpd:
                snap_path = Path(tmpd) / "rollback.json"

                # 1. Dry-run tidak mengubah DB
                r_dry = apply_fixes(
                    db,
                    sert_manifest=sert_m,
                    pel_manifest=pel_m,
                    ext_manifest=ext_m,
                    allowed_confidences={"HIGH", "MEDIUM"},
                    commit=False,
                )
                self.assertEqual(r_dry["sertifikasi_candidates"], 1)
                self.assertEqual(r_dry["pelatihan_candidates"], 1)
                self.assertEqual(r_dry["eksternal_candidates"], 1)
                db.refresh(sert)
                self.assertEqual(sert.judul_sertifikasi, "Has successfully followed")

                # 2. Commit menerapkan perubahan + menghapus master sampah + audit_log
                r_com = apply_fixes(
                    db,
                    sert_manifest=sert_m,
                    pel_manifest=pel_m,
                    ext_manifest=ext_m,
                    allowed_confidences={"HIGH", "MEDIUM"},
                    commit=True,
                    actor_nid="ADMIN",
                    snapshot_out=snap_path,
                )
                self.assertEqual(r_com["sertifikasi_updated"], 1)
                self.assertEqual(r_com["pelatihan_updated"], 1)
                self.assertEqual(r_com["eksternal_updated"], 1)
                self.assertGreaterEqual(r_com["masters_deleted_unreferenced"], 1)
                self.assertIsNone(
                    db.query(MasterJenisSertifikasi)
                    .filter(MasterJenisSertifikasi.kode_sertifikasi == f"SKT-HASSUCCESSFULLYFOLLOWED-{self._tag}")
                    .first()
                )
                self.assertTrue(snap_path.exists())

                db.refresh(sert)
                db.refresh(pel)
                db.refresh(ext)
                self.assertEqual(sert.judul_sertifikasi, "Pembinaan Teknik K3 Ruang Terbatas - Petugas K3 Madya Ruang Terbatas")
                self.assertEqual(sert.nomor_sertifikat, f"1624/PK3-CS.MDY/X/2024-{self._tag}")
                self.assertEqual(pel.judul_pelatihan, "Training Attendance of Service Excellence")
                self.assertEqual(pel.penyelenggara, "Dale Carnegie Indonesia / PT. Dasindo Media")
                self.assertEqual(ext.judul_pelatihan, "Qualified Risk Management Officer (QRMO)")
                self.assertEqual(ext.penyelenggara, "LSP Mitra Kalyana Sejahtera")

                audit_row = (
                    db.query(AuditLog)
                    .filter(AuditLog.aksi == "PERBAIKAN_METADATA_SERTIFIKAT", AuditLog.entitas_id == r_com["batch_id"])
                    .first()
                )
                self.assertIsNotNone(audit_row)

                # 3. Idempoten: dry-run ulang menghasilkan 0 kandidat
                r_again = apply_fixes(
                    db,
                    sert_manifest=sert_m,
                    pel_manifest=pel_m,
                    ext_manifest=ext_m,
                    allowed_confidences={"HIGH", "MEDIUM"},
                    commit=False,
                )
                self.assertEqual(r_again["sertifikasi_candidates"], 0)
                self.assertEqual(r_again["pelatihan_candidates"], 0)
                self.assertEqual(r_again["eksternal_candidates"], 0)

                # 4. Rollback memulihkan seluruh baris & master lama
                r_rb = rollback_fixes(db, snapshot_path=snap_path, actor_nid="ADMIN")
                self.assertEqual(r_rb["restored_sertifikasi"], 1)
                self.assertEqual(r_rb["restored_pelatihan"], 1)
                self.assertEqual(r_rb["restored_eksternal"], 1)
                self.assertGreaterEqual(r_rb["recreated_masters"], 1)

                db.refresh(sert)
                db.refresh(pel)
                db.refresh(ext)
                self.assertEqual(sert.judul_sertifikasi, "Has successfully followed")
                self.assertEqual(sert.nomor_sertifikat, "ister")
                self.assertEqual(pel.judul_pelatihan, "Meilan Agustin")
                self.assertEqual(ext.judul_pelatihan, "Certificate af Competence")
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
