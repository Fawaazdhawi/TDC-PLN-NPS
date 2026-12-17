# ============================================================================
# KATEGORI        : BACKEND SERVICE - UNDUH ARSIP .ZIP PER PEGAWAI
# FUNGSI          : Mengemas sertifikat pelatihan, sertifikasi kompetensi, dan
#                   opsional riwayat/arsip > 3 tahun milik satu pegawai ke
#                   dalam satu arsip `.zip` di memori beserta rekap Excel aman.
# CARI            : [CARI: download zip pegawai, build_pegawai_zip, arsip per pegawai]
# TITIK UBAH UTAMA: build_pegawai_zip
# ============================================================================

from __future__ import annotations

import io
import zipfile
from typing import Any, Dict, List, Optional, Set, Tuple

from fastapi import HTTPException
from openpyxl import Workbook
from sqlalchemy import or_
from sqlalchemy.orm import joinedload

from config.database import SessionLocal
from config.timeutil import today_wib
from models import Pelatihan, Pegawai, RiwayatSertifikasi, Sertifikasi
from services.audit_service import record_audit
from services.dokumen_service import read_dokumen_batch
from services.export_security import (
    MAX_BULK_ZIP_BYTES,
    MAX_BULK_ZIP_ITEMS,
    sanitize_spreadsheet_row,
)
from services.nid_utils import format_email_display, format_nid_display, is_synthetic_nid
from services.pdf_storage_service import _clean_filename_part, build_download_filename
from services.sertifikasi_service import _archive_cutoff

VALID_PEGAWAI_ZIP_SCOPES = frozenset({"all", "sertifikasi", "pelatihan"})


def _unique_arc_path(arc_path: str, suffix_token: str, used_paths: Set[str]) -> str:
    """Memastikan setiap jalur berkas di dalam arsip ZIP unik tanpa menimpa berkas lain."""
    if arc_path not in used_paths:
        used_paths.add(arc_path)
        return arc_path
    stem, ext = (arc_path[:-4], ".pdf") if arc_path.lower().endswith(".pdf") else (arc_path, ".pdf")
    candidate = f"{stem}_{suffix_token}{ext}"
    counter = 2
    while candidate in used_paths:
        candidate = f"{stem}_{suffix_token}_{counter}{ext}"
        counter += 1
    used_paths.add(candidate)
    return candidate


def _zip_filename_for_pegawai(peg: Pegawai, scope: str, include_history: bool) -> str:
    """Membentuk nama berkas .ZIP yang deskriptif dan aman untuk header unduhan."""
    nid_part = (
        "Tanpa_NID"
        if is_synthetic_nid(peg.nid)
        else (_clean_filename_part(peg.nid).upper() or "PEGAWAI")
    )
    nama_part = _clean_filename_part(peg.nama_lengkap) or "Pegawai"
    if scope == "pelatihan":
        scope_part = "Pelatihan"
    elif scope == "sertifikasi":
        scope_part = "Sertifikasi_Lengkap_Riwayat" if include_history else "Sertifikasi"
    else:
        scope_part = "Semua_Lengkap_Riwayat" if include_history else "Semua_Aktif"
    return f"Dokumen_{nid_part}_{nama_part}_{scope_part}.zip"


