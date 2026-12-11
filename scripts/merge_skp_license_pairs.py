# ============================================================================
# KATEGORI        : CLI MAINTENANCE - AUTO-MERGE PASANGAN SKP + KARTU/LISENSI K3
# FUNGSI          : Menggabungkan pasangan baris aktif sertifikasi milik
#                   id_pegawai yang sama dan nomor_sertifikat ternormalisasi
#                   100% identik (1 SKP/Penunjukan + >=1 Kartu Tanda Kewenangan /
#                   Lisensi K3), menggabungkan halaman PDF via PyMuPDF di luar
#                   transaksi DB, menyimpan dokumen baru via dokumen_service,
#                   menautkan ke baris SKP, soft-delete baris Kartu redundan,
#                   dan mencatat AuditLog atomik.
# CARI            : [CARI: merge_skp_license_pairs, MERGE_SKP_LISENSI_K3, SKP Kartu K3]
# TITIK UBAH UTAMA: normalize_cert_number, classify_k3_doc_role, analyze_candidates, run_merge, main
# ============================================================================

"""
Skrip idempoten untuk menggabungkan pasangan SKP Penunjukan K3 dan Kartu Tanda
Kewenangan / Lisensi K3 yang 100% cocok (`id_pegawai` sama & `nomor_sertifikat`
ternormalisasi identik, keduanya memiliki `id_dokumen`).

Kandidat dengan nomor berbeda (hanya mirip nama/judul/tahun) TIDAK disentuh dan
hanya dicetak sebagai ringkasan read-only pada laporan output.

Contoh:
    python scripts/merge_skp_license_pairs.py --dry-run
    python scripts/merge_skp_license_pairs.py --commit --actor-nid ADMIN
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_EMPTY_NUM_TOKENS = {"", "-", "n/a", "na", "none", "tidak ada", "kosong", "0", "00"}
_PREFIX_RX = re.compile(r"^(?:nomor|no|reg)(?=[\s:\.\-])[\s:\.\-]*", re.IGNORECASE)
_BAGIAN_RX = re.compile(r"\bbagian\s*(\d+)\b", re.IGNORECASE)

_SKP_RX = re.compile(
    r"(\bskp\b|\bpenunjukan\b|surat\s+keputusan\s+penunjukan|keputusan\s+menteri.*penunjukan)",
    re.IGNORECASE,
)
_KARTU_RX = re.compile(
    r"(kartu\s+tanda\s+kewenangan|kartu\s+kewenangan|\blisensi\b)",
    re.IGNORECASE,
)
_KARTU_GENERIC_RX = re.compile(r"\bkartu\b", re.IGNORECASE)
_KARTU_CONTEXT_RX = re.compile(r"(k3|kewenangan|ahli|lisensi|keselamatan)", re.IGNORECASE)

_DOMAIN_RULES: Tuple[Tuple[str, re.Pattern], ...] = (
    ("listrik", re.compile(r"\blistrik\b", re.IGNORECASE)),
    ("kimia", re.compile(r"\bkimia\b", re.IGNORECASE)),
    ("lingkungan_kerja", re.compile(r"(lingkungan\s+kerja|higiene)", re.IGNORECASE)),
    ("kebakaran", re.compile(r"(kebakaran|damkar)", re.IGNORECASE)),
    ("konstruksi", re.compile(r"\bkonstruksi\b", re.IGNORECASE)),
    ("pesawat_uap", re.compile(r"(pesawat\s+uap|bejana|ketel)", re.IGNORECASE)),
    ("pesawat_angkat", re.compile(r"(pesawat\s+angkat|crane|forklift|rigger|angkut)", re.IGNORECASE)),
    ("perancah", re.compile(r"(perancah|scaffolder)", re.IGNORECASE)),
    ("ruang_terbatas", re.compile(r"(ruang\s+terbatas|confined)", re.IGNORECASE)),
    ("p3k", re.compile(r"(p3k|pertolongan\s+pertama)", re.IGNORECASE)),
    ("umum", re.compile(r"(k3\s+umum|\bak3u\b|keselamatan\s+dan\s+kesehatan\s+kerja\s+umum)", re.IGNORECASE)),
)


def normalize_cert_number(raw: Any) -> str:
    """Normalisasi nomor sertifikat (hapus prefix No./Nomor/Reg., spasi, & tanda baca)."""
    if raw is None:
        return ""
    s = str(raw).strip()
    if s.lower() in _EMPTY_NUM_TOKENS:
        return ""
    while True:
        nxt = _PREFIX_RX.sub("", s).strip()
        if nxt == s:
            break
        s = nxt
    norm = re.sub(r"[^A-Za-z0-9]+", "", s).upper()
    if len(norm) < 5 or not any(ch.isdigit() for ch in norm):
        return ""
    return norm


def classify_k3_doc_role(judul: Optional[str]) -> Optional[str]:
    """Klasifikasikan peran baris sertifikasi sebagai 'SKP', 'KARTU', atau None."""
    j = (judul or "").strip()
    if not j:
        return None
    has_skp = bool(_SKP_RX.search(j))
    has_kartu = bool(_KARTU_RX.search(j)) or (
        bool(_KARTU_GENERIC_RX.search(j)) and bool(_KARTU_CONTEXT_RX.search(j))
    )
    if has_skp and has_kartu:
        return None
    if has_skp:
        return "SKP"
    if has_kartu:
        return "KARTU"
    return None


def _kartu_sort_key(judul: Optional[str], id_sertifikasi: int) -> Tuple[int, int, int]:
    m = _BAGIAN_RX.search(judul or "")
    if m:
        return (1, int(m.group(1)), int(id_sertifikasi))
    return (0, 0, int(id_sertifikasi))


def _k3_domain(judul: Optional[str]) -> Optional[str]:
    j = judul or ""
    for name, rx in _DOMAIN_RULES:
        if rx.search(j):
            return name
    return None


def _domains_compatible(judul_a: Optional[str], judul_b: Optional[str]) -> bool:
    da = _k3_domain(judul_a)
    db = _k3_domain(judul_b)
    if da and db:
        return da == db
    return False


def _row_brief(cert, peg) -> Dict[str, Any]:
    return {
        "id_sertifikasi": int(cert.id_sertifikasi),
        "id_pegawai": int(cert.id_pegawai),
        "nid": peg.nid,
        "nama_lengkap": peg.nama_lengkap,
        "nomor_sertifikat": cert.nomor_sertifikat,
        "judul_sertifikasi": cert.judul_sertifikasi,
        "tahun_sertifikasi": int(cert.tahun_sertifikasi),
        "id_dokumen": int(cert.id_dokumen) if cert.id_dokumen is not None else None,
    }


def _resolve_actor_user(db, actor_nid: str) -> Dict[str, Any]:
    from sqlalchemy import func
    from models import User

    clean_nid = (actor_nid or "ADMIN").strip().upper()
    u = (
        db.query(User.id_user, User.username_nid, User.role)
        .filter(func.upper(User.username_nid) == clean_nid, User.deleted_at.is_(None))
        .first()
    )
    if u:
        return {"id_user": int(u[0]), "username_nid": u[1], "nid": u[1], "role": u[2] or "admin"}
    return {"id_user": None, "username_nid": clean_nid, "nid": clean_nid, "role": "admin"}


def analyze_candidates(db) -> Dict[str, Any]:
    """Identifikasi pasangan 100%-cocok (auto-merge) dan kandidat tinjauan manual (read-only)."""
    from models import Pegawai, Sertifikasi

    rows = (
        db.query(Sertifikasi, Pegawai)
        .join(Pegawai, Pegawai.id_pegawai == Sertifikasi.id_pegawai)
        .filter(Sertifikasi.deleted_at.is_(None), Pegawai.deleted_at.is_(None))
        .order_by(Sertifikasi.id_sertifikasi.asc())
        .all()
    )

    by_key: Dict[Tuple[int, str], List[Tuple[Any, Any, str]]] = defaultdict(list)
    by_peg_role: Dict[int, List[Tuple[Any, Any, str]]] = defaultdict(list)

    for cert, peg in rows:
        role = classify_k3_doc_role(cert.judul_sertifikasi)
        if role is None:
            continue
        by_peg_role[int(cert.id_pegawai)].append((cert, peg, role))
        norm = normalize_cert_number(cert.nomor_sertifikat)
        if norm:
            by_key[(int(cert.id_pegawai), norm)].append((cert, peg, role))

    exact_pairs: List[Dict[str, Any]] = []
    skipped_missing_pdf: List[Dict[str, Any]] = []
    manual_review_candidates: List[Dict[str, Any]] = []
    matched_cert_ids = set()

    for (pid, norm), items in sorted(by_key.items(), key=lambda x: x[0]):
        skps = [(c, p) for c, p, r in items if r == "SKP"]
        kartus = [(c, p) for c, p, r in items if r == "KARTU"]
        if not skps or not kartus:
            continue

        kartus_sorted = sorted(kartus, key=lambda cp: _kartu_sort_key(cp[0].judul_sertifikasi, cp[0].id_sertifikasi))
        if len(skps) > 1:
            for c, _ in items:
                matched_cert_ids.add(int(c.id_sertifikasi))
            manual_review_candidates.append(
                {
                    "reason": "MULTIPLE_SKP_SAME_NUMBER",
                    "id_pegawai": pid,
                    "nid": items[0][1].nid,
                    "nama_lengkap": items[0][1].nama_lengkap,
                    "normalized_number": norm,
                    "skp_rows": [_row_brief(c, p) for c, p in skps],
                    "kartu_rows": [_row_brief(c, p) for c, p in kartus_sorted],
                }
            )
            continue

        skp_cert, skp_peg = skps[0]
        participating = [(skp_cert, skp_peg)] + kartus_sorted
        if any(c.id_dokumen is None for c, _ in participating):
            for c, _ in participating:
                matched_cert_ids.add(int(c.id_sertifikasi))
            skipped_missing_pdf.append(
                {
                    "reason": "MISSING_ID_DOKUMEN",
                    "id_pegawai": pid,
                    "nid": skp_peg.nid,
                    "nama_lengkap": skp_peg.nama_lengkap,
                    "normalized_number": norm,
                    "skp": _row_brief(skp_cert, skp_peg),
                    "kartu": [_row_brief(c, p) for c, p in kartus_sorted],
                }
            )
            continue

        for c, _ in participating:
            matched_cert_ids.add(int(c.id_sertifikasi))
        exact_pairs.append(
            {
                "id_pegawai": pid,
                "nid": skp_peg.nid,
                "nama_lengkap": skp_peg.nama_lengkap,
                "normalized_number": norm,
                "skp_id": int(skp_cert.id_sertifikasi),
                "skp_dokumen_id": int(skp_cert.id_dokumen),
                "kartu_ids": [int(c.id_sertifikasi) for c, _ in kartus_sorted],
                "kartu_dokumen_ids": [int(c.id_dokumen) for c, _ in kartus_sorted],
                "skp": _row_brief(skp_cert, skp_peg),
                "kartu": [_row_brief(c, p) for c, p in kartus_sorted],
            }
        )

    for pid, items in sorted(by_peg_role.items(), key=lambda x: x[0]):
        rem_skps = [(c, p) for c, p, r in items if r == "SKP" and int(c.id_sertifikasi) not in matched_cert_ids]
        rem_kartus = [(c, p) for c, p, r in items if r == "KARTU" and int(c.id_sertifikasi) not in matched_cert_ids]
        if not rem_skps or not rem_kartus:
            continue
        for sc, sp in rem_skps:
            for kc, kp in rem_kartus:
                if abs(int(sc.tahun_sertifikasi) - int(kc.tahun_sertifikasi)) <= 1 and _domains_compatible(
                    sc.judul_sertifikasi, kc.judul_sertifikasi
                ):
                    manual_review_candidates.append(
                        {
                            "reason": "NOMOR_BERBEDA_TINJAU_MANUAL",
                            "id_pegawai": pid,
                            "nid": sp.nid,
                            "nama_lengkap": sp.nama_lengkap,
                            "skp": _row_brief(sc, sp),
                            "kartu": _row_brief(kc, kp),
                        }
                    )

    return {
        "exact_pairs": exact_pairs,
        "skipped_missing_pdf": skipped_missing_pdf,
        "manual_review_candidates": manual_review_candidates,
    }


def merge_pdf_bytes_outside_tx(pdf_bytes_list: Sequence[bytes]) -> Tuple[bytes, Dict[str, Any], int, int]:
    """Gabungkan halaman PDF secara berurutan dengan PyMuPDF dan optimasi ukuran di luar transaksi DB."""
    from services.dokumen_service import _import_pymupdf, prepare_pdf_for_storage
    from services.upload_security import DEFAULT_MAX_UPLOAD_BYTES, validate_pdf_upload_bytes

    pymupdf = _import_pymupdf()
    if pymupdf is None:
        raise RuntimeError("PyMuPDF tidak tersedia untuk penggabungan PDF.")

    out_doc = pymupdf.open()
    expected_pages = 0
    try:
        for idx, raw in enumerate(pdf_bytes_list):
            if not raw:
                raise ValueError(f"Payload PDF urutan ke-{idx} kosong.")
            src_doc = pymupdf.open(stream=raw, filetype="pdf")
            try:
                expected_pages += int(src_doc.page_count or 0)
                out_doc.insert_pdf(src_doc)
            finally:
                src_doc.close()

        merged_raw = out_doc.tobytes(garbage=4, deflate=True, clean=True)
        actual_pages = int(out_doc.page_count or 0)
    finally:
        out_doc.close()

    if actual_pages <= 0 or actual_pages != expected_pages:
        raise RuntimeError(f"Jumlah halaman hasil merge tidak cocok (expected={expected_pages}, actual={actual_pages}).")

    opt_bytes, info, orig_len = prepare_pdf_for_storage(merged_raw, optimize=True)
    try:
        pymupdf.TOOLS.store_shrink(100)
    except Exception:
        pass

    opt_bytes = validate_pdf_upload_bytes(opt_bytes, max_bytes=DEFAULT_MAX_UPLOAD_BYTES)
    return opt_bytes, info, orig_len, actual_pages


def run_merge(
    *,
    dry_run: bool = True,
    actor_nid: str = "ADMIN",
    db_factory: Optional[Callable[[], Any]] = None,
) -> Dict[str, Any]:
    """Jalankan analisis atau eksekusi merge pasangan SKP + Kartu K3 yang 100% cocok."""
    from config.database import SessionLocal
    from config.timeutil import now_utc_naive
    from models import Pegawai, Sertifikasi
    from services.audit_service import record_audit
    from services.dokumen_service import _is_db_bytea_backend, create_dokumen, read_dokumen
    from services.pdf_storage_service import build_download_filename
    from services.storage_backend import get_storage_backend_for_name

    make_session = db_factory or SessionLocal

    with make_session() as db:
        actor = _resolve_actor_user(db, actor_nid)
        analysis = analyze_candidates(db)

    exact_pairs = analysis["exact_pairs"]
    skipped_missing = analysis["skipped_missing_pdf"]
    manual_review = analysis["manual_review_candidates"]

    summary: Dict[str, Any] = {
        "mode": "dry_run" if dry_run else "commit",
        "exact_match_count": len(exact_pairs),
        "skipped_missing_pdf_count": len(skipped_missing),
        "manual_review_count": len(manual_review),
        "merged_count": 0,
        "soft_deleted_kartu_count": 0,
        "failed_count": 0,
        "exact_pairs": exact_pairs,
        "skipped_missing_pdf": skipped_missing,
        "manual_review_candidates": manual_review,
        "merged_results": [],
        "errors": [],
    }

    if dry_run or not exact_pairs:
        return summary

    for pair in exact_pairs:
        skp_id = int(pair["skp_id"])
        kartu_ids = [int(x) for x in pair["kartu_ids"]]
        doc_ids = [int(pair["skp_dokumen_id"])] + [int(x) for x in pair["kartu_dokumen_ids"]]

        try:
            # 1. Baca semua PDF sumber pada sesi read terpisah, tutup sebelum PyMuPDF.
            pdf_payloads: List[bytes] = []
            with make_session() as rdb:
                for did in doc_ids:
                    d_res = read_dokumen(rdb, did)
                    raw = d_res.get("bytes") if isinstance(d_res, dict) else None
                    if not raw:
                        raise FileNotFoundError(f"Dokumen id={did} tidak dapat dibaca dari storage.")
                    pdf_payloads.append(raw)

            # 2. Gabungkan & optimasi PDF di luar transaksi DB.
            opt_bytes, info, orig_len, total_pages = merge_pdf_bytes_outside_tx(pdf_payloads)
            pre_opt = (opt_bytes, info, orig_len)

            # 3. Simpan dokumen gabungan & soft-delete Kartu redundan dalam transaksi atomik.
            new_doc_backend = None
            new_doc_key = None
            with make_session() as wdb:
                try:
                    skp = (
                        wdb.query(Sertifikasi)
                        .filter(Sertifikasi.id_sertifikasi == skp_id, Sertifikasi.deleted_at.is_(None))
                        .first()
                    )
                    if skp is None:
                        wdb.rollback()
                        continue
                    peg = (
                        wdb.query(Pegawai)
                        .filter(Pegawai.id_pegawai == skp.id_pegawai, Pegawai.deleted_at.is_(None))
                        .first()
                    )
                    if peg is None:
                        wdb.rollback()
                        continue

                    kartu_rows = (
                        wdb.query(Sertifikasi)
                        .filter(Sertifikasi.id_sertifikasi.in_(kartu_ids), Sertifikasi.deleted_at.is_(None))
                        .order_by(Sertifikasi.id_sertifikasi.asc())
                        .all()
                    )
                    if not kartu_rows:
                        wdb.rollback()
                        continue

                    file_name = build_download_filename(peg.nid, peg.nama_lengkap, skp.judul_sertifikasi)
                    new_doc, _ = create_dokumen(
                        wdb,
                        "sertifikasi",
                        skp.id_sertifikasi,
                        skp.id_pegawai,
                        file_name,
                        opt_bytes,
                        uploaded_by=actor.get("id_user"),
                        optimize=False,
                        pre_optimized=pre_opt,
                    )
                    new_doc_backend = new_doc.storage_backend
                    new_doc_key = new_doc.storage_key

                    old_skp_dok_id = skp.id_dokumen
                    skp.id_dokumen = new_doc.id_dokumen
                    skp.file_pdf_path = f"/api/sertifikasi/{skp.id_sertifikasi}/download-pdf"

                    now_ts = now_utc_naive()
                    soft_deleted_ids: List[int] = []
                    for kr in kartu_rows:
                        kr.deleted_at = now_ts
                        soft_deleted_ids.append(int(kr.id_sertifikasi))

                    detail = {
                        "id_pegawai": int(peg.id_pegawai),
                        "nid": peg.nid,
                        "normalized_number": pair["normalized_number"],
                        "skp_id": skp_id,
                        "old_skp_dokumen_id": old_skp_dok_id,
                        "new_skp_dokumen_id": int(new_doc.id_dokumen),
                        "merged_pages": total_pages,
                        "soft_deleted_kartu_ids": soft_deleted_ids,
                        "kartu_dokumen_ids": pair["kartu_dokumen_ids"],
                    }
                    record_audit(
                        aksi="MERGE_SKP_LISENSI_K3",
                        entitas="sertifikasi",
                        entitas_id=str(skp.id_sertifikasi),
                        rincian=(
                            f"Merge SKP #{skp_id} + Kartu {soft_deleted_ids} "
                            f"(nomor {pair['normalized_number']}) -> dokumen #{new_doc.id_dokumen} ({total_pages} hal)"
                        ),
                        user=actor,
                        request=None,
                        db=wdb,
                        changes=detail,
                    )
                    wdb.commit()

                    summary["merged_count"] += 1
                    summary["soft_deleted_kartu_count"] += len(soft_deleted_ids)
                    summary["merged_results"].append(detail)
                except Exception:
                    wdb.rollback()
                    if new_doc_key and not _is_db_bytea_backend(new_doc_backend):
                        try:
                            get_storage_backend_for_name(new_doc_backend).delete(new_doc_key)
                        except Exception:
                            pass
                    raise
        except Exception as exc:
            summary["failed_count"] += 1
            summary["errors"].append({"skp_id": skp_id, "kartu_ids": kartu_ids, "error": str(exc)})

    return summary


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Auto-merge pasangan SKP Penunjukan K3 + Kartu Tanda Kewenangan / Lisensi K3 yang 100% cocok."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", help="Pratinjau kandidat tanpa mengubah DB/storage (default).")
    group.add_argument("--commit", action="store_true", help="Gabungkan PDF & soft-delete baris Kartu redundan.")
    parser.add_argument("--actor-nid", default="ADMIN", help="NID aktor untuk pencatatan audit_log.")
    parser.add_argument("--report-json", default=None, help="Simpan laporan JSON lengkap ke file.")
    args = parser.parse_args(argv)

    eff_dry_run = True if args.dry_run else (not args.commit)
    res = run_merge(dry_run=eff_dry_run, actor_nid=args.actor_nid)
    payload = json.dumps(res, indent=2, ensure_ascii=False)
    if args.report_json:
        rp = Path(args.report_json)
        rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(payload + "\n", encoding="utf-8")
    print(payload)
    return 1 if res.get("failed_count") else 0


if __name__ == "__main__":
    raise SystemExit(main())
