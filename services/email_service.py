# ============================================================================
# KATEGORI        : BACKEND SERVICE - EMAIL PENGINGAT & TRANSPORT ADAPTER
# FUNGSI          : Pemindai pengingat masa berlaku TDC 2x (H-60 & H-30) yang
#                   idempoten lintas instance, adapter transport pluggable (SMTP,
#                   Google OAuth, MS Graph), CC tim TDC, & log notifikasi DB.
# CARI            : [CARI: email pengingat, reminder TDC 2x H-60 H-30, EmailTransportAdapter, CC perencanaan, resolve_unified_smtp_config]
# TITIK UBAH UTAMA: resolve_unified_smtp_config, EmailTransportAdapter, get_email_transport_adapter, scan_reminder_candidates, run_daily_email_reminder_scan, send_test_email
# ============================================================================

"""
Service Pengingat Email Masa Berlaku Sertifikat (FASE 3 — diperbarui ke TDC 2x)
PIC: Ahmad Dafa Salam (Dafa)

JADWAL PENGINGAT AKTIF (`TDC_2X`, default Cron harian 09.00–10.00 WIB / 02:00 UTC):
- H-60  (sisa 31–60 hari) : 1x kirim (`{tgl_expired}|H60|ONCE`)
- H-30  (sisa 20–30 hari) : 1x kirim (`{tgl_expired}|H30|ONCE`)
- Di luar jendela H-60 & H-30 (sisa > 60 hari, sisa < 20 hari, Always Active, atau sudah EXPIRED)
  TIDAK dikirimi email pengingat.
(Mode `DEFAULT` lama — H-60/H-30/H-7/EXPIRED — tetap dipertahankan untuk kompatibilitas & test regresi.)

IDEMPOTEN LINTAS INSTANCE: sebelum mengirim, satu baris PENDING "diklaim" di log_notifikasi_email dengan
kunci unik (id_sertifikasi, tipe, periode_key). Instance/cron kedua yang mencoba periode yang sama
otomatis tertolak oleh UNIQUE index, sehingga tidak ada pengingat ganda. Kiriman GAGAL tidak memblokir
percobaan ulang pada cron berikutnya.

PENGAMAN MASA UJI: bila EMAIL_RECIPIENT_ALLOWLIST di-set (daftar email / @domain dipisah koma),
email HANYA dikirim ke alamat yang ada di daftar itu (termasuk CC). Sertifikat lain tetap dicatat sebagai
"diblokir allowlist" tanpa email keluar.
"""

import contextvars
import logging
import os
import re
import smtplib
import time

logger = logging.getLogger("tdc.email")
from abc import ABC, abstractmethod
from datetime import date, timedelta
from email.message import Message
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formatdate, make_msgid
from html import escape
from typing import Any, Dict, List, Optional, Tuple

from config.timeutil import iso_utc, now_utc_naive, now_wib, today_wib

from config.settings import settings
from services.nid_utils import SYNTHETIC_NID_PREFIX, is_placeholder_email, is_synthetic_nid

DEFAULT_EMAIL_TIMEOUT_SECONDS = 15.0
_BATCH_SMTP_CFG_VAR: contextvars.ContextVar[Optional[Dict[str, Any]]] = contextvars.ContextVar(
    "tdc_batch_smtp_cfg", default=None
)


def sanitize_email_header(value: Any) -> str:
    """Hilangkan seluruh karakter CR/LF/NUL untuk mencegah SMTP header injection (F-27)."""
    return re.sub(r"[\r\n\x00]+", " ", str(value or "")).strip()


def sanitize_outbox_filename(filename: str) -> str:
    """Sanitasi nama berkas outbox agar aman dari path traversal & karakter berbahaya."""
    leaf = os.path.basename(str(filename or "").strip())
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", leaf).strip("._")
    if not clean:
        clean = "email_preview"
    if not clean.lower().endswith(".html"):
        clean = f"{clean}.html"
    return clean[:180]


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _should_read_db_settings(allow_db: Optional[bool] = None) -> bool:
    if allow_db is not None:
        return bool(allow_db)
    return (not settings.pln_testing) or settings.pln_allow_db_smtp_in_test


def _load_db_email_settings(
    prefixes: Tuple[str, ...],
    exact_keys: Tuple[str, ...] = (),
    db=None,
) -> Dict[str, str]:
    out: Dict[str, str] = {}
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
                    out[var] = r.setting_value.strip()
        finally:
            if own_session and db is not None:
                db.close()
    except Exception:
        pass
    return out


