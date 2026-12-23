# ============================================================================
# KATEGORI        : SCRIPT MAINTENANCE - PERAPIAN DUPLIKAT & TANGGAL BIOMASSA
# FUNGSI          : (A) Soft-delete 12 sisa duplikat Gelombang 1 Biomassa di
#                       `sertifikat_eksternal` (dengan verifikasi padanan aktif
#                       di `pelatihan`).
#                   (B) Pulihkan `tgl_mulai=2026-12-15` & `tgl_selesai=2026-12-16`
#                       serta regenerasi 29 PDF Biomassa di `pelatihan` dengan
#                       `tgl_terbit=2026-12-21` dan QR kanonis utuh (tanpa instansi).
# KEAMANAN        : - Default DRY-RUN (wajib --commit untuk menulis DB/PDF).
#                   - Idempoten penuh: dry-run ulang pasca-commit = 0 target.
#                   - Snapshot JSON sebelum mutasi + AuditLog atomik.
# ============================================================================
import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pymupdf  # noqa: E402
from sqlalchemy import func  # noqa: E402

from config.database import SessionLocal  # noqa: E402
from config.settings import settings  # noqa: E402
from config.timeutil import iso_utc, now_utc_naive  # noqa: E402
from models import Pegawai, Pelatihan, SertifikatEksternal  # noqa: E402
from services.audit_service import record_audit  # noqa: E402
from services.dokumen_service import read_dokumen, update_dokumen_bytes  # noqa: E402
from services.sertifikat_eksternal_service import (  # noqa: E402
    _format_pelatihan_period,
    _parse_source_meta,
    generate_certificate_pdf,
)

ALLOWLIST_DUP_EXT_IDS: List[int] = [
    6416, 6420, 6421, 6422, 6424, 6426, 6428, 6431, 6432, 6434, 6437, 6440,
]

BIOMASSA_TITLE = "PELATIHAN PENGELOLAAN BAHAN BAKAR BIOMASSA"
TARGET_TGL_MULAI = date(2026, 12, 15)
TARGET_TGL_SELESAI = date(2026, 12, 16)
TARGET_TGL_TERBIT = date(2026, 12, 21)


def _norm(val: Any) -> str:
    return re.sub(r"\s+", " ", str(val or "").strip()).upper()


