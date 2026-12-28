# ============================================================================
# KATEGORI        : CLI MAINTENANCE - REKLASIFIKASI EKSTERNAL -> INTERNAL & KATEGORI
# FUNGSI          : Menerapkan manifest hasil pencocokan 6.027 sertifikat eksternal
#                   terhadap Data Master Oktober 2026 & pegawai.xls secara atomik:
#                   1) Reklasifikasi baris multi-word unik (Okt/pegawai.xls) ke
#                      tabel internal `sertifikasi` atau `pelatihan` memakai
#                      service kanonis `reclassify_external_to_internal()`.
#                   2) Mengisi `kategori_sertifikat` ('SERTIFIKASI'|'PELATIHAN')
#                      pada seluruh baris aktif tersisa di `sertifikat_eksternal`.
#                   Default: --dry-run. Wajib backup DB sebelum --apply.
# ============================================================================

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.database import SessionLocal  # noqa: E402
from config.timeutil import now_utc_naive  # noqa: E402
from models import AuditLog, SertifikatEksternal  # noqa: E402
from services.sertifikat_eksternal_service import reclassify_external_to_internal  # noqa: E402

LEVEL_DJK_RX = re.compile(
    r"\b((?:pelaksana|supervisor|manajer|analis)\s+(?:muda|madya|utama))\b|\(level\s+[1-6]\)",
    re.I,
)
SERT_COMBO_OVERRIDE_RX = re.compile(
    r"\b((?:dan|&)\s*sertifikasi|(?:dan|&)\s*uji\s+kompetensi|"
    r"sertifikasi\s+(?:bnsp|kemnaker|djk|kompetensi|profesi|operator|ahli|auditor|petugas|teknisi|juru|gada|migas|perpajakan|open\s+water)|"
    r"lisensi\s+k3|penunjukan\s+ahli|\bskp\b|\bsio\b)\b",
    re.I,
)
NON_CERT_DOC_RX = re.compile(
    r"^\s*(?:laporan\s+kegiatan|surat\s+keterangan\s+lulus|daftar\s+nilai)\b",
    re.I,
)
STRONG_TRAINING_RX = re.compile(
    r"\b(persiapan\s+(?:sertifikasi|ujian|asesmen)|pembekalan|pelatihan\s+berbasis\s+kompetensi|"
    r"uji\s+portofolio|review\s+pemadam|awareness|kedisiplinan\s+dan\s+wawasan|"
    r"competency\s+based\s+interview|critical\s+competency|service\s+excellence|"
    r"operator\s+dasar\s+pembangkit|dasar\s+pengoperasian|dasar\s+operasi|simulasi\s+pengoperasian|"
    r"\biht\b|in[\s\-]*house\s*training|webinar|seminar|workshop|sharing\s+session|"
    r"sosialisasi|\bbimtek\b|bimbingan\s+teknis|\bojt\b|on\s+the\s+job\s+training|"
    r"diklat\s+kedisiplinan|pelatihan\s+non\s+teknik)\b",
    re.I,
)
SERTIFIKASI_STRONG_RX = re.compile(
    r"(^|\b)("
    r"sertifikasi|sertifikat\s+kompetensi|sertifikat\s+keahlian|sertifikat\s+uji|sertifikat\s+laik|"
    r"pelaksana\s+(?:muda|madya|utama)|supervisor\s+(?:muda|madya|utama)|manajer\s+(?:muda|madya|utama)|analis\s+(?:muda|madya|utama)|"
    r"inspektur\s+(?:muda|madya|utama|las|bejana|tangki|peralatan|listrik|k3)|"
    r"ahli\s+(?:muda|madya|utama|k3|keselamatan|manajemen|teknik|pengadaan|listrik|boiler|lingkungan|energi)|"
    r"penunjukan\s+ahli|penunjukan\s+petugas|lisensi\s+(?:k3|petugas|operator|teknisi|pesawat|ahli)|"
    r"\bsio\b|\bskp\b|\bbnsp\b|\bkemnaker\b|\bdisnaker\b|\bdjk\b|\bmigas\b|\blsp\b|"
    r"surat\s+izin\s+operator|surat\s+keputusan\s+penunjukan|"
    r"petugas\s+(?:k3|p3k|peran\s+kebakaran|pertolongan\s+pertama|kimia|ruang\s+terbatas|pengambil\s+contoh|proteksi\s+radiasi|pemadam)|"
    r"koordinator\s+(?:unit\s+penanggulangan\s+kebakaran|pemadam)|"
    r"regu\s+penanggulangan\s+kebakaran|pmk\s+(?:kelas|tingkat)|"
    r"auditor\s+(?:smk3|energi|iso|lingkungan|internal|sistem\s+manajemen)|"
    r"lead\s+auditor|internal\s+quality\s+auditor|internal\s+auditor|asesor\s+kompetensi|assessor|"
    r"penanggung\s+jawab\s+(?:pengendalian|operasional|pengelolaan|teknik|listrik|smk2)|"
    r"\bpppa\b|\bpopal\b|\bpppu\b|\boppu\b|\bpoippu\b|\bplb3\b|\bopb3\b|\boplb3\b|\boplnb3\b|"
    r"gada\s+(?:pratama|madya|utama)|juru\s+(?:las|ikat|ukur|parkir|derek)|welder|rigger|scaffolder|"
    r"teknisi\s+(?:k3|perancah|listrik|lift|ruang\s+terbatas|deteksi\s+gas|bejana|ndt)|"
    r"operator\s+(?:k3|boiler|pesawat\s+uap|crane|forklift|excavator|bulldozer|wheel\s+loader|dump\s+truck|alat\s+berat|overhead|gantry|tower\s+crane|mobile\s+crane|hoist|belt\s+conveyor|stacker|reclaimer|ship\s+unloader|kompresor|mesin\s+perkakas|motor\s+diesel|turbin|penyimpanan\s+limbah|pengolahan\s+sampah)|"
    r"\bcrmo\b|\bcrgp\b|\bqrmo\b|\bqrgp\b|\bcrmp\b|\bcma\b|\bcpa\b|\bcfa\b|\bpmp\b|"
    r"vibration\s+analysis?\s+level|ndt\s+level|liquid\s+penetrant\s+testing\s+level|ultrasonic\s+testing\s+level|magnetic\s+particle\s+level|"
    r"pembinaan\s+(?:dan|&)\s+sertifikasi|pembinaan\s+(?:teknik|pengawasan|keselamatan|calon\s+ahli|petugas|pekerja)|"
    r"ujian\s+kompetensi|uji\s+kompetensi|asesmen\s+kompetensi|kompetensi\s+tenaga\s+teknik|"
    r"manajemen\s+pengumpulan\s+limbah|manajer\s+energi|manager\s+energi|\bqualified\b|\bcertified\b"
    r")(\b|$)",
    re.I,
)
PEL_PREFIX_RX = re.compile(
    r"^\s*(?:pelatihan|training|diklat|workshop|seminar|webinar|kursus|bimtek|sosialisasi|sharing|\biht\b|in[\s\-]*house|basic|pengantar|dasar|refreshment)\b",
    re.I,
)


