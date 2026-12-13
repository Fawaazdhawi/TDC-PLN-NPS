# ============================================================================
# KATEGORI        : CLI MAINTENANCE - MIGRASI DATA TANPA NID KE EKSTERNAL
# FUNGSI          : Memindahkan seluruh data aktif pegawai NON-NID-% dari tabel
#                   internal (sertifikasi, pelatihan, riwayat_sertifikasi) ke
#                   tabel sertifikat_eksternal secara idempoten dengan "Safety
#                   Memory" JSON penuh (100% reversibel via --rollback) tanpa
#                   menduplikasi berkas fisik di storage.
# CARI            : [CARI: migrate_non_nid_to_eksternal, MIGRASI_NON_NID_KE_EKSTERNAL, ROLLBACK_MIGRASI_NON_NID]
# TITIK UBAH UTAMA: run_migration, rollback_migration, main
# ============================================================================

"""
Skrip idempoten & 100% reversibel untuk memindahkan seluruh record aktif
pegawai tanpa NID (`pegawai.nid LIKE 'NON-NID-%'`) dari tabel internal
(`sertifikasi`, `pelatihan`, `riwayat_sertifikasi`) ke `sertifikat_eksternal`.

Mode:
    python scripts/migrate_non_nid_to_eksternal.py --dry-run
    python scripts/migrate_non_nid_to_eksternal.py --commit --actor-nid ADMIN --batch-id non_nid_to_ext_20261213 --report-out /tmp/report.json
    python scripts/migrate_non_nid_to_eksternal.py --rollback --batch-id non_nid_to_ext_20261213 --actor-nid ADMIN
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_EMPTY_NUM_TOKENS = {"", "-", "--", "n/a", "na", "none", "tidak ada", "kosong"}
_DEFAULT_ORG = "PT PLN Nusantara Power Services"
_PERMANENT_DATE_CUTOFF = date(9999, 1, 1)


def _chunked(seq: Sequence[int], size: int = 500) -> Iterable[Sequence[int]]:
    for i in range(0, len(seq), size):
        yield seq[i : i + size]


def _to_date(val: Any) -> Optional[date]:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    return None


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


def _resolve_penyelenggara(mj: Any) -> str:
    if mj is not None:
        lembaga = (getattr(mj, "lembaga_penerbit", None) or "").strip()
        if lembaga and lembaga not in _EMPTY_NUM_TOKENS:
            return lembaga[:200]
        nama_jenis = (getattr(mj, "nama_sertifikasi", None) or "").strip()
        if nama_jenis and nama_jenis not in _EMPTY_NUM_TOKENS:
            return nama_jenis[:200]
    return _DEFAULT_ORG


def _allocate_nomor_sertifikat(
    raw_nomor: Optional[str],
    prefix_char: str,
    source_id: int,
    used_numbers: Set[str],
) -> str:
    clean = " ".join(str(raw_nomor or "").split()).strip()
    if clean.lower() in _EMPTY_NUM_TOKENS:
        base = f"EXT-{prefix_char}{int(source_id)}"[:100]
        candidate = base
        counter = 2
        while candidate in used_numbers:
            suffix = f"-{counter}"
            candidate = f"{base[: 100 - len(suffix)]}{suffix}"
            counter += 1
        used_numbers.add(candidate)
        return candidate

    direct = clean[:100]
    if direct not in used_numbers:
        used_numbers.add(direct)
        return direct

    tag = f" [{prefix_char}{int(source_id)}]"
    candidate = f"{clean[: 100 - len(tag)]}{tag}"
    counter = 2
    while candidate in used_numbers:
        tag_n = f" [{prefix_char}{int(source_id)}-{counter}]"
        candidate = f"{clean[: 100 - len(tag_n)]}{tag_n}"
        counter += 1
    used_numbers.add(candidate)
    return candidate


def _format_pelatihan_dates(tgl_mulai: Optional[date], tgl_selesai: Optional[date], tahun: Optional[int]) -> Optional[str]:
    if tgl_mulai and tgl_selesai:
        if tgl_mulai == tgl_selesai:
            return tgl_mulai.isoformat()
        return f"{tgl_mulai.isoformat()} s.d. {tgl_selesai.isoformat()}"
    if tgl_mulai:
        return tgl_mulai.isoformat()
    if tgl_selesai:
        return tgl_selesai.isoformat()
    return str(tahun) if tahun is not None else None


def _compute_validity(
    tgl_terbit: date,
    raw_expired: Optional[date],
    *,
    is_non_expired: bool = False,
) -> Tuple[int, Optional[date], str]:
    from models.sertifikat_eksternal import compute_eksternal_status

    if is_non_expired or raw_expired is None or raw_expired >= _PERMANENT_DATE_CUTOFF:
        return 0, None, "ALWAYS_ACTIVE"

    days = max(0, (raw_expired - tgl_terbit).days)
    years = max(1, round(days / 365.25))
    status_masa, _ = compute_eksternal_status(raw_expired, years)
    return years, raw_expired, status_masa


def _collect_existing_migrated_keys(db) -> Set[Tuple[str, int]]:
    from models.sertifikat_eksternal import SertifikatEksternal

    keys: Set[Tuple[str, int]] = set()
    rows = (
        db.query(SertifikatEksternal.source_origin, SertifikatEksternal.source_meta_json)
        .filter(
            SertifikatEksternal.deleted_at.is_(None),
            SertifikatEksternal.source_origin.like("MIGRATED_NON_NID_%"),
            SertifikatEksternal.source_meta_json.isnot(None),
        )
        .all()
    )
    for origin, meta_raw in rows:
        try:
            meta = json.loads(meta_raw)
        except Exception:
            continue
        if isinstance(meta, dict) and meta.get("source_id") is not None:
            keys.add((str(origin), int(meta["source_id"])))
    return keys


def run_migration(
    db,
    *,
    commit: bool = False,
    actor_nid: str = "ADMIN",
    batch_id: Optional[str] = None,
    report_out: Optional[str] = None,
) -> Dict[str, Any]:
    """Analisis (dry-run) atau eksekusi migrasi pegawai/sertifikat NON-NID-* ke sertifikat_eksternal."""
    from sqlalchemy import func
    from config.timeutil import iso_utc, now_utc_naive
    from models import (
        MasterJenisSertifikasi,
        Pegawai,
        Pelatihan,
        RiwayatSertifikasi,
        Sertifikasi,
    )
    from models.sertifikat_eksternal import SertifikatEksternal
    from services.audit_service import record_audit
    from services.nid_utils import is_placeholder_email

    ts = now_utc_naive()
    eff_batch_id = (batch_id or f"non_nid_to_ext_{ts.strftime('%Y%m%d_%H%M%S')}").strip()
    migrated_at_iso = iso_utc(ts)
    actor_user = _resolve_actor_user(db, actor_nid)

    pegawai_list = (
        db.query(Pegawai)
        .filter(
            Pegawai.deleted_at.is_(None),
            func.upper(Pegawai.nid).like("NON-NID-%"),
        )
        .order_by(Pegawai.id_pegawai.asc())
        .all()
    )
    pegawai_map = {int(p.id_pegawai): p for p in pegawai_list}
    peg_ids = list(pegawai_map.keys())

    sert_rows: List[Sertifikasi] = []
    pel_rows: List[Pelatihan] = []
    riw_rows: List[RiwayatSertifikasi] = []
    for chunk in _chunked(peg_ids):
        sert_rows.extend(
            db.query(Sertifikasi)
            .filter(Sertifikasi.id_pegawai.in_(chunk), Sertifikasi.deleted_at.is_(None))
            .order_by(Sertifikasi.id_sertifikasi.asc())
            .all()
        )
        pel_rows.extend(
            db.query(Pelatihan)
            .filter(Pelatihan.id_pegawai.in_(chunk), Pelatihan.deleted_at.is_(None))
            .order_by(Pelatihan.id_pelatihan.asc())
            .all()
        )
        riw_rows.extend(
            db.query(RiwayatSertifikasi)
            .filter(RiwayatSertifikasi.id_pegawai.in_(chunk))
            .order_by(RiwayatSertifikasi.id_riwayat.asc())
            .all()
        )

    master_map = {
        int(m.id_jenis_sertifikasi): m
        for m in db.query(MasterJenisSertifikasi).all()
    }
    used_numbers: Set[str] = {
        str(r[0])
        for r in db.query(SertifikatEksternal.nomor_sertifikat).all()
        if r[0] is not None
    }
    already_migrated = _collect_existing_migrated_keys(db)

    planned_entries: List[Tuple[str, Any, SertifikatEksternal, Dict[str, Any]]] = []
    skipped_already_migrated = 0
    errors: List[str] = []

    def _base_person_fields(peg: Pegawai) -> Tuple[str, str, Optional[str]]:
        nama = (peg.nama_lengkap or "Peserta Tanpa Nama").strip()[:200]
        instansi = ((peg.unit_kerja or "").strip() or _DEFAULT_ORG)[:200]
        raw_email = (peg.email_korporat or "").strip()
        email = None if (not raw_email or is_placeholder_email(raw_email)) else raw_email[:150]
        return nama, instansi, email

    for s in sert_rows:
        origin = "MIGRATED_NON_NID_SERTIFIKASI"
        if (origin, int(s.id_sertifikasi)) in already_migrated:
            skipped_already_migrated += 1
            continue
        peg = pegawai_map.get(int(s.id_pegawai))
        if not peg:
            errors.append(f"sertifikasi #{s.id_sertifikasi}: pegawai #{s.id_pegawai} tidak ditemukan")
            continue
        nama, instansi, email = _base_person_fields(peg)
        mj = master_map.get(int(s.id_jenis_sertifikasi)) if s.id_jenis_sertifikasi is not None else None
        penyelenggara = _resolve_penyelenggara(mj)
        tgl_terbit = _to_date(s.tgl_terbit) or date(int(s.tahun_sertifikasi or ts.year), 1, 1)
        raw_exp = _to_date(s.tgl_expired)
        masa_tahun, tgl_expired, status_masa = _compute_validity(tgl_terbit, raw_exp, is_non_expired=False)
        nomor_baru = _allocate_nomor_sertifikat(s.nomor_sertifikat, "S", int(s.id_sertifikasi), used_numbers)

        meta = {
            "batch_id": eff_batch_id,
            "migrated_at": migrated_at_iso,
            "source_table": "sertifikasi",
            "source_id": int(s.id_sertifikasi),
            "id_pegawai": int(peg.id_pegawai),
            "nid_sintetis": peg.nid,
            "email_asli": peg.email_korporat,
            "id_jenis_sertifikasi": int(s.id_jenis_sertifikasi) if s.id_jenis_sertifikasi is not None else None,
            "nomor_sertifikat_asli": s.nomor_sertifikat,
            "tahun_asli": int(s.tahun_sertifikasi) if s.tahun_sertifikasi is not None else None,
            "tgl_expired_asli": raw_exp.isoformat() if raw_exp else None,
            "perpanjangan_ke": int(s.perpanjangan_ke or 0),
            "resource_code": s.resource_code,
            "level_skp": s.level_skp,
            "peran_skp": s.peran_skp,
            "institute_code": s.institute_code,
            "subfolder_ftp": s.subfolder_ftp,
            "file_path_asli": s.file_pdf_path,
            "id_sertifikasi_asal": None,
        }
        ext = SertifikatEksternal(
            nomor_sertifikat=nomor_baru,
            nama_peserta=nama,
            nid=None,
            instansi=instansi,
            email=email,
            no_telepon=None,
            judul_pelatihan=(s.judul_sertifikasi or "Sertifikasi Kompetensi").strip()[:255],
            penyelenggara=penyelenggara,
            divisi_penyelenggara="Training & Development Centre (TDC)",
            tgl_pelaksanaan=str(s.tahun_sertifikasi) if s.tahun_sertifikasi else None,
            tgl_terbit=tgl_terbit,
            kota_terbit="Surabaya",
            masa_berlaku_tahun=masa_tahun,
            tgl_expired=tgl_expired,
            status_masa_berlaku=status_masa,
            predikat="Lulus Kompeten",
            nama_penandatangan=None,
            jabatan_penandatangan=None,
            unit_penandatangan=None,
            include_competencies=False,
            id_template=None,
            id_dokumen=s.id_dokumen,
            id_dokumen_ttd=None,
            qr_token=None,
            file_pdf_path=None,
            catatan=f"[Migrasi Tanpa NID] Sumber: Sertifikasi #{s.id_sertifikasi} · Batch {eff_batch_id}",
            is_revoked=False,
            source_origin=origin,
            source_meta_json=json.dumps(meta, ensure_ascii=False, sort_keys=True),
            created_by=actor_user.get("id_user"),
        )
        planned_entries.append(("sertifikasi", s, ext, meta))

    for p in pel_rows:
        origin = "MIGRATED_NON_NID_PELATIHAN"
        if (origin, int(p.id_pelatihan)) in already_migrated:
            skipped_already_migrated += 1
            continue
        peg = pegawai_map.get(int(p.id_pegawai))
        if not peg:
            errors.append(f"pelatihan #{p.id_pelatihan}: pegawai #{p.id_pegawai} tidak ditemukan")
            continue
        nama, instansi, email = _base_person_fields(peg)
        penyelenggara = ((p.penyelenggara or "").strip() or _DEFAULT_ORG)[:200]
        tgl_terbit = _to_date(p.tgl_mulai) or _to_date(p.tgl_selesai) or date(int(p.tahun_pelaksanaan or ts.year), 1, 1)
        is_perm = int(p.is_non_expired or 1) == 1
        masa_tahun, tgl_expired, status_masa = _compute_validity(tgl_terbit, None, is_non_expired=is_perm)
        nomor_baru = _allocate_nomor_sertifikat(p.nomor_sertifikat, "P", int(p.id_pelatihan), used_numbers)

        meta = {
            "batch_id": eff_batch_id,
            "migrated_at": migrated_at_iso,
            "source_table": "pelatihan",
            "source_id": int(p.id_pelatihan),
            "id_pegawai": int(peg.id_pegawai),
            "nid_sintetis": peg.nid,
            "email_asli": peg.email_korporat,
            "id_jenis_sertifikasi": None,
            "nomor_sertifikat_asli": p.nomor_sertifikat,
            "tahun_asli": int(p.tahun_pelaksanaan) if p.tahun_pelaksanaan is not None else None,
            "tgl_expired_asli": None,
            "perpanjangan_ke": None,
            "resource_code": None,
            "level_skp": None,
            "peran_skp": None,
            "institute_code": None,
            "subfolder_ftp": None,
            "file_path_asli": p.file_sertifikat_path,
            "id_sertifikasi_asal": None,
        }
        ext = SertifikatEksternal(
            nomor_sertifikat=nomor_baru,
            nama_peserta=nama,
            nid=None,
            instansi=instansi,
            email=email,
            no_telepon=None,
            judul_pelatihan=(p.judul_pelatihan or "Pelatihan Kompetensi").strip()[:255],
            penyelenggara=penyelenggara,
            divisi_penyelenggara="Training & Development Centre (TDC)",
            tgl_pelaksanaan=_format_pelatihan_dates(_to_date(p.tgl_mulai), _to_date(p.tgl_selesai), p.tahun_pelaksanaan),
            tgl_terbit=tgl_terbit,
            kota_terbit=(p.kota_terbit or "Surabaya")[:100],
            masa_berlaku_tahun=masa_tahun,
            tgl_expired=tgl_expired,
            status_masa_berlaku=status_masa,
            predikat=(p.predikat or "Lulus Kompeten")[:100],
            nama_penandatangan=(p.nama_penandatangan or "").strip()[:150] or None,
            jabatan_penandatangan=(p.jabatan_penandatangan or "").strip()[:150] or None,
            unit_penandatangan=(p.unit_penandatangan or "").strip()[:150] or None,
            include_competencies=False,
            id_template=p.id_template,
            id_dokumen=p.id_dokumen,
            id_dokumen_ttd=p.id_dokumen_ttd,
            qr_token=None,
            file_pdf_path=None,
            catatan=f"[Migrasi Tanpa NID] Sumber: Pelatihan #{p.id_pelatihan} · Batch {eff_batch_id}",
            is_revoked=bool(p.is_revoked),
            source_origin=origin,
            source_meta_json=json.dumps(meta, ensure_ascii=False, sort_keys=True),
            created_by=actor_user.get("id_user"),
        )
        planned_entries.append(("pelatihan", p, ext, meta))

    for r in riw_rows:
        origin = "MIGRATED_NON_NID_RIWAYAT"
        if (origin, int(r.id_riwayat)) in already_migrated:
            skipped_already_migrated += 1
            continue
        peg = pegawai_map.get(int(r.id_pegawai))
        if not peg:
            errors.append(f"riwayat_sertifikasi #{r.id_riwayat}: pegawai #{r.id_pegawai} tidak ditemukan")
            continue
        nama, instansi, email = _base_person_fields(peg)
        mj = master_map.get(int(r.id_jenis_sertifikasi)) if r.id_jenis_sertifikasi is not None else None
        penyelenggara = _resolve_penyelenggara(mj)
        tgl_terbit = _to_date(r.tgl_terbit_lama) or date(int(r.tahun_sertifikasi_lama or ts.year), 1, 1)
        raw_exp = _to_date(r.tgl_expired_lama)
        masa_tahun, tgl_expired, status_masa = _compute_validity(tgl_terbit, raw_exp, is_non_expired=False)
        nomor_baru = _allocate_nomor_sertifikat(r.nomor_sertifikat_lama, "R", int(r.id_riwayat), used_numbers)

        meta = {
            "batch_id": eff_batch_id,
            "migrated_at": migrated_at_iso,
            "source_table": "riwayat_sertifikasi",
            "source_id": int(r.id_riwayat),
            "id_pegawai": int(peg.id_pegawai),
            "nid_sintetis": peg.nid,
            "email_asli": peg.email_korporat,
            "id_jenis_sertifikasi": int(r.id_jenis_sertifikasi) if r.id_jenis_sertifikasi is not None else None,
            "nomor_sertifikat_asli": r.nomor_sertifikat_lama,
            "tahun_asli": int(r.tahun_sertifikasi_lama) if r.tahun_sertifikasi_lama is not None else None,
            "tgl_expired_asli": raw_exp.isoformat() if raw_exp else None,
            "perpanjangan_ke": int(r.perpanjangan_ke or 0),
            "resource_code": r.resource_code,
            "level_skp": r.level_skp,
            "peran_skp": r.peran_skp,
            "institute_code": r.institute_code,
            "subfolder_ftp": r.subfolder_ftp,
            "file_path_asli": r.file_pdf_lama_path,
            "id_sertifikasi_asal": int(r.id_sertifikasi_asal) if r.id_sertifikasi_asal is not None else None,
        }
        ext = SertifikatEksternal(
            nomor_sertifikat=nomor_baru,
            nama_peserta=nama,
            nid=None,
            instansi=instansi,
            email=email,
            no_telepon=None,
            judul_pelatihan=(r.judul_sertifikasi_lama or "Arsip Sertifikasi").strip()[:255],
            penyelenggara=penyelenggara,
            divisi_penyelenggara="Training & Development Centre (TDC)",
            tgl_pelaksanaan=str(r.tahun_sertifikasi_lama) if r.tahun_sertifikasi_lama else None,
            tgl_terbit=tgl_terbit,
            kota_terbit="Surabaya",
            masa_berlaku_tahun=masa_tahun,
            tgl_expired=tgl_expired,
            status_masa_berlaku=status_masa,
            predikat="Lulus Kompeten",
            nama_penandatangan=None,
            jabatan_penandatangan=None,
            unit_penandatangan=None,
            include_competencies=False,
            id_template=None,
            id_dokumen=r.id_dokumen,
            id_dokumen_ttd=None,
            qr_token=None,
            file_pdf_path=None,
            catatan=f"[Migrasi Tanpa NID] Sumber: Riwayat #{r.id_riwayat} · Batch {eff_batch_id}",
            is_revoked=False,
            source_origin=origin,
            source_meta_json=json.dumps(meta, ensure_ascii=False, sort_keys=True),
            created_by=actor_user.get("id_user"),
        )
        planned_entries.append(("riwayat_sertifikasi", r, ext, meta))

    count_sert = sum(1 for tbl, _, _, _ in planned_entries if tbl == "sertifikasi")
    count_pel = sum(1 for tbl, _, _, _ in planned_entries if tbl == "pelatihan")
    count_riw = sum(1 for tbl, _, _, _ in planned_entries if tbl == "riwayat_sertifikasi")
    mappings: List[Dict[str, Any]] = []

    if commit and not errors:
        for _, _, ext, _ in planned_entries:
            db.add(ext)
        db.flush()

        for tbl, src_obj, ext, meta in planned_entries:
            if ext.id_dokumen is not None:
                ext.file_pdf_path = f"/api/sertifikat-eksternal/{ext.id_sertifikat_eksternal}/download-pdf"
            mappings.append({
                "source_table": tbl,
                "source_origin": ext.source_origin,
                "source_id": meta["source_id"],
                "id_pegawai": meta["id_pegawai"],
                "id_sertifikat_eksternal": int(ext.id_sertifikat_eksternal),
                "nomor_sertifikat": ext.nomor_sertifikat,
                "id_dokumen": ext.id_dokumen,
            })

        for tbl, src_obj, _, _ in planned_entries:
            if tbl in ("sertifikasi", "pelatihan"):
                src_obj.deleted_at = ts

        for peg in pegawai_list:
            peg.deleted_at = ts

        if planned_entries or pegawai_list:
            record_audit(
                aksi="MIGRASI_NON_NID_KE_EKSTERNAL",
                entitas="sertifikat_eksternal",
                entitas_id=eff_batch_id,
                rincian=(
                    f"Batch {eff_batch_id}: {len(pegawai_list)} pegawai NON-NID, "
                    f"{count_sert} sertifikasi, {count_pel} pelatihan, {count_riw} riwayat "
                    f"(total {len(planned_entries)} baris eksternal)"
                ),
                user=actor_user,
                db=db,
            )
        db.commit()
    else:
        for tbl, _, ext, meta in planned_entries:
            mappings.append({
                "source_table": tbl,
                "source_origin": ext.source_origin,
                "source_id": meta["source_id"],
                "id_pegawai": meta["id_pegawai"],
                "id_sertifikat_eksternal": None,
                "nomor_sertifikat": ext.nomor_sertifikat,
                "id_dokumen": ext.id_dokumen,
            })

    summary: Dict[str, Any] = {
        "mode": "commit" if commit else "dry_run",
        "batch_id": eff_batch_id,
        "actor_nid": actor_user["username_nid"],
        "pegawai_non_nid_candidates": len(pegawai_list),
        "sertifikasi_candidates": count_sert,
        "pelatihan_candidates": count_pel,
        "riwayat_candidates": count_riw,
        "total_eksternal_candidates": len(planned_entries),
        "migrated_count": len(planned_entries) if (commit and not errors) else 0,
        "soft_deleted_pegawai_count": len(pegawai_list) if (commit and not errors) else 0,
        "soft_deleted_sertifikasi_count": count_sert if (commit and not errors) else 0,
        "soft_deleted_pelatihan_count": count_pel if (commit and not errors) else 0,
        "skipped_already_migrated": skipped_already_migrated,
        "error_count": len(errors),
        "errors": errors,
        "mappings": mappings,
    }

    if report_out:
        out_path = Path(report_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    return summary


def rollback_migration(
    db,
    *,
    batch_id: str,
    actor_nid: str = "ADMIN",
) -> Dict[str, Any]:
    """Mengembalikan 100% data internal & soft-delete baris sertifikat_eksternal untuk batch tertentu."""
    from config.timeutil import now_utc_naive
    from models import Pegawai, Pelatihan, Sertifikasi
    from models.sertifikat_eksternal import SertifikatEksternal
    from services.audit_service import record_audit

    clean_batch = (batch_id or "").strip()
    if not clean_batch:
        raise ValueError("--batch-id wajib diisi untuk mode --rollback.")

    ts = now_utc_naive()
    actor_user = _resolve_actor_user(db, actor_nid)

    candidates = (
        db.query(SertifikatEksternal)
        .filter(
            SertifikatEksternal.deleted_at.is_(None),
            SertifikatEksternal.source_meta_json.isnot(None),
            SertifikatEksternal.source_meta_json.like(f"%{clean_batch}%"),
        )
        .all()
    )

    matched: List[Tuple[SertifikatEksternal, Dict[str, Any]]] = []
    peg_ids: Set[int] = set()
    sert_ids: Set[int] = set()
    pel_ids: Set[int] = set()

    for cert in candidates:
        try:
            meta = json.loads(cert.source_meta_json or "{}")
        except Exception:
            continue
        if not isinstance(meta, dict) or meta.get("batch_id") != clean_batch:
            continue
        matched.append((cert, meta))
        if meta.get("id_pegawai") is not None:
            peg_ids.add(int(meta["id_pegawai"]))
        src_tbl = meta.get("source_table")
        src_id = meta.get("source_id")
        if src_id is not None:
            if src_tbl == "sertifikasi":
                sert_ids.add(int(src_id))
            elif src_tbl == "pelatihan":
                pel_ids.add(int(src_id))

    restored_pegawai = 0
    restored_sertifikasi = 0
    restored_pelatihan = 0

    for chunk in _chunked(sorted(peg_ids)):
        for p in db.query(Pegawai).filter(Pegawai.id_pegawai.in_(chunk)).all():
            if p.deleted_at is not None:
                p.deleted_at = None
                restored_pegawai += 1

    for chunk in _chunked(sorted(sert_ids)):
        for s in db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi.in_(chunk)).all():
            if s.deleted_at is not None:
                s.deleted_at = None
                restored_sertifikasi += 1

    for chunk in _chunked(sorted(pel_ids)):
        for pel in db.query(Pelatihan).filter(Pelatihan.id_pelatihan.in_(chunk)).all():
            if pel.deleted_at is not None:
                pel.deleted_at = None
                restored_pelatihan += 1

    for cert, _ in matched:
        cert.deleted_at = ts

    if matched:
        record_audit(
            aksi="ROLLBACK_MIGRASI_NON_NID",
            entitas="sertifikat_eksternal",
            entitas_id=clean_batch,
            rincian=(
                f"Rollback batch {clean_batch}: {len(matched)} eksternal di-soft-delete, "
                f"pulih {restored_pegawai} pegawai, {restored_sertifikasi} sertifikasi, {restored_pelatihan} pelatihan"
            ),
            user=actor_user,
            db=db,
        )
    db.commit()

    return {
        "mode": "rollback",
        "batch_id": clean_batch,
        "actor_nid": actor_user["username_nid"],
        "soft_deleted_eksternal_count": len(matched),
        "restored_pegawai_count": restored_pegawai,
        "restored_sertifikasi_count": restored_sertifikasi,
        "restored_pelatihan_count": restored_pelatihan,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Migrasi idempoten & reversibel pegawai/sertifikat NON-NID-* ke sertifikat_eksternal."
    )
    mode_grp = parser.add_mutually_exclusive_group(required=True)
    mode_grp.add_argument("--dry-run", action="store_true", help="Pratinjau tanpa menulis ke database")
    mode_grp.add_argument("--commit", action="store_true", help="Eksekusi migrasi + soft-delete asal + audit log")
    mode_grp.add_argument("--rollback", action="store_true", help="Rollback batch migrasi berdasarkan --batch-id")

    parser.add_argument("--actor-nid", default="ADMIN", help="NID aktor untuk audit_log (default: ADMIN)")
    parser.add_argument("--batch-id", default=None, help="ID batch migrasi (wajib pada --rollback)")
    parser.add_argument("--report-out", default=None, help="Path output laporan JSON pemetaan (opsional)")

    args = parser.parse_args(argv)
    if args.rollback and not args.batch_id:
        parser.error("--rollback mewajibkan --batch-id")

    from config.database import SessionLocal

    with SessionLocal() as db:
        if args.rollback:
            res = rollback_migration(db, batch_id=args.batch_id, actor_nid=args.actor_nid)
        else:
            res = run_migration(
                db,
                commit=bool(args.commit),
                actor_nid=args.actor_nid,
                batch_id=args.batch_id,
                report_out=args.report_out,
            )

    summary_print = dict(res)
    if "mappings" in summary_print:
        summary_print["mappings_count"] = len(summary_print.pop("mappings"))
    print(json.dumps(summary_print, ensure_ascii=False, indent=2))
    return 1 if res.get("error_count", 0) > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
