"""Hermetic tests for Indonesian date-range parsing, reclassification/internal date preservation, and bulk duplicate guard."""
from datetime import date

import tests._isolated_env  # noqa: F401  # MUST be imported before app/db

import pymupdf

from config.database import Base, SessionLocal, engine
from models import KodeJabatan, Pegawai, Pelatihan, SertifikatEksternal
from services.dokumen_service import read_dokumen
from services.sertifikat_eksternal_service import (
    _parse_date_range_text,
    _parse_pelatihan_dates_from_ext,
    bulk_create_certificates,
    bulk_create_internal_pelatihan_certificates,
    create_internal_pelatihan_with_certificate,
    create_single_certificate,
    reclassify_external_to_internal,
)

Base.metadata.create_all(bind=engine)


def _ensure_jabatan(db):
    jbt = db.query(KodeJabatan).first()
    if not jbt:
        jbt = KodeJabatan(kode_jabatan="JBT-DEDUP-01", nama_jabatan="Engineer Uji", divisi_unit="TDC")
        db.add(jbt)
        db.commit()
        db.refresh(jbt)
    return jbt


def test_parse_date_range_text_formats():
    cases = [
        ("15-16 Desember 2026", (date(2026, 12, 15), date(2026, 12, 16))),
        ("4 – 7 Mei 2026", (date(2026, 5, 4), date(2026, 5, 7))),
        ("15 s.d. 16 Des 2026", (date(2026, 12, 15), date(2026, 12, 16))),
        ("15 & 16 Desember 2026", (date(2026, 12, 15), date(2026, 12, 16))),
        ("30 November - 2 Desember 2026", (date(2026, 11, 30), date(2026, 12, 2))),
        ("29 Desember 2026 - 2 Januari 2027", (date(2026, 12, 29), date(2027, 1, 2))),
        ("21 Desember 2026", (date(2026, 12, 21), date(2026, 12, 21))),
        ("2026-12-15 - 2026-12-16", (date(2026, 12, 15), date(2026, 12, 16))),
        ("15/12/2026 - 16/12/2026", (date(2026, 12, 15), date(2026, 12, 16))),
        ("Held on : 15-16 Desember 2026", (date(2026, 12, 15), date(2026, 12, 16))),
        ("invalid date text", (None, None)),
        ("", (None, None)),
    ]
    for raw, expected in cases:
        assert _parse_date_range_text(raw) == expected, f"Failed for {raw!r}"


def test_reclassify_preserves_indonesian_pelatihan_date_range():
    db = SessionLocal()
    try:
        jbt = _ensure_jabatan(db)
        nid = "8899001TST"
        peg = db.query(Pegawai).filter(Pegawai.nid == nid).first()
        if not peg:
            peg = Pegawai(
                nid=nid,
                nama_lengkap="PESERTA UJI BIOMASSA",
                unit_kerja="UP TEST",
                id_jabatan=jbt.id_jabatan,
                email_korporat="uji.biomassa@plnnps.test",
            )
            db.add(peg)
            db.commit()
            db.refresh(peg)

        # Langsung uji helper parser
        fake_cert = SertifikatEksternal(
            nomor_sertifikat="TEST-PARSE-01",
            nama_peserta=peg.nama_lengkap,
            judul_pelatihan="PELATIHAN PENGELOLAAN BAHAN BAKAR BIOMASSA",
            tgl_pelaksanaan="15-16 Desember 2026",
            tgl_terbit=date(2026, 12, 21),
        )
        assert _parse_pelatihan_dates_from_ext(fake_cert, {}) == (date(2026, 12, 15), date(2026, 12, 16))

        # Uji alur penuh reclassify_external_to_internal
        created = create_single_certificate(
            db,
            {
                "nomor_sertifikat": "9001/TDC/TEST/XII/2026",
                "nama_peserta": peg.nama_lengkap,
                "nid": nid,
                "instansi": "",
                "judul_pelatihan": "PELATIHAN UJI REKLASIFIKASI TANGGAL",
                "tgl_pelaksanaan": "15-16 Desember 2026",
                "tgl_terbit": "2026-12-21",
                "nama_penandatangan": "PENANDATANGAN UJI",
                "jabatan_penandatangan": "Manager TDC",
            },
            current_user={"nid": "ADMIN", "role": "admin", "id_user": 1},
        )
        ext_id = created["id_sertifikat_eksternal"]

        res = reclassify_external_to_internal(
            db,
            {
                "ids": [ext_id],
                "nid": nid,
                "target_type": "pelatihan",
            },
            current_user={"nid": "ADMIN", "role": "admin", "id_user": 1},
        )
        assert res["total_berhasil"] == 1
        pel_id = res["items"][0]["target_id"]
        pel = db.query(Pelatihan).filter(Pelatihan.id_pelatihan == pel_id).first()
        assert pel is not None
        assert pel.tgl_mulai == date(2026, 12, 15)
        assert pel.tgl_selesai == date(2026, 12, 16)
    finally:
        db.close()


