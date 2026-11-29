# ============================================================================
# KATEGORI        : SCRIPTS - CLI DISASTER RECOVERY (RESTORE DATABASE)
# FUNGSI          : Antarmuka CLI untuk dry-run preview dan eksekusi pemulihan
#                   snapshot Monitoring (.json.gz) maupun Reservasi (.json).
# CARI            : [CARI: restore database CLI, disaster recovery, dry-run restore, snapshot monitoring, snapshot reservasi]
# TITIK UBAH UTAMA: main
# ============================================================================

"""
CLI Disaster Recovery — Controlled Database Restore (Wave 10 Fase 6).

Digunakan oleh administrator infrastruktur untuk memulihkan snapshot:
- Snapshot Monitoring (`.json.gz`, schema `public`)
- Snapshot Reservasi (`.json`, schema `reservasi`)
Termasuk untuk skenario DB kosong total atau berkas arsip > 4 MB.

Contoh:
  .venv/bin/python scripts/restore_snapshot.py --scope monitoring --file backups/monitoring_backup_meta_xxx.json.gz --dry-run
  .venv/bin/python scripts/restore_snapshot.py --scope reservasi --file snapshot_reservasi.json
"""

from __future__ import annotations

import argparse
import os
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from config.database import SessionLocal, run_migrations
from config.settings import is_strict_env
from services.restore_service import (
    MAX_CLI_GZIP_DECOMPRESSED_BYTES,
    RESTORE_CONFIRMATION_PHRASE,
    execute_restore,
    preview_restore,
)


# Entrypoint CLI: validasi argumen, dry-run diff tabel, konfirmasi frasa strict, dan eksekusi atomik
def main() -> int:
    parser = argparse.ArgumentParser(
        description="CLI Pemulihan Snapshot Database TDC PLN NPS (Monitoring & Reservasi)."
    )
    parser.add_argument(
        "--scope",
        required=True,
        choices=["monitoring", "reservasi"],
        help="Target schema snapshot: 'monitoring' (.json.gz) atau 'reservasi' (.json).",
    )
    parser.add_argument(
        "--file",
        required=True,
        help="Path menuju file snapshot (.json.gz untuk monitoring / .json untuk reservasi).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Hanya validasi & tampilkan pratinjau perubahan tanpa menulis ke database.",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Lewati prompt konfirmasi interaktif pada lingkungan non-strict (dev/test).",
    )
    parser.add_argument(
        "--migrate",
        action="store_true",
        help="Jalankan `alembic upgrade head` terlebih dahulu (khusus DB baru/kosong).",
    )
    args = parser.parse_args()

    file_path = os.path.abspath(args.file)
    if not os.path.isfile(file_path):
        print(f"[ERROR] Berkas tidak ditemukan: {file_path}", file=sys.stderr)
        return 2

    with open(file_path, "rb") as fh:
        raw_bytes = fh.read()

    # Pastikan --dry-run 100% read-only; hanya migrasi jika diminta eksplisit atau non-dry-run di dev/test
    if args.migrate or (not args.dry_run and not is_strict_env()):
        run_migrations()

    cli_actor = {
        "id_user": 0,
        "username_nid": "CLI_ADMIN",
        "nama_lengkap": "Administrator CLI Disaster Recovery",
        "role": "admin",
    }

    with SessionLocal() as db:
        preview = preview_restore(
            db,
            args.scope,
            raw_bytes,
            current_user=cli_actor,
            max_decompressed_bytes=MAX_CLI_GZIP_DECOMPRESSED_BYTES,
        )

        print("=" * 72)
        print(f"DRY-RUN PREVIEW RESTORE ({args.scope.upper()})")
        print(f"File   : {file_path}")
        print(f"SHA256 : {preview['sha256']}")
        print("-" * 72)
        for t in preview["tables"]:
            tag = " [PROTECTED]" if t.get("protected") else ""
            print(
                f"  - {t['table']:32s} | file={t['rows_in_file']:5d} | db={t['rows_in_db']:5d} "
                f"| +ins={t['to_insert']:5d} | upd={t['to_update']:5d} | skip={t['skipped_protected']:4d}{tag}"
            )
        if preview.get("warnings"):
            print("-" * 72)
            for w in preview["warnings"]:
                print(f"  [WARN] {w}")
        print("=" * 72)

        if args.dry_run:
            print("[DRY-RUN] Tidak ada data yang diubah.")
            return 0

        if is_strict_env():
            typed = input(
                f'LINGKUNGAN STRICT TERDETEKSI. Ketik "{RESTORE_CONFIRMATION_PHRASE}" untuk eksekusi: '
            ).strip()
            if typed != RESTORE_CONFIRMATION_PHRASE:
                print("[ABORTED] Frasa konfirmasi tidak cocok.", file=sys.stderr)
                return 1
        elif not args.yes:
            typed = input(
                f'Ketik "{RESTORE_CONFIRMATION_PHRASE}" untuk menjalankan pemulihan: '
            ).strip()
            if typed != RESTORE_CONFIRMATION_PHRASE:
                print("[ABORTED] Frasa konfirmasi tidak cocok.", file=sys.stderr)
                return 1

        res = execute_restore(
            db,
            args.scope,
            raw_bytes,
            current_user=cli_actor,
            skip_web_guards=True,
            max_decompressed_bytes=MAX_CLI_GZIP_DECOMPRESSED_BYTES,
        )
        print(
            f"[DONE] Restore {args.scope} selesai: "
            f"+{res['totals']['inserted']} baru, "
            f"{res['totals']['updated']} diperbarui, "
            f"{res['totals']['skipped']} dilewati/dilindungi. "
            f"Safety backup: {res.get('safety_snapshot') or '-'}"
        )
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
