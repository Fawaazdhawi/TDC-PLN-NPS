# ============================================================================
# KATEGORI        : BACKEND CONTROLLER - PENGINGAT EMAIL & CRON HARIAN
# FUNGSI          : Pemindaian kandidat jatuh tempo TDC 2x (H-60 & H-30), pengiriman
#                   email notifikasi idempoten, pratinjau HTML, dan Vercel Cron harian.
# CARI            : [CARI: pengingat email, cron-daily, CRON_SECRET, H-60 H-30, send-reminders, log email]
# TITIK UBAH UTAMA: verify_cron_secret, trigger_email_reminder_scan, scan_email_candidates, send_email_reminders, cron_daily_email_reminder
# ============================================================================

"""
Controller Pengingat Email TDC 2x (H-60 & H-30) + CC Tim Perencanaan TDC
PIC: Ahmad Dafa Salam (Dafa)
"""

import hmac
import logging
import os
import re
import uuid
from typing import Dict, Any, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from config.settings import is_strict_env, settings
from services.rbac_middleware import require_admin, require_admin_or_staff, require_report_access
from services.audit_service import record_audit
from services import email_service as mail
from services.task_queue_backend import get_task_queue_backend

logger = logging.getLogger("tdc.email.cron")


def verify_cron_secret(request: Request, authorization: Optional[str] = Header(None)) -> None:
    """
    Endpoint cron hanya boleh dipanggil penjadwal resmi.
    - Di staging/production (is_strict_env): CRON_SECRET wajib diset dan cocok Bearer.
    - Di dev/test jika CRON_SECRET kosong: hanya izinkan loopback (127.0.0.1 / ::1 / localhost / testclient).
    """
    secret = settings.cron_secret
    if not secret:
        if is_strict_env():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="CRON_SECRET belum di-set di environment staging/produksi; pengingat otomatis tidak dijalankan.",
            )
        client_host = (request.client.host if request.client else "").strip().lower()
        if client_host not in ("127.0.0.1", "::1", "localhost", "testclient"):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="CRON_SECRET wajib diisi untuk akses cron non-loopback.",
            )
        return
    expected = f"Bearer {secret}"
    if not authorization or not hmac.compare_digest(authorization.strip(), expected):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Cron secret tidak valid.")


router = APIRouter(prefix="/api/notifications/email", tags=["3. Pengingat Email H-60 & H-30 + CC Tim Perencanaan TDC"])


def _summary_message(r: Dict[str, Any], prefix: str) -> str:
    parts = [f"{prefix}: {r['emails_triggered_count']} email diproses"]
    if r.get("emails_failed_count"):
        parts.append(f"{r['emails_failed_count']} gagal kirim")
    parts.append(f"{r['skipped_already_notified_count']} dilewati (sudah dikirim periode ini)")
    if r.get("blocked_by_allowlist_count"):
        parts.append(f"{r['blocked_by_allowlist_count']} ditahan allowlist uji")
    if r.get("deferred_to_next_run_count"):
        parts.append(f"{r['deferred_to_next_run_count']} ditunda ke putaran berikutnya")
    if not r.get("smtp_aktif"):
        parts.append("SMTP belum aktif — email hanya disimulasikan")
    return ", ".join(parts) + "."