def _detect_qr_base_url(raw_bytes: bytes, fallback_url: str) -> str:
    if fallback_url:
        return fallback_url.rstrip("/")
    try:
        doc = pymupdf.open(stream=raw_bytes, filetype="pdf")
        try:
            for lnk in doc[0].get_links():
                uri = lnk.get("uri") or ""
                if "/verify/cert/" in uri:
                    return uri.split("/verify/cert/")[0].rstrip("/")
        finally:
            doc.close()
    except Exception:
        pass
    return "https://tdc-npservices.com"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Soft-delete 12 duplikat Gel. 1 Biomassa & pulihkan tanggal 15-16 Desember 2026 pada 29 PDF Pelatihan Biomassa."
    )
    parser.add_argument("--commit", action="store_true", help="Terapkan perubahan ke DB & storage PDF (tanpa flag = dry-run).")
    parser.add_argument("--base-url", default="", help="Base URL kanonis untuk QR Code (default: PUBLIC_BASE_URL).")
    parser.add_argument("--backup-json", default="", help="Path file JSON snapshot sebelum perubahan.")
    args = parser.parse_args()

    base_url = (args.base_url or getattr(settings, "public_base_url", "") or "https://tdc-npservices.com").rstrip("/")
    db = SessionLocal()
    ts = now_utc_naive()
    snapshot: Dict[str, Any] = {
        "executed_at": iso_utc(ts),
        "mode": "commit" if args.commit else "dry-run",
        "external_duplicates": [],
        "pelatihan_date_fixes": [],
    }
    soft_deleted_ext = 0
    updated_pel = 0

    try:
        # Peta pelatihan Biomassa aktif per nama peserta ternormalisasi
        active_pels = (
            db.query(Pelatihan, Pegawai)
            .join(Pegawai, Pelatihan.id_pegawai == Pegawai.id_pegawai)
            .filter(
                Pelatihan.deleted_at.is_(None),
                func.upper(Pelatihan.judul_pelatihan) == BIOMASSA_TITLE,
            )
            .order_by(Pelatihan.id_pelatihan.asc())
            .all()
        )
        pels_by_nama: Dict[str, List[tuple]] = defaultdict(list)
        for pel, peg in active_pels:
            pels_by_nama[_norm(peg.nama_lengkap)].append((pel, peg))

        # Peta sertifikat eksternal asal promosi -> pelatihan
        promoted_origins: Dict[int, List[SertifikatEksternal]] = defaultdict(list)
        for de in (
            db.query(SertifikatEksternal)
            .filter(
                SertifikatEksternal.source_meta_json.isnot(None),
                func.upper(SertifikatEksternal.judul_pelatihan) == BIOMASSA_TITLE,
            )
            .all()
        ):
            meta = _parse_source_meta(de.source_meta_json)
            if meta.get("promoted_to_table") == "pelatihan" and meta.get("promoted_to_id"):
                promoted_origins[int(meta["promoted_to_id"])].append(de)

        # ---- PART A: 12 Sisa Duplikat Gelombang 1 di SertifikatEksternal ----
        dup_candidates = (
            db.query(SertifikatEksternal)
            .filter(
                SertifikatEksternal.id_sertifikat_eksternal.in_(ALLOWLIST_DUP_EXT_IDS),
                SertifikatEksternal.deleted_at.is_(None),
            )
            .order_by(SertifikatEksternal.id_sertifikat_eksternal.asc())
            .all()
        )
        print(f"=== PART A: Kandidat Duplikat SertifikatEksternal (allowlist={len(ALLOWLIST_DUP_EXT_IDS)}): {len(dup_candidates)} ===")
        for cert in dup_candidates:
            judul_up = _norm(cert.judul_pelatihan)
            if "BIOMASSA" not in judul_up:
                print(f"  [SKIP NON-BIOMASSA] ext_id={cert.id_sertifikat_eksternal} judul={cert.judul_pelatihan!r}")
                continue
            matches = pels_by_nama.get(_norm(cert.nama_peserta), [])
            if not matches:
                print(f"  [SKIP NO MATCH PEL] ext_id={cert.id_sertifikat_eksternal} nama={cert.nama_peserta!r}")
                continue
            kept_pel, kept_peg = matches[0]
            old_qr = cert.qr_token
            print(
                f"  [TARGET EXT DUP] ext_id={cert.id_sertifikat_eksternal} | no={cert.nomor_sertifikat} | "
                f"nid={cert.nid!r} | {cert.nama_peserta} -> keep pel_id={kept_pel.id_pelatihan} ({kept_peg.nid}, {kept_pel.nomor_sertifikat})"
            )
            snapshot["external_duplicates"].append({
                "id_sertifikat_eksternal": int(cert.id_sertifikat_eksternal),
                "nomor_sertifikat": cert.nomor_sertifikat,
                "nama_peserta": cert.nama_peserta,
                "nid": cert.nid,
                "judul_pelatihan": cert.judul_pelatihan,
                "tgl_pelaksanaan": cert.tgl_pelaksanaan,
                "tgl_terbit": cert.tgl_terbit.isoformat() if cert.tgl_terbit else None,
                "id_dokumen": cert.id_dokumen,
                "qr_token": old_qr,
                "kept_id_pelatihan": int(kept_pel.id_pelatihan),
                "kept_nomor_sertifikat": kept_pel.nomor_sertifikat,
                "kept_nid": kept_peg.nid,
            })
            if args.commit:
                meta = _parse_source_meta(cert.source_meta_json)
                meta.update({
                    "dedup_soft_deleted_at": iso_utc(ts),
                    "dedup_reason": "Duplikat Gelombang 1 Biomassa (versi benar aktif di pelatihan internal)",
                    "dedup_kept_pelatihan_id": int(kept_pel.id_pelatihan),
                    "dedup_kept_nid": kept_peg.nid,
                })
                if old_qr:
                    meta["qr_token_asal"] = old_qr
                cert.source_meta_json = json.dumps(meta, ensure_ascii=False, sort_keys=True)
                cert.qr_token = None
                cert.deleted_at = ts
                soft_deleted_ext += 1

        # ---- PART B: Pulihkan 15-16 Desember 2026 & Regenerasi 29 PDF Pelatihan ----
        expected_period_text = _format_pelatihan_period(TARGET_TGL_MULAI, TARGET_TGL_SELESAI, 2026)
        pel_targets = []
        for pel, peg in active_pels:
            if not pel.qr_token or not pel.id_dokumen:
                continue
            srcs = promoted_origins.get(int(pel.id_pelatihan), [])
            has_orig_1516 = any((s.tgl_pelaksanaan or "").strip() == "15-16 Desember 2026" for s in srcs)
            if not has_orig_1516 and pel.tgl_mulai != date(2026, 12, 21):
                continue
            doc_d = read_dokumen(db, pel.id_dokumen)
            raw = doc_d.get("bytes") if doc_d else None
            if not raw:
                continue
            pdf_doc = pymupdf.open(stream=raw, filetype="pdf")
            txt = pdf_doc[0].get_text()
            pdf_doc.close()
            needs_db_fix = (pel.tgl_mulai != TARGET_TGL_MULAI) or (pel.tgl_selesai != TARGET_TGL_SELESAI)
            needs_pdf_fix = (expected_period_text not in txt) or ("21 Desember 2026" not in txt)
            if needs_db_fix or needs_pdf_fix:
                pel_targets.append((pel, peg, raw, needs_db_fix, needs_pdf_fix))

        print(f"=== PART B: Kandidat Perbaikan Tanggal & PDF Pelatihan Biomassa: {len(pel_targets)} ===")
        for pel, peg, raw, needs_db_fix, needs_pdf_fix in pel_targets:
            print(
                f"  [TARGET PEL] pel_id={pel.id_pelatihan} | {peg.nid} {peg.nama_lengkap} | "
                f"no={pel.nomor_sertifikat} | old_tgl={pel.tgl_mulai}..{pel.tgl_selesai} | "
                f"db_fix={needs_db_fix} pdf_fix={needs_pdf_fix}"
            )
            snapshot["pelatihan_date_fixes"].append({
                "id_pelatihan": int(pel.id_pelatihan),
                "id_dokumen": int(pel.id_dokumen),
                "nid": peg.nid,
                "nama_lengkap": peg.nama_lengkap,
                "nomor_sertifikat": pel.nomor_sertifikat,
                "old_tgl_mulai": pel.tgl_mulai.isoformat() if pel.tgl_mulai else None,
                "old_tgl_selesai": pel.tgl_selesai.isoformat() if pel.tgl_selesai else None,
                "new_tgl_mulai": TARGET_TGL_MULAI.isoformat(),
                "new_tgl_selesai": TARGET_TGL_SELESAI.isoformat(),
                "tgl_terbit": TARGET_TGL_TERBIT.isoformat(),
                "old_pdf_len": len(raw),
            })
            if args.commit:
                pel.tgl_mulai = TARGET_TGL_MULAI
                pel.tgl_selesai = TARGET_TGL_SELESAI
                eff_base = _detect_qr_base_url(raw, base_url)
                pdf_data = {
                    "nomor_sertifikat": pel.nomor_sertifikat or f"PEL-{pel.id_pelatihan}",
                    "nama_peserta": peg.nama_lengkap,
                    "nid": peg.nid,
                    "instansi": "",
                    "judul_pelatihan": pel.judul_pelatihan,
                    "divisi_penyelenggara": "Training & Development Centre (TDC)",
                    "penyelenggara": pel.penyelenggara or "PT PLN Nusantara Power Services",
                    "tgl_pelaksanaan": expected_period_text,
                    "tgl_terbit": TARGET_TGL_TERBIT,
                    "kota_terbit": pel.kota_terbit or "Surabaya",
                    "nama_penandatangan": pel.nama_penandatangan or "WILLY SISKA",
                    "jabatan_penandatangan": pel.jabatan_penandatangan or "Director Human Capital",
                    "unit_penandatangan": pel.unit_penandatangan or "PT PLN Nusantara Power Services",
                    "id_template": pel.id_template,
                    "id_dokumen_ttd": getattr(pel, "id_dokumen_ttd", None),
                    "qr_token": pel.qr_token,
                    "base_url": eff_base,
                    "include_competencies": True,
                }
                new_pdf = generate_certificate_pdf(pdf_data, db=db)
                update_dokumen_bytes(db, pel.id_dokumen, new_pdf)
                updated_pel += 1

        if args.backup_json:
            Path(args.backup_json).write_text(
                json.dumps(snapshot, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            print(f"Snapshot ditulis ke: {args.backup_json}")

        if args.commit:
            record_audit(
                aksi="FIX_BIOMASSA_DUPLICATES_AND_DATES_20261223",
                entitas="sertifikat",
                entitas_id=f"ext_dup:{soft_deleted_ext},pel_fix:{updated_pel}",
                rincian=(
                    f"Soft-delete {soft_deleted_ext} duplikat Gelombang 1 Biomassa di sertifikat_eksternal "
                    f"& pulihkan tanggal pelaksanaan 15-16 Desember 2026 (tgl_terbit 21 Desember 2026) "
                    f"pada {updated_pel} PDF Pelatihan Biomassa."
                ),
                user={"nid": "ADMIN", "role": "admin"},
                db=db,
            )
            db.commit()
            print(f"COMMIT DONE: soft_deleted_ext={soft_deleted_ext}, updated_pel={updated_pel}")
        else:
            print(
                f"DRY-RUN DONE: ext_dup_targets={len(snapshot['external_duplicates'])}, "
                f"pel_fix_targets={len(snapshot['pelatihan_date_fixes'])} (gunakan --commit untuk eksekusi)"
            )
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
