# ============================================================================
# KATEGORI        : BACKEND SERVICE - KATALOG PELATIHAN TDC & KNOWLEDGE WEBSITE
# FUNGSI          : Seed idempoten 41 program katalog pelatihan TDC (7 kategori)
#                   beserta Ketentuan Pelaksanaan & catatan custom training di
#                   tabel reservasi.tdc_training_catalog; API publik katalog;
#                   pencarian AI untuk TDC Copilot; dan snapshot pengetahuan
#                   publik website (CMS Beranda/Facility Booking, halaman aktif,
#                   ruangan, & kontak allowlist tanpa rahasia).
# CARI            : [CARI: katalog pelatihan TDC, training catalog, ensure_training_catalog_seeded, search_training_catalog_for_ai, get_website_knowledge_for_ai]
# TITIK UBAH UTAMA: DEFAULT_TRAINING_CATALOG_ITEMS, ensure_training_catalog_seeded, get_training_catalog_public, search_training_catalog_for_ai, get_website_knowledge_for_ai
# ============================================================================

"""Layanan katalog pelatihan resmi TDC & basis pengetahuan website publik untuk TDC Copilot."""

from __future__ import annotations

import copy
import html
import json
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models.tdc_reservasi import Page, Room, Setting, TdcTrainingCatalog
from services.ttl_cache import cached_call, invalidate_cache

TRAINING_CATALOG_SEED_FLAG = "tdc_training_catalog_seeded_v1"
TRAINING_CATALOG_META_KEY = "tdc_training_catalog_meta_json"
TRAINING_CATALOG_CACHE_PREFIX = "training_catalog:"

DEFAULT_CATALOG_DOC_TITLE = "Katalog Resmi Program Pelatihan TDC PT PLN Nusantara Power Services"
DEFAULT_CATALOG_DOC_PDF_URL = "/assets/docs/Katalog_Pelatihan_TDC_PLN_NPS.pdf"
DEFAULT_CATALOG_DOC_DOCX_URL = "/assets/docs/Katalog_Pelatihan_TDC_PLN_NPS.docx"

# Allowlist ketat kunci setting publik (identik dengan setting_controller._PUBLIC_SETTING_ALLOWLIST)
_PUBLIC_SETTING_KEYS = frozenset({
    "app_name",
    "company_name",
    "company_address",
    "company_telp",
    "company_email",
    "company_website",
    "company_whatsapp",
    "portal_tagline",
    "portal_footer",
    "operational_hours",
    "contact_pic_name",
    "contact_pic_role",
    "contact_whatsapp_number",
    "contact_whatsapp_display",
    "contact_email_primary",
    "contact_email_marketing",
    "contact_email_general",
    "contact_fax",
    "contact_jakarta_address",
})

_HTML_TAG_RE = re.compile(r"<[^>]+>")

_CONTROL_NOTE = (
    "Pada katalog, enam jenis pelatihan Control ditampilkan dengan durasi 3D dan satu rangkaian "
    "materi umum di bagian tengah. Karena katalog tidak memisahkan materi secara spesifik untuk "
    "setiap platform, daftar materi di atas merupakan materi umum yang ditampilkan untuk kategori "
    "Control, bukan klaim bahwa seluruh topik identik pada setiap perangkat."
)
_MAINTENANCE_NOTE = (
    "Nama program dan durasi mengikuti susunan kartu produk pada halaman 8. "
    "Materi diringkas dari butir yang tercantum pada kartu masing-masing program."
)

