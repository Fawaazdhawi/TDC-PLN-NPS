# ============================================================================
# KATEGORI        : BACKEND SERVICE - NOTIFIKASI EMAIL MANAJEMEN TDC
# FUNGSI          : Validasi target relay SMTP anti-SSRF, perutean penerima,
#                   pengiriman notifikasi pengajuan/persetujuan/penolakan agenda
#                   beserta QR Presensi, & pencatatan EmailLogReservasi.
# CARI            : [CARI: email reservasi, notifikasi persetujuan, validate_smtp_target, send_reservation_approved_notification]
# TITIK UBAH UTAMA: validate_smtp_target, get_email_routing_config, send_email_message, send_reservation_received_notification, send_reservation_approved_notification, send_reservation_rejected_notification
# ============================================================================

"""
Layanan Notifikasi Email Terpadu — Manajemen TDC PT PLN Nusantara Power Services
Prioritas konfigurasi:
1. custom_override (uji coba dari panel Settings)
2. Tabel `reservasi.settings` (bila operator mengisi host/user SMTP non-kosong & non-localhost)
3. Environment variables (.env `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`)
"""

import html
import ipaddress
import os
import re
import smtplib
import socket
import logging
import uuid
from email.mime.base import MIMEBase
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email import encoders
from typing import Dict, Any, List, Optional, Tuple, Union

from config.timeutil import now_utc_naive, now_wib
from services.email_service import (
    DEFAULT_EMAIL_TIMEOUT_SECONDS,
    get_email_transport_adapter,
    is_recipient_allowed,
    resolve_unified_smtp_config,
    sanitize_email_header,
)

logger = logging.getLogger("TDCReservasiEmail")
logger.setLevel(logging.INFO)

_EMAIL_ADDR_RE = re.compile(r"^[^@\s,;<>\"']+@[^@\s,;<>\"']+\.[^@\s,;<>\"']+$")
_EMAIL_SPLIT_RE = re.compile(r"[,;\r\n]+")
ALLOWED_SMTP_PORTS = frozenset({25, 465, 587, 2525})
_BLOCKED_SMTP_HOSTS = frozenset({
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
    "metadata.google.internal",
    "metadata.goog",
    "0.0.0.0",
})


def _is_forbidden_ip(ip_obj: Union[ipaddress.IPv4Address, ipaddress.IPv6Address]) -> bool:
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_smtp_target(host: str, port: int) -> None:
    """
    Validasi target SMTP terhadap SSRF & penyalahgunaan port non-SMTP (F-17):
    - Hanya mengizinkan port SMTP standar (25, 465, 587, 2525).
    - Memblokir IP privat/loopback/link-local/metadata kecuali host ada di `SMTP_ALLOWED_RELAY_HOSTS`.
    """
    from config.settings import settings

    clean_host = (host or "").strip()
    if not clean_host or any(ch.isspace() for ch in clean_host) or "/" in clean_host:
        raise ValueError("Host SMTP tidak valid.")

    try:
        port_num = int(port)
    except (TypeError, ValueError):
        raise ValueError("Port SMTP tidak valid.")
    if port_num not in ALLOWED_SMTP_PORTS:
        raise ValueError(
            f"Port {port_num} tidak diizinkan untuk SMTP (hanya port standar: 25, 465, 587, 2525)."
        )

    host_lower = clean_host.lower().rstrip(".")
    allowed_relays = set(settings.smtp_allowed_relay_hosts)
    if host_lower in allowed_relays:
        return

    if host_lower in _BLOCKED_SMTP_HOSTS or host_lower.endswith((".localhost", ".local", ".internal")):
        raise ValueError("Host SMTP lokal/internal tidak diizinkan kecuali terdaftar di SMTP_ALLOWED_RELAY_HOSTS.")

    # Cek jika literal IP (IPv4 / IPv6)
    bare_host = host_lower.strip("[]")
    try:
        ip_lit = ipaddress.ip_address(bare_host)
    except ValueError:
        ip_lit = None

    if ip_lit is not None:
        if _is_forbidden_ip(ip_lit):
            raise ValueError("Alamat IP privat/loopback/link-local tidak diizinkan sebagai target SMTP.")
        return

    # Resolusi DNS untuk mencegah DNS rebinding / hostname yang mengarah ke IP privat
    try:
        infos = socket.getaddrinfo(bare_host, port_num, type=socket.SOCK_STREAM)
    except socket.gaierror:
        return
    for info in infos:
        sockaddr = info[4]
        if not sockaddr:
            continue
        try:
            resolved_ip = ipaddress.ip_address(sockaddr[0])
        except ValueError:
            continue
        if _is_forbidden_ip(resolved_ip):
            raise ValueError("Target host SMTP mengarah ke jaringan privat/loopback yang diblokir.")