def resolve_unified_smtp_config(
    *,
    allow_db: Optional[bool] = None,
    custom_override: Optional[Dict[str, Any]] = None,
    db_settings: Optional[Dict[str, str]] = None,
    default_from_email: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Resolver konfigurasi SMTP terpadu untuk seluruh modul (Monitoring & Reservasi).
    Prioritas: custom_override -> tabel `reservasi.settings` -> environment `.env`.
    """
    env_host = settings.smtp_host
    try:
        env_port = int(settings.smtp_port or 587)
    except (ValueError, TypeError):
        env_port = 587
    env_user = settings.smtp_user
    env_pass = settings.smtp_password.strip()
    fallback_from = default_from_email or f"noreply.tdc@{settings.corp_email_domain}"
    env_from = settings.smtp_from_email or env_user or fallback_from
    env_from_name = settings.smtp_from_name or "Sistem Monitoring Sertifikasi TDC PLN NPS"
    env_tls = settings.smtp_use_tls.lower() in ("true", "1", "yes")
    env_ssl = settings.smtp_use_ssl.lower() in ("true", "1", "yes") or env_port == 465

    loaded_db: Dict[str, str] = {}
    if _should_read_db_settings(allow_db):
        loaded_db = (
            db_settings
            if db_settings is not None
            else _load_db_email_settings(("smtp_",))
        )

    db_host = loaded_db.get("smtp_host", "").strip()
    db_user = loaded_db.get("smtp_user", "").strip()
    db_pass = ""
    if loaded_db.get("smtp_password"):
        try:
            from services.crypto_service import decrypt_secret
            db_pass = decrypt_secret(loaded_db.get("smtp_password", "")).strip()
        except Exception:
            db_pass = ""

    use_db_smtp = bool(db_host and db_host.lower() != "localhost" and (db_user or db_pass))
    stored_host = (db_host if use_db_smtp else (env_host or db_host or "")).strip()
    stored_port_raw = (
        loaded_db.get("smtp_port")
        if use_db_smtp
        else (settings.smtp_port or loaded_db.get("smtp_port") or "587")
    )
    try:
        stored_port = int(stored_port_raw)
    except (ValueError, TypeError):
        stored_port = 587
    stored_user = (db_user if use_db_smtp else (env_user or db_user)).strip()
    stored_pass = (db_pass if use_db_smtp else (env_pass or db_pass)).strip()

    ov = custom_override or {}
    host = str(ov.get("host") or "").strip() or stored_host
    port_val = ov.get("port") if ov.get("port") not in (None, "") else stored_port
    try:
        port = int(port_val)
    except (ValueError, TypeError):
        port = 587
    ov_user = ov.get("user")
    user = str(ov_user).strip() if (ov_user is not None and str(ov_user).strip() != "") else stored_user

    ov_pass = ov.get("password")
    if ov_pass is not None and str(ov_pass).strip() not in ("", "********"):
        password = str(ov_pass).strip()
    elif ov:
        same_target = (
            host.strip().lower() == stored_host.lower()
            and port == stored_port
            and user.strip().lower() == stored_user.lower()
        )
        password = stored_pass if same_target else ""
    else:
        password = stored_pass

    use_tls_val = ov.get("use_tls") if ov.get("use_tls") is not None else loaded_db.get("smtp_use_tls", settings.smtp_use_tls)
    use_ssl_val = ov.get("use_ssl") if ov.get("use_ssl") is not None else loaded_db.get("smtp_use_ssl", settings.smtp_use_ssl)
    use_tls = str(use_tls_val).lower() in ("true", "1", "yes")
    use_ssl = str(use_ssl_val).lower() in ("true", "1", "yes") or port == 465

    from_email = (
        ov.get("from_email")
        or (loaded_db.get("smtp_from_email") if use_db_smtp else (settings.smtp_from_email or loaded_db.get("smtp_from_email")))
        or user
        or env_from
    ).strip()
    from_name = (ov.get("from_name") or loaded_db.get("smtp_from_name") or env_from_name).strip()
    mock_mode = settings.pln_testing or str(
        ov.get("mock_mode") or loaded_db.get("smtp_mock") or settings.smtp_mock
    ).lower() in ("true", "1", "yes")

    return {
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "has_db_password": bool(db_pass),
        "has_env_password": bool(env_pass),
        "from": from_email,
        "from_email": from_email,
        "from_name": from_name,
        "use_tls": use_tls,
        "use_ssl": use_ssl,
        "mock_mode": mock_mode,
        "timeout": DEFAULT_EMAIL_TIMEOUT_SECONDS,
        "source": "db_settings" if use_db_smtp else ("env" if env_host else "default"),
    }


def smtp_config(allow_db: Optional[bool] = None, db_settings: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """
    Dibaca saat dipakai (bukan saat import) agar perubahan DB Settings / env langsung berlaku.
    Prioritas: tabel `reservasi.settings` (non-localhost & berkredensial) -> fallback `.env`.
    Di-skip saat `PLN_TESTING=1` kecuali override eksplisit (`allow_db=True` / `PLN_ALLOW_DB_SMTP_IN_TEST=1`).
    """
    return resolve_unified_smtp_config(allow_db=allow_db, db_settings=db_settings)


# Mengecek apakah pengirim Google OAuth 2.0 Gmail API aktif dari konfigurasi database
def google_oauth_enabled(allow_db: Optional[bool] = None, db_settings: Optional[Dict[str, str]] = None) -> bool:
    if not _should_read_db_settings(allow_db):
        return False
    if db_settings is not None:
        return bool(
            db_settings.get("email_transport_mode", "").strip().lower() == "google_oauth"
            and db_settings.get("google_oauth_email", "").strip()
            and db_settings.get("google_oauth_refresh_token", "").strip()
        )
    try:
        from services.reservasi.google_oauth_email import is_google_oauth_active
        return is_google_oauth_active()
    except Exception:
        return False


# Mengecek apakah transport email (Google OAuth atau SMTP) aktif dan terkonfigurasi
def smtp_enabled(allow_db: Optional[bool] = None) -> bool:
    if google_oauth_enabled(allow_db=allow_db):
        return True
    c = smtp_config(allow_db=allow_db)
    return bool(c["host"] and c["user"] and c["password"])


CC_TIM_PERENCANAAN_TDC = settings.cc_tim_perencanaan_tdc


def _parse_cc_addresses(raw: str) -> List[str]:
    out: List[str] = []
    seen: set = set()
    cleaned = re.sub(r"[\ufeff\u200b\u200c\u200d\u00a0]", "", str(raw or ""))
    for part in re.split(r"[,;\r\n]+", cleaned):
        m = re.search(r"<([^>]+)>", part)
        addr = (m.group(1) if m else part).strip().strip("\"'`<>").strip()
        if addr and "@" in addr and "." in addr.split("@", 1)[-1]:
            key = addr.lower()
            if key not in seen:
                seen.add(key)
                out.append(addr)
    return out


def get_cc_tim_perencanaan_list(
    allow_db: Optional[bool] = None,
    db_settings: Optional[Dict[str, str]] = None,
) -> List[str]:
    """Baca daftar alamat CC Tim Perencanaan TDC: prioritas DB `email_routing_cert_cc` -> fallback env."""
    if _should_read_db_settings(allow_db):
        loaded = db_settings if db_settings is not None else _load_db_email_settings(("email_routing_cert_cc",))
        db_cc = _parse_cc_addresses(loaded.get("email_routing_cert_cc", ""))
        if db_cc:
            return db_cc
    env_cc = settings.cc_tim_perencanaan_tdc or CC_TIM_PERENCANAAN_TDC
    return _parse_cc_addresses(env_cc)


def get_cc_tim_perencanaan_tdc(
    allow_db: Optional[bool] = None,
    db_settings: Optional[Dict[str, str]] = None,
) -> str:
    """Mengembalikan string CC Tim Perencanaan TDC aktif (dipisah koma bila multi-alamat)."""
    addrs = get_cc_tim_perencanaan_list(allow_db=allow_db, db_settings=db_settings)
    return ", ".join(addrs) if addrs else CC_TIM_PERENCANAAN_TDC
EXPIRED_MAX_DAYS = settings.email_expired_max_days
MAX_PER_RUN = settings.email_max_per_run
TIME_BUDGET_SECONDS = float(settings.email_time_budget_seconds)
APP_BASE_URL = settings.public_base_url


def app_base_url() -> str:
    """Mengembalikan URL resmi sistem monitoring dari konfigurasi PUBLIC_BASE_URL / APP_BASE_URL."""
    raw = (settings.public_base_url or APP_BASE_URL or "").strip()
    if not raw:
        return "http://127.0.0.1:8000"
    if not raw.startswith("http://") and not raw.startswith("https://"):
        raw = f"https://{raw}"
    return raw.rstrip("/")


EMAIL_OUTBOX_DIR = os.getenv("EMAIL_OUTBOX_DIR", "").strip() or os.path.join("storage", "email_outbox")
try:
    os.makedirs(EMAIL_OUTBOX_DIR, exist_ok=True)
    _probe = os.path.join(EMAIL_OUTBOX_DIR, ".probe")
    with open(_probe, "w") as _f:
        _f.write("ok")
    os.remove(_probe)
except Exception:  # Vercel: filesystem read-only kecuali /tmp
    EMAIL_OUTBOX_DIR = os.path.join("/tmp", "email_outbox")
    try:
        os.makedirs(EMAIL_OUTBOX_DIR, exist_ok=True)
    except Exception:
        pass

TIER_PRIORITY = {"EXPIRED": 0, "H-7": 1, "H-20": 2, "H-30": 3, "H-60": 4}
TIER_LABEL = {
    "H-60": "Pemberitahuan 2 Bulan Sebelum Expired (H-60)",
    "H-30": "Pengingat 1 Bulan Sebelum Expired (H-30)",
    "H-20": "Pengingat Kedua 20 Hari Sebelum Expired (H-20)",
    "H-7": "Pengingat Harian (H-7)",
    "EXPIRED": "Peringatan Kedaluwarsa",
}


# ==============================================================================
# ATURAN JADWAL
# ==============================================================================
def classify_reminder_tier(sisa_hari: int) -> Optional[str]:
    """EXPIRED (<0), H-7 (0–7), H-30 (8–30), H-60 (31–60), None (>60)."""
    if sisa_hari < 0:
        return "EXPIRED"
    if sisa_hari <= 7:
        return "H-7"
    if sisa_hari <= 30:
        return "H-30"
    if sisa_hari <= 60:
        return "H-60"
    return None


def classify_reminder_tier_tdc2x(sisa_hari: int) -> Optional[str]:
    """
    Aturan Pengingat Jatuh Tempo TDC 2X:
    Notifikasi HANYA dikirim 2 kali sebelum expired:
    1. `H-60` (2 bulan sebelum expired: 31 <= sisa_hari <= 60) — 1x kirim
    2. `H-30` (1 bulan sebelum expired: 20 <= sisa_hari <= 30) — 1x kirim
    Di luar jendela H-60 dan H-30 (termasuk sisa < 20 hari seperti H-7, H-4, H-3, H-2, H-1,
    hari-H, dan sertifikat yang sudah kedaluwarsa) TIDAK AKAN dikirimi email pengingat (mengembalikan None).
    """
    if 31 <= sisa_hari <= 60:
        return "H-60"
    if 20 <= sisa_hari <= 30:
        return "H-30"
    return None


def reminder_period_key(tgl_expired: str, sisa_hari: int, tier: str, today=None, schedule_mode: str = "DEFAULT") -> Optional[str]:
    """
    Kunci periode pengingat. Dua pengiriman dengan kunci sama untuk sertifikat yang sama tidak mungkin terjadi.
    Kunci menyertakan tgl_expired sehingga setelah PERPANJANGAN siklus pengingat dimulai lagi dari awal.
    Mengembalikan None bila pengingat tidak perlu dikirim (mis. expired terlalu lama).
    """
    today = today or today_wib()
    exp = str(tgl_expired)[:10]
    if (schedule_mode or "DEFAULT").upper() == "TDC_2X":
        if tier == "H-60":
            return f"{exp}|H60|ONCE"
        if tier == "H-30":
            return f"{exp}|H30|ONCE"
        return None
    if tier == "H-7":
        return f"{exp}|H7|{today.isoformat()}"                 # harian
    if tier == "H-20":
        return f"{exp}|H20|ONCE"                                # 1x pada jendela H-20
    if tier == "H-30":
        return f"{exp}|H30|W{max(0, (30 - sisa_hari) // 7)}"    # mingguan: sisa 30–24=W0, 23–17=W1, 16–10=W2, 9–8=W3
    if tier == "H-60":
        return f"{exp}|H60"                                     # bulanan (jendela 31–60 hari = 1 bulan)
    if tier == "EXPIRED":
        lewat = -sisa_hari
        if lewat > EXPIRED_MAX_DAYS:
            return None
        return f"{exp}|EXP|M{(lewat - 1) // 30}"                # per 30 hari setelah expired
    return None


def _allowlist() -> List[str]:
    """Daftar penerima mode uji. Toleran terhadap salah ketik umum saat mengisi env Vercel:
    tanda kutip, spasi, BOM / karakter tak terlihat, pemisah ';' atau baris baru, format "Nama <email>"."""
    raw = _env("EMAIL_RECIPIENT_ALLOWLIST")
    raw = re.sub(r"[\ufeff\u200b\u200c\u200d\u00a0]", "", raw or "")
    out = []
    for part in re.split(r"[,;\s]+", raw):
        m = re.search(r"<([^>]+)>", part)
        item = (m.group(1) if m else part).strip().strip("\"'`<>").strip().lower()
        if item:
            out.append(item)
    return out


def allowlist_masked() -> List[str]:
    """Allowlist tersamar untuk diagnosa di UI (mis. ahm***13@gmail.com)."""
    def mask(a: str) -> str:
        if "@" not in a:
            return a
        local, dom = a.split("@", 1)
        return (local[:3] + "***" + local[-2:] if len(local) > 6 else local[:1] + "***") + "@" + dom
    return [mask(a) for a in _allowlist()]


# Memeriksa apakah alamat penerima diizinkan oleh EMAIL_RECIPIENT_ALLOWLIST
def is_recipient_allowed(email: str) -> bool:
    if is_placeholder_email(email):
        return False
    allow = _allowlist()
    if not allow:
        return True
    e = (email or "").strip().lower()
    for a in allow:
        if a.startswith("@") and e.endswith(a):
            return True
        if e == a:
            return True
        # Gmail plus-addressing: nama+label@gmail.com diizinkan bila nama@gmail.com ada di allowlist
        if "+" in e and "@" in e:
            local, dom = e.split("@", 1)
            if f"{local.split('+', 1)[0]}@{dom}" == a:
                return True
    return False


# ==============================================================================
# TEMPLATE EMAIL
# ==============================================================================
def _fmt_tanggal(iso: str) -> str:
    bulan = ["", "Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September",
             "Oktober", "November", "Desember"]
    try:
        y, m, d = str(iso)[:10].split("-")
        return f"{int(d)} {bulan[int(m)]} {y}"
    except Exception:
        return str(iso)


def _headline(cert: Dict[str, Any], tipe: str) -> Tuple[str, str, str]:
    sisa = int(cert["sisa_hari"])
    if tipe == "EXPIRED":
        return "#B91C1C", f"Sertifikat telah kedaluwarsa {abs(sisa)} hari yang lalu", "[Peringatan Expired]"
    if tipe == "H-7":
        teks = "Sertifikat berakhir HARI INI" if sisa == 0 else f"Sertifikat berakhir dalam {sisa} hari"
        return "#B91C1C", teks + " — pengingat harian", "[Pengingat Harian H-7]"
    if tipe == "H-20":
        return "#D97706", f"Sertifikat berakhir dalam {sisa} hari — pengingat kedua (H-20)", "[Pengingat Kedua H-20]"
    if tipe == "H-30":
        return "#B45309", f"Sertifikat berakhir dalam {sisa} hari — pengingat 1 bulan sebelum expired (H-30)", "[Pengingat H-30]"
    return "#0B4A80", f"Sertifikat berakhir dalam {sisa} hari — pemberitahuan awal perencanaan diklat", "[Pemberitahuan Awal H-60]"


def render_official_email_html(
    cert: Dict[str, Any],
    tipe_pengingat: str,
    cc_display: Optional[str] = None,
) -> str:
    """Email HTML resmi (tabel inline-style agar tampil konsisten di Gmail/Outlook)."""
    warna, headline, _ = _headline(cert, tipe_pengingat)
    e = {k: escape(str(cert.get(k) if cert.get(k) is not None else "-")) for k in
         ("nama_lengkap", "nid", "kode_sertifikasi", "judul_sertifikasi", "nomor_sertifikat", "masa_berlaku_tahun")}
    terbit = escape(_fmt_tanggal(cert.get("tgl_terbit", "")))
    expired = escape(_fmt_tanggal(cert.get("tgl_expired", "")))
    cc = escape(cc_display if cc_display is not None else get_cc_tim_perencanaan_tdc())
    link = escape(app_base_url())
    return f"""<!DOCTYPE html>
<html lang="id"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<base target="_blank">
<title>Pengingat Masa Berlaku Sertifikat — PLN Nusantara Power Services</title></head>
<body style="margin:0;padding:24px 12px;background:#F1F5F9;font-family:Segoe UI,Arial,sans-serif;color:#0F172A;">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:640px;margin:0 auto;background:#FFFFFF;border:1px solid #CBD5E1;border-radius:10px;overflow:hidden;">
<tr><td style="background:#003366;color:#FFFFFF;padding:18px 24px;">
<div style="font-size:12px;letter-spacing:.04em;color:#BFDBFE;font-weight:700;">PT PLN NUSANTARA POWER SERVICES — DIVISI TDC</div>
<div style="font-size:18px;font-weight:700;margin-top:4px;">Sistem Monitoring Sertifikasi &amp; Pelatihan</div></td></tr>
<tr><td style="background:{warna};color:#FFFFFF;padding:12px 24px;font-size:14px;font-weight:700;">{escape(headline)}</td></tr>
<tr><td style="padding:24px;font-size:14px;line-height:1.6;">
<p style="margin:0 0 12px;">Yth. Bapak/Ibu <strong>{e['nama_lengkap']}</strong> (NID {e['nid']}),</p>
<p style="margin:0 0 16px;">Berikut sertifikat kompetensi Anda yang perlu ditindaklanjuti:</p>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;font-size:14px;">
<tr><td style="padding:8px 12px;border:1px solid #E2E8F0;background:#F8FAFC;font-weight:700;width:38%;">Sertifikat</td><td style="padding:8px 12px;border:1px solid #E2E8F0;">[{e['kode_sertifikasi']}] {e['judul_sertifikasi']}</td></tr>
<tr><td style="padding:8px 12px;border:1px solid #E2E8F0;background:#F8FAFC;font-weight:700;">Nomor Sertifikat</td><td style="padding:8px 12px;border:1px solid #E2E8F0;">{e['nomor_sertifikat']}</td></tr>
<tr><td style="padding:8px 12px;border:1px solid #E2E8F0;background:#F8FAFC;font-weight:700;">Tanggal Terbit</td><td style="padding:8px 12px;border:1px solid #E2E8F0;">{terbit} (masa berlaku {e['masa_berlaku_tahun']} tahun)</td></tr>
<tr><td style="padding:8px 12px;border:1px solid #E2E8F0;background:#F8FAFC;font-weight:700;">Berlaku Sampai</td><td style="padding:8px 12px;border:1px solid #E2E8F0;font-weight:700;color:{warna};">{expired}</td></tr>
</table>
<p style="margin:16px 0 0;">Mohon koordinasikan perpanjangan sertifikat dengan Tim Perencanaan TDC. Setelah sertifikat baru terbit, unggah scan-nya melalui Admin/Staff TDC agar pengingat berhenti.</p>
<div style="margin:20px 0 12px;text-align:left;">
  <!--[if mso]>
  <v:roundrect xmlns:v="urn:schemas-microsoft-com:vml" xmlns:w="urn:schemas-microsoft-com:office:word" href="{link}" style="height:42px;v-text-anchor:middle;width:240px;" arcsize="14%" stroke="f" fillcolor="#003366">
    <w:anchorlock/>
    <center style="color:#ffffff;font-family:sans-serif;font-size:14px;font-weight:bold;">Buka Sistem Monitoring &rarr;</center>
  </v:roundrect>
  <![endif]-->
  <a href="{link}" target="_blank" rel="noopener noreferrer" style="background:#003366;background-color:#003366;border:1px solid #002244;border-radius:6px;color:#FFFFFF;display:inline-block;font-family:Segoe UI,Arial,sans-serif;font-size:14px;font-weight:700;line-height:42px;text-align:center;text-decoration:none;width:auto;padding:0 24px;-webkit-text-size-adjust:none;mso-hide:all;cursor:pointer;">Buka Sistem Monitoring &rarr;</a>
</div>
<p style="margin:8px 0 0;font-size:12px;color:#64748B;">Atau akses langsung melalui browser: <a href="{link}" target="_blank" rel="noopener noreferrer" style="color:#0078C1;text-decoration:underline;font-weight:600;">{link}</a></p>
<p style="margin:16px 0 0;font-size:12.5px;color:#475569;">Tembusan: Tim Perencanaan TDC ({cc}) untuk penganggaran dan penjadwalan perpanjangan.</p>
</td></tr>
<tr><td style="background:#F8FAFC;padding:12px 24px;font-size:12px;color:#64748B;text-align:center;">Email otomatis — mohon tidak membalas ke alamat pengirim. Divisi TDC PT PLN Nusantara Power Services.</td></tr>
</table></body></html>"""


# Merender isi email pengingat sertifikat versi plain-text sebagai fallback multipart
def render_plain_text(
    cert: Dict[str, Any],
    tipe: str,
    cc_display: Optional[str] = None,
) -> str:
    _, headline, _ = _headline(cert, tipe)
    link = app_base_url()
    cc_val = cc_display if cc_display is not None else get_cc_tim_perencanaan_tdc()
    return (f"{headline}\n\nYth. {cert.get('nama_lengkap')} (NID {cert.get('nid')}),\n\n"
            f"Sertifikat : [{cert.get('kode_sertifikasi')}] {cert.get('judul_sertifikasi')}\n"
            f"Nomor      : {cert.get('nomor_sertifikat')}\n"
            f"Berlaku s/d: {_fmt_tanggal(cert.get('tgl_expired', ''))}\n\n"
            f"Mohon koordinasikan perpanjangan dengan Tim Perencanaan TDC ({cc_val}).\n"
            f"Buka Sistem Monitoring: {link}\n")


# Menyusun pesan MIME email pengingat lengkap dengan HTML, plain-text, Reply-To, dan CC
def build_message(
    cert: Dict[str, Any],
    tipe: str,
    to_email: str,
    cc_email: Optional[str],
    *,
    cfg: Optional[Dict[str, Any]] = None,
    cc_display: Optional[str] = None,
) -> Tuple[MIMEMultipart, str]:
    cfg = cfg or _BATCH_SMTP_CFG_VAR.get() or smtp_config()
    _, _, label = _headline(cert, tipe)
    raw_subject = f"{label} {cert.get('judul_sertifikasi')} — {cert.get('nama_lengkap')} ({cert.get('nid')})"
    clean_from_name = sanitize_email_header(cfg.get("from_name", ""))
    clean_from_addr = sanitize_email_header(cfg.get("from", ""))
    clean_to = sanitize_email_header(to_email)
    clean_cc = sanitize_email_header(cc_email) if cc_email else ""
    msg = MIMEMultipart("alternative")
    msg["Subject"] = sanitize_email_header(raw_subject)
    msg["From"] = f"{clean_from_name} <{clean_from_addr}>" if clean_from_name else clean_from_addr
    msg["To"] = clean_to
    if clean_cc:
        msg["Cc"] = clean_cc
    msg["Date"] = formatdate(localtime=True)
    domain_part = sanitize_email_header(clean_from_addr.split("@")[-1] or "pln-tdc.local")
    msg["Message-ID"] = sanitize_email_header(make_msgid(domain=domain_part))
    if clean_cc:
        msg["Reply-To"] = clean_cc
    msg["Auto-Submitted"] = "auto-generated"
    msg["X-Auto-Response-Suppress"] = "All"
    effective_cc_display = cc_display if cc_display is not None else (clean_cc or CC_TIM_PERENCANAAN_TDC)
    msg.attach(MIMEText(render_plain_text(cert, tipe, cc_display=effective_cc_display), "plain", "utf-8"))
    html = render_official_email_html(cert, tipe, cc_display=effective_cc_display)
    msg.attach(MIMEText(html, "html", "utf-8"))
    return msg, html


# ==============================================================================
# UNIFIED EMAIL TRANSPORT ADAPTER (SMTP | GOOGLE OAUTH 2.0 | MS GRAPH STUB)
# ==============================================================================
# Kontrak antarmuka adapter transport pengiriman email (SMTP, Google OAuth, atau MS Graph)
class EmailTransportAdapter(ABC):
    name: str = "abstract"

    @abstractmethod
    def send_message(
        self,
        msg: Message,
        recipients: List[str],
        *,
        cfg: Optional[Dict[str, Any]] = None,
    ) -> Tuple[bool, str]:
        ...


# Adapter pengiriman email melalui server SMTP menggunakan koneksi _SmtpSession
class SmtpEmailTransportAdapter(EmailTransportAdapter):
    name = "smtp"

    def open_session(self, cfg: Optional[Dict[str, Any]] = None) -> "_SmtpSession":
        return _SmtpSession(cfg=cfg)

    def send_message(
        self,
        msg: Message,
        recipients: List[str],
        *,
        cfg: Optional[Dict[str, Any]] = None,
    ) -> Tuple[bool, str]:
        c = cfg or smtp_config()
        if not c.get("host") or not c.get("user"):
            return False, "Server SMTP belum dikonfigurasi."
        sess = _SmtpSession(cfg=c)
        try:
            sess.send(msg, recipients)
            return True, f"Email berhasil dikirim ke {', '.join(recipients)} via {c['host']}:{c['port']}"
        except Exception as exc:
            return False, f"{type(exc).__name__}: {exc}"
        finally:
            sess.close()


# Adapter pengiriman email melalui Google OAuth 2.0 dan Gmail REST API
class GoogleOAuthEmailTransportAdapter(EmailTransportAdapter):
    name = "google_oauth"

    def send_message(
        self,
        msg: Message,
        recipients: List[str],
        *,
        cfg: Optional[Dict[str, Any]] = None,
    ) -> Tuple[bool, str]:
        from services.reservasi.google_oauth_email import send_via_google_oauth

        return send_via_google_oauth(msg, db=None)


class MsGraphEmailTransportAdapter(EmailTransportAdapter):
    """Stub Adapter Enterprise Microsoft 365 / Graph API (siap drop-in saat deployment PLN)."""

    name = "ms_graph"

    def send_message(
        self,
        msg: Message,
        recipients: List[str],
        *,
        cfg: Optional[Dict[str, Any]] = None,
    ) -> Tuple[bool, str]:
        if settings.pln_testing:
            return True, "Email disimulasikan melalui MS Graph API stub (Mode Test)"
        tenant = os.getenv("MS_GRAPH_TENANT_ID", "").strip()
        cid = os.getenv("MS_GRAPH_CLIENT_ID", "").strip()
        csec = os.getenv("MS_GRAPH_CLIENT_SECRET", "").strip()
        sender = os.getenv("MS_GRAPH_SENDER", "").strip()
        if not (tenant and cid and csec and sender):
            return (
                False,
                "Transport MS Graph API belum dikonfigurasi (set MS_GRAPH_TENANT_ID, MS_GRAPH_CLIENT_ID, MS_GRAPH_CLIENT_SECRET, MS_GRAPH_SENDER).",
            )
        return False, "MS Graph API endpoint menunggu aktivasi kredensial produksi PLN."


# Memilih adapter transport email aktif (Google OAuth, MS Graph, atau SMTP)
def get_email_transport_adapter(
    mode: Optional[str] = None,
    *,
    allow_db: Optional[bool] = None,
    db_settings: Optional[Dict[str, str]] = None,
) -> EmailTransportAdapter:
    chosen = (mode or "").strip().lower()
    if not chosen:
        if google_oauth_enabled(allow_db=allow_db, db_settings=db_settings):
            chosen = "google_oauth"
        elif settings.email_transport_mode == "ms_graph":
            chosen = "ms_graph"
        else:
            chosen = "smtp"
    if chosen == "google_oauth":
        return GoogleOAuthEmailTransportAdapter()
    if chosen == "ms_graph":
        return MsGraphEmailTransportAdapter()
    return SmtpEmailTransportAdapter()


# ==============================================================================
# SMTP
# ==============================================================================
def _open_smtp():
    cfg = _BATCH_SMTP_CFG_VAR.get() or smtp_config()
    timeout = float(cfg.get("timeout") or DEFAULT_EMAIL_TIMEOUT_SECONDS)
    if cfg.get("use_ssl") or cfg["port"] == 465:
        server = smtplib.SMTP_SSL(cfg["host"], cfg["port"], timeout=timeout)
    else:
        server = smtplib.SMTP(cfg["host"], cfg["port"], timeout=timeout)
        server.ehlo()
        if cfg.get("use_tls", True):
            server.starttls()
            server.ehlo()
    if cfg.get("user") and cfg.get("password"):
        server.login(cfg["user"], cfg["password"])
    return server


class _SmtpSession:
    """Satu koneksi SMTP untuk satu putaran cron, tersambung ulang otomatis sekali bila terputus."""

    def __init__(self, cfg: Optional[Dict[str, Any]] = None):
        self.server = None
        self._cfg = cfg

    def send(self, msg, recipients: List[str]) -> None:
        cfg = self._cfg or _BATCH_SMTP_CFG_VAR.get() or smtp_config()
        for attempt in (1, 2):
            try:
                if self.server is None:
                    self.server = _open_smtp()
                refused = self.server.sendmail(cfg["from"], recipients, msg.as_string())
                if refused and len(refused) >= len(recipients):
                    raise smtplib.SMTPRecipientsRefused(refused)
                return
            except (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError, OSError) as exc:
                self.close()
                if attempt == 2:
                    raise exc

    def close(self):
        if self.server is not None:
            try:
                self.server.quit()
            except Exception:
                pass
        self.server = None


def _write_outbox(filename: str, html: str) -> str:
    safe_name = sanitize_outbox_filename(filename)
    base_real = os.path.realpath(EMAIL_OUTBOX_DIR)
    path = os.path.realpath(os.path.join(base_real, safe_name))
    if not path.startswith(base_real + os.sep):
        raise ValueError("Path outbox tidak valid.")
    try:
        os.makedirs(base_real, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fp:
            fp.write(html)
    except Exception:
        pass
    return path


# ==============================================================================
# KLAIM IDEMPOTEN DI DATABASE
# ==============================================================================
def _claim(db, cert: Dict[str, Any], tipe: str, key: str, to_email: str, cc_email: str) -> Optional[int]:
    """Menyisipkan baris PENDING. None bila periode ini sudah diklaim/terkirim (UNIQUE index)."""
    from sqlalchemy.exc import IntegrityError
    from models import LogNotifikasiEmail
    row = LogNotifikasiEmail(id_sertifikasi=int(cert["id_sertifikasi"]), id_pegawai=int(cert["id_pegawai"]),
                             email_tujuan=to_email[:150], cc_tim_perencanaan=(cc_email or "-")[:150],
                             tipe_pengingat=tipe, status_kirim="PENDING", waktu_kirim=now_utc_naive(), periode_key=key)
    sp = db.begin_nested()
    try:
        db.add(row)
        db.flush()
        sp.commit()
        db.commit()
        return row.id_notifikasi
    except IntegrityError:
        sp.rollback()
        db.rollback()
        return None


def _finish(db, id_notifikasi: int, status_kirim: str, pesan_error: Optional[str]) -> None:
    from models import LogNotifikasiEmail
    row = db.query(LogNotifikasiEmail).filter(LogNotifikasiEmail.id_notifikasi == id_notifikasi).first()
    if row:
        row.status_kirim = status_kirim
        row.pesan_error = (pesan_error or None) and str(pesan_error)[:1000]
        row.waktu_kirim = now_utc_naive()
        db.commit()


def _already_claimed_keys(db, ids: List[int]) -> set:
    from models import LogNotifikasiEmail
    if not ids:
        return set()
    rows = db.query(LogNotifikasiEmail.id_sertifikasi, LogNotifikasiEmail.tipe_pengingat, LogNotifikasiEmail.periode_key) \
        .filter(LogNotifikasiEmail.id_sertifikasi.in_(ids), LogNotifikasiEmail.status_kirim.in_(("SENT", "PENDING")),
                LogNotifikasiEmail.periode_key.isnot(None)).all()
    return {(int(a), str(b), str(c)) for a, b, c in rows}


def _is_key_claimed(claimed: set, id_sertifikasi: int, tier: str, key: str, mode: str = "TDC_2X") -> bool:
    sid = int(id_sertifikasi)
    if (sid, tier, key) in claimed:
        return True
    if (mode or "TDC_2X").strip().upper() == "TDC_2X":
        exp_prefix = key.split("|", 1)[0] + "|"
        return any(s == sid and t == tier and str(k).startswith(exp_prefix) for s, t, k in claimed)
    return False


def _cleanup_stale_pending(db) -> None:
    """Klaim PENDING > 1 jam (instance mati di tengah kirim) diubah menjadi FAILED agar bisa dicoba ulang."""
    from models import LogNotifikasiEmail
    batas = now_utc_naive() - timedelta(hours=1)
    db.query(LogNotifikasiEmail).filter(LogNotifikasiEmail.status_kirim == "PENDING",
                                        LogNotifikasiEmail.waktu_kirim < batas) \
        .update({"status_kirim": "FAILED", "pesan_error": "Klaim kedaluwarsa (proses terhenti)"}, synchronize_session=False)
    db.commit()


def _query_due_sertifikasi_candidates(
    db,
    *,
    today=None,
    schedule_mode: str = "TDC_2X",
    only_ids: Optional[List[int]] = None,
) -> List[Dict[str, Any]]:
    """
    Dorong filter `tgl_expired <= cutoff` langsung ke SQL (F-13, ENT-13)
    sehingga batch email tidak pernah memuat seluruh tabel sertifikasi ke memori.
    """
    from sqlalchemy import func
    from sqlalchemy.orm import joinedload
    from models import MasterJenisSertifikasi, Pegawai, Sertifikasi
    from services.sertifikasi_service import _enrich

    today = today or today_wib()
    mode = (schedule_mode or "TDC_2X").strip().upper()
    cutoff_upper = today + timedelta(days=60)
    q = (
        db.query(Sertifikasi)
        .join(Pegawai, Sertifikasi.id_pegawai == Pegawai.id_pegawai)
        .outerjoin(
            MasterJenisSertifikasi,
            Sertifikasi.id_jenis_sertifikasi == MasterJenisSertifikasi.id_jenis_sertifikasi,
        )
        .options(joinedload(Sertifikasi.pegawai), joinedload(Sertifikasi.master_jenis))
        .filter(
            Pegawai.deleted_at.is_(None),
            Sertifikasi.deleted_at.is_(None),
            ~func.upper(Pegawai.nid).like(f"{SYNTHETIC_NID_PREFIX}%"),
            ~func.lower(Pegawai.email_korporat).like("%.invalid"),
            Sertifikasi.tgl_expired < date(9999, 1, 1),
            Sertifikasi.tgl_expired <= cutoff_upper,
        )
    )
    if mode == "TDC_2X":
        q = q.filter(Sertifikasi.tgl_expired >= today + timedelta(days=20))
    else:
        q = q.filter(Sertifikasi.tgl_expired >= today - timedelta(days=EXPIRED_MAX_DAYS))
    if only_ids:
        clean_ids = [int(i) for i in only_ids]
        if not clean_ids:
            return []
        q = q.filter(Sertifikasi.id_sertifikasi.in_(clean_ids))
    items = q.order_by(Sertifikasi.tgl_expired.asc(), Sertifikasi.id_sertifikasi.asc()).all()
    return [_enrich(item, today) for item in items]


# ==============================================================================
# PENGIRIMAN
# ==============================================================================
def _deliver(
    db,
    cert: Dict[str, Any],
    tipe: str,
    key: str,
    smtp: Optional[_SmtpSession],
    use_oauth: bool = False,
    *,
    cfg: Optional[Dict[str, Any]] = None,
    configured_cc_list: Optional[List[str]] = None,
    transport_adapter: Optional[EmailTransportAdapter] = None,
) -> Dict[str, Any]:
    """Klaim idempoten -> lepas DB -> kirim lewat jaringan (SMTP/OAuth/Sim) -> buka DB singkat untuk catat hasil."""
    from config.database import SessionLocal

    to_email = sanitize_email_header(cert.get("email_korporat") or "")
    if configured_cc_list is None:
        configured_cc_list = get_cc_tim_perencanaan_list()
    cc_allowed = [a for a in configured_cc_list if is_recipient_allowed(a) and a.lower() != to_email.lower()]
    cc_email = ", ".join(cc_allowed)
    default_cc_str = ", ".join(configured_cc_list) if configured_cc_list else CC_TIM_PERENCANAAN_TDC

    # 1. Klaim idempoten dalam sesi DB singkat (dan pastikan dilepas sebelum I/O jaringan)
    own_claim_db = db is None
    db_claim = SessionLocal() if own_claim_db else db
    try:
        log_id = _claim(db_claim, cert, tipe, key, to_email, cc_email)
    finally:
        if own_claim_db:
            db_claim.close()

    if log_id is None:
        return {"skipped": True, "reason": "Sudah dikirim untuk periode ini"}

    # 2. Bangun pesan & jalankan I/O jaringan TANPA menahan sesi DB
    msg, html = build_message(
        cert,
        tipe,
        to_email,
        cc_email or None,
        cfg=cfg,
        cc_display=cc_email or default_cc_str,
    )
    is_ms_graph = isinstance(transport_adapter, MsGraphEmailTransportAdapter)
    is_simulation = settings.pln_testing or ((smtp is None) and (not use_oauth) and (not is_ms_graph))
    outbox_path = ""
    if is_simulation:
        outbox_name = f"email_{tipe}_{cert['nid']}_{cert.get('kode_sertifikasi') or cert['id_sertifikasi']}.html"
        outbox_path = _write_outbox(outbox_name, html)

    status_kirim, err, mode = "SENT", None, "OUTBOX_SIMULATION"
    if use_oauth:
        try:
            adapter = transport_adapter if isinstance(transport_adapter, GoogleOAuthEmailTransportAdapter) else GoogleOAuthEmailTransportAdapter()
            ok_oauth, msg_oauth = adapter.send_message(msg, [to_email] + cc_allowed, cfg=cfg)
            if ok_oauth:
                mode = "LIVE_GMAIL_OAUTH_SENT"
            else:
                status_kirim, err, mode = "FAILED", msg_oauth, "GMAIL_OAUTH_ERROR"
        except Exception as exc:
            status_kirim, err, mode = "FAILED", f"{type(exc).__name__}: {exc}", "GMAIL_OAUTH_ERROR"
    elif is_ms_graph:
        ok_graph, msg_graph = transport_adapter.send_message(msg, [to_email] + cc_allowed, cfg=cfg)
        if ok_graph:
            mode = "MS_GRAPH_SIMULATED" if settings.pln_testing else "LIVE_MS_GRAPH_SENT"
        else:
            status_kirim, err, mode = "FAILED", msg_graph, "MS_GRAPH_ERROR"
    elif smtp is not None:
        try:
            smtp.send(msg, [to_email] + cc_allowed)
            mode = "LIVE_SMTP_SENT"
        except Exception as exc:
            status_kirim, err, mode = "FAILED", f"{type(exc).__name__}: {exc}", "SMTP_ERROR"

    # 3. Simpan status akhir di transaksi singkat terpisah
    own_fin_db = db is None
    db_fin = SessionLocal() if own_fin_db else db
    try:
        _finish(db_fin, log_id, status_kirim, err)
    finally:
        if own_fin_db:
            db_fin.close()

    waktu = iso_utc(now_utc_naive())
    log = {
        "id_notifikasi": log_id, "id_log": log_id, "id": log_id,
        "id_sertifikasi": int(cert["id_sertifikasi"]), "id_pegawai": int(cert["id_pegawai"]),
        "nid": cert["nid"], "nama_lengkap": cert["nama_lengkap"], "nama": cert["nama_lengkap"],
        "kode_sertifikasi": cert.get("kode_sertifikasi"), "judul_sertifikasi": cert.get("judul_sertifikasi"),
        "judul": cert.get("judul_sertifikasi"), "tgl_expired": str(cert.get("tgl_expired")),
        "sisa_hari": int(cert["sisa_hari"]), "email_tujuan": to_email, "email": to_email,
        "cc_tim_perencanaan": cc_email or default_cc_str, "cc": cc_email,
        "tipe_pengingat": tipe, "jenis_notifikasi": TIER_LABEL.get(tipe, tipe), "periode_key": key,
        "status_kirim": status_kirim, "status": status_kirim, "delivery_mode": mode,
        "preview_html_path": (outbox_path if os.path.isabs(outbox_path) else outbox_path.replace("\\", "/")) if outbox_path else None,
        "waktu_kirim": waktu, "tanggal_kirim": waktu, "pesan_error": err,
    }
    return {"skipped": False, "log": log}


def plan_reminders(
    certs: List[Dict[str, Any]],
    today=None,
    schedule_mode: str = "DEFAULT",
) -> List[Tuple[Dict[str, Any], str, str]]:
    """Daftar (sertifikat, tipe, periode_key) yang JATUH TEMPO hari ini, terurut dari paling mendesak."""
    today = today or today_wib()
    mode = (schedule_mode or "DEFAULT").strip().upper()
    plan = []
    for c in certs:
        if is_synthetic_nid(c.get("nid")) or is_placeholder_email(c.get("email_korporat")):
            continue
        if c.get("is_permanent") or c.get("sisa_hari") is None or not c.get("tgl_expired"):
            continue
        sisa = int(c["sisa_hari"])
        if mode == "TDC_2X":
            tier = classify_reminder_tier_tdc2x(sisa)
        else:
            tier = classify_reminder_tier(sisa)
        if tier is None:
            continue
        key = reminder_period_key(c["tgl_expired"], sisa, tier, today, schedule_mode=mode)
        if key is None:
            continue
        plan.append((c, tier, key))
    plan.sort(key=lambda t: (TIER_PRIORITY.get(t[1], 99), int(t[0]["sisa_hari"])))
    return plan


def scan_reminder_candidates(
    schedule_mode: str = "TDC_2X",
    only_ids: Optional[List[int]] = None,
) -> Dict[str, Any]:
    """
    Langkah 1 (Cek / Scan Daftar Jatuh Tempo TANPA Mengirim Email — R-04):
    Memindai sertifikat jatuh tempo melalui filter SQL (`tgl_expired <= cutoff`) tanpa memuat seluruh tabel.
    """
    from config.database import SessionLocal, init_database

    mode = (schedule_mode or "TDC_2X").strip().upper()
    today = today_wib()
    init_database()
    db = SessionLocal()
    try:
        certs = _query_due_sertifikasi_candidates(db, today=today, schedule_mode=mode, only_ids=only_ids)
        plan = plan_reminders(certs, today=today, schedule_mode=mode)
        claimed = _already_claimed_keys(db, [int(c["id_sertifikasi"]) for c, _, _ in plan])
    finally:
        db.close()

    candidates: List[Dict[str, Any]] = []
    ready_count = 0
    already_sent_count = 0
    blocked_count = 0
    per_tier_counts = {"H-30": 0, "H-20": 0, "H-60": 0, "H-7": 0, "EXPIRED": 0}

    for c, tier, key in plan:
        per_tier_counts[tier] = per_tier_counts.get(tier, 0) + 1
        is_sent = _is_key_claimed(claimed, int(c["id_sertifikasi"]), tier, key, mode)
        allowed = is_recipient_allowed(c.get("email_korporat") or "")
        if is_sent:
            st_rencana = "SUDAH_TERKIRIM"
            already_sent_count += 1
        elif not allowed:
            st_rencana = "DITAHAN_ALLOWLIST"
            blocked_count += 1
        else:
            st_rencana = "AKAN_DIKIRIM"
            ready_count += 1

        candidates.append({
            "id_sertifikasi": c["id_sertifikasi"],
            "id_pegawai": c["id_pegawai"],
            "nid": c["nid"],
            "nama_lengkap": c["nama_lengkap"],
            "unit_kerja": c.get("unit_kerja"),
            "kode_sertifikasi": c.get("kode_sertifikasi"),
            "resource_code": c.get("resource_code"),
            "level_skp": c.get("level_skp"),
            "judul_sertifikasi": c["judul_sertifikasi"],
            "nomor_sertifikat": c.get("nomor_sertifikat"),
            "email_korporat": c.get("email_korporat"),
            "tgl_expired": c["tgl_expired"],
            "sisa_hari": c["sisa_hari"],
            "tipe_pengingat": tier,
            "jenis_notifikasi": TIER_LABEL.get(tier, tier),
            "periode_key": key,
            "status_rencana": st_rencana,
        })

    h60_ready = sum(1 for x in candidates if x["tipe_pengingat"] == "H-60" and x["status_rencana"] == "AKAN_DIKIRIM")
    h30_ready = sum(1 for x in candidates if x["tipe_pengingat"] == "H-30" and x["status_rencana"] == "AKAN_DIKIRIM")
    summary_obj = {
        "total_kandidat": len(candidates),
        "akan_dikirim": ready_count,
        "sudah_terkirim": already_sent_count,
        "ditahan_allowlist": blocked_count,
        "h60_akan_dikirim": h60_ready,
        "h30_akan_dikirim": h30_ready,
    }
    return {
        "status": "success",
        "schedule_mode": mode,
        "scan_timestamp": now_wib().strftime("%Y-%m-%d %H:%M:%S WIB"),
        "total_certificates_scanned": len(certs),
        "total_candidates": len(candidates),
        "ready_to_send_count": ready_count,
        "already_sent_count": already_sent_count,
        "blocked_by_allowlist_count": blocked_count,
        "per_tipe": per_tier_counts,
        "summary": summary_obj,
        "message": f"Ditemukan {len(candidates)} sertifikat jatuh tempo ({ready_count} siap dikirim, {already_sent_count} sudah dikirim).",
        "candidates": candidates,
        "data": candidates,
    }


def run_daily_email_reminder_scan(
    force_resend: bool = False,
    max_batch: Optional[int] = None,
    only_ids: Optional[List[int]] = None,
    schedule_mode: Optional[str] = None,
) -> Dict[str, Any]:
    """
    [Scheduler Harian 09.00–10.00 WIB / Tombol Kirim Email]
    Memindai sertifikat jatuh tempo via filter SQL (`tgl_expired <= cutoff`), memuat `Setting` 1x per batch,
    dan MELEPAS sesi DB sebelum panggilan jaringan SMTP/OAuth (F-13, ENT-13).
    """
    from config.database import SessionLocal, init_database
    from services.sertifikasi_service import update_kpi_snapshot

    started = time.monotonic()
    if schedule_mode is None:
        mode = "DEFAULT" if only_ids is not None else "TDC_2X"
    else:
        mode = schedule_mode.strip().upper()
    max_batch = int(max_batch or MAX_PER_RUN)
    today = today_wib()

    init_database()
    db = SessionLocal()
    try:
        certs = _query_due_sertifikasi_candidates(db, today=today, schedule_mode=mode, only_ids=only_ids)
        plan = plan_reminders(certs, today=today, schedule_mode=mode)
        batch_settings: Dict[str, str] = (
            _load_db_email_settings(("smtp_", "email_routing_", "google_oauth_", "email_transport_"), db=db)
            if _should_read_db_settings()
            else {}
        )
        _cleanup_stale_pending(db)
        claimed = set() if force_resend else _already_claimed_keys(db, [int(c["id_sertifikasi"]) for c, _, _ in plan])
    finally:
        # Sesi DB pemindaian WAJIB ditutup sebelum panggilan jaringan SMTP/OAuth
        db.close()

    use_oauth = google_oauth_enabled(db_settings=batch_settings)
    c_smtp = smtp_config(db_settings=batch_settings)
    configured_cc_list = get_cc_tim_perencanaan_list(db_settings=batch_settings)
    cc_summary_str = ", ".join(configured_cc_list) if configured_cc_list else CC_TIM_PERENCANAAN_TDC
    transport = get_email_transport_adapter(
        "google_oauth" if use_oauth else None,
        db_settings=batch_settings,
    )
    use_smtp = (not use_oauth) and (transport.name == "smtp") and bool(c_smtp["host"] and c_smtp["user"] and c_smtp["password"])
    smtp = _SmtpSession(cfg=c_smtp) if use_smtp else None

    sent_logs: List[Dict[str, Any]] = []
    skipped = blocked = deferred = 0
    per_tier = {"H-60": 0, "H-30": 0, "H-20": 0, "H-7": 0, "EXPIRED": 0}
    ctx_token = _BATCH_SMTP_CFG_VAR.set(c_smtp)
    try:
        for cert, tier, key in plan:
            if force_resend:
                key = f"{key}|FORCE|{now_utc_naive().strftime('%Y%m%d%H%M%S%f')}"
            elif _is_key_claimed(claimed, int(cert["id_sertifikasi"]), tier, key, mode):
                skipped += 1
                continue
            if not is_recipient_allowed(cert.get("email_korporat") or ""):
                blocked += 1
                continue
            if len(sent_logs) >= max_batch or (time.monotonic() - started) > TIME_BUDGET_SECONDS:
                deferred += 1
                continue
            res = _deliver(
                None,
                cert,
                tier,
                key,
                smtp,
                use_oauth=use_oauth,
                cfg=c_smtp,
                configured_cc_list=configured_cc_list,
                transport_adapter=transport,
            )
            if res.get("skipped"):
                skipped += 1
                continue
            sent_logs.append(res["log"])
            per_tier[tier] = per_tier.get(tier, 0) + 1
            if smtp is not None or use_oauth:
                time.sleep(0.3)  # ramah terhadap batas laju Gmail
    finally:
        _BATCH_SMTP_CFG_VAR.reset(ctx_token)
        if smtp is not None:
            smtp.close()
    kpi = None
    try:
        kpi = update_kpi_snapshot()
    except Exception as exc:  # snapshot bersifat pelengkap
        logger.warning("Cron snapshot KPI gagal: %r", exc)
    return {
        "scan_timestamp": now_wib().strftime("%Y-%m-%d %H:%M:%S WIB"),
        "schedule_mode": mode,
        "smtp_aktif": (smtp is not None) or use_oauth,
        "transport_mode": transport.name if use_oauth or transport.name == "ms_graph" else "smtp",
        "allowlist_aktif": bool(_allowlist()),
        "total_certificates_scanned": len(certs),
        "jatuh_tempo_hari_ini": len(plan),
        "emails_triggered_count": len(sent_logs),
        "emails_failed_count": sum(1 for log in sent_logs if log["status_kirim"] == "FAILED"),
        "skipped_already_notified_count": skipped,
        "blocked_by_allowlist_count": blocked,
        "deferred_to_next_run_count": deferred,
        "per_tipe": per_tier,
        "cc_tim_perencanaan": cc_summary_str,
        "kpi_snapshot": kpi,
        "sent_details": sent_logs,
    }


def send_test_email(to_email: str, tipe: str = "H-30") -> Dict[str, Any]:
    """Uji kirim SMTP sungguhan memakai data contoh (tidak dicatat sebagai pengingat sertifikat)."""
    if tipe not in TIER_LABEL:
        tipe = "H-30"
    sisa = {"H-60": 45, "H-30": 25, "H-20": 15, "H-7": 5, "EXPIRED": -3}[tipe]
    exp = today_wib() + timedelta(days=sisa)
    try:
        terbit = exp.replace(year=exp.year - 3)
    except ValueError:
        terbit = exp.replace(year=exp.year - 3, day=28)
    cert = {"id_sertifikasi": 0, "id_pegawai": 0, "nid": "UJI-SMTP", "nama_lengkap": "Penerima Uji Sistem",
            "kode_sertifikasi": "UJI-01", "judul_sertifikasi": "Sertifikat Contoh (Email Uji Coba)",
            "nomor_sertifikat": "No. UJI/TDC/" + str(exp.year), "masa_berlaku_tahun": 3,
            "tgl_terbit": terbit.isoformat(), "tgl_expired": exp.isoformat(), "sisa_hari": sisa}
    clean_to = sanitize_email_header(to_email)
    if is_placeholder_email(clean_to):
        return {
            "terkirim": False,
            "mode": "INVALID_EMAIL",
            "ke": clean_to,
            "tipe": tipe,
            "pesan": "Alamat email placeholder (.invalid) tidak dapat dikirimi email.",
        }
    msg, _ = build_message(cert, tipe, clean_to, None)
    msg.replace_header("Subject", sanitize_email_header("[UJI COBA] " + str(msg["Subject"])))
    if google_oauth_enabled():
        ok_oauth, msg_oauth = GoogleOAuthEmailTransportAdapter().send_message(msg, [clean_to])
        return {
            "terkirim": ok_oauth,
            "mode": "LIVE_GMAIL_OAUTH_SENT" if ok_oauth else "GMAIL_OAUTH_ERROR",
            "ke": clean_to,
            "tipe": tipe,
            "pengirim": str(msg.get("From") or ""),
            "pesan": msg_oauth,
        }
    if settings.email_transport_mode == "ms_graph":
        ok_g, msg_g = MsGraphEmailTransportAdapter().send_message(msg, [clean_to])
        return {
            "terkirim": ok_g,
            "mode": "LIVE_MS_GRAPH_SENT" if ok_g else "MS_GRAPH_ERROR",
            "ke": clean_to,
            "tipe": tipe,
            "pengirim": str(msg.get("From") or ""),
            "pesan": msg_g,
        }
    if not smtp_enabled():
        return {"terkirim": False, "mode": "SMTP_BELUM_DIKONFIGURASI",
                "pesan": "SMTP_HOST / SMTP_USER / SMTP_PASSWORD belum di-set di environment."}
    sess = _SmtpSession()
    try:
        sess.send(msg, [clean_to])
        return {"terkirim": True, "mode": "LIVE_SMTP_SENT", "ke": clean_to, "tipe": tipe,
                "pengirim": smtp_config()["from"], "pesan": "Email uji terkirim. Periksa Kotak Masuk / Spam."}
    except Exception as exc:
        return {"terkirim": False, "mode": "SMTP_ERROR", "ke": clean_to, "pesan": f"{type(exc).__name__}: {exc}"}
    finally:
        sess.close()


# ==============================================================================
# LOG
# ==============================================================================
def list_email_notification_logs(limit: int = 500, id_pegawai: Optional[int] = None) -> List[Dict[str, Any]]:
    """Riwayat pengiriman dari tabel log_notifikasi_email (data asli; tanpa data contoh)."""
    from config.database import SessionLocal, init_database
    from models import LogNotifikasiEmail, Pegawai, Sertifikasi
    init_database()
    db = SessionLocal()
    try:
        q = (db.query(LogNotifikasiEmail, Pegawai, Sertifikasi)
             .join(Pegawai, LogNotifikasiEmail.id_pegawai == Pegawai.id_pegawai)
             .outerjoin(Sertifikasi, LogNotifikasiEmail.id_sertifikasi == Sertifikasi.id_sertifikasi))
        if id_pegawai is not None:
            q = q.filter(LogNotifikasiEmail.id_pegawai == int(id_pegawai))
        rows = q.order_by(LogNotifikasiEmail.waktu_kirim.desc(), LogNotifikasiEmail.id_notifikasi.desc()).limit(int(limit)).all()
        out: List[Dict[str, Any]] = []
        for log, peg, sert in rows:
            item = log.to_dict()
            item.update({
                "nid": peg.nid, "nama_lengkap": peg.nama_lengkap, "nama": peg.nama_lengkap,
                "judul_sertifikasi": sert.judul_sertifikasi if sert else None, "judul": sert.judul_sertifikasi if sert else None,
                "tgl_expired": sert.tgl_expired.isoformat() if sert and sert.tgl_expired else None,
                "id_log": item.get("id_notifikasi"), "email": item.get("email_tujuan"),
                "cc": item.get("cc_tim_perencanaan"), "cc_email": item.get("cc_tim_perencanaan"),
                "jenis_notifikasi": TIER_LABEL.get(item.get("tipe_pengingat"), item.get("tipe_pengingat")),
                "status": item.get("status_kirim"), "status_pengiriman": item.get("status_kirim"),
                "tanggal_kirim": item.get("waktu_kirim"),
            })
            out.append(item)
        return out
    finally:
        db.close()
