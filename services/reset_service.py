# ============================================================================
# KATEGORI        : BACKEND SERVICE - ZONA UJI RESET & BASELINE RESTORE
# FUNGSI          : Pratinjau penghapusan, pengosongan data operasional saat mode
#                   uji aktif (ALLOW_DATA_RESET / allowlist), & pemulihan snapshot
#                   baseline demo dalam satu transaksi ACID dengan perlindungan akun.
# CARI            : [CARI: reset data uji, pulihkan baseline, ALLOW_DATA_RESET, run_reset, run_restore_baseline]
# TITIK UBAH UTAMA: reset_status, preview, run_reset, run_restore_baseline
# ============================================================================

"""
Reset Data Uji (khusus Admin) — mengosongkan data operasional agar skenario uji bisa diulang dari awal.

Yang DIHAPUS : sertifikasi, riwayat/arsip, pelatihan, berkas PDF (tabel dokumen + tabel PDF lama),
               log email pengingat, snapshot KPI, pegawai yang TIDAK punya akun login,
               dan kode jabatan sementara "BELUM-DITENTUKAN" bila tidak dipakai lagi.
Yang DISIMPAN: akun login (users) beserta data pegawai pemiliknya, master kode jabatan,
               master sertifikasi, jejak audit (ditambah 1 catatan RESET_DATA), catatan percobaan login.

Pengaman berlapis:
1. Hanya Admin, wajib mengetik kalimat konfirmasi DAN memasukkan ulang password sendiri.
2. Hanya aktif saat MODE UJI: variabel EMAIL_RECIPIENT_ALLOWLIST terisi (tanda sistem masih diuji).
   Begitu go-live (allowlist dihapus), tombol otomatis nonaktif.
   Override eksplisit: ALLOW_DATA_RESET=1 (paksa aktif) atau ALLOW_DATA_RESET=0 (paksa nonaktif).
3. Satu transaksi: berhasil semua atau tidak ada yang terhapus.
"""
import os
from typing import Any, Dict

from fastapi import HTTPException
from sqlalchemy import inspect, text

KONFIRMASI = "RESET DATA UJI"
PLACEHOLDER_JABATAN = "BELUM-DITENTUKAN"
_LEGACY_PDF_TABLES = ("dokumen_riwayat", "dokumen_sertifikasi", "dokumen_pelatihan")


# Menentukan aktif/nonaktif fitur zona uji berdasarkan ALLOW_DATA_RESET atau allowlist email
def reset_status() -> Dict[str, Any]:
    from config.settings import settings

    flag = settings.allow_data_reset
    allowlist = settings.email_recipient_allowlist
    if flag == "1":
        return {"aktif": True, "alasan": "Diaktifkan oleh ALLOW_DATA_RESET=1."}
    if flag == "0":
        return {"aktif": False, "alasan": "Dinonaktifkan oleh ALLOW_DATA_RESET=0."}
    if allowlist:
        return {"aktif": True, "alasan": "Mode uji aktif (EMAIL_RECIPIENT_ALLOWLIST terisi)."}
    return {"aktif": False, "alasan": "Mode uji tidak aktif (sistem dianggap sudah go-live). "
                                      "Set ALLOW_DATA_RESET=1 di environment bila benar-benar perlu."}


def _count(db, sql: str) -> int:
    return int(db.execute(text(sql)).scalar() or 0)


def _protected_pegawai_sql() -> str:
    return "SELECT id_pegawai FROM users"


