# ============================================================================
# KATEGORI        : TESTING - ISOLASI LINGKUNGAN HERMETIC
# FUNGSI          : Mengarahkan DB, direktori tulis, dan katalog FTP ke ruang
#                   temporer serta menonaktifkan SMTP/cloud saat pengujian berjalan.
# CARI            : [CARI: hermetic test env, isolasi database test, TemporaryDirectory, fixture FTP, env testing]
# TITIK UBAH UTAMA: _cleanup_hermetic_tmp, _test_url, _ftp_fixture
# ============================================================================

"""
PAGAR PENGAMAN TEST HERMETIC (WAJIB DI-IMPORT PALING ATAS OLEH SETIAP FILE TEST)

Memastikan seluruh eksekusi pengujian terisolasi 100% (hermetic):
  - Database memakai TEST_DATABASE_URL (bila diset) atau SQLite sementara di TemporaryDirectory.
  - Seluruh direktori tulis (`WRITABLE_DIR`, `EMAIL_OUTBOX_DIR`, `STORAGE_LOCAL_DIR`,
    `STORAGE_NAS_DIR`, `MONITORING_BACKUP_DIR`) diarahkan ke TemporaryDirectory yang
    otomatis dibersihkan lewat `atexit` sehingga 0 artefak baru tertinggal di workspace.
  - `FTP_CATALOG_PATH` diarahkan ke fixture mini `tests/fixtures/ftp_catalog_sample.json`.
  - SMTP, penyimpanan cloud sekunder, dan secret produksi dinonaktifkan total.
"""
import atexit
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# Menyiapkan direktori temporer terisolasi yang dibersihkan otomatis saat proses selesai
_HERMETIC_TMP_DIR = tempfile.TemporaryDirectory(prefix="pln_tdc_hermetic_")
_TMP_ROOT = _HERMETIC_TMP_DIR.name


@atexit.register
def _cleanup_hermetic_tmp():
    try:
        _HERMETIC_TMP_DIR.cleanup()
    except Exception:
        pass


_test_url = os.getenv("TEST_DATABASE_URL", "").strip()
if not _test_url:
    _tmp_db_path = os.path.join(_TMP_ROOT, "pln_tdc_test.sqlite")
    _test_url = f"sqlite:///{_tmp_db_path}"

_writable_dir = os.path.join(_TMP_ROOT, "writable")
_outbox_dir = os.path.join(_TMP_ROOT, "email_outbox")
_storage_local_dir = os.path.join(_TMP_ROOT, "storage_local")
_backup_dir = os.path.join(_TMP_ROOT, "monitoring_backups")
for _d in (_writable_dir, _outbox_dir, _storage_local_dir, _backup_dir):
    os.makedirs(_d, exist_ok=True)

_ftp_fixture = os.path.join(ROOT, "tests", "fixtures", "ftp_catalog_sample.json")

os.environ["PLN_TESTING"] = "1"
os.environ["DATABASE_URL"] = _test_url
os.environ["APP_ENV"] = "test"
os.environ["VERCEL_ENV"] = ""
os.environ["WRITABLE_DIR"] = _writable_dir
os.environ["EMAIL_OUTBOX_DIR"] = _outbox_dir
os.environ["STORAGE_LOCAL_DIR"] = _storage_local_dir
os.environ["STORAGE_NAS_DIR"] = _storage_local_dir
os.environ["MONITORING_BACKUP_DIR"] = _backup_dir
os.environ["FTP_CATALOG_PATH"] = os.getenv("TEST_FTP_CATALOG_PATH", "").strip() or _ftp_fixture
os.environ["JWT_SECRET_KEY"] = "test-only-jwt-secret-key-tidak-dipakai-di-produksi-0123456789"
os.environ["APP_ENCRYPTION_KEY"] = "test-only-app-encryption-key-0123456789abcdef"
os.environ["CRON_SECRET"] = "test-only-cron-secret"
os.environ.setdefault("OMNIROUTE_BASE_URL", "http://127.0.0.1:20129/v1")
for _key in (
    "SMTP_HOST",
    "SMTP_USER",
    "SMTP_PASSWORD",
    "GITHUB_STORAGE_PAT",
    "SUPABASE_URL",
    "SUPABASE_SERVICE_ROLE_KEY",
    "EMAIL_RECIPIENT_ALLOWLIST",
):
    os.environ[_key] = ""
os.environ["PDF_STORAGE_PROVIDER"] = "local"
