# ============================================================================
# KATEGORI        : CLI MAINTENANCE - SERTIFIKAT PEMERINTAH, PELATIHAN & PEGAWAI
# FUNGSI          : 1) Membersihkan anomali pegawai.xls (?, SWAP NID<->NAMA, ujitetap).
#                   2) Memindahkan seluruh sertifikat PELATIHAN/TRAINING eksternal
#                      ke tabel terpadu `pelatihan`.
#                   3) Memindahkan seluruh sertifikasi instansi pemerintah/nasional
#                      (ESDM, DJK, SKP, ELESKA/HAKIT, Kemnaker/trans, Disnaker,
#                      BNSP, LSP, LSK, KLHK, Migas, PJK3 K3, PLN) ke tabel
#                      internal `sertifikasi` — termasuk tanpa NID (memakai/membuat
#                      `NON-NID-*` agar tetap terdata di Data Pegawai).
#                   4) Memastikan peserta sertifikat eksternal tersisa juga
#                      tercatat di Data Pegawai (NON-NID-* bila belum ada NID).
#                   Default: --dry-run. Wajib backup DB sebelum --apply.
# ============================================================================

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy import func

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.database import SessionLocal  # noqa: E402
from config.timeutil import now_utc_naive, today_wib  # noqa: E402
from models import (  # noqa: E402
    AuditLog,
    Dokumen,
    KodeJabatan,
    MasterJenisSertifikasi,
    Pegawai,
    Pelatihan,
    Sertifikasi,
    SertifikatEksternal,
)
from services.nid_utils import (  # noqa: E402
    is_junk_pegawai_name,
    is_synthetic_nid,
    make_synthetic_email,
    make_synthetic_nid,
)
from services.sertifikat_eksternal_service import (  # noqa: E402
    _parse_pelatihan_dates_from_ext,
    _parse_source_meta,
    _resolve_master_jenis_for_reclassify,
    _restore_clean_nomor,
    _transfer_dokumen_to_internal,
    add_years_safe,
)

TITLE_PREFIX_RE = re.compile(r"^(?:(?:IR|DR|DRS|DRA|PROF|H|HJ|TN|NN|NY|BPK|IBU|SDR|MR|MRS|MS)\.?\s+)+", re.I)
TITLE_SUFFIX_RE = re.compile(
    r"(?:,\s*|\s+)(?:S\.?\s?T\.?|S\.?\s?E\.?|S\.?\s?KOM\.?|S\.?\s?SOS\.?|S\.?\s?H\.?|S\.?\s?PD\.?|S\.?\s?SI\.?|S\.?\s?KM\.?|S\.?\s?AG\.?|S\.?\s?PSI\.?|S\.?\s?IP\.?|S\.?\s?PT\.?|S\.?\s?P\.?|S\.?\s?PI\.?|S\.?\s?TR\.?|"
    r"M\.?\s?M\.?|M\.?\s?T\.?|M\.?\s?SC\.?|M\.?\s?SI\.?|M\.?\s?KOM\.?|M\.?\s?BA\.?|M\.?\s?ENG\.?|M\.?\s?H\.?|M\.?\s?PD\.?|M\.?\s?KES\.?|"
    r"A\.?\s?MD\.?(?:\s?[A-Z]{1,4})?|S\.?\s?TR\.?(?:\s?[A-Z]{1,4})?|D3|D4|S1|S2|MBA|PH\.?D|MSC|BSC|CSP|CSM|PMP|CIP|CFE|CIA|CRA|CPA|AK|CA|IPM|ASEAN\s+ENG\.?)\s*$",
    re.I,
)

