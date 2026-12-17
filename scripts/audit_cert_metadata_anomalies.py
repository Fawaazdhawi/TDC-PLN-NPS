# ============================================================================
# KATEGORI        : CLI FORENSIK READ-ONLY - AUDIT ANOMALI METADATA SERTIFIKAT
# FUNGSI          : Memindai anomali judul, kode master, lembaga/penyelenggara,
#                   tanggal/durasi, dan nomor sertifikat pada tabel sertifikasi,
#                   pelatihan, sertifikat_eksternal, riwayat, & master jenis.
# CARI            : [CARI: audit anomali sertifikat, judul boilerplate, semantic sweep]
# TITIK UBAH UTAMA: run_audit, classify_title_anomalies, classify_lembaga_anomalies
# ============================================================================

"""
Skrip Forensik Read-Only (0 mutasi DB) untuk mengaudit anomali judul & metadata
pada:
1. `sertifikasi` (+ `master_jenis_sertifikasi` & `pegawai`)
2. `pelatihan` (+ `pegawai`)
3. `sertifikat_eksternal`
4. `riwayat_sertifikasi` (ringkasan tambahan)

Penggunaan:
    python scripts/audit_cert_metadata_anomalies.py --output-dir /tmp/audit_out
    python scripts/audit_cert_metadata_anomalies.py --stdout-json
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


BOILERPLATE_SUBSTRINGS = (
    "has successfully",
    "successfully followed",
    "successfully completed",
    "successfully attended",
    "completed succesfully",
    "has completed",
    "has attended",
    "has participated",
    "has well participate",
    "attended a training",
    "this is to certify",
    "certify that",
    "hereby certifies",
    "hereby certify",
    "awarded to",
    "presented to",
    "is awarded",
    "conferred upon",
    "in recognition of",
    "menerangkan bahwa",
    "diberikan kepada",
    "menyatakan bahwa",
    "telah mengikuti",
    "telah lulus",
    "telah menyelesaikan",
    "surat keterangan",
    "piagam penghargaan",
    "place, date of birth",
    "tempat, tanggal lahir",
    "date of birth",
    "tanggal lahir",
    "sertifikat ini diberikan",
    "certificate is presented",
    "certificate is awarded",
    "to certify that",
    "dengan ini menyatakan",
    "bahwa yang bersangkutan",
    "berhak menyandang",
    "sebagai peserta",
    "pada tanggal",
    "yang diselenggarakan",
    "dilaksanakan di",
    "blank page",
    "reverse of certificate",
)

GENERIC_EXACT_TITLES = {
    "sertifikat",
    "certificate",
    "sertifikasi",
    "certification",
    "training",
    "pelatihan",
    "diklat",
    "pembelajaran",
    "pengoperasian",
    "unknown",
    "untitled",
    "-",
    "--",
    "n/a",
    "na",
    "none",
    "null",
    "skp",
    "lisensi",
    "lisensi k3",
    "license",
    "listrik",
    "internet",
    "kartu",
    "card",
    "lampiran",
    "dokumen",
    "document",
    "isi",
    "cover",
    "log book",
    "logbook",
    "no title",
    "tanpa judul",
    "kompetensi",
    "keahlian",
    "keterampilan",
    "peserta",
    "lulus",
    "kompeten",
    "the training on",
    "a course of",
    "training of",
    "& training",
    "fire d",
    "compliance (ccp)",
    "menetapkan hasil (level 5)",
    "pe p pd p p)",
    "meilan agustin",
    "akbar hilman",
}

GENERIC_PREFIX_ONLY = (
    "certificate of",
    "sertifikat of",
    "sertifikat kompetensi",
    "certificate of competence",
    "certificate af competence",
    "certificate ok competence",
    "certificate ak competence",
    "certificate of competency",
    "certificate of completion",
    "certificate of attendance",
    "certificate of participation",
    "certificate of achievement",
    "certificate of appreciation",
    "certificate of accomplishment",
    "certificate of training",
    "surat keterangan",
)

TRAILING_TRUNCATED_WORDS = {
    "DAN",
    "OF",
    "YANG",
    "THE",
    "DI",
    "&",
    "FOR",
    "IN",
    "AT",
    "TO",
    "WITH",
    "KEPADA",
    "UNTUK",
    "DALAM",
    "TENTANG",
    "SEBAGAI",
    "KE",
    "DARI",
    "ATAU",
    "AND",
    "OR",
    "BY",
    "AN",
    "NO",
    "NO.",
    "NOMOR",
    "PT",
    "PT.",
    "CV",
    "TEMPAT",
    "PESAWAT",
    "PENANGGULANGAN",
    "KESELAMATAN",
    "KESEHATAN",
    "KETENAGAKERJAAN",
    "PENGENDALIAN",
    "PENCEMARAN",
    "PEMELIHARAAN",
}

BOILERPLATE_NOMOR = {
    "",
    "-",
    "--",
    "0",
    "00",
    "no",
    "no.",
    "nomor",
    "ister",
    "n/a",
    "na",
    "none",
    "null",
    "unknown",
    "/",
}


def _norm_ws(val: Optional[str]) -> str:
    return re.sub(r"\s+", " ", str(val or "")).strip()


def _has_unbalanced_parens(text: str) -> bool:
    stack = 0
    for ch in text:
        if ch == "(":
            stack += 1
        elif ch == ")":
            stack -= 1
            if stack < 0:
                return True
    return stack != 0


def classify_title_anomalies(
    judul: Optional[str],
    *,
    holder_name: Optional[str] = None,
    nomor: Optional[str] = None,
    kode_sertifikasi: Optional[str] = None,
) -> List[str]:
    reasons: List[str] = []
    t = _norm_ws(judul)
    tl = t.lower()

    if not t:
        return ["TITLE_EMPTY"]

    tl_base = re.sub(r"\s+bagian\s+\d+$", "", tl).strip()

    if len(t) < 5:
        reasons.append("TITLE_TOO_SHORT")
    elif len(t) > 140:
        reasons.append("TITLE_TOO_LONG")

    if not re.search(r"[A-Za-z]", t):
        reasons.append("TITLE_NO_LETTERS")

    if tl in GENERIC_EXACT_TITLES or tl_base in GENERIC_EXACT_TITLES:
        reasons.append("TITLE_GENERIC_EXACT")

    if (
        tl in GENERIC_PREFIX_ONLY
        or tl_base in GENERIC_PREFIX_ONLY
        or re.fullmatch(r"(certificate of|sertifikat)\s*[:\-]?", tl_base)
    ):
        reasons.append("TITLE_GENERIC_PREFIX")

    if re.match(r"^(?:online\s+training\.?\s+on|training\.?\s+on)\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|\d)", tl_base):
        reasons.append("TITLE_DATE_AS_TITLE")

    for phrase in BOILERPLATE_SUBSTRINGS:
        if phrase in tl:
            reasons.append("TITLE_BOILERPLATE_PHRASE")
            break

    # Cek kata terakhir terpotong (abaikan akhiran disambiguasi "Bagian N")
    t_base = re.sub(r"\s+Bagian\s+\d+$", "", t, flags=re.I).strip()
    tokens = re.findall(r"[A-Za-z0-9.&]+", t_base.upper())
    if tokens and tokens[-1] in TRAILING_TRUNCATED_WORDS and len(t_base) > 10:
        reasons.append("TITLE_TRAILING_STOPWORD")
    elif re.search(r"\b(?:training|workshop|seminar|course|pelatihan)\s+on$", t_base, re.I):
        reasons.append("TITLE_TRAILING_STOPWORD")

    if t[0] in ",.;:)]}/\\" or t[-1] in "([{/,;":
        reasons.append("TITLE_BROKEN_PUNCTUATION")

    if _has_unbalanced_parens(t):
        reasons.append("TITLE_UNBALANCED_PARENS")

    if re.search(r"(?:^|\s)(?:no\.?|nomor|reg\.?)\s*[:\-]?\s*$", tl):
        reasons.append("TITLE_NUMBER_LABEL")

    if re.search(r"\b(?:page|halaman|hal\.?)\s+\d+", tl):
        reasons.append("TITLE_PAGE_ARTIFACT")

    # Sama dengan nama pemegang
    hn = _norm_ws(holder_name).lower()
    if hn and len(hn) >= 4 and tl == hn:
        reasons.append("TITLE_EQUALS_HOLDER_NAME")

    # Sama dengan nomor sertifikat
    nm = _norm_ws(nomor).lower()
    if nm and len(nm) >= 3 and tl == nm:
        reasons.append("TITLE_EQUALS_NOMOR")

    # Kode master sampah (mis. SKT-HASSUCCESSFULLY...)
    if kode_sertifikasi:
        kl = kode_sertifikasi.strip().lower()
        for p in (
            "hassuccessfully",
            "successfully",
            "thisistocertify",
            "certifythat",
            "herebycertif",
            "awardedto",
            "presentedto",
            "menerangkanbahwa",
            "diberikankepada",
            "menyatakanbahwa",
            "telahmengikuti",
            "suratketerangan",
            "certificateof",
            "unknown",
            "untitled",
        ):
            if p in kl:
                reasons.append("KODE_MASTER_BOILERPLATE")
                break

    # Mojibake / replacement char
    if "\ufffd" in t or re.search(r"[\x00-\x1f]", str(judul or "")):
        reasons.append("TITLE_CONTROL_OR_MOJIBAKE")

    return sorted(set(reasons))


def classify_lembaga_anomalies(lembaga: Optional[str], *, max_col_len: int = 150) -> List[str]:
    reasons: List[str] = []
    val = _norm_ws(lembaga)
    if not val:
        return ["LEMBAGA_EMPTY"]

    vl = val.lower()
    if vl in GENERIC_EXACT_TITLES or len(val) < 3:
        reasons.append("LEMBAGA_GENERIC_OR_SHORT")

    if not re.search(r"[A-Za-z]", val):
        reasons.append("LEMBAGA_NO_LETTERS")

    tokens = re.findall(r"[A-Za-z0-9.&]+", val.upper())
    if tokens and tokens[-1] in TRAILING_TRUNCATED_WORDS:
        reasons.append("LEMBAGA_TRUNCATED_STOPWORD")

    if len(val) >= max_col_len - 2:
        reasons.append("LEMBAGA_NEAR_COL_LIMIT")

    if val.endswith((",", "-", "(", "/", "&")):
        reasons.append("LEMBAGA_TRAILING_PUNCTUATION")

    if _has_unbalanced_parens(val):
        reasons.append("LEMBAGA_UNBALANCED_PARENS")

    for phrase in BOILERPLATE_SUBSTRINGS:
        if phrase in vl:
            reasons.append("LEMBAGA_BOILERPLATE")
            break

    return sorted(set(reasons))


def classify_nomor_anomalies(nomor: Optional[str]) -> List[str]:
    val = _norm_ws(nomor)
    vl = val.lower()
    if vl in BOILERPLATE_NOMOR:
        return ["NOMOR_EMPTY_OR_BOILERPLATE"]
    if len(val) < 3:
        return ["NOMOR_TOO_SHORT"]
    if re.fullmatch(r"[\W_]+", val):
        return ["NOMOR_SYMBOLS_ONLY"]
    if vl.startswith(("ext-mig-", "auto-")):
        return ["NOMOR_SYNTHETIC_PREFIX"]
    return []


def _date_anomalies_sertifikasi(
    tgl_terbit: Optional[date],
    tgl_expired: Optional[date],
    tahun_sertifikasi: Optional[int],
    is_perm: bool,
) -> List[str]:
    reasons: List[str] = []
    if tgl_terbit is None:
        reasons.append("TGL_TERBIT_NULL")
    else:
        if tahun_sertifikasi is not None and int(tahun_sertifikasi) != int(tgl_terbit.year):
            reasons.append("TAHUN_NE_TGL_TERBIT_YEAR")
        if tgl_terbit.year < 1995 or tgl_terbit.year > 2027:
            reasons.append("TGL_TERBIT_OUT_OF_RANGE")

    if not is_perm:
        if tgl_expired is None:
            reasons.append("TGL_EXPIRED_NULL_NONPERM")
        elif tgl_terbit is not None:
            if tgl_terbit > tgl_expired:
                reasons.append("TGL_TERBIT_GT_EXPIRED")
            else:
                dur = (tgl_expired - tgl_terbit).days
                if dur < 30:
                    reasons.append("DURASI_LT_30_HARI")
                elif dur > 3660:
                    reasons.append("DURASI_GT_10_TAHUN")
    return reasons


def run_audit(db) -> Dict[str, Any]:
    from models import (
        MasterJenisSertifikasi,
        Pegawai,
        Pelatihan,
        RiwayatSertifikasi,
        Sertifikasi,
        SertifikatEksternal,
    )

    # 1. SERTIFIKASI AKTIF (pegawai aktif + sertifikasi aktif)
    sert_rows = (
        db.query(
            Sertifikasi.id_sertifikasi,
            Sertifikasi.id_pegawai,
            Pegawai.nid,
            Pegawai.nama_lengkap,
            Sertifikasi.judul_sertifikasi,
            Sertifikasi.nomor_sertifikat,
            Sertifikasi.tahun_sertifikasi,
            Sertifikasi.tgl_terbit,
            Sertifikasi.tgl_expired,
            Sertifikasi.id_dokumen,
            Sertifikasi.subfolder_ftp,
            Sertifikasi.resource_code,
            Sertifikasi.level_skp,
            Sertifikasi.peran_skp,
            Sertifikasi.institute_code,
            MasterJenisSertifikasi.id_jenis_sertifikasi,
            MasterJenisSertifikasi.kode_sertifikasi,
            MasterJenisSertifikasi.nama_sertifikasi,
            MasterJenisSertifikasi.lembaga_penerbit,
            MasterJenisSertifikasi.masa_berlaku_tahun,
        )
        .join(Pegawai, Pegawai.id_pegawai == Sertifikasi.id_pegawai)
        .join(MasterJenisSertifikasi, MasterJenisSertifikasi.id_jenis_sertifikasi == Sertifikasi.id_jenis_sertifikasi)
        .filter(Sertifikasi.deleted_at.is_(None), Pegawai.deleted_at.is_(None))
        .all()
    )

    sert_title_clusters: Dict[str, Dict[str, Any]] = {}
    sert_anomaly_counts: Counter = Counter()
    sert_anomalies: List[Dict[str, Any]] = []
    sert_lembaga_clusters: Dict[str, Dict[str, Any]] = {}

    for r in sert_rows:
        is_perm = (int(r.masa_berlaku_tahun or 0) == 0) or (r.tgl_expired is not None and r.tgl_expired.year >= 9999)
        t_reasons = classify_title_anomalies(
            r.judul_sertifikasi,
            holder_name=r.nama_lengkap,
            nomor=r.nomor_sertifikat,
            kode_sertifikasi=r.kode_sertifikasi,
        )
        l_reasons = classify_lembaga_anomalies(r.lembaga_penerbit, max_col_len=150)
        n_reasons = classify_nomor_anomalies(r.nomor_sertifikat)
        d_reasons = _date_anomalies_sertifikasi(r.tgl_terbit, r.tgl_expired, r.tahun_sertifikasi, is_perm)

        # Klaster judul unik (exact string after strip)
        t_key = _norm_ws(r.judul_sertifikasi)
        cl = sert_title_clusters.get(t_key)
        if cl is None:
            cl = {
                "judul": t_key,
                "count": 0,
                "has_pdf_count": 0,
                "title_reasons": set(),
                "kode_set": set(),
                "lembaga_set": set(),
                "sample_ids": [],
                "sample_nomors": [],
                "sample_subfolders": [],
            }
            sert_title_clusters[t_key] = cl
        cl["count"] += 1
        if r.id_dokumen:
            cl["has_pdf_count"] += 1
        cl["title_reasons"].update(t_reasons)
        if r.kode_sertifikasi:
            cl["kode_set"].add(r.kode_sertifikasi)
        if r.lembaga_penerbit:
            cl["lembaga_set"].add(r.lembaga_penerbit)
        if len(cl["sample_ids"]) < 5:
            cl["sample_ids"].append(int(r.id_sertifikasi))
        if r.nomor_sertifikat and len(cl["sample_nomors"]) < 5 and r.nomor_sertifikat not in cl["sample_nomors"]:
            cl["sample_nomors"].append(r.nomor_sertifikat)
        if r.subfolder_ftp and len(cl["sample_subfolders"]) < 3 and r.subfolder_ftp not in cl["sample_subfolders"]:
            cl["sample_subfolders"].append(r.subfolder_ftp)

        # Klaster lembaga unik
        l_key = _norm_ws(r.lembaga_penerbit)
        lcl = sert_lembaga_clusters.get(l_key)
        if lcl is None:
            lcl = {
                "lembaga_penerbit": l_key,
                "count": 0,
                "reasons": set(l_reasons),
                "sample_juduls": [],
                "sample_kodes": [],
            }
            sert_lembaga_clusters[l_key] = lcl
        lcl["count"] += 1
        if len(lcl["sample_juduls"]) < 3 and t_key not in lcl["sample_juduls"]:
            lcl["sample_juduls"].append(t_key)
        if r.kode_sertifikasi and len(lcl["sample_kodes"]) < 3 and r.kode_sertifikasi not in lcl["sample_kodes"]:
            lcl["sample_kodes"].append(r.kode_sertifikasi)

        all_reasons = t_reasons + l_reasons + n_reasons + d_reasons
        for reason in set(all_reasons):
            sert_anomaly_counts[reason] += 1

        if all_reasons:
            sert_anomalies.append(
                {
                    "id_sertifikasi": int(r.id_sertifikasi),
                    "nid": r.nid,
                    "nama_lengkap": r.nama_lengkap,
                    "judul_sertifikasi": r.judul_sertifikasi,
                    "kode_sertifikasi": r.kode_sertifikasi,
                    "lembaga_penerbit": r.lembaga_penerbit,
                    "nomor_sertifikat": r.nomor_sertifikat,
                    "tahun_sertifikasi": r.tahun_sertifikasi,
                    "tgl_terbit": r.tgl_terbit.isoformat() if r.tgl_terbit else None,
                    "tgl_expired": r.tgl_expired.isoformat() if r.tgl_expired else None,
                    "id_dokumen": int(r.id_dokumen) if r.id_dokumen else None,
                    "subfolder_ftp": r.subfolder_ftp,
                    "reasons": sorted(set(all_reasons)),
                }
            )

    # 2. PELATIHAN AKTIF
    pel_rows = (
        db.query(
            Pelatihan.id_pelatihan,
            Pelatihan.id_pegawai,
            Pegawai.nid,
            Pegawai.nama_lengkap,
            Pelatihan.judul_pelatihan,
            Pelatihan.penyelenggara,
            Pelatihan.tahun_pelaksanaan,
            Pelatihan.tgl_mulai,
            Pelatihan.tgl_selesai,
            Pelatihan.nomor_sertifikat,
            Pelatihan.id_dokumen,
        )
        .join(Pegawai, Pegawai.id_pegawai == Pelatihan.id_pegawai)
        .filter(Pelatihan.deleted_at.is_(None), Pegawai.deleted_at.is_(None))
        .all()
    )

    pel_title_clusters: Dict[str, Dict[str, Any]] = {}
    pel_anomaly_counts: Counter = Counter()
    pel_anomalies: List[Dict[str, Any]] = []
    pel_lembaga_clusters: Dict[str, Dict[str, Any]] = {}

    for r in pel_rows:
        t_reasons = classify_title_anomalies(
            r.judul_pelatihan,
            holder_name=r.nama_lengkap,
            nomor=r.nomor_sertifikat,
        )
        l_reasons = classify_lembaga_anomalies(r.penyelenggara, max_col_len=150) if r.penyelenggara else ["LEMBAGA_EMPTY"]
        # Untuk pelatihan, nomor_sertifikat sering memang opsional/nullable saat impor lama; tetap laporkan terpisah
        n_reasons = classify_nomor_anomalies(r.nomor_sertifikat) if r.nomor_sertifikat is not None else ["NOMOR_NULL"]
        d_reasons: List[str] = []
        if r.tgl_mulai and r.tgl_selesai and r.tgl_mulai > r.tgl_selesai:
            d_reasons.append("TGL_MULAI_GT_SELESAI")
        if r.tgl_mulai and r.tahun_pelaksanaan and int(r.tahun_pelaksanaan) != int(r.tgl_mulai.year):
            d_reasons.append("TAHUN_NE_TGL_MULAI_YEAR")
        if r.tahun_pelaksanaan and (int(r.tahun_pelaksanaan) < 1995 or int(r.tahun_pelaksanaan) > 2027):
            d_reasons.append("TAHUN_OUT_OF_RANGE")

        t_key = _norm_ws(r.judul_pelatihan)
        cl = pel_title_clusters.get(t_key)
        if cl is None:
            cl = {
                "judul": t_key,
                "count": 0,
                "has_pdf_count": 0,
                "title_reasons": set(),
                "lembaga_set": set(),
                "sample_ids": [],
            }
            pel_title_clusters[t_key] = cl
        cl["count"] += 1
        if r.id_dokumen:
            cl["has_pdf_count"] += 1
        cl["title_reasons"].update(t_reasons)
        if r.penyelenggara:
            cl["lembaga_set"].add(r.penyelenggara)
        if len(cl["sample_ids"]) < 5:
            cl["sample_ids"].append(int(r.id_pelatihan))

        l_key = _norm_ws(r.penyelenggara)
        lcl = pel_lembaga_clusters.get(l_key)
        if lcl is None:
            lcl = {"penyelenggara": l_key, "count": 0, "reasons": set(l_reasons), "sample_juduls": []}
            pel_lembaga_clusters[l_key] = lcl
        lcl["count"] += 1
        if len(lcl["sample_juduls"]) < 3 and t_key not in lcl["sample_juduls"]:
            lcl["sample_juduls"].append(t_key)

        all_reasons = t_reasons + l_reasons + n_reasons + d_reasons
        for reason in set(all_reasons):
            pel_anomaly_counts[reason] += 1

        # Fokus anomali substansial (selain sekadar NOMOR_NULL/LEMBAGA_EMPTY pada pelatihan historis, meski tetap dihitung)
        if t_reasons or d_reasons or any(x != "LEMBAGA_EMPTY" for x in l_reasons) or any(x != "NOMOR_NULL" for x in n_reasons):
            pel_anomalies.append(
                {
                    "id_pelatihan": int(r.id_pelatihan),
                    "nid": r.nid,
                    "nama_lengkap": r.nama_lengkap,
                    "judul_pelatihan": r.judul_pelatihan,
                    "penyelenggara": r.penyelenggara,
                    "nomor_sertifikat": r.nomor_sertifikat,
                    "tahun_pelaksanaan": r.tahun_pelaksanaan,
                    "tgl_mulai": r.tgl_mulai.isoformat() if r.tgl_mulai else None,
                    "tgl_selesai": r.tgl_selesai.isoformat() if r.tgl_selesai else None,
                    "id_dokumen": int(r.id_dokumen) if r.id_dokumen else None,
                    "reasons": sorted(set(all_reasons)),
                }
            )

    # 3. SERTIFIKAT EKSTERNAL AKTIF
    ext_rows = (
        db.query(
            SertifikatEksternal.id_sertifikat_eksternal,
            SertifikatEksternal.nomor_sertifikat,
            SertifikatEksternal.nama_peserta,
            SertifikatEksternal.nid,
            SertifikatEksternal.instansi,
            SertifikatEksternal.judul_pelatihan,
            SertifikatEksternal.penyelenggara,
            SertifikatEksternal.tgl_terbit,
            SertifikatEksternal.tgl_expired,
            SertifikatEksternal.masa_berlaku_tahun,
            SertifikatEksternal.id_dokumen,
            SertifikatEksternal.source_origin,
        )
        .filter(SertifikatEksternal.deleted_at.is_(None))
        .all()
    )

    ext_title_clusters: Dict[str, Dict[str, Any]] = {}
    ext_anomaly_counts: Counter = Counter()
    ext_anomalies: List[Dict[str, Any]] = []
    ext_lembaga_clusters: Dict[str, Dict[str, Any]] = {}

    for r in ext_rows:
        is_perm = (int(r.masa_berlaku_tahun or 0) == 0) or (r.tgl_expired is None) or (r.tgl_expired.year >= 9999)
        t_reasons = classify_title_anomalies(
            r.judul_pelatihan,
            holder_name=r.nama_peserta,
            nomor=r.nomor_sertifikat,
        )
        l_reasons = classify_lembaga_anomalies(r.penyelenggara, max_col_len=200)
        n_reasons = classify_nomor_anomalies(r.nomor_sertifikat)
        d_reasons = _date_anomalies_sertifikasi(r.tgl_terbit, r.tgl_expired, r.tgl_terbit.year if r.tgl_terbit else None, is_perm)
        d_reasons = [x for x in d_reasons if x != "TAHUN_NE_TGL_TERBIT_YEAR"]

        t_key = _norm_ws(r.judul_pelatihan)
        cl = ext_title_clusters.get(t_key)
        if cl is None:
            cl = {
                "judul": t_key,
                "count": 0,
                "has_pdf_count": 0,
                "title_reasons": set(),
                "lembaga_set": set(),
                "source_origins": set(),
                "sample_ids": [],
            }
            ext_title_clusters[t_key] = cl
        cl["count"] += 1
        if r.id_dokumen:
            cl["has_pdf_count"] += 1
        cl["title_reasons"].update(t_reasons)
        if r.penyelenggara:
            cl["lembaga_set"].add(r.penyelenggara)
        cl["source_origins"].add(r.source_origin or "STUDIO_EKSTERNAL")
        if len(cl["sample_ids"]) < 5:
            cl["sample_ids"].append(int(r.id_sertifikat_eksternal))

        l_key = _norm_ws(r.penyelenggara)
        lcl = ext_lembaga_clusters.get(l_key)
        if lcl is None:
            lcl = {"penyelenggara": l_key, "count": 0, "reasons": set(l_reasons), "sample_juduls": []}
            ext_lembaga_clusters[l_key] = lcl
        lcl["count"] += 1
        if len(lcl["sample_juduls"]) < 3 and t_key not in lcl["sample_juduls"]:
            lcl["sample_juduls"].append(t_key)

        all_reasons = t_reasons + l_reasons + n_reasons + d_reasons
        for reason in set(all_reasons):
            ext_anomaly_counts[reason] += 1

        if t_reasons or d_reasons or l_reasons or [x for x in n_reasons if x != "NOMOR_SYNTHETIC_PREFIX"]:
            ext_anomalies.append(
                {
                    "id_sertifikat_eksternal": int(r.id_sertifikat_eksternal),
                    "nama_peserta": r.nama_peserta,
                    "instansi": r.instansi,
                    "judul_pelatihan": r.judul_pelatihan,
                    "penyelenggara": r.penyelenggara,
                    "nomor_sertifikat": r.nomor_sertifikat,
                    "tgl_terbit": r.tgl_terbit.isoformat() if r.tgl_terbit else None,
                    "tgl_expired": r.tgl_expired.isoformat() if r.tgl_expired else None,
                    "source_origin": r.source_origin or "STUDIO_EKSTERNAL",
                    "id_dokumen": int(r.id_dokumen) if r.id_dokumen else None,
                    "reasons": sorted(set(all_reasons)),
                }
            )

    # 4. RIWAYAT SERTIFIKASI (Pegawai aktif) + MASTER JENIS SERTIFIKASI
    riw_rows = (
        db.query(
            RiwayatSertifikasi.id_riwayat,
            RiwayatSertifikasi.judul_sertifikasi_lama,
            RiwayatSertifikasi.nomor_sertifikat_lama,
            RiwayatSertifikasi.tahun_sertifikasi_lama,
            RiwayatSertifikasi.tgl_terbit_lama,
            RiwayatSertifikasi.tgl_expired_lama,
            RiwayatSertifikasi.id_dokumen,
            MasterJenisSertifikasi.kode_sertifikasi,
        )
        .join(Pegawai, Pegawai.id_pegawai == RiwayatSertifikasi.id_pegawai)
        .join(MasterJenisSertifikasi, MasterJenisSertifikasi.id_jenis_sertifikasi == RiwayatSertifikasi.id_jenis_sertifikasi)
        .filter(Pegawai.deleted_at.is_(None))
        .all()
    )
    riw_anomaly_counts: Counter = Counter()
    riw_title_anomalies: List[Dict[str, Any]] = []
    for r in riw_rows:
        t_reasons = classify_title_anomalies(r.judul_sertifikasi_lama, nomor=r.nomor_sertifikat_lama, kode_sertifikasi=r.kode_sertifikasi)
        n_reasons = classify_nomor_anomalies(r.nomor_sertifikat_lama)
        for reason in set(t_reasons + n_reasons):
            riw_anomaly_counts[reason] += 1
        if t_reasons:
            riw_title_anomalies.append(
                {
                    "id_riwayat": int(r.id_riwayat),
                    "judul": r.judul_sertifikasi_lama,
                    "kode": r.kode_sertifikasi,
                    "nomor": r.nomor_sertifikat_lama,
                    "tahun": r.tahun_sertifikasi_lama,
                    "id_dokumen": int(r.id_dokumen) if r.id_dokumen else None,
                    "reasons": t_reasons,
                }
            )

    master_rows = db.query(MasterJenisSertifikasi).all()
    master_anomalies: List[Dict[str, Any]] = []
    for m in master_rows:
        t_reasons = classify_title_anomalies(m.nama_sertifikasi, kode_sertifikasi=m.kode_sertifikasi)
        l_reasons = classify_lembaga_anomalies(m.lembaga_penerbit, max_col_len=150)
        if t_reasons or l_reasons:
            master_anomalies.append(
                {
                    "id_jenis_sertifikasi": int(m.id_jenis_sertifikasi),
                    "kode_sertifikasi": m.kode_sertifikasi,
                    "nama_sertifikasi": m.nama_sertifikasi,
                    "lembaga_penerbit": m.lembaga_penerbit,
                    "masa_berlaku_tahun": int(m.masa_berlaku_tahun),
                    "reasons": sorted(set(t_reasons + l_reasons)),
                }
            )

    def _serialize_clusters(clusters: Dict[str, Dict[str, Any]], *, only_flagged: bool = False) -> List[Dict[str, Any]]:
        out = []
        for item in clusters.values():
            if only_flagged and not item["title_reasons"]:
                continue
            d = dict(item)
            for k in ("title_reasons", "kode_set", "lembaga_set", "source_origins"):
                if k in d:
                    d[k] = sorted(d[k])
            out.append(d)
        out.sort(key=lambda x: (-x["count"], x["judul"].lower()))
        return out

    def _serialize_lembaga_clusters(clusters: Dict[str, Dict[str, Any]], key_field: str) -> List[Dict[str, Any]]:
        out = []
        for item in clusters.values():
            if not item["reasons"]:
                continue
            d = dict(item)
            d["reasons"] = sorted(d["reasons"])
            out.append(d)
        out.sort(key=lambda x: (-x["count"], x[key_field].lower()))
        return out

    return {
        "summary": {
            "sertifikasi_aktif_scanned": len(sert_rows),
            "sertifikasi_unique_titles": len(sert_title_clusters),
            "sertifikasi_flagged_title_clusters": sum(1 for c in sert_title_clusters.values() if c["title_reasons"]),
            "sertifikasi_flagged_title_rows": sum(c["count"] for c in sert_title_clusters.values() if c["title_reasons"]),
            "sertifikasi_anomaly_counts": dict(sert_anomaly_counts.most_common()),
            "pelatihan_aktif_scanned": len(pel_rows),
            "pelatihan_unique_titles": len(pel_title_clusters),
            "pelatihan_flagged_title_clusters": sum(1 for c in pel_title_clusters.values() if c["title_reasons"]),
            "pelatihan_flagged_title_rows": sum(c["count"] for c in pel_title_clusters.values() if c["title_reasons"]),
            "pelatihan_anomaly_counts": dict(pel_anomaly_counts.most_common()),
            "eksternal_aktif_scanned": len(ext_rows),
            "eksternal_unique_titles": len(ext_title_clusters),
            "eksternal_flagged_title_clusters": sum(1 for c in ext_title_clusters.values() if c["title_reasons"]),
            "eksternal_flagged_title_rows": sum(c["count"] for c in ext_title_clusters.values() if c["title_reasons"]),
            "eksternal_anomaly_counts": dict(ext_anomaly_counts.most_common()),
            "riwayat_scanned": len(riw_rows),
            "riwayat_anomaly_counts": dict(riw_anomaly_counts.most_common()),
            "master_jenis_total": len(master_rows),
            "master_jenis_flagged": len(master_anomalies),
        },
        "sertifikasi": {
            "flagged_title_clusters": _serialize_clusters(sert_title_clusters, only_flagged=True),
            "all_unique_titles": _serialize_clusters(sert_title_clusters, only_flagged=False),
            "flagged_lembaga_clusters": _serialize_lembaga_clusters(sert_lembaga_clusters, "lembaga_penerbit"),
            "row_anomalies": sert_anomalies,
        },
        "pelatihan": {
            "flagged_title_clusters": _serialize_clusters(pel_title_clusters, only_flagged=True),
            "all_unique_titles": _serialize_clusters(pel_title_clusters, only_flagged=False),
            "flagged_lembaga_clusters": _serialize_lembaga_clusters(pel_lembaga_clusters, "penyelenggara"),
            "row_anomalies": pel_anomalies,
        },
        "sertifikat_eksternal": {
            "flagged_title_clusters": _serialize_clusters(ext_title_clusters, only_flagged=True),
            "all_unique_titles": _serialize_clusters(ext_title_clusters, only_flagged=False),
            "flagged_lembaga_clusters": _serialize_lembaga_clusters(ext_lembaga_clusters, "penyelenggara"),
            "row_anomalies": ext_anomalies,
        },
        "riwayat_sertifikasi": {
            "title_anomalies": riw_title_anomalies,
        },
        "master_jenis_sertifikasi": {
            "flagged": master_anomalies,
        },
    }


def write_audit_outputs(report: Dict[str, Any], output_dir: Path) -> Dict[str, str]:
    output_dir.mkdir(parents=True, exist_ok=True)
    files: Dict[str, str] = {}

    full_json = output_dir / "audit_report_full.json"
    full_json.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    files["full_json"] = str(full_json)

    summary_json = output_dir / "audit_summary.json"
    summary_payload = {
        "summary": report["summary"],
        "sertifikasi_flagged_title_clusters": report["sertifikasi"]["flagged_title_clusters"],
        "sertifikasi_flagged_lembaga_clusters": report["sertifikasi"]["flagged_lembaga_clusters"],
        "pelatihan_flagged_title_clusters": report["pelatihan"]["flagged_title_clusters"],
        "pelatihan_flagged_lembaga_clusters": report["pelatihan"]["flagged_lembaga_clusters"],
        "eksternal_flagged_title_clusters": report["sertifikat_eksternal"]["flagged_title_clusters"],
        "eksternal_flagged_lembaga_clusters": report["sertifikat_eksternal"]["flagged_lembaga_clusters"],
        "master_jenis_flagged": report["master_jenis_sertifikasi"]["flagged"],
    }
    summary_json.write_text(json.dumps(summary_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    files["summary_json"] = str(summary_json)

    # Ekspor seluruh judul unik untuk 1x Semantic Sweep
    sweep_csv = output_dir / "unique_titles_semantic_sweep.csv"
    with sweep_csv.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["table", "count", "has_pdf_count", "flagged_reasons", "judul", "sample_lembaga", "sample_kode", "sample_ids"])
        for tbl_key in ("sertifikasi", "pelatihan", "sertifikat_eksternal"):
            for item in report[tbl_key]["all_unique_titles"]:
                w.writerow([
                    tbl_key,
                    item["count"],
                    item["has_pdf_count"],
                    ";".join(item.get("title_reasons") or []),
                    item["judul"],
                    " | ".join(item.get("lembaga_set") or []),
                    " | ".join(item.get("kode_set") or []),
                    ",".join(str(x) for x in (item.get("sample_ids") or [])),
                ])
    files["semantic_sweep_csv"] = str(sweep_csv)
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit Forensik Read-Only Anomali Judul & Metadata Sertifikat")
    parser.add_argument("--output-dir", type=str, default="", help="Direktori output JSON & CSV")
    parser.add_argument("--stdout-json", action="store_true", help="Cetak ringkasan JSON ke stdout")
    parser.add_argument("--full-stdout", action="store_true", help="Cetak laporan penuh JSON ke stdout")
    args = parser.parse_args()

    from config.database import SessionLocal

    db = SessionLocal()
    try:
        report = run_audit(db)
    finally:
        db.close()

    if args.output_dir:
        written = write_audit_outputs(report, Path(args.output_dir))
        if not args.stdout_json and not args.full_stdout:
            print(json.dumps({"summary": report["summary"], "files": written}, ensure_ascii=False, indent=2))

    if args.full_stdout:
        print(json.dumps(report, ensure_ascii=False))
    elif args.stdout_json or not args.output_dir:
        compact = {
            "summary": report["summary"],
            "sertifikasi_flagged_title_clusters": report["sertifikasi"]["flagged_title_clusters"],
            "sertifikasi_flagged_lembaga_clusters": report["sertifikasi"]["flagged_lembaga_clusters"],
            "pelatihan_flagged_title_clusters": report["pelatihan"]["flagged_title_clusters"],
            "pelatihan_flagged_lembaga_clusters": report["pelatihan"]["flagged_lembaga_clusters"],
            "eksternal_flagged_title_clusters": report["sertifikat_eksternal"]["flagged_title_clusters"],
            "eksternal_flagged_lembaga_clusters": report["sertifikat_eksternal"]["flagged_lembaga_clusters"],
            "master_jenis_flagged": report["master_jenis_sertifikasi"]["flagged"],
        }
        print(json.dumps(compact, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
