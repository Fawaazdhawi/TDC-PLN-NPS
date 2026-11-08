"""
Service Pengingat Email Masa Berlaku Sertifikat (FASE 3 — ditulis ulang)
PIC: Ahmad Dafa Salam (Dafa)

JADWAL PENGINGAT (desain: bulanan → mingguan → harian), dijalankan Vercel Cron setiap pagi 09.00–10.00 WIB (02:00 UTC):
- H-60  (sisa 31–60 hari) : 1x per bulan  → praktis sekali saat masuk jendela 60 hari
- H-30  (sisa 8–30 hari)  : 1x per minggu → sisa 30, 23, 16, 9 hari (atau hari pertama masuk tiap minggu)
- H-7   (sisa 0–7 hari)   : 1x per hari   → setiap hari sampai tanggal expired
- EXPIRED (sudah lewat)   : 1x per 30 hari, hanya s/d EMAIL_EXPIRED_MAX_DAYS (default 90) hari setelah expired,
                            agar data historis hasil import tidak memicu email massal ke pegawai.

IDEMPOTEN LINTAS INSTANCE: sebelum mengirim, satu baris PENDING "diklaim" di log_notifikasi_email dengan
kunci unik (id_sertifikasi, tipe, periode_key). Instance/cron kedua yang mencoba periode yang sama
otomatis tertolak oleh UNIQUE index, sehingga tidak ada pengingat ganda. Kiriman GAGAL tidak memblokir
percobaan ulang pada cron berikutnya.

PENGAMAN MASA UJI: bila EMAIL_RECIPIENT_ALLOWLIST di-set (daftar email / @domain dipisah koma),
email HANYA dikirim ke alamat yang ada di daftar itu (termasuk CC). Sertifikat lain tetap dicatat sebagai
"diblokir allowlist" tanpa email keluar.
"""

import os
import re
import smtplib
import time
from datetime import timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formatdate, make_msgid
from html import escape
from typing import Any, Dict, List, Optional, Tuple

from dotenv import load_dotenv

from config.timeutil import iso_utc, now_utc_naive, now_wib, today_wib

load_dotenv()


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def smtp_config() -> Dict[str, Any]:
    """Dibaca saat dipakai (bukan saat import) agar perubahan env/test langsung berlaku."""
    return {
        "host": _env("SMTP_HOST"),
        "port": int(_env("SMTP_PORT", "587") or 587),
        "user": _env("SMTP_USER"),
        "password": os.getenv("SMTP_PASSWORD", ""),
        "from": _env("SMTP_FROM_EMAIL") or _env("SMTP_USER") or "noreply.tdc@plnnusantarapower.co.id",
        "from_name": _env("SMTP_FROM_NAME", "Sistem Monitoring Sertifikasi TDC PLN NPS"),
    }


def smtp_enabled() -> bool:
    c = smtp_config()
    return bool(c["host"] and c["user"] and c["password"])


CC_TIM_PERENCANAAN_TDC = _env("CC_TIM_PERENCANAAN_TDC", "perencanaan.tdc@plnnusantarapower.co.id")
EXPIRED_MAX_DAYS = int(_env("EMAIL_EXPIRED_MAX_DAYS", "90") or 90)
MAX_PER_RUN = int(_env("EMAIL_MAX_PER_RUN", "40") or 40)
TIME_BUDGET_SECONDS = float(_env("EMAIL_TIME_BUDGET_SECONDS", "45") or 45)
APP_BASE_URL = _env("APP_BASE_URL", "https://pln-nps-monitoring-tdc.vercel.app")


def app_base_url() -> str:
    """Mengembalikan URL resmi sistem monitoring (fallback prioritas ke domain Vercel)."""
    raw = (os.getenv("APP_BASE_URL") or APP_BASE_URL or "").strip()
    if not raw or "localhost" in raw:
        return "https://pln-nps-monitoring-tdc.vercel.app"
    if not raw.startswith("http://") and not raw.startswith("https://"):
        raw = f"https://{raw}"
    return raw.rstrip("/")


EMAIL_OUTBOX_DIR = os.path.join("storage", "email_outbox")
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
    "H-60": "Pemberitahuan Awal (H-60, bulanan)",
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


def is_recipient_allowed(email: str) -> bool:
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


def render_official_email_html(cert: Dict[str, Any], tipe_pengingat: str) -> str:
    """Email HTML resmi (tabel inline-style agar tampil konsisten di Gmail/Outlook)."""
    warna, headline, _ = _headline(cert, tipe_pengingat)
    e = {k: escape(str(cert.get(k) if cert.get(k) is not None else "-")) for k in
         ("nama_lengkap", "nid", "kode_sertifikasi", "judul_sertifikasi", "nomor_sertifikat", "masa_berlaku_tahun")}
    terbit = escape(_fmt_tanggal(cert.get("tgl_terbit", "")))
    expired = escape(_fmt_tanggal(cert.get("tgl_expired", "")))
    cc = escape(CC_TIM_PERENCANAAN_TDC)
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


