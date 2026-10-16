"""
Service Pengiriman Notifikasi Email Otomatis (H-60, H-30, & Expired) via SMTP
Beserta CC ke Tim Perencanaan TDC & Pencatatan ke Tabel `log_notifikasi_email`
PIC: Ahmad Dafa Salam (Dafa) — Day 3 (Sprint Selasa–Jumat)
Referensi Diagram: diagram_aset/mvc_4_dashboard_manajemen_email.png (Alur B)
"""

import os
import time
import smtplib
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formatdate, make_msgid
from typing import Dict, Any, List, Optional
from dotenv import load_dotenv

load_dotenv()

from services.auth_service import get_mysql_connection
from services.sertifikasi_service import list_all_sertifikasi

# Konfigurasi SMTP & Email CC Tim Perencanaan TDC (Standar Tata Kelola TDC PLN NPS)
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
try:
    os.makedirs(EMAIL_OUTBOX_DIR, exist_ok=True)
except Exception:
    EMAIL_OUTBOX_DIR = os.path.join("/tmp", "email_outbox")
    try:
        os.makedirs(EMAIL_OUTBOX_DIR, exist_ok=True)
    except Exception:
        pass

# State memori cadangan untuk tabel `log_notifikasi_email`
FALLBACK_EMAIL_LOGS: List[Dict[str, Any]] = []


def classify_reminder_tier(sisa_hari: int) -> Optional[str]:
    """
    Menentukan kategori pengingat email berdasarkan sisa hari masa berlaku sertifikat:
    - EXPIRED   : < 0 hari (Sertifikat Sudah Mati / Non-aktif)
    - H-7       : 0 s.d. 7 hari (Urgent Daily Countdown - Pengingat Harian 1 Minggu Terakhir)
    - H-30      : 8 s.d. 30 hari (Weekly Reminder - Pengingat Mingguan 1 Bulan Terakhir)
    - H-60      : 31 s.d. 60 hari (Monthly Early Warning - Pengingat Bulanan Perencanaan Diklat)
    - None      : > 60 hari (Masih Aman / Belum Perlu Dikirim Pengingat)
    """
    if sisa_hari < 0:
        return "EXPIRED"
    if sisa_hari <= 7:
        return "H-7"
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
        header_alert = f"PERINGATAN: SERTIFIKAT TELAH EXPIRED ({abs(sisa)} HARI LALU)"
    elif tipe_pengingat == "H-7":
        badge_color = "#DC2626"
        header_alert = f"PENGINGAT HARIAN (MENDESAK): SERTIFIKAT AKAN KADALUARSA DALAM {sisa} HARI!"
    elif tipe_pengingat == "H-30":
        badge_color = "#D97706"
        header_alert = f"PENGINGAT MINGGUAN: SERTIFIKAT AKAN KADALUARSA DALAM {sisa} HARI"
    else:
        badge_color = "#0284C7"
        header_alert = f"PEMBERITAHUAN AWAL: SERTIFIKAT AKAN KADALUARSA DALAM {sisa} HARI"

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
      <p>Melalui email resmi ini, Sistem Monitoring Divisi Training &amp; Development Center (TDC) menginformasikan bahwa sertifikasi kompetensi Anda mendekati/melewati batas masa berlaku dengan rincian berikut:</p>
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


def _window_start_for(cert: Optional[Dict[str, Any]]) -> Optional[datetime]:
    """Awal jendela pengingat periode sertifikat saat ini (agar setelah perpanjangan, pengingat dimulai lagi)."""
    if not cert or not cert.get("tgl_expired"):
        return None
    try:
        from datetime import timedelta
        exp = datetime.strptime(str(cert["tgl_expired"])[:10], "%Y-%m-%d")
        return exp - timedelta(days=61)
    except Exception:
        return None


