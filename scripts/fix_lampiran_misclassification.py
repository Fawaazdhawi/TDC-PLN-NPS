# ============================================================================
# KATEGORI        : CLI MAINTENANCE - PERBAIKAN SALAH KLASIFIKASI LAMPIRAN
# FUNGSI          : Skrip idempoten & reversibel untuk mengeksekusi manifest
#                   reklasifikasi lampiran_kegiatan: menautkan PDF hilang ke
#                   pelatihan/eksternal, soft-delete duplikat & noise, merge
#                   kartu kompetensi PPPA, mempromosikan sertifikat nyasar ke
#                   sertifikasi/pelatihan/eksternal, serta memangkas bundel DJK
#                   agar lampiran hanya menyimpan surat pengantar & daftar rekap.
# CARI            : [CARI: fix_lampiran_misclassification, REKLASIFIKASI_LAMPIRAN_KEGIATAN]
# TITIK UBAH UTAMA: apply_manifest, rollback_manifest, main
# ============================================================================

"""
Eksekusi Idempoten + Rollback JSON + AuditLog Atomik untuk Reklasifikasi Lampiran Kegiatan.

Contoh:
    python scripts/fix_lampiran_misclassification.py --manifest /tmp/manifest.json --dry-run
    python scripts/fix_lampiran_misclassification.py --manifest /tmp/manifest.json --commit --actor-nid ADMIN --snapshot-out /tmp/rollback.json
    python scripts/fix_lampiran_misclassification.py --rollback --snapshot /tmp/rollback.json --actor-nid ADMIN
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.timeutil import now_utc_naive, today_wib  # noqa: E402
from scripts.audit_lampiran_misclassification import (  # noqa: E402
    _clean_title_from_filename,
    _detect_doc_kind,
    _detect_penyelenggara,
    _extract_cert_numbers,
    _extract_pages_from_session,
    _load_db_snapshot_from_session,
    _parse_dates_from_text,
    _resolve_target_pegawai,
    _title_similar,
    build_manifest,
    norm_name,
    norm_ws,
    ocr_num_norm,
)
from services.import_service import sanitize_cert_title, sanitize_penyelenggara  # noqa: E402

_EMPTY_TOKENS = {"", "-", "--", "n/a", "na", "none", "tidak ada", "kosong"}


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


def _parse_iso_date(val: Optional[str], fallback: date) -> date:
    if not val:
        return fallback
    try:
        return date.fromisoformat(str(val)[:10])
    except ValueError:
        return fallback


def _extract_pdf_pages_bytes(raw_pdf: bytes, page_numbers_1idx: Sequence[int]) -> bytes:
    """Ekstrak halaman tertentu (1-indexed) dari PDF menjadi payload PDF valid baru."""
    from services.dokumen_service import _import_pymupdf, prepare_pdf_for_storage

    pymupdf = _import_pymupdf()
    if pymupdf is None:
        raise RuntimeError("PyMuPDF tidak tersedia untuk pemotongan PDF.")
    src = pymupdf.open(stream=raw_pdf, filetype="pdf")
    out = pymupdf.open()
    try:
        for pno in page_numbers_1idx:
            idx = int(pno) - 1
            if 0 <= idx < src.page_count:
                out.insert_pdf(src, from_page=idx, to_page=idx)
        if out.page_count == 0:
            raise ValueError(f"Tidak ada halaman valid pada {page_numbers_1idx}")
        merged = out.tobytes(garbage=4, deflate=True, clean=True)
    finally:
        out.close()
        src.close()
    opt, _, _ = prepare_pdf_for_storage(merged, optimize=True)
    return opt


def _merge_two_pdfs_bytes(base_raw: bytes, extra_raw: bytes) -> Optional[bytes]:
    """Gabungkan extra_raw ke akhir base_raw; kembalikan None jika base_raw sudah mengandung halaman tambahan."""
    from services.dokumen_service import _import_pymupdf, prepare_pdf_for_storage

    pymupdf = _import_pymupdf()
    if pymupdf is None:
        return None
    d_base = pymupdf.open(stream=base_raw, filetype="pdf")
    d_extra = pymupdf.open(stream=extra_raw, filetype="pdf")
    out = pymupdf.open()
    try:
        # Cegah duplikasi jika kartu kompetensi sudah pernah digabung
        tail_txt = (d_base[-1].get_text("text") or "").lower() if d_base.page_count > 0 else ""
        if "kartu kompetensi" in tail_txt and d_base.page_count >= 3:
            return None
        out.insert_pdf(d_base)
        out.insert_pdf(d_extra)
        merged = out.tobytes(garbage=4, deflate=True, clean=True)
    finally:
        out.close()
        d_extra.close()
        d_base.close()
    opt, _, _ = prepare_pdf_for_storage(merged, optimize=True)
    return opt


def _allocate_eksternal_nomor(raw_nomor: Optional[str], prefix: str, seed_id: int, used_numbers: Set[str]) -> str:
    clean = norm_ws(raw_nomor or "")
    if clean.lower() in _EMPTY_TOKENS or len(clean) < 4:
        base = f"EXT-{prefix}{int(seed_id)}"[:100]
        cand = base
        cnt = 2
        while cand in used_numbers:
            suf = f"-{cnt}"
            cand = f"{base[: 100 - len(suf)]}{suf}"
            cnt += 1
        used_numbers.add(cand)
        return cand
    direct = clean[:100]
    if direct not in used_numbers:
        used_numbers.add(direct)
        return direct
    tag = f" [{prefix}{int(seed_id)}]"
    cand = f"{clean[: 100 - len(tag)]}{tag}"
    cnt = 2
    while cand in used_numbers:
        tag_n = f" [{prefix}{int(seed_id)}-{cnt}]"
        cand = f"{clean[: 100 - len(tag_n)]}{tag_n}"
        cnt += 1
    used_numbers.add(cand)
    return cand


def _disambiguate_key(
    peg_id: int,
    desired_title: str,
    tahun: int,
    used_keys: Set[Tuple[int, str, int]],
    max_len: int = 200,
) -> str:
    clean = norm_ws(desired_title)[:max_len]
    if (peg_id, clean.lower(), int(tahun)) not in used_keys:
        used_keys.add((peg_id, clean.lower(), int(tahun)))
        return clean
    base = re.sub(r"\s+Bagian\s+\d+$", "", clean, flags=re.I).strip()
    for n in range(2, 50):
        suf = f" Bagian {n}"
        cand = f"{base[: max_len - len(suf)]}{suf}"
        if (peg_id, cand.lower(), int(tahun)) not in used_keys:
            used_keys.add((peg_id, cand.lower(), int(tahun)))
            return cand
    return clean


def _get_or_create_master_jenis(
    db,
    *,
    judul: str,
    penyelenggara: str,
    masa_tahun: int,
    created_master_ids: List[int],
) -> int:
    from sqlalchemy import func
    from models import MasterJenisSertifikasi

    clean_title, _ = sanitize_cert_title(judul)
    clean_title = (clean_title or judul or "Sertifikasi Kompetensi")[:150]
    clean_lemb = sanitize_penyelenggara(penyelenggara) or "Kementerian Ketenagakerjaan RI"
    clean_lemb = clean_lemb[:150]

    existing = (
        db.query(MasterJenisSertifikasi)
        .filter(func.lower(MasterJenisSertifikasi.nama_sertifikasi) == clean_title.lower())
        .first()
    )
    if existing:
        return int(existing.id_jenis_sertifikasi)

    code_base = re.sub(r"[^A-Z0-9]+", "", clean_title.upper())[:14] or "SERT"
    kode = f"RES-{code_base}"[:30]
    cnt = 2
    while db.query(MasterJenisSertifikasi).filter(MasterJenisSertifikasi.kode_sertifikasi == kode).first():
        suf = f"-{cnt}"
        kode = f"RES-{code_base[: 24 - len(suf)]}{suf}"[:30]
        cnt += 1

    m = MasterJenisSertifikasi(
        kode_sertifikasi=kode,
        nama_sertifikasi=clean_title,
        masa_berlaku_tahun=max(1, int(masa_tahun or 3)),
        lembaga_penerbit=clean_lemb,
        kategori_bidang="Kompetensi" if "pelaksana" in clean_title.lower() or "analis" in clean_title.lower() else "K3",
    )
    db.add(m)
    db.flush()
    created_master_ids.append(int(m.id_jenis_sertifikasi))
    return int(m.id_jenis_sertifikasi)


def _compute_sert_status(tgl_expired: date) -> str:
    if tgl_expired.year >= 9999:
        return "AKTIF"
    sisa = (tgl_expired - today_wib()).days
    if sisa < 0:
        return "EXPIRED"
    if sisa <= 60:
        return "WARNING"
    return "AKTIF"


def _extract_multi_person_items(
    db,
    *,
    lid: int,
    raw_pdf: bytes,
    fn: str,
    orig_tahun: Optional[int],
    ocr_pages: Optional[List[Dict[str, Any]]],
    idx_lookup: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Ekstrak item individual dari 6 berkas sertifikat multi-peserta (745, 923, 932, 994, 1000, 1219)."""
    from services.dokumen_service import _import_pymupdf

    pymupdf = _import_pymupdf()
    if pymupdf is None:
        return []
    doc = pymupdf.open(stream=raw_pdf, filetype="pdf")
    pages: List[Dict[str, Any]] = []
    if ocr_pages and len(ocr_pages) == doc.page_count:
        pages = ocr_pages
    else:
        for i in range(doc.page_count):
            pages.append({"page": i + 1, "text": (doc[i].get_text("text") or "").strip()})
    doc.close()

    extracted: List[Dict[str, Any]] = []
    step = 2 if lid == 1000 else 1
    for pi in range(0, len(pages), step):
        txt = pages[pi]["text"]
        if step == 2 and pi + 1 < len(pages):
            txt = txt + "\n" + pages[pi + 1]["text"]
        tl = txt.lower()
        if "kurikulum" in tl or "daftar mata pelajaran" in tl or "daftar ma" in tl:
            continue

        # Parse holder name
        holder = ""
        if lid == 745:
            lines = [ln.strip() for ln in txt.splitlines() if ln.strip()]
            cand = lines[-1] if lines else ""
            if not re.search(r"(crms|certificate|line|ih-|^\W+$)", cand, re.I):
                holder = norm_ws(cand)
        elif lid == 994:
            m = re.search(r"certify\s+that\s+(.+?)\s+has\s+attended", txt, re.I)
            if m:
                holder = norm_ws(m.group(1))
        elif lid == 1000:
            m = re.search(r"ASSURED\s+(.+?)\s+has\s+completed", txt, re.I)
            if m:
                holder = norm_ws(m.group(1))
        else:
            m = re.search(r"\b1\.\s+([A-Z][A-Za-z.\'\s]{2,40})", txt)
            if not m:
                m = re.search(r"(?:Diberikan\s+[Kk]epada|Menyatakan)\s*[:\n\r]+\s*([A-Z][A-Za-z.\'\s]{2,40})", txt, re.I)
            if m:
                holder = norm_ws(m.group(1).splitlines()[0])

        nums = _extract_cert_numbers(txt)
        # Cek apakah sudah ada di DB berdasarkan nomor atau nama+topik+tahun
        already = False
        for num in nums:
            nn = ocr_num_norm(num)
            if nn in idx_lookup["sert_nums"] or nn in idx_lookup["ext_nums"] or nn in idx_lookup["pel_nums"]:
                already = True
                break
        if already:
            continue

        doc_kind = _detect_doc_kind(fn, txt, "")
        judul = _clean_title_from_filename(fn, holder, doc_kind=doc_kind, text=txt)
        if not holder:
            continue
        hn = norm_name(holder)
        if hn in idx_lookup["pel_names"] and any(_title_similar(judul, t) for t in idx_lookup["pel_names"][hn]):
            continue
        if hn in idx_lookup["sert_names"] and any(_title_similar(judul, t) for t in idx_lookup["sert_names"][hn]):
            continue
        if hn in idx_lookup["ext_names"] and any(_title_similar(judul, t) for t in idx_lookup["ext_names"][hn]):
            continue

        tgl_terbit, tgl_expired, yr = _parse_dates_from_text(txt, orig_tahun, cert_numbers=nums)
        penyelenggara = sanitize_penyelenggara(_detect_penyelenggara(txt, fallback_doc_kind=doc_kind)) or "PT PLN Nusantara Power Services"
        page_nums = [pi + 1, pi + 2] if (step == 2 and pi + 1 < len(pages)) else [pi + 1]
        extracted.append({
            "page_numbers": page_nums,
            "holder_name": holder,
            "doc_kind": doc_kind,
            "judul": judul,
            "penyelenggara": penyelenggara,
            "nomor_sertifikat": nums[0] if nums else None,
            "tgl_terbit": tgl_terbit.isoformat(),
            "tgl_expired": tgl_expired.isoformat() if tgl_expired else None,
            "tahun": yr,
            "ocr_text": txt,
        })
    return extracted


