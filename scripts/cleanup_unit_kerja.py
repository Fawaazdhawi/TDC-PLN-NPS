# ============================================================================
# KATEGORI        : CLI MAINTENANCE - PEMBERSIHAN & NORMALISASI UNIT KERJA
# FUNGSI          : Menggabungkan (ACID merge) pegawai NON-NID duplikat 'Plan'
#                   ke pegawai ber-NID resmi dan menormalkan unit_kerja yang
#                   tercemar nama orang / angka / typo OCR / alias unit.
# CARI            : [CARI: cleanup unit kerja, normalisasi unit kerja, merge Plan NON-NID]
# TITIK UBAH UTAMA: run_cleanup, _resolve_plan_target, main
# ============================================================================

"""
Skrip pemeliharaan idempoten untuk membersihkan `pegawai.unit_kerja`:
1. Phase A: Menggabungkan pegawai `NON-NID-*` ber-unit `'Plan'` (hasil OCR judul berkas)
   ke pegawai ber-NID resminya melalui `merge_pegawai_non_nid()` (ACID + soft-delete + audit).
2. Phase B: Menormalkan `unit_kerja` pegawai non-Ellipse menggunakan `normalize_unit_kerja()`
   tanpa pernah mengubah `unit_kerja` resmi pegawai Master SDM Ellipse (`direktorat` terisi).

Contoh:
    python scripts/cleanup_unit_kerja.py --dry-run
    python scripts/cleanup_unit_kerja.py --commit --actor-nid ADMIN
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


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


def _resolve_plan_target(db, sumber) -> Optional[Any]:
    from sqlalchemy import func
    from models import Pegawai
    from services.nid_utils import is_synthetic_nid

    nama = str(sumber.nama_lengkap or "").strip()
    m_nid = re.match(r"^([A-Z0-9]{7,12})\s*-\s*", nama, re.I)
    if m_nid:
        target_nid = m_nid.group(1).upper()
        cand = (
            db.query(Pegawai)
            .filter(func.upper(Pegawai.nid) == target_nid, Pegawai.deleted_at.is_(None))
            .first()
        )
        if cand and not is_synthetic_nid(cand.nid):
            return cand

    if "_-_" in nama:
        prefix_raw = nama.split("_-_", 1)[0]
        prefix_clean = re.sub(r"\s+", " ", prefix_raw.replace("_", " ")).strip()
        if len(prefix_clean) >= 4:
            cands = [
                p
                for p in (
                    db.query(Pegawai)
                    .filter(
                        Pegawai.deleted_at.is_(None),
                        func.lower(Pegawai.nama_lengkap).like(f"{prefix_clean.lower()}%"),
                    )
                    .all()
                )
                if not is_synthetic_nid(p.nid)
            ]
            if len(cands) == 1:
                return cands[0]
    return None


def run_cleanup(db, *, commit: bool = False, actor_nid: str = "ADMIN") -> Dict[str, Any]:
    from sqlalchemy import func, or_
    from controllers.master_controller import merge_pegawai_non_nid
    from models import Pegawai
    from services.audit_service import record_audit
    from services.import_service import DEFAULT_INTERNAL_UNIT_FALLBACK, normalize_unit_kerja
    from services.nid_utils import is_synthetic_nid

    actor = _resolve_actor_user(db, actor_nid)

    before_units = sorted(
        {
            str(u or "")
            for (u,) in db.query(Pegawai.unit_kerja).filter(Pegawai.deleted_at.is_(None)).distinct().all()
        }
    )

    # Phase A: Merge duplikat NON-NID ber-unit 'Plan' ke pegawai ber-NID resmi
    plan_rows = (
        db.query(Pegawai)
        .filter(
            Pegawai.deleted_at.is_(None),
            Pegawai.unit_kerja == "Plan",
            Pegawai.nid.like("NON-NID-%"),
        )
        .order_by(Pegawai.id_pegawai.asc())
        .all()
    )

    planned_merges: List[Dict[str, Any]] = []
    unmatched_plan: List[Dict[str, Any]] = []
    for s in plan_rows:
        t = _resolve_plan_target(db, s)
        if t is None or int(t.id_pegawai) == int(s.id_pegawai):
            unmatched_plan.append({"id_pegawai": int(s.id_pegawai), "nid": s.nid, "nama_lengkap": s.nama_lengkap})
            continue
        planned_merges.append(
            {
                "id_sumber": int(s.id_pegawai),
                "sumber_nid": s.nid,
                "sumber_nama": s.nama_lengkap,
                "id_target": int(t.id_pegawai),
                "target_nid": t.nid,
                "target_nama": t.nama_lengkap,
                "target_unit": t.unit_kerja,
            }
        )

    merged_count = 0
    if commit:
        for item in planned_merges:
            merge_pegawai_non_nid(
                id_sumber=item["id_sumber"],
                id_target=item["id_target"],
                request=None,
                db=db,
                current_user=actor,
            )
            merged_count += 1

    # Phase B: Normalisasi unit_kerja pada pegawai non-Ellipse aktif
    known_units_ci: Dict[str, str] = {}
    for (u_name,) in (
        db.query(Pegawai.unit_kerja)
        .filter(Pegawai.deleted_at.is_(None), Pegawai.direktorat.isnot(None), Pegawai.direktorat != "")
        .distinct()
        .all()
    ):
        u_clean = re.sub(r"\s+", " ", str(u_name or "")).strip()
        if u_clean:
            known_units_ci[u_clean.lower()] = u_clean

    merged_source_ids = {m["id_sumber"] for m in planned_merges}
    non_ellipse_rows = (
        db.query(Pegawai)
        .filter(
            Pegawai.deleted_at.is_(None),
            or_(Pegawai.direktorat.is_(None), Pegawai.direktorat == ""),
        )
        .order_by(Pegawai.id_pegawai.asc())
        .all()
    )

    transition_counts: Counter[Tuple[str, str]] = Counter()
    unit_updates: List[Tuple[Any, str, str]] = []
    for p in non_ellipse_rows:
        if (not commit) and int(p.id_pegawai) in merged_source_ids:
            continue
        if is_synthetic_nid(p.nid) and p.deleted_at is not None:
            continue
        old_u = str(p.unit_kerja or "")
        new_u = (
            normalize_unit_kerja(
                old_u,
                nama_pegawai=p.nama_lengkap,
                known_units_ci=known_units_ci,
                strict_ocr=True,
                fallback=DEFAULT_INTERNAL_UNIT_FALLBACK,
            )
            or DEFAULT_INTERNAL_UNIT_FALLBACK
        )
        if new_u != old_u:
            transition_counts[(old_u, new_u)] += 1
            unit_updates.append((p, old_u, new_u))

    updated_count = 0
    if commit and unit_updates:
        for p, _old_u, new_u in unit_updates:
            p.unit_kerja = new_u
            updated_count += 1
        summary_msg = (
            f"Normalisasi {updated_count} pegawai non-Ellipse lintas "
            f"{len(transition_counts)} variasi unit kerja ke nilai kanonik/fallback."
        )
        record_audit(
            "NORMALISASI_UNIT_KERJA",
            "Pegawai",
            "BULK",
            summary_msg,
            actor,
            request=None,
            db=db,
        )
        db.commit()

    if commit:
        after_units = sorted(
            {
                str(u or "")
                for (u,) in db.query(Pegawai.unit_kerja).filter(Pegawai.deleted_at.is_(None)).distinct().all()
            }
        )
    else:
        sim_units = set(known_units_ci.values())
        for p in non_ellipse_rows:
            if int(p.id_pegawai) in merged_source_ids:
                continue
            old_u = str(p.unit_kerja or "")
            new_u = (
                normalize_unit_kerja(
                    old_u,
                    nama_pegawai=p.nama_lengkap,
                    known_units_ci=known_units_ci,
                    strict_ocr=True,
                    fallback=DEFAULT_INTERNAL_UNIT_FALLBACK,
                )
                or DEFAULT_INTERNAL_UNIT_FALLBACK
            )
            sim_units.add(new_u)
        after_units = sorted(sim_units)

    return {
        "mode": "commit" if commit else "dry_run",
        "before_distinct_units_count": len(before_units),
        "after_distinct_units_count": len(after_units),
        "plan_candidates_found": len(plan_rows),
        "planned_merges": planned_merges,
        "merged_count": merged_count,
        "unmatched_plan": unmatched_plan,
        "unit_updates_count": updated_count if commit else len(unit_updates),
        "transitions": [
            {"from": old_u, "to": new_u, "count": cnt}
            for (old_u, new_u), cnt in sorted(transition_counts.items(), key=lambda kv: (-kv[1], kv[0][0]))
        ],
        "after_units": after_units,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Pembersihan & normalisasi unit_kerja pegawai.")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--dry-run", action="store_true", help="Pratinjau perubahan tanpa menulis ke database (default).")
    group.add_argument("--commit", action="store_true", help="Terapkan merge ACID dan normalisasi ke database.")
    parser.add_argument("--actor-nid", default="ADMIN", help="NID aktor untuk pencatatan audit_log.")
    args = parser.parse_args(argv)

    from config.database import SessionLocal

    db = SessionLocal()
    try:
        res = run_cleanup(db, commit=bool(args.commit), actor_nid=args.actor_nid)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
