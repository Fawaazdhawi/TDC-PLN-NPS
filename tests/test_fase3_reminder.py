# ============================================================================
# KATEGORI        : TESTING - JADWAL PENGINGAT EMAIL H-60/H-30/H-7
# FUNGSI          : Mensimulasikan 160 hari kalender untuk menguji frekuensi
#                   pengingat, klaim idempoten UNIQUE, retry gagal, dan allowlist.
# CARI            : [CARI: test reminder email, simulasi 160 hari, klaim idempoten, allowlist SMTP, FakeSMTP]
# TITIK UBAH UTAMA: FakeSMTP, _at, TestReminderSchedule
# ============================================================================

"""
Test Suite Fase 3: Jadwal Pengingat Email (H-60 bulanan, H-30 mingguan, H-7 harian, EXPIRED)
- Simulasi 160 hari kalender (tanggal "hari ini" dipalsukan) untuk memastikan frekuensi tepat
- Idempoten lintas instance (klaim UNIQUE), kirim gagal dicoba ulang, perpanjangan mereset siklus
- Allowlist penerima (mode uji), batas expired lama, endpoint uji SMTP
SMTP disimulasikan dengan server palsu di memori — tidak ada email sungguhan yang terkirim saat test.
"""
import os
import sys
import unittest
from datetime import timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402

from fastapi.testclient import TestClient  # noqa: E402

from main import app  # noqa: E402
from config.timeutil import today_wib  # noqa: E402
from services import email_service as mail  # noqa: E402
from services import sertifikasi_service as ssvc  # noqa: E402

client = TestClient(app)
REAL_TODAY = today_wib()


# Server SMTP tiruan di memori untuk merekam pesan uji tanpa koneksi jaringan
class FakeSMTP:
    sent = []
    fail_next = 0

    def sendmail(self, frm, rcpts, msg):
        if FakeSMTP.fail_next > 0:
            FakeSMTP.fail_next -= 1
            raise mail.smtplib.SMTPDataError(451, b"coba lagi nanti")
        FakeSMTP.sent.append({"from": frm, "to": list(rcpts), "msg": msg})
        return {}

    def quit(self):
        pass


def _subject(raw_msg: str) -> str:
    import email
    from email.header import decode_header, make_header
    return str(make_header(decode_header(email.message_from_string(raw_msg)["Subject"])))


def _login(nid, pw="pln12345"):
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _at(day):
    """Context manager: anggap 'hari ini' = day (WIB)."""
    return mock.patch.multiple("services.email_service", today_wib=lambda: day) , mock.patch("services.sertifikasi_service.today_wib", lambda: day)


