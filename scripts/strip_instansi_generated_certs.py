# ============================================================================
# KATEGORI        : SCRIPT MAINTENANCE - REGENERASI SERTIFIKAT TANPA INSTANSI
# FUNGSI          : Menemukan sertifikat hasil Studio Generate (Pelatihan &
#                   SertifikatEksternal) yang memiliki tautan QR aktif (`verify/cert/`)
#                   dan masih mencetak asal direktorat/unit/instansi, lalu
#                   menghapus baris instansi/unit pada PDF dengan aman (default DRY-RUN).
# KEAMANAN        : - Default DRY-RUN (wajib --commit untuk menulis DB/PDF).
#                   - HANYA menyentuh PDF hasil Studio (1 halaman A4 landscape,
#                     punya link `verify/cert/`, creator/producer kosong).
#                     PDF scan asli (ScanSnap, Handy Scanner, Nitro Pro, dll.)
#                     100% DIKECUALIKAN / TIDAK PERNAH DISENTUH.
#                   - Mencatat backup JSON sebelum mutasi & AuditLog atomik.
# ============================================================================
import argparse
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pymupdf  # noqa: E402

from config.database import SessionLocal  # noqa: E402
from config.settings import settings  # noqa: E402
from config.timeutil import today_wib  # noqa: E402
from models import Pegawai, Pelatihan, SertifikatEksternal  # noqa: E402
from services.audit_service import record_audit  # noqa: E402
from services.dokumen_service import read_dokumen, update_dokumen_bytes  # noqa: E402
from services.sertifikat_eksternal_service import (  # noqa: E402
    _format_pelatihan_period,
    _parse_date_range_text,
    generate_certificate_pdf,
)


def _extract_tgl_terbit_from_pdf_or_origin(db: Any, pel: Pelatihan, pdf_text: str) -> Optional[date]:
    """Pertahankan tanggal terbit asli dari teks PDF ('Kota, DD Bulan YYYY') atau asal promosi eksternal."""
    if pdf_text:
        kota_esc = re.escape((pel.kota_terbit or "Surabaya").strip())
        m = re.search(rf"{kota_esc}\s*,\s*([^\n]+)", pdf_text, flags=re.IGNORECASE)
        if not m:
            m = re.search(r"[A-Za-z .]+\s*,\s*(\d{1,2}\s+[A-Za-z]+\s+\d{4})", pdf_text)
        if m:
            d_start, _ = _parse_date_range_text(m.group(1))
            if d_start:
                return d_start
    try:
        needle = f'"promoted_to_id": {int(pel.id_pelatihan)}'
        src = (
            db.query(SertifikatEksternal)
            .filter(
                SertifikatEksternal.source_meta_json.isnot(None),
                SertifikatEksternal.source_meta_json.contains(needle),
            )
            .order_by(SertifikatEksternal.id_sertifikat_eksternal.desc())
            .first()
        )
        if src and src.tgl_terbit:
            meta = json.loads(src.source_meta_json or "{}")
            if meta.get("promoted_to_table") == "pelatihan" and int(meta.get("promoted_to_id") or 0) == int(pel.id_pelatihan):
                return src.tgl_terbit
    except Exception:
        pass
    return None


def _is_studio_generated_pdf(raw_bytes: bytes) -> bool:
    """True hanya jika PDF memiliki tanda pasti generator Studio TDC (bukan scan arsip)."""
    if not raw_bytes:
        return False
    try:
        doc = pymupdf.open(stream=raw_bytes, filetype="pdf")
        try:
            if len(doc) != 1:
                return False
            meta = doc.metadata or {}
            creator = (meta.get("creator") or "").strip().lower()
            producer = (meta.get("producer") or "").strip().lower()
            if creator or producer:
                return False
            page = doc[0]
            w, h = float(page.rect.width), float(page.rect.height)
            if not (835.0 <= w <= 850.0 and 588.0 <= h <= 605.0):
                return False
            has_qr_link = any("verify/cert" in (lnk.get("uri") or "") for lnk in page.get_links())
            return has_qr_link
        finally:
            doc.close()
    except Exception:
        return False


