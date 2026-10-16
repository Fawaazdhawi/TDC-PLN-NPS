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


def reset_status() -> Dict[str, Any]:
    flag = os.getenv("ALLOW_DATA_RESET", "").strip()
    allowlist = os.getenv("EMAIL_RECIPIENT_ALLOWLIST", "").strip()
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