def smtp_override_matches_stored(override: Dict[str, Any]) -> bool:
    """
    True jika target (host, port, user) pada override cocok dengan konfigurasi SMTP tersimpan
    sehingga pewarisan `SMTP_PASSWORD` tersimpan aman (anti-exfiltration F-17).
    """
    if not override:
        return True
    stored = get_smtp_config(custom_override=None)
    s_host = (stored.get("host") or "").strip().lower()
    s_port = int(stored.get("port") or 587)
    s_user = (stored.get("user") or "").strip().lower()

    ov_host = str(override.get("host") or "").strip().lower()
    ov_port_raw = override.get("port")
    try:
        ov_port = int(ov_port_raw) if ov_port_raw not in (None, "") else s_port
    except (TypeError, ValueError):
        return False
    ov_user_raw = override.get("user")
    ov_user = str(ov_user_raw).strip().lower() if ov_user_raw is not None else s_user

    if ov_host and ov_host != s_host:
        return False
    if ov_port != s_port:
        return False
    if ov_user and ov_user != s_user:
        return False
    return True


def parse_email_list(raw: Any) -> List[str]:
    """Parse 1 atau banyak alamat email dipisah koma/titik koma/baris baru menjadi list unik yang valid."""
    if raw is None:
        return []
    tokens: List[str] = []
    if isinstance(raw, (list, tuple, set)):
        for item in raw:
            tokens.extend(_EMAIL_SPLIT_RE.split(str(item or "")))
    else:
        cleaned = re.sub(r"[\ufeff\u200b\u200c\u200d\u00a0]", "", str(raw))
        tokens = _EMAIL_SPLIT_RE.split(cleaned)

    out: List[str] = []
    seen: set = set()
    for tok in tokens:
        part = tok.strip()
        if not part:
            continue
        m = re.search(r"<([^>]+)>", part)
        addr = (m.group(1) if m else part).strip().strip("\"'`<>").strip()
        if addr and _EMAIL_ADDR_RE.match(addr):
            key = addr.lower()
            if key not in seen:
                seen.add(key)
                out.append(addr)
    return out


def validate_email_list_input(raw: Any) -> Tuple[str, List[str]]:
    """
    Validasi input daftar email dipisah koma/titik koma untuk endpoint Settings.
    Mengembalikan `(normalized_csv, invalid_tokens)`.
    """
    if raw is None:
        return "", []
    cleaned = re.sub(r"[\ufeff\u200b\u200c\u200d\u00a0]", "", str(raw))
    raw_tokens = [t.strip() for t in _EMAIL_SPLIT_RE.split(cleaned) if t.strip()]
    valid: List[str] = []
    invalid: List[str] = []
    seen: set = set()
    for part in raw_tokens:
        m = re.search(r"<([^>]+)>", part)
        addr = (m.group(1) if m else part).strip().strip("\"'`<>").strip()
        if addr and _EMAIL_ADDR_RE.match(addr):
            key = addr.lower()
            if key not in seen:
                seen.add(key)
                valid.append(addr)
        else:
            invalid.append(part)
    return ", ".join(valid), invalid


def _read_db_settings_prefixes(prefixes: Tuple[str, ...], exact_keys: Tuple[str, ...] = (), db=None) -> Dict[str, str]:
    result: Dict[str, str] = {}
    own_session = db is None
    try:
        from models.tdc_reservasi import Setting
        if own_session:
            from config.database import SessionLocal
            db = SessionLocal()
        try:
            rows = db.query(Setting).all()
            for r in rows:
                var = str(r.setting_variable or "").strip()
                if not var or r.setting_value is None:
                    continue
                if var in exact_keys or any(var.startswith(p) for p in prefixes):
                    result[var] = r.setting_value.strip()
        finally:
            if own_session and db is not None:
                db.close()
    except Exception as exc:
        logger.debug(f"Pengecekan DB settings dilewati: {exc}")
    return result


