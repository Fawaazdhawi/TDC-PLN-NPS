"""
Demo Server Launcher: Sistem Monitoring Pelatihan & Sertifikasi Pegawai
PT PLN Nusantara Power Services — Divisi Training & Development Center (TDC)

Digunakan untuk presentasi live demo evaluasi bersama Mas Risanto di localhost.

Author: Tim ITS (Theo, Dafa, Fawwaz)
"""

import sys
import uvicorn


def main():
    print("\n" + "=" * 80)
    print("⚡ PT PLN NUSANTARA POWER SERVICES — DIVISI TRAINING & DEVELOPMENT CENTER")
    print("   SISTEM MONITORING PELATIHAN & SERTIFIKASI KOMPETENSI PEGAWAI (MVC)")
    print("=" * 80)
    print("\n🌐 URL APLIKASI WEB : http://localhost:8000")
    print("📖 DOKUMENTASI API : http://localhost:8000/docs\n")
    print("-" * 80)
    print("🔑 KREDENSIAL DEMO 4 ROLE AKTOR (SEMUA PASSWORD: pln12345):")
    print("-" * 80)
    print("1. [ADMIN TDC]    NID: 8810001A  (Risanto Wibowo)     -> Full Akses + Kelola Kode Jabatan")
    print("2. [STAFF TDC]    NID: 9210002B  (Sekar Ayu Ningrum)  -> Operasional CRUD, Perpanjang, & Bulk Import")
    print("3. [MANAJEMEN]    NID: 8510003C  (Hendra Kusuma)      -> Bar/Donut Chart & Toggle 'Lihat Detail'")
    print("4. [VIEWER]       NID: 9510004D  (Budi Santoso)       -> Profil Pribadi & Unduh Sertifikat Sendiri")
    print("-" * 80)
    print("💡 TEKAN CTRL+C UNTUK MENGHENTIKAN SERVER DEMO.\n")

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)


if __name__ == "__main__":
    main()