DEFAULT_TRAINING_CATALOG_CATEGORIES: List[Dict[str, str]] = [
    {
        "name": "Simulator",
        "fokus": "Pelatihan operator berbasis simulator dan experiential learning.",
        "durasi_ringkas": "3–7 hari",
        "deskripsi": (
            "Simulator Training merupakan pelatihan berbasis pengalaman nyata (experiential learning) "
            "yang ditujukan untuk meningkatkan kompetensi operator pembangkit listrik. Pembelajaran "
            "memungkinkan peserta memahami sistem, prosedur operasi, pemantauan parameter, serta "
            "penanganan kondisi gangguan melalui lingkungan simulator."
        ),
        "catatan": "",
    },
    {
        "name": "Workshop",
        "fokus": "Penguatan keterampilan teknis melalui praktik langsung.",
        "durasi_ringkas": "3–4 hari",
        "deskripsi": (
            "Kategori Workshop mendukung penguatan kompetensi teknis melalui praktik langsung, "
            "penggunaan peralatan yang representatif, dan pendekatan pembelajaran aplikatif."
        ),
        "catatan": "",
    },
    {
        "name": "Control",
        "fokus": "Pelatihan sistem kontrol, PLC, SCADA/DCS, dan kontrol turbin.",
        "durasi_ringkas": "3 hari",
        "deskripsi": (
            "Control Training menghadirkan pembelajaran berbasis praktik pada sistem kontrol dan PLC. "
            "Program ditujukan untuk meningkatkan kemampuan peserta dalam membaca dan merancang logic "
            "control, memahami interlock, serta melakukan troubleshooting sistem kontrol pembangkit."
        ),
        "catatan": _CONTROL_NOTE,
    },
    {
        "name": "Maintenance",
        "fokus": "Pelatihan pemeliharaan peralatan, keandalan, dan keselamatan aset.",
        "durasi_ringkas": "2–4 hari",
        "deskripsi": (
            "Maintenance Training berfokus pada penguatan kompetensi pemeliharaan peralatan pembangkit "
            "dengan pendekatan praktik dan keandalan aset. Program mencakup sistem elektrikal, mekanikal, "
            "instrumentasi, proteksi, serta pengelolaan pemeliharaan."
        ),
        "catatan": _MAINTENANCE_NOTE,
    },
    {
        "name": "Operation",
        "fokus": "Pelatihan efisiensi, performa turbin, dan operasi peralatan listrik.",
        "durasi_ringkas": "2–4 hari",
        "deskripsi": (
            "Operation Training membekali peserta dengan pemahaman operasi pembangkit yang berorientasi "
            "pada efisiensi, pengendalian performa unit, dan pengurangan losses operasional."
        ),
        "catatan": "",
    },
    {
        "name": "Operation & Maintenance",
        "fokus": "Pengenalan operasi dan pemeliharaan berbagai jenis pembangkit.",
        "durasi_ringkas": "3 hari",
        "deskripsi": (
            "Kategori Operation & Maintenance memberikan pemahaman dasar mengenai operasi dan "
            "pemeliharaan pembangkit listrik agar peserta mampu mendukung kegiatan operasi yang aman, "
            "andal, dan efisien sesuai standar yang berlaku."
        ),
        "catatan": "",
    },
    {
        "name": "Training Lainnya",
        "fokus": "Tata kelola aset, manajemen keandalan/outage/SCM, serta Fire & High Angle Rescue.",
        "durasi_ringkas": "5 hari",
        "deskripsi": (
            "Program pelatihan tambahan di luar enam kategori inti katalog mencakup manajemen aset, "
            "efisiensi, perencanaan kerja, outage, keandalan, rantai pasok, serta keselamatan penyelamatan."
        ),
        "catatan": "",
    },
]

_CAT_META_BY_NAME: Dict[str, Dict[str, str]] = {c["name"]: c for c in DEFAULT_TRAINING_CATALOG_CATEGORIES}

DEFAULT_TRAINING_TERMS_AND_CONDITIONS: List[str] = [
    (
        "Biaya training per peserta sudah termasuk snack pagi dan sore, makan siang selama pelatihan, "
        "materi pelatihan (hardcopy dan/atau softcopy), serta sertifikat keikutsertaan dari "
        "PT PLN Nusantara Power Services."
    ),
    "Pajak atas biaya training menjadi tanggung jawab peserta/customer sesuai ketentuan perpajakan yang berlaku.",
    (
        "Biaya training belum termasuk akomodasi dan transport peserta; akomodasi dan transport instruktur "
        "apabila pelatihan dilakukan di luar lokasi TDC; serta sertifikasi eksternal/OEM apabila diperlukan."
    ),
    "Pelaksanaan training dilakukan apabila jumlah minimal peserta terpenuhi sesuai ketentuan masing-masing program.",
    "Jadwal dan kurikulum dapat disesuaikan (customized) dengan kebutuhan peserta tanpa mengurangi capaian kompetensi utama.",
    "TDC dapat menyesuaikan metode dan media pembelajaran sepanjang tidak mengurangi kualitas dan tujuan pelatihan.",
    "Pelatihan dapat dilaksanakan dalam bentuk In-Class Training, In-House Training, atau Blended Learning sesuai kesepakatan.",
]

DEFAULT_CUSTOM_TRAINING_NOTE = (
    "TDC juga dapat menyediakan training sesuai dengan request customer (custom)."
)

