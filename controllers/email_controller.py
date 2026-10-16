"""
Controller Notifikasi Email Korporat Otomatis (H-60 & H-30) + CC Tim Perencanaan TDC
PIC: Ahmad Dafa Salam (Dafa) — Day 3 (Sprint Selasa–Jumat)
Referensi Diagram: diagram_aset/mvc_4_dashboard_manajemen_email.png (Alur B)
"""

import hmac
import os
from typing import Dict, Any, Optional
from fastapi import APIRouter, Depends, Header, HTTPException, status

from services.rbac_middleware import require_admin_or_staff, require_report_access
from services.auth_service import is_production
from services.email_service import (
    run_daily_email_reminder_scan,
    list_email_notification_logs,
    CC_TIM_PERENCANAAN_TDC
)


def verify_cron_secret(authorization: Optional[str] = Header(None)) -> None:
    """
    Endpoint cron hanya boleh dipanggil oleh penjadwal resmi.
    Vercel Cron otomatis mengirim header 'Authorization: Bearer <CRON_SECRET>' bila env CRON_SECRET di-set.
    """
    secret = os.getenv("CRON_SECRET", "").strip()
    if not secret:
        if is_production():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="CRON_SECRET belum di-set di environment Vercel; pengingat otomatis tidak dijalankan."
            )
        return  # Pengembangan lokal tanpa secret
    expected = f"Bearer {secret}"
    if not authorization or not hmac.compare_digest(authorization.strip(), expected):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Cron secret tidak valid.")

router = APIRouter(
    prefix="/api/notifications/email",
    tags=["3. Notifikasi Email Otomatis H-60 & H-30 + CC Tim Perencanaan TDC (Dafa - Day 3)"]
)


@router.post(
    "/trigger-scan",
    summary="Jalankan Pengecekan & Pengiriman Pengingat Email Otomatis"
)
def trigger_email_reminder_scan(
    force_resend: bool = False,
    current_user: Dict[str, Any] = Depends(require_admin_or_staff)
) -> Dict[str, Any]:
    """
    Mengimplementasikan Alur B pada Diagram MVC 4 (mvc_4_dashboard_manajemen_email.png):
    - Memindai tabel `sertifikasi` untuk mencari sertifikat dengan sisa masa berlaku <= 60 hari (H-60),
      <= 30 hari (H-30), atau sudah lewat (EXPIRED).
    - Mengirim email pengingat ke `pegawai.email_korporat` dan CC ke `perencanaan.tdc@plnnusantarapower.co.id`.
    - Mencatat bukti pengiriman ke tabel `log_notifikasi_email` agar tidak terkirim ganda.
    """
    scan_result = run_daily_email_reminder_scan(force_resend=force_resend)
    return {
        "status": "success",
        "message": (
            f"Pemindaian pengingat email selesai: {scan_result['emails_triggered_count']} email dikirim "
            f"(CC: {CC_TIM_PERENCANAAN_TDC}), {scan_result['skipped_already_notified_count']} dilewati karena sudah pernah dikirim."
        ),
        "result": scan_result,
        "mvc_trace": {
            "view_origin": "ReminderPanelView / CronScheduler (07:30 WIB)",
            "controller": "EmailNotificationController.trigger_scan",
            "model_queried": "SertifikasiModel -> EmailNotificationModel (log_notifikasi_email)",
            "next_view": "EmailTemplateView & ReminderPanelView"
        }
    }


@router.get(
    "/logs",
    summary="Lihat Riwayat Log Pengiriman Email Pengingat (log_notifikasi_email)"
)
def get_email_notification_logs(
    current_user: Dict[str, Any] = Depends(require_report_access)
) -> Dict[str, Any]:
    """Mengambil seluruh daftar riwayat pengiriman notifikasi email untuk ditampilkan di ReminderPanelView."""
    logs = list_email_notification_logs()
    return {
        "status": "success",
        "total_logs": len(logs),
        "cc_tim_perencanaan_default": CC_TIM_PERENCANAAN_TDC,
        "logs": logs,
        "mvc_trace": {
            "view_target": "ReminderPanelView",
            "controller": "EmailNotificationController.get_logs",
            "model_queried": "EmailNotificationModel (log_notifikasi_email)"
        }
    }


@router.get(
    "/cron-daily",
    summary="Vercel Cron Trigger Otomatis Harian (07:30 WIB / 00:30 UTC)"
)
def cron_daily_email_reminder(_: None = Depends(verify_cron_secret)) -> Dict[str, Any]:
    """
    Endpoint khusus yang dipanggil secara terjadwal oleh Vercel Cron.
    Dilindungi CRON_SECRET dan SELALU idempoten (tanpa force_resend) agar pegawai tidak menerima
    pengingat ganda. Kirim ulang paksa hanya bisa lewat tombol Admin/Staff (trigger-scan).
    """
    try:
        scan_result = run_daily_email_reminder_scan(force_resend=False)
        return {
            "status": "success",
            "message": (
                f"Vercel Cron harian sukses: {scan_result['emails_triggered_count']} email dikirim "
                f"(CC: {CC_TIM_PERENCANAAN_TDC}), {scan_result['skipped_already_notified_count']} dilewati (idempotent)."
            ),
            "result": scan_result,
            "cron_schedule": "00:30 UTC / 07:30 WIB (Harian)",
            "mvc_trace": {
                "view_origin": "Cloud Scheduler / Vercel Cron (30 0 * * *)",
                "controller": "EmailNotificationController.cron_daily_email_reminder",
                "model_queried": "SertifikasiModel -> EmailNotificationModel (log_notifikasi_email)",
                "next_view": "EmailTemplateView & ReminderPanelView"
            }
        }
    except Exception as exc:
        print(f"[CRON] Scan pengingat gagal: {exc!r}")
        return {
            "status": "partial_error",
            "message": "Eksekusi scan reminder menghadapi kendala. Periksa log Vercel.",
            "cron_schedule": "00:30 UTC / 07:30 WIB (Harian)"
        }