GOV_ISSUER_RX = re.compile(
    r"(kemnaker\w*|kementerian\s+(?:ketenagakerjaan|tenaga\s+kerja|energi|esdm|lingkungan|perhubungan|kesehatan|pekerjaan\s+umum|perindustrian|keuangan|bumn|pertahanan|pendidikan|dalam\s+negeri|komunikasi)|"
    r"\besdm\b|\bdjk\b|\bbnsp\b|\bdisnaker\b|dinas\s+tenaga\s+kerja|\blsp\b|\blsk\b|skp\s+tenaga\s+listrik|sertifikasi\s+kompetensi\s+pembangkitan|"
    r"eleska|hakit|iatki|klhk|\bmigas\b|bapeten|kemenhub|kemendikbud|polri|kepolisian|\btni\b|\bbpjs\b|\bbpsdm\b|"
    r"direktorat\s+jenderal|ditjen|dirjen|lembaga\s+sertifikasi\s+profesi|lembaga\s+sertifikasi\s+kompetensi|"
    r"pt\.?\s*pln\s*\(persero\)\s*(?:pusdiklat|pusertif|lsp|unit\s+pelaksana\s+sertifikasi)|pusertif|pusdiklat\s+migas|"
    r"pjb\s*services|pt\.?\s*pjbs|pln\s*nps|patrari\s+jaya\s+utama|fresh\s+galang\s+mandiri|nusantara\s+traisser|"
    r"katiga\s+pro|samudra\s+karya\s+mustika|upaya\s+riksa\s+patra|guna\s+safety|cakra\s+biwa|slv\s+metropolitan|persatuan\s+insinyur)",
    re.I,
)
GOV_NUM_RX = re.compile(
    r"(as\.01\.04|opk3|ser\.\s*\d|/\s*j-ppkd|/\s*a-oab|/\s*a-paa|\b\d{4}\.\d\.\d{2}\.[a-z0-9]+\.\d{2}\.\d{4}\b|^\d{5}\s+\d{4})",
    re.I,
)
GOV_TITLE_RX = re.compile(r"\b(kemnaker\w*|esdm|bnsp|disnaker|djk|lisensi\s+k3|penunjukan\s+ahli\s+k3|sio\b|skp\b)\b", re.I)

PEL_TITLE_FORCE_RX = re.compile(
    r"(^\s*(?:pelatihan|training|diklat|workshop|seminar|webinar|kursus|course|bimtek|sosialisasi|sharing)\b|"
    r"\b(?:training\s+course|online\s+training|internal\s+auditor\s+(?:training|course)|pembekalan\s+dan\s+uji\s+kompetensi\s+non\s+teknis|surat\s+keterangan\s+pelatihan)\b)",
    re.I,
)