# 41 program lengkap verbatim dari dokumen resmi Katalog Pelatihan TDC (.docx)
_RAW_CATALOG_ITEMS: List[Tuple[str, str, str, int, str, str]] = [
    # 2.1 Simulator Training (5)
    (
        "Simulator",
        "Simulator PLTMG – Beginner",
        "3 Days",
        3,
        "Filosofi PLTMG dan prinsip dasar; pengenalan PLTMG; pengenalan turbo charger; sistem udara bakar dan exhaust gas; sistem pendingin; sistem bahan bakar; sistem pelumas; pengoperasian gas engine; praktik start-up dan shut-down.",
        "",
    ),
    (
        "Simulator",
        "Simulator PLTMG – Intermediate",
        "5 Days",
        5,
        "Materi level Beginner; analisis trending; parameter kritis mesin gas; analisis engine performance; hubungan beban dengan parameter mesin; praktik analisis tren.",
        "",
    ),
    (
        "Simulator",
        "Simulator PLTMG – Advanced",
        "7 Days",
        7,
        "Materi level Intermediate; pengoperasian engine pada kondisi gangguan; penanganan alarm (High Exhaust Temp, Low Oil Pressure, Loss of Air, Overspeed); penanganan trip engine dan restart procedure; emergency shut-down; praktik malfunction.",
        "",
    ),
    (
        "Simulator",
        "Simulator PLTU Circulating Fluidized Bed (CFB)",
        "5 Days",
        5,
        "Filosofi boiler CFB; siklus air boiler CFB; siklus udara bakar CFB; malfunction dan troubleshooting; performance monitoring.",
        "",
    ),
    (
        "Simulator",
        "Simulator PLTU Ultra Super Critical (USC)",
        "5 Days",
        5,
        "Basic of Ultra Super Critical Plant; special system for USC Plant; operation mode and range; start-up procedure; special operating condition; troubleshooting dan performance monitoring.",
        "",
    ),
    # 2.2 Workshop (3)
    (
        "Workshop",
        "Mechanical Workshop",
        "3 Days",
        3,
        "Vibrasi; pompa; shaft alignment.",
        "",
    ),
    (
        "Workshop",
        "Electrical Workshop",
        "3 Days",
        3,
        "Distribution Board MCC; proteksi motor; proteksi generator; proteksi transformers.",
        "",
    ),
    (
        "Workshop",
        "Instrumentation Workshop",
        "4 Days",
        4,
        "Instrumentation; sensor & transmitter; signal; control & interlock; calibration; Programmable Logic Controller (PLC).",
        "",
    ),
    # 2.3 Control Training (6)
    (
        "Control",
        "Programmable Logic Controller (PLC)",
        "3 Days",
        3,
        "Overview; maintenance; troubleshooting; preventive monitoring; data trending; real case failures.",
        _CONTROL_NOTE,
    ),
    (
        "Control",
        "SCADA / DCS Yokogawa",
        "3 Days",
        3,
        "overview; maintenance; troubleshooting; preventive monitoring; data trending; real case failures.",
        _CONTROL_NOTE,
    ),
    (
        "Control",
        "Woodward 505 (Kontrol Turbin)",
        "3 Days",
        3,
        "overview; maintenance; troubleshooting; preventive monitoring; data trending; real case failures.",
        _CONTROL_NOTE,
    ),
    (
        "Control",
        "PLC Modicon M221 Schneider",
        "3 Days",
        3,
        "overview; maintenance; troubleshooting; preventive monitoring; data trending; real case failures.",
        _CONTROL_NOTE,
    ),
    (
        "Control",
        "PLC S7-400",
        "3 Days",
        3,
        "overview; maintenance; troubleshooting; preventive monitoring; data trending; real case failures.",
        _CONTROL_NOTE,
    ),
    (
        "Control",
        "PLC S7-200",
        "3 Days",
        3,
        "overview; maintenance; troubleshooting; preventive monitoring; data trending; real case failures.",
        _CONTROL_NOTE,
    ),
    # 2.4 Maintenance Training (12)
    (
        "Maintenance",
        "Automatic Voltage Regulator (AVR)",
        "2 Days",
        2,
        "Prinsip kerja; maintenance; improvement; smart grid.",
        _MAINTENANCE_NOTE,
    ),
    (
        "Maintenance",
        "Balancing Rotating Machinery",
        "2 Days",
        2,
        "Prinsip kerja; inspeksi; keamanan operasional; pengelolaan safety valve.",
        _MAINTENANCE_NOTE,
    ),
    (
        "Maintenance",
        "Safety Valve",
        "2 Days",
        2,
        "Basic balancing; diagnostic; problem solving; teknologi balancing.",
        _MAINTENANCE_NOTE,
    ),
    (
        "Maintenance",
        "Vibration Analysis",
        "2 Days",
        2,
        "Monitoring and early warning; diagnosis dan solusi; prediction technology.",
        _MAINTENANCE_NOTE,
    ),
    (
        "Maintenance",
        "Maintenance Management",
        "2 Days",
        2,
        "Overview; preventive and predictive; inspeksi; reliability centered maintenance.",
        _MAINTENANCE_NOTE,
    ),
    (
        "Maintenance",
        "Sistem Proteksi Pembangkit",
        "2 Days",
        2,
        "Overview; keandalan dan keamanan; integrasi dengan teknologi digital dan IoT.",
        _MAINTENANCE_NOTE,
    ),
    (
        "Maintenance",
        "Vibration and Balancing",
        "3 Days",
        3,
        "Unbalance; misalignment; looseness; rolling element bearing; motor & gear box; eccentricity hydraulic dan aerodynamic; balancing.",
        _MAINTENANCE_NOTE,
    ),
    (
        "Maintenance",
        "First Line Maintenance (FLM)",
        "2 Days",
        2,
        "Overview; first line maintenance; FLM boiler; FLM turbin dan generator; FLM common auxiliary.",
        _MAINTENANCE_NOTE,
    ),
    (
        "Maintenance",
        "Direct Current (DC) System Maintenance",
        "3 Days",
        3,
        "DC diagram dan instalasi; charger; battery & UPS; metode dan instalasi direct current; troubleshooting dan analisis.",
        _MAINTENANCE_NOTE,
    ),
    (
        "Maintenance",
        "Boiler Maintenance",
        "2 Days",
        2,
        "Boiler component; boiler maintenance; criteria for boiler component; damage evaluation.",
        _MAINTENANCE_NOTE,
    ),
    (
        "Maintenance",
        "Mechanical Maintenance",
        "4 Days",
        4,
        "Maintenance management; sistem pelumas; pemeliharaan katup, pompa, kompresor; pemeliharaan fan; heat exchanger; cooling tower; vibrasi, alignment, balancing.",
        _MAINTENANCE_NOTE,
    ),
    (
        "Maintenance",
        "Switchgear Maintenance",
        "2 Days",
        2,
        "Switchgear dan komponennya; sistem pemutus daya (PMT); pemeliharaan switchgear.",
        _MAINTENANCE_NOTE,
    ),
    # 2.5 Operation Training (4)
    (
        "Operation",
        "Efisiensi Pembangkit",
        "2 Days",
        2,
        "Efficiency management overview; data collecting; pengolahan data; analisa data dan reporting; efficiency improvement; efficiency control.",
        "",
    ),
    (
        "Operation",
        "Efisiensi Pembangkit dan Benchmark",
        "4 Days",
        4,
        "Efficiency management overview; data collecting; pengolahan data; analisa data dan reporting; efficiency improvement; efficiency control; benchmarking.",
        "",
    ),
    (
        "Operation",
        "Turbine Performance",
        "2 Days",
        2,
        "Bahan bakar; efisiensi; unjuk kerja turbin uap; unjuk kerja turbin gas.",
        "",
    ),
    (
        "Operation",
        "Pengoperasian Electrical Equipment",
        "2 Days",
        2,
        "Sistem kelistrikan pembangkit; elektro mekanik; proteksi dan meter indikator; teori listrik.",
        "",
    ),
    # 2.6 Operation & Maintenance (O&M) Training (4)
    (
        "Operation & Maintenance",
        "Solar Energy",
        "3 Days",
        3,
        "Overview energi surya; energy measurement; solar cell technology; sistem PLTS; studi kasus dan perhitungan; proses instalasi PLTS; operasi dan pemeliharaan PLTS.",
        "",
    ),
    (
        "Operation & Maintenance",
        "Wind Power",
        "3 Days",
        3,
        "Konsep dasar PLTB; proses konversi; desain dan perencanaan; pengoperasian dan pemeliharaan PLTB; perhitungan dasar pemanfaatan energi angin.",
        "",
    ),
    (
        "Operation & Maintenance",
        "Hydro Power",
        "3 Days",
        3,
        "Overview PLTA; jenis dan karakteristik turbin air; karakteristik waduk dan peralatannya; pintu air/water gate; prinsip kerja; pengoperasian dan pemeliharaan.",
        "",
    ),
    (
        "Operation & Maintenance",
        "Gas Engine Power",
        "3 Days",
        3,
        "Overview PLTMG; overview turbo charger; sistem udara bakar dan exhaust gas; sistem pendingin; sistem bahan bakar; sistem pelumas; pengoperasian dan pemeliharaan.",
        "",
    ),
    # 2.6 (sekunder) Training Lainnya (7)
    (
        "Training Lainnya",
        "Overview Asset Management (Tata Kelola Pembangkitan)",
        "5 Hari",
        5,
        "Tata kelola pembangkitan dan pengenalan manajemen aset.",
        "",
    ),
    (
        "Training Lainnya",
        "Operation and Efficiency Management",
        "5 Hari",
        5,
        "Manajemen operasi dan efisiensi pembangkit.",
        "",
    ),
    (
        "Training Lainnya",
        "Work Planning Control Management",
        "5 Hari",
        5,
        "Perencanaan dan pengendalian pekerjaan (Work Planning & Control Management).",
        "",
    ),
    (
        "Training Lainnya",
        "Outage Management",
        "5 Hari",
        5,
        "Manajemen pemeliharaan terhenti / outage pembangkit.",
        "",
    ),
    (
        "Training Lainnya",
        "Realiability Management",
        "5 Hari",
        5,
        "Manajemen keandalan (Reliability Management).",
        "Alias penulisan umum: Reliability Management (tercantum 'Realiability Management' pada dokumen katalog).",
    ),
    (
        "Training Lainnya",
        "Supply Chain Management",
        "5 Hari",
        5,
        "Manajemen rantai pasok (Supply Chain Management / SCM).",
        "",
    ),
    (
        "Training Lainnya",
        "Fire Rescue and High Angle Rescue",
        "5 Hari",
        5,
        "Fire Fighting Basic; Emergency Respone; Rope Access and Knotting; Vertical Rescue; Victim Evacuation; High Angle Rescue Operation.",
        "",
    ),
]