def classify_ext_certificate(
    title: str,
    source_origin: str = "",
    masa_berlaku_tahun: int = 0,
) -> Tuple[str, str]:
    """Klasifikasikan judul sertifikat ke ('SERTIFIKASI' | 'PELATIHAN', alasan)."""
    t = (title or "").strip()
    if NON_CERT_DOC_RX.search(t):
        return "PELATIHAN", "non_cert_doc_prefix"
    if LEVEL_DJK_RX.search(t):
        return "SERTIFIKASI", "djk_level"
    if SERT_COMBO_OVERRIDE_RX.search(t):
        return "SERTIFIKASI", "combo_sertifikasi_override"
    if STRONG_TRAINING_RX.search(t):
        return "PELATIHAN", "strong_training_kw"
    if SERTIFIKASI_STRONG_RX.search(t) and not PEL_PREFIX_RX.search(t):
        return "SERTIFIKASI", "strong_cert_kw"
    if PEL_PREFIX_RX.search(t):
        return "PELATIHAN", "training_prefix"
    if int(masa_berlaku_tahun or 0) > 0:
        return "SERTIFIKASI", "has_expiry_years"
    if (source_origin or "").upper() == "MIGRATED_NON_NID_PELATIHAN":
        return "PELATIHAN", "origin_pelatihan"
    if (source_origin or "").upper() == "MIGRATED_NON_NID_SERTIFIKASI":
        if re.search(
            r"\b(mengoperasikan|memelihara|melaksanakan|merencanakan|mengevaluasi|menganalisis|mengelola|mengendalikan|memantau|memeriksa)\b",
            t,
            re.I,
        ):
            return "SERTIFIKASI", "skttk_verb_from_sert"
    return "PELATIHAN", "default_pelatihan"


