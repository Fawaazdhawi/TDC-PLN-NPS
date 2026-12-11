# ============================================================================
# KATEGORI        : TESTING - AUTO-MERGE PASANGAN SKP + KARTU/LISENSI K3
# FUNGSI          : Menguji normalisasi nomor sertifikat, klasifikasi SKP vs
#                   Kartu/Lisensi K3, pratinjau read-only, penggabungan PDF
#                   PyMuPDF, soft-delete Kartu redundan, audit_log, & idempotensi
#                   pada scripts/merge_skp_license_pairs.py.
# CARI            : [CARI: test merge skp license pairs, MERGE_SKP_LISENSI_K3]
# TITIK UBAH UTAMA: TestMergeSkpLicensePairs
# ============================================================================

from datetime import date
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

from config.database import SessionLocal, init_database  # noqa: E402
from models import (  # noqa: E402
    AuditLog,
    Dokumen,
    KodeJabatan,
    MasterJenisSertifikasi,
    Pegawai,
    Sertifikasi,
)
from scripts.merge_skp_license_pairs import (  # noqa: E402
    classify_k3_doc_role,
    normalize_cert_number,
    run_merge,
)
from services.dokumen_service import _import_pymupdf, create_dokumen, read_dokumen  # noqa: E402


def _make_pdf_bytes(num_pages: int, label: str) -> bytes:
    pymupdf = _import_pymupdf()
    assert pymupdf is not None, "PyMuPDF wajib terpasang untuk test merge SKP+Kartu"
    doc = pymupdf.open()
    try:
        for i in range(num_pages):
            page = doc.new_page(width=300, height=200)
            page.insert_text((36, 72), f"{label} - Hal {i + 1}")
        return doc.tobytes()
    finally:
        doc.close()