def test_internal_pelatihan_generate_parses_tgl_pelaksanaan_range():
    db = SessionLocal()
    try:
        jbt = _ensure_jabatan(db)
        nid = "8899002TST"
        peg = db.query(Pegawai).filter(Pegawai.nid == nid).first()
        if not peg:
            peg = Pegawai(
                nid=nid,
                nama_lengkap="PESERTA UJI INTERNAL RANGE",
                unit_kerja="UP TEST",
                id_jabatan=jbt.id_jabatan,
                email_korporat="uji.internal.range@plnnps.test",
            )
            db.add(peg)
            db.commit()
            db.refresh(peg)

        out = create_internal_pelatihan_with_certificate(
            db,
            {
                "nid": nid,
                "judul_pelatihan": "PELATIHAN UJI RENTANG INTERNAL",
                "tgl_pelaksanaan": "15-16 Desember 2026",
                "tgl_terbit": "2026-12-21",
                "nama_penandatangan": "PENANDATANGAN UJI",
                "jabatan_penandatangan": "Manager TDC",
            },
            current_user={"nid": "ADMIN", "role": "admin", "id_user": 1},
        )
        assert out["tgl_mulai"] == "2026-12-15"
        assert out["tgl_selesai"] == "2026-12-16"

        doc = read_dokumen(db, out["id_dokumen"])
        assert doc and doc.get("bytes")
        pdf = pymupdf.open(stream=doc["bytes"], filetype="pdf")
        txt = pdf[0].get_text()
        pdf.close()
        assert "15-16 Desember 2026" in txt
        assert "15·16" not in txt
        assert "21 Desember 2026" in txt

        # Juga verifikasi lewat bulk_create_internal_pelatihan_certificates
        nid2 = "8899003TST"
        peg2 = db.query(Pegawai).filter(Pegawai.nid == nid2).first()
        if not peg2:
            peg2 = Pegawai(
                nid=nid2,
                nama_lengkap="PESERTA UJI BULK INTERNAL",
                unit_kerja="UP TEST",
                id_jabatan=jbt.id_jabatan,
                email_korporat="uji.bulk.internal@plnnps.test",
            )
            db.add(peg2)
            db.commit()
            db.refresh(peg2)

        bulk_res = bulk_create_internal_pelatihan_certificates(
            db,
            rows=[{"nid": nid2}],
            default_meta={
                "judul_pelatihan": "PELATIHAN UJI BULK RENTANG",
                "tgl_pelaksanaan": "4 – 7 Mei 2026",
                "tgl_terbit": "2026-05-10",
                "nama_penandatangan": "PENANDATANGAN UJI",
                "jabatan_penandatangan": "Manager TDC",
            },
            current_user={"nid": "ADMIN", "role": "admin", "id_user": 1},
        )
        assert bulk_res["total_berhasil"] == 1
        assert bulk_res["items"][0]["tgl_mulai"] == "2026-05-04"
        assert bulk_res["items"][0]["tgl_selesai"] == "2026-05-07"
    finally:
        db.close()


def test_bulk_create_certificates_blocks_duplicates_and_allows_distinct_nids():
    db = SessionLocal()
    try:
        meta = {
            "judul_pelatihan": "PELATIHAN ANTI DUPLIKAT UJI",
            "tgl_pelaksanaan": "15-16 Desember 2026",
            "tgl_terbit": "2026-12-21",
            "nama_penandatangan": "PENANDATANGAN UJI",
            "jabatan_penandatangan": "Manager TDC",
        }
        # 1. Dalam 1 batch: baris duplikat (NID kosong vs sama) harus tertolak, namun 2 NID berbeda tetap lolos
        rows = [
            {"nama_peserta": "BUDI SANTOSO", "nid": "8111001AB"},
            {"nama_peserta": "BUDI SANTOSO", "nid": ""},  # duplikat nama tanpa NID
            {"nama_peserta": "BUDI SANTOSO", "nid": "8111001AB"},  # duplikat NID sama
            {"nama_peserta": "BUDI SANTOSO", "nid": "8222002CD"},  # orang berbeda (NID beda) -> LOLOS
        ]
        res1 = bulk_create_certificates(
            db,
            rows=rows,
            default_meta=meta,
            current_user={"nid": "ADMIN", "role": "admin", "id_user": 1},
        )
        assert res1["total_berhasil"] == 2, f"Expected 2 created, got {res1}"
        assert res1["total_gagal"] == 2
        assert any("Duplikat sertifikat" in e for e in res1["errors"])

        # 2. Submit ulang batch yang sama persis -> seluruhnya ditolak (0 duplikat gelombang 2)
        res2 = bulk_create_certificates(
            db,
            rows=[
                {"nama_peserta": "BUDI SANTOSO", "nid": "8111001AB"},
                {"nama_peserta": "BUDI SANTOSO", "nid": "8222002CD"},
                {"nama_peserta": "budi  santoso", "nid": ""},
            ],
            default_meta=meta,
            current_user={"nid": "ADMIN", "role": "admin", "id_user": 1},
        )
        assert res2["total_berhasil"] == 0, f"Expected 0 on resubmit, got {res2}"
        assert res2["total_gagal"] == 3
    finally:
        db.close()