def apply_manifest(
    db,
    *,
    manifest: Dict[str, Any],
    commit: bool = False,
    actor_nid: str = "ADMIN",
    batch_id: Optional[str] = None,
    snapshot_out: Optional[Path] = None,
    local_ocr_map: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Jalankan dry-run atau commit perbaikan salah klasifikasi lampiran secara idempoten."""
    from models import (
        LampiranKegiatan,
        Pegawai,
        Pelatihan,
        RiwayatSertifikasi,
        Sertifikasi,
    )
    from models.sertifikat_eksternal import SertifikatEksternal, compute_eksternal_status
    from services.audit_service import record_audit
    from services.dokumen_service import create_dokumen, prepare_pdf_for_storage, read_dokumen

    eff_batch = batch_id or f"fix_lampiran_{now_utc_naive().strftime('%Y%m%d_%H%M%S')}"
    actor = _resolve_actor_user(db, actor_nid)

    actions = manifest.get("actions") or []
    active_lamp_rows = {
        int(r.id_lampiran): r
        for r in db.query(LampiranKegiatan).filter(LampiranKegiatan.deleted_at.is_(None)).all()
    }

    # Bangun indeks unik & lookup live di DB untuk anti-duplikasi
    used_sert_keys: Set[Tuple[int, str, int]] = {
        (int(s.id_pegawai), norm_ws(s.judul_sertifikasi).lower(), int(s.tahun_sertifikasi))
        for s in db.query(Sertifikasi.id_pegawai, Sertifikasi.judul_sertifikasi, Sertifikasi.tahun_sertifikasi).all()
    }
    used_pel_keys: Set[Tuple[int, str, int]] = {
        (int(pl.id_pegawai), norm_ws(pl.judul_pelatihan).lower(), int(pl.tahun_pelaksanaan))
        for pl in db.query(Pelatihan.id_pegawai, Pelatihan.judul_pelatihan, Pelatihan.tahun_pelaksanaan).all()
    }
    used_ext_numbers: Set[str] = {
        str(r[0]) for r in db.query(SertifikatEksternal.nomor_sertifikat).all() if r[0]
    }
    live_cert_nums: Set[str] = set()
    for (num,) in db.query(Sertifikasi.nomor_sertifikat).filter(Sertifikasi.deleted_at.is_(None)).all():
        nn = ocr_num_norm(num)
        if len(nn) >= 6:
            live_cert_nums.add(nn)
    for (num,) in db.query(SertifikatEksternal.nomor_sertifikat).filter(SertifikatEksternal.deleted_at.is_(None)).all():
        nn = ocr_num_norm(num)
        if len(nn) >= 6:
            live_cert_nums.add(nn)

    peg_active_by_id = {
        int(p.id_pegawai): p
        for p in db.query(Pegawai).filter(Pegawai.deleted_at.is_(None)).all()
    }
    # Index untuk multi-person rescue
    idx_lookup: Dict[str, Any] = {
        "sert_nums": set(live_cert_nums),
        "ext_nums": set(live_cert_nums),
        "pel_nums": {
            ocr_num_norm(n)
            for (n,) in db.query(Pelatihan.nomor_sertifikat).filter(Pelatihan.deleted_at.is_(None), Pelatihan.nomor_sertifikat.isnot(None)).all()
            if len(ocr_num_norm(n)) >= 6
        },
        "pel_names": {},
        "sert_names": {},
        "ext_names": {},
    }
    for pl, p in db.query(Pelatihan, Pegawai).join(Pegawai, Pegawai.id_pegawai == Pelatihan.id_pegawai).filter(Pelatihan.deleted_at.is_(None), Pegawai.deleted_at.is_(None)).all():
        idx_lookup["pel_names"].setdefault(norm_name(p.nama_lengkap), []).append(pl.judul_pelatihan)
    for s, p in db.query(Sertifikasi, Pegawai).join(Pegawai, Pegawai.id_pegawai == Sertifikasi.id_pegawai).filter(Sertifikasi.deleted_at.is_(None), Pegawai.deleted_at.is_(None)).all():
        idx_lookup["sert_names"].setdefault(norm_name(p.nama_lengkap), []).append(s.judul_sertifikasi)
    for e in db.query(SertifikatEksternal).filter(SertifikatEksternal.deleted_at.is_(None)).all():
        idx_lookup["ext_names"].setdefault(norm_name(e.nama_peserta), []).append(e.judul_pelatihan)

    snapshot: Dict[str, Any] = {
        "batch_id": eff_batch,
        "created_at": now_utc_naive().isoformat(),
        "actor_nid": actor["username_nid"],
        "lampiran_before": [],
        "linked_records_before": [],
        "merged_sertifikasi_before": [],
        "created_sertifikasi_ids": [],
        "created_pelatihan_ids": [],
        "created_eksternal_ids": [],
        "created_master_ids": [],
    }

    counts = Counter()
    promoted_lampiran_to_sert_id: Dict[int, int] = {}
    created_master_ids: List[int] = snapshot["created_master_ids"]

    def _snapshot_lamp(lamp_row) -> None:
        snapshot["lampiran_before"].append({
            "id_lampiran": int(lamp_row.id_lampiran),
            "kategori_lampiran": lamp_row.kategori_lampiran,
            "tahun": lamp_row.tahun,
            "jumlah_halaman": lamp_row.jumlah_halaman,
            "subfolder_ftp": lamp_row.subfolder_ftp,
            "keterangan": lamp_row.keterangan,
            "sha256": lamp_row.sha256,
            "id_dokumen": lamp_row.id_dokumen,
            "deleted_at": lamp_row.deleted_at.isoformat() if lamp_row.deleted_at else None,
        })

    def _soft_delete_lamp(lamp_row) -> None:
        _snapshot_lamp(lamp_row)
        lamp_row.deleted_at = now_utc_naive()
        lamp_row.updated_at = now_utc_naive()

    def _insert_new_cert_from_payload(
        *,
        raw_pdf: bytes,
        file_name: str,
        doc_kind: str,
        holder_name: str,
        id_pegawai: Optional[int],
        instansi: str,
        judul: str,
        penyelenggara: str,
        nomor_sertifikat: Optional[str],
        tgl_terbit: date,
        tgl_expired: Optional[date],
        tahun: int,
        subfolder_ftp: str,
        source_origin: str,
        source_meta: Dict[str, Any],
    ) -> Optional[Tuple[str, int]]:
        nn = ocr_num_norm(nomor_sertifikat or "")
        if len(nn) >= 6 and nn in live_cert_nums:
            return None

        pre_opt = prepare_pdf_for_storage(raw_pdf, optimize=True)
        if id_pegawai and id_pegawai in peg_active_by_id:
            if doc_kind == "PELATIHAN":
                final_title = _disambiguate_key(id_pegawai, judul, tahun, used_pel_keys)
                row = Pelatihan(
                    id_pegawai=id_pegawai,
                    judul_pelatihan=final_title,
                    penyelenggara=sanitize_penyelenggara(penyelenggara)[:150] or "PT PLN Nusantara Power Services",
                    tahun_pelaksanaan=int(tahun),
                    tgl_mulai=tgl_terbit,
                    tgl_selesai=tgl_terbit,
                    nomor_sertifikat=(nomor_sertifikat or "")[:100] or None,
                    is_non_expired=1,
                )
                db.add(row)
                db.flush()
                doc, _ = create_dokumen(
                    db=db,
                    kategori="pelatihan",
                    ref_id=row.id_pelatihan,
                    id_pegawai=id_pegawai,
                    file_name=file_name,
                    raw=pre_opt[0],
                    uploaded_by=actor.get("id_user"),
                    optimize=False,
                    pre_optimized=pre_opt,
                )
                row.id_dokumen = doc.id_dokumen
                row.file_sertifikat_path = f"/api/pelatihan/{row.id_pelatihan}/download-pdf"
                snapshot["created_pelatihan_ids"].append(int(row.id_pelatihan))
                if len(nn) >= 6:
                    live_cert_nums.add(nn)
                return "pelatihan", int(row.id_pelatihan)

            eff_exp = tgl_expired or date(tgl_terbit.year + 3, tgl_terbit.month, min(28, tgl_terbit.day))
            masa_yr = max(1, round(max(365, (eff_exp - tgl_terbit).days) / 365.25))
            id_jenis = _get_or_create_master_jenis(
                db, judul=judul, penyelenggara=penyelenggara, masa_tahun=masa_yr, created_master_ids=created_master_ids
            )
            final_title = _disambiguate_key(id_pegawai, judul, tahun, used_sert_keys)
            clean_num = (nomor_sertifikat or f"RES-{eff_batch}-{source_meta.get('id_lampiran', 0)}")[:100]
            row = Sertifikasi(
                id_pegawai=id_pegawai,
                id_jenis_sertifikasi=id_jenis,
                nomor_sertifikat=clean_num,
                judul_sertifikasi=final_title,
                tahun_sertifikasi=int(tahun),
                tgl_terbit=tgl_terbit,
                tgl_expired=eff_exp,
                status_masa_berlaku=_compute_sert_status(eff_exp),
                subfolder_ftp=(subfolder_ftp or "")[:150] or None,
            )
            db.add(row)
            db.flush()
            doc, _ = create_dokumen(
                db=db,
                kategori="sertifikasi",
                ref_id=row.id_sertifikasi,
                id_pegawai=id_pegawai,
                file_name=file_name,
                raw=pre_opt[0],
                uploaded_by=actor.get("id_user"),
                optimize=False,
                pre_optimized=pre_opt,
            )
            row.id_dokumen = doc.id_dokumen
            row.file_pdf_path = f"/api/sertifikasi/{row.id_sertifikasi}/download-pdf"
            snapshot["created_sertifikasi_ids"].append(int(row.id_sertifikasi))
            if len(nn) >= 6:
                live_cert_nums.add(nn)
            return "sertifikasi", int(row.id_sertifikasi)

        # Target = SertifikatEksternal
        alloc_num = _allocate_eksternal_nomor(nomor_sertifikat, "L", int(source_meta.get("id_lampiran", 0)), used_ext_numbers)
        if doc_kind == "PELATIHAN" or tgl_expired is None:
            masa_yr, eff_exp, st_ekst = 0, None, "ALWAYS_ACTIVE"
        else:
            days = max(0, (tgl_expired - tgl_terbit).days)
            masa_yr = max(1, round(days / 365.25))
            st_ekst, _ = compute_eksternal_status(tgl_expired, masa_yr)
            eff_exp = tgl_expired

        ext = SertifikatEksternal(
            nomor_sertifikat=alloc_num,
            nama_peserta=norm_ws(holder_name or "Peserta Tanpa Nama")[:200],
            instansi=norm_ws(instansi or "PT PLN Nusantara Power Services")[:200],
            judul_pelatihan=norm_ws(judul)[:255],
            penyelenggara=(sanitize_penyelenggara(penyelenggara) or "PT PLN Nusantara Power Services")[:200],
            tgl_pelaksanaan=str(tahun),
            tgl_terbit=tgl_terbit,
            masa_berlaku_tahun=masa_yr,
            tgl_expired=eff_exp,
            status_masa_berlaku=st_ekst,
            source_origin=source_origin[:40],
            source_meta_json=json.dumps(source_meta, ensure_ascii=False),
            created_by=actor.get("id_user"),
        )
        db.add(ext)
        db.flush()
        doc, _ = create_dokumen(
            db=db,
            kategori="sertifikat_eksternal",
            ref_id=ext.id_sertifikat_eksternal,
            id_pegawai=None,
            file_name=file_name,
            raw=pre_opt[0],
            uploaded_by=actor.get("id_user"),
            optimize=False,
            pre_optimized=pre_opt,
        )
        ext.id_dokumen = doc.id_dokumen
        ext.file_pdf_path = f"/api/sertifikat-eksternal/{ext.id_sertifikat_eksternal}/download-pdf"
        snapshot["created_eksternal_ids"].append(int(ext.id_sertifikat_eksternal))
        if len(nn) >= 6:
            live_cert_nums.add(nn)
        return "sertifikat_eksternal", int(ext.id_sertifikat_eksternal)

    # Urutkan agar PROMOTE_TO_INTERNAL (mis. 1262) berjalan sebelum MERGE_COMPETENCY_CARD (1312)
    priority_order = {
        "LINK_EXISTING_NO_PDF": 1,
        "DEDUP_ALREADY_HAS_PDF": 2,
        "SOFT_DELETE_NOISE": 3,
        "PROMOTE_TO_INTERNAL": 4,
        "PROMOTE_TO_EKSTERNAL": 5,
        "MERGE_COMPETENCY_CARD": 6,
        "TRIM_DJK_BUNDLE": 7,
        "MULTI_PERSON_CERT_BUNDLE": 8,
        "KEEP_AND_CLEAN_LAMPIRAN": 9,
    }
    ordered_actions = sorted(actions, key=lambda a: (priority_order.get(a.get("bucket", ""), 99), int(a.get("id_lampiran", 0))))

    for act in ordered_actions:
        lid = int(act["id_lampiran"])
        bucket = act["bucket"]
        lamp = active_lamp_rows.get(lid)
        if lamp is None:
            counts["skipped_already_inactive"] += 1
            continue

        if not commit:
            counts[f"planned_{bucket}"] += 1
            continue

        if bucket == "DEDUP_ALREADY_HAS_PDF":
            _soft_delete_lamp(lamp)
            counts["dedup_soft_deleted"] += 1
            continue

        if bucket == "SOFT_DELETE_NOISE":
            _soft_delete_lamp(lamp)
            counts["noise_soft_deleted"] += 1
            continue

        if bucket == "KEEP_AND_CLEAN_LAMPIRAN":
            new_kat = act.get("new_kategori") or lamp.kategori_lampiran
            new_yr = act.get("new_tahun")
            new_sub = (act.get("new_subfolder_ftp") or lamp.subfolder_ftp)[:150]
            if new_kat != lamp.kategori_lampiran or new_yr != lamp.tahun or new_sub != lamp.subfolder_ftp:
                _snapshot_lamp(lamp)
                lamp.kategori_lampiran = new_kat[:120]
                lamp.tahun = new_yr
                lamp.subfolder_ftp = new_sub
                lamp.updated_at = now_utc_naive()
                counts["lampiran_cleaned"] += 1
            continue

        if bucket == "LINK_EXISTING_NO_PDF":
            tbl = act["target_table"]
            rec_id = int(act["target_record_id"])
            pdf_res = read_dokumen(db, lamp.id_dokumen, prefer_presigned=False) if lamp.id_dokumen else None
            raw_pdf = pdf_res.get("bytes") if pdf_res else None
            if not raw_pdf:
                counts["skipped_missing_source_pdf"] += 1
                continue

            target_obj = None
            if tbl == "pelatihan":
                target_obj = db.query(Pelatihan).filter(Pelatihan.id_pelatihan == rec_id, Pelatihan.deleted_at.is_(None)).first()
                cat_name, pid_val = "pelatihan", getattr(target_obj, "id_pegawai", None)
            elif tbl == "sertifikat_eksternal":
                target_obj = db.query(SertifikatEksternal).filter(SertifikatEksternal.id_sertifikat_eksternal == rec_id, SertifikatEksternal.deleted_at.is_(None)).first()
                cat_name, pid_val = "sertifikat_eksternal", None
            elif tbl == "sertifikasi":
                target_obj = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == rec_id, Sertifikasi.deleted_at.is_(None)).first()
                cat_name, pid_val = "sertifikasi", getattr(target_obj, "id_pegawai", None)
            else:
                target_obj = db.query(RiwayatSertifikasi).filter(RiwayatSertifikasi.id_riwayat == rec_id).first()
                cat_name, pid_val = "riwayat_sertifikasi", getattr(target_obj, "id_pegawai", None)

            if target_obj is None:
                counts["skipped_target_not_found"] += 1
                continue

            if target_obj.id_dokumen is None:
                snapshot["linked_records_before"].append({
                    "table": tbl,
                    "record_id": rec_id,
                    "id_dokumen": None,
                    "file_path": getattr(target_obj, "file_pdf_path", None) or getattr(target_obj, "file_sertifikat_path", None),
                })
                pre_opt = prepare_pdf_for_storage(raw_pdf, optimize=True)
                doc, _ = create_dokumen(
                    db=db,
                    kategori=cat_name,
                    ref_id=rec_id,
                    id_pegawai=pid_val,
                    file_name=lamp.nama_file_asli,
                    raw=pre_opt[0],
                    uploaded_by=actor.get("id_user"),
                    optimize=False,
                    pre_optimized=pre_opt,
                )
                target_obj.id_dokumen = doc.id_dokumen
                if tbl == "sertifikat_eksternal":
                    target_obj.file_pdf_path = f"/api/sertifikat-eksternal/{rec_id}/download-pdf"
                elif tbl == "pelatihan":
                    target_obj.file_sertifikat_path = f"/api/pelatihan/{rec_id}/download-pdf"
                elif tbl == "sertifikasi":
                    target_obj.file_pdf_path = f"/api/sertifikasi/{rec_id}/download-pdf"
                counts["linked_no_pdf"] += 1
            else:
                counts["dedup_soft_deleted"] += 1
            _soft_delete_lamp(lamp)
            continue

        if bucket == "MERGE_COMPETENCY_CARD":
            target_sert_id = act.get("target_sertifikasi_id")
            if not target_sert_id and act.get("target_from_lampiran_id"):
                target_sert_id = promoted_lampiran_to_sert_id.get(int(act["target_from_lampiran_id"]))
            if not target_sert_id:
                counts["skipped_merge_no_target"] += 1
                continue
            sert = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == int(target_sert_id), Sertifikasi.deleted_at.is_(None)).first()
            if not sert or not sert.id_dokumen or not lamp.id_dokumen:
                counts["skipped_merge_missing_pdf"] += 1
                continue
            base_res = read_dokumen(db, sert.id_dokumen, prefer_presigned=False)
            card_res = read_dokumen(db, lamp.id_dokumen, prefer_presigned=False)
            if not (base_res and base_res.get("bytes") and card_res and card_res.get("bytes")):
                counts["skipped_merge_missing_pdf"] += 1
                continue
            merged_bytes = _merge_two_pdfs_bytes(base_res["bytes"], card_res["bytes"])
            if merged_bytes:
                snapshot["merged_sertifikasi_before"].append({
                    "id_sertifikasi": int(sert.id_sertifikasi),
                    "id_dokumen": int(sert.id_dokumen),
                    "file_pdf_path": sert.file_pdf_path,
                })
                doc, _ = create_dokumen(
                    db=db,
                    kategori="sertifikasi",
                    ref_id=sert.id_sertifikasi,
                    id_pegawai=sert.id_pegawai,
                    file_name=base_res.get("file_name") or f"pppa_{sert.id_sertifikasi}.pdf",
                    raw=merged_bytes,
                    uploaded_by=actor.get("id_user"),
                    optimize=False,
                )
                sert.id_dokumen = doc.id_dokumen
                counts["merged_competency_cards"] += 1
            else:
                counts["dedup_soft_deleted"] += 1
            _soft_delete_lamp(lamp)
            continue

        if bucket in ("PROMOTE_TO_INTERNAL", "PROMOTE_TO_EKSTERNAL"):
            pdf_res = read_dokumen(db, lamp.id_dokumen, prefer_presigned=False) if lamp.id_dokumen else None
            raw_pdf = pdf_res.get("bytes") if pdf_res else None
            if not raw_pdf:
                counts["skipped_missing_source_pdf"] += 1
                continue

            terbit_dt = _parse_iso_date(act.get("tgl_terbit"), date(int(act.get("tahun") or 2024), 1, 1))
            exp_dt = _parse_iso_date(act.get("tgl_expired"), date(terbit_dt.year + 3, terbit_dt.month, min(28, terbit_dt.day))) if act.get("tgl_expired") else None
            res = _insert_new_cert_from_payload(
                raw_pdf=raw_pdf,
                file_name=lamp.nama_file_asli,
                doc_kind=act.get("doc_kind") or "SERTIFIKASI",
                holder_name=act.get("holder_name") or "",
                id_pegawai=act.get("id_pegawai") if bucket == "PROMOTE_TO_INTERNAL" else None,
                instansi=act.get("instansi") or "PT PLN Nusantara Power Services",
                judul=act.get("judul") or lamp.nama_file_asli,
                penyelenggara=act.get("penyelenggara") or "PT PLN Nusantara Power Services",
                nomor_sertifikat=act.get("nomor_sertifikat"),
                tgl_terbit=terbit_dt,
                tgl_expired=exp_dt,
                tahun=int(act.get("tahun") or terbit_dt.year),
                subfolder_ftp=act.get("subfolder_ftp") or lamp.subfolder_ftp,
                source_origin="MIGRATED_LAMPIRAN_RESCUE",
                source_meta={"batch_id": eff_batch, "id_lampiran": lid, "orig_kategori": act.get("orig_kategori")},
            )
            if res and res[0] == "sertifikasi":
                promoted_lampiran_to_sert_id[lid] = res[1]
            if res:
                counts[f"promoted_{res[0]}"] += 1
            else:
                counts["dedup_soft_deleted"] += 1
            _soft_delete_lamp(lamp)
            continue

        if bucket == "TRIM_DJK_BUNDLE":
            pdf_res = read_dokumen(db, lamp.id_dokumen, prefer_presigned=False) if lamp.id_dokumen else None
            raw_pdf = pdf_res.get("bytes") if pdf_res else None
            if not raw_pdf:
                counts["skipped_missing_source_pdf"] += 1
                continue

            # 1. Selamatkan pasangan sertifikat yang belum ada di DB
            for cp in act.get("cert_pairs_missing") or []:
                pair_bytes = _extract_pdf_pages_bytes(raw_pdf, [int(cp["front_page"]), int(cp["back_page"])])
                terbit_dt = _parse_iso_date(cp.get("tgl_terbit"), date(int(cp.get("tahun") or 2022), 1, 1))
                exp_dt = _parse_iso_date(cp.get("tgl_expired"), date(terbit_dt.year + 3, terbit_dt.month, min(28, terbit_dt.day)))
                peg_info = cp.get("target_pegawai") or {}
                res = _insert_new_cert_from_payload(
                    raw_pdf=pair_bytes,
                    file_name=f"{norm_ws(cp.get('holder_name') or 'Peserta')}_{norm_ws(cp.get('judul') or 'DJK')[:60]}.pdf",
                    doc_kind="SERTIFIKASI",
                    holder_name=cp.get("holder_name") or "Peserta DJK",
                    id_pegawai=peg_info.get("id_pegawai"),
                    instansi=peg_info.get("unit_kerja") or "PT PLN Nusantara Power Services",
                    judul=cp.get("judul") or "Sertifikasi Kompetensi DJK",
                    penyelenggara="PT. SKP Tenaga Listrik",
                    nomor_sertifikat=cp.get("nomor_sertifikat"),
                    tgl_terbit=terbit_dt,
                    tgl_expired=exp_dt,
                    tahun=int(cp.get("tahun") or terbit_dt.year),
                    subfolder_ftp=act.get("new_subfolder_ftp") or lamp.subfolder_ftp,
                    source_origin="MIGRATED_LAMPIRAN_BUNDLE",
                    source_meta={"batch_id": eff_batch, "id_lampiran": lid, "pages": [cp["front_page"], cp["back_page"]]},
                )
                if res:
                    counts[f"bundle_rescued_{res[0]}"] += 1

            # 2. Jika cover duplikat (PS sama dengan surat pengantar yang sudah ada), soft-delete bundel ini
            if act.get("duplicate_cover_of_existing"):
                _soft_delete_lamp(lamp)
                counts["djk_duplicate_cover_deleted"] += 1
                continue

            # 3. Pangkas PDF agar hanya menyisakan Surat Pengantar + Daftar Rekap Nama Kolektif
            keep_pages = act.get("keep_pages") or [1, 2]
            trimmed_bytes = _extract_pdf_pages_bytes(raw_pdf, keep_pages)
            _snapshot_lamp(lamp)
            new_doc, _ = create_dokumen(
                db=db,
                kategori="lampiran_kegiatan",
                ref_id=lamp.id_lampiran,
                id_pegawai=None,
                file_name=lamp.nama_file_asli,
                raw=trimmed_bytes,
                uploaded_by=actor.get("id_user"),
                optimize=False,
            )
            lamp.id_dokumen = new_doc.id_dokumen
            lamp.jumlah_halaman = len(keep_pages)
            lamp.sha256 = hashlib.sha256(trimmed_bytes).hexdigest()
            lamp.kategori_lampiran = "Surat Pengantar / Daftar Rekap"
            lamp.tahun = act.get("new_tahun") or lamp.tahun
            lamp.subfolder_ftp = (act.get("new_subfolder_ftp") or lamp.subfolder_ftp)[:150]
            lamp.keterangan = (
                f"Surat pengantar & daftar rekap kolektif {act.get('ps_number') or ''} "
                f"(dipangkas dari bundel {act.get('jumlah_halaman')} hal)"
            ).strip()
            lamp.updated_at = now_utc_naive()
            counts["djk_bundles_trimmed"] += 1
            continue

        if bucket == "MULTI_PERSON_CERT_BUNDLE":
            pdf_res = read_dokumen(db, lamp.id_dokumen, prefer_presigned=False) if lamp.id_dokumen else None
            raw_pdf = pdf_res.get("bytes") if pdf_res else None
            if raw_pdf:
                ocr_pages = (local_ocr_map or {}).get(str(lid), {}).get("pages")
                items = _extract_multi_person_items(
                    db,
                    lid=lid,
                    raw_pdf=raw_pdf,
                    fn=lamp.nama_file_asli,
                    orig_tahun=lamp.tahun,
                    ocr_pages=ocr_pages,
                    idx_lookup=idx_lookup,
                )
                for item in items:
                    sub_bytes = _extract_pdf_pages_bytes(raw_pdf, item["page_numbers"])
                    terbit_dt = _parse_iso_date(item.get("tgl_terbit"), date(int(item.get("tahun") or 2020), 1, 1))
                    exp_dt = _parse_iso_date(item.get("tgl_expired"), date(terbit_dt.year + 3, terbit_dt.month, min(28, terbit_dt.day))) if item.get("tgl_expired") else None
                    # Resolusi pegawai live
                    peg_match = None
                    matches = [p for p in peg_active_by_id.values() if norm_name(p.nama_lengkap) == norm_name(item["holder_name"]) and not str(p.nid or "").upper().startswith("NON-NID")]
                    if len(matches) == 1 and "mitra karya" not in item["ocr_text"].lower():
                        peg_match = matches[0]
                    res = _insert_new_cert_from_payload(
                        raw_pdf=sub_bytes,
                        file_name=f"{item['holder_name']}_{item['judul'][:50]}.pdf",
                        doc_kind=item["doc_kind"],
                        holder_name=item["holder_name"],
                        id_pegawai=int(peg_match.id_pegawai) if peg_match else None,
                        instansi=(peg_match.unit_kerja if peg_match else None) or "PT PLN Nusantara Power Services",
                        judul=item["judul"],
                        penyelenggara=item["penyelenggara"],
                        nomor_sertifikat=item["nomor_sertifikat"],
                        tgl_terbit=terbit_dt,
                        tgl_expired=exp_dt,
                        tahun=int(item["tahun"]),
                        subfolder_ftp=lamp.subfolder_ftp,
                        source_origin="MIGRATED_LAMPIRAN_MULTI",
                        source_meta={"batch_id": eff_batch, "id_lampiran": lid, "pages": item["page_numbers"]},
                    )
                    if res:
                        counts[f"multi_rescued_{res[0]}"] += 1
            _soft_delete_lamp(lamp)
            counts["multi_bundles_resolved"] += 1
            continue

    if commit:
        if snapshot_out:
            snapshot_out.parent.mkdir(parents=True, exist_ok=True)
            snapshot_out.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

        record_audit(
            aksi="REKLASIFIKASI_LAMPIRAN_KEGIATAN",
            entitas="lampiran_kegiatan",
            entitas_id=eff_batch,
            rincian=f"Reklasifikasi lampiran_kegiatan batch={eff_batch}: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())),
            user=actor,
            request=None,
            db=db,
            changes={"batch_id": eff_batch, "counts": dict(counts)},
        )
        db.commit()

    return {
        "mode": "commit" if commit else "dry_run",
        "batch_id": eff_batch,
        "actor_nid": actor["username_nid"],
        "counts": dict(counts),
        "snapshot_file": str(snapshot_out) if (commit and snapshot_out) else None,
    }


def rollback_manifest(db, *, snapshot_path: Path, actor_nid: str = "ADMIN") -> Dict[str, Any]:
    """Pulihkan seluruh mutasi apply_manifest() dari snapshot JSON secara atomik."""
    from models import (
        LampiranKegiatan,
        MasterJenisSertifikasi,
        Pelatihan,
        RiwayatSertifikasi,
        Sertifikasi,
    )
    from models.sertifikat_eksternal import SertifikatEksternal
    from services.audit_service import record_audit

    snap = json.loads(snapshot_path.read_text(encoding="utf-8"))
    actor = _resolve_actor_user(db, actor_nid)

    restored_lamp = 0
    for item in snap.get("lampiran_before", []):
        row = db.query(LampiranKegiatan).filter(LampiranKegiatan.id_lampiran == int(item["id_lampiran"])).first()
        if row:
            row.kategori_lampiran = item["kategori_lampiran"]
            row.tahun = item["tahun"]
            row.jumlah_halaman = item["jumlah_halaman"]
            row.subfolder_ftp = item["subfolder_ftp"]
            row.keterangan = item["keterangan"]
            row.sha256 = item["sha256"]
            row.id_dokumen = item["id_dokumen"]
            row.deleted_at = datetime.fromisoformat(item["deleted_at"]) if item["deleted_at"] else None
            row.updated_at = now_utc_naive()
            restored_lamp += 1

    restored_links = 0
    for item in snap.get("linked_records_before", []):
        tbl = item["table"]
        rid = int(item["record_id"])
        if tbl == "pelatihan":
            obj = db.query(Pelatihan).filter(Pelatihan.id_pelatihan == rid).first()
            if obj:
                obj.id_dokumen = item["id_dokumen"]
                obj.file_sertifikat_path = item["file_path"]
                restored_links += 1
        elif tbl == "sertifikat_eksternal":
            obj = db.query(SertifikatEksternal).filter(SertifikatEksternal.id_sertifikat_eksternal == rid).first()
            if obj:
                obj.id_dokumen = item["id_dokumen"]
                obj.file_pdf_path = item["file_path"]
                restored_links += 1
        elif tbl == "sertifikasi":
            obj = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == rid).first()
            if obj:
                obj.id_dokumen = item["id_dokumen"]
                obj.file_pdf_path = item["file_path"]
                restored_links += 1

    for item in snap.get("merged_sertifikasi_before", []):
        s = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == int(item["id_sertifikasi"])).first()
        if s:
            s.id_dokumen = item["id_dokumen"]
            s.file_pdf_path = item["file_pdf_path"]

    deleted_created = 0
    for sid in snap.get("created_sertifikasi_ids", []):
        s = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == int(sid)).first()
        if s:
            db.delete(s)
            deleted_created += 1
    for pid in snap.get("created_pelatihan_ids", []):
        pl = db.query(Pelatihan).filter(Pelatihan.id_pelatihan == int(pid)).first()
        if pl:
            db.delete(pl)
            deleted_created += 1
    for eid in snap.get("created_eksternal_ids", []):
        e = db.query(SertifikatEksternal).filter(SertifikatEksternal.id_sertifikat_eksternal == int(eid)).first()
        if e:
            db.delete(e)
            deleted_created += 1
    db.flush()
    for mid in snap.get("created_master_ids", []):
        m = db.query(MasterJenisSertifikasi).filter(MasterJenisSertifikasi.id_jenis_sertifikasi == int(mid)).first()
        if m:
            in_use = (
                db.query(Sertifikasi).filter(Sertifikasi.id_jenis_sertifikasi == int(mid)).first()
                or db.query(RiwayatSertifikasi).filter(RiwayatSertifikasi.id_jenis_sertifikasi == int(mid)).first()
            )
            if not in_use:
                db.delete(m)

    record_audit(
        aksi="ROLLBACK_REKLASIFIKASI_LAMPIRAN",
        entitas="lampiran_kegiatan",
        entitas_id=snap.get("batch_id", "rollback"),
        rincian=f"Rollback batch {snap.get('batch_id')}: restored_lamp={restored_lamp}, restored_links={restored_links}, deleted_created={deleted_created}",
        user=actor,
        request=None,
        db=db,
    )
    db.commit()
    return {
        "status": "rolled_back",
        "batch_id": snap.get("batch_id"),
        "restored_lampiran": restored_lamp,
        "restored_links": restored_links,
        "deleted_created": deleted_created,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Perbaikan Idempoten Salah Klasifikasi Lampiran Kegiatan")
    parser.add_argument("--manifest", help="Path manifest JSON dari audit_lampiran_misclassification.py")
    parser.add_argument("--ocr-cache", help="Opsional: path ocr_cache.json untuk berkas multi-peserta")
    parser.add_argument("--dry-run", action="store_true", help="Simulasi tanpa mutasi DB (default)")
    parser.add_argument("--commit", action="store_true", help="Eksekusi mutasi ke database")
    parser.add_argument("--rollback", action="store_true", help="Rollback mutasi berdasarkan --snapshot")
    parser.add_argument("--snapshot", help="Path file snapshot rollback JSON (untuk --rollback)")
    parser.add_argument("--snapshot-out", help="Path output snapshot rollback JSON (untuk --commit)")
    parser.add_argument("--actor-nid", default="ADMIN", help="NID aktor untuk AuditLog")
    parser.add_argument("--batch-id", help="Identifier batch untuk AuditLog & source_meta_json")
    args = parser.parse_args()

    from config.database import SessionLocal

    if args.rollback:
        if not args.snapshot:
            parser.error("--rollback membutuhkan --snapshot <path.json>")
        with SessionLocal() as db:
            res = rollback_manifest(db, snapshot_path=Path(args.snapshot), actor_nid=args.actor_nid)
        print(json.dumps(res, indent=2))
        return 0

    local_ocr_map = json.loads(Path(args.ocr_cache).read_text(encoding="utf-8")) if args.ocr_cache else None
    with SessionLocal() as db:
        if args.manifest:
            manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
        else:
            snap = _load_db_snapshot_from_session(db)
            ocr_map = {}
            for it in snap["meta"]:
                pages = _extract_pages_from_session(db, it.get("id_dokumen"), max_pages=None)
                ocr_map[str(it["id_lampiran"])] = {"page_count": len(pages), "pages": pages}
            manifest = build_manifest(meta=snap["meta"], ocr_map=ocr_map, db_idx=snap["db_idx"], riwayat=snap["riwayat"])

        res = apply_manifest(
            db,
            manifest=manifest,
            commit=bool(args.commit),
            actor_nid=args.actor_nid,
            batch_id=args.batch_id,
            snapshot_out=Path(args.snapshot_out) if args.snapshot_out else None,
            local_ocr_map=local_ocr_map,
        )
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
