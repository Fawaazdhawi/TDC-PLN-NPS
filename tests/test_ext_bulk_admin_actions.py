import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402

from fastapi.testclient import TestClient  # noqa: E402

from config.database import SessionLocal  # noqa: E402
from main import app  # noqa: E402
from models.fase3 import AuditLog  # noqa: E402
from models.sertifikat_eksternal import SertifikatEksternal  # noqa: E402
from services.auth_service import create_access_token  # noqa: E402


class TestExtBulkAdminActions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)
        r_admin = cls.client.post("/api/auth/login", json={"username_nid": "8810001A", "password": "pln12345"})
        assert r_admin.status_code == 200, r_admin.text
        cls.admin_headers = {"Authorization": f"Bearer {r_admin.json()['access_token']}"}

        r_staff = cls.client.post("/api/auth/login", json={"username_nid": "9210002B", "password": "pln12345"})
        assert r_staff.status_code == 200, r_staff.text
        cls.staff_headers = {"Authorization": f"Bearer {r_staff.json()['access_token']}"}

    def _seed_certs(self, tag: str, count: int = 2) -> list[int]:
        ids = []
        with SessionLocal() as db:
            for idx in range(count):
                row = SertifikatEksternal(
                    nomor_sertifikat=f"TEST-BULK-{tag}-{idx}",
                    nama_peserta=f"Peserta {tag} {idx}",
                    instansi="PT Test",
                    judul_pelatihan="Pelatihan Uji Bulk",
                    penyelenggara="PT PLN Nusantara Power Services",
                    tgl_terbit=datetime.date(2026, 12, 1),
                    masa_berlaku_tahun=0,
                    qr_token=f"qr-bulk-{tag}-{idx}",
                )
                db.add(row)
                db.flush()
                ids.append(row.id_sertifikat_eksternal)
            db.commit()
        return ids

    def test_01_rbac_staff_forbidden(self):
        ids = self._seed_certs("RBAC", 1)
        r_rev = self.client.post(
            "/api/sertifikat-eksternal/bulk-revoke",
            json={"ids": ids, "reason": "Unauthorized"},
            headers=self.staff_headers,
        )
        r_del = self.client.post(
            "/api/sertifikat-eksternal/bulk-delete",
            json={"ids": ids},
            headers=self.staff_headers,
        )
        self.assertEqual(r_rev.status_code, 403)
        self.assertEqual(r_del.status_code, 403)

    def test_02_admin_bulk_revoke_and_skip(self):
        ids = self._seed_certs("REV", 2)
        r1 = self.client.post(
            "/api/sertifikat-eksternal/bulk-revoke",
            json={"ids": ids, "reason": "Duplikat penerbitan"},
            headers=self.admin_headers,
        )
        self.assertEqual(r1.status_code, 200, r1.text)
        self.assertEqual(r1.json()["revoked_count"], 2)
        self.assertEqual(r1.json()["skipped_count"], 0)

        r2 = self.client.post(
            "/api/sertifikat-eksternal/bulk-revoke",
            json={"ids": ids, "reason": "Ulang"},
            headers=self.admin_headers,
        )
        self.assertEqual(r2.status_code, 200, r2.text)
        self.assertEqual(r2.json()["revoked_count"], 0)
        self.assertEqual(r2.json()["skipped_count"], 2)

        with SessionLocal() as db:
            rows = (
                db.query(SertifikatEksternal)
                .filter(SertifikatEksternal.id_sertifikat_eksternal.in_(ids))
                .all()
            )
            self.assertTrue(all(r.is_revoked for r in rows))
            self.assertTrue(all(r.revoked_reason == "Duplikat penerbitan" for r in rows))
            aud = db.query(AuditLog).filter(AuditLog.aksi == "BULK_REVOKE_EXTERNAL").first()
            self.assertIsNotNone(aud)

    def test_03_admin_bulk_soft_delete(self):
        ids = self._seed_certs("DEL", 2)
        r = self.client.post(
            "/api/sertifikat-eksternal/bulk-delete",
            json={"ids": ids},
            headers=self.admin_headers,
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["deleted_count"], 2)

        with SessionLocal() as db:
            rows = (
                db.query(SertifikatEksternal)
                .filter(SertifikatEksternal.id_sertifikat_eksternal.in_(ids))
                .all()
            )
            self.assertEqual(len(rows), 2)
            self.assertTrue(all(r.deleted_at is not None for r in rows))
            aud = db.query(AuditLog).filter(AuditLog.aksi == "BULK_DELETE_EXTERNAL").first()
            self.assertIsNotNone(aud)


if __name__ == "__main__":
    unittest.main()