DEFAULT_TRAINING_CATALOG_ITEMS: List[Dict[str, Any]] = [
    {
        "kategori": kat,
        "kategori_fokus": _CAT_META_BY_NAME[kat]["fokus"],
        "kategori_durasi_ringkas": _CAT_META_BY_NAME[kat]["durasi_ringkas"],
        "kategori_deskripsi": _CAT_META_BY_NAME[kat]["deskripsi"],
        "nama_pelatihan": nama,
        "durasi": durasi,
        "durasi_hari": durasi_hari,
        "materi": materi,
        "catatan": catatan,
        "urutan": idx + 1,
        "is_active": 1,
    }
    for idx, (kat, nama, durasi, durasi_hari, materi, catatan) in enumerate(_RAW_CATALOG_ITEMS)
]

_DEFAULT_META_PAYLOAD: Dict[str, Any] = {
    "title": DEFAULT_CATALOG_DOC_TITLE,
    "terms_and_conditions": list(DEFAULT_TRAINING_TERMS_AND_CONDITIONS),
    "custom_training_note": DEFAULT_CUSTOM_TRAINING_NOTE,
    "document": {
        "title": DEFAULT_CATALOG_DOC_TITLE,
        "pdf_url": DEFAULT_CATALOG_DOC_PDF_URL,
        "docx_url": DEFAULT_CATALOG_DOC_DOCX_URL,
    },
}

