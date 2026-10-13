"""
Service Pengiriman Notifikasi Email Otomatis (H-60, H-30, & Expired) via SMTP
Beserta CC ke Tim Perencanaan TDC & Pencatatan ke Tabel `log_notifikasi_email`
PIC: Ahmad Dafa Salam (Dafa) — Day 3 (Sprint Selasa–Jumat)
Referensi Diagram: diagram_aset/mvc_4_dashboard_manajemen_email.png (Alur B)
"""

import os
import smtplib
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Dict, Any, List, Optional

from services.auth_service import get_mysql_connection
from services.sertifikasi_service import list_all_sertifikasi

# Konfigurasi SMTP & Email CC Tim Perencanaan TDC (Sesuai Keputusan Mas Risanto)
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM_EMAIL = os.getenv("SMTP_FROM_EMAIL", "noreply.tdc@plnnusantarapower.co.id")
CC_TIM_PERENCANAAN_TDC = os.getenv(
    "CC_TIM_PERENCANAAN_TDC",
    "perencanaan.tdc@plnnusantarapower.co.id"
)

EMAIL_OUTBOX_DIR = os.path.join("storage", "email_outbox")
os.makedirs(EMAIL_OUTBOX_DIR, exist_ok=True)

# State memori cadangan untuk tabel `log_notifikasi_email`
FALLBACK_EMAIL_LOGS: List[Dict[str, Any]] = []


def classify_reminder_tier(sisa_hari: int) -> Optional[str]:
    """
    Menentukan kategori pengingat email berdasarkan sisa hari masa berlaku sertifikat:
    - H-60    : 31 s.d. 60 hari sebelum expired (Pengingat Penganggaran Awal)
    - H-30    : 0 s.d. 30 hari sebelum expired (Pengingat Mendesak + Tindak Lanjut Telepon TDC)
    - EXPIRED : < 0 hari (Sertifikat Sudah Mati)
    - None    : > 60 hari (Masih Aman / Belum Perlu Dikirim Pengingat)
    """
    if sisa_hari < 0:
        return "EXPIRED"
    if sisa_hari <= 30:
        return "H-30"
    if sisa_hari <= 60:
        return "H-60"
    return None


