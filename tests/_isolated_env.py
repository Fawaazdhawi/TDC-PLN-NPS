"""
PAGAR PENGAMAN TEST (WAJIB DI-IMPORT PALING ATAS OLEH SETIAP FILE TEST)

Masalah sebelumnya: file .env berisi DATABASE_URL Neon PRODUKSI dan SMTP asli, sehingga
menjalankan `python run_all_tests.py` di laptop tim ikut MENULIS ke database produksi
(contoh: memperpanjang sertifikat ID 3) dan berpotensi MENGIRIM EMAIL sungguhan.

Modul ini memastikan test selalu memakai:
  - TEST_DATABASE_URL (mis. branch Neon khusus test) jika di-set, atau
  - database SQLite sementara yang baru & kosong untuk setiap proses test.
Juga mematikan SMTP, penyimpanan cloud sekunder, dan memakai secret khusus test.
"""
import atexit
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

_test_url = os.getenv("TEST_DATABASE_URL", "").strip()
_tmp_path = None
if not _test_url:
    fd, _tmp_path = tempfile.mkstemp(prefix="pln_tdc_test_", suffix=".sqlite")
    os.close(fd)
    _test_url = f"sqlite:///{_tmp_path}"

    @atexit.register
    def _cleanup_tmp_db():
        try:
            os.remove(_tmp_path)
        except OSError:
            pass

os.environ["PLN_TESTING"] = "1"
os.environ["DATABASE_URL"] = _test_url
os.environ["APP_ENV"] = "test"
os.environ["VERCEL_ENV"] = ""
os.environ["JWT_SECRET_KEY"] = "test-only-jwt-secret-key-tidak-dipakai-di-produksi-0123456789"
os.environ["APP_ENCRYPTION_KEY"] = "test-only-app-encryption-key-0123456789abcdef"
os.environ["CRON_SECRET"] = "test-only-cron-secret"
os.environ.setdefault("OMNIROUTE_BASE_URL", "http://127.0.0.1:20129/v1")
for _key in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "GITHUB_STORAGE_PAT",
             "SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY", "EMAIL_RECIPIENT_ALLOWLIST"):
    os.environ[_key] = ""
os.environ["PDF_STORAGE_PROVIDER"] = "local"
