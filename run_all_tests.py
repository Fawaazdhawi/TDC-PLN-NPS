"""
Master Test Runner: Menjalankan Seluruh Test Suite Tim (Day 1 s.d. Day 4)
Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)

Author: Theo Kawalisa Pinem (Database Engineer) & Tim ITS
"""

import sys
import subprocess


def run_command(title, cmd):
    print("\n" + "=" * 80)
    print(f"🚀 MENJALANKAN: {title}")
    print("=" * 80)
    res = subprocess.run(cmd, shell=True)
    if res.returncode != 0:
        print(f"\n❌ GAGAL PADA TAHAP: {title}")
        sys.exit(res.returncode)
    print(f"✅ {title} — LULUS 100%")


def main():
    print("*" * 80)
    print("   PT PLN NUSANTARA POWER SERVICES — DIVISI TRAINING & DEVELOPMENT CENTER")
    print("   VERIFIKASI INTEGRASI TEST SUITE LENGKAP SPRINT 4 HARI (DAY 1 - DAY 4)")
    print("*" * 80)

    # 1. Day 1: Auth & RBAC
    run_command("DAY 1: AuthController, Loop-Back Validation, & RBAC 4 Aktor (Dafa)", "./venv/bin/python tests/test_day1_auth_rbac.py")

    # 2. Day 2: Sertifikasi Dinamis, ACID History, & Dashboard
    run_command("DAY 2: Sertifikasi 3/5 Thn, History ACID, & Dashboard Ringkasan (Dafa)", "./venv/bin/python tests/test_day2_sertifikasi_history.py")

    # 3. Day 3: Notifikasi Email Korporat
    run_command("DAY 3: Notifikasi Email Korporat & CC Tim Perencanaan TDC (Dafa)", "./venv/bin/python tests/test_day3_email_notification.py")

    # 4. Modul Theo: Database & Logika Bisnis
    run_command("MODUL THEO: Kalkulasi 3/5 Thn, Deduplikasi 4 Param, & Template Excel (Theo)", "./venv/bin/python -m unittest tests/test_theo_business_logic.py")

    # 5. Day 4: End-to-End QA Integration
    run_command("DAY 4: End-to-End QA Testing 4 Role Aktor & Alur MVC Terpadu (All)", "./venv/bin/python tests/test_day4_e2e_integration.py")

    print("\n" + "*" * 80)
    print("🎉 SEMUA TEST SUITE DARI DAY 1 HINGGA DAY 4 TELAH LULUS 100%!")
    print("   Sistem Informasi Monitoring TDC PLN NPS siap dipresentasikan di hadapan Mas Risanto.")
    print("*" * 80 + "\n")


if __name__ == "__main__":
    main()
