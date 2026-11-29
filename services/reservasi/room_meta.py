# ============================================================================
# KATEGORI        : BACKEND SERVICE - METADATA & SERIALISASI RUANGAN TDC
# FUNGSI          : Konstanta kategori/lantai/palet warna standar, normalisasi
#                   kode warna heksadesimal, inferensi metadata default ruangan,
#                   serta serializer objek Room untuk API portal & dashboard.
# CARI            : [CARI: metadata ruangan, warna ruangan, infer_room_defaults, serialize_room, room_meta]
# TITIK UBAH UTAMA: normalize_hex_color, infer_room_defaults, serialize_room
# ============================================================================

"""Helper bersama metadata katalog ruangan TDC (lantai, kategori, gambar, warna, fasilitas)."""

from typing import Dict, Any, Optional
import re

DEFAULT_ROOM_CATEGORIES = [
    "Workshop",
    "Simulator",
    "Kelas & Auditorium",
]

DEFAULT_ROOM_FLOORS = ["1", "2", "3", "4"]

COLOR_PALETTE = [
    "#005A9C", "#072440", "#0369A1", "#0284C7",
    "#1D4ED8", "#0F766E", "#0E7490", "#1E3A8A",
    "#0D7A52", "#2563EB", "#C05621", "#7C3AED",
]

ROOM_COLOR_MAP: Dict[str, str] = {
    "9": "#005A9C",
    "10": "#0D7A52",
    "11": "#C05621",
    "12": "#4C51BF",
    "13": "#B83280",
    "14": "#0E7490",
    "15": "#1D4ED8",
    "16": "#7C3AED",
    "17": "#B91C1C",
    "18": "#475569",
    "19": "#2563EB",
    "20": "#047857",
}

DEFAULT_CLUSTER_IMAGES = {
    "simulator": "/images/carousels/1767680150_06d8e20f04eba2aaaf94.jpg",
    "workshop": "/images/carousels/1767836510_c0e60479ffceec077111.jpg",
    "classroom": "/images/carousels/1767680189_4d60ca375d50aa5701dc.jpg",
    "general": "/images/carousels/1767681229_1f3c6f863e675dc97e64.jpg",
}

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


# Memvalidasi dan menormalkan kode warna heksadesimal ruangan dengan nilai fallback baku
def normalize_hex_color(value: Optional[str], fallback: str = "#005A9C") -> str:
    val = str(value or "").strip()
    if _HEX_COLOR_RE.match(val):
        return val.upper()
    if re.match(r"^[0-9A-Fa-f]{6}$", val):
        return "#" + val.upper()
    return fallback.upper() if _HEX_COLOR_RE.match(fallback) else "#005A9C"


def infer_room_defaults(room_id: Optional[int], room_nama: str, idx: int = 0) -> Dict[str, str]:
    """Menurunkan metadata bawaan untuk ruangan legacy yang belum memiliki kolom kustom."""
    name = (room_nama or "").strip()
    lower = name.lower()

    # Lantai: cek 'lantai X' atau pola angka ruang 1xx/2xx/3xx/4xx
    lantai = "1"
    m_floor = re.search(r"lantai\s*(\d+)", lower)
    if m_floor:
        lantai = m_floor.group(1)
    else:
        m_num = re.search(r"\b([1-9])\d{2}\b", lower)
        if m_num:
            lantai = m_num.group(1)
        elif "simulator pltmg" in lower:
            lantai = "3"
        elif "auditorium" in lower or "lab bahasa" in lower or "simulator pltu" in lower:
            lantai = "2"
        elif "workshop" in lower:
            lantai = "2" if "mekanik" in lower else "1"

    # Kategori & gambar bawaan
    if "simulator" in lower:
        kategori = "Simulator"
        gambar = DEFAULT_CLUSTER_IMAGES["simulator"]
        fasilitas = "Simulator DCS, Display HD, Wi-Fi PLN"
    elif "workshop" in lower or "bengkel" in lower:
        kategori = "Workshop"
        gambar = DEFAULT_CLUSTER_IMAGES["workshop"]
        fasilitas = "Bengkel Praktik K3, Alat Uji, Wi-Fi PLN"
    elif any(k in lower for k in ("auditorium", "ruang", "kelas", "lab")):
        kategori = "Kelas & Auditorium"
        gambar = DEFAULT_CLUSTER_IMAGES["classroom"]
        fasilitas = (
            "Audio Konferensi, Dual Display, Wi-Fi PLN"
            if "auditorium" in lower
            else "AC & Proyektor, Papan Tulis, Wi-Fi PLN"
        )
    else:
        kategori = "Kelas & Auditorium"
        gambar = DEFAULT_CLUSTER_IMAGES["general"]
        fasilitas = "AC & Proyektor, Papan Tulis, Wi-Fi PLN"

    rid_str = str(room_id) if room_id is not None else ""
    fallback_idx = (int(room_id) if str(room_id or "").isdigit() else idx) % len(COLOR_PALETTE)
    warna = ROOM_COLOR_MAP.get(rid_str, COLOR_PALETTE[fallback_idx])
    lokasi = f"Lantai {lantai} · Gedung TDC"

    return {
        "room_lantai": lantai,
        "room_kategori": kategori,
        "room_lokasi": lokasi,
        "room_gambar": gambar,
        "room_warna": warna,
        "room_fasilitas": fasilitas,
    }


def serialize_room(room: Any, idx: int = 0) -> Dict[str, Any]:
    """Serialisasi model Room beserta fallback aman agar data lama tetap konsisten."""
    defaults = infer_room_defaults(getattr(room, "room_id", None), getattr(room, "room_nama", ""), idx=idx)
    lantai = str(getattr(room, "room_lantai", None) or "").strip() or defaults["room_lantai"]
    kategori = str(getattr(room, "room_kategori", None) or "").strip() or defaults["room_kategori"]
    lokasi = str(getattr(room, "room_lokasi", None) or "").strip() or f"Lantai {lantai} · Gedung TDC"
    gambar = str(getattr(room, "room_gambar", None) or "").strip() or defaults["room_gambar"]
    if gambar and not gambar.startswith("http") and not gambar.startswith("/"):
        gambar = f"/{gambar}"
    warna = normalize_hex_color(getattr(room, "room_warna", None), fallback=defaults["room_warna"])
    fasilitas = str(getattr(room, "room_fasilitas", None) or "").strip() or defaults["room_fasilitas"]
    created_at = getattr(room, "created_at", None)
    updated_at = getattr(room, "updated_at", None)
    return {
        "room_id": room.room_id,
        "room_nama": room.room_nama,
        "room_kapasitas": room.room_kapasitas or "20",
        "room_lantai": lantai,
        "room_kategori": kategori,
        "room_lokasi": lokasi,
        "room_gambar": gambar,
        "room_warna": warna,
        "room_fasilitas": fasilitas,
        "created_at": created_at.strftime("%Y-%m-%d %H:%M:%S") if created_at else None,
        "updated_at": updated_at.strftime("%Y-%m-%d %H:%M:%S") if updated_at else None,
    }