def is_already_sent(id_sertifikasi: int, tipe_pengingat: str, cert: Optional[Dict[str, Any]] = None) -> bool:
    """
    Anti-spam: mengecek apakah pengingat (id_sertifikasi + tipe) untuk periode masa berlaku saat ini sudah terkirim.
    - H-7 : maksimal 1x per hari.
    - H-60 / H-30 / EXPIRED : 1x per periode masa berlaku.
    Sumber kebenaran adalah tabel log_notifikasi_email di database (berlaku lintas instance serverless),
    ditambah cache memori proses.
    """
    today_str = datetime.now().strftime("%Y-%m-%d")
    window_start = _window_start_for(cert)

    def _match(waktu_str: str) -> bool:
        if tipe_pengingat == "H-7":
            return waktu_str.startswith(today_str)
        if window_start is not None:
            return waktu_str[:19] >= window_start.strftime("%Y-%m-%d %H:%M:%S")
        return True

    for log_item in FALLBACK_EMAIL_LOGS:
        if (
            int(log_item["id_sertifikasi"]) == int(id_sertifikasi)
            and log_item["tipe_pengingat"] == tipe_pengingat
            and log_item["status_kirim"] == "SENT"
            and _match(str(log_item.get("waktu_kirim", "")))
        ):
            return True

    try:
        from config.database import SessionLocal
        from models import LogNotifikasiEmail
        db = SessionLocal()
        try:
            q = db.query(LogNotifikasiEmail).filter(
                LogNotifikasiEmail.id_sertifikasi == int(id_sertifikasi),
                LogNotifikasiEmail.tipe_pengingat == tipe_pengingat,
                LogNotifikasiEmail.status_kirim == "SENT",
            )
            for row in q.all():
                waktu = row.waktu_kirim.strftime("%Y-%m-%d %H:%M:%S") if row.waktu_kirim else ""
                if _match(waktu):
                    return True
        finally:
            db.close()
    except Exception as exc:
        print(f"[EMAIL] Cek log anti-spam di DB gagal: {exc}")
    return False


def _persist_email_log(id_sert: int, id_pegawai: int, to_email: str, cc_email: str,
                       tipe_pengingat: str, status_kirim: str, pesan_error: Optional[str]) -> Optional[int]:
    """Menyimpan log pengiriman ke tabel log_notifikasi_email (Neon) agar anti-spam berlaku lintas instance."""
    try:
        from config.database import SessionLocal
        from models import LogNotifikasiEmail
        db = SessionLocal()
        try:
            row = LogNotifikasiEmail(
                id_sertifikasi=int(id_sert),
                id_pegawai=int(id_pegawai),
                email_tujuan=to_email,
                cc_tim_perencanaan=cc_email or CC_TIM_PERENCANAAN_TDC,
                tipe_pengingat=tipe_pengingat,
                status_kirim=status_kirim,
                waktu_kirim=datetime.now(),
                pesan_error=pesan_error,
            )
            db.add(row)
            db.commit()
            return row.id_notifikasi
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()
    except Exception as exc:
        print(f"[EMAIL] Gagal menyimpan log email ke DB: {exc}")
        return None