def render_official_email_html(cert: Dict[str, Any], tipe_pengingat: str) -> str:
    """
    [Layer View: EmailTemplateView]
    Merender surat elektronik HTML berformat resmi PT PLN Nusantara Power Services (Divisi TDC).
    """
    sisa = int(cert["sisa_hari"])
    if tipe_pengingat == "EXPIRED":
        badge_color = "#DC2626"
        header_alert = f"PERINGATAN: SERTIFIKAT KOMPETENSI TELAH EXPIRED ({abs(sisa)} HARI LALU)"
    elif tipe_pengingat == "H-30":
        badge_color = "#D97706"
        header_alert = f"PENGINGAT MENDESAK (H-30): SERTIFIKAT AKAN EXPIRED DALAM {sisa} HARI"
    else:
        badge_color = "#0284C7"
        header_alert = f"PEMBERITAHUAN AWAL (H-60): SERTIFIKAT AKAN EXPIRED DALAM {sisa} HARI"

    return f"""<!DOCTYPE html>
<html lang="id">
<head>
  <meta charset="UTF-8">
  <title>Notifikasi Masa Berlaku Sertifikasi — PT PLN Nusantara Power Services</title>
</head>
<body style="font-family: 'Segoe UI', Arial, sans-serif; background:#F8FAFC; padding:24px; color:#1E293B;">
  <div style="max-width:640px; margin:0 auto; background:#FFFFFF; border:1px solid #CBD5E1; border-radius:10px; overflow:hidden;">
    <div style="background:#005682; color:#FFFFFF; padding:18px 24px;">
      <div style="font-size:12px; color:#BAE6FD; font-weight:bold;">PT PLN NUSANTARA POWER SERVICES — DIVISI TDC</div>
      <div style="font-size:18px; font-weight:bold; margin-top:4px;">Sistem Monitoring Pelatihan &amp; Sertifikasi Pegawai</div>
    </div>
    <div style="background:{badge_color}; color:#FFFFFF; padding:10px 24px; font-size:13px; font-weight:bold;">
      {header_alert}
    </div>
    <div style="padding:24px;">
      <p>Yth. Bapak/Ibu <strong>{cert['nama_lengkap']}</strong> (NID: <strong>{cert['nid']}</strong>),</p>
      <p>Melalui email korporat ini, Sistem Monitoring Divisi Training &amp; Development Center (TDC) menginformasikan bahwa sertifikasi kompetensi Anda mendekati/melewati batas masa berlaku dengan rincian berikut:</p>
      <table style="width:100%; border-collapse:collapse; margin:16px 0; font-size:14px;">
        <tr>
          <td style="padding:8px 12px; border:1px solid #E2E8F0; background:#F1F5F9; font-weight:bold; width:38%;">Kode &amp; Judul Sertifikasi</td>
          <td style="padding:8px 12px; border:1px solid #E2E8F0;">[{cert['kode_sertifikasi']}] {cert['judul_sertifikasi']}</td>
        </tr>
        <tr>
          <td style="padding:8px 12px; border:1px solid #E2E8F0; background:#F1F5F9; font-weight:bold;">Nomor Sertifikat</td>
          <td style="padding:8px 12px; border:1px solid #E2E8F0;">{cert['nomor_sertifikat']}</td>
        </tr>
        <tr>
          <td style="padding:8px 12px; border:1px solid #E2E8F0; background:#F1F5F9; font-weight:bold;">Masa Berlaku Standar</td>
          <td style="padding:8px 12px; border:1px solid #E2E8F0;">{cert['masa_berlaku_tahun']} Tahun (Terbit: {cert['tgl_terbit']})</td>
        </tr>
        <tr>
          <td style="padding:8px 12px; border:1px solid #E2E8F0; background:#F1F5F9; font-weight:bold;">Tanggal Kadaluarsa (Expired)</td>
          <td style="padding:8px 12px; border:1px solid #E2E8F0; font-weight:bold; color:{badge_color};">{cert['tgl_expired']} (Sisa: {sisa} Hari)</td>
        </tr>
      </table>
      <p style="font-size:13.5px; line-height:1.5;">
        <strong>Tembusan (CC) ke Tim Perencanaan TDC ({CC_TIM_PERENCANAAN_TDC}):</strong><br>
        Notifikasi ini juga ditembuskan secara otomatis kepada Tim Perencanaan TDC untuk keperluan penganggaran (<em>budgeting</em>) dan penjadwalan perpanjangan sertifikasi.
      </p>
    </div>
    <div style="background:#F1F5F9; padding:12px 24px; font-size:12px; color:#64748B; text-align:center;">
      Email Otomatis — Divisi TDC PT PLN Nusantara Power Services
    </div>
  </div>
</body>
</html>"""


def is_already_sent(id_sertifikasi: int, tipe_pengingat: str) -> bool:
    """Mengecek apakah notifikasi untuk id_sertifikasi dan tipe_pengingat tersebut sudah pernah dikirim."""
    for log_item in FALLBACK_EMAIL_LOGS:
        if (
            int(log_item["id_sertifikasi"]) == int(id_sertifikasi)
            and log_item["tipe_pengingat"] == tipe_pengingat
            and log_item["status_kirim"] == "SENT"
        ):
            return True
    return False