@router.post("/trigger-scan", summary="Jalankan pemindaian pengingat sekarang (idempoten, default TDC_2X: H-60 & H-30)")
def trigger_email_reminder_scan(
    request: Request,
    background_tasks: BackgroundTasks,
    force_resend: bool = False,
    schedule_mode: str = "TDC_2X",
    async_job: bool = Query(False, description="true = jalankan scan & kirim email di TaskQueue secara asinkron"),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    """
    Menjalankan aturan yang sama dengan cron harian (mode TDC_2X: hanya 2x kirim pada H-60 & H-30).
    Pengingat yang sudah terkirim pada periodenya TIDAK dikirim ulang.
    force_resend=true hanya untuk Admin (uji kirim ulang).
    """
    if force_resend and current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Kirim ulang paksa hanya untuk Admin TDC.")
    queue = get_task_queue_backend()
    if async_job:
        job_id = queue.enqueue(
            mail.run_daily_email_reminder_scan,
            force_resend=force_resend,
            schedule_mode=schedule_mode,
            background_tasks=background_tasks,
            task_name="email_trigger_scan",
            owner_user_id=current_user.get("id_user"),
        )
        record_audit("PINDAI_PENGINGAT", "Email", job_id, f"Pemindaian asinkron dijadwalkan ({schedule_mode})", current_user, request)
        return {"status": "queued", "job_id": job_id, "message": "Pemindaian email dijadwalkan pada TaskQueue."}
    job_id, result = queue.run_tracked(
        mail.run_daily_email_reminder_scan,
        force_resend=force_resend,
        schedule_mode=schedule_mode,
        task_name="email_trigger_scan",
        owner_user_id=current_user.get("id_user"),
    )
    record_audit("PINDAI_PENGINGAT", "Email", None,
                 _summary_message(result, "Pemindaian manual" + (" (paksa)" if force_resend else "")), current_user, request)
    return {
        "status": "success",
        "job_id": job_id,
        "message": _summary_message(result, "Pemindaian selesai"),
        "result": result,
        "mvc_trace": {"view_origin": "ReminderPanelView", "controller": "EmailNotificationController.trigger_scan",
                      "model_queried": "SertifikasiModel -> EmailNotificationModel (log_notifikasi_email)"},
    }


@router.get("/scan-candidates", summary="Langkah 1: Scan daftar kandidat jatuh tempo (H-60 & H-30) tanpa mengirim email")
def scan_email_candidates(
    schedule_mode: str = "TDC_2X",
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    """
    Memindai sertifikat yang masuk jendela H-60 (31-60 hari) dan H-30 (20-30 hari) tanpa mengirim email,
    sehingga admin dapat memeriksa daftar kandidat sebelum menekan tombol Kirim Email.
    """
    return mail.scan_reminder_candidates(schedule_mode=schedule_mode)


class SendRemindersRequest(BaseModel):
    schedule_mode: str = Field(default="TDC_2X", description="TDC_2X (H-60 & H-30) atau DEFAULT")
    force_resend: bool = Field(default=False, description="Khusus Admin: kirim ulang meski sudah terkirim")
    only_ids: Optional[list[int]] = Field(default=None, description="Opsional: filter ID sertifikasi tertentu")


# Mengirim email pengingat batch untuk kandidat jatuh tempo melalui TaskQueue
@router.post("/send-reminders", summary="Langkah 2: Kirim email notifikasi untuk kandidat jatuh tempo (H-60 & H-30)")
def send_email_reminders(
    request: Request,
    background_tasks: BackgroundTasks,
    payload: Optional[SendRemindersRequest] = None,
    schedule_mode: str = "TDC_2X",
    force_resend: bool = False,
    async_job: bool = Query(False, description="true = jalankan di TaskQueue secara asinkron"),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    mode = payload.schedule_mode if payload else schedule_mode
    force = payload.force_resend if payload else force_resend
    only_ids = payload.only_ids if payload else None
    if force and current_user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Kirim ulang paksa hanya untuk Admin TDC.")
    queue = get_task_queue_backend()
    if async_job:
        job_id = queue.enqueue(
            mail.run_daily_email_reminder_scan,
            force_resend=force,
            only_ids=only_ids,
            schedule_mode=mode,
            background_tasks=background_tasks,
            task_name="email_send_reminders",
            owner_user_id=current_user.get("id_user"),
        )
        record_audit("KIRIM_PENGINGAT_TDC", "Email", job_id, f"Pengiriman email mode {mode} dijadwalkan", current_user, request)
        return {"status": "queued", "job_id": job_id, "message": f"Pengiriman email ({mode}) dijadwalkan."}
    job_id, result = queue.run_tracked(
        mail.run_daily_email_reminder_scan,
        force_resend=force,
        only_ids=only_ids,
        schedule_mode=mode,
        task_name="email_send_reminders",
        owner_user_id=current_user.get("id_user"),
    )
    record_audit(
        "KIRIM_PENGINGAT_TDC",
        "Email",
        mode,
        _summary_message(result, f"Pengiriman email mode {mode}"),
        current_user,
        request,
    )
    return {
        "status": "success",
        "job_id": job_id,
        "message": _summary_message(result, f"Pengiriman email ({mode}) selesai"),
        "total_emails_dispatched": result.get("emails_triggered_count", 0),
        "emails_triggered_count": result.get("emails_triggered_count", 0),
        "result": result,
    }


@router.get("/logs", summary="Riwayat log pengiriman email pengingat")
def get_email_notification_logs(
    limit: int = 500,
    current_user: Dict[str, Any] = Depends(require_report_access),
) -> Dict[str, Any]:
    logs = mail.list_email_notification_logs(limit=min(max(1, limit), 2000))
    cfg = mail.smtp_config()
    oauth_on = mail.google_oauth_enabled()
    smtp_from = cfg.get("from", "")
    if oauth_on:
        try:
            from services.reservasi.google_oauth_email import get_google_oauth_status
            oauth_email = get_google_oauth_status().get("email", "")
            if oauth_email:
                smtp_from = oauth_email
        except Exception:
            pass
    return {
        "status": "success",
        "total_logs": len(logs),
        "cc_tim_perencanaan_default": mail.get_cc_tim_perencanaan_tdc(),
        "smtp_aktif": mail.smtp_enabled(),
        "smtp_source": "google_oauth" if oauth_on else cfg.get("source", "env"),
        "smtp_from": smtp_from,
        "allowlist_aktif": bool(mail._allowlist()),
        "allowlist": mail.allowlist_masked(),
        "jadwal": {
            "H-60": "1x pada jendela H-60 (sisa 31–60 hari)",
            "H-30": "1x pada jendela H-30 (sisa 20–30 hari)",
            "cron": "Setiap pagi 09.00–10.00 WIB (Vercel Cron 02:00 UTC) — hanya mengirim H-60 & H-30 (maks. 2x per sertifikat)",
        },
        "logs": logs,
    }


@router.get("/rencana", summary="Pratinjau pengingat yang jatuh tempo hari ini (tanpa mengirim)")
def get_reminder_plan(
    schedule_mode: str = "TDC_2X",
    current_user: Dict[str, Any] = Depends(require_admin_or_staff),
) -> Dict[str, Any]:
    from config.database import SessionLocal, init_database
    from config.timeutil import today_wib
    mode = (schedule_mode or "TDC_2X").strip().upper()
    init_database()
    db = SessionLocal()
    try:
        due_certs = mail._query_due_sertifikasi_candidates(db, today=today_wib(), schedule_mode=mode)
        plan = mail.plan_reminders(due_certs, schedule_mode=mode)
        claimed = mail._already_claimed_keys(db, [int(c["id_sertifikasi"]) for c, _, _ in plan])
    finally:
        db.close()
    rows = []
    for c, tier, key in plan:
        rows.append({
            "id_sertifikasi": c["id_sertifikasi"], "nid": c["nid"], "nama_lengkap": c["nama_lengkap"],
            "judul_sertifikasi": c["judul_sertifikasi"], "email_korporat": c.get("email_korporat"),
            "tgl_expired": c["tgl_expired"], "sisa_hari": c["sisa_hari"], "tipe_pengingat": tier,
            "status_rencana": "SUDAH_TERKIRIM" if mail._is_key_claimed(claimed, int(c["id_sertifikasi"]), tier, key, mode)
            else ("DITAHAN_ALLOWLIST" if not mail.is_recipient_allowed(c.get("email_korporat") or "") else "AKAN_DIKIRIM"),
        })
    return {"status": "success", "schedule_mode": mode, "total": len(rows), "data": rows}


class TestEmailRequest(BaseModel):
    to: str = Field(..., description="Alamat email tujuan uji")
    tipe: str = Field("H-30", description="Tipe pengingat: H-60 atau H-30 (mendukung H-7 / EXPIRED untuk kompatibilitas uji)")


@router.post("/test", summary="Kirim email UJI ke satu alamat (Admin) — verifikasi SMTP produksi")
def send_test_email_endpoint(payload: TestEmailRequest, request: Request,
                             current_user: Dict[str, Any] = Depends(require_admin)) -> Dict[str, Any]:
    to = payload.to.strip()
    if not re.match(r"^[\w.+-]+@[\w-]+(\.[\w-]+)+$", to):
        raise HTTPException(status_code=400, detail="Format alamat email tidak valid.")
    if not mail.is_recipient_allowed(to):
        raise HTTPException(status_code=403, detail="Alamat ini tidak ada di EMAIL_RECIPIENT_ALLOWLIST (mode uji). "
                            f"Isi allowlist saat ini: {', '.join(mail.allowlist_masked()) or '-'}.")
    res = mail.send_test_email(to, payload.tipe.upper())
    record_audit("UJI_EMAIL", "Email", None, f"Uji SMTP ke {to}: {res['mode']}", current_user, request)
    return {"status": "success" if res["terkirim"] else "error", **res}


@router.get("/preview", response_class=HTMLResponse, summary="Pratinjau tampilan email pengingat")
def preview_email(tipe: str = "H-30", current_user: Dict[str, Any] = Depends(require_admin_or_staff)):
    from datetime import timedelta
    from config.timeutil import today_wib
    tipe = tipe.upper() if tipe.upper() in mail.TIER_LABEL else "H-30"
    sisa = {"H-60": 45, "H-30": 25, "H-20": 15, "H-7": 5, "EXPIRED": -3}[tipe]
    exp = today_wib() + timedelta(days=sisa)
    cert = {"nid": "9510004D", "nama_lengkap": "Contoh Pegawai", "kode_sertifikasi": "SKT-KIT-01",
            "judul_sertifikasi": "Sertifikasi Kompetensi Pemeliharaan Turbin Uap Level 3", "nomor_sertifikat": "No. 088/DJK/2023",
            "masa_berlaku_tahun": 3, "tgl_terbit": exp.replace(year=exp.year - 3).isoformat(), "tgl_expired": exp.isoformat(),
            "sisa_hari": sisa}
    return HTMLResponse(mail.render_official_email_html(cert, tipe), headers={"Cache-Control": "no-store"})


@router.get("/cron-daily", summary="Vercel Cron harian 09.00–10.00 WIB (02:00 UTC) — Jadwal TDC 2x (H-60 & H-30)")
def cron_daily_email_reminder(
    background_tasks: BackgroundTasks,
    schedule_mode: str = "TDC_2X",
    async_job: bool = Query(False, description="true = jadwalkan cron via TaskQueue"),
    _: None = Depends(verify_cron_secret),
) -> Dict[str, Any]:
    """Dipanggil Vercel Cron. Dilindungi CRON_SECRET dan SELALU idempoten (mode TDC_2X: hanya H-60 & H-30, masing-masing 1x)."""
    retention_res: Dict[str, Any] = {"status": "skipped"}
    queue = get_task_queue_backend()
    if async_job:
        job_id = queue.enqueue(
            mail.run_daily_email_reminder_scan,
            force_resend=False,
            schedule_mode=schedule_mode,
            background_tasks=background_tasks,
            task_name="cron_daily_email",
        )
        return {"status": "queued", "job_id": job_id, "cron_schedule": "02:00 UTC / 09.00–10.00 WIB (Harian · TDC_2X: H-60 & H-30)"}
    try:
        job_id, result = queue.run_tracked(
            mail.run_daily_email_reminder_scan,
            force_resend=False,
            schedule_mode=schedule_mode,
            task_name="cron_daily_email",
        )
        record_audit("CRON_PENGINGAT", "Email", None, _summary_message(result, "Cron harian"))
        try:
            from services.reservasi.presensi_service import run_presensi_photo_retention_purge

            ret_days = settings.presensi_photo_retention_days
            _, retention_res = queue.run_tracked(
                run_presensi_photo_retention_purge,
                retention_days=ret_days,
                task_name="cron_presensi_photo_retention",
            )
            if retention_res.get("purged_photos", 0) > 0:
                record_audit(
                    "CRON_PURGE_FOTO_PRESENSI",
                    "Presensi",
                    None,
                    f"Auto-purge retensi H+{ret_days}: {retention_res['purged_photos']} foto dari {retention_res['purged_agendas']} agenda ({retention_res['freed_bytes']} bytes dibebaskan).",
                )
        except Exception:
            err_id = uuid.uuid4().hex[:10]
            logger.exception("[CRON] Retensi foto presensi gagal [%s]", err_id)
            retention_res = {
                "status": "error",
                "message": "Retensi foto presensi mengalami kendala internal.",
                "error_id": err_id,
            }

        return {
            "status": "success",
            "job_id": job_id,
            "message": _summary_message(result, "Vercel Cron harian"),
            "result": result,
            "presensi_photo_retention": retention_res,
            "cron_schedule": "02:00 UTC / 09.00–10.00 WIB (Harian · TDC_2X: H-60 & H-30)",
        }
    except Exception:
        err_id = uuid.uuid4().hex[:10]
        logger.exception("[CRON] Scan pengingat gagal [%s]", err_id)
        return {
            "status": "partial_error",
            "message": f"Eksekusi scan pengingat menghadapi kendala internal (ref: {err_id}).",
            "error_id": err_id,
            "presensi_photo_retention": retention_res,
            "cron_schedule": "02:00 UTC / 09.00–10.00 WIB (Harian · TDC_2X: H-60 & H-30)",
        }