def main() -> int:
    parser = argparse.ArgumentParser(description="Reklasifikasi sertifikat eksternal (manifest Okt+pegawai.xls) & kategorisasi SERTIFIKASI/PELATIHAN")
    parser.add_argument("--manifest", required=True, help="Path JSON manifest berisi list `reclassify` [{eid, nid, target_type, match_tier}]")
    parser.add_argument("--apply", action="store_true", help="Terapkan perubahan ke DB (default: dry-run)")
    parser.add_argument("--rollback-out", default="/tmp/reclassify_ext_6027_rollback.json", help="Path file JSON snapshot rollback")
    args = parser.parse_args()

    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    reclass_items: List[Dict[str, Any]] = manifest.get("reclassify") or []

    db = SessionLocal()
    try:
        active_certs = (
            db.query(SertifikatEksternal)
            .filter(SertifikatEksternal.deleted_at.is_(None))
            .all()
        )
        active_by_id = {int(c.id_sertifikat_eksternal): c for c in active_certs}
        print(f"Active sertifikat_eksternal found: {len(active_certs)}")
        print(f"Manifest reclassify candidates: {len(reclass_items)}")

        to_move: List[Dict[str, Any]] = []
        skipped_missing = 0
        for item in reclass_items:
            eid = int(item["eid"])
            if eid not in active_by_id:
                skipped_missing += 1
                continue
            cert = active_by_id[eid]
            cat, rsn = classify_ext_certificate(
                cert.judul_pelatihan,
                cert.source_origin or "",
                int(cert.masa_berlaku_tahun or 0),
            )
            target_type = "sertifikasi" if cat == "SERTIFIKASI" else "pelatihan"
            to_move.append({
                "eid": eid,
                "nid": str(item["nid"]).strip().upper(),
                "target_type": target_type,
                "reason": rsn,
                "match_tier": item.get("match_tier") or "AUTH",
            })

        move_ids = {m["eid"] for m in to_move}
        remaining = [c for c in active_certs if int(c.id_sertifikat_eksternal) not in move_ids]
        rem_plan: List[Tuple[SertifikatEksternal, str, str]] = []
        for c in remaining:
            cat, rsn = classify_ext_certificate(
                c.judul_pelatihan,
                c.source_origin or "",
                int(c.masa_berlaku_tahun or 0),
            )
            rem_plan.append((c, cat, rsn))

        print(f"Will MOVE to Internal: {len(to_move)} (skipped already absent/moved: {skipped_missing})")
        print("  Move breakdown:", Counter(m["target_type"] for m in to_move))
        print("  Move by match_tier:", Counter(m["match_tier"] for m in to_move))
        print(f"Will REMAIN in Eksternal: {len(remaining)}")
        print("  Remain kategori breakdown:", Counter(x[1] for x in rem_plan))

        if not args.apply:
            print("DRY-RUN complete. Re-run with --apply after taking DB backup.")
            return 0

        rollback_data: Dict[str, Any] = {
            "executed_at": now_utc_naive().isoformat(),
            "moved": [],
            "updated_kategori": [],
            "failed": [],
        }
        actor = {"nid": "SYSTEM_MAINTENANCE", "username_nid": "SYSTEM_MAINTENANCE", "role": "admin", "id_user": None}

        # Group by (nid, target_type) to minimize overhead while preserving per-record savepoints inside service
        grouped: Dict[Tuple[str, str], List[int]] = {}
        for m in to_move:
            grouped.setdefault((m["nid"], m["target_type"]), []).append(m["eid"])

        moved_ok = 0
        moved_sert = 0
        moved_pel = 0
        failed_cnt = 0
        for (nid, target_type), eids in sorted(grouped.items()):
            for chunk_start in range(0, len(eids), 50):
                chunk = eids[chunk_start:chunk_start + 50]
                try:
                    res = reclassify_external_to_internal(
                        db=db,
                        payload={
                            "ids": chunk,
                            "nid": nid,
                            "target_type": target_type,
                            "create_pegawai_if_missing": False,
                        },
                        current_user=actor,
                        request=None,
                    )
                    for s in res.get("succeeded") or []:
                        rollback_data["moved"].append(s)
                        moved_ok += 1
                        if s.get("target_type") == "sertifikasi":
                            moved_sert += 1
                        else:
                            moved_pel += 1
                    for f in res.get("failed") or []:
                        rollback_data["failed"].append({"nid": nid, "target_type": target_type, **f})
                        failed_cnt += 1
                except Exception as exc:
                    db.rollback()
                    for eid in chunk:
                        rollback_data["failed"].append({"eid": eid, "nid": nid, "target_type": target_type, "error": str(exc)})
                        failed_cnt += 1

        # Update kategori_sertifikat on all active remaining sertifikat_eksternal (including any failed moves)
        still_active = (
            db.query(SertifikatEksternal)
            .filter(SertifikatEksternal.deleted_at.is_(None))
            .all()
        )
        kat_updated = 0
        kat_counts: Counter = Counter()
        for c in still_active:
            cat, _ = classify_ext_certificate(
                c.judul_pelatihan,
                c.source_origin or "",
                int(c.masa_berlaku_tahun or 0),
            )
            kat_counts[cat] += 1
            old_cat = (c.kategori_sertifikat or "").upper()
            if old_cat != cat:
                rollback_data["updated_kategori"].append({
                    "id": int(c.id_sertifikat_eksternal),
                    "old": old_cat,
                    "new": cat,
                })
                c.kategori_sertifikat = cat
                kat_updated += 1

        db.add(AuditLog(
            nid="SYSTEM_MAINTENANCE",
            nama="System Maintenance Script",
            role="admin",
            aksi="RECLASSIFY_EXT_6027_MASTER_SYNC",
            entitas="sertifikat_eksternal",
            entitas_id="batch_20261228",
            modul="sertifikasi",
            rincian=(
                f"Reklasifikasi manifest Okt+pegawai.xls: moved={moved_ok} "
                f"(sertifikasi={moved_sert}, pelatihan={moved_pel}), failed={failed_cnt}; "
                f"remaining_eksternal={len(still_active)} "
                f"(SERTIFIKASI={kat_counts['SERTIFIKASI']}, PELATIHAN={kat_counts['PELATIHAN']}, kat_updated={kat_updated})."
            )[:1000],
        ))
        db.commit()

        rb_path = Path(args.rollback_out)
        rb_path.parent.mkdir(parents=True, exist_ok=True)
        rb_path.write_text(json.dumps(rollback_data, ensure_ascii=False, indent=2), encoding="utf-8")

        print(f"APPLY DONE: moved={moved_ok} (sertifikasi={moved_sert}, pelatihan={moved_pel}), failed={failed_cnt}")
        print(f"REMAINING ACTIVE EKSTERNAL: {len(still_active)} -> {dict(kat_counts)} (updated={kat_updated})")
        print(f"Rollback snapshot written to: {rb_path}")
        return 0 if failed_cnt == 0 else 2
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
