"""
Controller Notifikasi Email Korporat Otomatis (H-60 & H-30) + CC Tim Perencanaan TDC
PIC: Ahmad Dafa Salam (Dafa) — Day 3 (Sprint Selasa–Jumat)
Referensi Diagram: diagram_aset/mvc_4_dashboard_manajemen_email.png (Alur B)
"""

from typing import Dict, Any, Optional
from fastapi import APIRouter, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from services.rbac_middleware import get_current_user, security_scheme
from services.email_service import (
    run_daily_email_reminder_scan,
    list_email_notification_logs,
    CC_TIM_PERENCANAAN_TDC
)

def get_demo_or_auth_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme)
) -> Dict[str, Any]:
    if credentials and credentials.credentials:
        return get_current_user(credentials)
    # Fallback aman demo mode (Admin TDC)
    return {"role": "admin", "nid": "8810001A", "nama_lengkap": "Admin TDC"}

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
    current_user: Dict[str, Any] = Depends(get_demo_or_auth_user)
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
    current_user: Dict[str, Any] = Depends(get_demo_or_auth_user)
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
def cron_daily_email_reminder(force_resend: bool = False) -> Dict[str, Any]:
    """
    Endpoint khusus yang dipanggil secara terjadwal oleh Vercel Cron setiap hari jam 07:30 WIB (00:30 UTC).
    Menjalankan pemindaian sertifikasi H-60 dan H-30 otomatis tanpa perlu otentikasi interaktif.
    """
    try:
        scan_result = run_daily_email_reminder_scan(force_resend=force_resend)
        return {
            "status": "success",
            "message": (
                f"Vercel Cron harian sukses: {scan_result['emails_triggered_count']} email dikirim "
                f"(CC: {CC_TIM_PERENCANAAN_TDC}), {scan_result['skipped_already_notified_count']} dilewati (idempotent)."
            ),
            "result": scan_result,
            "cron_schedule": "00:30 UTC / 07:30 WIB (Harian)",
            "mvc_trace": {
                "view_origin": "Vercel Cron Scheduler (30 0 * * *)",
                "controller": "EmailNotificationController.cron_daily_email_reminder",
                "model_queried": "SertifikasiModel -> EmailNotificationModel (log_notifikasi_email)",
                "next_view": "EmailTemplateView & ReminderPanelView"
            }
        }
    except Exception as exc:
        return {
            "status": "partial_error",
            "message": f"Eksekusi scan reminder menghadapi kendala: {str(exc)}",
            "error_detail": repr(exc),
            "cron_schedule": "00:30 UTC / 07:30 WIB (Harian)"
        }