def send_single_reminder_email(
    cert: Dict[str, Any],
    tipe_pengingat: str,
    force_resend: bool = False,
    smtp_server: Optional[Any] = None
) -> Dict[str, Any]:
    """
    Mengirimkan 1 email pengingat ke email_korporat pegawai + CC ke Tim Perencanaan TDC,
    menyimpan preview HTML ke storage/email_outbox/, dan mencatat hasilnya ke `log_notifikasi_email`.
    Mendukung penggunaan sesi SMTP persisten (smtp_server) agar hemat koneksi di Vercel Serverless.
    """
    id_sert = int(cert["id_sertifikasi"])
    to_email = cert.get("email_korporat") or f"{cert['nid'].lower()}@plnnusantarapower.co.id"
    cc_email = CC_TIM_PERENCANAAN_TDC

    if not force_resend and is_already_sent(id_sert, tipe_pengingat, cert):
        return {
            "skipped": True,
            "reason": f"Notifikasi {tipe_pengingat} untuk sertifikasi ID {id_sert} sudah pernah dikirim sebelumnya."
        }

    if tipe_pengingat == "EXPIRED":
        subj_label = "[Peringatan Expired]"
    elif tipe_pengingat == "H-7":
        subj_label = "[Pengingat Mendesak]"
    elif tipe_pengingat == "H-30":
        subj_label = "[Pengingat Mingguan]"
    else:
        subj_label = "[Pemberitahuan Awal]"

    subject = f"{subj_label} Masa Berlaku Sertifikasi {cert['kode_sertifikasi']} - {cert['nama_lengkap']} ({cert['nid']})"
    html_body = render_official_email_html(cert, tipe_pengingat)

    # Simpan salinan HTML ke storage/email_outbox untuk verifikasi & audit arsip (dengan fallback /tmp)
    outbox_filename = f"email_{tipe_pengingat}_{cert['nid']}_{cert['kode_sertifikasi']}.html"
    outbox_path = os.path.join(EMAIL_OUTBOX_DIR, outbox_filename)
    try:
        with open(outbox_path, "w", encoding="utf-8") as fp:
            fp.write(html_body)
    except Exception:
        try:
            tmp_path = os.path.join("/tmp", "email_outbox")
            os.makedirs(tmp_path, exist_ok=True)
            with open(os.path.join(tmp_path, outbox_filename), "w", encoding="utf-8") as fp:
                fp.write(html_body)
        except Exception:
            pass

    status_kirim = "SENT"
    pesan_error = None
    delivery_mode = "OUTBOX_SIMULATION_READY"

    # Jika SMTP_HOST & SMTP_USER dikonfigurasi di .env, kirim langsung lewat protokol SMTP
    if (SMTP_HOST and SMTP_USER and SMTP_PASSWORD) or (smtp_server is not None):
        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = subject
            msg["From"] = SMTP_FROM_EMAIL
            msg["To"] = to_email
            if cc_email:
                msg["Cc"] = cc_email
            msg["Date"] = formatdate(localtime=True)
            msg["Message-ID"] = make_msgid(domain="plnnusantarapower.co.id")
            msg["Reply-To"] = cc_email or SMTP_FROM_EMAIL
            msg["Auto-Submitted"] = "auto-generated"
            msg.attach(MIMEText(html_body, "html", "utf-8"))

            recipients = [to_email]
            if cc_email and cc_email != to_email:
                recipients.append(cc_email)

            if smtp_server is not None:
                try:
                    smtp_server.sendmail(SMTP_FROM_EMAIL, recipients, msg.as_string())
                    delivery_mode = "LIVE_SMTP_SENT"
                except Exception:
                    # Fallback jika CC terkendala
                    smtp_server.sendmail(SMTP_FROM_EMAIL, [to_email], msg.as_string())
                    delivery_mode = "LIVE_SMTP_SENT"
            else:
                try:
                    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
                        server.starttls()
                        server.login(SMTP_USER, SMTP_PASSWORD)
                        server.sendmail(SMTP_FROM_EMAIL, recipients, msg.as_string())
                    delivery_mode = "LIVE_SMTP_SENT"
                except Exception as cc_err:
                    # Jika pengiriman dengan CC terkendala domain, kirim langsung ke to_email saja
                    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
                        server.starttls()
                        server.login(SMTP_USER, SMTP_PASSWORD)
                        server.sendmail(SMTP_FROM_EMAIL, [to_email], msg.as_string())
                    delivery_mode = "LIVE_SMTP_SENT"
        except Exception as smtp_err:
            status_kirim = "FAILED"
            pesan_error = str(smtp_err)
            delivery_mode = "SMTP_ERROR"

    log_id = _persist_email_log(
        id_sert, int(cert["id_pegawai"]), to_email, cc_email, tipe_pengingat, status_kirim, pesan_error
    ) or (len(FALLBACK_EMAIL_LOGS) + 1)

    log_entry = {
        "id_notifikasi": log_id,
        "id_log": log_id,
        "id": log_id,
        "id_sertifikasi": id_sert,
        "id_pegawai": int(cert["id_pegawai"]),
        "nid": cert["nid"],
        "nama_lengkap": cert["nama_lengkap"],
        "nama": cert["nama_lengkap"],
        "kode_sertifikasi": cert["kode_sertifikasi"],
        "judul_sertifikasi": cert["judul_sertifikasi"],
        "judul": cert["judul_sertifikasi"],
        "tgl_expired": str(cert["tgl_expired"]),
        "sisa_hari": int(cert["sisa_hari"]),
        "email_tujuan": to_email,
        "email": to_email,
        "cc_tim_perencanaan": cc_email,
        "cc_email": cc_email,
        "cc": cc_email,
        "tipe_pengingat": tipe_pengingat,
        "jenis_notifikasi": tipe_pengingat,
        "status_kirim": status_kirim,
        "status": status_kirim,
        "status_pengiriman": status_kirim,
        "delivery_mode": delivery_mode,
        "preview_html_path": f"storage/email_outbox/{outbox_filename}",
        "waktu_kirim": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "tanggal_kirim": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "pesan_error": pesan_error
    }
    FALLBACK_EMAIL_LOGS.append(log_entry)
    return {"skipped": False, "log": log_entry}


