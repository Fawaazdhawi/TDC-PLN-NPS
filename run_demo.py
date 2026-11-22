"""
Demo Server Launcher (Khusus Development Lokal):
Sistem Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)
"""

import os
import sys
import uvicorn

from config.settings import is_strict_env, settings


def main():
    if is_strict_env():
        print(
            f"DITOLAK: run_demo.py hanya untuk development lokal, bukan APP_ENV={settings.app_env}.",
            file=sys.stderr,
        )
        sys.exit(1)

    host = os.getenv("HOST", "127.0.0.1")
    port = int(os.getenv("PORT", "8000"))
    reload_enabled = os.getenv("UVICORN_RELOAD", "0") == "1"

    print("\n" + "=" * 80)
    print("PT PLN NUSANTARA POWER SERVICES — DIVISI TRAINING & DEVELOPMENT CENTER")
    print("SISTEM MONITORING PELATIHAN & SERTIFIKASI KOMPETENSI PEGAWAI (DEV LAUNCHER)")
    print("=" * 80)
    print(f"\nURL APLIKASI WEB : http://{host}:{port}")
    print(f"DOKUMENTASI API  : http://{host}:{port}/docs")
    print("TEKAN CTRL+C UNTUK MENGHENTIKAN SERVER DEMO.\n")

    uvicorn.run("main:app", host=host, port=port, reload=reload_enabled)


if __name__ == "__main__":
    main()
