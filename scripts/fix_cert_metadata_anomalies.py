# ============================================================================
# KATEGORI        : CLI MAINTENANCE - PERBAIKAN ANOMALI METADATA SERTIFIKAT
# FUNGSI          : Skrip idempoten untuk memperbaiki judul, kode master,
#                   lembaga/penyelenggara, nomor, dan tanggal anomali pada
#                   sertifikasi, pelatihan, sertifikat_eksternal, & master jenis.
# CARI            : [CARI: fix_cert_metadata_anomalies, perbaikan metadata, rollback]
# TITIK UBAH UTAMA: apply_fixes, rollback_fixes, main
# ============================================================================

"""
Tahap 3: Eksekusi Perbaikan Idempoten + Rollback JSON + Audit Trail Atomik.

Fitur keselamatan:
- Mendukung `--dry-run` (default, 0 perubahan DB), `--commit --actor-nid ADMIN`,
  dan `--rollback <snapshot.json>`.
- Menyimpan snapshot JSON lengkap sebelum mutasi agar `--rollback` dapat
  memulihkan seluruh baris (termasuk master_jenis_sertifikasi) secara presisi.
- Menjaga keunikan `(id_pegawai, judul, tahun)` agar bebas `IntegrityError`.
- Mencatat `record_audit(aksi="PERBAIKAN_METADATA_SERTIFIKAT")` secara atomik.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


GARBAGE_KODE_PATTERNS = (
    "hassuccessfully",
    "sebagaipeserta",
    "onlinetraining",
    "certificateaf",
    "certificateok",
    "certificateak",
    "certificateofcompetence",
    "certificateofqualificati",
)


def _norm_ws(v: Optional[str]) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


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


def _is_garbage_kode(kode: Optional[str]) -> bool:
    kl = (kode or "").strip().lower()
    return any(p in kl for p in GARBAGE_KODE_PATTERNS)


def _is_boilerplate_lembaga(lemb: Optional[str]) -> bool:
    vl = _norm_ws(lemb).lower()
    if not vl:
        return False
    if "sertifikasi kompetensi pembangkitan tenaga listrik" in vl and ("dengan ini" in vl or "sebagai lembaga" in vl):
        return True
    if vl.startswith("direktorat jenderal pembinaan pengawasan ketenagakerjaan") and vl.endswith(" dan"):
        return True
    if "offered by dasindo" in vl or "dilaksanakan di pt pjb academy" in vl:
        return True
    return False


def _clean_lembaga_fallback(lemb: Optional[str]) -> Optional[str]:
    vl = _norm_ws(lemb).lower()
    if "sertifikasi kompetensi pembangkitan tenaga listrik" in vl and ("dengan ini" in vl or "sebagai lembaga" in vl):
        return "PT. Sertifikasi Kompetensi Pembangkitan Tenaga Listrik"
    if vl.startswith("direktorat jenderal pembinaan pengawasan ketenagakerjaan") and vl.endswith(" dan"):
        return "Kementerian Ketenagakerjaan RI"
    if "dasindo media" in vl:
        return "Dale Carnegie Indonesia / PT. Dasindo Media"
    if "pjb academy" in vl and "dilaksanakan di" in vl:
        return "PT PJB Academy"
    return None


def _disambiguate_title(
    peg_id: int,
    desired_title: str,
    tahun: int,
    used_keys: Set[Tuple[int, str, int]],
    old_key: Tuple[int, str, int],
    max_len: int = 200,
) -> str:
    clean = _norm_ws(desired_title)[:max_len]
    cand_key = (peg_id, clean.lower(), int(tahun))
    if cand_key == old_key or cand_key not in used_keys:
        return clean

    # Sudah ada judul dasar; tambah Bagian 2, 3, ... secara deterministik
    base = re.sub(r"\s+Bagian\s+\d+$", "", clean, flags=re.I).strip()
    for n in range(2, 50):
        suffix = f" Bagian {n}"
        cand = f"{base[: max_len - len(suffix)]}{suffix}"
        k = (peg_id, cand.lower(), int(tahun))
        if k == old_key or k not in used_keys:
            return cand
    return clean


def _get_or_create_clean_master(
    db,
    *,
    target_kode: str,
    target_nama: str,
    target_lembaga: str,
    masa_berlaku: int,
    kategori_bidang: Optional[str],
    master_by_kode: Dict[str, Any],
    created_masters: List[int],
    updated_masters: Dict[int, Dict[str, Any]],
) -> Any:
    from models import MasterJenisSertifikasi

    kode_base = _norm_ws(target_kode).upper()[:50]
    lemb_clean = _norm_ws(target_lembaga)[:150]
    nama_clean = _norm_ws(target_nama)[:200]

    cand = master_by_kode.get(kode_base)
    if cand is not None:
        # Jika lembaga master yang ada ternyata boilerplate, perbaiki
        if lemb_clean and _is_boilerplate_lembaga(cand.lembaga_penerbit):
            if int(cand.id_jenis_sertifikasi) not in updated_masters:
                updated_masters[int(cand.id_jenis_sertifikasi)] = {
                    "id_jenis_sertifikasi": int(cand.id_jenis_sertifikasi),
                    "kode_sertifikasi": cand.kode_sertifikasi,
                    "nama_sertifikasi": cand.nama_sertifikasi,
                    "lembaga_penerbit": cand.lembaga_penerbit,
                }
            cand.lembaga_penerbit = lemb_clean
        # Jika lembaga sama (atau target_lembaga kosong), langsung pakai master ini
        if not lemb_clean or _norm_ws(cand.lembaga_penerbit).lower() == lemb_clean.lower():
            return cand
        # Jika kode bentrok dengan lembaga berbeda, buat suffix pendek deterministik
        h4 = hashlib.sha1(lemb_clean.encode("utf-8")).hexdigest()[:4].upper()
        alt_kode = f"{kode_base[:45]}-{h4}"[:50]
        if alt_kode in master_by_kode:
            return master_by_kode[alt_kode]
        kode_final = alt_kode
    else:
        kode_final = kode_base

    masa_val = masa_berlaku if masa_berlaku in (0, 1, 2, 3, 4, 5) else 3
    new_m = MasterJenisSertifikasi(
        kode_sertifikasi=kode_final,
        nama_sertifikasi=nama_clean or f"Sertifikasi {kode_final}",
        masa_berlaku_tahun=masa_val,
        lembaga_penerbit=lemb_clean or "Kemnaker / BNSP",
        kategori_bidang=(kategori_bidang or "Umum")[:100],
    )
    db.add(new_m)
    db.flush()
    master_by_kode[kode_final] = new_m
    created_masters.append(int(new_m.id_jenis_sertifikasi))
    return new_m


def apply_fixes(
    db,
    *,
    sert_manifest: List[Dict[str, Any]],
    pel_manifest: List[Dict[str, Any]],
    ext_manifest: List[Dict[str, Any]],
    allowed_confidences: Set[str],
    commit: bool = False,
    actor_nid: str = "ADMIN",
    snapshot_out: Optional[Path] = None,
) -> Dict[str, Any]:
    from config.timeutil import now_utc_naive
    from models import MasterJenisSertifikasi, Pelatihan, RiwayatSertifikasi, Sertifikasi
    from models.sertifikat_eksternal import SertifikatEksternal, compute_eksternal_status
    from services.audit_service import record_audit

    actor = _resolve_actor_user(db, actor_nid)
    batch_id = f"fix_meta_{now_utc_naive().strftime('%Y%m%d_%H%M%S')}"

    # Preload master & unique index keys untuk pencegahan collision
    all_masters = db.query(MasterJenisSertifikasi).all()
    master_by_id: Dict[int, MasterJenisSertifikasi] = {int(m.id_jenis_sertifikasi): m for m in all_masters}
    master_by_kode: Dict[str, MasterJenisSertifikasi] = {m.kode_sertifikasi.upper(): m for m in all_masters}

    # Semua kunci unik sertifikasi (termasuk yang tidak soft-deleted; note constraint DB mencakup seluruh baris tabel!)
    sert_used_keys: Set[Tuple[int, str, int]] = set(
        (int(r[0]), _norm_ws(r[1]).lower(), int(r[2]))
        for r in db.query(Sertifikasi.id_pegawai, Sertifikasi.judul_sertifikasi, Sertifikasi.tahun_sertifikasi).all()
    )
    pel_used_keys: Set[Tuple[int, str, int]] = set(
        (int(r[0]), _norm_ws(r[1]).lower(), int(r[2]))
        for r in db.query(Pelatihan.id_pegawai, Pelatihan.judul_pelatihan, Pelatihan.tahun_pelaksanaan).all()
    )

    snapshot: Dict[str, Any] = {
        "batch_id": batch_id,
        "created_at": now_utc_naive().isoformat(),
        "actor_nid": actor["username_nid"],
        "allowed_confidences": sorted(allowed_confidences),
        "sertifikasi": [],
        "pelatihan": [],
        "sertifikat_eksternal": [],
        "updated_masters": {},
        "created_master_ids": [],
        "deleted_masters": [],
    }

    created_master_ids: List[int] = snapshot["created_master_ids"]
    updated_masters: Dict[int, Dict[str, Any]] = {}

    sert_planned = 0
    pel_planned = 0
    ext_planned = 0
    skipped_items: List[Dict[str, Any]] = []

    # 1. PROSES SERTIFIKASI
    sert_items = [x for x in sert_manifest if x.get("confidence") in allowed_confidences]
    sert_ids = [int(x["id_sertifikasi"]) for x in sert_items]
    sert_by_id: Dict[int, Sertifikasi] = {}
    for i in range(0, len(sert_ids), 500):
        chunk = sert_ids[i : i + 500]
        for s in db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi.in_(chunk), Sertifikasi.deleted_at.is_(None)).all():
            sert_by_id[int(s.id_sertifikasi)] = s

    # Untuk dry-run, jangan memodifikasi DB secara permanen — gunakan savepoint/rollback atau track simulasi
    for item in sert_items:
        sid = int(item["id_sertifikasi"])
        s = sert_by_id.get(sid)
        if not s:
            continue

        old_master = master_by_id.get(int(s.id_jenis_sertifikasi))
        old_judul = s.judul_sertifikasi
        old_key = (int(s.id_pegawai), _norm_ws(old_judul).lower(), int(s.tahun_sertifikasi))

        want_judul = _norm_ws(item.get("judul_baru_usulan")) or old_judul
        target_judul = _disambiguate_title(
            int(s.id_pegawai), want_judul, int(s.tahun_sertifikasi), sert_used_keys, old_key, max_len=200
        )

        want_nomor = _norm_ws(item.get("nomor_baru_usulan")) or s.nomor_sertifikat
        want_nomor = want_nomor[:100]

        want_terbit = date.fromisoformat(item["tgl_terbit_usulan"]) if item.get("tgl_terbit_usulan") else s.tgl_terbit
        want_expired = date.fromisoformat(item["tgl_expired_usulan"]) if item.get("tgl_expired_usulan") else s.tgl_expired

        want_lemb = _norm_ws(item.get("lembaga_baru_usulan")) or (old_master.lembaga_penerbit if old_master else "")
        want_kode = _norm_ws(item.get("kode_baru_usulan")).upper() or (old_master.kode_sertifikasi.upper() if old_master else "")
        want_masa = int(old_master.masa_berlaku_tahun) if old_master else 3
        if want_expired and want_expired.year >= 9999:
            want_masa = 0
            # Jika menjadi permanen tapi kode lama SKT-*, sesuaikan jadi SKK-TETAP-*
            if want_kode.startswith("SKT-"):
                want_kode = f"SKK-TETAP-{want_kode[4:]}"[:50]

        want_status = Sertifikasi.hitung_status(want_expired)
        if want_status == "ALWAYS_ACTIVE":
            want_status_db = "AKTIF"
        else:
            want_status_db = want_status

        master_needs_change = False
        if old_master:
            old_kode_u = old_master.kode_sertifikasi.upper()
            h4 = hashlib.sha1(want_lemb.encode("utf-8")).hexdigest()[:4].upper() if want_lemb else ""
            kode_matches = (
                want_kode == old_kode_u
                or (h4 and old_kode_u == f"{want_kode[:45]}-{h4}"[:50])
            )
            if not kode_matches:
                master_needs_change = True
            elif want_lemb and _norm_ws(old_master.lembaga_penerbit).lower() != want_lemb.lower():
                master_needs_change = True
            elif _is_garbage_kode(old_master.kode_sertifikasi):
                master_needs_change = True

        row_needs_change = (
            target_judul != old_judul
            or want_nomor != s.nomor_sertifikat
            or want_terbit != s.tgl_terbit
            or want_expired != s.tgl_expired
            or want_status_db != s.status_masa_berlaku
            or master_needs_change
        )
        if not row_needs_change:
            continue

        sert_planned += 1
        new_key = (int(s.id_pegawai), target_judul.lower(), int(s.tahun_sertifikasi))
        if new_key != old_key:
            sert_used_keys.discard(old_key)
            sert_used_keys.add(new_key)

        if commit:
            target_master = old_master
            if master_needs_change and old_master is not None:
                target_master = _get_or_create_clean_master(
                    db,
                    target_kode=want_kode,
                    target_nama=re.sub(r"\s+Bagian\s+\d+$", "", target_judul, flags=re.I).strip(),
                    target_lembaga=want_lemb,
                    masa_berlaku=want_masa,
                    kategori_bidang=old_master.kategori_bidang,
                    master_by_kode=master_by_kode,
                    created_masters=created_master_ids,
                    updated_masters=updated_masters,
                )
                master_by_id[int(target_master.id_jenis_sertifikasi)] = target_master

            snapshot["sertifikasi"].append(
                {
                    "id_sertifikasi": int(s.id_sertifikasi),
                    "id_jenis_sertifikasi": int(s.id_jenis_sertifikasi),
                    "judul_sertifikasi": old_judul,
                    "nomor_sertifikat": s.nomor_sertifikat,
                    "tahun_sertifikasi": int(s.tahun_sertifikasi),
                    "tgl_terbit": s.tgl_terbit.isoformat() if s.tgl_terbit else None,
                    "tgl_expired": s.tgl_expired.isoformat() if s.tgl_expired else None,
                    "status_masa_berlaku": s.status_masa_berlaku,
                }
            )
            if target_master is not None:
                s.id_jenis_sertifikasi = int(target_master.id_jenis_sertifikasi)
            s.judul_sertifikasi = target_judul
            s.nomor_sertifikat = want_nomor
            s.tgl_terbit = want_terbit
            s.tgl_expired = want_expired
            s.tahun_sertifikasi = int(want_terbit.year) if want_terbit else int(s.tahun_sertifikasi)
            s.status_masa_berlaku = want_status_db

    # 2. PROSES PELATIHAN
    pel_items = [x for x in pel_manifest if x.get("confidence") in allowed_confidences]
    pel_ids = [int(x["id_pelatihan"]) for x in pel_items]
    pel_by_id: Dict[int, Pelatihan] = {}
    for i in range(0, len(pel_ids), 500):
        chunk = pel_ids[i : i + 500]
        for p in db.query(Pelatihan).filter(Pelatihan.id_pelatihan.in_(chunk), Pelatihan.deleted_at.is_(None)).all():
            pel_by_id[int(p.id_pelatihan)] = p

    for item in pel_items:
        pid = int(item["id_pelatihan"])
        p = pel_by_id.get(pid)
        if not p:
            continue

        old_judul = p.judul_pelatihan
        old_key = (int(p.id_pegawai), _norm_ws(old_judul).lower(), int(p.tahun_pelaksanaan))
        want_judul = _norm_ws(item.get("judul_baru_usulan")) or old_judul
        target_judul = _disambiguate_title(
            int(p.id_pegawai), want_judul, int(p.tahun_pelaksanaan), pel_used_keys, old_key, max_len=200
        )
        want_lemb = _norm_ws(item.get("lembaga_baru_usulan")) or (p.penyelenggara or "")
        want_lemb = want_lemb[:150] if want_lemb else None

        if target_judul == old_judul and want_lemb == p.penyelenggara:
            continue

        pel_planned += 1
        new_key = (int(p.id_pegawai), target_judul.lower(), int(p.tahun_pelaksanaan))
        if new_key != old_key:
            pel_used_keys.discard(old_key)
            pel_used_keys.add(new_key)

        if commit:
            snapshot["pelatihan"].append(
                {
                    "id_pelatihan": int(p.id_pelatihan),
                    "judul_pelatihan": old_judul,
                    "penyelenggara": p.penyelenggara,
                }
            )
            p.judul_pelatihan = target_judul
            if want_lemb is not None:
                p.penyelenggara = want_lemb

    # 3. PROSES SERTIFIKAT EKSTERNAL
    ext_items = [x for x in ext_manifest if x.get("confidence") in allowed_confidences]
    ext_ids = [int(x["id_sertifikat_eksternal"]) for x in ext_items]
    ext_by_id: Dict[int, SertifikatEksternal] = {}
    for i in range(0, len(ext_ids), 500):
        chunk = ext_ids[i : i + 500]
        for e in db.query(SertifikatEksternal).filter(
            SertifikatEksternal.id_sertifikat_eksternal.in_(chunk),
            SertifikatEksternal.deleted_at.is_(None),
        ).all():
            ext_by_id[int(e.id_sertifikat_eksternal)] = e

    for item in ext_items:
        eid = int(item["id_sertifikat_eksternal"])
        e = ext_by_id.get(eid)
        if not e:
            continue

        want_judul = (_norm_ws(item.get("judul_baru_usulan")) or e.judul_pelatihan)[:255]
        want_lemb = (_norm_ws(item.get("lembaga_baru_usulan")) or (e.penyelenggara or ""))[:200]
        want_terbit = date.fromisoformat(item["tgl_terbit_usulan"]) if item.get("tgl_terbit_usulan") else e.tgl_terbit
        want_expired = date.fromisoformat(item["tgl_expired_usulan"]) if item.get("tgl_expired_usulan") else e.tgl_expired
        want_masa = int(e.masa_berlaku_tahun or 0)
        if want_expired and want_expired.year >= 9999:
            want_masa = 0
            want_expired = None
        want_status, _ = compute_eksternal_status(want_expired, want_masa)

        if (
            want_judul == e.judul_pelatihan
            and want_lemb == (e.penyelenggara or "")
            and want_terbit == e.tgl_terbit
            and want_expired == e.tgl_expired
            and want_masa == int(e.masa_berlaku_tahun or 0)
            and want_status == e.status_masa_berlaku
        ):
            continue

        ext_planned += 1
        if commit:
            snapshot["sertifikat_eksternal"].append(
                {
                    "id_sertifikat_eksternal": int(e.id_sertifikat_eksternal),
                    "judul_pelatihan": e.judul_pelatihan,
                    "penyelenggara": e.penyelenggara,
                    "tgl_terbit": e.tgl_terbit.isoformat() if e.tgl_terbit else None,
                    "tgl_expired": e.tgl_expired.isoformat() if e.tgl_expired else None,
                    "masa_berlaku_tahun": int(e.masa_berlaku_tahun or 0),
                    "status_masa_berlaku": e.status_masa_berlaku,
                }
            )
            e.judul_pelatihan = want_judul
            e.penyelenggara = want_lemb
            e.tgl_terbit = want_terbit
            e.tgl_expired = want_expired
            e.masa_berlaku_tahun = want_masa
            e.status_masa_berlaku = want_status

    # 4. KONSOLIDASI & BERSIHKAN MASTER_JENIS_SERTIFIKASI
    cleaned_master_count = 0
    deleted_master_count = 0
    if commit:
        db.flush()
        referenced_sert = {
            int(r[0]) for r in db.query(Sertifikasi.id_jenis_sertifikasi).distinct().all()
        }
        referenced_riw = {
            int(r[0]) for r in db.query(RiwayatSertifikasi.id_jenis_sertifikasi).distinct().all()
        }
        all_ref = referenced_sert | referenced_riw

        for m in list(master_by_id.values()):
            mid = int(m.id_jenis_sertifikasi)
            is_dirty = _is_garbage_kode(m.kode_sertifikasi) or _is_boilerplate_lembaga(m.lembaga_penerbit)
            if not is_dirty:
                continue
            if mid not in all_ref:
                snapshot["deleted_masters"].append(
                    {
                        "id_jenis_sertifikasi": mid,
                        "kode_sertifikasi": m.kode_sertifikasi,
                        "nama_sertifikasi": m.nama_sertifikasi,
                        "masa_berlaku_tahun": int(m.masa_berlaku_tahun),
                        "lembaga_penerbit": m.lembaga_penerbit,
                        "kategori_bidang": m.kategori_bidang,
                    }
                )
                db.delete(m)
                deleted_master_count += 1
            elif _is_boilerplate_lembaga(m.lembaga_penerbit):
                clean_l = _clean_lembaga_fallback(m.lembaga_penerbit)
                if clean_l and clean_l != m.lembaga_penerbit:
                    if mid not in updated_masters:
                        updated_masters[mid] = {
                            "id_jenis_sertifikasi": mid,
                            "kode_sertifikasi": m.kode_sertifikasi,
                            "nama_sertifikasi": m.nama_sertifikasi,
                            "lembaga_penerbit": m.lembaga_penerbit,
                        }
                    m.lembaga_penerbit = clean_l[:150]
                    cleaned_master_count += 1

        snapshot["updated_masters"] = {str(k): v for k, v in updated_masters.items()}
        if snapshot_out:
            snapshot_out.parent.mkdir(parents=True, exist_ok=True)
            snapshot_out.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

        summary_changes = {
            "batch_id": batch_id,
            "sertifikasi_updated": len(snapshot["sertifikasi"]),
            "pelatihan_updated": len(snapshot["pelatihan"]),
            "eksternal_updated": len(snapshot["sertifikat_eksternal"]),
            "masters_created": len(created_master_ids),
            "masters_lembaga_cleaned": cleaned_master_count + len(updated_masters),
            "masters_deleted_unreferenced": deleted_master_count,
        }
        if any(summary_changes[k] > 0 for k in ("sertifikasi_updated", "pelatihan_updated", "eksternal_updated", "masters_deleted_unreferenced", "masters_lembaga_cleaned")):
            record_audit(
                aksi="PERBAIKAN_METADATA_SERTIFIKAT",
                entitas="sertifikasi",
                entitas_id=batch_id,
                rincian=(
                    f"Perbaikan metadata anomali ({','.join(sorted(allowed_confidences))}): "
                    f"{summary_changes['sertifikasi_updated']} sertifikasi, "
                    f"{summary_changes['pelatihan_updated']} pelatihan, "
                    f"{summary_changes['eksternal_updated']} eksternal, "
                    f"{summary_changes['masters_deleted_unreferenced']} master sampah dibersihkan."
                ),
                user=actor,
                request=None,
                db=db,
                changes=summary_changes,
            )
        db.commit()

    return {
        "mode": "commit" if commit else "dry_run",
        "batch_id": batch_id,
        "actor_nid": actor["username_nid"],
        "allowed_confidences": sorted(allowed_confidences),
        "sertifikasi_candidates": sert_planned,
        "pelatihan_candidates": pel_planned,
        "eksternal_candidates": ext_planned,
        "sertifikasi_updated": len(snapshot["sertifikasi"]) if commit else 0,
        "pelatihan_updated": len(snapshot["pelatihan"]) if commit else 0,
        "eksternal_updated": len(snapshot["sertifikat_eksternal"]) if commit else 0,
        "masters_created": len(created_master_ids) if commit else 0,
        "masters_deleted_unreferenced": deleted_master_count if commit else 0,
        "skipped_count": len(skipped_items),
        "snapshot_file": str(snapshot_out) if (commit and snapshot_out) else None,
    }


def rollback_fixes(
    db,
    *,
    snapshot_path: Path,
    actor_nid: str = "ADMIN",
) -> Dict[str, Any]:
    """Memulihkan seluruh perubahan metadata sertifikat/pelatihan/eksternal/master dari snapshot JSON."""
    from models import MasterJenisSertifikasi, Pelatihan, Sertifikasi
    from models.sertifikat_eksternal import SertifikatEksternal
    from services.audit_service import record_audit

    snap = json.loads(snapshot_path.read_text(encoding="utf-8"))
    actor = _resolve_actor_user(db, actor_nid)

    # 1. Buat ulang master yang sempat terhapus
    recreated = 0
    old_to_new_master_id: Dict[int, int] = {}
    for m_data in snap.get("deleted_masters", []):
        existing = (
            db.query(MasterJenisSertifikasi)
            .filter(MasterJenisSertifikasi.kode_sertifikasi == m_data["kode_sertifikasi"])
            .first()
        )
        if existing:
            old_to_new_master_id[int(m_data["id_jenis_sertifikasi"])] = int(existing.id_jenis_sertifikasi)
            continue
        new_m = MasterJenisSertifikasi(
            kode_sertifikasi=m_data["kode_sertifikasi"],
            nama_sertifikasi=m_data["nama_sertifikasi"],
            masa_berlaku_tahun=int(m_data["masa_berlaku_tahun"]),
            lembaga_penerbit=m_data["lembaga_penerbit"],
            kategori_bidang=m_data.get("kategori_bidang"),
        )
        db.add(new_m)
        db.flush()
        old_to_new_master_id[int(m_data["id_jenis_sertifikasi"])] = int(new_m.id_jenis_sertifikasi)
        recreated += 1

    # 2. Pulihkan master yang sempat diubah lembaganya
    restored_masters = 0
    for mid_str, m_data in snap.get("updated_masters", {}).items():
        m = db.query(MasterJenisSertifikasi).filter(MasterJenisSertifikasi.id_jenis_sertifikasi == int(mid_str)).first()
        if m:
            m.lembaga_penerbit = m_data["lembaga_penerbit"]
            restored_masters += 1

    # 3. Pulihkan sertifikasi
    restored_sert = 0
    for item in snap.get("sertifikasi", []):
        s = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == int(item["id_sertifikasi"])).first()
        if s:
            orig_mid = int(item["id_jenis_sertifikasi"])
            s.id_jenis_sertifikasi = old_to_new_master_id.get(orig_mid, orig_mid)
            s.judul_sertifikasi = item["judul_sertifikasi"]
            s.nomor_sertifikat = item["nomor_sertifikat"]
            s.tahun_sertifikasi = int(item["tahun_sertifikasi"])
            s.tgl_terbit = date.fromisoformat(item["tgl_terbit"]) if item.get("tgl_terbit") else s.tgl_terbit
            s.tgl_expired = date.fromisoformat(item["tgl_expired"]) if item.get("tgl_expired") else s.tgl_expired
            s.status_masa_berlaku = item["status_masa_berlaku"]
            restored_sert += 1

    # 4. Pulihkan pelatihan
    restored_pel = 0
    for item in snap.get("pelatihan", []):
        p = db.query(Pelatihan).filter(Pelatihan.id_pelatihan == int(item["id_pelatihan"])).first()
        if p:
            p.judul_pelatihan = item["judul_pelatihan"]
            p.penyelenggara = item["penyelenggara"]
            restored_pel += 1

    # 5. Pulihkan sertifikat_eksternal
    restored_ext = 0
    for item in snap.get("sertifikat_eksternal", []):
        e = db.query(SertifikatEksternal).filter(
            SertifikatEksternal.id_sertifikat_eksternal == int(item["id_sertifikat_eksternal"])
        ).first()
        if e:
            e.judul_pelatihan = item["judul_pelatihan"]
            e.penyelenggara = item["penyelenggara"]
            e.tgl_terbit = date.fromisoformat(item["tgl_terbit"]) if item.get("tgl_terbit") else e.tgl_terbit
            e.tgl_expired = date.fromisoformat(item["tgl_expired"]) if item.get("tgl_expired") else None
            e.masa_berlaku_tahun = int(item["masa_berlaku_tahun"])
            e.status_masa_berlaku = item["status_masa_berlaku"]
            restored_ext += 1

    db.flush()

    # 6. Hapus master baru yang dibuat saat fix bila kini tidak direferensikan
    deleted_created = 0
    for mid in snap.get("created_master_ids", []):
        still_used = db.query(Sertifikasi.id_sertifikasi).filter(Sertifikasi.id_jenis_sertifikasi == int(mid)).first()
        if not still_used:
            m = db.query(MasterJenisSertifikasi).filter(MasterJenisSertifikasi.id_jenis_sertifikasi == int(mid)).first()
            if m:
                db.delete(m)
                deleted_created += 1

    batch_id = snap.get("batch_id", "unknown")
    record_audit(
        aksi="ROLLBACK_PERBAIKAN_METADATA_SERTIFIKAT",
        entitas="sertifikasi",
        entitas_id=batch_id,
        rincian=f"Rollback {batch_id}: {restored_sert} sertifikasi, {restored_pel} pelatihan, {restored_ext} eksternal dipulihkan.",
        user=actor,
        request=None,
        db=db,
    )
    db.commit()
    return {
        "mode": "rollback",
        "batch_id": batch_id,
        "restored_sertifikasi": restored_sert,
        "restored_pelatihan": restored_pel,
        "restored_eksternal": restored_ext,
        "recreated_masters": recreated,
        "restored_masters": restored_masters,
        "deleted_created_masters": deleted_created,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Perbaikan Idempoten Anomali Metadata Sertifikat/Pelatihan/Eksternal.")
    mode_grp = parser.add_mutually_exclusive_group()
    mode_grp.add_argument("--dry-run", action="store_true", help="Pratinjau perubahan tanpa commit (default).")
    mode_grp.add_argument("--commit", action="store_true", help="Terapkan perbaikan ke database secara atomik.")
    mode_grp.add_argument("--rollback", type=str, default="", help="Path file snapshot JSON untuk rollback.")

    parser.add_argument("--manifest-dir", type=str, default="", help="Direktori berisi manifest_review_*.json")
    parser.add_argument("--confidences", type=str, default="HIGH,MEDIUM", help="Confidence yang diterapkan (default: HIGH,MEDIUM)")
    parser.add_argument("--snapshot-out", type=str, default="", help="Path output snapshot JSON pra-perubahan.")
    parser.add_argument("--actor-nid", type=str, default="ADMIN", help="NID aktor audit_log.")
    args = parser.parse_args(argv)

    from config.database import SessionLocal

    db = SessionLocal()
    try:
        if args.rollback:
            res = rollback_fixes(db, snapshot_path=Path(args.rollback), actor_nid=args.actor_nid)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0

        if not args.manifest_dir:
            raise ValueError("--manifest-dir wajib diisi untuk --dry-run / --commit.")
        mdir = Path(args.manifest_dir)
        sert_m = json.loads((mdir / "manifest_review_sertifikasi.json").read_text(encoding="utf-8"))
        pel_m = json.loads((mdir / "manifest_review_pelatihan.json").read_text(encoding="utf-8"))
        ext_m = json.loads((mdir / "manifest_review_sertifikat_eksternal.json").read_text(encoding="utf-8"))
        confs = {c.strip().upper() for c in args.confidences.split(",") if c.strip()}
        snap_path = Path(args.snapshot_out) if args.snapshot_out else (mdir / "fix_rollback_snapshot.json")

        res = apply_fixes(
            db,
            sert_manifest=sert_m,
            pel_manifest=pel_m,
            ext_manifest=ext_m,
            allowed_confidences=confs,
            commit=bool(args.commit),
            actor_nid=args.actor_nid,
            snapshot_out=snap_path,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
