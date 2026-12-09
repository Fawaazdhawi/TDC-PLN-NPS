# ============================================================================
# KATEGORI        : CLI MIGRASI DATA ENTERPRISE - BULK INGEST PDF SKALA BESAR
# FUNGSI          : Mengimpor ribuan arsip scan PDF (puluhan GB via rolling
#                   batch) dengan checkpoint JSONL resumable, praproses PyMuPDF
#                   multi-proses anti-C-heap leak (ProcessPoolExecutor +
#                   store_shrink), validasi upload_security, & audit atomik.
# CARI            : [CARI: bulk ingest pdf, migrasi puluhan GB, checkpoint jsonl, pre-kompresi pdf, CLI migrasi]
# TITIK UBAH UTAMA: _preprocess_pdf_worker, run_bulk_ingest, main
# ============================================================================

"""
CLI Server-Side Bulk PDF Ingest untuk Migrasi Skala Besar Portal Terpadu TDC.

Keunggulan dibanding unggah browser 1-per-1:
1. Resumable & idempoten lewat checkpoint JSONL (`--manifest-jsonl`).
2. Aman untuk PDF > 4 MB tanpa memotong halaman: validasi magic bytes hingga
   `--max-raw-mb` (default 50 MB), lalu pre-kompresi PyMuPDF di worker terpisah
   (`ProcessPoolExecutor(max_tasks_per_child=50)` + `store_shrink(100)`) agar
   fragmentasi native C-heap MuPDF selalu kembali ke OS.
3. Tetap melewati jalur resmi: `upload_security.py`, `dokumen_service.py`,
   `get_storage_backend()`, dan `record_audit()`.

Contoh:
    python scripts/bulk_ingest_migration.py --input-dir /srv/tdc/staging/batch1 --dry-run
    python scripts/bulk_ingest_migration.py --input-dir /srv/tdc/staging/batch1 --workers 2
"""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.upload_security import DEFAULT_MAX_UPLOAD_BYTES, validate_pdf_upload_bytes  # noqa: E402


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _sha256_file(path: Path) -> Tuple[str, int]:
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


def _preprocess_pdf_worker(file_path_str: str, max_raw_bytes: int) -> Dict[str, Any]:
    """
    Validasi & pre-kompresi satu berkas PDF di luar proses/transaksi DB.
    Dipanggil dalam worker subprocess (`max_tasks_per_child=50`) untuk merilis C-heap MuPDF.
    """
    from services.dokumen_service import (
        _import_pymupdf,
        get_pdf_base_target_bytes,
        optimize_pdf,
    )

    p = Path(file_path_str)
    try:
        with p.open("rb") as fh:
            raw = fh.read(max_raw_bytes + 1)
    except OSError as exc:
        return {"status": "ERROR", "code": "IO_ERROR", "message": f"Gagal membaca berkas: {exc}"}

    if not raw:
        return {"status": "ERROR", "code": "EMPTY_FILE", "message": "Berkas PDF kosong (0 byte)."}
    if len(raw) > max_raw_bytes:
        return {
            "status": "OVERSIZE_RAW",
            "code": "RAW_TOO_LARGE",
            "message": f"Ukuran mentah {len(raw)} bytes melebihi batas CLI {max_raw_bytes} bytes.",
            "source_bytes": len(raw),
        }

    try:
        raw = validate_pdf_upload_bytes(raw, max_bytes=max_raw_bytes)
    except Exception as exc:
        return {
            "status": "ERROR",
            "code": "INVALID_PDF",
            "message": f"Validasi struktur/magic-bytes PDF gagal: {exc}",
            "source_bytes": len(raw),
        }

    base_target = get_pdf_base_target_bytes()
    if len(raw) > DEFAULT_MAX_UPLOAD_BYTES or len(raw) > base_target:
        optimized, info = optimize_pdf(raw)
        pymupdf = _import_pymupdf()
        if pymupdf is not None:
            try:
                pymupdf.TOOLS.store_shrink(100)
            except Exception:
                pass
    else:
        optimized = raw
        info = {"ukuran_asli": len(raw), "ukuran": len(raw), "dioptimalkan": False}

    if len(optimized) > DEFAULT_MAX_UPLOAD_BYTES:
        return {
            "status": "OVERSIZE_AFTER_COMPRESS",
            "code": "OVERSIZE_AFTER_COMPRESS",
            "message": (
                f"Hasil kompresi masih {len(optimized)} bytes (> {DEFAULT_MAX_UPLOAD_BYTES} bytes) "
                "tanpa memotong halaman."
            ),
            "source_bytes": len(raw),
            "compressed_bytes": len(optimized),
        }

    return {
        "status": "READY",
        "bytes": optimized,
        "source_bytes": len(raw),
        "compressed_bytes": len(optimized),
        "info": info,
    }