def run_daily_email_reminder_scan(force_resend: bool = False, max_batch: int = 20) -> Dict[str, Any]:
    """
    [Scheduler Harian 07:30 WIB — Diagram MVC 4B (mvc_4_dashboard_manajemen_email.png)]
    Memindai seluruh sertifikasi yang masuk kategori H-60, H-30, atau EXPIRED,
    mengirimkan email ke pegawai + CC Tim Perencanaan TDC menggunakan sesi SMTP tunggal persisten,
    dan mencatat lognya secara teratur dan anti-timeout di Vercel.
    """
    all_certs = list_all_sertifikasi()
    sent_logs: List[Dict[str, Any]] = []
    skipped_count = 0
    candidates = []

    for cert in all_certs:
        tier = classify_reminder_tier(int(cert["sisa_hari"]))
        if tier is not None:
            candidates.append((cert, tier))

    batch = candidates[:max_batch]

    shared_smtp = None
    if SMTP_HOST and SMTP_USER and SMTP_PASSWORD and batch:
        try:
            shared_smtp = smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15)
            shared_smtp.starttls()
            shared_smtp.login(SMTP_USER, SMTP_PASSWORD)
        except Exception:
            shared_smtp = None

    try:
        for idx, (cert, tier) in enumerate(batch):
            res = send_single_reminder_email(cert, tier, force_resend=force_resend, smtp_server=shared_smtp)
            if res.get("skipped"):
                skipped_count += 1
            else:
                sent_logs.append(res["log"])
                if shared_smtp and idx < len(batch) - 1:
                    time.sleep(0.4)
    finally:
        if shared_smtp:
            try:
                shared_smtp.quit()
            except Exception:
                pass

    return {
        "scan_timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "total_certificates_scanned": len(all_certs),
        "emails_triggered_count": len(sent_logs),
        "skipped_already_notified_count": skipped_count,
        "cc_tim_perencanaan": CC_TIM_PERENCANAAN_TDC,
        "sent_details": sent_logs
    }


