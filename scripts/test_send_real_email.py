"""
Skrip Diagnostik & Pengujian Pengiriman Email Nyata ke Inbox Gmail
PIC: Ahmad Dafa Salam (Dafa) — Lead / Backend Engineer
"""

import os
import sys
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from dotenv import load_dotenv

# Pastikan working directory dan dotenv terbaca
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
load_dotenv()

from services.sertifikasi_service import list_all_sertifikasi
from services.email_service import (
    render_official_email_html,
    SMTP_HOST,
    SMTP_PORT,
    SMTP_USER,
    SMTP_PASSWORD,
    SMTP_FROM_EMAIL,
    CC_TIM_PERENCANAAN_TDC
)

def check_and_send(target_email: str = "Ahmaddafa1017@gmail.com"):
    print("=" * 72)
    print("DIAGNOSTIK PENGIRIMAN EMAIL NOTIFIKASI SERTIFIKASI PLN NPS TDC")
    print("=" * 72)
    print(f"Target Penerima : {target_email}")
    print(f"SMTP Host       : {SMTP_HOST or '(KOSONG - Mode Simulasi Outbox)'}")
    print(f"SMTP Port       : {SMTP_PORT}")
    print(f"SMTP User       : {SMTP_USER or '(KOSONG)'}")
    print(f"SMTP Password   : {'*' * len(SMTP_PASSWORD) if SMTP_PASSWORD else '(KOSONG)'}")
    print(f"From Email      : {SMTP_FROM_EMAIL}")
    print(f"CC Perencanaan  : {CC_TIM_PERENCANAAN_TDC}")
    print("-" * 72)

    certs = list_all_sertifikasi()
    dafa_cert = next((c for c in certs if c.get("email_korporat") == target_email or "Dafa" in c.get("nama_lengkap", "")), None)
    if not dafa_cert:
        dafa_cert = {
            "id_sertifikasi": 4,
            "id_pegawai": 5,
            "nid": "9924001A",
            "nama_lengkap": "Ahmad Dafa Salam",
            "email_korporat": target_email,
            "kode_sertifikasi": "SKT-KIT-01",
            "judul_sertifikasi": "Sertifikasi Pemeliharaan Sistem & K3 Kelistrikan",
            "nomor_sertifikat": "No. 772/DJK-LISTRIK/2023",
            "masa_berlaku_tahun": 3,
            "tgl_terbit": "2023-10-19",
            "tgl_expired": "2026-10-18",
            "sisa_hari": 5
        }

    html_content = render_official_email_html(dafa_cert, "H-7")
    outbox_file = os.path.join("storage", "email_outbox", "email_H-7_9924001A_SKT-KIT-01.html")
    os.makedirs(os.path.dirname(outbox_file), exist_ok=True)
    with open(outbox_file, "w", encoding="utf-8") as f:
        f.write(html_content)

    print(f"[STATUS 1] Salinan berkas email HTML lokal tersimpan di:")
    print(f"           {os.path.abspath(outbox_file)}")
    print(f"           (Berkas ini dapat dibuka langsung di Google Chrome / Edge)")

    if not (SMTP_HOST and SMTP_USER and SMTP_PASSWORD):
        print("\n[PENJELASAN TEKNIS MENGAPA EMAIL BELUM MASUK KE GMAIL ASLI]:")
        print("1. Variabel lingkungan SMTP_HOST, SMTP_USER, dan SMTP_PASSWORD saat ini belum")
        print("   dikonfigurasi pada file .env (masih kosong).")
        print("2. Tanpa kredensial SMTP nyata, Python berjalan dalam mode aman (Outbox Simulation),")
        print("   sehingga surat elektronik hanya di-generate secara lokal dan tidak ditembakkan")
        print("   menembus gateway server Google (smtp.gmail.com).")
        print("\n[CARA MENGAKTIFKAN PENGIRIMAN LIVE KE INBOX GMAIL ANDA]:")
        print("1. Salin berkas .env.example menjadi .env:")
        print("   cp .env.example .env")
        print("2. Buka akun Google Anda -> Keamanan -> Aktifkan 2FA -> Buat 'Sandi Aplikasi' (App Password).")
        print("3. Isi di .env:")
        print("   SMTP_HOST=smtp.gmail.com")
        print("   SMTP_PORT=587")
        print("   SMTP_USER=email.pengirim@gmail.com")
        print("   SMTP_PASSWORD=16_karakter_sandi_aplikasi")
        print("   SMTP_FROM_EMAIL=email.pengirim@gmail.com")
        print("4. Jalankan kembali skrip ini: python scripts/test_send_real_email.py")
        print("=" * 72)
        return False

    print("\n[MENGHUBUNGI SERVER SMTP LIVE]...")
    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = f"[H-7 URGENT] Pengingat Masa Berlaku Sertifikasi SKT-KIT-01 - Ahmad Dafa Salam"
        msg["From"] = SMTP_FROM_EMAIL
        msg["To"] = target_email
        msg["Cc"] = CC_TIM_PERENCANAAN_TDC
        msg.attach(MIMEText(html_content, "html", "utf-8"))

        with smtplib.SMTP(SMTP_HOST, int(SMTP_PORT), timeout=15) as server:
            server.set_debuglevel(1)
            server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.sendmail(SMTP_FROM_EMAIL, [target_email, CC_TIM_PERENCANAAN_TDC], msg.as_string())

        print(f"\n[SUKSES 100%] Email nyata berhasil dikirimkan ke {target_email}!")
        print("Silakan refresh kotak masuk (inbox) atau periksa tab Promosi/Spam di Gmail Anda.")
        print("=" * 72)
        return True
    except Exception as e:
        print(f"\n[GAGAL PENGIRIMAN SMTP]: {e}")
        print("=" * 72)
        return False

if __name__ == "__main__":
    check_and_send()
