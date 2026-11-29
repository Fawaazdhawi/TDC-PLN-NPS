# ============================================================================
# KATEGORI        : BACKEND CORE - UTILITAS ZONA WAKTU (WIB / UTC)
# FUNGSI          : Penyedia waktu tunggal Asia/Jakarta (WIB) untuk perhitungan
#                   status sertifikat/reminder dan UTC naive untuk kolom database.
# CARI            : [CARI: zona waktu WIB, now_wib, today_wib, now_utc_naive, iso_utc]
# TITIK UBAH UTAMA: WIB, now_wib, today_wib, now_utc_naive, iso_utc
# ============================================================================

"""
Utilitas waktu tunggal untuk seluruh aplikasi.

Server Vercel & Neon berjalan dalam UTC, sedangkan pengguna & aturan bisnis (H-60/H-30/H-7,
cron pagi 09.00–10.00 WIB) memakai Waktu Indonesia Barat. Semua perhitungan "hari ini" WAJIB lewat modul ini
agar status sertifikat dan jadwal pengingat tidak bergeser satu hari antara 00:00–07:00 WIB.
"""

from datetime import date, datetime, timedelta, timezone

try:  # Python 3.9+
    from zoneinfo import ZoneInfo
    WIB = ZoneInfo("Asia/Jakarta")
except Exception:  # pragma: no cover - fallback bila tzdata tidak tersedia
    WIB = timezone(timedelta(hours=7), name="WIB")


def now_wib() -> datetime:
    """Waktu sekarang (aware) dalam zona WIB."""
    return datetime.now(WIB)


def today_wib() -> date:
    """Tanggal hari ini menurut WIB."""
    return now_wib().date()


def now_utc_naive() -> datetime:
    """Waktu UTC tanpa info zona — konsisten dengan kolom TIMESTAMP (tanpa zona) di database."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def iso_utc(dt) -> "str | None":
    """Kolom TIMESTAMP disimpan dalam UTC (tanpa zona). Diserialisasi dengan akhiran 'Z' agar browser
    menampilkannya dalam waktu lokal pengguna (WIB) dengan benar."""
    if dt is None:
        return None
    if getattr(dt, "tzinfo", None) is not None:
        return dt.isoformat()
    return dt.isoformat() + "Z"
