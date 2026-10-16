"""
Automated Test Suite — Day 3 (Dafa):
- Pemindaian & Pengiriman Notifikasi Email Otomatis (H-60, H-30, & EXPIRED)
- Fokus Email Korporat Pegawai + CC Wajib ke Tim Perencanaan TDC
- Pencegahan Duplikasi Pengiriman Email (Anti-Spam via log_notifikasi_email)
- Pembuatan File Preview HTML Email Resmi PLN NPS di storage/email_outbox/
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main: isolasi DB & SMTP dari produksi

from fastapi.testclient import TestClient
from main import app

client = TestClient(app)


def get_token(nid: str) -> str:
    res = client.post("/api/auth/login", json={"username_nid": nid, "password": "pln12345"})
    assert res.status_code == 200
    return res.json()["access_token"]


def run_day3_tests():
    print("=" * 78)
    print("PENGUJIAN OTOMATIS DAY 3 (DAFA): NOTIFIKASI EMAIL KORPORAT & CC TIM PERENCANAAN")
    print("=" * 78)

    admin_token = get_token("8810001A")
    headers_admin = {"Authorization": f"Bearer {admin_token}"}

    # 1. Trigger pemindaian & pengiriman email pengingat pertama kali
    res_scan1 = client.post("/api/notifications/email/trigger-scan", headers=headers_admin)
    assert res_scan1.status_code == 200, res_scan1.text
    result1 = res_scan1.json()["result"]

    assert result1["emails_triggered_count"] >= 1
    assert result1["cc_tim_perencanaan"] == "perencanaan.tdc@plnnusantarapower.co.id"

    for item in result1["sent_details"]:
        print(
            f"[PASS] 1. Email Terkirim [{item['tipe_pengingat']:7s}] -> To: {item['email_tujuan']} | "
            f"CC: {item['cc_tim_perencanaan']} | Preview: {item['preview_html_path']}"
        )
        assert os.path.exists(item["preview_html_path"]), "File preview HTML email harus terbentuk!"

    # 2. Trigger pemindaian kedua kali tanpa force_resend -> Harus di-skip otomatis (Anti-Spam)
    res_scan2 = client.post("/api/notifications/email/trigger-scan", headers=headers_admin)
    assert res_scan2.status_code == 200
    result2 = res_scan2.json()["result"]
    assert result2["emails_triggered_count"] == 0
    assert result2["skipped_already_notified_count"] >= 1
    print(
        f"[PASS] 2. Anti-Duplikat Email Log  -> {result2['skipped_already_notified_count']} email yang sudah terkirim "
        f"otomatis di-skip (tidak spam berulang)!"
    )

    # 3. Cek endpoint GET /api/notifications/email/logs
    res_logs = client.get("/api/notifications/email/logs", headers=headers_admin)
    assert res_logs.status_code == 200
    logs_data = res_logs.json()
    assert logs_data["total_logs"] >= 1
    print(f"[PASS] 3. Riwayat Tabel Log Email  -> {logs_data['total_logs']} record tercatat di log_notifikasi_email")

    print("=" * 78)
    print("SEMUA PENGUJIAN DAY 3 (DAFA) LULUS 100% TANPA ERROR!")
    print("=" * 78)


if __name__ == "__main__":
    run_day3_tests()