_SYNONYM_GROUPS: Tuple[Tuple[str, ...], ...] = (
    ("reliability", "realiability", "keandalan"),
    ("plts", "solar", "surya"),
    ("pltb", "wind", "angin"),
    ("plta", "hydro", "air"),
    ("pltmg", "gas engine", "mesin gas"),
    ("pltu", "cfb", "usc", "ultra super critical", "circulating fluidized bed"),
    ("k3", "fire rescue", "high angle rescue"),
    ("o&m", "om", "operation & maintenance", "operasi dan pemeliharaan"),
    ("scm", "supply chain", "rantai pasok"),
    ("response", "respone"),
    ("custom", "request", "kustom", "customized", "sesuai kebutuhan"),
)

_TERMS_QUERY_KEYWORDS = (
    "biaya", "harga", "tarif", "snack", "makan", "sertifikat", "pajak",
    "akomodasi", "transport", "instruktur", "minimal peserta", "in-class",
    "in-house", "in house", "in class", "blended", "terms", "ketentuan",
    "syarat", "custom", "kustom", "request", "customized", "metode",
)


def _strip_html_plain(raw_html: Optional[str]) -> str:
    txt = str(raw_html or "")
    if not txt.strip():
        return ""
    plain = html.unescape(_HTML_TAG_RE.sub(" ", txt))
    return re.sub(r"\s+", " ", plain).strip()


def _catalog_table_exists(db: Session) -> bool:
    try:
        bind = db.get_bind()
        if bind is None:
            return False
        schema = "reservasi" if bind.dialect.name == "postgresql" else None
        insp = inspect(bind)
        return "tdc_training_catalog" in set(insp.get_table_names(schema=schema))
    except Exception:
        return False


def _upsert_setting(db: Session, var_name: str, value: str, desc: str) -> None:
    row = db.query(Setting).filter(Setting.setting_variable == var_name).first()
    if row:
        row.setting_group = "cms"
        row.setting_value = value
        row.setting_description = desc
    else:
        db.add(
            Setting(
                setting_group="cms",
                setting_variable=var_name,
                setting_value=value,
                setting_description=desc,
            )
        )


def ensure_training_catalog_seeded(db: Session, *, force: bool = False) -> int:
    """Isi 41 program katalog pelatihan TDC & metadata Terms secara idempoten."""
    if not _catalog_table_exists(db):
        return 0

    try:
        existing_count = db.query(TdcTrainingCatalog.catalog_id).count()
    except Exception:
        return 0

    if not force and existing_count > 0:
        flag_row = db.query(Setting).filter(Setting.setting_variable == TRAINING_CATALOG_SEED_FLAG).first()
        meta_row = db.query(Setting).filter(Setting.setting_variable == TRAINING_CATALOG_META_KEY).first()
        if flag_row and (flag_row.setting_value or "").strip() == "1" and meta_row and meta_row.setting_value:
            return 0

    existing_keys: Set[Tuple[str, str]] = {
        (str(r.kategori or "").strip().lower(), str(r.nama_pelatihan or "").strip().lower())
        for r in db.query(TdcTrainingCatalog.kategori, TdcTrainingCatalog.nama_pelatihan).all()
    }
    inserted = 0
    for item in DEFAULT_TRAINING_CATALOG_ITEMS:
        key = (item["kategori"].strip().lower(), item["nama_pelatihan"].strip().lower())
        if key in existing_keys:
            continue
        db.add(TdcTrainingCatalog(**item))
        existing_keys.add(key)
        inserted += 1

    meta_row = db.query(Setting).filter(Setting.setting_variable == TRAINING_CATALOG_META_KEY).first()
    if force or not meta_row or not (meta_row.setting_value or "").strip():
        _upsert_setting(
            db,
            TRAINING_CATALOG_META_KEY,
            json.dumps(_DEFAULT_META_PAYLOAD, ensure_ascii=False, separators=(",", ":")),
            "Metadata ketentuan pelaksanaan & dokumen katalog resmi pelatihan TDC",
        )
    _upsert_setting(
        db,
        TRAINING_CATALOG_SEED_FLAG,
        "1",
        "Penanda katalog resmi pelatihan TDC sudah di-seed",
    )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return 0

    if inserted > 0 or force:
        invalidate_cache(TRAINING_CATALOG_CACHE_PREFIX)
    return inserted