def render_plain_text(cert: Dict[str, Any], tipe: str) -> str:
    _, headline, _ = _headline(cert, tipe)
    link = app_base_url()
    return (f"{headline}\n\nYth. {cert.get('nama_lengkap')} (NID {cert.get('nid')}),\n\n"
            f"Sertifikat : [{cert.get('kode_sertifikasi')}] {cert.get('judul_sertifikasi')}\n"
            f"Nomor      : {cert.get('nomor_sertifikat')}\n"
            f"Berlaku s/d: {_fmt_tanggal(cert.get('tgl_expired', ''))}\n\n"
            f"Mohon koordinasikan perpanjangan dengan Tim Perencanaan TDC ({CC_TIM_PERENCANAAN_TDC}).\n"
            f"Buka Sistem Monitoring: {link}\n")


def build_message(cert: Dict[str, Any], tipe: str, to_email: str, cc_email: Optional[str]) -> Tuple[MIMEMultipart, str]:
    cfg = smtp_config()
    _, _, label = _headline(cert, tipe)
    subject = f"{label} {cert.get('judul_sertifikasi')} — {cert.get('nama_lengkap')} ({cert.get('nid')})"
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = f"{cfg['from_name']} <{cfg['from']}>"
    msg["To"] = to_email
    if cc_email:
        msg["Cc"] = cc_email
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=(cfg["from"].split("@")[-1] or "pln-tdc.local"))
    if cc_email:
        msg["Reply-To"] = cc_email
    msg["Auto-Submitted"] = "auto-generated"
    msg["X-Auto-Response-Suppress"] = "All"
    msg.attach(MIMEText(render_plain_text(cert, tipe), "plain", "utf-8"))
    html = render_official_email_html(cert, tipe)
    msg.attach(MIMEText(html, "html", "utf-8"))
    return msg, html


# ==============================================================================
# SMTP
# ==============================================================================
def _open_smtp():
    cfg = smtp_config()
    if cfg["port"] == 465:
        server = smtplib.SMTP_SSL(cfg["host"], cfg["port"], timeout=20)
    else:
        server = smtplib.SMTP(cfg["host"], cfg["port"], timeout=20)
        server.ehlo()
        server.starttls()
        server.ehlo()
    server.login(cfg["user"], cfg["password"])
    return server


class _SmtpSession:
    """Satu koneksi SMTP untuk satu putaran cron, tersambung ulang otomatis sekali bila terputus."""

    def __init__(self):
        self.server = None

    def send(self, msg, recipients: List[str]) -> None:
        cfg = smtp_config()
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
    path = os.path.join(EMAIL_OUTBOX_DIR, filename)
    try:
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


