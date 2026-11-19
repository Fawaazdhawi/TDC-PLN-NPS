"""
Layanan Notifikasi Email Terpadu — Manajemen TDC PT PLN Nusantara Power Services
Prioritas konfigurasi:
1. custom_override (uji coba dari panel Settings)
2. Tabel `reservasi.settings` (bila operator mengisi host/user SMTP non-kosong & non-localhost)
3. Environment variables (.env `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`)
"""

import html
import os
import smtplib
import logging
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Dict, Any, Optional, Tuple
from datetime import datetime

from config.paths import LOG_DIR

logger = logging.getLogger("TDCReservasiEmail")
logger.setLevel(logging.INFO)
EMAIL_LOG_FILE = os.path.join(LOG_DIR, "email_notifications.log")


def get_smtp_config(custom_override: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    db_settings: Dict[str, str] = {}
    try:
        from config.database import SessionLocal
        from models.tdc_reservasi import Setting
        db = SessionLocal()
        try:
            rows = db.query(Setting).filter(Setting.setting_variable.like("smtp_%")).all()
            for r in rows:
                if r.setting_value is not None:
                    db_settings[r.setting_variable] = r.setting_value.strip()
        finally:
            db.close()
    except Exception as exc:
        logger.debug(f"Pengecekan DB settings SMTP dilewati: {exc}")

    env_host = os.getenv("SMTP_HOST", "").strip()
    env_user = os.getenv("SMTP_USER", "").strip()
    env_pass = os.getenv("SMTP_PASSWORD", "").strip()
    db_host = db_settings.get("smtp_host", "").strip()
    db_user = db_settings.get("smtp_user", "").strip()
    from services.crypto_service import decrypt_secret
    db_pass = decrypt_secret(db_settings.get("smtp_password", "")).strip()

    # Gunakan setting DB jika memang dikonfigurasi penuh (non-localhost), else warisi .env Monitoring
    use_db_smtp = bool(db_host and db_host.lower() != "localhost" and (db_user or db_pass))
    host = (custom_override or {}).get("host") or (db_host if use_db_smtp else (env_host or db_host or "localhost"))
    port_val = (custom_override or {}).get("port") or (db_settings.get("smtp_port") if use_db_smtp else (os.getenv("SMTP_PORT") or db_settings.get("smtp_port") or "587"))
    try:
        port = int(port_val)
    except (ValueError, TypeError):
        port = 587

    user = (custom_override or {}).get("user") if (custom_override or {}).get("user") is not None else (db_user if use_db_smtp else (env_user or db_user))
    password = (custom_override or {}).get("password") if (custom_override or {}).get("password") is not None else (db_pass if use_db_smtp else (env_pass or db_pass))

    use_tls_val = (custom_override or {}).get("use_tls") if (custom_override or {}).get("use_tls") is not None else db_settings.get("smtp_use_tls", os.getenv("SMTP_USE_TLS", "true"))
    use_ssl_val = (custom_override or {}).get("use_ssl") if (custom_override or {}).get("use_ssl") is not None else db_settings.get("smtp_use_ssl", os.getenv("SMTP_USE_SSL", "false"))
    use_tls = str(use_tls_val).lower() in ("true", "1", "yes")
    use_ssl = str(use_ssl_val).lower() in ("true", "1", "yes") or port == 465

    from_email = (custom_override or {}).get("from_email") or (db_settings.get("smtp_from_email") if use_db_smtp else (os.getenv("SMTP_FROM_EMAIL") or db_settings.get("smtp_from_email"))) or user or "tdc.reservasi@pln-npservices.com"
    from_name = (custom_override or {}).get("from_name") or db_settings.get("smtp_from_name") or os.getenv("SMTP_FROM_NAME", "Training Development Center (TDC) PT PLN NPS")
    is_test_mode = os.getenv("PLN_TESTING") == "1"
    mock_mode = is_test_mode or str((custom_override or {}).get("mock_mode") or db_settings.get("smtp_mock") or os.getenv("SMTP_MOCK", "false")).lower() in ("true", "1", "yes")

    return {
        "host": (host or "localhost").strip(),
        "port": port,
        "user": (user or "").strip(),
        "password": (password or "").strip(),
        "use_tls": use_tls,
        "use_ssl": use_ssl,
        "from_email": from_email.strip(),
        "from_name": from_name.strip(),
        "mock_mode": mock_mode,
        "source": "db_settings" if use_db_smtp else ("env" if env_host else "default"),
    }


def _log_email_record(to_email: str, subject: str, status: str, detail: str = "") -> None:
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    entry = f"[{timestamp}] [{status}] TO: {to_email} | SUBJECT: {subject} | {detail}\n"
    try:
        os.makedirs(os.path.dirname(EMAIL_LOG_FILE), exist_ok=True)
        with open(EMAIL_LOG_FILE, "a", encoding="utf-8") as f:
            f.write(entry)
    except Exception as exc:
        logger.debug(f"Gagal menulis log email: {exc}")


def send_email_message(
    to_email: str,
    subject: str,
    html_body: str,
    text_body: Optional[str] = None,
    custom_config: Optional[Dict[str, Any]] = None,
) -> Tuple[bool, str]:
    if not to_email or "@" not in to_email:
        err_msg = f"Alamat email tujuan tidak valid: {to_email}"
        _log_email_record(str(to_email), subject, "FAILED", err_msg)
        return False, err_msg

    config = get_smtp_config(custom_config)
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = f"{config['from_name']} <{config['from_email']}>"
    msg["To"] = to_email
    if text_body:
        msg.attach(MIMEText(text_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    if config["mock_mode"]:
        _log_email_record(to_email, subject, "SIMULATED", "Mock / Test mode aktif")
        return True, "Email tercatat pada log audit (Mode Simulasi/Test)"

    if config["host"] == "localhost" and not config["user"]:
        _log_email_record(to_email, subject, "SIMULATED", "SMTP belum dikonfigurasi (.env/settings)")
        return False, "Server SMTP belum dikonfigurasi."

    try:
        if config["use_ssl"] or config["port"] == 465:
            server = smtplib.SMTP_SSL(config["host"], config["port"], timeout=12)
        else:
            server = smtplib.SMTP(config["host"], config["port"], timeout=12)
            if config["use_tls"]:
                server.starttls()
        if config["user"] and config["password"]:
            server.login(config["user"], config["password"])
        server.send_message(msg)
        server.quit()
        msg_ok = f"Email berhasil dikirim ke {to_email} via {config['host']}:{config['port']}"
        _log_email_record(to_email, subject, "SENT", msg_ok)
        return True, msg_ok
    except smtplib.SMTPAuthenticationError as auth_err:
        err_msg = f"Autentikasi SMTP gagal: {auth_err}"
        _log_email_record(to_email, subject, "AUTH_ERROR", str(auth_err))
        return False, err_msg
    except Exception as exc:
        err_msg = f"Gagal mengirim email via SMTP ({config['host']}:{config['port']}): {exc}"
        _log_email_record(to_email, subject, "ERROR", str(exc))
        return False, err_msg


def _build_email_html_wrapper(title: str, badge_text: str, badge_color: str, content_html: str) -> str:
    return f"""<!DOCTYPE html>
<html lang="id">
<head><meta charset="UTF-8"><title>{html.escape(title)}</title>
<style>
  body {{ margin:0; padding:0; background:#F1F5F9; font-family:'Segoe UI',sans-serif; color:#1E293B; }}
  .box {{ max-width:600px; margin:24px auto; background:#fff; border-radius:8px; overflow:hidden; border:1px solid #E2E8F0; }}
  .hdr {{ background:linear-gradient(135deg,#072440 0%,#005A9C 100%); padding:24px; text-align:center; color:#fff; }}
  .bdy {{ padding:24px; line-height:1.6; font-size:14px; }}
  .bdg {{ display:inline-block; background:{badge_color}; color:#fff; font-size:12px; font-weight:700; padding:5px 14px; border-radius:20px; text-transform:uppercase; margin-bottom:16px; }}
  .tbl {{ width:100%; border-collapse:collapse; margin:16px 0; background:#F8FAFC; border:1px solid #E2E8F0; }}
  .tbl td {{ padding:10px 14px; border-bottom:1px solid #E2E8F0; font-size:13px; }}
  .ftr {{ background:#072440; padding:16px; text-align:center; color:#94A3B8; font-size:12px; }}
</style></head>
<body><div class="box">
  <div class="hdr"><div style="font-size:18px;font-weight:800;color:#FFD200;">PT PLN NUSANTARA POWER SERVICES</div>
  <div style="font-size:12px;color:#E2E8F0;margin-top:4px;">Training Development Center (TDC) &bull; Sistem Terpadu</div></div>
  <div class="bdy"><div style="text-align:center;"><span class="bdg">{html.escape(badge_text)}</span></div>{content_html}</div>
  <div class="ftr">&copy; {datetime.now().year} PT PLN Nusantara Power Services &mdash; Divisi TDC</div>
</div></body></html>"""


def test_smtp_connection(to_email: str, custom_config: Optional[Dict[str, Any]] = None) -> Tuple[bool, str]:
    subject = "[TDC PLN NPS] Verifikasi Koneksi Layanan Email Terpadu"
    content = f"<p>Ini adalah email uji coba dari Sistem Terpadu Manajemen & Monitoring TDC PLN NPS ({datetime.now().strftime('%Y-%m-%d %H:%M:%S WIB')}).</p>"
    html_email = _build_email_html_wrapper("Uji SMTP TDC", "SMTP Terhubung", "#16A34A", content)
    return send_email_message(to_email, subject, html_email, custom_config=custom_config)


def send_reservation_received_notification(agenda: Dict[str, Any], room_name: str) -> bool:
    to_email = agenda.get("agenda_pic_email")
    if not to_email:
        return False
    kode = html.escape(str(agenda.get("agenda_kode") or f"REV-{agenda.get('agenda_id')}"))
    pic = html.escape(str(agenda.get("agenda_pic_nama") or "Pemohon"))
    nama = html.escape(str(agenda.get("agenda_nama") or "-"))
    rname = html.escape(str(room_name))
    tgl = f"{html.escape(str(agenda.get('tgl_agenda') or '-'))} s/d {html.escape(str(agenda.get('tgl_selesai') or agenda.get('tgl_agenda') or '-'))}"
    waktu = f"{html.escape(str(agenda.get('waktu') or '08:00'))} - {html.escape(str(agenda.get('waktu_selesai') or '16:00'))} WIB"
    content = f"""
    <p>Yth. <strong>{pic}</strong>,</p>
    <p>Pengajuan reservasi ruangan Anda telah kami terima dan sedang menunggu persetujuan tim TDC.</p>
    <table class="tbl">
      <tr><td>Kode Reservasi</td><td><strong>{kode}</strong></td></tr>
      <tr><td>Kegiatan</td><td>{nama}</td></tr>
      <tr><td>Ruangan</td><td>{rname}</td></tr>
      <tr><td>Tanggal</td><td>{tgl}</td></tr>
      <tr><td>Waktu</td><td>{waktu}</td></tr>
    </table>"""
    html_email = _build_email_html_wrapper("Pengajuan Diterima", "Menunggu Approval", "#D97706", content)
    ok, _ = send_email_message(to_email, f"[TDC PLN NPS] Pengajuan Reservasi Diterima - {kode}", html_email)
    return ok


def send_reservation_approved_notification(agenda: Dict[str, Any], room_name: str) -> bool:
    to_email = agenda.get("agenda_pic_email")
    if not to_email:
        return False
    kode = html.escape(str(agenda.get("agenda_kode") or f"REV-{agenda.get('agenda_id')}"))
    pic = html.escape(str(agenda.get("agenda_pic_nama") or "Pemohon"))
    nama = html.escape(str(agenda.get("agenda_nama") or "-"))
    rname = html.escape(str(room_name))
    tgl = f"{html.escape(str(agenda.get('tgl_agenda') or '-'))} s/d {html.escape(str(agenda.get('tgl_selesai') or agenda.get('tgl_agenda') or '-'))}"
    waktu = f"{html.escape(str(agenda.get('waktu') or '08:00'))} - {html.escape(str(agenda.get('waktu_selesai') or '16:00'))} WIB"
    content = f"""
    <p>Yth. <strong>{pic}</strong>,</p>
    <p>Permohonan reservasi ruangan Anda untuk kegiatan <strong>{nama}</strong> telah <strong>DISETUJUI</strong>.</p>
    <table class="tbl">
      <tr><td>Kode Reservasi</td><td style="color:#16A34A;"><strong>{kode}</strong></td></tr>
      <tr><td>Ruangan</td><td>{rname}</td></tr>
      <tr><td>Tanggal</td><td>{tgl}</td></tr>
      <tr><td>Waktu</td><td>{waktu}</td></tr>
    </table>"""
    html_email = _build_email_html_wrapper("Reservasi Disetujui", "Approved", "#16A34A", content)
    ok, _ = send_email_message(to_email, f"[TDC PLN NPS] Reservasi Ruangan DISETUJUI - {kode}", html_email)
    return ok


def send_reservation_rejected_notification(agenda: Dict[str, Any], room_name: str, reason: str = "") -> bool:
    to_email = agenda.get("agenda_pic_email")
    if not to_email:
        return False
    kode = html.escape(str(agenda.get("agenda_kode") or f"REV-{agenda.get('agenda_id')}"))
    pic = html.escape(str(agenda.get("agenda_pic_nama") or "Pemohon"))
    nama = html.escape(str(agenda.get("agenda_nama") or "-"))
    rname = html.escape(str(room_name))
    reason_html = f"<p><strong>Catatan Pengelola:</strong> {html.escape(reason)}</p>" if reason else ""
    content = f"""
    <p>Yth. <strong>{pic}</strong>,</p>
    <p>Mohon maaf, pengajuan reservasi <strong>{nama}</strong> di <strong>{rname}</strong> belum dapat disetujui.</p>
    {reason_html}"""
    html_email = _build_email_html_wrapper("Status Reservasi", "Belum Disetujui", "#C81E1E", content)
    ok, _ = send_email_message(to_email, f"[TDC PLN NPS] Pembaruan Status Reservasi - {kode}", html_email)
    return ok