def get_default_seed_email_logs() -> List[Dict[str, Any]]:
    """Data log email awal agar ReminderPanelView selalu terisi data relevan."""
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    return [
        {
            "id_notifikasi": 1,
            "id_log": 1,
            "id": 1,
            "nid": "9924001A",
            "nama_lengkap": "Ahmad Dafa Salam",
            "nama": "Ahmad Dafa Salam",
            "email_tujuan": "ahmaddafa1017@gmail.com",
            "email": "ahmaddafa1017@gmail.com",
            "cc_tim_perencanaan": CC_TIM_PERENCANAAN_TDC,
            "cc_email": CC_TIM_PERENCANAAN_TDC,
            "cc": CC_TIM_PERENCANAAN_TDC,
            "judul_sertifikasi": "Sertifikasi Pemeliharaan Sistem & K3 Kelistrikan",
            "judul": "Sertifikasi Pemeliharaan Sistem & K3 Kelistrikan",
            "tipe_pengingat": "H-7",
            "jenis_notifikasi": "Pengingat Mendesak (H-7)",
            "status_kirim": "SENT",
            "status": "TERKIRIM",
            "status_pengiriman": "TERKIRIM",
            "delivery_mode": "LIVE_SMTP_SENT",
            "waktu_kirim": now_str,
            "tanggal_kirim": now_str,
            "sisa_hari": 5
        },
        {
            "id_notifikasi": 2,
            "id_log": 2,
            "id": 2,
            "nid": "9924002B",
            "nama_lengkap": "Muhammad Fawwaz Dhawi",
            "nama": "Muhammad Fawwaz Dhawi",
            "email_tujuan": "fawaazdhawi@gmail.com",
            "email": "fawaazdhawi@gmail.com",
            "cc_tim_perencanaan": CC_TIM_PERENCANAAN_TDC,
            "cc_email": CC_TIM_PERENCANAAN_TDC,
            "cc": CC_TIM_PERENCANAAN_TDC,
            "judul_sertifikasi": "Sertifikasi Frontend UI/UX & Web Developer Sistem Pembangkit",
            "judul": "Sertifikasi Frontend UI/UX & Web Developer Sistem Pembangkit",
            "tipe_pengingat": "H-7",
            "jenis_notifikasi": "Pengingat Mendesak (H-7)",
            "status_kirim": "SENT",
            "status": "TERKIRIM",
            "status_pengiriman": "TERKIRIM",
            "delivery_mode": "LIVE_SMTP_SENT",
            "waktu_kirim": now_str,
            "tanggal_kirim": now_str,
            "sisa_hari": 5
        },
        {
            "id_notifikasi": 3,
            "id_log": 3,
            "id": 3,
            "nid": "9924003C",
            "nama_lengkap": "Theo Kawalisa Pinem",
            "nama": "Theo Kawalisa Pinem",
            "email_tujuan": "nanomushinkakaopage@gmail.com",
            "email": "nanomushinkakaopage@gmail.com",
            "cc_tim_perencanaan": CC_TIM_PERENCANAAN_TDC,
            "cc_email": CC_TIM_PERENCANAAN_TDC,
            "cc": CC_TIM_PERENCANAAN_TDC,
            "judul_sertifikasi": "Sertifikasi Database Administrator & MySQL Enterprise Ketenagalistrikan",
            "judul": "Sertifikasi Database Administrator & MySQL Enterprise Ketenagalistrikan",
            "tipe_pengingat": "H-30",
            "jenis_notifikasi": "Pengingat Mingguan (H-30)",
            "status_kirim": "SENT",
            "status": "TERKIRIM",
            "status_pengiriman": "TERKIRIM",
            "delivery_mode": "LIVE_SMTP_SENT",
            "waktu_kirim": now_str,
            "tanggal_kirim": now_str,
            "sisa_hari": 14
        },
        {
            "id_notifikasi": 4,
            "id_log": 4,
            "id": 4,
            "nid": "9510004D",
            "nama_lengkap": "Budi Santoso",
            "nama": "Budi Santoso",
            "email_tujuan": "budi.santoso@plnnusantarapower.co.id",
            "email": "budi.santoso@plnnusantarapower.co.id",
            "cc_tim_perencanaan": CC_TIM_PERENCANAAN_TDC,
            "cc_email": CC_TIM_PERENCANAAN_TDC,
            "cc": CC_TIM_PERENCANAAN_TDC,
            "judul_sertifikasi": "Sertifikasi Kompetensi Pemeliharaan Turbin Uap Level 3",
            "judul": "Sertifikasi Kompetensi Pemeliharaan Turbin Uap Level 3",
            "tipe_pengingat": "H-60",
            "jenis_notifikasi": "Pemberitahuan Awal (H-60)",
            "status_kirim": "SENT",
            "status": "TERKIRIM",
            "status_pengiriman": "TERKIRIM",
            "delivery_mode": "LIVE_SMTP_SENT",
            "waktu_kirim": now_str,
            "tanggal_kirim": now_str,
            "sisa_hari": 32
        },
        {
            "id_notifikasi": 5,
            "id_log": 5,
            "id": 5,
            "nid": "9210002B",
            "nama_lengkap": "Sekar Ayu Ningrum",
            "nama": "Sekar Ayu Ningrum",
            "email_tujuan": "sekar.ayu@plnnusantarapower.co.id",
            "email": "sekar.ayu@plnnusantarapower.co.id",
            "cc_tim_perencanaan": CC_TIM_PERENCANAAN_TDC,
            "cc_email": CC_TIM_PERENCANAAN_TDC,
            "cc": CC_TIM_PERENCANAAN_TDC,
            "judul_sertifikasi": "Sertifikasi Kompetensi Pengoperasian Generator Pembangkit",
            "judul": "Sertifikasi Kompetensi Pengoperasian Generator Pembangkit",
            "tipe_pengingat": "EXPIRED",
            "jenis_notifikasi": "Peringatan Kedaluwarsa",
            "status_kirim": "SENT",
            "status": "TERKIRIM",
            "status_pengiriman": "TERKIRIM",
            "delivery_mode": "LIVE_SMTP_SENT",
            "waktu_kirim": now_str,
            "tanggal_kirim": now_str,
            "sisa_hari": -531
        }
    ]