def send_single_reminder_email(
    cert: Dict[str, Any],
    tipe_pengingat: str,
    force_resend: bool = False
) -> Dict[str, Any]:
    """
    Mengirimkan 1 email pengingat ke email_korporat pegawai + CC ke Tim Perencanaan TDC,
    menyimpan preview HTML ke storage/email_outbox/, dan mencatat hasilnya ke `log_notifikasi_email`.
    """
    id_sert = int(cert["id_sertifikasi"])
    if not force_resend and is_already_sent(id_sert, tipe_pengingat):
        return {
            "skipped": True,
            "reason": f"Notifikasi {tipe_pengingat} untuk sertifikasi ID {id_sert} sudah pernah dikirim sebelumnya."
        }

    to_email = cert["email_korporat"]
    cc_email = CC_TIM_PERENCANAAN_TDC
    subject = f"[{tipe_pengingat}] Pengingat Masa Berlaku Sertifikasi {cert['kode_sertifikasi']} - {cert['nama_lengkap']} ({cert['nid']})"
    html_body = render_official_email_html(cert, tipe_pengingat)

    # Simpan salinan HTML ke storage/email_outbox agar bisa dibuka saat demo ke Mas Risanto
    outbox_filename = f"email_{tipe_pengingat}_{cert['nid']}_{cert['kode_sertifikasi']}.html"
    outbox_path = os.path.join(EMAIL_OUTBOX_DIR, outbox_filename)
    with open(outbox_path, "w", encoding="utf-8") as fp:
        fp.write(html_body)

    status_kirim = "SENT"
    pesan_error = None
    delivery_mode = "OUTBOX_SIMULATION_READY"

    # Jika SMTP_HOST & SMTP_USER dikonfigurasi di .env, kirim langsung lewat protokol SMTP
    if SMTP_HOST and SMTP_USER and SMTP_PASSWORD:
        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = SMTP_FROM_EMAIL
            msg["To"] = to_email
            msg["Cc"] = cc_email
            msg.attach(MIMEText(html_body, "html", "utf-8"))

            with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=10) as server:
                server.starttls()
                server.login(SMTP_USER, SMTP_PASSWORD)
                server.sendmail(SMTP_FROM_EMAIL, [to_email, cc_email], msg.as_string())
            delivery_mode = "LIVE_SMTP_SENT"
        except Exception as smtp_err:
            status_kirim = "FAILED"
            pesan_error = str(smtp_err)
            delivery_mode = "SMTP_ERROR"

    log_id = len(FALLBACK_EMAIL_LOGS) + 1
    try:
        conn = get_mysql_connection()
        with conn:
            with conn.cursor() as cur:
                sql = """
                    INSERT INTO log_notifikasi_email (
                        id_sertifikasi, id_pegawai, email_tujuan,
                        cc_tim_perencanaan, tipe_pengingat, status_kirim, pesan_error
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                """
                cur.execute(
                    sql,
                    (
                        id_sert,
                        int(cert["id_pegawai"]),
                        to_email,
                        cc_email,
                        tipe_pengingat,
                        status_kirim,
                        pesan_error
                    )
                )
                log_id = cur.lastrowid
                conn.commit()
    except Exception:
        pass

    log_entry = {
        "id_notifikasi": log_id,
        "id_sertifikasi": id_sert,
        "id_pegawai": int(cert["id_pegawai"]),
        "nid": cert["nid"],
        "nama_lengkap": cert["nama_lengkap"],
        "kode_sertifikasi": cert["kode_sertifikasi"],
        "judul_sertifikasi": cert["judul_sertifikasi"],
        "tgl_expired": str(cert["tgl_expired"]),
        "sisa_hari": int(cert["sisa_hari"]),
        "email_tujuan": to_email,
        "cc_tim_perencanaan": cc_email,
        "tipe_pengingat": tipe_pengingat,
        "status_kirim": status_kirim,
        "delivery_mode": delivery_mode,
        "preview_html_path": f"storage/email_outbox/{outbox_filename}",
        "waktu_kirim": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "pesan_error": pesan_error
    }
    FALLBACK_EMAIL_LOGS.append(log_entry)
    return {"skipped": False, "log": log_entry}


def run_daily_email_reminder_scan(force_resend: bool = False) -> Dict[str, Any]:
    """
    [Scheduler Harian 07:30 WIB — Diagram MVC 4B (mvc_4_dashboard_manajemen_email.png)]
    Memindai seluruh sertifikasi yang masuk kategori H-60, H-30, atau EXPIRED,
    mengirimkan email ke pegawai + CC Tim Perencanaan TDC, dan mencatat lognya.
    """
    all_certs = list_all_sertifikasi()
    sent_logs: List[Dict[str, Any]] = []
    skipped_count = 0

    for cert in all_certs:
        tier = classify_reminder_tier(int(cert["sisa_hari"]))
        if tier is None:
            continue
        res = send_single_reminder_email(cert, tier, force_resend=force_resend)
        if res.get("skipped"):
            skipped_count += 1
        else:
            sent_logs.append(res["log"])

    return {
        "scan_timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "total_certificates_scanned": len(all_certs),
        "emails_triggered_count": len(sent_logs),
        "skipped_already_notified_count": skipped_count,
        "cc_tim_perencanaan": CC_TIM_PERENCANAAN_TDC,
        "sent_details": sent_logs
    }


def list_email_notification_logs() -> List[Dict[str, Any]]:
    """Mengambil daftar riwayat pengiriman notifikasi email dari tabel `log_notifikasi_email`."""
    try:
        conn = get_mysql_connection()
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT l.*, p.nid, p.nama_lengkap, s.judul_sertifikasi, s.tgl_expired
                    FROM log_notifikasi_email l
                    INNER JOIN pegawai p ON l.id_pegawai = p.id_pegawai
                    INNER JOIN sertifikasi s ON l.id_sertifikasi = s.id_sertifikasi
                    ORDER BY l.waktu_kirim DESC
                    """
                )
                rows = list(cur.fetchall())
                if rows:
                    return rows
    except Exception:
        pass
    return list(reversed(FALLBACK_EMAIL_LOGS))
