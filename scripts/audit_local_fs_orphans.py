# ============================================================================
# KATEGORI        : CLI MAINTENANCE - AUDIT & GC FILE ORPHAN LOCAL_FS
# FUNGSI          : Mendeteksi (dan opsional menghapus dengan --delete) berkas
#                   fisik di STORAGE_NAS_DIR yang tidak lagi direferensikan oleh
#                   Dokumen, PresensiMedia, SlideshowMedia, atau Template.
# CARI            : [CARI: orphan local_fs, audit storage, cleanup disk dokumen]
# TITIK UBAH UTAMA: collect_referenced_storage_keys, audit_local_fs_orphans, main
# ============================================================================

"""
Utilitas Read-Only (default) untuk mengaudit file yatim pada `STORAGE_BACKEND=local_fs`.

Keamanan:
- Default hanya membaca dan melaporkan (`--delete` harus diteruskan eksplisit).
- Tetap mempertahankan file milik baris soft-deleted (`deleted_at IS NOT NULL`) demi kepatuhan.
- Mengabaikan berkas lebih baru dari `--min-age-hours` (default 24 jam) agar aman terhadap
  transaksi unggahan yang sedang berjalan.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Set

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def collect_referenced_storage_keys() -> Set[str]:
    """Kumpulkan seluruh `storage_key` aktif maupun soft-deleted dari database."""
    from config.database import SessionLocal
    from models import Dokumen
    from models.sertifikat_eksternal import TemplateSertifikatEksternal
    from models.tdc_reservasi import PresensiMedia, SlideshowMedia
    from services.reservasi.media_helper import _decode_storage_pointer

    keys: Set[str] = set()
    db = SessionLocal()
    try:
        for (skey,) in db.query(Dokumen.storage_key).filter(Dokumen.storage_key.isnot(None)).all():
            if skey:
                keys.add(os.path.normpath(str(skey)))
        for (skey,) in db.query(PresensiMedia.storage_key).filter(PresensiMedia.storage_key.isnot(None)).all():
            if skey:
                keys.add(os.path.normpath(str(skey)))
        for (skey,) in (
            db.query(TemplateSertifikatEksternal.storage_key)
            .filter(TemplateSertifikatEksternal.storage_key.isnot(None))
            .all()
        ):
            if skey:
                keys.add(os.path.normpath(str(skey)))
        for (raw_isi,) in db.query(SlideshowMedia.isi).all():
            ptr = _decode_storage_pointer(bytes(raw_isi) if raw_isi else None)
            if ptr and ptr[1]:
                keys.add(os.path.normpath(ptr[1]))
    finally:
        db.close()
    return keys


def audit_local_fs_orphans(
    storage_dir: Optional[str] = None,
    *,
    delete: bool = False,
    min_age_hours: float = 24.0,
) -> Dict[str, Any]:
    """Audit berkas yatim di `storage_dir` dan hapus hanya bila `delete=True` serta melewati grace period."""
    from config.settings import settings

    target_dir = storage_dir or settings.storage_nas_dir
    if not target_dir:
        raise ValueError("STORAGE_NAS_DIR / --storage-dir belum dikonfigurasi.")
    base_dir = os.path.realpath(target_dir)
    if not os.path.isdir(base_dir):
        raise FileNotFoundError(f"Direktori storage tidak ditemukan: {base_dir}")

    referenced = collect_referenced_storage_keys()
    cutoff_ts = time.time() - max(0.0, float(min_age_hours)) * 3600.0

    total_files = 0
    orphans: List[Dict[str, Any]] = []
    skipped_recent_orphans = 0
    reclaimable_bytes = 0
    deleted_count = 0
    deleted_bytes = 0

    for root, _, files in os.walk(base_dir):
        for fname in files:
            full = os.path.realpath(os.path.join(root, fname))
            if not full.startswith(base_dir + os.sep):
                continue
            rel = os.path.normpath(os.path.relpath(full, base_dir))
            total_files += 1
            if rel in referenced:
                continue
            st = os.stat(full)
            if st.st_mtime > cutoff_ts:
                skipped_recent_orphans += 1
                continue
            reclaimable_bytes += st.st_size
            orphans.append({"path": rel, "bytes": st.st_size})
            if delete:
                os.remove(full)
                deleted_count += 1
                deleted_bytes += st.st_size

    return {
        "storage_dir": base_dir,
        "delete_mode": bool(delete),
        "min_age_hours": float(min_age_hours),
        "referenced_keys_count": len(referenced),
        "total_disk_files": total_files,
        "orphan_count": len(orphans),
        "skipped_recent_orphans": skipped_recent_orphans,
        "reclaimable_bytes": reclaimable_bytes,
        "deleted_count": deleted_count,
        "deleted_bytes": deleted_bytes,
        "orphans_sample": orphans[:50],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit / GC berkas yatim pada STORAGE_BACKEND=local_fs")
    parser.add_argument("--storage-dir", default=None, help="Override STORAGE_NAS_DIR")
    parser.add_argument("--delete", action="store_true", help="Hapus berkas yatim di atas --min-age-hours")
    parser.add_argument("--min-age-hours", type=float, default=24.0)
    args = parser.parse_args()

    res = audit_local_fs_orphans(
        args.storage_dir,
        delete=args.delete,
        min_age_hours=args.min_age_hours,
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