class TestMergeSkpLicensePairs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tag = os.urandom(3).hex().upper()
        init_database()

    def test_01_normalize_and_classify_helpers(self):
        self.assertEqual(
            normalize_cert_number("No. 5 / 1234 / AS.01.03 / V / 2024"),
            "51234AS0103V2024",
        )
        self.assertEqual(
            normalize_cert_number("Nomor: Reg. 5/1234/AS.01.03/V/2024"),
            "51234AS0103V2024",
        )
        self.assertEqual(normalize_cert_number("-"), "")
        self.assertEqual(normalize_cert_number("N/A"), "")
        self.assertEqual(normalize_cert_number("ABC"), "")
        self.assertEqual(normalize_cert_number("NODIGIT"), "")

        self.assertEqual(classify_k3_doc_role("SKP Penunjukan Ahli K3 Bidang Listrik"), "SKP")
        self.assertEqual(classify_k3_doc_role("Perpanjangan Penunjukan Ahli Keselamatan dan Kesehatan Kerja Umum"), "SKP")
        self.assertEqual(classify_k3_doc_role("Kartu Tanda Kewenangan Ahli K3 Umum"), "KARTU")
        self.assertEqual(classify_k3_doc_role("Lisensi K3 Petugas Peran Kebakaran"), "KARTU")
        self.assertIsNone(classify_k3_doc_role("SKP Perpanjangan Penunjukan dan Lisensi Ahli K3 Umum"))
        self.assertIsNone(classify_k3_doc_role("Ahli Keselamatan dan Kesehatan Kerja Umum"))

    def test_02_dry_run_commit_audit_and_idempotency(self):
        with SessionLocal() as db:
            jenis = db.query(MasterJenisSertifikasi).first()
            if jenis is None:
                jenis = MasterJenisSertifikasi(
                    kode_sertifikasi=f"TST-{self._tag}",
                    nama_sertifikasi="Ahli K3 Umum",
                    masa_berlaku_tahun=3,
                )
                db.add(jenis)
                db.flush()
            self.assertIsNotNone(jenis)

            jab = db.query(KodeJabatan).first()
            if jab is None:
                jab = KodeJabatan(kode_jabatan=f"JAB-{self._tag}", nama_jabatan="Engineer K3")
                db.add(jab)
                db.flush()

            peg_exact = Pegawai(
                nid=f"TST{self._tag}1",
                nama_lengkap=f"Pegawai Exact {self._tag}",
                id_jabatan=jab.id_jabatan,
                email_korporat=f"exact_{self._tag.lower()}@example.invalid",
                unit_kerja="PT PLN Nusantara Power Services",
            )
            peg_manual = Pegawai(
                nid=f"TST{self._tag}2",
                nama_lengkap=f"Pegawai Manual {self._tag}",
                id_jabatan=jab.id_jabatan,
                email_korporat=f"manual_{self._tag.lower()}@example.invalid",
                unit_kerja="PT PLN Nusantara Power Services",
            )
            peg_nopdf = Pegawai(
                nid=f"TST{self._tag}3",
                nama_lengkap=f"Pegawai NoPDF {self._tag}",
                id_jabatan=jab.id_jabatan,
                email_korporat=f"nopdf_{self._tag.lower()}@example.invalid",
                unit_kerja="PT PLN Nusantara Power Services",
            )
            db.add_all([peg_exact, peg_manual, peg_nopdf])
            db.flush()

            # 1) Pasangan 100% cocok (SKP 1 hal + Kartu 2 hal)
            skp_exact = Sertifikasi(
                id_pegawai=peg_exact.id_pegawai,
                id_jenis_sertifikasi=jenis.id_jenis_sertifikasi,
                nomor_sertifikat="No. 5 / 1234 / AS.01.03 / V / 2024",
                judul_sertifikasi=f"SKP Penunjukan Ahli K3 Umum {self._tag}",
                tahun_sertifikasi=2024,
                tgl_terbit=date(2024, 5, 10),
                tgl_expired=date(2027, 5, 10),
                status_masa_berlaku="AKTIF",
            )
            kartu_exact = Sertifikasi(
                id_pegawai=peg_exact.id_pegawai,
                id_jenis_sertifikasi=jenis.id_jenis_sertifikasi,
                nomor_sertifikat="5/1234/AS.01.03/V/2024",
                judul_sertifikasi=f"Kartu Tanda Kewenangan Ahli K3 Umum {self._tag}",
                tahun_sertifikasi=2024,
                tgl_terbit=date(2024, 5, 10),
                tgl_expired=date(2027, 5, 10),
                status_masa_berlaku="AKTIF",
            )

            # 2) Pasangan mirip tahun/domain tapi nomor BERBEDA -> wajib hanya masuk manual review
            skp_manual = Sertifikasi(
                id_pegawai=peg_manual.id_pegawai,
                id_jenis_sertifikasi=jenis.id_jenis_sertifikasi,
                nomor_sertifikat=f"5/9991{self._tag}/AS.01.03/V/2024",
                judul_sertifikasi=f"Penunjukan Ahli K3 Bidang Listrik {self._tag}",
                tahun_sertifikasi=2024,
                tgl_terbit=date(2024, 5, 1),
                tgl_expired=date(2027, 5, 1),
                status_masa_berlaku="AKTIF",
            )
            kartu_manual = Sertifikasi(
                id_pegawai=peg_manual.id_pegawai,
                id_jenis_sertifikasi=jenis.id_jenis_sertifikasi,
                nomor_sertifikat=f"0460250124/F-ALST/{self._tag}",
                judul_sertifikasi=f"Kartu Tanda Kewenangan Ahli K3 Bidang Listrik {self._tag}",
                tahun_sertifikasi=2024,
                tgl_terbit=date(2024, 5, 1),
                tgl_expired=date(2027, 5, 1),
                status_masa_berlaku="AKTIF",
            )

            # 3) Pasangan nomor sama tapi Kartu tidak punya id_dokumen -> wajib dilewati
            skp_nopdf = Sertifikasi(
                id_pegawai=peg_nopdf.id_pegawai,
                id_jenis_sertifikasi=jenis.id_jenis_sertifikasi,
                nomor_sertifikat=f"5/7777{self._tag}/AS.01.04/VI/2024",
                judul_sertifikasi=f"SKP Penunjukan Ahli K3 Kimia {self._tag}",
                tahun_sertifikasi=2024,
                tgl_terbit=date(2024, 6, 1),
                tgl_expired=date(2027, 6, 1),
                status_masa_berlaku="AKTIF",
            )
            kartu_nopdf = Sertifikasi(
                id_pegawai=peg_nopdf.id_pegawai,
                id_jenis_sertifikasi=jenis.id_jenis_sertifikasi,
                nomor_sertifikat=f"5/7777{self._tag}/AS.01.04/VI/2024",
                judul_sertifikasi=f"Lisensi Ahli K3 Kimia {self._tag}",
                tahun_sertifikasi=2024,
                tgl_terbit=date(2024, 6, 1),
                tgl_expired=date(2027, 6, 1),
                status_masa_berlaku="AKTIF",
                id_dokumen=None,
            )

            db.add_all([skp_exact, kartu_exact, skp_manual, kartu_manual, skp_nopdf, kartu_nopdf])
            db.flush()

            d_skp, _ = create_dokumen(
                db, "sertifikasi", skp_exact.id_sertifikasi, peg_exact.id_pegawai,
                "skp.pdf", _make_pdf_bytes(1, "SKP"), optimize=False,
            )
            d_kartu, _ = create_dokumen(
                db, "sertifikasi", kartu_exact.id_sertifikasi, peg_exact.id_pegawai,
                "kartu.pdf", _make_pdf_bytes(2, "KARTU"), optimize=False,
            )
            d_skp_np, _ = create_dokumen(
                db, "sertifikasi", skp_nopdf.id_sertifikasi, peg_nopdf.id_pegawai,
                "skp_np.pdf", _make_pdf_bytes(1, "SKP_NP"), optimize=False,
            )
            skp_exact.id_dokumen = d_skp.id_dokumen
            kartu_exact.id_dokumen = d_kartu.id_dokumen
            skp_nopdf.id_dokumen = d_skp_np.id_dokumen

            skp_exact_id = int(skp_exact.id_sertifikasi)
            kartu_exact_id = int(kartu_exact.id_sertifikasi)
            old_skp_dok_id = int(d_skp.id_dokumen)
            old_kartu_dok_id = int(d_kartu.id_dokumen)
            skp_manual_id = int(skp_manual.id_sertifikasi)
            kartu_manual_id = int(kartu_manual.id_sertifikasi)
            kartu_nopdf_id = int(kartu_nopdf.id_sertifikasi)
            db.commit()

        # Dry-run awal
        dry_before = run_merge(dry_run=True, actor_nid="ADMIN")
        self.assertEqual(dry_before["exact_match_count"], 1)
        self.assertGreaterEqual(dry_before["skipped_missing_pdf_count"], 1)
        self.assertGreaterEqual(dry_before["manual_review_count"], 1)
        self.assertEqual(dry_before["merged_count"], 0)

        # Commit
        committed = run_merge(dry_run=False, actor_nid="ADMIN")
        self.assertEqual(committed["failed_count"], 0, committed["errors"])
        self.assertEqual(committed["merged_count"], 1)
        self.assertEqual(committed["soft_deleted_kartu_count"], 1)

        with SessionLocal() as db:
            skp_after = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == skp_exact_id).first()
            kartu_after = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == kartu_exact_id).first()
            self.assertIsNotNone(skp_after)
            self.assertIsNone(skp_after.deleted_at)
            self.assertIsNotNone(skp_after.id_dokumen)
            self.assertNotEqual(int(skp_after.id_dokumen), old_skp_dok_id)

            self.assertIsNotNone(kartu_after)
            self.assertIsNotNone(kartu_after.deleted_at)

            # Dokumen lama tidak boleh di-hard-delete
            self.assertIsNotNone(db.query(Dokumen).filter(Dokumen.id_dokumen == old_skp_dok_id).first())
            self.assertIsNotNone(db.query(Dokumen).filter(Dokumen.id_dokumen == old_kartu_dok_id).first())

            # PDF gabungan memiliki tepat 1 + 2 = 3 halaman
            merged_read = read_dokumen(db, skp_after.id_dokumen)
            self.assertIsNotNone(merged_read)
            pymupdf = _import_pymupdf()
            mdoc = pymupdf.open(stream=merged_read["bytes"], filetype="pdf")
            try:
                self.assertEqual(mdoc.page_count, 3)
            finally:
                mdoc.close()

            # Baris manual review & tanpa PDF tetap aktif (tidak disentuh)
            self.assertIsNone(db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == skp_manual_id).first().deleted_at)
            self.assertIsNone(db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == kartu_manual_id).first().deleted_at)
            self.assertIsNone(db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == kartu_nopdf_id).first().deleted_at)

            # Audit log tercatat atomik
            audit_row = (
                db.query(AuditLog)
                .filter(
                    AuditLog.aksi == "MERGE_SKP_LISENSI_K3",
                    AuditLog.entitas == "sertifikasi",
                    AuditLog.entitas_id == str(skp_exact_id),
                )
                .first()
            )
            self.assertIsNotNone(audit_row)

        # Idempoten: dry-run ulang wajib 0 exact_match_count
        dry_after = run_merge(dry_run=True, actor_nid="ADMIN")
        self.assertEqual(dry_after["exact_match_count"], 0)


if __name__ == "__main__":
    unittest.main()
