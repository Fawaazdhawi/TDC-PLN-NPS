# ============================================================================
# KATEGORI        : CLI MAINTENANCE - PERBAIKAN SERTIFIKAT TTL 1990-AN & 2006
# FUNGSI          : Memperbaiki 7 sertifikat Kemnaker 2026 yang tgl_terbit-nya
#                   terisi tanggal lahir 1990-an (termasuk relink 43433 ke NID
#                   9013828RB) serta soft-delete 5 fragmen sisi belakang kartu
#                   LSP Migas & 1 cover Log Book kosong 2006 tanpa menghapus dokumen.
# CARI            : [CARI: fix_1990s_birth_date_certs, perbaikan sertifikat 1990an]
# TITIK UBAH UTAMA: run_fix, PHASE_A_SPECS, main
# ============================================================================

"""
Skrip pemeliharaan idempoten untuk membersihkan data sertifikat tahun 1990-an
& anomali 2006 (salah ekstraksi tanggal lahir sebagai `tgl_terbit`):

- Phase A (7 sertifikat Lisensi K3 Kemnaker 2026):
  Mengembalikan `tahun_sertifikasi = 2026`, `tgl_terbit` ke tanggal terbit asli
  Juni 2026 sesuai nomor sertifikat (`DDMMYY`), `tgl_expired` tetap `2031-06-XX`,
  menghitung ulang `status_masa_berlaku`, serta memindahkan kepemilikan kartu
  SUPRIYANTO (`5/0159160626/AS.01.04.8.12/VI/2026`) ke `9013828RB`
  (termasuk `dokumen.id_pegawai` dan `dokumen.file_name`).
- Phase B (5 fragmen sisi belakang kartu LSP PPSDM/PPT Migas):
  Compliance soft-delete (`deleted_at = now_utc_naive()`) tanpa menghapus
  baris `dokumen` agar `orphan_count=0` terjaga.
- Phase C (1 cover kosong LSPCI LOG BOOK 2006 tanpa PDF):
  Compliance soft-delete (`deleted_at = now_utc_naive()`).

Contoh:
    python scripts/fix_1990s_birth_date_certs.py --dry-run
    python scripts/fix_1990s_birth_date_certs.py --commit --actor-nid ADMIN
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PHASE_A_SPECS: Tuple[Dict[str, Any], ...] = (
    {
        "nomor_sertifikat": "5/0159160626/AS.01.04.8.12/VI/2026",
        "tahun": 2026,
        "tgl_terbit": date(2026, 6, 16),
        "tgl_expired": date(2031, 6, 16),
        "target_nid": "9013828RB",
    },
    {
        "nomor_sertifikat": "5/1642210626/AS.01.04.8.17/VI/2026",
        "tahun": 2026,
        "tgl_terbit": date(2026, 6, 21),
        "tgl_expired": date(2031, 6, 21),
        "target_nid": None,
    },
    {
        "nomor_sertifikat": "5/0332050626/AS.01.04.9.19/VI/2026",
        "tahun": 2026,
        "tgl_terbit": date(2026, 6, 5),
        "tgl_expired": date(2031, 6, 5),
        "target_nid": None,
    },
    {
        "nomor_sertifikat": "5/0412050626/AS.01.04.8.16/VI/2026",
        "tahun": 2026,
        "tgl_terbit": date(2026, 6, 5),
        "tgl_expired": date(2031, 6, 5),
        "target_nid": None,
    },
    {
        "nomor_sertifikat": "5/0333050626/AS.01.04.8.16/VI/2026",
        "tahun": 2026,
        "tgl_terbit": date(2026, 6, 5),
        "tgl_expired": date(2031, 6, 5),
        "target_nid": None,
    },
    {
        "nomor_sertifikat": "5/0335050626/AS.01.04.8.17/VI/2026",
        "tahun": 2026,
        "tgl_terbit": date(2026, 6, 5),
        "tgl_expired": date(2031, 6, 5),
        "target_nid": None,
    },
    {
        "nomor_sertifikat": "5/0336050626/AS.01.04.8.11/VI/2026",
        "tahun": 2026,
        "tgl_terbit": date(2026, 6, 5),
        "tgl_expired": date(2031, 6, 5),
        "target_nid": None,
    },
)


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


def _plan_phase_a(db) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    from sqlalchemy import func
    from models import Dokumen, Pegawai, Sertifikasi
    from services.pdf_storage_service import build_download_filename

    planned: List[Dict[str, Any]] = []
    blockers: List[Dict[str, Any]] = []

    for spec in PHASE_A_SPECS:
        rows = (
            db.query(Sertifikasi, Pegawai)
            .join(Pegawai, Pegawai.id_pegawai == Sertifikasi.id_pegawai)
            .filter(
                Sertifikasi.deleted_at.is_(None),
                Sertifikasi.nomor_sertifikat == spec["nomor_sertifikat"],
            )
            .order_by(Sertifikasi.id_sertifikasi.asc())
            .all()
        )
        for cert, peg in rows:
            target_peg = peg
            if spec["target_nid"] and (peg.nid or "").upper() != spec["target_nid"].upper():
                cand_peg = (
                    db.query(Pegawai)
                    .filter(
                        func.upper(Pegawai.nid) == spec["target_nid"].upper(),
                        Pegawai.deleted_at.is_(None),
                    )
                    .first()
                )
                if cand_peg is None:
                    blockers.append({
                        "phase": "A",
                        "id_sertifikasi": int(cert.id_sertifikasi),
                        "reason": f"Target pegawai {spec['target_nid']} tidak ditemukan",
                    })
                    continue
                target_peg = cand_peg

            expected_status = Sertifikasi.hitung_status(spec["tgl_expired"])
            dok_needs_relink = False
            dok = None
            if cert.id_dokumen is not None and spec["target_nid"]:
                dok = db.query(Dokumen).filter(Dokumen.id_dokumen == cert.id_dokumen).first()
                if dok is not None:
                    expected_fn = build_download_filename(
                        target_peg.nid, target_peg.nama_lengkap, cert.judul_sertifikasi
                    )
                    dok_needs_relink = (
                        dok.id_pegawai != target_peg.id_pegawai or dok.file_name != expected_fn
                    )

            needs_update = (
                int(cert.tahun_sertifikasi) != int(spec["tahun"])
                or cert.tgl_terbit != spec["tgl_terbit"]
                or cert.tgl_expired != spec["tgl_expired"]
                or cert.status_masa_berlaku != expected_status
                or int(cert.id_pegawai) != int(target_peg.id_pegawai)
                or dok_needs_relink
            )
            if not needs_update:
                continue

            collision = (
                db.query(Sertifikasi.id_sertifikasi)
                .filter(
                    Sertifikasi.deleted_at.is_(None),
                    Sertifikasi.id_pegawai == target_peg.id_pegawai,
                    Sertifikasi.judul_sertifikasi == cert.judul_sertifikasi,
                    Sertifikasi.tahun_sertifikasi == spec["tahun"],
                    Sertifikasi.id_sertifikasi != cert.id_sertifikasi,
                )
                .first()
            )
            if collision is not None:
                blockers.append({
                    "phase": "A",
                    "id_sertifikasi": int(cert.id_sertifikasi),
                    "reason": (
                        f"Bentrok unique key (id_pegawai={target_peg.id_pegawai}, "
                        f"judul={cert.judul_sertifikasi}, tahun={spec['tahun']}) dengan id={collision[0]}"
                    ),
                })
                continue

            planned.append({
                "cert": cert,
                "dok": dok,
                "target_peg": target_peg,
                "spec": spec,
                "expected_status": expected_status,
                "summary": {
                    "id_sertifikasi": int(cert.id_sertifikasi),
                    "nomor_sertifikat": cert.nomor_sertifikat,
                    "from_nid": peg.nid,
                    "to_nid": target_peg.nid,
                    "from_tahun": int(cert.tahun_sertifikasi),
                    "to_tahun": int(spec["tahun"]),
                    "from_tgl_terbit": cert.tgl_terbit.isoformat() if cert.tgl_terbit else None,
                    "to_tgl_terbit": spec["tgl_terbit"].isoformat(),
                    "tgl_expired": spec["tgl_expired"].isoformat(),
                    "relink_dokumen_id": int(cert.id_dokumen) if (dok_needs_relink and cert.id_dokumen) else None,
                },
            })

    return planned, blockers


def _plan_phase_b(db) -> List[Dict[str, Any]]:
    from sqlalchemy import and_, func, or_
    from models import Pegawai, Sertifikasi

    rows = (
        db.query(Sertifikasi, Pegawai)
        .join(Pegawai, Pegawai.id_pegawai == Sertifikasi.id_pegawai)
        .filter(
            Sertifikasi.deleted_at.is_(None),
            Pegawai.deleted_at.is_(None),
            or_(
                and_(
                    func.upper(Pegawai.nid) == "9016043UJ",
                    Sertifikasi.tahun_sertifikasi == 1990,
                    func.lower(Sertifikasi.nomor_sertifikat) == "ister",
                ),
                and_(
                    func.upper(Pegawai.nid) == "9016046UJ",
                    Sertifikasi.tahun_sertifikasi == 1990,
                    func.lower(Sertifikasi.nomor_sertifikat) == "ister",
                ),
                and_(
                    func.upper(Pegawai.nid) == "9313022KP",
                    Sertifikasi.tahun_sertifikasi == 1993,
                    Sertifikasi.nomor_sertifikat == "34.000008.19",
                ),
            ),
        )
        .order_by(Sertifikasi.id_sertifikasi.asc())
        .all()
    )
    return [
        {
            "cert": cert,
            "summary": {
                "id_sertifikasi": int(cert.id_sertifikasi),
                "nid": peg.nid,
                "nama_lengkap": peg.nama_lengkap,
                "judul_sertifikasi": cert.judul_sertifikasi,
                "nomor_sertifikat": cert.nomor_sertifikat,
                "tahun_sertifikasi": int(cert.tahun_sertifikasi),
                "id_dokumen": cert.id_dokumen,
            },
        }
        for cert, peg in rows
    ]


def _plan_phase_c(db) -> List[Dict[str, Any]]:
    from sqlalchemy import func
    from models import Pegawai, Sertifikasi

    rows = (
        db.query(Sertifikasi, Pegawai)
        .join(Pegawai, Pegawai.id_pegawai == Sertifikasi.id_pegawai)
        .filter(
            Sertifikasi.deleted_at.is_(None),
            Pegawai.deleted_at.is_(None),
            func.upper(Pegawai.nid) == "8813801RB",
            Sertifikasi.tahun_sertifikasi == 2006,
            Sertifikasi.nomor_sertifikat == "REG-8813801RB-DA37-2006",
            Sertifikasi.id_dokumen.is_(None),
        )
        .order_by(Sertifikasi.id_sertifikasi.asc())
        .all()
    )
    return [
        {
            "cert": cert,
            "summary": {
                "id_sertifikasi": int(cert.id_sertifikasi),
                "nid": peg.nid,
                "nama_lengkap": peg.nama_lengkap,
                "judul_sertifikasi": cert.judul_sertifikasi,
                "nomor_sertifikat": cert.nomor_sertifikat,
                "tahun_sertifikasi": int(cert.tahun_sertifikasi),
                "id_dokumen": cert.id_dokumen,
            },
        }
        for cert, peg in rows
    ]


def run_fix(db, *, commit: bool = False, actor_nid: str = "ADMIN") -> Dict[str, Any]:
    from config.timeutil import now_utc_naive
    from services.audit_service import record_audit
    from services.pdf_storage_service import build_download_filename

    actor = _resolve_actor_user(db, actor_nid)
    phase_a, blockers = _plan_phase_a(db)
    phase_b = _plan_phase_b(db)
    phase_c = _plan_phase_c(db)

    if commit and blockers:
        raise RuntimeError(f"Blocker terdeteksi pada Phase A: {blockers}")

    total_changes = len(phase_a) + len(phase_b) + len(phase_c)
    summary = {
        "mode": "commit" if commit else "dry_run",
        "phase_a_count": len(phase_a),
        "phase_b_count": len(phase_b),
        "phase_c_count": len(phase_c),
        "total_candidates": total_changes,
        "blockers": blockers,
        "phase_a_items": [item["summary"] for item in phase_a],
        "phase_b_items": [item["summary"] for item in phase_b],
        "phase_c_items": [item["summary"] for item in phase_c],
    }

    if commit and total_changes > 0:
        now_ts = now_utc_naive()
        for item in phase_a:
            cert = item["cert"]
            target_peg = item["target_peg"]
            spec = item["spec"]
            cert.id_pegawai = target_peg.id_pegawai
            cert.tahun_sertifikasi = spec["tahun"]
            cert.tgl_terbit = spec["tgl_terbit"]
            cert.tgl_expired = spec["tgl_expired"]
            cert.status_masa_berlaku = item["expected_status"]
            dok = item["dok"]
            if dok is not None:
                dok.id_pegawai = target_peg.id_pegawai
                dok.file_name = build_download_filename(
                    target_peg.nid, target_peg.nama_lengkap, cert.judul_sertifikasi
                )

        for item in phase_b:
            item["cert"].deleted_at = now_ts

        for item in phase_c:
            item["cert"].deleted_at = now_ts

        rincian_text = (
            f"Perbaikan sertifikat TTL 1990-an & 2006: "
            f"{len(phase_a)} Kemnaker diperbaiki ke 2026, "
            f"{len(phase_b)} fragmen sisi belakang Migas di-soft-delete, "
            f"{len(phase_c)} cover kosong Log Book 2006 di-soft-delete."
        )
        record_audit(
            aksi="PERBAIKAN_SERTIFIKAT_TTL_1990AN",
            entitas="sertifikasi",
            entitas_id="batch",
            rincian=rincian_text,
            user=actor,
            request=None,
            db=db,
            changes=summary,
        )
        db.commit()

    return summary


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Perbaikan idempoten sertifikat TTL tahun 1990-an & anomali 2006."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--dry-run",
        action="store_true",
        help="Pratinjau kandidat perbaikan tanpa menulis ke database (default).",
    )
    group.add_argument(
        "--commit",
        action="store_true",
        help="Terapkan perbaikan Phase A dan soft-delete Phase B/C secara atomik.",
    )
    parser.add_argument("--actor-nid", default="ADMIN", help="NID aktor untuk pencatatan audit_log.")
    parser.add_argument("--json", action="store_true", help="Output dalam format JSON (default).")
    args = parser.parse_args(argv)

    from config.database import SessionLocal

    db = SessionLocal()
    try:
        res = run_fix(db, commit=bool(args.commit), actor_nid=args.actor_nid)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 1 if res.get("blockers") else 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