def _load_checkpoint(manifest_path: Path) -> Dict[Tuple[str, str], Dict[str, Any]]:
    done: Dict[Tuple[str, str], Dict[str, Any]] = {}
    if not manifest_path.is_file():
        return done
    with manifest_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            ln = line.strip()
            if not ln:
                continue
            try:
                rec = json.loads(ln)
            except json.JSONDecodeError:
                continue
            key = (str(rec.get("rel_path") or ""), str(rec.get("source_sha256") or ""))
            status = str(rec.get("status") or "")
            if key[0] and key[1] and status in ("OK", "SKIPPED_EXISTS"):
                done[key] = rec
    return done


def _append_jsonl(manifest_path: Path, record: Dict[str, Any]) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with manifest_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        fh.flush()


def _append_csv_row(csv_path: Path, headers: List[str], row: List[Any]) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    is_new = not csv_path.exists() or csv_path.stat().st_size == 0
    with csv_path.open("a", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        if is_new:
            writer.writerow(headers)
        writer.writerow(row)


def _resolve_actor_user(actor_nid: str) -> Dict[str, Any]:
    from sqlalchemy import func
    from config.database import SessionLocal
    from models import User

    clean_nid = (actor_nid or "MIGRATION_CLI").strip().upper()
    db = SessionLocal()
    try:
        u = (
            db.query(User.id_user, User.username_nid, User.role)
            .filter(func.upper(User.username_nid) == clean_nid, User.deleted_at.is_(None))
            .first()
        )
        if u:
            return {"id_user": int(u[0]), "username_nid": u[1], "nid": u[1], "role": u[2] or "admin"}
    except Exception:
        pass
    finally:
        db.close()
    return {"id_user": None, "username_nid": clean_nid, "nid": clean_nid, "role": "admin"}


def _make_executor(workers: int, max_tasks_per_child: int):
    try:
        return concurrent.futures.ProcessPoolExecutor(
            max_workers=workers,
            max_tasks_per_child=max_tasks_per_child,
        )
    except TypeError:
        return concurrent.futures.ProcessPoolExecutor(max_workers=workers)


def run_bulk_ingest(
    input_dir: str,
    *,
    mode: str = "auto",
    tahun: Optional[int] = None,
    timpa: bool = False,
    dry_run: bool = False,
    manifest_jsonl: str = "bulk_ingest_checkpoint.jsonl",
    oversize_csv: str = "failed_oversize.csv",
    unmatched_csv: str = "unmatched_pdfs.csv",
    max_raw_mb: int = 50,
    workers: int = 2,
    max_tasks_per_child: int = 50,
    actor_nid: str = "MIGRATION_CLI",
) -> Dict[str, Any]:
    """Jalankan migrasi PDF massal secara idempoten dengan checkpoint JSONL."""
    from services import sertifikasi_service as svc

    root_dir = Path(input_dir).resolve()
    if not root_dir.is_dir():
        raise FileNotFoundError(f"Direktori input tidak ditemukan: {root_dir}")

    manifest_path = Path(manifest_jsonl).resolve()
    oversize_path = Path(oversize_csv).resolve()
    unmatched_path = Path(unmatched_csv).resolve()
    max_raw_bytes = max(1, int(max_raw_mb)) * 1024 * 1024
    eff_workers = max(1, min(4, int(workers)))
    eff_tasks_per_child = max(1, int(max_tasks_per_child))

    pdf_files = sorted(
        p for p in root_dir.rglob("*") if p.is_file() and p.suffix.lower() == ".pdf"
    )
    completed = _load_checkpoint(manifest_path)

    summary: Dict[str, Any] = {
        "input_dir": str(root_dir),
        "total_files": len(pdf_files),
        "dry_run": dry_run,
        "ok": 0,
        "dry_run_match": 0,
        "skipped_resume": 0,
        "skipped_exists": 0,
        "unmatched": 0,
        "oversize": 0,
        "failed": 0,
        "source_bytes_ok": 0,
        "stored_bytes_ok": 0,
    }

    candidates_to_process: List[Dict[str, Any]] = []
    for pdf_path in pdf_files:
        rel_path = pdf_path.relative_to(root_dir).as_posix()
        source_sha, source_size = _sha256_file(pdf_path)

        prev = completed.get((rel_path, source_sha))
        if prev and (prev.get("status") == "OK" or (prev.get("status") == "SKIPPED_EXISTS" and not timpa)):
            summary["skipped_resume"] += 1
            continue

        m = svc.match_pdf_filename(pdf_path.name, mode=mode, tahun=tahun, timpa=timpa)
        if not m.get("cocok"):
            err_code = str(m.get("error_code") or "TIDAK_COCOK")
            summary["unmatched"] += 1
            _append_csv_row(
                unmatched_path,
                ["filename", "rel_path", "error_code", "message", "kandidat"],
                [
                    pdf_path.name,
                    rel_path,
                    err_code,
                    m.get("pesan") or "",
                    "; ".join(m.get("kandidat") or []),
                ],
            )
            _append_jsonl(
                manifest_path,
                {
                    "rel_path": rel_path,
                    "source_sha256": source_sha,
                    "source_bytes": source_size,
                    "status": err_code,
                    "message": m.get("pesan") or "",
                    "timestamp": _utc_now_iso(),
                },
            )
            continue

        if m.get("sudah_ada_pdf") and not timpa:
            summary["skipped_exists"] += 1
            _append_jsonl(
                manifest_path,
                {
                    "rel_path": rel_path,
                    "source_sha256": source_sha,
                    "source_bytes": source_size,
                    "status": "SKIPPED_EXISTS",
                    "jenis": m.get("jenis"),
                    "ref_id": m.get("id"),
                    "timestamp": _utc_now_iso(),
                },
            )
            continue

        if dry_run:
            try:
                with pdf_path.open("rb") as fh:
                    raw_probe = fh.read(max_raw_bytes + 1)
                if not raw_probe or len(raw_probe) > max_raw_bytes:
                    raise ValueError("Ukuran berkas 0 atau melebihi batas CLI")
                validate_pdf_upload_bytes(raw_probe, max_bytes=max_raw_bytes)
                summary["dry_run_match"] += 1
                _append_jsonl(
                    manifest_path,
                    {
                        "rel_path": rel_path,
                        "source_sha256": source_sha,
                        "source_bytes": source_size,
                        "status": "DRY_RUN_MATCH",
                        "jenis": m.get("jenis"),
                        "ref_id": m.get("id"),
                        "timestamp": _utc_now_iso(),
                    },
                )
            except Exception as exc:
                summary["failed"] += 1
                _append_jsonl(
                    manifest_path,
                    {
                        "rel_path": rel_path,
                        "source_sha256": source_sha,
                        "source_bytes": source_size,
                        "status": "DRY_RUN_INVALID",
                        "message": str(exc),
                        "timestamp": _utc_now_iso(),
                    },
                )
            continue

        candidates_to_process.append(
            {
                "path": pdf_path,
                "rel_path": rel_path,
                "source_sha": source_sha,
                "source_size": source_size,
                "match": m,
            }
        )

    if dry_run or not candidates_to_process:
        return summary

    actor_user = _resolve_actor_user(actor_nid)

    def _commit_one(item: Dict[str, Any], prep: Dict[str, Any]) -> None:
        if prep.get("status") != "READY":
            code = str(prep.get("code") or prep.get("status") or "ERROR")
            if code in ("OVERSIZE_RAW", "OVERSIZE_AFTER_COMPRESS"):
                summary["oversize"] += 1
                _append_csv_row(
                    oversize_path,
                    ["filename", "rel_path", "code", "source_bytes", "compressed_bytes", "message"],
                    [
                        item["path"].name,
                        item["rel_path"],
                        code,
                        prep.get("source_bytes") or item["source_size"],
                        prep.get("compressed_bytes") or "",
                        prep.get("message") or "",
                    ],
                )
            else:
                summary["failed"] += 1
            _append_jsonl(
                manifest_path,
                {
                    "rel_path": item["rel_path"],
                    "source_sha256": item["source_sha"],
                    "source_bytes": item["source_size"],
                    "status": code,
                    "message": prep.get("message") or "",
                    "timestamp": _utc_now_iso(),
                },
            )
            return

        m = item["match"]
        ready_bytes: bytes = prep["bytes"]
        try:
            jenis = m["jenis"]
            ref_id = int(m["id"])
            if jenis == "sertifikat_eksternal":
                res = svc.upload_sertifikat_eksternal_pdf(ref_id, ready_bytes, actor_user)
            elif jenis == "sertifikasi":
                res = svc.upload_sertifikasi_pdf(ref_id, ready_bytes, actor_user)
            elif jenis == "riwayat":
                res = svc.upload_riwayat_pdf(ref_id, ready_bytes, actor_user)
            else:
                res = svc.upload_pelatihan_pdf(ref_id, ready_bytes, actor_user)
            doc_meta = res.get("dokumen") or {}
            stored_size = int(doc_meta.get("ukuran") or len(ready_bytes))
            summary["ok"] += 1
            summary["source_bytes_ok"] += item["source_size"]
            summary["stored_bytes_ok"] += stored_size
            _append_jsonl(
                manifest_path,
                {
                    "rel_path": item["rel_path"],
                    "source_sha256": item["source_sha"],
                    "status": "OK",
                    "jenis": jenis,
                    "ref_id": ref_id,
                    "source_bytes": item["source_size"],
                    "stored_bytes": stored_size,
                    "dokumen_sha256": doc_meta.get("sha256"),
                    "storage_backend": doc_meta.get("storage_backend"),
                    "timestamp": _utc_now_iso(),
                },
            )
        except Exception as exc:
            summary["failed"] += 1
            _append_jsonl(
                manifest_path,
                {
                    "rel_path": item["rel_path"],
                    "source_sha256": item["source_sha"],
                    "source_bytes": item["source_size"],
                    "status": "COMMIT_ERROR",
                    "message": str(exc),
                    "timestamp": _utc_now_iso(),
                },
            )

    if eff_workers == 1:
        for item in candidates_to_process:
            prep = _preprocess_pdf_worker(str(item["path"]), max_raw_bytes)
            _commit_one(item, prep)
    else:
        batch_window = max(eff_workers * 4, 8)
        with _make_executor(eff_workers, eff_tasks_per_child) as pool:
            for start in range(0, len(candidates_to_process), batch_window):
                chunk = candidates_to_process[start:start + batch_window]
                future_map = [
                    (item, pool.submit(_preprocess_pdf_worker, str(item["path"]), max_raw_bytes))
                    for item in chunk
                ]
                for item, fut in future_map:
                    try:
                        prep = fut.result()
                    except Exception as exc:
                        prep = {"status": "ERROR", "code": "WORKER_ERROR", "message": str(exc)}
                    _commit_one(item, prep)

    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="CLI Server-Side Bulk PDF Ingest (Resumable & PyMuPDF Safe)")
    parser.add_argument("--input-dir", required=True, help="Direktori batch berisi PDF hasil Certificate Manager")
    parser.add_argument("--mode", choices=("auto", "internal", "external"), default="auto")
    parser.add_argument("--tahun", type=int, default=None, help="Opsional filter tahun 4 digit (1980-2100)")
    parser.add_argument("--timpa", action="store_true", help="Timpa scan PDF yang sudah ada")
    parser.add_argument("--dry-run", action="store_true", help="Hanya validasi & cocokkan tanpa menulis DB/disk")
    parser.add_argument("--manifest-jsonl", default="bulk_ingest_checkpoint.jsonl")
    parser.add_argument("--oversize-csv", default="failed_oversize.csv")
    parser.add_argument("--unmatched-csv", default="unmatched_pdfs.csv")
    parser.add_argument("--max-raw-mb", type=int, default=50)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--max-tasks-per-child", type=int, default=50)
    parser.add_argument("--actor-nid", default="MIGRATION_CLI")
    parser.add_argument("--nice", type=int, default=10)
    args = parser.parse_args()

    if args.nice > 0:
        try:
            os.nice(args.nice)
        except OSError:
            pass

    res = run_bulk_ingest(
        args.input_dir,
        mode=args.mode,
        tahun=args.tahun,
        timpa=args.timpa,
        dry_run=args.dry_run,
        manifest_jsonl=args.manifest_jsonl,
        oversize_csv=args.oversize_csv,
        unmatched_csv=args.unmatched_csv,
        max_raw_mb=args.max_raw_mb,
        workers=args.workers,
        max_tasks_per_child=args.max_tasks_per_child,
        actor_nid=args.actor_nid,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