def preview(db) -> Dict[str, Any]:
    """Jumlah baris yang akan dihapus / disimpan (tanpa mengubah apa pun)."""
    existing = set(inspect(db.get_bind()).get_table_names())
    legacy = sum(_count(db, f"SELECT COUNT(*) FROM {t}") for t in _LEGACY_PDF_TABLES if t in existing)
    return {
        **reset_status(),
        "konfirmasi": KONFIRMASI,
        "dihapus": {
            "sertifikasi": _count(db, "SELECT COUNT(*) FROM sertifikasi"),
            "riwayat_arsip": _count(db, "SELECT COUNT(*) FROM riwayat_sertifikasi"),
            "pelatihan": _count(db, "SELECT COUNT(*) FROM pelatihan"),
            "berkas_pdf": _count(db, "SELECT COUNT(*) FROM dokumen") + legacy,
            "log_email": _count(db, "SELECT COUNT(*) FROM log_notifikasi_email"),
            "pegawai_tanpa_akun": _count(db, f"SELECT COUNT(*) FROM pegawai WHERE id_pegawai NOT IN ({_protected_pegawai_sql()})"),
        },
        "disimpan": {
            "akun_login": _count(db, "SELECT COUNT(*) FROM users"),
            "pegawai_pemilik_akun": _count(db, f"SELECT COUNT(*) FROM pegawai WHERE id_pegawai IN ({_protected_pegawai_sql()})"),
            "kode_jabatan": _count(db, "SELECT COUNT(*) FROM kode_jabatan"),
            "master_sertifikasi": _count(db, "SELECT COUNT(*) FROM master_jenis_sertifikasi"),
            "jejak_audit": _count(db, "SELECT COUNT(*) FROM audit_log"),
        },
    }


def run_reset(db) -> Dict[str, Any]:
    """Menghapus data operasional dalam SATU transaksi (pemanggil yang commit/rollback)."""
    if not reset_status()["aktif"]:
        raise HTTPException(status_code=403, detail=reset_status()["alasan"])
    before = preview(db)["dihapus"]
    existing = set(inspect(db.get_bind()).get_table_names())
    steps = [
        "DELETE FROM log_notifikasi_email",
        "DELETE FROM riwayat_sertifikasi",
        "DELETE FROM sertifikasi",
        "DELETE FROM pelatihan",
        *[f"DELETE FROM {t}" for t in _LEGACY_PDF_TABLES if t in existing],
        "DELETE FROM dokumen",
        "DELETE FROM kpi_snapshot",
        f"DELETE FROM pegawai WHERE id_pegawai NOT IN ({_protected_pegawai_sql()})",
    ]
    for sql in steps:
        db.execute(text(sql))
    # Pegawai pemilik akun yang sempat di-soft-delete dipulihkan agar akunnya tetap bisa dipakai
    db.execute(text("UPDATE pegawai SET deleted_at = NULL WHERE deleted_at IS NOT NULL"))
    db.execute(text(
        "DELETE FROM kode_jabatan WHERE kode_jabatan = :k "
        "AND id_jabatan NOT IN (SELECT id_jabatan FROM pegawai)"), {"k": PLACEHOLDER_JABATAN})
    return before


