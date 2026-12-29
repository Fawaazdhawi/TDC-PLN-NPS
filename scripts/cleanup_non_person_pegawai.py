# ============================================================================
# KATEGORI        : CLI MAINTENANCE - PEMBERSIHAN PEGAWAI NON-ORANG
# FUNGSI          : Skrip idempoten & reversibel untuk membersihkan data pegawai
#                   non-orang di DB produksi/lokal tanpa hard-delete:
#                   A) Auto-merge `NID - Nama - Judul` (NON-NID-*) ke Pegawai resmi
#                   B) Perbaikan/merge spesifik orang asli (OCR/typo/label)
#                   C) Promosi dokumen materi/diagram/laporan/kolektif/multi-orang
#                      ke `lampiran_kegiatan` lalu soft-delete pegawai palsu
#                   D) Soft-delete sampah murni NON-NID-* (hex/SCAN/OCR/TTL/dll.)
#                   E) Soft-delete `sertifikat_eksternal` non-orang & duplikat OCR
#                   Default: --dry-run. Wajib backup DB sebelum --apply.
# CARI            : [CARI: cleanup_non_person_pegawai, CLEANUP_NON_PERSON_PEGAWAI, rollback]
# TITIK UBAH UTAMA: run_cleanup, run_rollback, classify_lampiran_category, main
# ============================================================================

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.database import SessionLocal  # noqa: E402
from config.timeutil import now_utc_naive  # noqa: E402
from models import (  # noqa: E402
    AuditLog,
    Dokumen,
    LampiranKegiatan,
    Pegawai,
    Pelatihan,
    RiwayatSertifikasi,
    Sertifikasi,
    SertifikatEksternal,
    User,
)
from services.name_validation import (  # noqa: E402
    extract_compound_nid_name,
    validate_person_name,
)
from services.nid_utils import is_synthetic_nid  # noqa: E402

AUDIT_ACTION = "CLEANUP_NON_PERSON_PEGAWAI"  # 26 chars <= VARCHAR(40)


def _norm_title(val: Optional[str]) -> str:
    return re.sub(r"\s+", " ", str(val or "")).strip().lower()


def _dok_snap(dok: Dokumen) -> Dict[str, Any]:
    return {
        "id_dokumen": int(dok.id_dokumen),
        "kategori": dok.kategori,
        "ref_id": int(dok.ref_id) if dok.ref_id is not None else None,
        "id_pegawai": int(dok.id_pegawai) if dok.id_pegawai is not None else None,
    }


def classify_lampiran_category(nama: str) -> Optional[str]:
    """
    Mengembalikan kategori `lampiran_kegiatan` jika string non-orang bernilai arsip
    dan PDF-nya layak dipromosikan ke `lampiran_kegiatan`, atau None jika sampah murni.
    """
    s = re.sub(r"\s+", " ", str(nama or "")).strip()
    low = s.lower()

    if low in {"ik", "3. isi", "format dan template", "format proses bisnis", "peralatan kerja"}:
        return "Gambar Teknik & IK"
    if re.search(
        r"\b(?:wiring|diagram|logic\s+diagram|solenoid|actuator|bearing\s+sa\s+fan|equipment\s+no|"
        r"chlorination|for\s+comm)\b",
        low,
    ):
        return "Gambar Teknik & IK"
    if re.search(r"\b(?:materi|popal|fan\s+dan\s+blower|man\s+power\s+planning|inventory\s+management|orientation|in\s+house\s+training|webinar|presentation|mengevaluasi|operator\s+k3\s+stacker|pressure\s+relief\s+device)\b", low):
        return "Materi & Modul Pelatihan"
    if re.search(r"\b(?:berita\s+acara|class\s+attandance|class\s+attendance|daftar\s+pengantar|serah\s+terima|kolektif|multiple\s+holders|multiple\s+participants|laporan|ojt|mki_kesiapan|lisensi\s+dumptruck|lisensi\s+perpanjangan|sertifikat\s+perpanjangan)\b", low):
        return "Daftar Kolektif & Administrasi"
    if re.search(r"^(?:pt\.?|cv\.?|ud\.?)\s+", low):
        return "Daftar Kolektif & Administrasi"
    if ";" in s:
        return "Daftar Kolektif & Administrasi"
    if "," in s:
        left, _, right = s.partition(",")
        # Multi-orang seperti "Hendra Widiyanto, Renjani Ilham Supriatna" (bukan TTL)
        if (
            len(left.split()) >= 2
            and len(right.strip().split()) >= 2
            and not re.search(r"\d", right)
        ):
            return "Daftar Kolektif & Administrasi"
    return None