def norm_name(raw: Optional[str]) -> str:
    if not raw:
        return ""
    s = str(raw).strip().upper().replace("_", " ").replace(".", " ").replace(",", " , ")
    for _ in range(4):
        s2 = re.sub(r"\s+", " ", s).strip(" ,.-")
        s2 = TITLE_PREFIX_RE.sub("", s2)
        s2 = TITLE_SUFFIX_RE.sub("", s2)
        if s2 == s:
            break
        s = s2
    s = re.sub(r"[^A-Z\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def norm_canon(raw: Optional[str]) -> str:
    toks = norm_name(raw).split()
    out = []
    for t in toks:
        if t in {"MUHAMMAD", "MOHAMMAD", "MUCHAMAD", "MOCHAMAD", "MOCHAMMAD", "MUHAMAD", "MOHAMAD", "MUCH", "MOCH", "MUH", "MOH", "M"}:
            out.append("MUHAMMAD")
        elif t in {"ACHMAD", "AHMAD"}:
            out.append("AHMAD")
        elif t in {"ABDUL", "ABD"}:
            out.append("ABDUL")
        elif t in {"RACHMAT", "RAHMAT", "ROCHMAT"}:
            out.append("RAHMAT")
        elif t in {"RACHMAN", "RAHMAN", "ROCHMAN"}:
            out.append("RAHMAN")
        elif t in {"SETYAWAN", "SETIAWAN"}:
            out.append("SETIAWAN")
        elif t in {"PRASETYO", "PRASETIYO", "PRASETYA"}:
            out.append("PRASETYO")
        else:
            out.append(t)
    return " ".join(out)


def compact(raw: Optional[str]) -> str:
    return re.sub(r"\s+", "", norm_name(raw))


def decide_ext_action(cert: SertifikatEksternal) -> Tuple[str, str]:
    """Kembalikan ('MOVE_SERTIFIKASI' | 'MOVE_PELATIHAN' | 'KEEP_EXT_SERTIFIKASI', alasan)."""
    cat = (cert.kategori_sertifikat or "PELATIHAN").strip().upper()
    t = (cert.judul_pelatihan or "").strip()
    p = (cert.penyelenggara or "").strip()
    n = (cert.nomor_sertifikat or "").strip()

    if cat == "PELATIHAN":
        # Even if previously tagged PELATIHAN, check if strictly gov-issued K3/ESDM/BNSP license
        if (GOV_ISSUER_RX.search(p) or GOV_NUM_RX.search(n)) and re.search(r"\b(lisensi\s+k3|penunjukan\s+ahli|operator\s+k3|ahli\s+k3|pelaksana\s+(?:muda|madya|utama))\b", t, re.I) and not re.search(r"\b(workshop|seminar|webinar|awareness|persiapan|pembekalan)\b", t, re.I):
            return "MOVE_SERTIFIKASI", "gov_license_in_pel"
        return "MOVE_PELATIHAN", "unified_pelatihan"

    # Currently SERTIFIKASI
    is_gov = bool(GOV_ISSUER_RX.search(p) or GOV_NUM_RX.search(n) or GOV_TITLE_RX.search(t))
    if is_gov:
        # Pure training/awareness from gov institution without license wording stays pelatihan
        if re.search(r"^\s*(?:pelatihan|training|diklat|workshop|seminar|webinar)\b", t, re.I) and not re.search(r"\b(kemnaker\w*|bnsp|esdm|djk|lisensi\s+k3|penunjukan\s+ahli|operator\s+k3|ahli\s+k3|juru\s+las|teknisi\s+perancah|petugas\s+peran)\b", t, re.I):
            return "MOVE_PELATIHAN", "non_license_training_title"
        return "MOVE_SERTIFIKASI", "gov_or_national_issuer"
    if PEL_TITLE_FORCE_RX.search(t):
        return "MOVE_PELATIHAN", "training_title_override"
    return "KEEP_EXT_SERTIFIKASI", "private_external_cert"


def build_pegawai_indexes(db) -> Tuple[Dict[str, Pegawai], Dict[str, Set[int]], Dict[str, Set[int]], Dict[str, Set[int]], Dict[str, int]]:
    rows = db.query(Pegawai).filter(Pegawai.deleted_at.is_(None)).all()
    by_nid: Dict[str, Pegawai] = {}
    off_norm: Dict[str, Set[int]] = defaultdict(set)
    off_canon: Dict[str, Set[int]] = defaultdict(set)
    off_comp: Dict[str, Set[int]] = defaultdict(set)
    syn_by_norm: Dict[str, int] = {}

    for p in rows:
        nid_u = (p.nid or "").strip().upper()
        by_nid[nid_u] = p
        nn = norm_name(p.nama_lengkap)
        if not nn:
            continue
        if is_synthetic_nid(nid_u):
            syn_by_norm.setdefault(nn, int(p.id_pegawai))
        else:
            off_norm[nn].add(int(p.id_pegawai))
            off_canon[norm_canon(nn)].add(int(p.id_pegawai))
            off_comp[compact(nn)].add(int(p.id_pegawai))
    return by_nid, off_norm, off_canon, off_comp, syn_by_norm


def match_official_pegawai_id(nama: str, off_norm, off_canon, off_comp) -> Optional[int]:
    nn = norm_name(nama)
    if len(nn.split()) < 2:
        return None
    en = off_norm.get(nn, set())
    if len(en) == 1:
        return next(iter(en))
    if len(en) > 1:
        return None
    cn = off_canon.get(norm_canon(nn), set())
    if len(cn) == 1:
        return next(iter(cn))
    if len(cn) > 1:
        return None
    kn = off_comp.get(compact(nn), set())
    if len(kn) == 1:
        return next(iter(kn))
    return None


def get_or_create_syn_pegawai(
    db,
    nama: str,
    instansi: str,
    default_jabatan_id: int,
    syn_by_norm: Dict[str, int],
    created_log: List[Dict[str, Any]],
) -> int:
    junk_err = is_junk_pegawai_name(nama, allow_hr_disambiguator=False, strict_digits=True)
    if junk_err:
        raise ValueError(f"Menolak pembuatan pegawai NON-NID dari nama tidak valid: {junk_err}")
    nn = norm_name(nama) or (nama or "").strip().upper()
    if nn in syn_by_norm:
        return syn_by_norm[nn]
    # Deterministic unique NON-NID key from normalized name so reruns never duplicate
    digest = hashlib.sha1(f"ext_sync:{nn}".encode("utf-8")).hexdigest()[:12].upper()
    syn_nid = f"NON-NID-{digest}"
    existing = db.query(Pegawai).filter(Pegawai.nid == syn_nid).first()
    if existing:
        if existing.deleted_at is not None:
            existing.deleted_at = None
            existing.status_aktif = 1
        syn_by_norm[nn] = int(existing.id_pegawai)
        return int(existing.id_pegawai)
    clean_nama = re.sub(r"\s+", " ", (nama or "Peserta Tanpa Nama").strip())[:150]
    clean_unit = re.sub(r"\s+", " ", (instansi or "PT PLN Nusantara Power Services").strip())[:100] or "PT PLN Nusantara Power Services"
    syn_email = f"non-nid.{digest.lower()}@no-email.invalid"
    if db.query(Pegawai.id_pegawai).filter(Pegawai.email_korporat == syn_email).first():
        syn_email = f"non-nid.{digest.lower()}.{len(created_log)+1}@no-email.invalid"
    peg = Pegawai(
        nid=syn_nid,
        nama_lengkap=clean_nama,
        id_jabatan=default_jabatan_id,
        email_korporat=syn_email,
        unit_kerja=clean_unit,
        status_aktif=1,
    )
    db.add(peg)
    db.flush()
    syn_by_norm[nn] = int(peg.id_pegawai)
    created_log.append({"id_pegawai": int(peg.id_pegawai), "nid": syn_nid, "nama_lengkap": clean_nama, "unit_kerja": clean_unit})
    return int(peg.id_pegawai)


def main() -> int:
    parser = argparse.ArgumentParser(description="Sinkronisasi sertifikat pemerintah ke internal, satukan pelatihan, pastikan peserta eksternal di Data Pegawai & bersihkan anomali pegawai.xls")
    parser.add_argument("--apply", action="store_true", help="Terapkan ke DB (default: dry-run)")
    parser.add_argument("--rollback-out", default="/tmp/sync_gov_and_pegawai_20261228_rollback.json")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        ts = now_utc_naive()
        by_nid, off_norm, off_canon, off_comp, syn_by_norm = build_pegawai_indexes(db)
        default_jab = db.query(KodeJabatan).filter(KodeJabatan.kode_jabatan == "BELUM-DITENTUKAN").first() or db.query(KodeJabatan).first()
        default_jab_id = int(default_jab.id_jabatan)

        # --- PART 1: Plan pegawai.xls anomaly fixes ---
        peg_renames = [
            ("0024081FUP", "?AJI PRASTYO", "AJI PRASTYO"),
            ("9525039POC", "?GINANJAR WAHYU SAPUTRO", "GINANJAR WAHYU SAPUTRO"),
            ("9225040POC", "?EDY KARONA BUKIT", "EDY KARONA BUKIT"),
        ]
        peg_soft_deletes = [
            ("9226004ILO", "????? ?????? ???"),
            ("UJITETAP", "ujitetap"),
        ]
        swap_target = db.query(Pegawai).filter(Pegawai.nid == "SUDIRMAN", Pegawai.nama_lengkap == "6914003DRI", Pegawai.deleted_at.is_(None)).first()
        swap_conflict = db.query(Pegawai).filter(Pegawai.nid == "6914003DRI").first() if swap_target else None

        print("=== PART 1: PEGAWAI.XLS ANOMALIES ===")
        for nid, old_n, new_n in peg_renames:
            p = by_nid.get(nid)
            print(f"  RENAME {nid}: {p.nama_lengkap if p else 'MISSING'!r} -> {new_n!r}")
        for nid, expected_n in peg_soft_deletes:
            p = by_nid.get(nid)
            print(f"  SOFT-DELETE {nid}: {p.nama_lengkap if p else 'MISSING'!r}")
        print(f"  SWAP: found={bool(swap_target)} conflict_6914003DRI={bool(swap_conflict)}")

        # --- PART 2: Plan sertifikat_eksternal actions ---
        ext_rows = db.query(SertifikatEksternal).filter(SertifikatEksternal.deleted_at.is_(None)).order_by(SertifikatEksternal.id_sertifikat_eksternal.asc()).all()
        plan = []
        stats = Counter()
        match_stats = Counter()
        for cert in ext_rows:
            action, reason = decide_ext_action(cert)
            off_pid = match_official_pegawai_id(cert.nama_peserta, off_norm, off_canon, off_comp)
            stats[(action, reason)] += 1
            match_stats[(action, "OFFICIAL_NID" if off_pid else "NON_NID")] += 1
            plan.append((cert, action, reason, off_pid))

        print(f"\n=== PART 2: SERTIFIKAT_EKSTERNAL PLAN (total active={len(ext_rows)}) ===")
        for k, v in sorted(stats.items()):
            print(f"  {k[0]:22s} | {k[1]:28s}: {v:5d}")
        print("Match breakdown:")
        for k, v in sorted(match_stats.items()):
            print(f"  {k[0]:22s} | {k[1]:14s}: {v:5d}")

        if not args.apply:
            print("\nDRY-RUN complete. Re-run with --apply after taking DB backup.")
            return 0

        rollback = {
            "executed_at": ts.isoformat(),
            "pegawai_renamed": [],
            "pegawai_soft_deleted": [],
            "pegawai_swapped": [],
            "syn_pegawai_created": [],
            "moved_sertifikasi": [],
            "moved_pelatihan": [],
            "kept_ext_linked_pegawai": [],
            "failed": [],
        }

        # Apply Part 1
        for nid, old_n, new_n in peg_renames:
            p = db.query(Pegawai).filter(Pegawai.nid == nid, Pegawai.deleted_at.is_(None)).first()
            if p and "?" in (p.nama_lengkap or ""):
                rollback["pegawai_renamed"].append({"id_pegawai": int(p.id_pegawai), "nid": nid, "old_nama": p.nama_lengkap, "new_nama": new_n})
                p.nama_lengkap = new_n
        for nid, expected_n in peg_soft_deletes:
            p = db.query(Pegawai).filter(Pegawai.nid == nid, Pegawai.deleted_at.is_(None)).first()
            if p:
                has_sert = db.query(Sertifikasi.id_sertifikasi).filter(Sertifikasi.id_pegawai == p.id_pegawai, Sertifikasi.deleted_at.is_(None)).first()
                has_pel = db.query(Pelatihan.id_pelatihan).filter(Pelatihan.id_pegawai == p.id_pegawai, Pelatihan.deleted_at.is_(None)).first()
                if not has_sert and not has_pel:
                    rollback["pegawai_soft_deleted"].append({"id_pegawai": int(p.id_pegawai), "nid": nid, "nama": p.nama_lengkap})
                    p.deleted_at = ts
                    p.status_aktif = 0
        if swap_target and not swap_conflict:
            rollback["pegawai_swapped"].append({"id_pegawai": int(swap_target.id_pegawai), "old_nid": swap_target.nid, "old_nama": swap_target.nama_lengkap, "new_nid": "6914003DRI", "new_nama": "SUDIRMAN"})
            swap_target.nid = "6914003DRI"
            swap_target.nama_lengkap = "SUDIRMAN"
            swap_target.email_korporat = "nid.6914003dri@no-email.invalid" if "no-email" in (swap_target.email_korporat or "") else swap_target.email_korporat
        db.commit()

        # Refresh indexes after Part 1
        by_nid, off_norm, off_canon, off_comp, syn_by_norm = build_pegawai_indexes(db)

        # Apply Part 2
        moved_sert = 0
        moved_pel = 0
        kept_ext = 0
        failed_cnt = 0
        for idx, (cert_ref, action, reason, off_pid) in enumerate(plan, start=1):
            try:
                with db.begin_nested():
                    cert = db.query(SertifikatEksternal).filter(
                        SertifikatEksternal.id_sertifikat_eksternal == cert_ref.id_sertifikat_eksternal,
                        SertifikatEksternal.deleted_at.is_(None),
                    ).first()
                    if not cert:
                        continue
                    peg_id = off_pid or get_or_create_syn_pegawai(
                        db, cert.nama_peserta, cert.instansi, default_jab_id, syn_by_norm, rollback["syn_pegawai_created"]
                    )
                    if action == "KEEP_EXT_SERTIFIKASI":
                        cert.kategori_sertifikat = "SERTIFIKASI"
                        kept_ext += 1
                        rollback["kept_ext_linked_pegawai"].append({"ext_id": int(cert.id_sertifikat_eksternal), "id_pegawai": peg_id})
                        continue

                    meta = _parse_source_meta(cert.source_meta_json)
                    orig_qr = cert.qr_token

                    if action == "MOVE_SERTIFIKASI":
                        mj = _resolve_master_jenis_for_reclassify(db, cert, meta, None)
                        judul_s = (cert.judul_pelatihan or "Sertifikasi Kompetensi").strip()[:200]
                        tgl_t = cert.tgl_terbit or today_wib()
                        tahun_s = int(meta["tahun_asli"]) if meta.get("tahun_asli") else tgl_t.year
                        masa_s = int(cert.masa_berlaku_tahun or 0)
                        if masa_s == 0 and cert.tgl_expired is None:
                            tgl_exp_s = date(9999, 12, 31)
                            status_db = "AKTIF"
                        else:
                            eff_years = masa_s if masa_s > 0 else (int(mj.masa_berlaku_tahun) or 3)
                            tgl_exp_s = cert.tgl_expired or add_years_safe(tgl_t, eff_years)
                            calc_st = Sertifikasi.hitung_status(tgl_exp_s)
                            status_db = "AKTIF" if calc_st == "ALWAYS_ACTIVE" else calc_st
                        nomor_s = _restore_clean_nomor(cert.nomor_sertifikat, meta)[:100]

                        existing_s = db.query(Sertifikasi).filter(
                            Sertifikasi.id_pegawai == peg_id,
                            func.lower(Sertifikasi.judul_sertifikasi) == judul_s.lower(),
                            Sertifikasi.tahun_sertifikasi == tahun_s,
                        ).first()
                        if existing_s is not None:
                            sert_obj = existing_s
                            if sert_obj.deleted_at is not None:
                                sert_obj.deleted_at = None
                                sert_obj.id_jenis_sertifikasi = mj.id_jenis_sertifikasi
                                sert_obj.nomor_sertifikat = nomor_s
                                sert_obj.tgl_terbit = tgl_t
                                sert_obj.tgl_expired = tgl_exp_s
                                sert_obj.status_masa_berlaku = status_db
                        else:
                            sert_obj = Sertifikasi(
                                id_pegawai=peg_id,
                                id_jenis_sertifikasi=mj.id_jenis_sertifikasi,
                                nomor_sertifikat=nomor_s,
                                judul_sertifikasi=judul_s,
                                tahun_sertifikasi=tahun_s,
                                tgl_terbit=tgl_t,
                                tgl_expired=tgl_exp_s,
                                status_masa_berlaku=status_db,
                                perpanjangan_ke=int(meta.get("perpanjangan_ke") or 0),
                                resource_code=meta.get("resource_code"),
                                level_skp=meta.get("level_skp"),
                                peran_skp=meta.get("peran_skp"),
                                institute_code=meta.get("institute_code"),
                                subfolder_ftp=meta.get("subfolder_ftp"),
                            )
                            db.add(sert_obj)
                            db.flush()

                        _transfer_dokumen_to_internal(
                            db,
                            cert,
                            target_obj=sert_obj,
                            kategori="sertifikasi",
                            ref_id=int(sert_obj.id_sertifikasi),
                            id_pegawai=int(peg_id),
                            download_url=f"/api/sertifikasi/{sert_obj.id_sertifikasi}/download-pdf",
                        )
                        cert.deleted_at = ts
                        cert.qr_token = None
                        moved_sert += 1
                        rollback["moved_sertifikasi"].append({"ext_id": int(cert.id_sertifikat_eksternal), "id_sertifikasi": int(sert_obj.id_sertifikasi), "id_pegawai": peg_id, "reason": reason})
                    else:
                        judul_p = (cert.judul_pelatihan or "Pelatihan Kompetensi").strip()[:200]
                        tgl_m, tgl_s = _parse_pelatihan_dates_from_ext(cert, meta)
                        tahun_p = int(meta["tahun_asli"]) if meta.get("tahun_asli") else (tgl_s or tgl_m).year
                        peny_p = (cert.penyelenggara or "PT PLN Nusantara Power Services").strip()[:150]
                        nomor_p = _restore_clean_nomor(cert.nomor_sertifikat, meta)[:100]
                        if orig_qr:
                            cert.qr_token = None
                            db.flush()
                        existing_p = db.query(Pelatihan).filter(
                            Pelatihan.id_pegawai == peg_id,
                            func.lower(Pelatihan.judul_pelatihan) == judul_p.lower(),
                            Pelatihan.tahun_pelaksanaan == tahun_p,
                        ).first()
                        if existing_p is not None:
                            pel_obj = existing_p
                            if pel_obj.deleted_at is not None:
                                pel_obj.deleted_at = None
                                pel_obj.penyelenggara = peny_p
                                pel_obj.tgl_mulai = tgl_m
                                pel_obj.tgl_selesai = tgl_s
                                pel_obj.nomor_sertifikat = nomor_p
                        else:
                            eff_qr = orig_qr
                            if eff_qr and db.query(Pelatihan.id_pelatihan).filter(Pelatihan.qr_token == eff_qr).first():
                                eff_qr = None
                            pel_obj = Pelatihan(
                                id_pegawai=peg_id,
                                judul_pelatihan=judul_p,
                                penyelenggara=peny_p,
                                tahun_pelaksanaan=tahun_p,
                                tgl_mulai=tgl_m,
                                tgl_selesai=tgl_s,
                                is_non_expired=1,
                                qr_token=eff_qr,
                                nomor_sertifikat=nomor_p,
                                kota_terbit=(cert.kota_terbit or "Surabaya")[:100],
                                predikat=(cert.predikat or "Lulus Kompeten")[:100],
                                nama_penandatangan=cert.nama_penandatangan,
                                jabatan_penandatangan=cert.jabatan_penandatangan,
                                unit_penandatangan=cert.unit_penandatangan,
                                id_template=cert.id_template,
                                id_dokumen_ttd=cert.id_dokumen_ttd,
                                is_revoked=bool(cert.is_revoked),
                            )
                            db.add(pel_obj)
                            db.flush()
                        _transfer_dokumen_to_internal(
                            db,
                            cert,
                            target_obj=pel_obj,
                            kategori="pelatihan",
                            ref_id=int(pel_obj.id_pelatihan),
                            id_pegawai=int(peg_id),
                            download_url=f"/api/pelatihan/{pel_obj.id_pelatihan}/download-pdf",
                        )
                        cert.deleted_at = ts
                        moved_pel += 1
                        rollback["moved_pelatihan"].append({"ext_id": int(cert.id_sertifikat_eksternal), "id_pelatihan": int(pel_obj.id_pelatihan), "id_pegawai": peg_id, "reason": reason})
            except Exception as exc:
                failed_cnt += 1
                rollback["failed"].append({"ext_id": int(cert_ref.id_sertifikat_eksternal), "action": action, "error": str(exc)})
            if idx % 250 == 0:
                db.commit()

        db.add(AuditLog(
            nid="SYSTEM_MAINTENANCE",
            nama="System Maintenance Script",
            role="admin",
            aksi="SYNC_GOV_PELATIHAN_CLEANUP_V2",
            entitas="sertifikat_eksternal",
            entitas_id="batch_20261228_v2",
            modul="sertifikasi",
            rincian=(
                f"Gov/Pelatihan sync: moved_sertifikasi={moved_sert}, moved_pelatihan={moved_pel}, "
                f"kept_ext_private={kept_ext}, syn_pegawai_created={len(rollback['syn_pegawai_created'])}, "
                f"peg_renamed={len(rollback['pegawai_renamed'])}, peg_swapped={len(rollback['pegawai_swapped'])}, "
                f"peg_deleted={len(rollback['pegawai_soft_deleted'])}, failed={failed_cnt}."
            )[:1000],
        ))
        db.commit()

        rb_path = Path(args.rollback_out)
        rb_path.parent.mkdir(parents=True, exist_ok=True)
        rb_path.write_text(json.dumps(rollback, ensure_ascii=False, indent=2), encoding="utf-8")

        print(f"\nAPPLY DONE: moved_sertifikasi={moved_sert}, moved_pelatihan={moved_pel}, kept_ext={kept_ext}, failed={failed_cnt}")
        print(f"  syn_pegawai_created={len(rollback['syn_pegawai_created'])}")
        print(f"  peg_renamed={len(rollback['pegawai_renamed'])}, peg_swapped={len(rollback['pegawai_swapped'])}, peg_soft_deleted={len(rollback['pegawai_soft_deleted'])}")
        print(f"  Rollback JSON: {rb_path}")
        return 0 if failed_cnt == 0 else 2
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
