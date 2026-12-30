#!/usr/bin/env python3
"""
Backfill idempoten email korporat bawaan pegawai (Opsi A):
- Mengganti email placeholder (`@no-email.invalid` / `.invalid`), email fiktif lama
  (`@plnnusantarapower.co.id`), serta menormalkan template lowercase
  `<nid>@pln-npservices.com` menjadi `<UPPERCASE_NID>@pln-npservices.com`.
- Mempertahankan email manual/asli (mis. `@gmail.com`, `admin.tdc@pln-npservices.com`, dll.).
- Melewati seluruh pegawai tanpa NID resmi (`NON-NID-*`) agar tetap `@no-email.invalid`.

Contoh pemakaian:
  python scripts/backfill_employee_nid_email.py --dry-run
  python scripts/backfill_employee_nid_email.py --apply --rollback-out /tmp/rollback.json
  python scripts/backfill_employee_nid_email.py --rollback-from /tmp/rollback.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sqlalchemy.orm import Session  # noqa: E402

from config.database import SessionLocal  # noqa: E402
from models import Pegawai  # noqa: E402
from services.audit_service import record_audit  # noqa: E402
from services.nid_utils import (  # noqa: E402
    get_corp_tdc_email_domain,
    is_placeholder_email,
    is_synthetic_nid,
    make_default_corp_email,
)


def _should_backfill_option_a(nid: str, current_email: str, corp_dom: str) -> bool:
    cur = (current_email or "").strip()
    cur_l = cur.lower()
    nid_u = (nid or "").strip().upper()
    nid_l = nid_u.lower()
    if is_placeholder_email(cur_l):
        return True
    if cur_l.endswith("@plnnusantarapower.co.id"):
        return True
    if cur_l == f"{nid_l}@{corp_dom}" and cur != f"{nid_u}@{corp_dom}":
        return True
    return False


def run_backfill(
    db: Session,
    *,
    apply: bool = False,
    rollback_out: str | None = None,
    actor_nid: str = "ADMIN",
) -> Dict[str, Any]:
    corp_dom = get_corp_tdc_email_domain()
    all_peg: List[Pegawai] = db.query(Pegawai).order_by(Pegawai.id_pegawai.asc()).all()
    email_owners: Dict[str, str] = {
        (p.email_korporat or "").strip().lower(): (p.nid or "").strip().upper()
        for p in all_peg
        if p.email_korporat
    }

    updated_records: List[Dict[str, Any]] = []
    skipped_non_nid = 0
    skipped_manual = 0
    already_compliant = 0

    for p in all_peg:
        nid_u = (p.nid or "").strip().upper()
        cur_em = (p.email_korporat or "").strip()
        if is_synthetic_nid(nid_u):
            skipped_non_nid += 1
            continue
        target_exact = f"{nid_u}@{corp_dom}"
        if cur_em == target_exact:
            already_compliant += 1
            continue
        if not _should_backfill_option_a(nid_u, cur_em, corp_dom):
            skipped_manual += 1
            continue

        new_em = make_default_corp_email(nid_u, email_owners, domain=corp_dom)
        if new_em == cur_em:
            already_compliant += 1
            continue

        updated_records.append({
            "id_pegawai": int(p.id_pegawai),
            "nid": nid_u,
            "old_email": cur_em,
            "new_email": new_em,
        })
        email_owners.pop(cur_em.lower(), None)
        email_owners[new_em.lower()] = nid_u
        if apply:
            p.email_korporat = new_em

    summary: Dict[str, Any] = {
        "mode": "apply" if apply else "dry_run",
        "corp_domain": corp_dom,
        "total_scanned": len(all_peg),
        "updated_count": len(updated_records),
        "skipped_non_nid": skipped_non_nid,
        "skipped_manual": skipped_manual,
        "already_compliant": already_compliant,
        "sample_changes": updated_records[:15],
    }

    if apply and updated_records:
        if rollback_out:
            out_path = Path(rollback_out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(json.dumps(updated_records, indent=2, ensure_ascii=False), encoding="utf-8")
            summary["rollback_file"] = str(out_path)
        db.flush()
        record_audit(
            "BACKFILL_EMAIL_NID_TEMPLATE",
            "Pegawai",
            "BULK",
            (
                f"Backfill Opsi A email bawaan <UPPERCASE_NID>@{corp_dom}: "
                f"{len(updated_records)} diperbarui, {skipped_manual} email manual dipertahankan, "
                f"{skipped_non_nid} NON-NID dilewati."
            ),
            {"username_nid": actor_nid, "nid": actor_nid, "role": "admin"},
            db=db,
        )
        db.commit()
    else:
        db.rollback()

    return summary


def run_rollback(db: Session, rollback_from: str, *, actor_nid: str = "ADMIN") -> Dict[str, Any]:
    path = Path(rollback_from)
    entries = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(entries, list):
        raise ValueError("Format rollback JSON harus berupa list.")
    by_id = {p.id_pegawai: p for p in db.query(Pegawai).all()}
    restored = 0
    for item in entries:
        pid = int(item["id_pegawai"])
        old_em = str(item["old_email"])
        p = by_id.get(pid)
        if p and p.email_korporat != old_em:
            p.email_korporat = old_em
            restored += 1
    if restored:
        db.flush()
        record_audit(
            "ROLLBACK_EMAIL_NID_TEMPLATE",
            "Pegawai",
            "BULK",
            f"Rollback email bawaan NID dari {path.name}: {restored} baris dikembalikan.",
            {"username_nid": actor_nid, "nid": actor_nid, "role": "admin"},
            db=db,
        )
        db.commit()
    else:
        db.rollback()
    return {"mode": "rollback", "restored_count": restored, "source": str(path)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Backfill Opsi A email pegawai <UPPERCASE_NID>@pln-npservices.com")
    parser.add_argument("--dry-run", action="store_true", help="Pratinjau perubahan tanpa menyimpan (default).")
    parser.add_argument("--apply", action="store_true", help="Terapkan perubahan secara atomik ke database.")
    parser.add_argument("--rollback-out", default=None, help="Path output JSON rollback saat --apply.")
    parser.add_argument("--rollback-from", default=None, help="Kembalikan email dari file JSON rollback.")
    parser.add_argument("--actor-nid", default=os.getenv("ACTOR_NID", "ADMIN"), help="NID aktor untuk audit_log.")
    args = parser.parse_args()

    with SessionLocal() as db:
        if args.rollback_from:
            res = run_rollback(db, args.rollback_from, actor_nid=args.actor_nid)
        else:
            res = run_backfill(
                db,
                apply=bool(args.apply),
                rollback_out=args.rollback_out,
                actor_nid=args.actor_nid,
            )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