# ==============================================================================
# PENGIRIMAN
# ==============================================================================
def _deliver(db, cert: Dict[str, Any], tipe: str, key: str, smtp: Optional[_SmtpSession]) -> Dict[str, Any]:
    to_email = (cert.get("email_korporat") or "").strip()
    cc_email = CC_TIM_PERENCANAAN_TDC if (CC_TIM_PERENCANAAN_TDC and is_recipient_allowed(CC_TIM_PERENCANAAN_TDC)) else ""
    if cc_email.lower() == to_email.lower():
        cc_email = ""
    log_id = _claim(db, cert, tipe, key, to_email, cc_email)
    if log_id is None:
        return {"skipped": True, "reason": "Sudah dikirim untuk periode ini"}
    msg, html = build_message(cert, tipe, to_email, cc_email or None)
    outbox_name = f"email_{tipe}_{cert['nid']}_{cert.get('kode_sertifikasi') or cert['id_sertifikasi']}.html"
    outbox_path = _write_outbox(outbox_name, html)
    status_kirim, err, mode = "SENT", None, "OUTBOX_SIMULATION"
    if smtp is not None:
        try:
            smtp.send(msg, [to_email] + ([cc_email] if cc_email else []))
            mode = "LIVE_SMTP_SENT"
        except Exception as exc:
            status_kirim, err, mode = "FAILED", f"{type(exc).__name__}: {exc}", "SMTP_ERROR"
    _finish(db, log_id, status_kirim, err)
    waktu = iso_utc(now_utc_naive())
    log = {
        "id_notifikasi": log_id, "id_log": log_id, "id": log_id,
        "id_sertifikasi": int(cert["id_sertifikasi"]), "id_pegawai": int(cert["id_pegawai"]),
        "nid": cert["nid"], "nama_lengkap": cert["nama_lengkap"], "nama": cert["nama_lengkap"],
        "kode_sertifikasi": cert.get("kode_sertifikasi"), "judul_sertifikasi": cert.get("judul_sertifikasi"),
        "judul": cert.get("judul_sertifikasi"), "tgl_expired": str(cert.get("tgl_expired")),
        "sisa_hari": int(cert["sisa_hari"]), "email_tujuan": to_email, "email": to_email,
        "cc_tim_perencanaan": cc_email or CC_TIM_PERENCANAAN_TDC, "cc": cc_email,
        "tipe_pengingat": tipe, "jenis_notifikasi": TIER_LABEL.get(tipe, tipe), "periode_key": key,
        "status_kirim": status_kirim, "status": status_kirim, "delivery_mode": mode,
        "preview_html_path": outbox_path if os.path.isabs(outbox_path) else outbox_path.replace("\\", "/"),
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
    Memindai seluruh sertifikat aktif dan mengembalikan daftar kandidat penerima (H-60 & H-30 pada mode TDC_2X,
    atau semua tier pada mode DEFAULT) beserta status apakah email untuk periode tersebut sudah dikirim atau siap dikirim.
    """
    from config.database import SessionLocal, init_database
    from services.sertifikasi_service import list_all_sertifikasi

    mode = (schedule_mode or "TDC_2X").strip().upper()
    certs = list_all_sertifikasi()
    if only_ids:
        wanted = {int(i) for i in only_ids}
        certs = [c for c in certs if int(c["id_sertifikasi"]) in wanted]
    plan = plan_reminders(certs, schedule_mode=mode)
    init_database()
    db = SessionLocal()
    try:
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
    Memindai sertifikat dan mengirim pengingat yang jatuh tempo sesuai `schedule_mode`:
    - `TDC_2X` (Default operasional & Cron): 2x kirim sebelum expired (1x pada H-60 [sisa 31-60 hari], dan 1x pada H-30 [sisa 20-30 hari]).
    - `DEFAULT`: H-60 bulanan / H-30 mingguan / H-7 harian / EXPIRED bulanan
    force_resend=True (khusus Admin) mengabaikan kunci periode — dipakai untuk uji kirim ulang.
    """
    from config.database import SessionLocal, init_database
    from services.sertifikasi_service import list_all_sertifikasi, update_kpi_snapshot

    started = time.monotonic()
    if schedule_mode is None:
        mode = "DEFAULT" if only_ids is not None else "TDC_2X"
    else:
        mode = schedule_mode.strip().upper()
    max_batch = int(max_batch or MAX_PER_RUN)
    certs = list_all_sertifikasi()
    if only_ids:
        wanted = {int(i) for i in only_ids}
        certs = [c for c in certs if int(c["id_sertifikasi"]) in wanted]
    plan = plan_reminders(certs, schedule_mode=mode)
    init_database()
    db = SessionLocal()
    smtp = _SmtpSession() if smtp_enabled() else None
    sent_logs: List[Dict[str, Any]] = []
    skipped = blocked = deferred = 0
    per_tier = {"H-60": 0, "H-30": 0, "H-20": 0, "H-7": 0, "EXPIRED": 0}
    try:
        _cleanup_stale_pending(db)
        claimed = set() if force_resend else _already_claimed_keys(db, [int(c["id_sertifikasi"]) for c, _, _ in plan])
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
            res = _deliver(db, cert, tier, key, smtp)
            if res.get("skipped"):
                skipped += 1
                continue
            sent_logs.append(res["log"])
            per_tier[tier] = per_tier.get(tier, 0) + 1
            if smtp is not None:
                time.sleep(0.3)  # ramah terhadap batas laju Gmail
    finally:
        if smtp is not None:
            smtp.close()
        db.close()
    kpi = None
    try:
        kpi = update_kpi_snapshot()
    except Exception as exc:  # snapshot bersifat pelengkap
        print(f"[CRON] Snapshot KPI gagal: {exc!r}")
    return {
        "scan_timestamp": now_wib().strftime("%Y-%m-%d %H:%M:%S WIB"),
        "schedule_mode": mode,
        "smtp_aktif": smtp is not None,
        "allowlist_aktif": bool(_allowlist()),
        "total_certificates_scanned": len(certs),
        "jatuh_tempo_hari_ini": len(plan),
        "emails_triggered_count": len(sent_logs),
        "emails_failed_count": sum(1 for log in sent_logs if log["status_kirim"] == "FAILED"),
        "skipped_already_notified_count": skipped,
        "blocked_by_allowlist_count": blocked,
        "deferred_to_next_run_count": deferred,
        "per_tipe": per_tier,
        "cc_tim_perencanaan": CC_TIM_PERENCANAAN_TDC,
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
    msg, _ = build_message(cert, tipe, to_email, None)
    msg.replace_header("Subject", "[UJI COBA] " + msg["Subject"])
    if not smtp_enabled():
        return {"terkirim": False, "mode": "SMTP_BELUM_DIKONFIGURASI",
                "pesan": "SMTP_HOST / SMTP_USER / SMTP_PASSWORD belum di-set di environment."}
    sess = _SmtpSession()
    try:
        sess.send(msg, [to_email])
        return {"terkirim": True, "mode": "LIVE_SMTP_SENT", "ke": to_email, "tipe": tipe,
                "pengirim": smtp_config()["from"], "pesan": "Email uji terkirim. Periksa Kotak Masuk / Spam."}
    except Exception as exc:
        return {"terkirim": False, "mode": "SMTP_ERROR", "ke": to_email, "pesan": f"{type(exc).__name__}: {exc}"}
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