def _build_target_state(db, target_pids: Set[int]):
    active_shas: Dict[int, Set[str]] = defaultdict(set)
    active_keys: Dict[Tuple[int, str], Dict[Tuple[str, int], Any]] = defaultdict(dict)
    all_keys: Dict[Tuple[int, str], Set[Tuple[str, int]]] = defaultdict(set)
    if not target_pids:
        return active_shas, active_keys, all_keys

    doc_ids: Set[int] = set()
    sert_rows = db.query(Sertifikasi).filter(Sertifikasi.id_pegawai.in_(target_pids)).all()
    pel_rows = db.query(Pelatihan).filter(Pelatihan.id_pegawai.in_(target_pids)).all()
    for s in sert_rows:
        if s.id_dokumen:
            doc_ids.add(int(s.id_dokumen))
    for p in pel_rows:
        if p.id_dokumen:
            doc_ids.add(int(p.id_dokumen))

    sha_by_doc: Dict[int, str] = {}
    if doc_ids:
        for did, sha in db.query(Dokumen.id_dokumen, Dokumen.sha256).filter(Dokumen.id_dokumen.in_(doc_ids)).all():
            if sha:
                sha_by_doc[int(did)] = sha

    for s in sert_rows:
        pid = int(s.id_pegawai)
        key = (_norm_title(s.judul_sertifikasi), int(s.tahun_sertifikasi or 0))
        all_keys[(pid, "sertifikasi")].add(key)
        if s.deleted_at is None:
            active_keys[(pid, "sertifikasi")][key] = s
            sha = sha_by_doc.get(int(s.id_dokumen)) if s.id_dokumen else None
            if sha:
                active_shas[pid].add(sha)

    for p in pel_rows:
        pid = int(p.id_pegawai)
        key = (_norm_title(p.judul_pelatihan), int(p.tahun_pelaksanaan or 0))
        all_keys[(pid, "pelatihan")].add(key)
        if p.deleted_at is None:
            active_keys[(pid, "pelatihan")][key] = p
            sha = sha_by_doc.get(int(p.id_dokumen)) if p.id_dokumen else None
            if sha:
                active_shas[pid].add(sha)

    return active_shas, active_keys, all_keys