# Suite simulasi siklus pengingat email 160 hari dan klaim idempoten cron
class TestReminderSchedule(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.admin = _login("8810001A")
        cls.staff = _login("9210002B")
        cls.env = mock.patch.dict(os.environ, {"SMTP_HOST": "smtp.uji.local", "SMTP_USER": "uji@uji.local",
                                               "SMTP_PASSWORD": "rahasia", "SMTP_FROM_EMAIL": "uji@uji.local"})
        cls.env.start()
        cls.smtp = mock.patch("services.email_service._open_smtp", lambda: FakeSMTP())
        cls.smtp.start()
        r = client.post("/api/pegawai", headers=cls.staff, json={
            "nid": "7700901R", "nama_lengkap": "Penerima Pengingat", "id_jabatan": 1,
            "email_korporat": "ahmaddafa1013+uji@gmail.com", "unit_kerja": "Unit Uji Email"})
        assert r.status_code == 201, r.text
        cls.pid = r.json()["data"]["id_pegawai"]

    @classmethod
    def tearDownClass(cls):
        cls.smtp.stop()
        cls.env.stop()

    def _cert(self, judul, expired):
        terbit = expired.replace(year=expired.year - 3)
        r = client.post("/api/sertifikasi", headers=self.staff, json={
            "id_pegawai": self.pid, "id_jenis_sertifikasi": 1, "nomor_sertifikat": f"REM-{judul}",
            "judul_sertifikasi": judul, "tahun_sertifikasi": terbit.year, "tgl_terbit": terbit.isoformat()})
        assert r.status_code == 200, r.text
        return r.json()["data"]["id_sertifikasi"]

    def _scan_on(self, day, ids):
        p1, p2 = _at(day)
        with p1, p2:
            return mail.run_daily_email_reminder_scan(only_ids=ids)

    # --------------------------------------------------------------------------------------------
    def test_01_aturan_kunci_periode(self):
        exp = "2027-01-31"
        self.assertEqual(mail.classify_reminder_tier(61), None)
        self.assertEqual(mail.classify_reminder_tier(60), "H-60")
        self.assertEqual(mail.classify_reminder_tier(31), "H-60")
        self.assertEqual(mail.classify_reminder_tier(30), "H-30")
        self.assertEqual(mail.classify_reminder_tier(8), "H-30")
        self.assertEqual(mail.classify_reminder_tier(7), "H-7")
        self.assertEqual(mail.classify_reminder_tier(0), "H-7")
        self.assertEqual(mail.classify_reminder_tier(-1), "EXPIRED")
        keys60 = {mail.reminder_period_key(exp, s, "H-60") for s in range(31, 61)}
        self.assertEqual(len(keys60), 1, "H-60: satu kali dalam jendela 31–60 hari (bulanan)")
        keys30 = {mail.reminder_period_key(exp, s, "H-30") for s in range(8, 31)}
        self.assertEqual(len(keys30), 4, "H-30: mingguan (sisa 30, 23, 16, 9)")
        self.assertIsNone(mail.reminder_period_key(exp, -(mail.EXPIRED_MAX_DAYS + 1), "EXPIRED"))

    def test_02_simulasi_160_hari_frekuensi_tepat(self):
        """Satu sertifikat diikuti dari H-75 sampai 85 hari setelah expired, satu pemindaian per hari."""
        exp = REAL_TODAY + timedelta(days=75)
        sid = self._cert("Simulasi Jadwal", exp)
        FakeSMTP.sent.clear()
        per_tipe = {"H-60": [], "H-30": [], "H-7": [], "EXPIRED": []}
        for offset in range(0, 161):
            day = REAL_TODAY + timedelta(days=offset)
            res = self._scan_on(day, [sid])
            for log in res["sent_details"]:
                per_tipe[log["tipe_pengingat"]].append((exp - day).days)
            # Cron "kedua" di hari yang sama (instance lain) tidak boleh mengirim apa pun
            again = self._scan_on(day, [sid])
            self.assertEqual(again["emails_triggered_count"], 0, f"Pengingat ganda pada {day}")
        self.assertEqual(per_tipe["H-60"], [60], "H-60 tepat sekali (bulanan)")
        self.assertEqual(per_tipe["H-30"], [30, 23, 16, 9], "H-30 mingguan")
        self.assertEqual(per_tipe["H-7"], [7, 6, 5, 4, 3, 2, 1, 0], "H-7 harian")
        self.assertEqual(per_tipe["EXPIRED"], [-1, -31, -61], "EXPIRED per 30 hari, maks. 90 hari")
        # Format email: To pegawai, CC Tim Perencanaan, subjek sesuai tipe
        first = FakeSMTP.sent[0]
        self.assertIn("ahmaddafa1013+uji@gmail.com", first["to"])
        self.assertIn(mail.CC_TIM_PERENCANAAN_TDC, first["to"])
        self.assertIn("Pemberitahuan Awal H-60", _subject(first["msg"]))

    def test_03_perpanjangan_mereset_siklus(self):
        exp = REAL_TODAY + timedelta(days=5)
        sid = self._cert("Siklus Reset", exp)
        self.assertEqual(self._scan_on(REAL_TODAY, [sid])["emails_triggered_count"], 1)
        r = client.post(f"/api/sertifikasi/{sid}/renew", headers=self.staff, json={
            "nomor_sertifikat_baru": "RESET-2", "tahun_sertifikasi_baru": REAL_TODAY.year, "tgl_terbit_baru": REAL_TODAY.isoformat()})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self._scan_on(REAL_TODAY + timedelta(days=1), [sid])["jatuh_tempo_hari_ini"], 0,
                         "Setelah perpanjangan (berlaku 3 tahun lagi) tidak ada pengingat")

    def test_04_gagal_kirim_dicoba_ulang_cron_berikutnya(self):
        sid = self._cert("Gagal Kirim", REAL_TODAY + timedelta(days=3))
        FakeSMTP.fail_next = 2  # percobaan + sambung ulang sama-sama gagal
        res = self._scan_on(REAL_TODAY, [sid])
        self.assertEqual(res["emails_failed_count"], 1)
        res2 = self._scan_on(REAL_TODAY, [sid])
        self.assertEqual(res2["emails_triggered_count"], 1, "Kiriman gagal tidak memblokir percobaan ulang")
        self.assertEqual(res2["emails_failed_count"], 0)

    def test_05_allowlist_menahan_penerima_lain(self):
        sid = self._cert("Allowlist", REAL_TODAY + timedelta(days=2))
        with mock.patch.dict(os.environ, {"EMAIL_RECIPIENT_ALLOWLIST": "theopinem05@gmail.com"}):
            res = self._scan_on(REAL_TODAY, [sid])
            self.assertEqual(res["emails_triggered_count"], 0)
            self.assertEqual(res["blocked_by_allowlist_count"], 1)
        with mock.patch.dict(os.environ, {"EMAIL_RECIPIENT_ALLOWLIST": "ahmaddafa1013@gmail.com"}):
            self.assertTrue(mail.is_recipient_allowed("ahmaddafa1013+uji@gmail.com"), "Gmail plus-address diizinkan")
            FakeSMTP.sent.clear()
            res = self._scan_on(REAL_TODAY, [sid])
            self.assertEqual(res["emails_triggered_count"], 1)
            self.assertEqual(FakeSMTP.sent[-1]["to"], ["ahmaddafa1013+uji@gmail.com"], "CC di luar allowlist tidak dikirimi")

    def test_06_klaim_idempoten_tidak_bisa_ganda(self):
        from config.database import SessionLocal
        cert = {"id_sertifikasi": 1, "id_pegawai": 4}
        db = SessionLocal()
        try:
            a = mail._claim(db, cert, "H-7", "KUNCI-UJI|H7|X", "a@b.co", "")
            b = mail._claim(db, cert, "H-7", "KUNCI-UJI|H7|X", "a@b.co", "")
        finally:
            db.close()
        self.assertIsNotNone(a)
        self.assertIsNone(b, "Instance kedua tertolak UNIQUE index")

    def test_07_endpoint_uji_smtp_dan_rencana(self):
        FakeSMTP.sent.clear()
        r = client.post("/api/notifications/email/test", headers=self.admin, json={"to": "fawaazdhawi@gmail.com", "tipe": "H-7"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["terkirim"])
        self.assertIn("[UJI COBA]", _subject(FakeSMTP.sent[-1]["msg"]))
        self.assertEqual(client.post("/api/notifications/email/test", headers=self.staff, json={"to": "x@y.co"}).status_code, 403)
        plan = client.get("/api/notifications/email/rencana", headers=self.staff)
        self.assertEqual(plan.status_code, 200)
        self.assertEqual(client.post("/api/notifications/email/trigger-scan?force_resend=true", headers=self.staff).status_code, 403)
        prev = client.get("/api/notifications/email/preview?tipe=EXPIRED", headers=self.staff)
        self.assertIn("kedaluwarsa", prev.text)


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=2).result
    sys.exit(0 if result.wasSuccessful() else 1)
