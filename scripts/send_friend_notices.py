"""
Skrip Pengiriman Notifikasi Email Nyata ke Email Tim Magang:
1. fawaazdhawi@gmail.com (Notice Expired 5 Hari Lagi / Tier H-7)
2. nanomushinkakaopage@gmail.com (Notice Expired 14 Hari Lagi / Tier H-30)
3. ahmaddafa1017@gmail.com (Notice Expired 5 Hari Lagi / Tier H-7)
"""

import os
import sys
from datetime import date, timedelta
from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
load_dotenv()

from services.email_service import send_single_reminder_email

def main():
    print("=" * 75)
    print("EKSEKUSI PENGIRIMAN EMAIL NOTIFIKASI NYATA (LIVE SMTP GMAIL)")
    print("PT PLN NUSANTARA POWER SERVICES — DIVISI TRAINING & DEVELOPMENT CENTER")
    print("=" * 75)

    today = date.today()

    targets = [
        {
            "id_sertifikasi": 5,
            "id_pegawai": 6,
            "nid": "9924002B",
            "nama_lengkap": "Muhammad Fawwaz Dhawi",
            "email_korporat": "fawaazdhawi@gmail.com",
            "id_jenis_sertifikasi": 1,
            "kode_sertifikasi": "SKT-KIT-02",
            "masa_berlaku_tahun": 3,
            "nomor_sertifikat": "No. 883/DJK-LISTRIK/2023",
            "judul_sertifikasi": "Sertifikasi Frontend UI/UX & Web Developer Sistem Pembangkit",
            "tahun_sertifikasi": 2023,
            "tgl_terbit": (today - timedelta(days=3*365-5)).strftime("%Y-%m-%d"),
            "tgl_expired": (today + timedelta(days=5)).strftime("%Y-%m-%d"),
            "sisa_hari": 5,
            "status_masa_berlaku": "WARNING",
            "tipe_pengingat": "H-7"
        },
        {
            "id_sertifikasi": 6,
            "id_pegawai": 7,
            "nid": "9924003C",
            "nama_lengkap": "Theo Kawalisa Pinem",
            "email_korporat": "nanomushinkakaopage@gmail.com",
            "id_jenis_sertifikasi": 1,
            "kode_sertifikasi": "SKT-KIT-03",
            "masa_berlaku_tahun": 3,
            "nomor_sertifikat": "No. 914/DJK-LISTRIK/2023",
            "judul_sertifikasi": "Sertifikasi Database Administrator & MySQL Enterprise Ketenagalistrikan",
            "tahun_sertifikasi": 2023,
            "tgl_terbit": (today - timedelta(days=3*365-14)).strftime("%Y-%m-%d"),
            "tgl_expired": (today + timedelta(days=14)).strftime("%Y-%m-%d"),
            "sisa_hari": 14,
            "status_masa_berlaku": "WARNING",
            "tipe_pengingat": "H-30"
        },
        {
            "id_sertifikasi": 4,
            "id_pegawai": 5,
            "nid": "9924001A",
            "nama_lengkap": "Ahmad Dafa Salam",
            "email_korporat": "ahmaddafa1017@gmail.com",
            "id_jenis_sertifikasi": 1,
            "kode_sertifikasi": "SKT-KIT-01",
            "masa_berlaku_tahun": 3,
            "nomor_sertifikat": "No. 772/DJK-LISTRIK/2023",
            "judul_sertifikasi": "Sertifikasi Pemeliharaan Sistem & K3 Kelistrikan",
            "tahun_sertifikasi": 2023,
            "tgl_terbit": (today - timedelta(days=3*365-5)).strftime("%Y-%m-%d"),
            "tgl_expired": (today + timedelta(days=5)).strftime("%Y-%m-%d"),
            "sisa_hari": 5,
            "status_masa_berlaku": "WARNING",
            "tipe_pengingat": "H-7"
        }
    ]

    for item in targets:
        print(f"\n[MENGIRIMKAN NOTIFIKASI]")
        print(f"-> Penerima : {item['nama_lengkap']} <{item['email_korporat']}>")
        print(f"-> Tipe     : {item['tipe_pengingat']} (Sisa {item['sisa_hari']} Hari)")
        print(f"-> Judul    : [{item['kode_sertifikasi']}] {item['judul_sertifikasi']}")
        print(f"-> Expired  : {item['tgl_expired']}")

        res = send_single_reminder_email(item, item["tipe_pengingat"], force_resend=True)
        log = res.get("log", {})
        status = log.get("status_kirim")
        delivery = log.get("delivery_mode")
        err = log.get("pesan_error")

        if status == "SENT" and delivery == "LIVE_SMTP_SENT":
            print(f"[BERHASIL 100%] Email TERKIRIM secara NYATA melalui smtp.gmail.com!")
            print(f"                Mode: {delivery}")
        else:
            print(f"[STATUS] status_kirim: {status} | delivery_mode: {delivery}")
            if err:
                print(f"[ERROR]: {err}")

    print("\n" + "=" * 75)
    print("SELESAI! Seluruh notifikasi telah diproses.")
    print("=" * 75)

if __name__ == "__main__":
    main()
