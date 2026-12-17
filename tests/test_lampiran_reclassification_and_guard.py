# ============================================================================
# KATEGORI        : TESTING - REKLASIFIKASI LAMPIRAN KEGIATAN & GUARD UNGGAH
# FUNGSI          : Menguji guard permanen anti-regresi pada lampiran_service
#                   (tolak kategori Error Excel / PELATIHAN / SERTIFIKASI /
#                   Dokumen Eksternal dan tahun kedaluwarsa > tahun berjalan+1)
#                   serta siklus penuh audit_lampiran_misclassification +
#                   fix_lampiran_misclassification (dry-run, commit, pangkas
#                   bundel DJK, merge kartu PPPA, link no-PDF, promosi,
#                   idempotensi, & rollback).
# CARI            : [CARI: test lampiran reclassification, test lampiran guard, DJK trim]
# TITIK UBAH UTAMA: TestLampiranReclassificationAndGuard
# ============================================================================

from datetime import date, timedelta
import os
from pathlib import Path
import sys
import tempfile
import unittest

import pymupdf

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

from fastapi.testclient import TestClient  # noqa: E402

from config.database import SessionLocal  # noqa: E402
from config.timeutil import today_wib  # noqa: E402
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
)
from models.sertifikat_eksternal import SertifikatEksternal  # noqa: E402
from scripts.audit_lampiran_misclassification import (  # noqa: E402
    _extract_pages_from_session,
    _load_db_snapshot_from_session,
    build_manifest,
)
from scripts.fix_lampiran_misclassification import apply_manifest, rollback_manifest  # noqa: E402
from services.dokumen_service import create_dokumen, read_dokumen  # noqa: E402
from services.lampiran_service import is_disallowed_lampiran_kategori  # noqa: E402

client = TestClient(app)


def _login(nid: str, pw: str = "pln12345") -> dict:
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _make_pdf_pages(page_texts: list[str]) -> bytes:
    doc = pymupdf.open()
    for text in page_texts:
        page = doc.new_page()
        page.insert_text((48, 72), text)
    raw = doc.tobytes()
    doc.close()
    return raw


class TestLampiranReclassificationAndGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.staff = _login("9210002B")

    def setUp(self):
        with SessionLocal() as db:
            db.query(LampiranKegiatan).delete(synchronize_session=False)
            db.query(SertifikatEksternal).filter(
                SertifikatEksternal.nomor_sertifikat.like("EXT-LAMP-UJI%")
            ).delete(synchronize_session=False)
            db.query(SertifikatEksternal).filter(
                SertifikatEksternal.source_origin.in_(["MIGRATED_LAMPIRAN_RESCUE", "MIGRATED_LAMPIRAN_BUNDLE"])
            ).delete(synchronize_session=False)
            db.commit()

    def test_01_upload_guard_rejects_certificate_categories_and_future_years(self):
        pdf_bytes = _make_pdf_pages(["Lampiran Uji Guard"])
        for bad_kat in (
            "Error Excel (SERTIFIKASI)",
            "Error Excel (PELATIHAN)",
            "PELATIHAN (Tanpa Master)",
            "SERTIFIKASI (Tanpa Master)",
            "PELATIHAN",
            "Dokumen Eksternal/Arsip",
            "Dokumen Eksternal",
        ):
            self.assertTrue(is_disallowed_lampiran_kategori(bad_kat), bad_kat)
            r = client.post(
                "/api/lampiran/upload",
                headers=self.staff,
                data={"subfolder_ftp": "2026/UJI_GUARD", "kategori_lampiran": bad_kat, "tahun": "2026"},
                files={"file": ("uji.pdf", pdf_bytes, "application/pdf")},
            )
            self.assertEqual(r.status_code, 422, f"{bad_kat} -> {r.status_code}: {r.text}")

        # Tahun masa berlaku masa depan (> tahun berjalan + 1) ditolak
        future_yr = today_wib().year + 3
        r_yr = client.post(
            "/api/lampiran/upload",
            headers=self.staff,
            data={"subfolder_ftp": "2029/UJI_GUARD", "kategori_lampiran": "Surat Pengantar / Daftar Rekap", "tahun": str(future_yr)},
            files={"file": ("pppa_kartu.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(r_yr.status_code, 422, r_yr.text)

        # Kategori lampiran murni & tahun valid tetap lolos
        r_ok = client.post(
            "/api/lampiran/upload",
            headers=self.staff,
            data={"subfolder_ftp": "2026/UJI_GUARD", "kategori_lampiran": "Surat Pengantar / Daftar Rekap", "tahun": "2026"},
            files={"file": ("rekap_valid.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(r_ok.status_code, 200, r_ok.text)

    def test_02_full_reclassification_cycle_dry_run_commit_idempotent_and_rollback(self):
        today = today_wib()
        with SessionLocal() as db:
            # Siapkan pegawai uji internal aktif + kode jabatan + master jenis
            kj = db.query(KodeJabatan).first()
            if not kj:
                kj = KodeJabatan(kode_jabatan="UJI-KJ", nama_jabatan="Operator Uji", level_jabatan="Pelaksana")
                db.add(kj)
                db.flush()

            peg = db.query(Pegawai).filter_by(nid="9990001UJI").first()
            if not peg:
                peg = Pegawai(
                    nid="9990001UJI",
                    nama_lengkap="BUDI SANTOSO UJI",
                    email_korporat="budi.uji@plnnps.co.id",
                    id_jabatan=kj.id_jabatan,
                    unit_kerja="PLTU UJI",
                )
                db.add(peg)
                db.flush()

            mj = db.query(MasterJenisSertifikasi).filter_by(kode_sertifikasi="UJI-PPPA").first()
            if not mj:
                mj = MasterJenisSertifikasi(
                    kode_sertifikasi="UJI-PPPA",
                    nama_sertifikasi="Penanggung Jawab Pengendalian Pencemaran Air",
                    masa_berlaku_tahun=3,
                    lembaga_penerbit="BNSP / LSP Lingkungan Kehutanan",
                    kategori_bidang="K3",
                )
                db.add(mj)
                db.flush()

            # 1. Existing pelatihan tanpa PDF + duplikat PDF di lampiran
            pel_no_pdf = Pelatihan(
                id_pegawai=peg.id_pegawai,
                judul_pelatihan="Pelatihan Pengelolaan CEMS Uji",
                penyelenggara="PT PLN NPS",
                tahun_pelaksanaan=2024,
                is_non_expired=1,
                id_dokumen=None,
            )
            db.add(pel_no_pdf)
            db.flush()

            # 2. Existing eksternal tanpa PDF
            ext_no_pdf = SertifikatEksternal(
                nomor_sertifikat="EXT-LAMP-UJI-01",
                nama_peserta="Citra Mitra Uji",
                instansi="PT Mitra Uji",
                judul_pelatihan="Training Vibro Analysis Uji",
                penyelenggara="PT Eksternal",
                tgl_terbit=date(2023, 5, 1),
                masa_berlaku_tahun=0,
                status_masa_berlaku="ALWAYS_ACTIVE",
                id_dokumen=None,
            )
            db.add(ext_no_pdf)
            db.flush()

            # 3. Existing sertifikasi PPPA 2026 ber-PDF (target merge kartu kompetensi)
            pppa_main_pdf = _make_pdf_pages(["Sertifikat Kompetensi PPPA\nNo. E37021 2143 0 0009999 2026\nBUDI SANTOSO UJI", "Daftar Unit Kompetensi"])
            doc_pppa, _ = create_dokumen(
                db=db, kategori="sertifikasi", ref_id=9901, id_pegawai=peg.id_pegawai,
                file_name="pppa_utama.pdf", raw=pppa_main_pdf, optimize=False,
            )
            sert_pppa = Sertifikasi(
                id_pegawai=peg.id_pegawai,
                id_jenis_sertifikasi=mj.id_jenis_sertifikasi,
                nomor_sertifikat="E37021 2143 0 0009999 2026",
                judul_sertifikasi="Penanggung Jawab Pengendalian Pencemaran Air",
                tahun_sertifikasi=2026,
                tgl_terbit=date(2026, 5, 8),
                tgl_expired=date(2029, 5, 8),
                status_masa_berlaku="AKTIF",
                id_dokumen=doc_pppa.id_dokumen,
            )
            db.add(sert_pppa)
            db.flush()

            def _add_lamp(fn: str, kat: str, sub: str, thn: int | None, pdf_raw: bytes) -> LampiranKegiatan:
                row = LampiranKegiatan(
                    nama_file_asli=fn,
                    kategori_lampiran=kat,
                    subfolder_ftp=sub,
                    tahun=thn,
                    jumlah_halaman=None,
                    sha256="sha_" + fn + "_" + str(len(pdf_raw)),
                )
                db.add(row)
                db.flush()
                d, _ = create_dokumen(
                    db=db, kategori="lampiran_kegiatan", ref_id=row.id_lampiran, id_pegawai=None,
                    file_name=fn, raw=pdf_raw, optimize=False,
                )
                row.id_dokumen = d.id_dokumen
                doc_o = pymupdf.open(stream=pdf_raw, filetype="pdf")
                row.jumlah_halaman = doc_o.page_count
                doc_o.close()
                return row

            # Baris A: Pelatihan missing PDF
            l_pel = _add_lamp(
                "9990001UJI_BUDI SANTOSO UJI_Pelatihan Pengelolaan CEMS Uji.pdf",
                "PELATIHAN", "2024/CEMS", 2024,
                _make_pdf_pages(["Sertifikat Pelatihan Pengelolaan CEMS Uji\nDiberikan kepada: BUDI SANTOSO UJI"]),
            )
            # Baris B: Eksternal Tanpa Master missing PDF
            l_ext = _add_lamp(
                "Citra Mitra Uji_Training Vibro Analysis Uji.pdf",
                "PELATIHAN (Tanpa Master)", "2023/VIBRO", 2023,
                _make_pdf_pages(["Certificate of Completion\nCitra Mitra Uji\nTraining Vibro Analysis Uji"]),
            )
            # Baris C: Kartu Kompetensi PPPA 2026 salah tahun 2029
            l_card = _add_lamp(
                "9990001UJI_BUDI SANTOSO UJI_Penanggung Jawab Pengendalian Pencemaran Air.pdf",
                "Dokumen Eksternal/Arsip", "2029/pdf_internal", 2029,
                _make_pdf_pages(["Badan Nasional Sertifikasi Profesi\nKARTU KOMPETENSI\nBUDI SANTOSO UJI\n08/05/2029"]),
            )
            # Baris D: Noise KTP
            l_noise = _add_lamp(
                "BUDI SANTOSO UJI_KTP.pdf",
                "Error Excel (SERTIFIKASI)", "2024/NOISE", 2024,
                _make_pdf_pages(["PROVINSI JAWA TIMUR NIK 357800001"]),
            )
            # Baris E: Sertifikat baru Mitra -> promosi ke sertifikat_eksternal
            l_new_ext = _add_lamp(
                "Dika Mitra_Operator K3 Bulldozer.pdf",
                "Error Excel (PELATIHAN)", "2025/BULLDOZER", 2025,
                _make_pdf_pages(["KEMENTERIAN KETENAGAKERJAAN RI\nLISENSI K3 OPERATOR BULLDOZER\n1. DIKA MITRA\n3. PT MITRA KARYA PRIMA\nJakarta, 10 Maret 2025\nNomor: 5/0011220325/AS.01.04/III/2025"]),
            )
            # Baris F: Bundel DJK 10 halaman (2 hal cover+rekap + 4 pasang sertifikat F+B; 1 baru untuk BUDI SANTOSO UJI)
            djk_pages = [
                "Nomor : PS/777/SKP/2025\nTanggal : 15 Februari 2025\nHal : Penerbitan Sertifikat Kompetensi",
                "LAMPIRAN SURAT PENGANTAR PENGIRIMAN SERTIFIKAT\nLampiran No. PS/777/SKP/2025\n1. BUDI SANTOSO UJI",
                "PT. SKP Tenaga Listrik\nSertifikat Kompetensi\nNomor Sertifikat : 7771.0.07.P042.02.2025\nNama : BUDI SANTOSO UJI\nDeskripsi Jabatan : Mengoperasikan Turbin PLTU\nKUALIFIKASI.2.KITLTU\nPada tanggal 10 Februari 2025",
                "No Seri : 77710-022025-01\nRINCIAN UNIT KOMPETENSI\nA. Kompetensi Inti",
                "PT. SKP Tenaga Listrik\nSertifikat Kompetensi\nNomor Sertifikat : 7772.0.07.P042.02.2025\nNama : PESERTA LUAR DJK\nDeskripsi Jabatan : Mengoperasikan Boiler PLTU\nKUALIFIKASI.2.KITLTU\nPada tanggal 10 Februari 2025",
                "No Seri : 77711-022025-01\nRINCIAN UNIT KOMPETENSI\nA. Kompetensi Inti",
                "PT. SKP Tenaga Listrik\nSertifikat Kompetensi\nNomor Sertifikat : 7773.0.07.P042.02.2025\nNama : PESERTA LUAR DUA\nDeskripsi Jabatan : Mengoperasikan Boiler PLTU\nKUALIFIKASI.2.KITLTU\nPada tanggal 10 Februari 2025",
                "No Seri : 77712-022025-01\nRINCIAN UNIT KOMPETENSI\nA. Kompetensi Inti",
                "PT. SKP Tenaga Listrik\nSertifikat Kompetensi\nNomor Sertifikat : 7774.0.07.P042.02.2025\nNama : PESERTA LUAR TIGA\nDeskripsi Jabatan : Mengoperasikan Boiler PLTU\nKUALIFIKASI.2.KITLTU\nPada tanggal 10 Februari 2025",
                "No Seri : 77713-022025-01\nRINCIAN UNIT KOMPETENSI\nA. Kompetensi Inti",
            ]
            l_bundle = _add_lamp(
                "777_PLTU_UJI_BUNDLE.pdf",
                "Lampiran Kegiatan", "LAMPIRAN", None,
                _make_pdf_pages(djk_pages),
            )
            db.commit()

            # Build manifest dari DB
            snap = _load_db_snapshot_from_session(db)
            ocr_map = {
                str(it["id_lampiran"]): {
                    "page_count": it["jumlah_halaman"],
                    "pages": _extract_pages_from_session(db, it["id_dokumen"], max_pages=None),
                }
                for it in snap["meta"]
            }
            manifest = build_manifest(meta=snap["meta"], ocr_map=ocr_map, db_idx=snap["db_idx"], riwayat=snap["riwayat"])

            # 1. Dry-run -> 0 mutasi
            dry_res = apply_manifest(db, manifest=manifest, commit=False, actor_nid="8810001A", batch_id="uji_lamp_01")
            self.assertEqual(dry_res["mode"], "dry_run")
            self.assertEqual(dry_res["counts"].get("planned_LINK_EXISTING_NO_PDF"), 2)
            self.assertEqual(dry_res["counts"].get("planned_MERGE_COMPETENCY_CARD"), 1)
            self.assertEqual(dry_res["counts"].get("planned_SOFT_DELETE_NOISE"), 1)
            self.assertEqual(dry_res["counts"].get("planned_PROMOTE_TO_EKSTERNAL"), 1)
            self.assertEqual(dry_res["counts"].get("planned_TRIM_DJK_BUNDLE"), 1)
            self.assertIsNone(db.query(Pelatihan).get(pel_no_pdf.id_pelatihan).id_dokumen)

            with tempfile.TemporaryDirectory(prefix="tdc_lamp_fix_") as td:
                snap_file = Path(td) / "rollback.json"

                # 2. Commit
                com_res = apply_manifest(
                    db, manifest=manifest, commit=True, actor_nid="8810001A",
                    batch_id="uji_lamp_01", snapshot_out=snap_file,
                )
                self.assertEqual(com_res["counts"].get("linked_no_pdf"), 2)
                self.assertEqual(com_res["counts"].get("merged_competency_cards"), 1)
                self.assertEqual(com_res["counts"].get("noise_soft_deleted"), 1)
                self.assertEqual(com_res["counts"].get("promoted_sertifikat_eksternal"), 1)
                self.assertEqual(com_res["counts"].get("djk_bundles_trimmed"), 1)
                self.assertEqual(com_res["counts"].get("bundle_rescued_sertifikasi"), 1)
                self.assertEqual(com_res["counts"].get("bundle_rescued_sertifikat_eksternal"), 3)

                # Verifikasi link no-PDF berhasil
                db.expire_all()
                self.assertIsNotNone(db.query(Pelatihan).get(pel_no_pdf.id_pelatihan).id_dokumen)
                self.assertIsNotNone(db.query(SertifikatEksternal).get(ext_no_pdf.id_sertifikat_eksternal).id_dokumen)

                # Verifikasi merge PPPA jadi 3 halaman
                merged_pppa_doc = read_dokumen(db, db.query(Sertifikasi).get(sert_pppa.id_sertifikasi).id_dokumen, prefer_presigned=False)
                doc_chk = pymupdf.open(stream=merged_pppa_doc["bytes"], filetype="pdf")
                self.assertEqual(doc_chk.page_count, 3)
                doc_chk.close()

                # Verifikasi bundel DJK dipangkas tinggal 2 halaman (Cover + Daftar Rekap) & kategori bersih
                trimmed_lamp = db.query(LampiranKegiatan).get(l_bundle.id_lampiran)
                self.assertIsNone(trimmed_lamp.deleted_at)
                self.assertEqual(trimmed_lamp.jumlah_halaman, 2)
                self.assertEqual(trimmed_lamp.kategori_lampiran, "Surat Pengantar / Daftar Rekap")
                self.assertEqual(trimmed_lamp.tahun, 2025)
                trimmed_doc = read_dokumen(db, trimmed_lamp.id_dokumen, prefer_presigned=False)
                doc_trim = pymupdf.open(stream=trimmed_doc["bytes"], filetype="pdf")
                self.assertEqual(doc_trim.page_count, 2)
                doc_trim.close()

                # Verifikasi audit log tercatat
                aud = db.query(AuditLog).filter_by(aksi="REKLASIFIKASI_LAMPIRAN_KEGIATAN", entitas_id="uji_lamp_01").first()
                self.assertIsNotNone(aud)

                # 3. Idempoten: jalankan ulang audit -> hanya tersisa bundel yang sudah bersih (KEEP_AS_IS)
                snap2 = _load_db_snapshot_from_session(db)
                ocr2 = {
                    str(it["id_lampiran"]): {"page_count": it["jumlah_halaman"], "pages": _extract_pages_from_session(db, it["id_dokumen"])}
                    for it in snap2["meta"]
                }
                manifest2 = build_manifest(meta=snap2["meta"], ocr_map=ocr2, db_idx=snap2["db_idx"], riwayat=snap2["riwayat"])
                self.assertEqual(manifest2["actions"], [])
                self.assertEqual(manifest2["bucket_counts"], {"KEEP_AS_IS": 1})

                # 4. Rollback memulihkan seluruh state seperti semula
                rb_res = rollback_manifest(db, snapshot_path=snap_file, actor_nid="8810001A")
                self.assertEqual(rb_res["status"], "rolled_back")
                db.expire_all()
                self.assertIsNone(db.query(Pelatihan).get(pel_no_pdf.id_pelatihan).id_dokumen)
                self.assertIsNone(db.query(SertifikatEksternal).get(ext_no_pdf.id_sertifikat_eksternal).id_dokumen)
                self.assertEqual(db.query(LampiranKegiatan).get(l_bundle.id_lampiran).jumlah_halaman, 10)
                self.assertIsNone(db.query(LampiranKegiatan).get(l_noise.id_lampiran).deleted_at)
                self.assertIsNone(db.query(LampiranKegiatan).get(l_card.id_lampiran).deleted_at)
                self.assertIsNone(db.query(LampiranKegiatan).get(l_new_ext.id_lampiran).deleted_at)


if __name__ == "__main__":
    unittest.main(verbosity=2)