def build_pegawai_zip(
    id_pegawai: int,
    scope: str = "all",
    include_history: bool = True,
    include_excel: bool = True,
    actor_user: Optional[Dict[str, Any]] = None,
    request: Optional[Any] = None,
) -> Tuple[bytes, str, int, int]:
    """
    Mengemas dokumen PDF & ringkasan Excel milik satu pegawai ke dalam arsip `.zip` (`io.BytesIO`).
    - `scope='pelatihan'`: hanya bukti PDF pelatihan.
    - `scope='sertifikasi'`: sertifikasi kompetensi (opsional beserta riwayat & arsip > 3 thn).
    - `scope='all'`: sertifikasi + pelatihan, dengan opsi menyertakan riwayat perpanjangan & arsip > 3 thn.
    """
    norm_scope = str(scope or "all").strip().lower()
    if norm_scope not in VALID_PEGAWAI_ZIP_SCOPES:
        raise HTTPException(
            status_code=400,
            detail="Opsi unduh ZIP tidak valid. Pilih 'pelatihan', 'sertifikasi', atau 'all'.",
        )

    eff_include_history = bool(include_history) and norm_scope != "pelatihan"
    cutoff = _archive_cutoff(today_wib())

    db = SessionLocal()
    try:
        peg = (
            db.query(Pegawai)
            .options(joinedload(Pegawai.jabatan))
            .filter(Pegawai.id_pegawai == int(id_pegawai), Pegawai.deleted_at.is_(None))
            .first()
        )
        if not peg:
            raise HTTPException(status_code=404, detail="Data pegawai tidak ditemukan.")

        sert_aktif: List[Sertifikasi] = []
        sert_arsip: List[Sertifikasi] = []
        riwayat_rows: List[Tuple[RiwayatSertifikasi, Optional[Any]]] = []
        pelatihan_rows: List[Pelatihan] = []

        if norm_scope in ("all", "sertifikasi"):
            sert_q = (
                db.query(Sertifikasi)
                .options(joinedload(Sertifikasi.master_jenis))
                .filter(
                    Sertifikasi.id_pegawai == peg.id_pegawai,
                    Sertifikasi.deleted_at.is_(None),
                )
            )
            if not eff_include_history:
                sert_q = sert_q.filter(
                    or_(Sertifikasi.tgl_expired.is_(None), Sertifikasi.tgl_expired >= cutoff)
                )
            all_sert = sert_q.order_by(Sertifikasi.id_sertifikasi.asc()).all()
            for s in all_sert:
                if s.tgl_expired is not None and s.tgl_expired < cutoff:
                    sert_arsip.append(s)
                else:
                    sert_aktif.append(s)

            if eff_include_history:
                from models import MasterJenisSertifikasi

                riwayat_rows = (
                    db.query(RiwayatSertifikasi, MasterJenisSertifikasi)
                    .outerjoin(
                        MasterJenisSertifikasi,
                        RiwayatSertifikasi.id_jenis_sertifikasi == MasterJenisSertifikasi.id_jenis_sertifikasi,
                    )
                    .filter(RiwayatSertifikasi.id_pegawai == peg.id_pegawai)
                    .order_by(RiwayatSertifikasi.id_riwayat.desc())
                    .all()
                )

        if norm_scope in ("all", "pelatihan"):
            pelatihan_rows = (
                db.query(Pelatihan)
                .filter(
                    Pelatihan.id_pegawai == peg.id_pegawai,
                    Pelatihan.deleted_at.is_(None),
                )
                .order_by(Pelatihan.id_pelatihan.asc())
                .all()
            )

        total_records = len(sert_aktif) + len(sert_arsip) + len(riwayat_rows) + len(pelatihan_rows)
        if total_records > MAX_BULK_ZIP_ITEMS:
            raise HTTPException(
                status_code=400,
                detail=f"Jumlah dokumen pegawai ({total_records}) melebihi batas maksimal {MAX_BULK_ZIP_ITEMS} item per paket ZIP.",
            )

        doc_ids: List[int] = []
        for s in sert_aktif:
            if s.id_dokumen:
                doc_ids.append(int(s.id_dokumen))
        for s in sert_arsip:
            if s.id_dokumen:
                doc_ids.append(int(s.id_dokumen))
        for r, _m in riwayat_rows:
            if r.id_dokumen:
                doc_ids.append(int(r.id_dokumen))
        for p in pelatihan_rows:
            if p.id_dokumen:
                doc_ids.append(int(p.id_dokumen))

        docs_by_id = read_dokumen_batch(db, doc_ids) if doc_ids else {}

        available_pdf_count = sum(
            1
            for did in doc_ids
            if docs_by_id.get(did) and docs_by_id[did].get("bytes")
        )
        if available_pdf_count == 0:
            raise HTTPException(
                status_code=404,
                detail="Belum ada berkas PDF yang tersedia pada kategori yang dipilih untuk pegawai ini.",
            )

        raw_nid = peg.nid
        nid_disp = format_nid_display(raw_nid, "-")
        nama = peg.nama_lengkap
        email_disp = format_email_display(peg.email_korporat, "-")
        jabatan_nama = peg.jabatan.nama_jabatan if peg.jabatan else "-"
        kode_jab = peg.jabatan.kode_jabatan if peg.jabatan else "-"
        unit = peg.unit_kerja or "-"

        # Gunakan folder per kategori saat lebih dari satu kelompok berpotensi hadir
        use_subfolders = norm_scope == "all" or eff_include_history

        buf = io.BytesIO()
        used_paths: Set[str] = set()
        pdf_count = 0
        total_payload_bytes = 0

        wb = Workbook(write_only=True) if include_excel else None
        ws_profil = wb.create_sheet(title="Profil") if wb is not None else None
        if ws_profil is not None:
            ws_profil.append(["NID", "Nama Lengkap", "Unit Kerja", "Kode Jabatan", "Jabatan", "Email Korporat"])
            ws_profil.append(
                sanitize_spreadsheet_row([nid_disp, nama, unit, kode_jab, jabatan_nama, email_disp])
            )

        ws_sert = wb.create_sheet(title="Sertifikasi") if (wb is not None and norm_scope in ("all", "sertifikasi")) else None
        if ws_sert is not None:
            ws_sert.append(
                ["No", "Judul Sertifikasi", "Nomor Sertifikat", "Tahun", "Tgl Terbit", "Tgl Expired", "Status", "Status PDF", "Path ZIP"]
            )

        ws_hist = wb.create_sheet(title="Riwayat_dan_Arsip") if (wb is not None and eff_include_history) else None
        if ws_hist is not None:
            ws_hist.append(
                ["No", "Jenis Arsip", "Judul Sertifikasi", "Nomor Sertifikat", "Tahun", "Tgl Terbit", "Tgl Expired", "Status PDF", "Path ZIP"]
            )

        ws_lat = wb.create_sheet(title="Pelatihan") if (wb is not None and norm_scope in ("all", "pelatihan")) else None
        if ws_lat is not None:
            ws_lat.append(
                ["No", "Judul Pelatihan", "Penyelenggara", "Tahun", "Tgl Mulai", "Tgl Selesai", "Status PDF", "Path ZIP"]
            )

        def _write_pdf_entry(arc_path: str, doc_id: Optional[int], suffix_tok: str) -> Tuple[bool, str]:
            nonlocal pdf_count, total_payload_bytes
            doc = docs_by_id.get(int(doc_id)) if doc_id else None
            if not doc or not doc.get("bytes"):
                return False, ""
            raw_pdf = doc["bytes"]
            if total_payload_bytes + len(raw_pdf) > MAX_BULK_ZIP_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail="Total ukuran paket ZIP pegawai melebihi batas maksimal 80 MB.",
                )
            final_path = _unique_arc_path(arc_path, suffix_tok, used_paths)
            zf.writestr(final_path, raw_pdf)
            total_payload_bytes += len(raw_pdf)
            pdf_count += 1
            return True, final_path

        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for idx, s in enumerate(sert_aktif, start=1):
                base_fname = build_download_filename(raw_nid, nama, s.judul_sertifikasi or "Sertifikasi")
                target_path = f"Sertifikasi/{base_fname}" if use_subfolders else base_fname
                has_doc, written_path = _write_pdf_entry(
                    target_path, s.id_dokumen, f"{s.tahun_sertifikasi}_S{s.id_sertifikasi}"
                )
                if ws_sert is not None:
                    perm_s = s.is_permanent()
                    ws_sert.append(
                        sanitize_spreadsheet_row([
                            idx,
                            s.judul_sertifikasi,
                            s.nomor_sertifikat,
                            s.tahun_sertifikasi,
                            s.tgl_terbit.isoformat() if s.tgl_terbit else "",
                            "-" if perm_s else (s.tgl_expired.isoformat() if s.tgl_expired else ""),
                            "ALWAYS_ACTIVE" if perm_s else s.status_masa_berlaku,
                            "VALID" if has_doc else "BELUM_ADA_SCAN",
                            written_path if has_doc else "Scan PDF belum diunggah",
                        ])
                    )

            hist_idx = 0
            for s in sert_arsip:
                hist_idx += 1
                base_fname = build_download_filename(raw_nid, nama, s.judul_sertifikasi or "Sertifikasi")
                target_path = f"Riwayat_dan_Arsip/{base_fname}"
                has_doc, written_path = _write_pdf_entry(
                    target_path, s.id_dokumen, f"{s.tahun_sertifikasi}_A{s.id_sertifikasi}"
                )
                if ws_hist is not None:
                    ws_hist.append(
                        sanitize_spreadsheet_row([
                            hist_idx,
                            "Arsip > 3 Thn",
                            s.judul_sertifikasi,
                            s.nomor_sertifikat,
                            s.tahun_sertifikasi,
                            s.tgl_terbit.isoformat() if s.tgl_terbit else "",
                            s.tgl_expired.isoformat() if s.tgl_expired else "",
                            "VALID" if has_doc else "BELUM_ADA_SCAN",
                            written_path if has_doc else "Scan PDF belum diunggah",
                        ])
                    )

            for r, _m in riwayat_rows:
                hist_idx += 1
                base_fname = build_download_filename(raw_nid, nama, r.judul_sertifikasi_lama or "Riwayat_Sertifikasi")
                stem = base_fname[:-4] if base_fname.lower().endswith(".pdf") else base_fname
                target_path = f"Riwayat_dan_Arsip/{stem}_{r.tahun_sertifikasi_lama}.pdf"
                has_doc, written_path = _write_pdf_entry(
                    target_path, r.id_dokumen, f"R{r.id_riwayat}"
                )
                if ws_hist is not None:
                    ws_hist.append(
                        sanitize_spreadsheet_row([
                            hist_idx,
                            f"Perpanjangan ke-{int(r.perpanjangan_ke or 0)}" if r.perpanjangan_ke else "Perpanjangan",
                            r.judul_sertifikasi_lama,
                            r.nomor_sertifikat_lama,
                            r.tahun_sertifikasi_lama,
                            r.tgl_terbit_lama.isoformat() if r.tgl_terbit_lama else "",
                            r.tgl_expired_lama.isoformat() if r.tgl_expired_lama else "",
                            "VALID" if has_doc else "BELUM_ADA_SCAN",
                            written_path if has_doc else "Scan PDF belum diunggah",
                        ])
                    )

            for idx, p in enumerate(pelatihan_rows, start=1):
                base_fname = build_download_filename(raw_nid, nama, p.judul_pelatihan or "Pelatihan")
                target_path = f"Pelatihan/{base_fname}" if use_subfolders else base_fname
                has_doc, written_path = _write_pdf_entry(
                    target_path, p.id_dokumen, f"{p.tahun_pelaksanaan}_P{p.id_pelatihan}"
                )
                if ws_lat is not None:
                    ws_lat.append(
                        sanitize_spreadsheet_row([
                            idx,
                            p.judul_pelatihan,
                            p.penyelenggara or "PLN Corporate University",
                            p.tahun_pelaksanaan,
                            p.tgl_mulai.isoformat() if p.tgl_mulai else "",
                            p.tgl_selesai.isoformat() if p.tgl_selesai else "",
                            "VALID" if has_doc else "BELUM_ADA_SCAN",
                            written_path if has_doc else "Scan PDF belum diunggah",
                        ])
                    )

            if wb is not None:
                xl_buf = io.BytesIO()
                wb.save(xl_buf)
                wb.close()
                xl_bytes = xl_buf.getvalue()
                if total_payload_bytes + len(xl_bytes) > MAX_BULK_ZIP_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail="Total ukuran paket ZIP pegawai melebihi batas maksimal 80 MB.",
                    )
                rekap_fname = f"Rekap_Dokumen_{_clean_filename_part(nama) or 'Pegawai'}.xlsx"
                zf.writestr(rekap_fname, xl_bytes)

        zip_fname = _zip_filename_for_pegawai(peg, norm_scope, eff_include_history)
        record_audit(
            aksi="DOWNLOAD_PEGAWAI_ZIP",
            entitas="pegawai",
            entitas_id=peg.id_pegawai,
            rincian=(
                f"Unduh paket ZIP pegawai {peg.nama_lengkap} ({nid_disp}) "
                f"[scope={norm_scope}, include_history={eff_include_history}, pdf={pdf_count}/{total_records}]"
            ),
            user=actor_user,
            request=request,
            db=db,
            modul="sertifikasi",
            changes={
                "scope": norm_scope,
                "include_history": eff_include_history,
                "pdf_count": pdf_count,
                "total_records": total_records,
                "filename": zip_fname,
            },
        )
        db.commit()
        return buf.getvalue(), zip_fname, total_records, pdf_count
    finally:
        db.close()