def _merge_pegawai_acid(
    db,
    *,
    src: Pegawai,
    dst: Pegawai,
    active_shas,
    active_keys,
    all_keys,
    now_dt: datetime,
    commit: bool,
    snapshot: Dict[str, Any],
    counts: Counter,
    label: str,
) -> None:
    keep_id = int(dst.id_pegawai)
    drop_id = int(src.id_pegawai)
    if keep_id == drop_id:
        return

    def _get_dok(did):
        return db.query(Dokumen).filter(Dokumen.id_dokumen == int(did)).first() if did else None

    for s in (
        db.query(Sertifikasi)
        .filter(Sertifikasi.id_pegawai == drop_id, Sertifikasi.deleted_at.is_(None))
        .order_by(Sertifikasi.id_sertifikasi.asc())
        .all()
    ):
        key = (_norm_title(s.judul_sertifikasi), int(s.tahun_sertifikasi or 0))
        dok = _get_dok(s.id_dokumen)
        sha = dok.sha256 if (dok and dok.sha256) else None
        is_dup = (key in all_keys[(keep_id, "sertifikasi")]) or bool(sha and sha in active_shas[keep_id])
        if is_dup:
            existing_act = active_keys[(keep_id, "sertifikasi")].get(key)
            if existing_act is not None and not existing_act.id_dokumen and s.id_dokumen:
                counts[f"{label}_sert_linked_pdf"] += 1
                if commit:
                    snapshot["linked_existing"].append({
                        "table": "sertifikasi",
                        "id": int(existing_act.id_sertifikasi),
                        "prev_id_dokumen": None,
                        "prev_file_path": existing_act.file_pdf_path,
                    })
                    existing_act.id_dokumen = s.id_dokumen
                    existing_act.file_pdf_path = existing_act.file_pdf_path or s.file_pdf_path
                    if dok:
                        snapshot["dokumen_prev"].append(_dok_snap(dok))
                        dok.kategori = "sertifikasi"
                        dok.ref_id = int(existing_act.id_sertifikasi)
                        dok.id_pegawai = keep_id
            counts[f"{label}_sert_dedup_deleted"] += 1
            if commit:
                s.deleted_at = now_dt
                snapshot["soft_deleted_sertifikasi_ids"].append(int(s.id_sertifikasi))
        else:
            counts[f"{label}_sert_moved"] += 1
            all_keys[(keep_id, "sertifikasi")].add(key)
            active_keys[(keep_id, "sertifikasi")][key] = s
            if sha:
                active_shas[keep_id].add(sha)
            if commit:
                snapshot["moved_sertifikasi"].append({
                    "id_sertifikasi": int(s.id_sertifikasi),
                    "prev_id_pegawai": drop_id,
                })
                s.id_pegawai = keep_id
                if dok:
                    snapshot["dokumen_prev"].append(_dok_snap(dok))
                    dok.id_pegawai = keep_id

    for p in (
        db.query(Pelatihan)
        .filter(Pelatihan.id_pegawai == drop_id, Pelatihan.deleted_at.is_(None))
        .order_by(Pelatihan.id_pelatihan.asc())
        .all()
    ):
        key = (_norm_title(p.judul_pelatihan), int(p.tahun_pelaksanaan or 0))
        dok = _get_dok(p.id_dokumen)
        sha = dok.sha256 if (dok and dok.sha256) else None
        is_dup = (key in all_keys[(keep_id, "pelatihan")]) or bool(sha and sha in active_shas[keep_id])
        if is_dup:
            existing_act = active_keys[(keep_id, "pelatihan")].get(key)
            if existing_act is not None and not existing_act.id_dokumen and p.id_dokumen:
                counts[f"{label}_pel_linked_pdf"] += 1
                if commit:
                    snapshot["linked_existing"].append({
                        "table": "pelatihan",
                        "id": int(existing_act.id_pelatihan),
                        "prev_id_dokumen": None,
                        "prev_file_path": existing_act.file_sertifikat_path,
                    })
                    existing_act.id_dokumen = p.id_dokumen
                    existing_act.file_sertifikat_path = existing_act.file_sertifikat_path or p.file_sertifikat_path
                    if dok:
                        snapshot["dokumen_prev"].append(_dok_snap(dok))
                        dok.kategori = "pelatihan"
                        dok.ref_id = int(existing_act.id_pelatihan)
                        dok.id_pegawai = keep_id
            counts[f"{label}_pel_dedup_deleted"] += 1
            if commit:
                p.deleted_at = now_dt
                snapshot["soft_deleted_pelatihan_ids"].append(int(p.id_pelatihan))
        else:
            counts[f"{label}_pel_moved"] += 1
            all_keys[(keep_id, "pelatihan")].add(key)
            active_keys[(keep_id, "pelatihan")][key] = p
            if sha:
                active_shas[keep_id].add(sha)
            if commit:
                snapshot["moved_pelatihan"].append({
                    "id_pelatihan": int(p.id_pelatihan),
                    "prev_id_pegawai": drop_id,
                })
                p.id_pegawai = keep_id
                if dok:
                    snapshot["dokumen_prev"].append(_dok_snap(dok))
                    dok.id_pegawai = keep_id

    for r in db.query(RiwayatSertifikasi).filter(RiwayatSertifikasi.id_pegawai == drop_id).all():
        counts[f"{label}_riw_moved"] += 1
        if commit:
            snapshot["moved_riwayat"].append({
                "id_riwayat": int(r.id_riwayat),
                "prev_id_pegawai": drop_id,
            })
            r.id_pegawai = keep_id
            dok = _get_dok(r.id_dokumen)
            if dok:
                snapshot["dokumen_prev"].append(_dok_snap(dok))
                dok.id_pegawai = keep_id

    for dok in db.query(Dokumen).filter(Dokumen.id_pegawai == drop_id).all():
        if commit:
            snapshot["dokumen_prev"].append(_dok_snap(dok))
            dok.id_pegawai = keep_id

    if commit:
        src.deleted_at = now_dt
        src.status_aktif = 0
        snapshot["soft_deleted_pegawai"].append({
            "id_pegawai": drop_id,
            "nid": src.nid,
            "nama_lengkap": src.nama_lengkap,
            "prev_status_aktif": 1,
            "reason": f"{label}_merged_into_{dst.nid}",
        })