# Membaca konfigurasi SMTP terpadu dengan prioritas custom override, DB settings, lalu env
def get_smtp_config(custom_override: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    from config.settings import settings

    cfg = resolve_unified_smtp_config(
        allow_db=True,
        custom_override=custom_override,
        default_from_email=f"tdc.reservasi@{settings.corp_tdc_email_domain}",
    )
    if not cfg.get("host"):
        cfg["host"] = "localhost"
    return cfg


def get_email_transport_status(db=None, request=None) -> Dict[str, Any]:
    """Ringkasan transport aktif (`google_oauth` vs `smtp`) beserta metadata OAuth terproteksi."""
    from services.reservasi.google_oauth_email import get_google_oauth_status
    oauth = get_google_oauth_status(db=db, request=request)
    smtp = get_smtp_config()
    return {
        "transport_mode": oauth["transport_mode"],
        "oauth": oauth,
        "smtp": smtp,
    }


def get_email_routing_config(db=None) -> Dict[str, Any]:
    """
    Baca konfigurasi routing penerima email dari `reservasi.settings` dengan fallback aman:
    - `email_routing_contact_to` -> fallback `company_email` -> `smtp.from_email`
    - `email_routing_booking_notify_to` -> opsional (kosong berarti tidak kirim notifikasi internal)
    - `email_routing_cert_cc` -> fallback env `CC_TIM_PERENCANAAN_TDC`
    """
    rows = _read_db_settings_prefixes(("email_routing_",), exact_keys=("company_email",), db=db)
    cfg = get_smtp_config()

    contact_raw = rows.get("email_routing_contact_to", "").strip()
    contact_list = parse_email_list(contact_raw)
    contact_source = "db_settings"
    if not contact_list:
        contact_list = parse_email_list(rows.get("company_email", ""))
        contact_source = "company_email"
    if not contact_list:
        from config.settings import settings
        contact_list = parse_email_list(cfg.get("from_email") or f"tdc@{settings.corp_tdc_email_domain}")
        contact_source = "from_email"

    booking_raw = rows.get("email_routing_booking_notify_to", "").strip()
    booking_list = parse_email_list(booking_raw)

    cert_cc_raw = rows.get("email_routing_cert_cc", "").strip()
    cert_cc_list = parse_email_list(cert_cc_raw)
    cert_cc_source = "db_settings"
    if not cert_cc_list:
        from config.settings import settings
        env_cc = settings.cc_tim_perencanaan_tdc
        cert_cc_list = parse_email_list(env_cc)
        cert_cc_source = "env"

    return {
        "contact_to": contact_list,
        "contact_to_text": ", ".join(contact_list),
        "contact_to_configured": contact_raw,
        "contact_to_source": contact_source,
        "booking_notify_to": booking_list,
        "booking_notify_to_text": ", ".join(booking_list),
        "booking_notify_to_configured": booking_raw,
        "cert_cc": cert_cc_list,
        "cert_cc_text": ", ".join(cert_cc_list),
        "cert_cc_configured": cert_cc_raw,
        "cert_cc_source": cert_cc_source,
    }


def _log_email_record(
    to_email: str,
    subject: str,
    status: str,
    detail: str = "",
    *,
    agenda_id: Optional[int] = None,
    jenis_email: str = "general",
    transport: str = "smtp",
    db=None,
) -> None:
    """Catat log pengiriman email reservasi ke tabel database `reservasi.email_log_reservasi` (F-27)."""
    safe_to = sanitize_email_header(to_email)[:255] or "-"
    safe_subj = sanitize_email_header(subject)[:255] or "-"
    safe_det = sanitize_email_header(detail)[:1000]
    norm_status = sanitize_email_header(status or "PENDING").upper()[:20]
    norm_transport = sanitize_email_header(transport or "smtp").lower()[:30]
    now_dt = now_utc_naive()
    sent_dt = now_dt if norm_status in ("SENT", "SIMULATED") else None

    own_session = db is None
    try:
        from models.tdc_reservasi import EmailLogReservasi
        if own_session:
            from config.database import SessionLocal
            db = SessionLocal()
        row = EmailLogReservasi(
            agenda_id=int(agenda_id) if agenda_id else None,
            jenis_email=sanitize_email_header(jenis_email or "general")[:50],
            email_tujuan=safe_to,
            subjek=safe_subj,
            transport=norm_transport,
            status_kirim=norm_status,
            retry_count=0,
            pesan_error=safe_det or None,
            created_at=now_dt,
            sent_at=sent_dt,
        )
        db.add(row)
        if own_session:
            db.commit()
        else:
            db.flush()
    except Exception as exc:
        if own_session and db is not None:
            try:
                db.rollback()
            except Exception:
                pass
        logger.debug(f"Gagal menulis log email ke DB: {exc}")
    finally:
        if own_session and db is not None:
            try:
                db.close()
            except Exception:
                pass


# Mengirim email notifikasi Manajemen TDC via Google OAuth atau SMTP dan mencatat EmailLogReservasi
def send_email_message(
    to_email: Union[str, List[str]],
    subject: str,
    html_body: str,
    text_body: Optional[str] = None,
    custom_config: Optional[Dict[str, Any]] = None,
    inline_images: Optional[List[Tuple[str, bytes, str]]] = None,
    attachments: Optional[List[Tuple[str, bytes, str]]] = None,
    reply_to: Optional[str] = None,
    agenda_id: Optional[int] = None,
    jenis_email: str = "general",
) -> Tuple[bool, str]:
    recipients = parse_email_list(to_email)
    if not recipients:
        err_msg = f"Alamat email tujuan tidak valid: {to_email}"
        _log_email_record(str(to_email), subject, "FAILED", err_msg, agenda_id=agenda_id, jenis_email=jenis_email)
        return False, err_msg

    allowed_recipients = [r for r in recipients if is_recipient_allowed(r)]
    blocked_recipients = [r for r in recipients if r not in allowed_recipients]
    if blocked_recipients:
        logger.info("EMAIL_RECIPIENT_ALLOWLIST menahan %d penerima reservasi.", len(blocked_recipients))
    if not allowed_recipients:
        skip_msg = "Pengiriman ditahan oleh EMAIL_RECIPIENT_ALLOWLIST (mode staging aman)."
        _log_email_record(
            sanitize_email_header(", ".join(recipients)),
            sanitize_email_header(subject),
            "BLOCKED_ALLOWLIST",
            skip_msg,
            agenda_id=agenda_id,
            jenis_email=jenis_email,
            transport="allowlist_guard",
        )
        return False, skip_msg

    recipients = allowed_recipients
    to_display = sanitize_email_header(", ".join(recipients))
    config = get_smtp_config(custom_config)
    alt_part = MIMEMultipart("alternative")
    if text_body:
        alt_part.attach(MIMEText(text_body, "plain", "utf-8"))
    alt_part.attach(MIMEText(html_body, "html", "utf-8"))

    if inline_images or attachments:
        root_msg = MIMEMultipart("mixed")
        if inline_images:
            rel_part = MIMEMultipart("related")
            rel_part.attach(alt_part)
            for cid, img_bytes, mime_subtype in inline_images:
                subtype = sanitize_email_header((mime_subtype or "png").split("/")[-1])
                safe_cid = sanitize_email_header(cid)
                img_part = MIMEImage(img_bytes, _subtype=subtype)
                img_part.add_header("Content-ID", f"<{safe_cid}>")
                img_part.add_header("Content-Disposition", "inline", filename=f"{safe_cid}.{subtype}")
                rel_part.attach(img_part)
            root_msg.attach(rel_part)
        else:
            root_msg.attach(alt_part)

        for filename, file_bytes, mime_type in (attachments or []):
            maintype, _, subtype = (mime_type or "application/octet-stream").partition("/")
            att_part = MIMEBase(maintype, subtype or "octet-stream")
            att_part.set_payload(file_bytes)
            encoders.encode_base64(att_part)
            att_part.add_header("Content-Disposition", "attachment", filename=sanitize_email_header(filename))
            root_msg.attach(att_part)
        msg = root_msg
    else:
        msg = alt_part

    clean_subject = sanitize_email_header(subject)
    clean_from_name = sanitize_email_header(config["from_name"])
    clean_from_email = sanitize_email_header(config["from_email"])
    msg["Subject"] = clean_subject
    msg["From"] = f"{clean_from_name} <{clean_from_email}>" if clean_from_name else clean_from_email
    msg["To"] = to_display
    reply_list = parse_email_list(reply_to)
    if reply_list:
        msg["Reply-To"] = sanitize_email_header(", ".join(reply_list))

    from config.settings import settings as _app_settings
    if config["mock_mode"] and not _app_settings.pln_allow_oauth_in_test:
        _log_email_record(
            to_display,
            clean_subject,
            "SIMULATED",
            "Mock / Test mode aktif",
            agenda_id=agenda_id,
            jenis_email=jenis_email,
            transport="simulated",
        )
        return True, "Email tercatat pada log audit (Mode Simulasi/Test)"

    # Gunakan Google OAuth (Gmail REST API) jika aktif & bukan uji override SMTP manual
    if not custom_config:
        try:
            from services.reservasi.google_oauth_email import is_google_oauth_active
            if is_google_oauth_active():
                adapter = get_email_transport_adapter("google_oauth", allow_db=True)
                ok_oauth, msg_oauth = adapter.send_message(msg, recipients, cfg=config)
                _log_email_record(
                    to_display,
                    clean_subject,
                    "SENT" if ok_oauth else "OAUTH_ERROR",
                    msg_oauth,
                    agenda_id=agenda_id,
                    jenis_email=jenis_email,
                    transport="google_oauth",
                )
                return ok_oauth, msg_oauth
        except Exception as exc:
            err_msg = f"Gagal mengirim email via Google OAuth: {exc}"
            _log_email_record(
                to_display,
                clean_subject,
                "OAUTH_ERROR",
                str(exc),
                agenda_id=agenda_id,
                jenis_email=jenis_email,
                transport="google_oauth",
            )
            return False, err_msg

    if config["mock_mode"]:
        _log_email_record(
            to_display,
            clean_subject,
            "SIMULATED",
            "Mock / Test mode aktif",
            agenda_id=agenda_id,
            jenis_email=jenis_email,
            transport="simulated",
        )
        return True, "Email tercatat pada log audit (Mode Simulasi/Test)"

    if _app_settings.email_transport_mode == "ms_graph" and not custom_config:
        ok_graph, msg_graph = get_email_transport_adapter("ms_graph").send_message(msg, recipients, cfg=config)
        _log_email_record(
            to_display,
            clean_subject,
            "SENT" if ok_graph else "ERROR",
            msg_graph,
            agenda_id=agenda_id,
            jenis_email=jenis_email,
            transport="ms_graph",
        )
        return ok_graph, msg_graph

    if config["host"] == "localhost" and not config["user"]:
        _log_email_record(
            to_display,
            clean_subject,
            "SIMULATED",
            "SMTP belum dikonfigurasi (.env/settings)",
            agenda_id=agenda_id,
            jenis_email=jenis_email,
            transport="smtp",
        )
        return False, "Server SMTP belum dikonfigurasi."

    try:
        validate_smtp_target(config["host"], config["port"])
    except ValueError as ssrf_err:
        _log_email_record(
            to_display,
            clean_subject,
            "BLOCKED_SMTP",
            str(ssrf_err),
            agenda_id=agenda_id,
            jenis_email=jenis_email,
            transport="smtp",
        )
        return False, str(ssrf_err)

    smtp_timeout = float(config.get("timeout") or DEFAULT_EMAIL_TIMEOUT_SECONDS)
    try:
        if config["use_ssl"] or config["port"] == 465:
            server = smtplib.SMTP_SSL(config["host"], config["port"], timeout=smtp_timeout)
        else:
            server = smtplib.SMTP(config["host"], config["port"], timeout=smtp_timeout)
            if config["use_tls"]:
                server.starttls()
        if config["user"] and config["password"]:
            server.login(config["user"], config["password"])
        server.send_message(msg, from_addr=clean_from_email, to_addrs=recipients)
        server.quit()
        msg_ok = f"Email berhasil dikirim ke {to_display} via {config['host']}:{config['port']}"
        _log_email_record(
            to_display,
            clean_subject,
            "SENT",
            msg_ok,
            agenda_id=agenda_id,
            jenis_email=jenis_email,
            transport="smtp",
        )
        return True, msg_ok
    except smtplib.SMTPAuthenticationError as auth_err:
        err_id = uuid.uuid4().hex[:8]
        logger.warning("SMTP auth failed [%s] host=%s: %s", err_id, config["host"], auth_err)
        _log_email_record(
            to_display,
            clean_subject,
            "AUTH_ERROR",
            f"[{err_id}] {auth_err}",
            agenda_id=agenda_id,
            jenis_email=jenis_email,
            transport="smtp",
        )
        return False, f"Autentikasi SMTP ditolak server email. Periksa username/App Password (ref: {err_id})."
    except Exception as exc:
        err_id = uuid.uuid4().hex[:8]
        logger.warning("SMTP send failed [%s] host=%s:%s: %s", err_id, config["host"], config["port"], exc)
        _log_email_record(
            to_display,
            clean_subject,
            "ERROR",
            f"[{err_id}] {exc}",
            agenda_id=agenda_id,
            jenis_email=jenis_email,
            transport="smtp",
        )
        return False, f"Gagal mengirim email melalui server SMTP (ref: {err_id})."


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
  <div class="ftr">&copy; {now_wib().year} PT PLN Nusantara Power Services &mdash; Divisi TDC</div>
</div></body></html>"""


# Menguji koneksi SMTP dan mengirim email verifikasi ke alamat tujuan
def test_smtp_connection(to_email: str, custom_config: Optional[Dict[str, Any]] = None) -> Tuple[bool, str]:
    subject = "[TDC PLN NPS] Verifikasi Koneksi Layanan Email Terpadu"
    content = f"<p>Ini adalah email uji coba dari Sistem Terpadu Manajemen & Monitoring TDC PLN NPS ({now_wib().strftime('%Y-%m-%d %H:%M:%S WIB')}).</p>"
    html_email = _build_email_html_wrapper("Uji SMTP TDC", "SMTP Terhubung", "#16A34A", content)
    return send_email_message(to_email, subject, html_email, custom_config=custom_config, jenis_email="test")


# Menguji pengiriman email verifikasi menggunakan koneksi Google OAuth 2.0 aktif
def test_google_oauth_connection(to_email: str) -> Tuple[bool, str]:
    subject = "[TDC PLN NPS] Verifikasi Koneksi Gmail OAuth 2.0 Terpadu"
    content = (
        f"<p>Ini adalah email uji coba dari Sistem Terpadu Manajemen &amp; Monitoring TDC PLN NPS "
        f"menggunakan koneksi <strong>Google OAuth 2.0 (Gmail API)</strong> "
        f"({now_wib().strftime('%Y-%m-%d %H:%M:%S WIB')}).</p>"
    )
    html_email = _build_email_html_wrapper("Uji Google OAuth TDC", "Google OAuth Terhubung", "#16A34A", content)
    return send_email_message(to_email, subject, html_email, custom_config=None, jenis_email="test")


# Mengirim notifikasi email ke pemohon saat pengajuan reservasi baru berstatus Pending diterima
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
    ok, _ = send_email_message(
        to_email,
        f"[TDC PLN NPS] Pengajuan Reservasi Diterima - {kode}",
        html_email,
        agenda_id=agenda.get("agenda_id"),
        jenis_email="booking_created",
    )
    return ok


# Mengirim notifikasi persetujuan reservasi beserta QR Code dan tautan presensi digital peserta
def send_reservation_approved_notification(agenda: Dict[str, Any], room_name: str) -> bool:
    to_email = agenda.get("agenda_pic_email")
    if not to_email:
        return False
    raw_kode = str(agenda.get("agenda_kode") or f"REV-{agenda.get('agenda_id')}")
    kode = html.escape(raw_kode)
    pic = html.escape(str(agenda.get("agenda_pic_nama") or "Pemohon"))
    nama = html.escape(str(agenda.get("agenda_nama") or "-"))
    rname = html.escape(str(room_name))
    tgl = f"{html.escape(str(agenda.get('tgl_agenda') or '-'))} s/d {html.escape(str(agenda.get('tgl_selesai') or agenda.get('tgl_agenda') or '-'))}"
    waktu = f"{html.escape(str(agenda.get('waktu') or '08:00'))} - {html.escape(str(agenda.get('waktu_selesai') or '16:00'))} WIB"

    presensi_block = ""
    inline_images: List[Tuple[str, bytes, str]] = []
    attachments: List[Tuple[str, bytes, str]] = []
    token = str(agenda.get("presensi_token") or "").strip()
    if token:
        try:
            from services.reservasi.presensi_service import get_presensi_url
            from services.sertifikat_eksternal_service import generate_qr_code_image_bytes

            presensi_url = get_presensi_url(token)
            qr_bytes = generate_qr_code_image_bytes(presensi_url)
            safe_kode = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in raw_kode)
            inline_images.append(("qr_presensi", qr_bytes, "image/png"))
            attachments.append((f"QR_Presensi_{safe_kode}.png", qr_bytes, "image/png"))
            escaped_url = html.escape(presensi_url)
            presensi_block = f"""
    <div style="margin-top:20px;padding:18px;background:#F8FAFC;border:1px solid #CBD5E1;border-radius:8px;">
      <div style="font-size:14px;font-weight:700;color:#072440;margin-bottom:6px;">Presensi Digital Peserta (QR Code)</div>
      <p style="margin:0 0 12px 0;font-size:13px;color:#334155;">Bagikan tautan atau QR Code berikut kepada peserta kegiatan (misalnya melalui grup WhatsApp atau ditampilkan di layar ruangan). Form presensi <strong>aktif otomatis pada Hari-H pelaksanaan (WIB)</strong>.</p>
      <div style="text-align:center;margin:14px 0;">
        <img src="cid:qr_presensi" alt="QR Code Presensi" width="168" height="168" style="border:1px solid #CBD5E1;background:#FFFFFF;padding:8px;border-radius:6px;" />
      </div>
      <div style="text-align:center;margin:12px 0;">
        <a href="{escaped_url}" style="display:inline-block;background:#005B94;color:#FFFFFF;text-decoration:none;font-weight:700;font-size:13px;padding:10px 18px;border-radius:6px;">Buka Form Presensi</a>
      </div>
      <div style="font-size:12px;color:#475569;word-break:break-all;background:#FFFFFF;border:1px solid #E2E8F0;padding:8px 10px;border-radius:4px;">
        <strong>Link Siap Salin:</strong><br/>{escaped_url}
      </div>
    </div>"""
        except Exception as exc:
            logger.debug(f"Gagal menyisipkan blok QR presensi email ACC: {exc}")

    content = f"""
    <p>Yth. <strong>{pic}</strong>,</p>
    <p>Permohonan reservasi ruangan Anda untuk kegiatan <strong>{nama}</strong> telah <strong>DISETUJUI</strong>.</p>
    <table class="tbl">
      <tr><td>Kode Reservasi</td><td style="color:#16A34A;"><strong>{kode}</strong></td></tr>
      <tr><td>Ruangan</td><td>{rname}</td></tr>
      <tr><td>Tanggal</td><td>{tgl}</td></tr>
      <tr><td>Waktu</td><td>{waktu}</td></tr>
    </table>{presensi_block}"""
    html_email = _build_email_html_wrapper("Reservasi Disetujui", "Approved", "#16A34A", content)
    ok, _ = send_email_message(
        to_email,
        f"[TDC PLN NPS] Reservasi Ruangan DISETUJUI - {kode}",
        html_email,
        inline_images=inline_images or None,
        attachments=attachments or None,
        agenda_id=agenda.get("agenda_id"),
        jenis_email="booking_approved",
    )
    return ok


# Mengirim notifikasi penolakan pengajuan reservasi beserta catatan alasan pengelola TDC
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
    ok, _ = send_email_message(
        to_email,
        f"[TDC PLN NPS] Pembaruan Status Reservasi - {kode}",
        html_email,
        agenda_id=agenda.get("agenda_id"),
        jenis_email="booking_rejected",
    )
    return ok


def send_reservation_admin_new_booking_notification(agenda: Dict[str, Any], room_name: str) -> bool:
    """
    Kirim notifikasi internal ke Admin / Operator / Sekretaris TDC saat ada pengajuan reservasi
    baru berstatus Pending, jika `email_routing_booking_notify_to` dikonfigurasi di Settings.
    """
    routing = get_email_routing_config()
    recipients = routing.get("booking_notify_to") or []
    if not recipients:
        return False
    kode = html.escape(str(agenda.get("agenda_kode") or f"REV-{agenda.get('agenda_id')}"))
    pic = html.escape(str(agenda.get("agenda_pic_nama") or "Pemohon"))
    kontak = html.escape(str(agenda.get("agenda_pic_kontak") or "-"))
    pic_email = str(agenda.get("agenda_pic_email") or "").strip()
    nama = html.escape(str(agenda.get("agenda_nama") or "-"))
    detail = html.escape(str(agenda.get("agenda_detail") or "-"))
    rname = html.escape(str(room_name))
    tgl = f"{html.escape(str(agenda.get('tgl_agenda') or '-'))} s/d {html.escape(str(agenda.get('tgl_selesai') or agenda.get('tgl_agenda') or '-'))}"
    waktu = f"{html.escape(str(agenda.get('waktu') or '08:00'))} - {html.escape(str(agenda.get('waktu_selesai') or '16:00'))} WIB"
    from config.settings import settings as _app_settings
    app_url = _app_settings.public_base_url or "http://127.0.0.1:8000"
    approval_url = html.escape(f"{app_url}/dashboard?view=approvals")
    content = f"""
    <p>Halo Tim Pengelola TDC,</p>
    <p>Terdapat <strong>pengajuan reservasi ruangan baru (Pending)</strong> yang memerlukan verifikasi &amp; persetujuan:</p>
    <table class="tbl">
      <tr><td>Kode Reservasi</td><td><strong>{kode}</strong></td></tr>
      <tr><td>Kegiatan</td><td><strong>{nama}</strong></td></tr>
      <tr><td>Ruangan</td><td>{rname}</td></tr>
      <tr><td>Tanggal</td><td>{tgl}</td></tr>
      <tr><td>Waktu</td><td>{waktu}</td></tr>
      <tr><td>Pemohon / PIC</td><td>{pic} ({kontak} / {html.escape(pic_email or '-')})</td></tr>
      <tr><td>Keterangan</td><td>{detail}</td></tr>
    </table>
    <div style="text-align:center;margin-top:18px;">
      <a href="{approval_url}" style="display:inline-block;background:#005A9C;color:#FFFFFF;text-decoration:none;font-weight:700;font-size:13px;padding:10px 18px;border-radius:6px;">Buka Antrian Persetujuan</a>
    </div>"""
    html_email = _build_email_html_wrapper("Pengajuan Reservasi Baru", "Perlu Verifikasi", "#005A9C", content)
    ok, _ = send_email_message(
        recipients,
        f"[TDC PLN NPS] Pengajuan Reservasi Baru (Pending) - {kode}",
        html_email,
        reply_to=pic_email or None,
        agenda_id=agenda.get("agenda_id"),
        jenis_email="booking_admin_notify",
    )
    return ok


def send_account_approved_notification(to_email: str, fullname: str, nid: str, role: str) -> bool:
    """Mengirim email pemberitahuan ke pendaftar ketika pengajuan akun telah disetujui Admin."""
    recipient = str(to_email or "").strip()
    if not recipient:
        return False
    from config.settings import settings as _app_settings

    app_url = (_app_settings.public_base_url or "http://127.0.0.1:8000").rstrip("/")
    safe_name = html.escape(str(fullname or "Pengguna"))
    safe_nid = html.escape(str(nid or "-"))
    safe_role = html.escape(str(role or "viewer").upper())
    safe_url = html.escape(app_url)
    content = f"""
    <p>Halo <strong>{safe_name}</strong>,</p>
    <p>Pengajuan pembuatan akun Portal Terpadu <strong>Training &amp; Development Center (TDC) PT PLN Nusantara Power Services</strong> Anda telah <strong>disetujui oleh Admin</strong> dan kini sudah aktif.</p>
    <table class="tbl">
      <tr><td>NID / Username</td><td><strong>{safe_nid}</strong></td></tr>
      <tr><td>Role Akses</td><td><strong>{safe_role}</strong></td></tr>
      <tr><td>Status Akun</td><td><strong>AKTIF</strong></td></tr>
    </table>
    <p style="margin-top:12px;">Silakan masuk menggunakan NID dan kata sandi yang Anda daftarkan saat pengajuan:</p>
    <div style="text-align:center;margin-top:18px;">
      <a href="{safe_url}" style="display:inline-block;background:#005A9C;color:#FFFFFF;text-decoration:none;font-weight:700;font-size:13px;padding:10px 18px;border-radius:6px;">Buka Portal TDC &amp; Masuk</a>
    </div>"""
    html_email = _build_email_html_wrapper("Akun TDC Anda Telah Disetujui", "Akun Aktif", "#15803D", content)
    ok, _ = send_email_message(
        recipient,
        f"[TDC PLN NPS] Pengajuan Akun Disetujui - {nid}",
        html_email,
        jenis_email="account_approved",
    )
    return ok