def _detect_qr_base_url(raw_bytes: bytes, fallback_url: str) -> str:
    """Pertahankan origin kanonis QR (utamakan PUBLIC_BASE_URL bila tersedia)."""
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
    parser = argparse.ArgumentParser(description="Regenerasi PDF sertifikat Studio tanpa asal direktorat/unit/instansi.")
    parser.add_argument("--commit", action="store_true", help="Terapkan perubahan ke DB & storage PDF (tanpa flag = dry-run).")
    parser.add_argument("--include-eksternal", action="store_true", help="Ikut kosongkan instansi pada SertifikatEksternal hasil Studio.")
    parser.add_argument("--base-url", default="", help="Base URL kanonis untuk QR Code (default: PUBLIC_BASE_URL).")
    parser.add_argument("--backup-json", default="", help="Path file JSON snapshot sebelum perubahan.")
    args = parser.parse_args()

    base_url = (args.base_url or getattr(settings, "public_base_url", "") or "https://tdc-npservices.com").rstrip("/")
    db = SessionLocal()
    backup_rows: List[Dict[str, Any]] = []
    updated_pel = 0
    updated_ext = 0
    skipped_scan = 0

    try:
        # 1. Pelatihan internal yang memiliki qr_token
        pels = (
            db.query(Pelatihan)
            .filter(Pelatihan.deleted_at.is_(None), Pelatihan.qr_token.isnot(None))
            .order_by(Pelatihan.id_pelatihan.asc())
            .all()
        )
        print(f"=== Scan Pelatihan (qr_token != NULL): {len(pels)} baris ===")
        for pel in pels:
            if not pel.id_dokumen:
                continue
            doc_data = read_dokumen(db, pel.id_dokumen)
            raw = doc_data.get("bytes") if doc_data else None
            if not raw or not _is_studio_generated_pdf(raw):
                skipped_scan += 1
                continue
            peg = db.query(Pegawai).filter_by(id_pegawai=pel.id_pegawai).first()
            if not peg:
                continue
            doc = pymupdf.open(stream=raw, filetype="pdf")
            txt = doc[0].get_text()
            doc.close()
            unit_txt = (peg.unit_kerja or "").strip()
            has_unit_on_pdf = bool(
                (unit_txt and unit_txt.upper() in txt.upper())
                or ("NUSANTARA POWER SERVICES ·" in txt.upper())
                or ("PT PLN NUSANTARA POWER SERVICES\n" in txt.upper() and txt.upper().count("NUSANTARA POWER SERVICES") >= 2)
            )
            if not has_unit_on_pdf:
                continue
            print(f"  [TARGET PEL] pel_id={pel.id_pelatihan} | {peg.nama_lengkap} | unit={unit_txt!r} | doc={pel.id_dokumen}")
            backup_rows.append({
                "table": "pelatihan",
                "id": pel.id_pelatihan,
                "id_dokumen": pel.id_dokumen,
                "nama": peg.nama_lengkap,
                "unit_kerja": unit_txt,
                "old_pdf_len": len(raw),
            })
            if args.commit:
                tgl_terbit = (
                    _extract_tgl_terbit_from_pdf_or_origin(db, pel, txt)
                    or pel.tgl_selesai
                    or pel.tgl_mulai
                    or today_wib()
                )
                eff_base = _detect_qr_base_url(raw, base_url)
                pdf_data = {
                    "nomor_sertifikat": pel.nomor_sertifikat or f"PEL-{pel.id_pelatihan}",
                    "nama_peserta": peg.nama_lengkap,
                    "nid": peg.nid,
                    "instansi": "",
                    "judul_pelatihan": pel.judul_pelatihan,
                    "divisi_penyelenggara": "Training & Development Centre (TDC)",
                    "penyelenggara": pel.penyelenggara or "PT PLN Nusantara Power Services",
                    "tgl_pelaksanaan": _format_pelatihan_period(pel.tgl_mulai, pel.tgl_selesai, pel.tahun_pelaksanaan),
                    "tgl_terbit": tgl_terbit,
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

        # 2. SertifikatEksternal hasil Studio (opsional via --include-eksternal)
        if args.include_eksternal:
            exts = (
                db.query(SertifikatEksternal)
                .filter(SertifikatEksternal.deleted_at.is_(None), SertifikatEksternal.qr_token.isnot(None))
                .order_by(SertifikatEksternal.id_sertifikat_eksternal.asc())
                .all()
            )
            print(f"=== Scan SertifikatEksternal (qr_token != NULL): {len(exts)} baris ===")
            for cert in exts:
                if not (cert.instansi or "").strip():
                    continue
                if not cert.id_dokumen:
                    continue
                doc_data = read_dokumen(db, cert.id_dokumen)
                raw = doc_data.get("bytes") if doc_data else None
                if not raw or not _is_studio_generated_pdf(raw):
                    skipped_scan += 1
                    continue
                print(f"  [TARGET EXT] ext_id={cert.id_sertifikat_eksternal} | {cert.nama_peserta} | instansi={cert.instansi!r} | doc={cert.id_dokumen}")
                backup_rows.append({
                    "table": "sertifikat_eksternal",
                    "id": cert.id_sertifikat_eksternal,
                    "id_dokumen": cert.id_dokumen,
                    "nama": cert.nama_peserta,
                    "old_instansi": cert.instansi,
                    "old_pdf_len": len(raw),
                })
                if args.commit:
                    eff_base = _detect_qr_base_url(raw, base_url)
                    pdf_data = {
                        "nomor_sertifikat": cert.nomor_sertifikat,
                        "nama_peserta": cert.nama_peserta,
                        "nid": cert.nid or "",
                        "instansi": "",
                        "judul_pelatihan": cert.judul_pelatihan,
                        "divisi_penyelenggara": cert.divisi_penyelenggara or "Training Development Centre (TDC)",
                        "penyelenggara": cert.penyelenggara or "PT PLN Nusantara Power Services",
                        "tgl_pelaksanaan": cert.tgl_pelaksanaan or "",
                        "tgl_terbit": cert.tgl_terbit or today_wib(),
                        "kota_terbit": cert.kota_terbit or "Surabaya",
                        "nama_penandatangan": cert.nama_penandatangan or "WILLY SISKA",
                        "jabatan_penandatangan": cert.jabatan_penandatangan or "Director Human Capital",
                        "unit_penandatangan": cert.unit_penandatangan or "PT PLN Nusantara Power Services",
                        "id_template": cert.id_template,
                        "id_dokumen_ttd": getattr(cert, "id_dokumen_ttd", None),
                        "qr_token": cert.qr_token,
                        "base_url": eff_base,
                    }
                    new_pdf = generate_certificate_pdf(pdf_data, db=db)
                    update_dokumen_bytes(db, cert.id_dokumen, new_pdf)
                    cert.instansi = ""
                    updated_ext += 1

        if args.backup_json and backup_rows:
            Path(args.backup_json).write_text(json.dumps(backup_rows, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"Snapshot ditulis ke: {args.backup_json}")

        if args.commit:
            record_audit(
                aksi="STRIP_INSTANSI_STUDIO_CERTS",
                entitas="sertifikat",
                entitas_id=f"pel:{updated_pel},ext:{updated_ext}",
                rincian=f"Regenerasi {updated_pel} PDF Pelatihan + {updated_ext} PDF SertifikatEksternal hasil Studio tanpa instansi/unit.",
                user={"nid": "ADMIN", "role": "admin"},
                db=db,
            )
            db.commit()
            print(f"COMMIT DONE: updated_pel={updated_pel}, updated_ext={updated_ext}, skipped_scan={skipped_scan}")
        else:
            print(f"DRY-RUN DONE: targets={len(backup_rows)}, skipped_scan={skipped_scan} (gunakan --commit untuk eksekusi)")
    finally:
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