def run_cleanup(
    db,
    *,
    commit: bool = False,
    actor_nid: str = "SYSTEM_MAINTENANCE",
    batch_id: str = "cleanup_non_person_20261229",
) -> Tuple[Counter, Dict[str, Any]]:
    now_dt = now_utc_naive()
    counts: Counter = Counter()
    snapshot: Dict[str, Any] = {
        "batch_id": batch_id,
        "executed_at": now_dt.isoformat(),
        "actor_nid": actor_nid,
        "renamed_pegawai": [],
        "moved_sertifikasi": [],
        "moved_pelatihan": [],
        "moved_riwayat": [],
        "linked_existing": [],
        "dokumen_prev": [],
        "created_lampiran_ids": [],
        "soft_deleted_sertifikasi_ids": [],
        "soft_deleted_pelatihan_ids": [],
        "soft_deleted_pegawai": [],
        "soft_deleted_ext": [],
    }
    plan_lines: List[str] = []

    active_user_peg_ids: Set[int] = {
        int(r[0])
        for r in db.query(User.id_pegawai).filter(User.deleted_at.is_(None), User.id_pegawai.isnot(None)).all()
    }

    all_active: List[Pegawai] = (
        db.query(Pegawai)
        .filter(Pegawai.deleted_at.is_(None))
        .order_by(Pegawai.id_pegawai.asc())
        .all()
    )
    by_id: Dict[int, Pegawai] = {int(p.id_pegawai): p for p in all_active}
    official_by_nid: Dict[str, Pegawai] = {}
    for p in all_active:
        nid_u = (p.nid or "").strip().upper()
        if not is_synthetic_nid(nid_u):
            official_by_nid[nid_u] = p

    handled_pids: Set[int] = set()

    # Pre-collect merge targets to load dedup state once
    target_pids: Set[int] = set()
    compound_pairs: List[Tuple[Pegawai, Pegawai]] = []
    for p in all_active:
        if not is_synthetic_nid(p.nid):
            continue
        comp = extract_compound_nid_name(p.nama_lengkap)
        if comp is None:
            continue
        nid_cand, _nama_cand, _tail = comp
        dst = official_by_nid.get(nid_cand)
        if dst is not None and int(p.id_pegawai) not in active_user_peg_ids:
            compound_pairs.append((p, dst))
            target_pids.add(int(dst.id_pegawai))

    # Locate specific Phase B targets
    def _find_active_by_name(target_name: str, *, prefer_syn: bool = True) -> Optional[Pegawai]:
        tn = target_name.strip().lower()
        matches = [p for p in all_active if (p.nama_lengkap or "").strip().lower() == tn]
        if not matches:
            return None
        if prefer_syn:
            syn_m = [p for p in matches if is_synthetic_nid(p.nid)]
            if syn_m:
                return syn_m[0]
        return matches[0]

    maliza_dst = _find_active_by_name("Maliza Manik", prefer_syn=True)
    if maliza_dst:
        target_pids.add(int(maliza_dst.id_pegawai))
    hermanto_dst = _find_active_by_name("HERMANTO", prefer_syn=True)
    if hermanto_dst:
        target_pids.add(int(hermanto_dst.id_pegawai))
    dedy_dst = _find_active_by_name("Dedy Lukito", prefer_syn=True)
    if dedy_dst:
        target_pids.add(int(dedy_dst.id_pegawai))

    active_shas, active_keys, all_keys = _build_target_state(db, target_pids)

    # ------------------------------------------------------------------
    # PHASE A: Auto-merge compound `NID - Nama - Judul` (NON-NID-*)
    # ------------------------------------------------------------------
    for src, dst in compound_pairs:
        pid = int(src.id_pegawai)
        if pid in handled_pids:
            continue
        handled_pids.add(pid)
        counts["phase_a_compound_merged"] += 1
        plan_lines.append(f"  [A MERGE] id={pid} {src.nama_lengkap!r} -> nid={dst.nid} (id={dst.id_pegawai} {dst.nama_lengkap!r})")
        _merge_pegawai_acid(
            db,
            src=src,
            dst=dst,
            active_shas=active_shas,
            active_keys=active_keys,
            all_keys=all_keys,
            now_dt=now_dt,
            commit=commit,
            snapshot=snapshot,
            counts=counts,
            label="phase_a",
        )

    # ------------------------------------------------------------------
    # PHASE B: Specific verified real-person fixes
    # ------------------------------------------------------------------
    for p in all_active:
        pid = int(p.id_pegawai)
        if pid in handled_pids:
            continue
        name = (p.nama_lengkap or "").strip()
        nid_u = (p.nid or "").strip().upper()

        # B1: Official typo ANDI PURN0M0 -> ANDI PURNOMO
        if nid_u == "8026026NDY" and name == "ANDI PURN0M0":
            handled_pids.add(pid)
            counts["phase_b_renamed"] += 1
            plan_lines.append(f"  [B RENAME] id={pid} nid={nid_u} {name!r} -> 'ANDI PURNOMO'")
            if commit:
                snapshot["renamed_pegawai"].append({
                    "id_pegawai": pid,
                    "prev_nama": p.nama_lengkap,
                    "new_nama": "ANDI PURNOMO",
                })
                p.nama_lengkap = "ANDI PURNOMO"
            continue

        if not is_synthetic_nid(nid_u) or pid in active_user_peg_ids:
            continue

        # B2: OCR garbage `t\fializa t\4anik` -> merge into Maliza Manik
        if name == "t\\fializa t\\4anik" and maliza_dst is not None:
            handled_pids.add(pid)
            counts["phase_b_merged"] += 1
            plan_lines.append(f"  [B MERGE] id={pid} {name!r} -> id={maliza_dst.id_pegawai} {maliza_dst.nama_lengkap!r}")
            _merge_pegawai_acid(
                db,
                src=p,
                dst=maliza_dst,
                active_shas=active_shas,
                active_keys=active_keys,
                all_keys=all_keys,
                now_dt=now_dt,
                commit=commit,
                snapshot=snapshot,
                counts=counts,
                label="phase_b",
            )
            continue

        # B3: `Dedy Lukito - Petugas K3 Kimia` -> rename or merge into Dedy Lukito
        if name == "Dedy Lukito - Petugas K3 Kimia":
            handled_pids.add(pid)
            if dedy_dst is not None and int(dedy_dst.id_pegawai) != pid:
                counts["phase_b_merged"] += 1
                plan_lines.append(f"  [B MERGE] id={pid} {name!r} -> id={dedy_dst.id_pegawai} {dedy_dst.nama_lengkap!r}")
                _merge_pegawai_acid(
                    db,
                    src=p,
                    dst=dedy_dst,
                    active_shas=active_shas,
                    active_keys=active_keys,
                    all_keys=all_keys,
                    now_dt=now_dt,
                    commit=commit,
                    snapshot=snapshot,
                    counts=counts,
                    label="phase_b",
                )
            else:
                counts["phase_b_renamed"] += 1
                plan_lines.append(f"  [B RENAME] id={pid} {name!r} -> 'Dedy Lukito'")
                if commit:
                    snapshot["renamed_pegawai"].append({
                        "id_pegawai": pid,
                        "prev_nama": p.nama_lengkap,
                        "new_nama": "Dedy Lukito",
                    })
                    p.nama_lengkap = "Dedy Lukito"
            continue

        # B4: `Hermanto - K3 Bangunan Tinggi Tingkat 2` -> merge into HERMANTO
        if name == "Hermanto - K3 Bangunan Tinggi Tingkat 2" and hermanto_dst is not None:
            handled_pids.add(pid)
            counts["phase_b_merged"] += 1
            plan_lines.append(f"  [B MERGE] id={pid} {name!r} -> id={hermanto_dst.id_pegawai} {hermanto_dst.nama_lengkap!r}")
            _merge_pegawai_acid(
                db,
                src=p,
                dst=hermanto_dst,
                active_shas=active_shas,
                active_keys=active_keys,
                all_keys=all_keys,
                now_dt=now_dt,
                commit=commit,
                snapshot=snapshot,
                counts=counts,
                label="phase_b",
            )
            continue

        # B5: Orphan OCR typo `A. Farhan Tzzat` when `A. Farhan Izzat` exists
        if name == "A. Farhan Tzzat" and _find_active_by_name("A. Farhan Izzat", prefer_syn=False) is not None:
            s_cnt = db.query(Sertifikasi.id_sertifikasi).filter(Sertifikasi.id_pegawai == pid, Sertifikasi.deleted_at.is_(None)).count()
            p_cnt = db.query(Pelatihan.id_pelatihan).filter(Pelatihan.id_pegawai == pid, Pelatihan.deleted_at.is_(None)).count()
            r_cnt = db.query(RiwayatSertifikasi.id_riwayat).filter(RiwayatSertifikasi.id_pegawai == pid).count()
            if s_cnt == 0 and p_cnt == 0 and r_cnt == 0:
                handled_pids.add(pid)
                counts["phase_b_orphan_typo_deleted"] += 1
                plan_lines.append(f"  [B DELETE] id={pid} {name!r} (orphan typo duplikat 'A. Farhan Izzat')")
                if commit:
                    snapshot["soft_deleted_pegawai"].append({
                        "id_pegawai": pid,
                        "nid": p.nid,
                        "nama_lengkap": p.nama_lengkap,
                        "prev_status_aktif": int(p.status_aktif or 1),
                        "reason": "phase_b_orphan_typo_farhan",
                    })
                    p.deleted_at = now_dt
                    p.status_aktif = 0

    # ------------------------------------------------------------------
    # PHASE C & D: Remaining NON-NID-* failing validate_person_name
    # ------------------------------------------------------------------
    existing_lamp_doc_ids: Set[int] = {
        int(r[0])
        for r in db.query(LampiranKegiatan.id_dokumen).filter(
            LampiranKegiatan.deleted_at.is_(None),
            LampiranKegiatan.id_dokumen.isnot(None),
        ).all()
    }

    for p in all_active:
        pid = int(p.id_pegawai)
        if pid in handled_pids:
            continue
        if not is_synthetic_nid(p.nid):
            continue
        if pid in active_user_peg_ids:
            counts["skipped_active_user"] += 1
            continue

        _, err = validate_person_name(
            p.nama_lengkap,
            nid=None,
            allow_hr_disambiguator=False,
            strict_digits=True,
        )
        if err is None:
            continue

        handled_pids.add(pid)
        lamp_cat = classify_lampiran_category(p.nama_lengkap)
        sert_rows = (
            db.query(Sertifikasi)
            .filter(Sertifikasi.id_pegawai == pid, Sertifikasi.deleted_at.is_(None))
            .order_by(Sertifikasi.id_sertifikasi.asc())
            .all()
        )
        pel_rows = (
            db.query(Pelatihan)
            .filter(Pelatihan.id_pelatihan.isnot(None), Pelatihan.id_pegawai == pid, Pelatihan.deleted_at.is_(None))
            .order_by(Pelatihan.id_pelatihan.asc())
            .all()
        )

        if lamp_cat is not None:
            counts["phase_c_pegawai_promoted"] += 1
            plan_lines.append(f"  [C LAMPIRAN:{lamp_cat}] id={pid} s={len(sert_rows)} p={len(pel_rows)} | {p.nama_lengkap!r}")
            for s in sert_rows:
                dok = db.query(Dokumen).filter(Dokumen.id_dokumen == int(s.id_dokumen)).first() if s.id_dokumen else None
                if dok is not None and int(dok.id_dokumen) not in existing_lamp_doc_ids:
                    existing_lamp_doc_ids.add(int(dok.id_dokumen))
                    counts["phase_c_lampiran_created"] += 1
                    if commit:
                        sha = dok.sha256 or hashlib.sha256(f"doc:{dok.id_dokumen}".encode()).hexdigest()
                        lamp = LampiranKegiatan(
                            nama_file_asli=(dok.file_name or s.judul_sertifikasi or f"lampiran_{dok.id_dokumen}.pdf")[:255],
                            kategori_lampiran=lamp_cat[:120],
                            subfolder_ftp=(s.subfolder_ftp or f"Perapian_NonPerson/{s.tahun_sertifikasi or 2026}")[:150],
                            tahun=int(s.tahun_sertifikasi) if s.tahun_sertifikasi else None,
                            keterangan=f"[{batch_id}] Eks Sertifikasi #{s.id_sertifikasi} ({p.nama_lengkap})",
                            sha256=sha[:64],
                            id_dokumen=int(dok.id_dokumen),
                        )
                        db.add(lamp)
                        db.flush()
                        snapshot["created_lampiran_ids"].append(int(lamp.id_lampiran))
                        snapshot["dokumen_prev"].append(_dok_snap(dok))
                        dok.kategori = "lampiran_kegiatan"
                        dok.ref_id = int(lamp.id_lampiran)
                        dok.id_pegawai = None
                counts["phase_c_sert_soft_deleted"] += 1
                if commit:
                    s.deleted_at = now_dt
                    snapshot["soft_deleted_sertifikasi_ids"].append(int(s.id_sertifikasi))

            for pl in pel_rows:
                dok = db.query(Dokumen).filter(Dokumen.id_dokumen == int(pl.id_dokumen)).first() if pl.id_dokumen else None
                if dok is not None and int(dok.id_dokumen) not in existing_lamp_doc_ids:
                    existing_lamp_doc_ids.add(int(dok.id_dokumen))
                    counts["phase_c_lampiran_created"] += 1
                    if commit:
                        sha = dok.sha256 or hashlib.sha256(f"doc:{dok.id_dokumen}".encode()).hexdigest()
                        lamp = LampiranKegiatan(
                            nama_file_asli=(dok.file_name or pl.judul_pelatihan or f"lampiran_{dok.id_dokumen}.pdf")[:255],
                            kategori_lampiran=lamp_cat[:120],
                            subfolder_ftp=f"Perapian_NonPerson/{pl.tahun_pelaksanaan or 2026}"[:150],
                            tahun=int(pl.tahun_pelaksanaan) if pl.tahun_pelaksanaan else None,
                            keterangan=f"[{batch_id}] Eks Pelatihan #{pl.id_pelatihan} ({p.nama_lengkap})",
                            sha256=sha[:64],
                            id_dokumen=int(dok.id_dokumen),
                        )
                        db.add(lamp)
                        db.flush()
                        snapshot["created_lampiran_ids"].append(int(lamp.id_lampiran))
                        snapshot["dokumen_prev"].append(_dok_snap(dok))
                        dok.kategori = "lampiran_kegiatan"
                        dok.ref_id = int(lamp.id_lampiran)
                        dok.id_pegawai = None
                counts["phase_c_pel_soft_deleted"] += 1
                if commit:
                    pl.deleted_at = now_dt
                    snapshot["soft_deleted_pelatihan_ids"].append(int(pl.id_pelatihan))

            if commit:
                snapshot["soft_deleted_pegawai"].append({
                    "id_pegawai": pid,
                    "nid": p.nid,
                    "nama_lengkap": p.nama_lengkap,
                    "prev_status_aktif": int(p.status_aktif or 1),
                    "reason": f"phase_c_promoted_{lamp_cat}",
                })
                p.deleted_at = now_dt
                p.status_aktif = 0
        else:
            counts["phase_d_junk_pegawai_deleted"] += 1
            plan_lines.append(f"  [D DELETE] id={pid} s={len(sert_rows)} p={len(pel_rows)} | {p.nama_lengkap!r} ({err})")
            for s in sert_rows:
                counts["phase_d_sert_soft_deleted"] += 1
                if commit:
                    s.deleted_at = now_dt
                    snapshot["soft_deleted_sertifikasi_ids"].append(int(s.id_sertifikasi))
            for pl in pel_rows:
                counts["phase_d_pel_soft_deleted"] += 1
                if commit:
                    pl.deleted_at = now_dt
                    snapshot["soft_deleted_pelatihan_ids"].append(int(pl.id_pelatihan))
            if commit:
                snapshot["soft_deleted_pegawai"].append({
                    "id_pegawai": pid,
                    "nid": p.nid,
                    "nama_lengkap": p.nama_lengkap,
                    "prev_status_aktif": int(p.status_aktif or 1),
                    "reason": f"phase_d_junk:{err[:80]}",
                })
                p.deleted_at = now_dt
                p.status_aktif = 0

    # ------------------------------------------------------------------
    # PHASE E: Soft-delete non-person `sertifikat_eksternal` + OCR dup
    # ------------------------------------------------------------------
    active_ext = (
        db.query(SertifikatEksternal)
        .filter(SertifikatEksternal.deleted_at.is_(None))
        .order_by(SertifikatEksternal.id_sertifikat_eksternal.asc())
        .all()
    )
    farhan_good_titles = {
        _norm_title(e.judul_pelatihan)
        for e in active_ext
        if (e.nama_peserta or "").strip() == "A. Farhan Izzat"
    }
    for e in active_ext:
        ename = (e.nama_peserta or "").strip()
        _, e_err = validate_person_name(ename, allow_hr_disambiguator=False, strict_digits=True)
        is_farhan_dup = ename == "A. Farhan Tzzat" and _norm_title(e.judul_pelatihan) in farhan_good_titles
        if e_err is None and not is_farhan_dup:
            continue
        reason = "ocr_dup_farhan" if is_farhan_dup else f"invalid_name:{e_err}"
        counts["phase_e_ext_soft_deleted"] += 1
        plan_lines.append(f"  [E EXT DELETE] ext_id={e.id_sertifikat_eksternal} {ename!r} ({reason})")
        if commit:
            snapshot["soft_deleted_ext"].append({
                "id_sertifikat_eksternal": int(e.id_sertifikat_eksternal),
                "prev_qr_token": e.qr_token,
                "nama_peserta": e.nama_peserta,
                "reason": reason[:100],
            })
            e.deleted_at = now_dt
            e.qr_token = None

    if commit:
        db.add(AuditLog(
            nid=actor_nid,
            nama="System Maintenance Script",
            role="admin",
            aksi=AUDIT_ACTION,
            entitas="pegawai",
            entitas_id=batch_id[:60],
            modul="pegawai",
            rincian=(
                f"Cleanup pegawai non-orang: phase_a_merged={counts['phase_a_compound_merged']}, "
                f"phase_b_renamed={counts['phase_b_renamed']}, phase_b_merged={counts['phase_b_merged']}, "
                f"phase_b_orphan_del={counts['phase_b_orphan_typo_deleted']}, "
                f"phase_c_lampiran_peg={counts['phase_c_pegawai_promoted']} (lampiran={counts['phase_c_lampiran_created']}), "
                f"phase_d_junk_del={counts['phase_d_junk_pegawai_deleted']}, "
                f"phase_e_ext_del={counts['phase_e_ext_soft_deleted']}."
            )[:1000],
        ))
        db.commit()

    snapshot["plan_preview_count"] = len(plan_lines)
    snapshot["plan_lines"] = plan_lines
    return counts, snapshot


