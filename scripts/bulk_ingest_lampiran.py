# ============================================================================
# KATEGORI        : CLI MIGRASI DATA ENTERPRISE - BULK INGEST LAMPIRAN KEGIATAN
# FUNGSI          : Mengimpor arsip PDF lampiran kegiatan (subfolder_ftp) dari
#                   manifest JSON/JSONL/XLSX secara idempoten & resumable
#                   dengan pre-kompresi PyMuPDF <= 4 MB di luar transaksi DB,
#                   deduplikasi (subfolder_ftp, sha256), & record_audit atomik.
# CARI            : [CARI: bulk ingest lampiran, subfolder_ftp, manifest lampiran, CLI lampiran]
# TITIK UBAH UTAMA: load_manifest, run_bulk_ingest_lampiran, main
# ============================================================================

"""
CLI Server-Side Bulk Ingest Lampiran Kegiatan (`subfolder_ftp`).

Contoh:
    python scripts/bulk_ingest_lampiran.py --manifest /srv/tdc/staging/lampiran_manifest.json --dry-run
    python scripts/bulk_ingest_lampiran.py --manifest /srv/tdc/staging/lampiran_manifest.xlsx --commit --actor-nid ADMIN
"""

from __future__ import annotations

import argparse
import concurrent.futures
import csv
import hashlib
import json
import os
import re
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
    """Validasi & pre-kompresi satu PDF lampiran di luar transaksi DB (<= 4 MB)."""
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
            "message": f"Validasi magic-bytes PDF gagal: {exc}",
            "source_bytes": len(raw),
        }

    pymupdf = _import_pymupdf()
    page_count: Optional[int] = None
    if pymupdf is not None:
        try:
            doc = pymupdf.open(stream=raw, filetype="pdf")
            page_count = int(doc.page_count or 0) or None
            doc.close()
        except Exception:
            page_count = None

    base_target = get_pdf_base_target_bytes()
    if len(raw) > DEFAULT_MAX_UPLOAD_BYTES or len(raw) > base_target:
        optimized, info = optimize_pdf(raw)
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
        "jumlah_halaman": page_count,
        "info": info,
    }


def _load_checkpoint(checkpoint_path: Path) -> Dict[Tuple[str, str], Dict[str, Any]]:
    done: Dict[Tuple[str, str], Dict[str, Any]] = {}
    if not checkpoint_path.is_file():
        return done
    with checkpoint_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            ln = line.strip()
            if not ln:
                continue
            try:
                rec = json.loads(ln)
            except json.JSONDecodeError:
                continue
            key = (str(rec.get("subfolder_ftp") or "").lower(), str(rec.get("source_sha256") or ""))
            status = str(rec.get("status") or "")
            if key[0] and key[1] and status in ("OK", "SKIPPED_EXISTS"):
                done[key] = rec
    return done


