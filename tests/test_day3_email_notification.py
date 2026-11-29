# ============================================================================
# KATEGORI        : TESTING - NOTIFIKASI EMAIL KORPORAT (DAY 3)
# FUNGSI          : Memverifikasi pemindaian notifikasi H-60/H-30/EXPIRED, CC tim
#                   perencanaan TDC, anti-duplikasi pengiriman, dan log outbox.
# CARI            : [CARI: test notifikasi email, CC perencanaan TDC, anti duplikat email, outbox HTML, Day 3]
# TITIK UBAH UTAMA: get_token, TestDay3EmailNotification, run_day3_tests
# ============================================================================

"""
Automated Test Suite — Day 3 (Dafa):
- Pemindaian & Pengiriman Notifikasi Email Otomatis (H-60, H-30, & EXPIRED)
- Fokus Email Korporat Pegawai + CC Wajib ke Tim Perencanaan TDC
- Pencegahan Duplikasi Pengiriman Email (Anti-Spam via log_notifikasi_email)
- Pembuatan File Preview HTML Email Resmi PLN NPS di direktori outbox terisolasi
Discoverable oleh `pytest` dan kompatibel dengan eksekusi langsung (`python tests/test_day3_email_notification.py`).
"""

import os
import sys
import unittest
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main: isolasi DB & SMTP dari produksi

from fastapi.testclient import TestClient  # noqa: E402
from config.timeutil import today_wib  # noqa: E402
from main import app  # noqa: E402

client = TestClient(app)


def get_token(nid: str) -> str:
    res = client.post("/api/auth/login", json={"username_nid": nid, "password": "pln12345"})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


# Suite pengujian pemicu pemindaian pengingat email korporat dan log outbox terisolasi
class TestDay3EmailNotification(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.headers_admin = {"Authorization": f"Bearer {get_token('8810001A')}"}

    def test_01_trigger_scan_notifikasi_dan_anti_duplikat(self):
        # Pastikan selalu ada minimal 1 sertifikat H-30 baru yang belum pernah dikirim (aman untuk pytest multi-file)
        tgl_terbit_h20 = (today_wib() + timedelta(days=20) - timedelta(days=365 * 3)).isoformat()
        client.post(
            "/api/sertifikasi",
            headers=self.headers_admin,
            json={
                "id_pegawai": 4,
                "id_jenis_sertifikasi": 1,  # 3 tahun
                "nomor_sertifikat": "DAY3-MAIL-H20-001",
                "judul_sertifikasi": "Uji Reminder Email Day 3",
                "tahun_sertifikasi": int(tgl_terbit_h20[:4]),
                "tgl_terbit": tgl_terbit_h20,
            },
        )

        # 1. Trigger pemindaian & pengiriman email pengingat pertama kali
        res_scan1 = client.post("/api/notifications/email/trigger-scan", headers=self.headers_admin)
        self.assertEqual(res_scan1.status_code, 200, res_scan1.text)
        result1 = res_scan1.json()["result"]

        self.assertGreaterEqual(result1["emails_triggered_count"], 1)
        self.assertEqual(result1["cc_tim_perencanaan"], "perencanaan.tdc@plnnusantarapower.co.id")

        for item in result1["sent_details"]:
            self.assertTrue(
                os.path.exists(item["preview_html_path"]),
                f"File preview HTML email harus terbentuk: {item['preview_html_path']}",
            )
            # Pastikan file outbox berada di direktori sementara hermetic, bukan workspace
            self.assertTrue(
                os.path.realpath(item["preview_html_path"]).startswith(
                    os.path.realpath(os.environ["EMAIL_OUTBOX_DIR"])
                ),
                f"Preview email harus di EMAIL_OUTBOX_DIR hermetic, bukan workspace: {item['preview_html_path']}",
            )

        # 2. Trigger pemindaian kedua kali tanpa force_resend -> Harus di-skip otomatis (Anti-Spam)
        res_scan2 = client.post("/api/notifications/email/trigger-scan", headers=self.headers_admin)
        self.assertEqual(res_scan2.status_code, 200, res_scan2.text)
        result2 = res_scan2.json()["result"]
        self.assertEqual(result2["emails_triggered_count"], 0)
        self.assertGreaterEqual(result2["skipped_already_notified_count"], 1)

    def test_02_riwayat_log_email_tercatat(self):
        res_logs = client.get("/api/notifications/email/logs", headers=self.headers_admin)
        self.assertEqual(res_logs.status_code, 200, res_logs.text)
        logs_data = res_logs.json()
        self.assertGreaterEqual(logs_data["total_logs"], 1)


def run_day3_tests():
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TestDay3EmailNotification)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        sys.exit(1)


if __name__ == "__main__":
    run_day3_tests()