def _load_catalog_meta(db: Session) -> Dict[str, Any]:
    meta = copy.deepcopy(_DEFAULT_META_PAYLOAD)
    try:
        row = db.query(Setting).filter(Setting.setting_variable == TRAINING_CATALOG_META_KEY).first()
        if row and row.setting_value:
            parsed = json.loads(row.setting_value)
            if isinstance(parsed, dict):
                if isinstance(parsed.get("terms_and_conditions"), list) and parsed["terms_and_conditions"]:
                    meta["terms_and_conditions"] = [str(x).strip() for x in parsed["terms_and_conditions"] if str(x).strip()]
                if parsed.get("custom_training_note"):
                    meta["custom_training_note"] = str(parsed["custom_training_note"]).strip()
                if isinstance(parsed.get("document"), dict):
                    meta["document"].update({k: v for k, v in parsed["document"].items() if v})
    except Exception:
        pass

    # Sinkronkan tautan dokumen dari Portal CMS jika admin mengubahnya
    try:
        from services.reservasi.portal_cms_service import get_portal_cms

        about = (get_portal_cms(db) or {}).get("about") or {}
        if about.get("catalog_doc_title"):
            meta["document"]["title"] = str(about["catalog_doc_title"]).strip()
        if about.get("catalog_doc_pdf_url"):
            meta["document"]["pdf_url"] = str(about["catalog_doc_pdf_url"]).strip()
        if about.get("catalog_doc_docx_url"):
            meta["document"]["docx_url"] = str(about["catalog_doc_docx_url"]).strip()
    except Exception:
        pass
    return meta


def _expand_query_terms(query: str) -> List[str]:
    q_low = re.sub(r"\s+", " ", str(query or "").strip().lower())
    if not q_low:
        return []
    expanded: Set[str] = {q_low}
    for group in _SYNONYM_GROUPS:
        if any(term in q_low for term in group):
            expanded.update(group)
    # Tokenisasi kata bermakna >= 2 karakter
    tokens = [t for t in re.split(r"[^a-z0-9&+-]+", q_low) if len(t) >= 2]
    for tok in tokens:
        if tok in {"yang", "dan", "atau", "apa", "saja", "ada", "di", "ke", "dari", "untuk", "dengan", "tdc", "training", "pelatihan", "program", "katalog"}:
            continue
        expanded.add(tok)
        for group in _SYNONYM_GROUPS:
            if tok in group:
                expanded.update(group)
    return sorted(expanded, key=len, reverse=True)


def _row_to_dict(row: TdcTrainingCatalog) -> Dict[str, Any]:
    return {
        "catalog_id": row.catalog_id,
        "kategori": row.kategori,
        "kategori_fokus": row.kategori_fokus or "",
        "kategori_durasi_ringkas": row.kategori_durasi_ringkas or "",
        "kategori_deskripsi": row.kategori_deskripsi or "",
        "nama_pelatihan": row.nama_pelatihan,
        "durasi": row.durasi,
        "durasi_hari": row.durasi_hari,
        "materi": row.materi or "",
        "catatan": row.catatan or "",
        "urutan": int(row.urutan or 0),
    }


def _row_match_score(item: Dict[str, Any], q_low: str, terms: List[str]) -> int:
    """Beri skor relevansi agar hasil paling tepat (judul/materi langsung) selalu tampil pertama."""
    name_low = item.get("nama_pelatihan", "").lower()
    materi_low = item.get("materi", "").lower()
    cat_low = item.get("kategori", "").lower()
    catatan_low = item.get("catatan", "").lower()
    fokus_low = item.get("kategori_fokus", "").lower()
    haystack = " ".join([name_low, materi_low, cat_low, catatan_low, fokus_low])

    score = 0
    if q_low:
        if q_low in name_low:
            score += 100
        elif q_low in materi_low:
            score += 60
        elif q_low in catatan_low or q_low in cat_low:
            score += 40
        elif q_low in fokus_low:
            score += 20

    for t in terms:
        if t == q_low:
            continue
        if t in name_low:
            score += 25
        elif t in materi_low:
            score += 15
        elif t in catatan_low or t in cat_low:
            score += 10
        elif t in fokus_low:
            score += 5
    return score if score > 0 and (q_low in haystack or any(t in haystack for t in terms)) else 0


def _row_matches_query(item: Dict[str, Any], q_low: str, terms: List[str]) -> bool:
    return _row_match_score(item, q_low, terms) > 0