def _append_jsonl(path: Path, record: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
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

    clean_nid = (actor_nid or "ADMIN").strip().upper()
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


def _normalize_manifest_row(raw: Dict[str, Any], base_dir: Optional[Path] = None) -> Dict[str, Any]:
    norm = {str(k).strip().lower(): v for k, v in (raw or {}).items() if k is not None}
    file_raw = (
        norm.get("file_path")
        or norm.get("local_path")
        or norm.get("path")
        or norm.get("path_lokal")
        or norm.get("source_path")
        or norm.get("path_ftp_asli")
        or ""
    )
    file_str = str(file_raw).strip()
    resolved_path = Path(file_str)
    if file_str and not resolved_path.is_absolute() and base_dir is not None:
        resolved_path = (base_dir / resolved_path).resolve()

    nama_asli = str(
        norm.get("nama_file_asli")
        or norm.get("filename")
        or norm.get("nama_file")
        or (resolved_path.name if file_str else "")
    ).strip()

    subfolder = str(
        norm.get("subfolder_ftp")
        or norm.get("subfolder")
        or norm.get("folder_kegiatan")
        or ""
    ).strip()

    kategori = str(norm.get("kategori_lampiran") or norm.get("kategori") or "").strip() or None
    path_ftp = str(norm.get("path_ftp_asli") or norm.get("ftp_path") or file_str or "").strip() or None
    keterangan = str(norm.get("keterangan") or norm.get("catatan") or "").strip() or None

    raw_tahun = norm.get("tahun")
    tahun: Optional[int] = None
    if raw_tahun not in (None, ""):
        try:
            tahun = int(str(raw_tahun).strip())
        except (TypeError, ValueError):
            tahun = None
    if tahun is None:
        for candidate in (subfolder, path_ftp or "", nama_asli):
            m = re.search(r"\b(19\d{2}|20\d{2})\b", candidate)
            if m:
                tahun = int(m.group(1))
                break

    return {
        "file_path": resolved_path if file_str else None,
        "nama_file_asli": nama_asli,
        "subfolder_ftp": subfolder,
        "kategori_lampiran": kategori,
        "path_ftp_asli": path_ftp,
        "tahun": tahun,
        "keterangan": keterangan,
    }


def load_manifest(manifest_path: str, base_dir: Optional[str] = None) -> List[Dict[str, Any]]:
    """Muat daftar item lampiran dari berkas JSON, JSONL, atau XLSX."""
    mp = Path(manifest_path).resolve()
    if not mp.is_file():
        raise FileNotFoundError(f"Berkas manifest tidak ditemukan: {mp}")
    base = Path(base_dir).resolve() if base_dir else mp.parent
    suffix = mp.suffix.lower()

    raw_rows: List[Dict[str, Any]] = []
    if suffix == ".json":
        payload = json.loads(mp.read_text(encoding="utf-8"))
        if isinstance(payload, dict):
            raw_rows = list(payload.get("items") or payload.get("data") or [])
        elif isinstance(payload, list):
            raw_rows = list(payload)
        else:
            raise ValueError("Format JSON manifest harus berupa list objek atau {'items': [...]}.")
    elif suffix == ".jsonl":
        with mp.open("r", encoding="utf-8") as fh:
            for line in fh:
                ln = line.strip()
                if ln:
                    raw_rows.append(json.loads(ln))
    elif suffix in (".xlsx", ".xlsm"):
        import openpyxl

        wb = openpyxl.load_workbook(mp, read_only=True, data_only=True)
        try:
            ws = wb.active
            rows_iter = ws.iter_rows(values_only=True)
            headers = [str(c or "").strip() for c in next(rows_iter, ())]
            for row in rows_iter:
                if not any(v is not None and str(v).strip() != "" for v in row):
                    continue
                raw_rows.append({headers[i]: row[i] for i in range(min(len(headers), len(row))) if headers[i]})
        finally:
            wb.close()
    else:
        raise ValueError(f"Ekstensi manifest tidak didukung: {suffix} (gunakan .json, .jsonl, atau .xlsx).")

    return [_normalize_manifest_row(r, base_dir=base) for r in raw_rows]


def run_bulk_ingest_lampiran(
    manifest: str,
    *,
    base_dir: Optional[str] = None,
    dry_run: bool = True,
    checkpoint_jsonl: str = "lampiran_ingest_checkpoint.jsonl",
    oversize_csv: str = "lampiran_oversize.csv",
    max_raw_mb: int = 50,
    workers: int = 1,
    max_tasks_per_child: int = 50,
    actor_nid: str = "ADMIN",
) -> Dict[str, Any]:
    """Eksekusi bulk ingest lampiran kegiatan secara idempoten dan resumable."""
    from sqlalchemy import func, or_
    from config.database import SessionLocal
    from models.lampiran_kegiatan import LampiranKegiatan
    from services import lampiran_service

    items = load_manifest(manifest, base_dir=base_dir)
    cp_path = Path(checkpoint_jsonl).resolve()
    oversize_path = Path(oversize_csv).resolve()
    max_raw_bytes = max(1, int(max_raw_mb)) * 1024 * 1024
    eff_workers = max(1, min(4, int(workers)))
    eff_tasks_per_child = max(1, int(max_tasks_per_child))
    completed = _load_checkpoint(cp_path)

    summary: Dict[str, Any] = {
        "manifest": str(Path(manifest).resolve()),
        "total_manifest": len(items),
        "dry_run": bool(dry_run),
        "ok": 0,
        "dry_run_ready": 0,
        "skipped_resume": 0,
        "skipped_exists": 0,
        "oversize": 0,
        "missing_file": 0,
        "invalid_row": 0,
        "failed": 0,
    }

    candidates: List[Dict[str, Any]] = []
    with SessionLocal() as db:
        for item in items:
            fpath: Optional[Path] = item.get("file_path")
            sub = (item.get("subfolder_ftp") or "").strip()
            fn = (item.get("nama_file_asli") or "").strip()
            if not sub or not fn or fpath is None:
                summary["invalid_row"] += 1
                continue
            if not fpath.is_file():
                summary["missing_file"] += 1
                continue
            src_sha, src_size = _sha256_file(fpath)
            if (sub.lower(), src_sha) in completed:
                summary["skipped_resume"] += 1
                continue

            dup = (
                db.query(LampiranKegiatan.id_lampiran)
                .filter(
                    LampiranKegiatan.deleted_at.is_(None),
                    func.lower(LampiranKegiatan.subfolder_ftp) == sub.lower(),
                    or_(
                        LampiranKegiatan.sha256 == src_sha,
                        func.lower(LampiranKegiatan.nama_file_asli) == fn.lower(),
                    ),
                )
                .first()
            )
            if dup is not None:
                summary["skipped_exists"] += 1
                if not dry_run:
                    _append_jsonl(
                        cp_path,
                        {
                            "subfolder_ftp": sub,
                            "nama_file_asli": fn,
                            "source_sha256": src_sha,
                            "status": "SKIPPED_EXISTS",
                            "id_lampiran": int(dup[0]),
                            "timestamp": _utc_now_iso(),
                        },
                    )
                continue

            item["source_sha"] = src_sha
            item["source_size"] = src_size
            if dry_run:
                if src_size > max_raw_bytes:
                    summary["oversize"] += 1
                else:
                    summary["dry_run_ready"] += 1
            else:
                candidates.append(item)

    if dry_run or not candidates:
        return summary

    actor_user = _resolve_actor_user(actor_nid)

    def _commit_one(item: Dict[str, Any], prep: Dict[str, Any]) -> None:
        fpath: Path = item["file_path"]
        sub: str = item["subfolder_ftp"]
        fn: str = item["nama_file_asli"]
        src_sha: str = item["source_sha"]

        if prep.get("status") != "READY":
            code = str(prep.get("code") or prep.get("status") or "ERROR")
            if code in ("OVERSIZE_RAW", "OVERSIZE_AFTER_COMPRESS"):
                summary["oversize"] += 1
                _append_csv_row(
                    oversize_path,
                    ["subfolder_ftp", "nama_file_asli", "file_path", "code", "source_bytes", "compressed_bytes", "message"],
                    [
                        sub,
                        fn,
                        str(fpath),
                        code,
                        prep.get("source_bytes") or item["source_size"],
                        prep.get("compressed_bytes") or "",
                        prep.get("message") or "",
                    ],
                )
            else:
                summary["failed"] += 1
            _append_jsonl(
                cp_path,
                {
                    "subfolder_ftp": sub,
                    "nama_file_asli": fn,
                    "source_sha256": src_sha,
                    "status": code,
                    "message": prep.get("message") or "",
                    "timestamp": _utc_now_iso(),
                },
            )
            return

        ready_bytes: bytes = prep["bytes"]
        pre_opt = (ready_bytes, prep.get("info") or {}, int(prep.get("source_bytes") or len(ready_bytes)))
        try:
            with SessionLocal() as db:
                res = lampiran_service.upload_lampiran(
                    db,
                    raw_bytes=ready_bytes,
                    filename=fn,
                    subfolder_ftp=sub,
                    kategori_lampiran=item.get("kategori_lampiran"),
                    path_ftp_asli=item.get("path_ftp_asli"),
                    tahun=item.get("tahun"),
                    keterangan=item.get("keterangan"),
                    jumlah_halaman=prep.get("jumlah_halaman"),
                    current_user=actor_user,
                    pre_optimized=pre_opt,
                    source_sha256=src_sha,
                    max_raw_bytes=max_raw_bytes,
                    on_duplicate="skip",
                )
            if res.get("duplicate"):
                summary["skipped_exists"] += 1
                st = "SKIPPED_EXISTS"
            else:
                summary["ok"] += 1
                st = "OK"
            _append_jsonl(
                cp_path,
                {
                    "subfolder_ftp": sub,
                    "nama_file_asli": fn,
                    "source_sha256": src_sha,
                    "status": st,
                    "id_lampiran": (res.get("data") or {}).get("id_lampiran"),
                    "id_dokumen": (res.get("data") or {}).get("id_dokumen"),
                    "timestamp": _utc_now_iso(),
                },
            )
        except Exception as exc:
            summary["failed"] += 1
            _append_jsonl(
                cp_path,
                {
                    "subfolder_ftp": sub,
                    "nama_file_asli": fn,
                    "source_sha256": src_sha,
                    "status": "COMMIT_ERROR",
                    "message": str(exc),
                    "timestamp": _utc_now_iso(),
                },
            )

    if eff_workers == 1:
        for item in candidates:
            prep = _preprocess_pdf_worker(str(item["file_path"]), max_raw_bytes)
            _commit_one(item, prep)
    else:
        batch_window = max(eff_workers * 4, 8)
        with _make_executor(eff_workers, eff_tasks_per_child) as pool:
            for start in range(0, len(candidates), batch_window):
                chunk = candidates[start:start + batch_window]
                future_map = [
                    (item, pool.submit(_preprocess_pdf_worker, str(item["file_path"]), max_raw_bytes))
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
    parser = argparse.ArgumentParser(description="CLI Bulk Ingest Lampiran Kegiatan (subfolder_ftp)")
    parser.add_argument("--manifest", required=True, help="Path manifest .json, .jsonl, atau .xlsx")
    parser.add_argument("--base-dir", default=None, help="Direktori dasar untuk path relatif manifest")
    parser.add_argument("--dry-run", action="store_true", help="Validasi & cek duplikat tanpa menulis DB/storage")
    parser.add_argument("--commit", action="store_true", help="Terapkan ingest ke DB & storage")
    parser.add_argument("--checkpoint-jsonl", default="lampiran_ingest_checkpoint.jsonl")
    parser.add_argument("--oversize-csv", default="lampiran_oversize.csv")
    parser.add_argument("--max-raw-mb", type=int, default=50)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--max-tasks-per-child", type=int, default=50)
    parser.add_argument("--actor-nid", default="ADMIN")
    parser.add_argument("--nice", type=int, default=10)
    args = parser.parse_args()

    if args.nice > 0:
        try:
            os.nice(args.nice)
        except OSError:
            pass

    eff_dry_run = True if args.dry_run else (not args.commit)
    res = run_bulk_ingest_lampiran(
        args.manifest,
        base_dir=args.base_dir,
        dry_run=eff_dry_run,
        checkpoint_jsonl=args.checkpoint_jsonl,
        oversize_csv=args.oversize_csv,
        max_raw_mb=args.max_raw_mb,
        workers=args.workers,
        max_tasks_per_child=args.max_tasks_per_child,
        actor_nid=args.actor_nid,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