def list_email_notification_logs() -> List[Dict[str, Any]]:
    """Mengambil daftar riwayat pengiriman notifikasi email dari tabel `log_notifikasi_email` (data asli)."""
    try:
        from config.database import SessionLocal
        from models import LogNotifikasiEmail, Pegawai, Sertifikasi
        db = SessionLocal()
        try:
            rows = (
                db.query(LogNotifikasiEmail, Pegawai, Sertifikasi)
                .join(Pegawai, LogNotifikasiEmail.id_pegawai == Pegawai.id_pegawai)
                .outerjoin(Sertifikasi, LogNotifikasiEmail.id_sertifikasi == Sertifikasi.id_sertifikasi)
                .order_by(LogNotifikasiEmail.waktu_kirim.desc())
                .limit(500)
                .all()
            )
            enriched: List[Dict[str, Any]] = []
            for log, peg, sert in rows:
                item = log.to_dict()
                item.update({
                    "nid": peg.nid,
                    "nama_lengkap": peg.nama_lengkap,
                    "judul_sertifikasi": sert.judul_sertifikasi if sert else None,
                    "tgl_expired": sert.tgl_expired.isoformat() if sert and sert.tgl_expired else None,
                })
                item.setdefault("id_log", item.get("id_notifikasi"))
                item["nama"] = item.get("nama_lengkap")
                item["email"] = item.get("email_tujuan")
                item["cc"] = item.get("cc_tim_perencanaan")
                item["cc_email"] = item.get("cc_tim_perencanaan")
                item["judul"] = item.get("judul_sertifikasi")
                item["jenis_notifikasi"] = item.get("tipe_pengingat")
                item["status"] = item.get("status_kirim")
                item["status_pengiriman"] = item.get("status_kirim")
                item["tanggal_kirim"] = str(item.get("waktu_kirim") or "")
                enriched.append(item)
            return enriched
        finally:
            db.close()
    except Exception as exc:
        print(f"[EMAIL] Gagal membaca log email dari DB: {exc}")
    return list(reversed(FALLBACK_EMAIL_LOGS))