def get_training_catalog_public(
    db: Session,
    *,
    category: str = "",
    query: str = "",
) -> Dict[str, Any]:
    """Ambil katalog resmi pelatihan TDC terstruktur untuk endpoint publik `/api/home/training-catalog`."""
    cat_clean = str(category or "").strip()
    q_clean = str(query or "").strip()

    def _build() -> Dict[str, Any]:
        ensure_training_catalog_seeded(db)
        meta = _load_catalog_meta(db)
        if _catalog_table_exists(db):
            rows = (
                db.query(TdcTrainingCatalog)
                .filter(TdcTrainingCatalog.is_active == 1)
                .order_by(TdcTrainingCatalog.urutan.asc(), TdcTrainingCatalog.catalog_id.asc())
                .all()
            )
            all_items = [_row_to_dict(r) for r in rows]
        else:
            all_items = [dict(x, catalog_id=i + 1) for i, x in enumerate(DEFAULT_TRAINING_CATALOG_ITEMS)]

        cat_low = cat_clean.lower()
        q_low = q_clean.lower()
        terms = _expand_query_terms(q_clean)

        scored: List[Tuple[int, int, Dict[str, Any]]] = []
        for it in all_items:
            if cat_low and cat_low not in ("all", "semua"):
                if cat_low not in it["kategori"].lower():
                    continue
            if q_low:
                sc = _row_match_score(it, q_low, terms)
                if sc <= 0:
                    continue
                scored.append((-sc, int(it.get("urutan") or 0), it))
            else:
                scored.append((0, int(it.get("urutan") or 0), it))

        if q_low:
            scored.sort(key=lambda x: (x[0], x[1]))
        filtered = [x[2] for x in scored]

        cat_order = [c["name"] for c in DEFAULT_TRAINING_CATALOG_CATEGORIES]
        grouped: Dict[str, Dict[str, Any]] = {}
        for it in filtered:
            cname = it["kategori"]
            if cname not in grouped:
                meta_c = _CAT_META_BY_NAME.get(cname, {})
                grouped[cname] = {
                    "name": cname,
                    "fokus": it.get("kategori_fokus") or meta_c.get("fokus", ""),
                    "durasi_ringkas": it.get("kategori_durasi_ringkas") or meta_c.get("durasi_ringkas", ""),
                    "deskripsi": it.get("kategori_deskripsi") or meta_c.get("deskripsi", ""),
                    "catatan": meta_c.get("catatan") or it.get("catatan", ""),
                    "count": 0,
                    "items": [],
                }
            grouped[cname]["items"].append(it)
            grouped[cname]["count"] += 1

        categories_list = [grouped[name] for name in cat_order if name in grouped]
        for cname, bucket in grouped.items():
            if cname not in cat_order:
                categories_list.append(bucket)

        return {
            "total_programs": len(filtered),
            "total_categories": len(categories_list),
            "total_catalog_programs": len(all_items),
            "categories": categories_list,
            "items": filtered,
            "terms_and_conditions": meta["terms_and_conditions"],
            "custom_training_note": meta["custom_training_note"],
            "document": meta["document"],
        }

    if not cat_clean and not q_clean:
        return cached_call(f"{TRAINING_CATALOG_CACHE_PREFIX}public_all", _build, ttl_seconds=60.0)
    return _build()


def search_training_catalog_for_ai(
    db: Session,
    *,
    query: str = "",
    category: str = "",
    include_terms: bool = True,
) -> Dict[str, Any]:
    """Pencarian hemat token untuk tool AI `search_tdc_training_catalog` (tersedia untuk Tamu & semua tier)."""
    q_clean = str(query or "").strip()
    cat_clean = str(category or "").strip()
    q_low = q_clean.lower()

    full_data = get_training_catalog_public(db)
    doc_info = full_data["document"]
    terms_list = full_data["terms_and_conditions"]
    custom_note = full_data["custom_training_note"]

    # Mode ringkasan portofolio (tanpa filter) -> padat agar seluruh 7 kategori tidak terpotong LLM pruning
    if not q_clean and not cat_clean:
        overview_cats = [
            {
                "kategori": cat["name"],
                "fokus": cat["fokus"],
                "durasi": cat["durasi_ringkas"],
                "jumlah": cat["count"],
                "program": [it["nama_pelatihan"] for it in cat["items"]],
            }
            for cat in full_data["categories"]
        ]
        out: Dict[str, Any] = {
            "source": "Katalog Resmi Pelatihan TDC (database)",
            "total_programs": full_data["total_catalog_programs"],
            "total_categories": len(overview_cats),
            "categories": overview_cats,
            "custom_training_note": custom_note,
            "document": doc_info,
        }
        if include_terms:
            out["terms_and_conditions"] = terms_list
        return out

    # Mode pencarian spesifik (by query / category)
    asking_terms = any(kw in q_low for kw in _TERMS_QUERY_KEYWORDS)
    filtered = get_training_catalog_public(db, category=cat_clean, query=q_clean)
    matched_items = [
        {
            "kategori": it["kategori"],
            "nama": it["nama_pelatihan"],
            "durasi": it["durasi"],
            "materi": it["materi"],
            **({"catatan": it["catatan"]} if it.get("catatan") else {}),
        }
        for it in filtered["items"][:12]
    ]
    out = {
        "source": "Katalog Resmi Pelatihan TDC (database)",
        "query": q_clean,
        "category_filter": cat_clean,
        "total_matched": filtered["total_programs"],
        "programs": matched_items,
        "custom_training_note": custom_note,
        "document": doc_info,
    }
    if include_terms or asking_terms or not matched_items:
        out["terms_and_conditions"] = terms_list
    if not matched_items and not asking_terms:
        out["available_categories"] = [
            f"{c['name']} ({c['count']} program, {c['durasi_ringkas']})"
            for c in full_data["categories"]
        ]
    return out


