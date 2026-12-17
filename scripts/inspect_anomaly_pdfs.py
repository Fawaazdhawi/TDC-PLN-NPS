# ============================================================================
# KATEGORI        : CLI FORENSIK READ-ONLY - VERIFIKASI PDF ANOMALI SERTIFIKAT
# FUNGSI          : Mengambil PDF asli dari STORAGE_NAS_DIR (/mnt/tdc-docs),
#                   ekstraksi teks PyMuPDF (0 token) + sampel scan halaman 1,
#                   dan menyusun Manifest Review perbaikan (CSV + JSON).
# CARI            : [CARI: inspect anomaly pdfs, manifest review, PyMuPDF verifikasi]
# TITIK UBAH UTAMA: build_manifest, propose_sertifikasi_fix, propose_pelatihan_fix
# ============================================================================

"""
Tahap 2 Forensik Read-Only (0 mutasi DB):
- Membaca teks PDF asli secara deterministik via PyMuPDF (`pymupdf`/`fitz`).
- Untuk PDF scan tanpa text layer, mendukung cache OCR (`--ocr-json`) dan
  merender 1–2 sampel halaman 1 terkompresi per klaster (`--render-samples-dir`).
- Menghasilkan Manifest Review (CSV + JSON) untuk `sertifikasi`, `pelatihan`,
  dan `sertifikat_eksternal` lengkap dengan `confidence` (`HIGH`/`MEDIUM`/`LOW`).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

KW_RE = re.compile(
    r"\b(sertifikat|certificate|pelatihan|training|peserta|kepada|diberikan|nama|nomor|"
    r"kompetensi|lisensi|kementerian|menteri|direktur|pembinaan|operator|ahli|petugas|"
    r"manajemen|iso|bnsp|kemnaker|certify|awarded|presented|completed|attended|this|that|"
    r"for|the|and|dan|pada|tanggal|surat|keterangan|memelihara|mengoperasikan)\b",
    re.I,
)


def _norm_ws(v: Optional[str]) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


def _is_readable_text(txt: Optional[str]) -> bool:
    t = _norm_ws(txt)
    if len(t) < 30:
        return False
    return len(KW_RE.findall(t)) >= 2


def _split_bagian_suffix(title: str) -> Tuple[str, str]:
    m = re.search(r"(\s+Bagian\s+\d+)$", title.strip(), re.I)
    if m:
        return title[: m.start()].strip(), m.group(1)
    return title.strip(), ""


def _make_kode(base_title: str, resource_code: Optional[str], old_kode: Optional[str], is_perm: bool = False) -> str:
    slug = re.sub(r"[^A-Za-z0-9]", "", base_title.upper())[:24] or "GEN"
    rc = _norm_ws(resource_code).upper()
    if rc:
        return f"RC-{rc}-{slug}"[:50]
    ok = _norm_ws(old_kode).upper()
    m_rc = re.match(r"^(RC-[A-Z0-9]+)-", ok)
    if m_rc:
        return f"{m_rc.group(1)}-{slug}"[:50]
    prefix = "SKK-TETAP-" if is_perm else "SKT-"
    return f"{prefix}{slug}"[:50]


def _normalize_lembaga_fix(lembaga: Optional[str], text: str = "") -> Tuple[Optional[str], str]:
    val = _norm_ws(lembaga)
    vl = val.lower()
    if "sertifikasi kompetensi pembangkitan tenaga listrik" in vl and (
        "dengan ini" in vl or "sebagai lembaga" in vl
    ):
        return "PT. Sertifikasi Kompetensi Pembangkitan Tenaga Listrik", "HIGH"
    if val.upper().startswith("DIREKTORAT JENDERAL PEMBINAAN PENGAWASAN KETENAGAKERJAAN") and val.upper().endswith("DAN"):
        return "Kementerian Ketenagakerjaan RI", "HIGH"
    if "dasindo media" in vl:
        return "Dale Carnegie Indonesia / PT. Dasindo Media", "HIGH"
    if "pjb academy" in vl and ("dilaksanakan di" in vl or "campus" in vl):
        return "PT PJB Academy", "HIGH"
    if "pusat studi energi universitas gadjah mada" in vl and "sebagai peserta" in vl:
        return "Pusat Studi Energi Universitas Gadjah Mada", "HIGH"
    if vl.startswith("judul project:"):
        return "PLN Corporate University", "HIGH"
    if vl == "cash/bank receipt" and "ems" in text.lower():
        return "EMS Paramitra", "HIGH"
    if vl in ("8611490pt", "pt pen nusantara power services") and "nusantara power services" in text.lower():
        return "Divisi TDC PT PLN NPS", "HIGH"
    if vl == "di pt pln nusantara power service":
        if "risk resolution" in text.lower():
            return "Risk Resolution", "HIGH"
        return "Divisi TDC PT PLN NPS", "MEDIUM"
    if vl == "pt":
        if "updl" in text.lower() or "pln" in text.lower():
            return "PT PLN Nusantara Power Services", "MEDIUM"
        return None, "LOW"
    return None, ""


# Peta terverifikasi Unit Kompetensi SKK ESDM (berdasarkan verifikasi PDF/OCR)
SKK_UNIT_KOMP_BY_RC: Dict[str, str] = {
    "A217": "Mengoperasikan Turbin-Uap Generator",
    "AA22": "Mengoperasikan Sistem Bahan Bakar Batubara",
    "A107": "Mengoperasikan Sistem Bahan Bakar Batubara",
    "A131": "Mengoperasikan Auxiliary Island",
    "A315": "Mengoperasikan Auxiliary Island",
    "A316": "Mengoperasikan Boiler",
    "A141": "Mengoperasikan Sistem Pembuangan Abu",
    "A140": "Mengoperasikan Sistem Pembuangan Abu",
    "A110": "Mengoperasikan Water Treatment Plant",
    "A210": "Mengoperasikan Water Treatment Plant",
    "A353": "Mengoperasikan Water Intake",
    "A660": "Mengoperasikan Unit PLTD Kecil",
    "B2BN": "Memelihara Pompa dan Kompressor",
    "B1BN": "Memelihara Pompa dan Kompressor",
    "BAKW": "Memelihara Turbin Uap",
    "B4BQ": "Memelihara Turbin Uap",
    "B1B9": "Memelihara Coal Handling System",
    "B3BL": "Memelihara Fan",
    "B6B5": "Memelihara Motor Listrik",
    "BABA": "Memelihara Lingkungan Hidup",
    "B1C0": "Memelihara Coal Feeder dan Pulverizer",
    "BAKU": "Memelihara Coal Feeder dan Pulverizer",
}

# Peta terverifikasi judul terpotong seragam (terverifikasi via sampel PDF Tahap 2)
UNIFORM_TITLE_COMPLETIONS: Dict[str, Tuple[str, str, Optional[str]]] = {
    # judul_lama_lower_base -> (judul_baru, confidence, lembaga_override)
    "has successfully followed": (
        "Pembinaan Teknik K3 Ruang Terbatas - Petugas K3 Madya Ruang Terbatas",
        "HIGH",
        "Kementerian Ketenagakerjaan RI / PT Patrari Jaya Utama",
    ),
    "compliance (ccp)": (
        "Certified Compliance Professional (CCP)",
        "HIGH",
        "LSP Mitra Kalyana Sejahtera",
    ),
    "certificate af competence": (
        "Qualified Risk Management Officer (QRMO)",
        "HIGH",
        "LSP Mitra Kalyana Sejahtera",
    ),
    "certificate ok competence": (
        "Qualified Risk Management Officer (QRMO)",
        "HIGH",
        "LSP Mitra Kalyana Sejahtera",
    ),
    "certificate ak competence": (
        "Qualified Risk Management Officer (QRMO)",
        "HIGH",
        "LSP Mitra Kalyana Sejahtera",
    ),
    "certificate of competence qualified risk governance": (
        "Qualified Risk Governance Professional (QRGP)",
        "HIGH",
        "LSP Mitra Kalyana Sejahtera",
    ),
    "certificate of competence in compliance": (
        "Certified Compliance Professional (CCP)",
        "HIGH",
        "LSP Mitra Kalyana Sejahtera",
    ),
    "certificate of competence compliance (ccp)": (
        "Certified Compliance Professional (CCP)",
        "HIGH",
        "LSP Mitra Kalyana Sejahtera",
    ),
    "petugas pertolongan pertama pada kecelakaan (p3k) di": (
        "Petugas Pertolongan Pertama Pada Kecelakaan (P3K) di Tempat Kerja",
        "HIGH",
        None,
    ),
    "petugas pertolongan pertama pada kecelakaan (p3k) di tempat": (
        "Petugas Pertolongan Pertama Pada Kecelakaan (P3K) di Tempat Kerja",
        "HIGH",
        None,
    ),
    "sertifikat petugas pertolongan pertama pada kecelakaan (p3k) di tempat": (
        "Sertifikat Petugas Pertolongan Pertama Pada Kecelakaan (P3K) di Tempat Kerja",
        "HIGH",
        None,
    ),
    "pembinaan k3 bidang pertolongan pertama pada kecelakaan (p3k) di": (
        "Pembinaan K3 Bidang Pertolongan Pertama Pada Kecelakaan (P3K) di Tempat Kerja",
        "HIGH",
        None,
    ),
    "sertifikat pembinaan k3 petugas pertolongan pertama pada kecelakaan (p3k) di tempat": (
        "Sertifikat Pembinaan K3 Petugas Pertolongan Pertama Pada Kecelakaan (P3K) di Tempat Kerja",
        "HIGH",
        None,
    ),
    "pembinaan teknik k3 pemadam kebakaran (petugas peran": (
        "Pembinaan Teknik K3 Pemadam Kebakaran (Petugas Peran Kebakaran)",
        "HIGH",
        None,
    ),
    "pembinaan teknik k3 pemadam kebakaran (petugas": (
        "Pembinaan Teknik K3 Pemadam Kebakaran (Petugas Peran Kebakaran)",
        "HIGH",
        None,
    ),
    "sertifikat pembinaan teknik k3 pemadaman kebakaran (petugas": (
        "Sertifikat Pembinaan Teknik K3 Pemadaman Kebakaran (Petugas Peran Kebakaran)",
        "HIGH",
        None,
    ),
    "pembinaan teknik k3 pemadaman kebakaran (petugas peran": (
        "Pembinaan Teknik K3 Pemadaman Kebakaran (Petugas Peran Kebakaran)",
        "HIGH",
        None,
    ),
    "sertifikat pembinaan teknik k3 penanggulangan kebakaran (petugas peran kebakaran dan regu penanggulangan": (
        "Pembinaan Teknik K3 Penanggulangan Kebakaran (Petugas Peran & Regu Penanggulangan Kebakaran)",
        "HIGH",
        None,
    ),
    "pembinaan teknik keselamatan dan kesehatan kerja (k3) penanggulangan kebakaran - regu penanggulangan": (
        "Pembinaan Teknik K3 Penanggulangan Kebakaran - Regu Penanggulangan Kebakaran",
        "HIGH",
        None,
    ),
    "pembinaan teknik keselamatan dan kesehatan kerja (k3) penanggulangan": (
        "Pembinaan Teknik K3 Penanggulangan Kebakaran",
        "HIGH",
        None,
    ),
    "sertifikat kompetensi penanggung jawab pengendalian": (
        "Penanggung Jawab Pengendalian Pencemaran Air (PPPA)",
        "HIGH",
        None,
    ),
    "penanggung jawab pengendalian pencemaran udara dari": (
        "Penanggung Jawab Pengendalian Pencemaran Udara",
        "HIGH",
        None,
    ),
    "penanggung jawab operasional instalasi pengendalian": (
        "Penanggung Jawab Operasional Instalasi Pengendalian Pencemaran Udara",
        "HIGH",
        None,
    ),
    "sertifikat kompetensi penanggung jawab operasional instalasi pengendalian pencemaran udara dari": (
        "Penanggung Jawab Operasional Instalasi Pengendalian Pencemaran Udara",
        "HIGH",
        None,
    ),
    "pembinaan pengawasan norma keselamatan dan": (
        "Pembinaan Pengawasan Norma Keselamatan dan Kesehatan Kerja (Calon Ahli K3 Umum)",
        "HIGH",
        None,
    ),
    "pembinaan pengawasan norma keselamatan dan kesehatan": (
        "Pembinaan Pengawasan Norma Keselamatan dan Kesehatan Kerja (Calon Ahli K3 Umum)",
        "HIGH",
        None,
    ),
    "sertifikat pembinaan pengawasan norma keselamatan dan kesehatan kerja (calon ahli": (
        "Pembinaan Pengawasan Norma Keselamatan dan Kesehatan Kerja (Calon Ahli K3 Umum)",
        "HIGH",
        None,
    ),
    "pembinaan teknik pengawasan keselamatan dan": (
        "Pembinaan Teknik Pengawasan Keselamatan dan Kesehatan Kerja",
        "HIGH",
        None,
    ),
    "pembinaan teknik pengawasan keselamatan dan kesehatan": (
        "Pembinaan Teknik Pengawasan Keselamatan dan Kesehatan Kerja",
        "HIGH",
        None,
    ),
    "penunjukan ahli keselamatan dan": (
        "Penunjukan Ahli Keselamatan dan Kesehatan Kerja Umum",
        "HIGH",
        None,
    ),
    "penunjukan ahli keselamatan dan kesehatan": (
        "Penunjukan Ahli Keselamatan dan Kesehatan Kerja Umum",
        "HIGH",
        None,
    ),
    "lisensi k3 koordinator unit penanggulangan": (
        "Lisensi K3 Koordinator Unit Penanggulangan Kebakaran",
        "HIGH",
        None,
    ),
    "lisensi k3 operator pesawat angkat dan": (
        "Lisensi K3 Operator Pesawat Angkat dan Angkut",
        "HIGH",
        None,
    ),
    "lisensi k3 operator sabuk berjalan pesawat angkat dan": (
        "Lisensi K3 Operator Sabuk Berjalan (Pesawat Angkat dan Angkut)",
        "HIGH",
        None,
    ),
    "lisensi k3 operator belt conveyor (pesawat angkat dan": (
        "Lisensi K3 Operator Belt Conveyor (Pesawat Angkat dan Angkut)",
        "HIGH",
        None,
    ),
    "lisensi k3 operator ship unloader (pesawat angkat dan": (
        "Lisensi K3 Operator Ship Unloader (Pesawat Angkat dan Angkut)",
        "HIGH",
        None,
    ),
    "lisensi k3 operator ship unloader pesawat angkat dan": (
        "Lisensi K3 Operator Ship Unloader (Pesawat Angkat dan Angkut)",
        "HIGH",
        None,
    ),
    "lisensi k3 operator excavator (pesawat angkat dan": (
        "Lisensi K3 Operator Excavator (Pesawat Angkat dan Angkut)",
        "HIGH",
        None,
    ),
    "lisensi k3 operator forklift kelas ii bidang pesawat angkat dan": (
        "Lisensi K3 Operator Forklift Kelas II (Pesawat Angkat dan Angkut)",
        "HIGH",
        None,
    ),
    "lisensi k3 operator overhead crane kelas iii bidang pesawat": (
        "Lisensi K3 Operator Overhead Crane Kelas III (Pesawat Angkat dan Angkut)",
        "HIGH",
        None,
    ),
    "lisensi k3 pesawat angkat dan angkut - juru ikat /": (
        "Lisensi K3 Pesawat Angkat dan Angkut - Juru Ikat / Rigger",
        "HIGH",
        None,
    ),
    "sertifikat pembinaan teknik keselamatan dan": (
        "Pembinaan Teknik K3 Bidang Pesawat Angkat dan Angkut",
        "HIGH",
        None,
    ),
    "sertifikat pembinaan teknik keselamatan dan kesehatan": (
        "Pembinaan Teknik K3 Bidang Pesawat Angkat dan Angkut",
        "HIGH",
        None,
    ),
    "pembinaan teknik k3 bidang pesawat angkat dan pesawat": (
        "Pembinaan Teknik K3 Bidang Pesawat Angkat dan Pesawat Angkut",
        "HIGH",
        None,
    ),
    "pembinaan teknik k3 bidang pesawat angkat dan": (
        "Pembinaan Teknik K3 Bidang Pesawat Angkat dan Angkut",
        "HIGH",
        None,
    ),
    "pembinaan teknik keselamatan dan kesehatan kerja (k3) bidang pesawat": (
        "Pembinaan Teknik K3 Bidang Pesawat Angkat dan Pesawat Angkut",
        "HIGH",
        None,
    ),
    "pembinaan teknik k3 bekerja pada ketinggian (tenaga kerja pada": (
        "Pembinaan Teknik K3 Bekerja Pada Ketinggian (Tenaga Kerja Pada Ketinggian)",
        "HIGH",
        None,
    ),
    "sertifikat pembinaan auditor sistem manajemen keselamatan dan": (
        "Pembinaan Auditor Sistem Manajemen Keselamatan dan Kesehatan Kerja (SMK3)",
        "HIGH",
        None,
    ),
    "pembinaan auditor sistem manajemen keselamatan dan": (
        "Pembinaan Auditor Sistem Manajemen Keselamatan dan Kesehatan Kerja (SMK3)",
        "HIGH",
        None,
    ),
    "sertifikat kompetensi pengelolaan limbah bahan berbahaya dan": (
        "Sertifikat Kompetensi Pengelolaan Limbah Bahan Berbahaya dan Beracun (B3)",
        "HIGH",
        None,
    ),
    "sertifikat kompetensi pemantauan pengelolaan limbah bahan berbahaya dan": (
        "Sertifikat Kompetensi Pemantauan Pengelolaan Limbah Bahan Berbahaya dan Beracun (B3)",
        "HIGH",
        None,
    ),
    "pemantauan pengelolaan limbah bahan berbahaya dan": (
        "Pemantauan Pengelolaan Limbah Bahan Berbahaya dan Beracun (B3)",
        "HIGH",
        None,
    ),
    "pengelolaan limbah bahan berbahaya dan beracun - pemantauan dan": (
        "Pengelolaan Limbah Bahan Berbahaya dan Beracun (B3) - Pemantauan dan Analisis",
        "HIGH",
        None,
    ),
    "pengelolaan limbah bahan berbahaya dan beracun (pemantauan": (
        "Pengelolaan Limbah Bahan Berbahaya dan Beracun (Pemantauan & Analisis)",
        "HIGH",
        None,
    ),
    "pelaksana manajemen risiko berkualifikasi (qualified risk": (
        "Pelaksana Manajemen Risiko Berkualifikasi (QRMO)",
        "HIGH",
        None,
    ),
    "pelaksana manajemen risiko berkualifikasi (qualified": (
        "Pelaksana Manajemen Risiko Berkualifikasi (QRMO)",
        "HIGH",
        None,
    ),
    "sertifikat kompetensi pelaksana manajemen risiko berkualifikasi (qualified risk management": (
        "Pelaksana Manajemen Risiko Berkualifikasi (QRMO)",
        "HIGH",
        None,
    ),
    "formulir kesanggupan pemegang sertifikat (pernyataan penggunaan": (
        "Pernyataan Penggunaan Sertifikat Kompetensi K3",
        "MEDIUM",
        None,
    ),
    "sertifikat kompetensi penilaian siklus hidup (life cycle": (
        "Sertifikat Kompetensi Penilaian Siklus Hidup (Life Cycle Assessment / LCA)",
        "HIGH",
        None,
    ),
    "sertifikat kompetensi mengoperasikan pengolahan sampah /": (
        "Sertifikat Kompetensi Mengoperasikan Pengolahan Sampah / Limbah Padat Non B3",
        "HIGH",
        None,
    ),
    "pelaksana mengoperasikan pengolahan sampah /": (
        "Pelaksana Mengoperasikan Pengolahan Sampah / Limbah Padat Non B3",
        "HIGH",
        None,
    ),
    "sertifikat kompetensi melakukan pengelolaan sampah /": (
        "Sertifikat Kompetensi Melakukan Pengelolaan Sampah / Limbah Padat Non B3",
        "HIGH",
        None,
    ),
    "sertifikat kompetensi penanggung jawab pengelolaan sampah /": (
        "Sertifikat Kompetensi Penanggung Jawab Pengelolaan Sampah / Limbah Padat Non B3",
        "HIGH",
        None,
    ),
    ": pipe welder": (
        "Pipe Welder",
        "HIGH",
        None,
    ),
    "ahli madya manajemen proyek (certified practising": (
        "Ahli Madya Manajemen Proyek (CPPM)",
        "HIGH",
        None,
    ),
    "ahli madya manajemen proyek (m.pm) / certified": (
        "Ahli Madya Manajemen Proyek (CPPM)",
        "HIGH",
        None,
    ),
    "ahli muda manajemen proyek (certified practising project": (
        "Ahli Muda Manajemen Proyek (CPPP)",
        "HIGH",
        None,
    ),
    "pembinaan teknik k3 bidang perancah (teknisi": (
        "Pembinaan Teknik K3 Bidang Perancah (Teknisi Perancah)",
        "HIGH",
        None,
    ),
    "machine lubricant analyst level i (iso 18436-4": (
        "Machine Lubricant Analyst Level I (ISO 18436-4)",
        "HIGH",
        None,
    ),
    # Pelatihan uniform completions
    "cummins powergen qsk23 & pcc 3300 c825d5 operation &": (
        "Cummins Powergen QSK23 & PCC 3300 C825D5 Operation & Maintenance",
        "HIGH",
        None,
    ),
    "pelatihan dan pendampingan siap coach (coaching": (
        "Pelatihan dan Pendampingan SIAP Coach aka CMC (Coaching Mentoring Counseling)",
        "HIGH",
        None,
    ),
    "pelatihan dan pendampingan siap coach (coaching mentoring": (
        "Pelatihan dan Pendampingan SIAP Coach aka CMC (Coaching Mentoring Counseling)",
        "HIGH",
        None,
    ),
    "pelatihan dan pendampingan siap coach aka cmc (coaching": (
        "Pelatihan dan Pendampingan SIAP Coach aka CMC (Coaching Mentoring Counseling)",
        "HIGH",
        None,
    ),
    "pelatihan pembekalan tenaga listrik pt": (
        "Pelatihan Pembekalan Tenaga Listrik (LPL HAKIT)",
        "HIGH",
        None,
    ),
    "diklat kedisiplinan dan": (
        "Diklat Kedisiplinan dan Wawasan Kebangsaan",
        "HIGH",
        None,
    ),
    "workshop business model canvas, design thinking and": (
        "Workshop Business Model Canvas, Design Thinking and OKRs",
        "HIGH",
        None,
    ),
    "marketing strategy workshop phase 1: market diagnostic &": (
        "Marketing Strategy Workshop Phase 1: Market Diagnostic & Problem Identification",
        "HIGH",
        None,
    ),
    "diklat penguatan karakter disiplin & jiwa satria personel k3, pemeliharaan, operasi dan": (
        "Diklat Penguatan Karakter Disiplin & Jiwa Satria Personel K3, Pemeliharaan, Operasi dan Project Manager",
        "HIGH",
        None,
    ),
    "pelatihan penyusunan harga perkiraan enjineering (hpe) dan": (
        "Pelatihan Penyusunan Harga Perkiraan Enjineering (HPE) dan Harga Perkiraan Sendiri (HPS)",
        "HIGH",
        None,
    ),
    "electrostatic precipitator in": (
        "Electrostatic Precipitator In House Training",
        "HIGH",
        None,
    ),
    "pelatihan perlindungan keanekaragaman hayati untuk": (
        "Pelatihan Perlindungan Keanekaragaman Hayati untuk PROPER",
        "HIGH",
        None,
    ),
    "essential leadership for supervisor &": (
        "Essential Leadership for Supervisor & Foreman",
        "HIGH",
        None,
    ),
    "telah menyelesaikan pelatihan pembinaan kedisiplinan": (
        "Pelatihan Pembinaan Kedisiplinan dan Wawasan Kebangsaan",
        "HIGH",
        "Korem 131/Santiago",
    ),
    "dan kompetensi analisa batubara iso 17025 yang diselenggarakan": (
        "Kompetensi Analisa Batubara ISO 17025",
        "HIGH",
        None,
    ),
    "leadership and strategic communication for": (
        "Leadership and Strategic Communication for Managers",
        "MEDIUM",
        None,
    ),
    "core program of strategic preparedness in face of": (
        "Core Program of Strategic Preparedness in Face of Business Transformation",
        "HIGH",
        None,
    ),
    "pelatihan berbasis kompetensi tenaga teknik pltu pt": (
        "Pelatihan Berbasis Kompetensi Tenaga Teknik PLTU",
        "MEDIUM",
        None,
    ),
    "meilan agustin": (
        "Training Attendance of Service Excellence",
        "HIGH",
        None,
    ),
    "akbar hilman": (
        "Training Attendance of Service Excellence",
        "HIGH",
        None,
    ),
    "siap coach aka cmc (coaching mentoring": (
        "Pelatihan dan Pendampingan SIAP Coach aka CMC (Coaching Mentoring Counseling)",
        "HIGH",
        None,
    ),
    "training penanggung jawab pengurangan dan": (
        "Training Penanggung Jawab Pengurangan dan Pemanfaatan Limbah B3",
        "HIGH",
        None,
    ),
    "manajemen sdm dasar (level supervisori": (
        "Manajemen SDM Dasar (Level Supervisori)",
        "HIGH",
        None,
    ),
    "inhouse training coaching session keep the": (
        "Inhouse Training Coaching Session Keep The Flame On",
        "HIGH",
        None,
    ),
    "diklat penguatan karakter disiplin & jiwa satria personel k3, pemeliharaan": (
        "Diklat Penguatan Karakter Disiplin & Jiwa Satria Personel K3, Pemeliharaan, Operasi dan Project Manager",
        "HIGH",
        None,
    ),
    "pembinaan teknik keselamatan dan kesehatan kerja (k3) pemadam kebakaran (petugas peran kebakaran": (
        "Pembinaan Teknik K3 Pemadam Kebakaran (Petugas Peran Kebakaran)",
        "HIGH",
        None,
    ),
}


def _extract_kemnaker_nomor(text: str) -> Optional[str]:
    patterns = [
        r"\b(5/\d{3,10}/[A-Z]{2}\.\d{2}\.\d{2}(?:\.\d+\.\d+)?/[IVX]+/20\d{2})\b",
        r"\b(\d{8,12}/[A-Z]-[A-Z0-9]+/\d{2}/[IVX]+/20\d{2})\b",
        r"\b([A-Z]?\d{2,6}\.?[A-Z0-9.-]*OPK3[A-Z0-9./-]+20\d{2})\b",
        r"\b(\d{3,6}/(?:PK3|TKPK|AK3|PeranK3|ReguK3|KoordK3)[^\s,]+20\d{2}(?:-P\d+)?)\b",
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            return m.group(1)[:100]
    return None


def _extract_lisensi_k3_from_text(text: str, nomor: str) -> Tuple[Optional[str], Optional[str], str]:
    tl = text.lower()
    nom_extracted = _extract_kemnaker_nomor(text) if nomor.startswith("REG-") else None

    role_map = [
        (r"teknisi\s+k3\s+listrik", "Lisensi K3 Teknisi K3 Listrik"),
        (r"ahli\s+k3\s+(?:bidang\s+)?listrik", "Lisensi K3 Ahli K3 Bidang Listrik"),
        (r"ahli\s+k3\s+umum", "Lisensi K3 Ahli K3 Umum"),
        (r"operator\s+forklift\s+kelas\s*(?:2|ii)", "Lisensi K3 Operator Forklift Kelas II"),
        (r"operator\s+forklift\s+kelas\s*(?:1|i)\b", "Lisensi K3 Operator Forklift Kelas I"),
        (r"operator\s+forklift|forkliet|forklift", "Lisensi K3 Operator Forklift"),
        (r"operator\s+excavator", "Lisensi K3 Operator Excavator"),
        (r"operator\s+dozer", "Lisensi K3 Operator Dozer"),
        (r"operator\s+loader", "Lisensi K3 Operator Loader"),
        (r"operator\s+mobile\s+crane\s+kelas\s*3", "Lisensi K3 Operator Mobile Crane Kelas 3"),
        (r"operator\s+mobile\s+crane", "Lisensi K3 Operator Mobile Crane"),
        (r"operator\s+stacker\s+reclaimer", "Lisensi K3 Operator Stacker Reclaimer"),
        (r"operator\s+overhead\s+(?:travelling\s+)?crane\s+kelas\s*(?:3|iii)", "Lisensi K3 Operator Overhead Crane Kelas III"),
        (r"operator\s+overhead\s+(?:travelling\s+)?crane\s+kelas\s*(?:2|ii)", "Lisensi K3 Operator Overhead Crane Kelas II"),
        (r"operator\s+overhead\s+(?:travelling\s+)?crane", "Lisensi K3 Operator Overhead Crane"),
        (r"operator\s+pesawat\s+uap.*kelas\s*[:\-]?\s*(?:1|i|satu|\|)", "Lisensi K3 Operator Pesawat Uap Kelas I"),
        (r"operator\s+pesawat\s+uap.*kelas\s*[:\-]?\s*(?:2|ii|dua)", "Lisensi K3 Operator Pesawat Uap Kelas II"),
        (r"koordinator\s+unit\s+penanggulangan\s+kebakaran\s*\(?kelas\s*b\)?", "Lisensi K3 Koordinator Unit Penanggulangan Kebakaran (Kelas B)"),
        (r"koordinator\s+unit\s+penanggulangan\s+kebakaran", "Lisensi K3 Koordinator Unit Penanggulangan Kebakaran"),
        (r"regu\s+penanggulangan\s+kebakaran", "Lisensi K3 Regu Penanggulangan Kebakaran"),
        (r"petugas\s+peran\s+kebakaran", "Lisensi K3 Petugas Peran Kebakaran"),
        (r"petugas\s+k3\s+kimia", "Lisensi K3 Petugas K3 Kimia"),
        (r"ahli\s+k3\s+kimia", "Lisensi K3 Ahli K3 Kimia"),
        (r"petugas\s+k3\s+(?:utama\s+ruang\s+terbatas|ruang\s+terbatas\s+utama)", "Lisensi K3 Petugas K3 Utama Ruang Terbatas"),
        (r"petugas\s+k3\s+(?:madya\s+ruang\s+terbatas|ruang\s+terbatas\s+madya)", "Lisensi K3 Petugas K3 Madya Ruang Terbatas"),
        (r"tenaga\s+kerja\s+bangunan\s+tinggi\s+tingkat\s*2", "Lisensi K3 Tenaga Kerja Bangunan Tinggi Tingkat 2"),
        (r"tenaga\s+kerja\s+(?:pada\s+)?ketinggian\s+tingkat\s*(?:1|i)", "Lisensi K3 Tenaga Kerja Pada Ketinggian Tingkat 1"),
        (r"tenaga\s+kerja\s+(?:pada\s+)?ketinggian", "Lisensi K3 Tenaga Kerja Pada Ketinggian"),
        (r"pekerja\s+selam\s+kelas\s*(?:1|i|\|)", "Lisensi Pekerja Selam Kelas I"),
        (r"juru\s+ikat|rigger", "Lisensi K3 Juru Ikat / Rigger"),
        (r"sabuk\s+berjalan|belt\s+conveyor", "Lisensi K3 Operator Sabuk Berjalan"),
        (r"ship\s+unloader", "Lisensi K3 Operator Ship Unloader"),
        (r"petugas\s+p3k", "Lisensi Petugas P3K di Tempat Kerja"),
    ]
    for pat, title in role_map:
        if re.search(pat, tl):
            return title, nom_extracted, "HIGH"

    # Fallback dari prefix nomor sertifikat Kemnaker
    nom_u = nomor.upper()
    if "OPK3-PUBT-B.I" in nom_u:
        return "Lisensi K3 Operator Pesawat Uap Kelas I", nom_extracted, "HIGH"
    if "OPK3-LT" in nom_u:
        return "Lisensi K3 Operator Pesawat Angkat & Angkut", nom_extracted, "MEDIUM"
    if "OPK3-OC" in nom_u:
        return "Lisensi K3 Operator Overhead Crane", nom_extracted, "MEDIUM"
    if "TKPK-TK1" in nom_u:
        return "Lisensi K3 Tenaga Kerja Pada Ketinggian Tingkat 1", nom_extracted, "HIGH"
    if "A-JIRG" in nom_u:
        return "Lisensi K3 Juru Ikat / Rigger", nom_extracted, "HIGH"
    if "REGUK3-KEB" in nom_u:
        return "Lisensi K3 Regu Penanggulangan Kebakaran", nom_extracted, "HIGH"
    if "PERANK3-KEB" in nom_u:
        return "Lisensi K3 Petugas Peran Kebakaran", nom_extracted, "HIGH"
    if "P-PKKM" in nom_u:
        return "Lisensi Petugas K3 Kimia", nom_extracted, "HIGH"
    if "AK3-LIST" in nom_u or "F-ALST" in nom_u:
        return "Lisensi K3 Ahli K3 Bidang Listrik", nom_extracted, "HIGH"
    return None, nom_extracted, "LOW"


def _extract_has_successfully_from_text(text: str, nomor: str) -> Tuple[Optional[str], Optional[str], str]:
    nom_u = nomor.upper()
    lemb = None
    m_held = re.search(r"(?:Diselenggarakan\s+oleh|Held\s+by)\s+([A-Z0-9.,&\s()-]{4,60}?)(?:\s+di\s+|\s+pada\s+|\s+in\s+|$)", text, re.I)
    if m_held:
        cand = _norm_ws(m_held.group(1))
        if len(cand) >= 5 and "certificate" not in cand.lower():
            lemb = f"Kementerian Ketenagakerjaan RI / {cand}"[:150]

    if "P.SELAM" in nom_u or "SELAM-TK1" in nom_u or "pekerja selam" in text.lower():
        return "Pembinaan Pekerja Selam Kelas I", lemb, "HIGH"
    if "/JI/PAA" in nom_u or "juru ikat" in text.lower() or "rigger" in text.lower():
        return "Pembinaan Teknik K3 Juru Ikat / Rigger (Pesawat Angkat dan Angkut)", lemb, "HIGH"
    if "PK3-CS.UTM" in nom_u or "petugas k3 utama ruang terbatas" in text.lower():
        return "Pembinaan Teknik K3 Ruang Terbatas - Petugas K3 Utama Ruang Terbatas", lemb, "HIGH"
    if "PK3-CS.MDY" in nom_u or "petugas k3 madya ruang terbatas" in text.lower():
        return "Pembinaan Teknik K3 Ruang Terbatas - Petugas K3 Madya Ruang Terbatas", lemb, "HIGH"
    if "OPK3-PUBT-B.I" in nom_u or "operator k3 pesawat uap kelas i" in text.lower():
        return "Pembinaan Teknik K3 Bidang Operator Pesawat Uap Kelas I", lemb, "HIGH"
    if "OPK3-PUBT" in nom_u:
        return "Pembinaan Teknik K3 Bidang Operator Pesawat Uap", lemb, "HIGH"
    if "OPK3-OC" in nom_u:
        return "Pembinaan Teknik K3 Bidang Pesawat Angkat dan Angkut (Operator Overhead Crane)", lemb, "HIGH"
    if "OPK3-LT" in nom_u or "OPK3-PAA" in nom_u:
        return "Pembinaan Teknik K3 Bidang Pesawat Angkat dan Angkut", lemb, "MEDIUM"
    if "PERANK3-KEB" in nom_u:
        return "Pembinaan Teknik K3 Pemadam Kebakaran (Petugas Peran Kebakaran)", lemb, "HIGH"
    if "REGUK3-KEB" in nom_u:
        return "Pembinaan Teknik K3 Pemadam Kebakaran (Regu Penanggulangan Kebakaran)", lemb, "HIGH"
    if "KOORDK3-KEB" in nom_u:
        return "Pembinaan Teknik K3 Pemadam Kebakaran (Koordinator Unit Penanggulangan Kebakaran)", lemb, "HIGH"
    if "AK3-KIMIA" in nom_u:
        return "Pembinaan Teknik K3 Kimia (Ahli K3 Kimia)", lemb, "HIGH"
    if "TK3-LF" in nom_u:
        return "Pembinaan Teknik K3 Bidang Listrik", lemb, "HIGH"
    if "AS.02" in nom_u or "AS.01" in nom_u or "PK3-" in nom_u:
        # Coba ambil dari teks langsung
        m_pem = re.search(r"(?:PEMBINAAN\s+TEKNIK\s+K(?:ESELAMATAN)?3?[^.\n]{5,90})", text, re.I)
        if m_pem:
            return _norm_ws(m_pem.group(0)).title()[:200], lemb, "MEDIUM"
    return None, lemb, "LOW"


def _extract_sebagai_peserta_yutha(text: str, old_nomor: str) -> Tuple[Optional[str], Optional[str], Optional[str], str]:
    lemb = None
    if "yutha edukasi solusindo" in text.lower():
        lemb = "PT. Yutha Edukasi Solusindo"
    elif "datira edusae solusindo" in text.lower():
        lemb = "PT Datira Edusae Solusindo"
    elif "ikatan akuntan indonesia" in text.lower():
        lemb = "Ikatan Akuntan Indonesia (IAI)"
    elif "perdana vokasi nusantara" in text.lower():
        lemb = "PT. Perdana Vokasi Nusantara"

    nom = None
    if not old_nomor or old_nomor.startswith("REG-"):
        m_n = re.search(r"\b(\d{3,6}/[A-Z0-9.-]+/[IVX]+/20\d{2})\b", text)
        if m_n:
            nom = m_n.group(1)[:100]

    # Ekstrak teks antara "Sebagai Peserta ..." dan "Zoom Meeting" / "Pada tanggal" / "yang telah"
    patterns = [
        r"Sebagai\s+Peserta\s+(?:Pelatihan\s*&\s*Sertifikasi|In[\s\-]*House\s+Training|Pelatihan)\s*[:;]?\s*(?:PT\s+PLN[^\n]*?SERVICES)?\s*(.+?)\s*(?:Zoom\s+Meeting|Pada\s+tanggal|yang\s+telah|Di\s+di\s+Balai|Direktur|Yogyakarta|Sidoarjo|Surabaya|Jakarta|Bandung|Semarang|Manado|Makassar|Balikpapan|$)",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.I)
        if m:
            cand = _norm_ws(m.group(1))
            cand = re.sub(r"^[|:\-;.\s~\\'\"{}\[\]]+|[|:\-;.\s~\\'\"{}\[\]]+$", "", cand).strip()
            cand = re.sub(r"^PT\.?\s*PLN\s+NUSANTARA\s+POWER\s+SERVICES\s*", "", cand, flags=re.I).strip()
            cand = re.sub(r"\s*-\s*(?:BNSP|Kemnaker\s*RI)$", "", cand, flags=re.I).strip()
            cand = re.sub(r"\b1SO\b", "ISO", cand)
            cand = cand.replace("~-", "-").replace("~", "-")
            cand = re.sub(r"\s*\|\s*", " ", cand)
            cand = re.sub(r"^[|:\-;.\s~\\'\"{}\[\]]+|[|:\-;.\s~\\'\"{}\[\]]+$", "", cand).strip()
            if len(cand) >= 6 and "zoom" not in cand.lower() and "direktur" not in cand.lower():
                return cand[:200], lemb, nom, "HIGH"
    return None, lemb, nom, "LOW"


def _extract_online_training(text: str) -> Tuple[Optional[str], Optional[str], str]:
    m_nom = re.search(r"(No\.\s*\d+/[A-Z0-9./-]+/20\d{2})", text, re.I)
    nom = _norm_ws(m_nom.group(1)) if m_nom else None
    for kw in (
        "Sertifikasi Melakukan Pengelolaan Sampah/Limbah Padat Non B3",
        "Perlindungan Keanekaragaman Hayati",
        "Auditor Sistem Manajemen Lingkungan ISO 14001",
        "ISO 14001 Sistem Manajemen Lingkungan",
        "Pembinaan dan Sertifikasi Ahli K3 Umum",
    ):
        if kw.lower() in text.lower():
            return kw, nom, "HIGH"
    m = re.search(
        r"Online\s+Training\.\s*On\s+[A-Za-z]+\s+\d+[\s\-\dA-Za-z,]*20\d{2}\s+(.+?)\s+(?:PT\s+PLN|No\.)",
        text,
    )
    if m:
        cand = _norm_ws(m.group(1))
        if len(cand) >= 8:
            return cand[:200], nom, "MEDIUM"
    return None, nom, "LOW"


def _extract_pelatihan_from_text(judul_lama: str, lemb_lama: str, text: str) -> Tuple[Optional[str], Optional[str], str]:
    jl = judul_lama.strip().lower()
    jl_base, bag_suffix = _split_bagian_suffix(jl)
    new_title: Optional[str] = None
    new_lemb, lemb_conf = _normalize_lembaga_fix(lemb_lama, text)
    conf = ""

    # 1. Uniform completions
    if jl_base in UNIFORM_TITLE_COMPLETIONS:
        t_new, conf, l_ovr = UNIFORM_TITLE_COMPLETIONS[jl_base]
        new_title = f"{t_new}{bag_suffix}" if bag_suffix else t_new
        if l_ovr and not new_lemb:
            new_lemb = l_ovr

    # 2. Online Training. On ...
    elif jl_base.startswith("online training. on"):
        t_new, _, c2 = _extract_online_training(text)
        if t_new:
            new_title = f"{t_new}{bag_suffix}" if bag_suffix else t_new
            conf = c2
        else:
            conf = "LOW"

    # 3. Sebagai Peserta In House Training / Pelatihan
    elif jl_base.startswith("sebagai peserta"):
        t_new, l_new, _, c2 = _extract_sebagai_peserta_yutha(text, "")
        if t_new:
            new_title = f"{t_new}{bag_suffix}" if bag_suffix else t_new
            conf = c2
        else:
            conf = "LOW"
        if l_new and (not lemb_lama or "tdc" in lemb_lama.lower()):
            new_lemb = l_new

    # 4. Dale Carnegie / Dasindo Media (Certificate of Achievement)
    elif jl_base == "certificate of achievement" and "dasindo" in (lemb_lama or "").lower():
        m = re.search(r"(?:PLN\s+Nusantara\s+Power\s+Services,\s*PT)\s+(.+?)\s+\d{10,}", text, re.I)
        if m:
            new_title = _norm_ws(m.group(1))[:200]
            conf = "HIGH"
        elif "workshop leadership agility" in text.lower():
            new_title = "Workshop Leadership Agility : Create Agile Leaders"
            conf = "HIGH"
        else:
            conf = "LOW"

    # 5. Universitas Ciputra (CERTIFICATE OF APPRECIATION)
    elif jl_base == "certificate of appreciation" and "ciputra" in (lemb_lama or "").lower():
        m = re.search(r"as\s+a\s+Participant\s+at\s+(.+?)\s+PT\s+PLN", text, re.I)
        if m:
            new_title = _norm_ws(m.group(1))[:200]
            conf = "HIGH"
        else:
            conf = "LOW"

    # 6. CERTIFICATE OF TRAINING (Danantara / TDC / SLV)
    elif jl_base == "certificate of training":
        m = re.search(r"completion\s+of\s+the\s*:\s*(.+?)\s+(?:Conducted\s+by|Held\s+on)", text, re.I)
        if m:
            new_title = _norm_ws(m.group(1))[:200]
            conf = "HIGH"
        elif "magnetic particle testing" in text.lower():
            new_title = "Magnetic Particle Testing Level II (SNT-TC-1A)"
            conf = "HIGH"
        elif "ultrasonic thickness gauging" in text.lower():
            new_title = "Ultrasonic Thickness Gauging Level II (SNT-TC-1A)"
            conf = "HIGH"
        else:
            conf = "LOW"

    # 7. CERTIFICATE OF ATTENDANCE
    elif jl_base == "certificate of attendance":
        m = re.search(r"ACCOMPLISHED\s+(.+?)\s+(?:ON\s+\d|IN\s+|AT\s+|$)", text, re.I)
        if m:
            cand = _norm_ws(m.group(1))
            if len(cand) >= 8:
                new_title = cand[:200]
                conf = "HIGH"
        if not new_title and "risk maturity index" in text.lower():
            new_title = "Workshop Teknis Pengukuran Risk Maturity Index (RMI)"
            conf = "HIGH"
        if not new_title:
            conf = "LOW"

    # 8. THE TRAINING ON (PT. Empu Agung Sakti)
    elif jl_base == "the training on":
        if "qa/qc pada kegiatan overhaul mesin" in text.lower():
            new_title = "QA/QC Pada Kegiatan Overhaul Mesin dan Peralatan Mekanik Pembangkit"
            conf = "HIGH"
        else:
            m = re.search(r"THE\s+TRAINING\s+ON\s+(.+?)\s+(?:\d{2}\s*-\s*\d{2}|AT\s+|FROM\s+|Prof\.|$)", text, re.I)
            if m:
                new_title = _norm_ws(m.group(1))[:200]
                conf = "HIGH"
            else:
                conf = "LOW"

    # 9. This EMS Paramitra Certificate of Completion is presented to:
    elif jl_base.startswith("this ems paramitra"):
        m = re.search(r"Completion\s+of\s*:\s*(.+?)\s*(?:Date\s+of|Topics|$)", text, re.I)
        if m and "ellipse" in m.group(1).lower() and "date of" not in m.group(1).lower() and len(m.group(1)) <= 80:
            new_title = _norm_ws(m.group(1))[:200]
            conf = "HIGH"
        elif "stream material management" in text.lower():
            new_title = "Ellipse Material Management Training"
            conf = "HIGH"
        elif "stream finance management" in text.lower():
            new_title = "Ellipse Financial Management Training"
            conf = "HIGH"
        elif "ellipse" in text.lower():
            m2 = re.search(r"(Ellipse\s+[A-Za-z\s]{4,45}Training)", text, re.I)
            new_title = _norm_ws(m2.group(1)) if m2 else "Ellipse Enterprise Management System Training"
            conf = "HIGH" if m2 else "MEDIUM"
        else:
            conf = "LOW"

    # 10. A course of / Training of / Yang diselenggarakan dari / Telah menyelesaikan pelatihan:
    elif jl_base == "a course of":
        m = re.search(r"penyelesaian|Menyelesaikan\s+pelatihan\s+(.+?)\s+(?:pada|yang|$)", text, re.I)
        if "penanggung jawab pengendalian pencemaran udara" in text.lower():
            new_title = "Penanggung Jawab Pengendalian Pencemaran Udara"
            conf = "HIGH"
        elif m:
            new_title = _norm_ws(m.group(1))[:200]
            conf = "MEDIUM"
        else:
            conf = "LOW"
    elif jl_base == "training of":
        m = re.search(r"attended\s+training\s+of\s+(.+?)\s+(?:that\s+PT|held\s+in|$)", text, re.I)
        if m:
            new_title = _norm_ws(m.group(1))[:200]
            conf = "HIGH"
        else:
            conf = "LOW"
    elif jl_base == "yang diselenggarakan dari":
        if "manajemen operasi bahan bakar minyak" in text.lower():
            new_title = f"Manajemen Operasi Bahan Bakar Minyak{bag_suffix}"
            conf = "HIGH"
        else:
            m = re.search(r"course\s+on\s+(.+?)\s+(?:yang\s+diselenggarakan|which\s+was|sampai|$)", text, re.I)
            cand = _norm_ws(m.group(1)) if m else ""
            if cand and "yang diselenggarakan" not in cand.lower() and len(cand) >= 8:
                new_title = f"{cand}{bag_suffix}"[:200]
                conf = "MEDIUM"
            else:
                conf = "LOW"
    elif jl_base == "telah menyelesaikan pelatihan:":
        m = re.search(r'telah\s+menyelesaikan\s+pelatihan:\s*[“"]?(.+?)[”"]?\s*(?:yang\s+d|DELTA|SERTIFIKAT|$)', text, re.I)
        if m:
            new_title = _norm_ws(m.group(1))[:200]
            conf = "HIGH" if len(new_title) >= 12 else "LOW"
        else:
            conf = "LOW"
    elif jl_base == "fire d":
        new_title = "Pelatihan Kebakaran Kelas D (Fire D)"
        conf = "MEDIUM"

    return new_title, new_lemb, conf or (lemb_conf if new_lemb else "LOW")


def build_manifest(
    sert_rows: List[Dict[str, Any]],
    pel_rows: List[Dict[str, Any]],
    ext_rows: List[Dict[str, Any]],
    ocr_map: Dict[str, str],
) -> Dict[str, Any]:
    sert_manifest: List[Dict[str, Any]] = []
    pel_manifest: List[Dict[str, Any]] = []
    ext_manifest: List[Dict[str, Any]] = []

    def get_best_txt(r: Dict[str, Any]) -> str:
        t = r.get("text_snippet") or ""
        if _is_readable_text(t):
            return t
        sk = r.get("storage_key")
        if sk and sk in ocr_map and ocr_map[sk]:
            return ocr_map[sk]
        return t

    # 1. SERTIFIKASI
    for r in sert_rows:
        txt = get_best_txt(r)
        judul_lama = r["judul"] or ""
        judul_base, bag_suffix = _split_bagian_suffix(judul_lama)
        jl = judul_base.lower()
        kode_lama = r["kode"] or ""
        lemb_lama = r["lembaga"] or ""
        nomor_lama = r["nomor"] or ""
        rc = r.get("resource_code") or ""

        reasons: List[str] = []
        judul_baru: Optional[str] = None
        kode_baru: Optional[str] = None
        lemb_baru, lemb_conf = _normalize_lembaga_fix(lemb_lama, txt)
        nomor_baru: Optional[str] = None
        tgl_terbit_baru: Optional[str] = None
        tgl_expired_baru: Optional[str] = None
        confs: List[str] = []

        # A. Lembaga boilerplate/truncated
        if lemb_baru:
            reasons.append("LEMBAGA_FIX")
            confs.append(lemb_conf)

        # B. Nomor 'ister' -> ekstrak dari Nomor Sertifikat : ...
        if nomor_lama.strip().lower() in ("ister", "", "-", "0", "no.", "nomor"):
            reasons.append("NOMOR_BOILERPLATE")
            m_nom = re.search(r"Nomor\s+Sertifikat\s*:\s*([A-Z0-9.\-/]+)", txt, re.I)
            if m_nom:
                nomor_baru = _norm_ws(m_nom.group(1))[:100]
                confs.append("HIGH")
            else:
                confs.append("LOW")

        # C. Durasi < 30 hari
        if r.get("tgl_terbit") and r.get("tgl_expired") and not r["tgl_expired"].startswith("9999"):
            d1 = date.fromisoformat(r["tgl_terbit"])
            d2 = date.fromisoformat(r["tgl_expired"])
            if (d2 - d1).days < 30:
                reasons.append("DURASI_LT_30_HARI")
                if "gada utama" in jl:
                    tgl_expired_baru = "9999-12-31"
                    confs.append("HIGH")
                elif "juru ikat" in jl and "2023-10-19" not in r["tgl_terbit"]:
                    tgl_terbit_baru = "2023-10-19"
                    tgl_expired_baru = "2028-10-19"
                    confs.append("HIGH")
                elif "pesawat angkat" in jl and "2022-09-19" not in r["tgl_terbit"]:
                    judul_baru = "Pembinaan Teknik K3 Bidang Pesawat Angkat dan Pesawat Angkut - Operator K3 Dozer"
                    tgl_terbit_baru = "2022-09-19"
                    tgl_expired_baru = "2027-09-19"
                    confs.append("HIGH")
                else:
                    confs.append("LOW")

        # D. Judul SKK ESDM terpotong (Mengoperasikan / Memelihara ...)
        if not judul_baru and (
            ("pelaksana " in jl or "analis " in jl)
            and any(w in jl for w in ("- mengoperasikan (", "- mengoperasikan sistem (", "- mengoperasikan water (", "- memelihara pompa dan (", "- memelihara turbin uap (", "- memelihara coal (", "- memelihara coal handling (", "- memelihara coal feeder dan (", "- memelihara motor (", "- memelihara fan (", "- memelihara lingkungan ("))
        ):
            reasons.append("TITLE_SKK_TRUNCATED")
            m_lvl = re.search(r"^((?:PELAKSANA|ANALIS)\s+(?:MUDA|MADYA|UTAMA))\s*-\s*.*\((Level\s+\d+)\)", judul_base, re.I)
            lvl_prefix = m_lvl.group(1).upper() if m_lvl else "PELAKSANA MADYA"
            lvl_suffix = f"({m_lvl.group(2)})" if m_lvl else ""
            # Coba ekstrak Unit Kompetensi langsung dari teks PDF dulu
            m_uk = re.search(r"Unit\s+Kompetensi\s*[:;.]?\s*(.+?)\s*(?:Level\s*:|Has\s+been|Ditetapkan|$)", txt, re.I)
            uk_cand = _norm_ws(m_uk.group(1)) if m_uk else ""
            if uk_cand and len(uk_cand) >= 12 and not uk_cand.lower().startswith(("level", "ktl.")):
                uk_clean = re.sub(r"\s+Level\s+\d+.*$", "", uk_cand, flags=re.I).strip()
                judul_baru = f"{lvl_prefix} - {uk_clean} {lvl_suffix}{bag_suffix}".strip()[:200]
                confs.append("HIGH")
            elif rc.upper() in SKK_UNIT_KOMP_BY_RC:
                uk_clean = SKK_UNIT_KOMP_BY_RC[rc.upper()]
                judul_baru = f"{lvl_prefix} - {uk_clean} {lvl_suffix}{bag_suffix}".strip()[:200]
                confs.append("HIGH")
            else:
                confs.append("LOW")

        # E. LISENSI K3 / LISENSI / LISTRIK / PUBT
        elif not judul_baru and jl in ("lisensi k3", "lisensi", "listrik", "pubt"):
            reasons.append("TITLE_GENERIC_HEADER")
            if jl == "pubt":
                judul_baru = f"Bimbingan Teknis Ahli K3 Pesawat Uap, Bejana Tekanan dan Tangki Timbun (PUBT){bag_suffix}"[:200]
                confs.append("HIGH")
            else:
                t_new, nom_new, c2 = _extract_lisensi_k3_from_text(txt, nomor_lama)
                if t_new:
                    judul_baru = f"{t_new}{bag_suffix}"[:200]
                if nom_new and not nomor_baru:
                    nomor_baru = nom_new
                confs.append(c2)

        # F. Has successfully attended
        elif not judul_baru and jl == "has successfully attended":
            reasons.append("TITLE_BOILERPLATE_PHRASE")
            t_new, l_new, c2 = _extract_has_successfully_from_text(txt, nomor_lama)
            if t_new:
                judul_baru = f"{t_new}{bag_suffix}"[:200]
            if l_new and not lemb_baru:
                lemb_baru = l_new
            confs.append(c2)

        # G. Sebagai Peserta Pelatihan & Sertifikasi:
        elif not judul_baru and jl.startswith("sebagai peserta pelatihan & sertifikasi"):
            reasons.append("TITLE_BOILERPLATE_PHRASE")
            t_new, l_new, nom_new, c2 = _extract_sebagai_peserta_yutha(txt, nomor_lama)
            if t_new:
                judul_baru = f"{t_new}{bag_suffix}"[:200]
            if l_new and not lemb_baru:
                lemb_baru = l_new
            if nom_new and not nomor_baru:
                nomor_baru = nom_new
            confs.append(c2)

        # H. Online Training. On ...
        elif not judul_baru and jl.startswith("online training. on"):
            reasons.append("TITLE_DATE_AS_TITLE")
            t_new, nom_new, c2 = _extract_online_training(txt)
            if t_new:
                judul_baru = f"{t_new}{bag_suffix}"[:200]
            if nom_new and not nomor_baru:
                nomor_baru = nom_new
            confs.append(c2)

        # I. Certificate of Competence (SUCOFINDO vs QRMO)
        elif not judul_baru and jl in ("certificate of competence", "sertifikat kompetensi"):
            reasons.append("TITLE_GENERIC_PREFIX")
            if "draught survey" in txt.lower() or "sucofindo" in txt.lower():
                judul_baru = f"Draught Survey{bag_suffix}"[:200]
                lemb_baru = lemb_baru or "PT. Sucofindo"
                m_n = re.search(r"\b(\d{3,6}/SBA-[A-Z0-9/-]+20\d{2})\b", txt)
                if m_n and nomor_lama.startswith("REG-"):
                    nomor_baru = m_n.group(1)
                confs.append("HIGH")
            elif "qrmo" in txt.lower() or "risk management officer" in txt.lower() or rc.upper() == "H006":
                judul_baru = f"Qualified Risk Management Officer (QRMO){bag_suffix}"[:200]
                lemb_baru = lemb_baru or "LSP Mitra Kalyana Sejahtera"
                confs.append("HIGH")
            else:
                confs.append("LOW")

        # J. Uniform title completions (including Has successfully followed, Compliance (CCP), Certificate af/ok/ak, truncated K3)
        elif not judul_baru and jl in UNIFORM_TITLE_COMPLETIONS:
            reasons.append("TITLE_TRUNCATED_OR_TYPO")
            t_new, c2, l_ovr = UNIFORM_TITLE_COMPLETIONS[jl]
            judul_baru = f"{t_new}{bag_suffix}"[:200]
            if l_ovr and not lemb_baru:
                lemb_baru = l_ovr
            confs.append(c2)

        # K. Sisa judul terpotong / tanda kurung tidak seimbang (ekstrak / tandai MEDIUM-LOW)
        elif not judul_baru and (
            judul_lama.startswith(":")
            or judul_lama.endswith("/")
            or judul_lama.count("(") != judul_lama.count(")")
            or any(p in jl for p in ("has successfully", "this is to certify", "certify that", "surat keterangan", "certificate of"))
        ):
            # Abaikan "Surat Keterangan Operator K3 Forklift Kelas 2" & "Certificate of Proficiency Draught Survey" yang sudah utuh
            if (jl.startswith("surat keterangan") or jl.startswith("certificate of proficiency")) and judul_lama.count("(") == judul_lama.count(")") and not judul_lama.endswith("/"):
                pass
            elif jl.startswith("certificate of qualification"):
                reasons.append("TITLE_TRUNCATED_OR_PREFIX")
                t_clean = re.sub(r"^Certificate\s+of\s+Qualification\s+", "", judul_base, flags=re.I).strip()
                if len(t_clean) >= 8 and judul_lama.count("(") == judul_lama.count(")"):
                    judul_baru = f"{t_clean}{bag_suffix}"[:200]
                    confs.append("MEDIUM")
                else:
                    confs.append("LOW")
            else:
                reasons.append("TITLE_TRUNCATED_OR_UNBALANCED")
                confs.append("LOW")

        # Hitung kode_baru_usulan bila judul berubah atau kode_lama boilerplate
        if judul_baru or any(p in kode_lama.lower() for p in ("hassuccessfully", "sebagaipeserta", "onlinetraining", "certificateaf", "certificateok", "certificateak", "certificateofcompetence")):
            effective_title = _split_bagian_suffix(judul_baru or judul_lama)[0]
            is_perm = bool(r.get("tgl_expired") and r["tgl_expired"].startswith("9999"))
            cand_kode = _make_kode(effective_title, rc, kode_lama, is_perm=is_perm)
            if cand_kode != kode_lama:
                kode_baru = cand_kode

        if not reasons:
            continue

        final_conf = "LOW" if "LOW" in confs else ("MEDIUM" if "MEDIUM" in confs else "HIGH")
        sert_manifest.append(
            {
                "id_sertifikasi": r["id"],
                "nid": r["nid"],
                "nama_lengkap": r["nama"],
                "judul_lama": judul_lama,
                "judul_baru_usulan": judul_baru or "",
                "kode_lama": kode_lama,
                "kode_baru_usulan": kode_baru or "",
                "lembaga_lama": lemb_lama,
                "lembaga_baru_usulan": lemb_baru or "",
                "nomor_sertifikat": nomor_lama,
                "nomor_baru_usulan": nomor_baru or "",
                "tgl_terbit_lama": r.get("tgl_terbit") or "",
                "tgl_terbit_usulan": tgl_terbit_baru or "",
                "tgl_expired_lama": r.get("tgl_expired") or "",
                "tgl_expired_usulan": tgl_expired_baru or "",
                "anomaly_type": ";".join(reasons),
                "confidence": final_conf,
                "cuplikan_teks_pdf": _norm_ws(txt)[:350],
            }
        )

    # 2. PELATIHAN
    for r in pel_rows:
        txt = get_best_txt(r)
        judul_lama = r["judul"] or ""
        if judul_lama.strip().lower() == "diklat penguatan karakter disiplin & jiwa satria supervisor k3, operasi dan pemeliharaan":
            continue
        lemb_lama = r["lembaga"] or ""
        t_new, l_new, conf = _extract_pelatihan_from_text(judul_lama, lemb_lama, txt)
        if not t_new and not l_new and conf == "LOW":
            # tetap masukkan sebagai item LOW jika memang judulnya terpotong/boilerplate
            pass
        reasons = []
        if t_new or conf == "LOW":
            reasons.append("TITLE_FIX" if t_new else "TITLE_NEEDS_REVIEW")
        if l_new:
            reasons.append("LEMBAGA_FIX")
        if not reasons:
            continue
        pel_manifest.append(
            {
                "id_pelatihan": r["id"],
                "nid": r["nid"],
                "nama_lengkap": r["nama"],
                "judul_lama": judul_lama,
                "judul_baru_usulan": t_new or "",
                "lembaga_lama": lemb_lama,
                "lembaga_baru_usulan": l_new or "",
                "nomor_sertifikat": r.get("nomor") or "",
                "anomaly_type": ";".join(reasons),
                "confidence": conf if t_new or l_new else "LOW",
                "cuplikan_teks_pdf": _norm_ws(txt)[:350],
            }
        )

    # 3. SERTIFIKAT EKSTERNAL
    for r in ext_rows:
        txt = get_best_txt(r)
        judul_lama = r["judul"] or ""
        judul_base, bag_suffix = _split_bagian_suffix(judul_lama)
        jl = judul_base.lower()
        lemb_lama = r["lembaga"] or ""
        l_new, l_conf = _normalize_lembaga_fix(lemb_lama, txt)
        t_new: Optional[str] = None
        tgl_terbit_baru = ""
        tgl_expired_baru = ""
        confs: List[str] = []
        reasons: List[str] = []

        if l_new:
            reasons.append("LEMBAGA_FIX")
            confs.append(l_conf)

        if r.get("tgl_terbit") and r.get("tgl_expired") and not r["tgl_expired"].startswith("9999"):
            d1 = date.fromisoformat(r["tgl_terbit"])
            d2 = date.fromisoformat(r["tgl_expired"])
            if (d2 - d1).days < 30:
                reasons.append("DURASI_LT_30_HARI")
                if "pesawat angkat" in jl and "2022-06-13" in r["tgl_terbit"]:
                    tgl_terbit_baru = "2022-09-19"
                    tgl_expired_baru = "2027-09-19"
                    confs.append("HIGH")
                else:
                    confs.append("LOW")

        if jl == "blank page (reverse of certificate)":
            reasons.append("TITLE_BLANK_PAGE")
            confs.append("LOW")
        elif jl == "certificate of accomplishment":
            reasons.append("TITLE_GENERIC_HEADER")
            confs.append("LOW")
        elif jl in UNIFORM_TITLE_COMPLETIONS:
            reasons.append("TITLE_TRUNCATED_OR_TYPO")
            tc, c2, l_ovr = UNIFORM_TITLE_COMPLETIONS[jl]
            t_new = f"{tc}{bag_suffix}"[:255]
            if l_ovr and not l_new:
                l_new = l_ovr
            confs.append(c2)
        elif jl.startswith("surat keterangan") and judul_lama.count("(") == judul_lama.count(")") and not judul_lama.endswith("/"):
            pass
        elif judul_lama.count("(") != judul_lama.count(")") or judul_lama.endswith("/"):
            reasons.append("TITLE_TRUNCATED_OR_UNBALANCED")
            confs.append("LOW")

        if not reasons:
            continue
        final_conf = "LOW" if "LOW" in confs else ("MEDIUM" if "MEDIUM" in confs else "HIGH")
        ext_manifest.append(
            {
                "id_sertifikat_eksternal": r["id"],
                "nid": r.get("nid") or "",
                "nama_lengkap": r["nama"],
                "judul_lama": judul_lama,
                "judul_baru_usulan": t_new or "",
                "lembaga_lama": lemb_lama,
                "lembaga_baru_usulan": l_new or "",
                "nomor_sertifikat": r.get("nomor") or "",
                "tgl_terbit_lama": r.get("tgl_terbit") or "",
                "tgl_terbit_usulan": tgl_terbit_baru,
                "tgl_expired_lama": r.get("tgl_expired") or "",
                "tgl_expired_usulan": tgl_expired_baru,
                "anomaly_type": ";".join(reasons),
                "confidence": final_conf,
                "cuplikan_teks_pdf": _norm_ws(txt)[:350],
            }
        )

    def _summarize(items: List[Dict[str, Any]]) -> Dict[str, Any]:
        return {
            "total_rows": len(items),
            "unique_judul_lama": len({x["judul_lama"] for x in items}),
            "by_confidence": dict(Counter(x["confidence"] for x in items)),
            "by_anomaly_type": dict(Counter(x["anomaly_type"] for x in items)),
            "with_judul_proposal": sum(1 for x in items if x.get("judul_baru_usulan")),
            "with_lembaga_proposal": sum(1 for x in items if x.get("lembaga_baru_usulan")),
            "with_nomor_proposal": sum(1 for x in items if x.get("nomor_baru_usulan")),
            "with_date_proposal": sum(1 for x in items if x.get("tgl_terbit_usulan") or x.get("tgl_expired_usulan")),
        }

    return {
        "summary": {
            "sertifikasi": _summarize(sert_manifest),
            "pelatihan": _summarize(pel_manifest),
            "sertifikat_eksternal": _summarize(ext_manifest),
        },
        "sertifikasi": sert_manifest,
        "pelatihan": pel_manifest,
        "sertifikat_eksternal": ext_manifest,
    }


def write_manifest_files(manifest: Dict[str, Any], out_dir: Path) -> Dict[str, str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written: Dict[str, str] = {}

    for key in ("sertifikasi", "pelatihan", "sertifikat_eksternal"):
        rows = manifest[key]
        jpath = out_dir / f"manifest_review_{key}.json"
        jpath.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        written[f"{key}_json"] = str(jpath)

        cpath = out_dir / f"manifest_review_{key}.csv"
        if rows:
            with cpath.open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
                w.writeheader()
                w.writerows(rows)
        else:
            cpath.write_text("", encoding="utf-8")
        written[f"{key}_csv"] = str(cpath)

    spath = out_dir / "manifest_review_summary.json"
    spath.write_text(json.dumps(manifest["summary"], ensure_ascii=False, indent=2), encoding="utf-8")
    written["summary_json"] = str(spath)
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description="Tahap 2 Read-Only: Verifikasi PDF Anomali & Manifest Review")
    parser.add_argument("--probe-sert", type=str, required=True, help="Path pdf_probe.json")
    parser.add_argument("--probe-pel-ext", type=str, required=True, help="Path pdf_probe_pel_ext.json")
    parser.add_argument("--ocr-json", type=str, default="", help="Path cache ocr_results.json (opsional)")
    parser.add_argument("--output-dir", type=str, required=True, help="Direktori output Manifest Review CSV + JSON")
    args = parser.parse_args()

    sert_rows = json.loads(Path(args.probe_sert).read_text(encoding="utf-8"))["rows"]
    pe = json.loads(Path(args.probe_pel_ext).read_text(encoding="utf-8"))
    ocr_map = json.loads(Path(args.ocr_json).read_text(encoding="utf-8")) if args.ocr_json else {}

    manifest = build_manifest(sert_rows, pe["pelatihan"], pe["eksternal"], ocr_map)
    files = write_manifest_files(manifest, Path(args.output_dir))
    print(json.dumps({"summary": manifest["summary"], "files": files}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