def run_restore_baseline(db) -> Dict[str, Any]:
    """
    Memulihkan dataset standar lengkap (~310 sertifikasi, 382 pegawai, 79 pelatihan)
    dari snapshot bawaan storage/baseline_demo_snapshot.json.gz dalam 1 transaksi ACID.
    Memungkinkan siklus pengujian & demo berulang:
    Reset ke Nol -> Uji Mandiri -> Pulihkan Data Standar.
    """
    if not reset_status()["aktif"]:
        raise HTTPException(status_code=403, detail=reset_status()["alasan"])

    root_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    snapshot_path = os.path.join(root_dir, "data", "baseline_demo_snapshot.json.gz")
    if not os.path.exists(snapshot_path):
        snapshot_path = os.path.join(root_dir, "storage", "baseline_demo_snapshot.json.gz")
    if not os.path.exists(snapshot_path):
        raise HTTPException(status_code=500, detail="Berkas snapshot standar 'baseline_demo_snapshot.json.gz' tidak ditemukan.")

    import gzip
    import json
    import base64
    from datetime import date, datetime
    from sqlalchemy import Table, MetaData, text

    with gzip.open(snapshot_path, "rb") as f:
        snapshot = json.loads(f.read().decode("utf-8"))

    # 1. Bersihkan data operasional lama
    run_reset(db)

    # 2. Sisipkan data snapshot per tabel (urutan FK ketat: pegawai -> dokumen -> sertifikasi -> ...)
    from config.database import reset_sequence
    from models import Pegawai, Sertifikasi, RiwayatSertifikasi, Pelatihan, Dokumen, LogNotifikasiEmail
    tables_order = [
        ("pegawai", Pegawai.__table__),
        ("dokumen", Dokumen.__table__),
        ("sertifikasi", Sertifikasi.__table__),
        ("riwayat_sertifikasi", RiwayatSertifikasi.__table__),
        ("pelatihan", Pelatihan.__table__),
        ("log_notifikasi_email", LogNotifikasiEmail.__table__),
    ]

    existing_rows = db.execute(text("SELECT id_pegawai, nid FROM pegawai")).fetchall()
    existing_by_nid = {r[1]: r[0] for r in existing_rows}
    existing_ids = {int(r[0]) for r in existing_rows}
    id_pegawai_map = {}
    restored_summary = {}

    for tbl_name, tbl in tables_order:
        raw_rows = snapshot.get(tbl_name, [])
        if not raw_rows:
            continue
        col_map = {c.name: str(c.type).lower() for c in tbl.columns}
        next_peg_id = (
            max(existing_ids | {int(x.get("id_pegawai") or 0) for x in raw_rows}, default=0) + 1
            if tbl_name == "pegawai"
            else 0
        )

        parsed_rows = []
        for r in raw_rows:
            assigned_peg_id = None
            if tbl_name == "pegawai":
                nid_val = r.get("nid")
                orig_id = int(r.get("id_pegawai"))
                if nid_val in existing_by_nid:
                    id_pegawai_map[orig_id] = existing_by_nid[nid_val]
                    continue
                if orig_id in existing_ids:
                    assigned_peg_id = next_peg_id
                    next_peg_id += 1
                    existing_ids.add(assigned_peg_id)
                    id_pegawai_map[orig_id] = assigned_peg_id
                else:
                    existing_ids.add(orig_id)
                    id_pegawai_map[orig_id] = orig_id

            row_dict = {}
            for k, v in r.items():
                if k not in col_map:
                    continue
                t = col_map[k]
                if v is not None:
                    if "date" in t and "time" not in t and isinstance(v, str):
                        v = date.fromisoformat(v.split("T")[0])
                    elif ("time" in t or "timestamp" in t) and isinstance(v, str):
                        v = datetime.fromisoformat(v)
                    elif ("binary" in t or "blob" in t or "bytea" in t) and isinstance(v, str):
                        v = base64.b64decode(v)
                row_dict[k] = v

            if tbl_name == "pegawai" and assigned_peg_id is not None:
                row_dict["id_pegawai"] = assigned_peg_id
            elif (
                tbl_name in ("sertifikasi", "riwayat_sertifikasi", "pelatihan", "dokumen", "log_notifikasi_email")
                and row_dict.get("id_pegawai") in id_pegawai_map
            ):
                row_dict["id_pegawai"] = id_pegawai_map[row_dict["id_pegawai"]]

            parsed_rows.append(row_dict)

        if parsed_rows:
            db.execute(tbl.insert(), parsed_rows)

        restored_summary[tbl_name] = len(raw_rows)

    # 3. Sinkronkan sequence ID di PostgreSQL (melalui helper abstraksi dialek)
    seq_map = [
        ("pegawai", "id_pegawai"),
        ("sertifikasi", "id_sertifikasi"),
        ("riwayat_sertifikasi", "id_riwayat"),
        ("pelatihan", "id_pelatihan"),
        ("dokumen", "id_dokumen"),
        ("log_notifikasi_email", "id_notifikasi"),
    ]
    for t, col in seq_map:
        reset_sequence(db, t, col)

    return restored_summary