def get_website_knowledge_for_ai(
    db: Session,
    *,
    section: str = "all",
    query: str = "",
) -> Dict[str, Any]:
    """
    Snapshot pengetahuan publik terkini langsung dari isi website Portal TDC:
    Beranda/Profil TDC, Facility Booking, daftar ruangan, indikator, klaster fasilitas,
    kurikulum ringkas, mitra, kontak (strict allowlist), dan halaman CMS aktif.
    """
    from services.reservasi.portal_cms_service import ensure_default_pages_seeded, get_portal_cms

    sec = str(section or "all").strip().lower()
    valid_secs = {"all", "beranda", "fasilitas", "kurikulum", "mitra", "kontak", "halaman"}
    if sec not in valid_secs:
        sec = "all"
    q_low = str(query or "").strip().lower()

    cms = get_portal_cms(db) or {}
    about = cms.get("about") or {}
    home = cms.get("home") or {}

    result: Dict[str, Any] = {
        "source": "Konten Live Website Portal TDC",
        "section": sec,
    }

    if sec in ("all", "beranda"):
        result["beranda"] = {
            "judul": f"{about.get('hero_title', '')} {about.get('hero_title_accent', '')}".strip(),
            "tagline": about.get("hero_lead", ""),
            "deskripsi_tambahan": _strip_html_plain(about.get("hero_body_html")),
            "indikator": [
                f"{ind.get('value', '')} — {ind.get('sub', '')}".strip(" —")
                for ind in (about.get("indicators") or [])[:6]
            ],
            "facility_booking_ringkas": {
                "judul": home.get("hero_title", ""),
                "deskripsi": home.get("hero_lead", ""),
                "langkah_reservasi": [
                    f"{st.get('step', '')}. {st.get('title', '')}: {st.get('sub', '')}".strip()
                    for st in (home.get("steps") or [])[:6]
                ],
            },
            "dokumen_katalog": {
                "judul": about.get("catalog_doc_title") or DEFAULT_CATALOG_DOC_TITLE,
                "pdf_url": about.get("catalog_doc_pdf_url") or DEFAULT_CATALOG_DOC_PDF_URL,
                "docx_url": about.get("catalog_doc_docx_url") or DEFAULT_CATALOG_DOC_DOCX_URL,
            },
        }

    if sec in ("all", "fasilitas"):
        clusters = [
            {
                "nama": cl.get("title", ""),
                "tag": cl.get("tag", ""),
                "deskripsi": cl.get("desc", ""),
                "spesifikasi": cl.get("specs") or [],
            }
            for cl in (about.get("clusters") or [])[:8]
        ]
        rooms_rows = db.query(Room).order_by(Room.room_id.asc()).limit(25).all()
        rooms_summary = [
            {
                "nama": r.room_nama,
                "kapasitas": r.room_kapasitas or "-",
                "lantai": r.room_lantai or "-",
                "kategori": r.room_kategori or "-",
            }
            for r in rooms_rows
        ]
        if q_low:
            clusters = [c for c in clusters if q_low in json.dumps(c, ensure_ascii=False).lower()] or clusters
            rooms_summary = [r for r in rooms_summary if q_low in json.dumps(r, ensure_ascii=False).lower()] or rooms_summary
        result["fasilitas"] = {"klaster": clusters, "ruangan_count": len(rooms_rows), "ruangan": rooms_summary[:15]}

    if sec in ("all", "kurikulum"):
        result["kurikulum_beranda"] = {
            "judul": about.get("curriculum_title", ""),
            "teknis": list(about.get("tech_curriculums") or [])[:15],
            "non_teknis": list(about.get("non_tech_curriculums") or [])[:15],
        }

    if sec in ("all", "mitra"):
        partners = [str(p.get("name") or "").strip() for p in (about.get("partners") or []) if p.get("name")]
        result["mitra"] = partners[:20]

    if sec in ("all", "kontak"):
        # Allowlist eksplisit agar TIDAK ADA secret (SMTP, OAuth, AI key) yang terbaca AI
        setting_rows = (
            db.query(Setting)
            .filter(Setting.setting_variable.in_(list(_PUBLIC_SETTING_KEYS)))
            .all()
        )
        kontak = {
            str(r.setting_variable): str(r.setting_value or "").strip()
            for r in setting_rows
            if r.setting_variable in _PUBLIC_SETTING_KEYS and str(r.setting_value or "").strip()
        }
        result["kontak_publik"] = kontak

    if sec in ("all", "halaman"):
        try:
            ensure_default_pages_seeded(db)
            pages = db.query(Page).filter(Page.active == 1).order_by(Page.page_id.asc()).all()
            page_list = [
                {
                    "slug": p.slug,
                    "judul": p.page_title,
                    "ringkasan": _strip_html_plain(p.page_body)[:450],
                }
                for p in pages
            ]
            if q_low:
                matched_pages = [p for p in page_list if q_low in (p["slug"] + " " + p["judul"] + " " + p["ringkasan"]).lower()]
                page_list = matched_pages or page_list
            result["halaman_cms"] = page_list[:8]
        except Exception:
            result["halaman_cms"] = []

    return result