def run_rollback(db, snapshot_path: Path, actor_nid: str = "SYSTEM_MAINTENANCE") -> Counter:
    data = json.loads(snapshot_path.read_text(encoding="utf-8"))
    counts: Counter = Counter()

    for item in data.get("soft_deleted_ext", []):
        e = db.query(SertifikatEksternal).filter(
            SertifikatEksternal.id_sertifikat_eksternal == int(item["id_sertifikat_eksternal"])
        ).first()
        if e:
            e.deleted_at = None
            e.qr_token = item.get("prev_qr_token")
            counts["restored_ext"] += 1

    for item in data.get("soft_deleted_pegawai", []):
        p = db.query(Pegawai).filter(Pegawai.id_pegawai == int(item["id_pegawai"])).first()
        if p:
            p.deleted_at = None
            p.status_aktif = int(item.get("prev_status_aktif", 1))
            counts["restored_pegawai"] += 1

    for sid in data.get("soft_deleted_sertifikasi_ids", []):
        s = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == int(sid)).first()
        if s:
            s.deleted_at = None
            counts["restored_sertifikasi"] += 1

    for plid in data.get("soft_deleted_pelatihan_ids", []):
        pl = db.query(Pelatihan).filter(Pelatihan.id_pelatihan == int(plid)).first()
        if pl:
            pl.deleted_at = None
            counts["restored_pelatihan"] += 1

    for item in data.get("moved_sertifikasi", []):
        s = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == int(item["id_sertifikasi"])).first()
        if s:
            s.id_pegawai = int(item["prev_id_pegawai"])
            counts["reverted_sert_owner"] += 1

    for item in data.get("moved_pelatihan", []):
        pl = db.query(Pelatihan).filter(Pelatihan.id_pelatihan == int(item["id_pelatihan"])).first()
        if pl:
            pl.id_pegawai = int(item["prev_id_pegawai"])
            counts["reverted_pel_owner"] += 1

    for item in data.get("moved_riwayat", []):
        r = db.query(RiwayatSertifikasi).filter(RiwayatSertifikasi.id_riwayat == int(item["id_riwayat"])).first()
        if r:
            r.id_pegawai = int(item["prev_id_pegawai"])
            counts["reverted_riw_owner"] += 1

    for item in data.get("linked_existing", []):
        if item["table"] == "sertifikasi":
            s = db.query(Sertifikasi).filter(Sertifikasi.id_sertifikasi == int(item["id"])).first()
            if s:
                s.id_dokumen = item.get("prev_id_dokumen")
                s.file_pdf_path = item.get("prev_file_path")
        elif item["table"] == "pelatihan":
            pl = db.query(Pelatihan).filter(Pelatihan.id_pelatihan == int(item["id"])).first()
            if pl:
                pl.id_dokumen = item.get("prev_id_dokumen")
                pl.file_sertifikat_path = item.get("prev_file_path")

    # Revert dokumen in reverse order so earliest previous state wins
    for item in reversed(data.get("dokumen_prev", [])):
        dok = db.query(Dokumen).filter(Dokumen.id_dokumen == int(item["id_dokumen"])).first()
        if dok:
            dok.kategori = item["kategori"]
            dok.ref_id = item["ref_id"]
            dok.id_pegawai = item["id_pegawai"]
            counts["reverted_dokumen"] += 1

    now_dt = now_utc_naive()
    for lid in data.get("created_lampiran_ids", []):
        lamp = db.query(LampiranKegiatan).filter(LampiranKegiatan.id_lampiran == int(lid)).first()
        if lamp and lamp.deleted_at is None:
            lamp.deleted_at = now_dt
            counts["soft_deleted_lampiran"] += 1

    for item in data.get("renamed_pegawai", []):
        p = db.query(Pegawai).filter(Pegawai.id_pegawai == int(item["id_pegawai"])).first()
        if p:
            p.nama_lengkap = item["prev_nama"]
            counts["reverted_rename"] += 1

    db.add(AuditLog(
        nid=actor_nid,
        nama="System Maintenance Script",
        role="admin",
        aksi="ROLLBACK_CLEANUP_NON_PERSON",
        entitas="pegawai",
        entitas_id=str(data.get("batch_id") or "unknown")[:60],
        modul="pegawai",
        rincian=f"Rollback {snapshot_path.name}: {dict(counts)}"[:1000],
    ))
    db.commit()
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description="Cleanup data pegawai non-orang (idempoten, soft-delete, reversibel).")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", help="Pratinjau tanpa menulis DB (default)")
    group.add_argument("--apply", action="store_true", help="Terapkan perubahan ke DB (wajib backup terlebih dahulu)")
    group.add_argument("--rollback", action="store_true", help="Pulihkan dari file JSON snapshot")
    parser.add_argument("--snapshot", default="", help="Path JSON snapshot untuk --rollback")
    parser.add_argument("--rollback-out", default="/tmp/cleanup_non_person_20261229_rollback.json")
    parser.add_argument("--actor-nid", default="SYSTEM_MAINTENANCE")
    parser.add_argument("--batch-id", default="cleanup_non_person_20261229")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        if args.rollback:
            if not args.snapshot:
                print("ERROR: --snapshot wajib diisi saat memakai --rollback.")
                return 2
            counts = run_rollback(db, Path(args.snapshot), actor_nid=args.actor_nid)
            print("ROLLBACK DONE:", dict(counts))
            return 0

        commit = bool(args.apply)
        counts, snapshot = run_cleanup(
            db,
            commit=commit,
            actor_nid=args.actor_nid,
            batch_id=args.batch_id,
        )
        print(f"=== {'APPLY' if commit else 'DRY-RUN'} SUMMARY ===")
        for k, v in sorted(counts.items()):
            print(f"  {k:34s}: {v}")
        print(f"  total_plan_actions                : {snapshot['plan_preview_count']}")
        for line in snapshot["plan_lines"]:
            print(line)

        if commit:
            rb_path = Path(args.rollback_out)
            rb_path.parent.mkdir(parents=True, exist_ok=True)
            rb_data = {k: v for k, v in snapshot.items() if k != "plan_lines"}
            rb_path.write_text(json.dumps(rb_data, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"\nRollback JSON written to: {rb_path}")
        else:
            print("\nDRY-RUN complete. No DB changes made. Re-run with --apply after DB backup.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
