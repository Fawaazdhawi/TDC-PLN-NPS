# ============================================================================
# KATEGORI        : TESTING - BULK IMPORT BEBAS URUTAN TAHUN & PDF ARSIP RIWAYAT
# FUNGSI          : Menguji konsistensi hasil akhir impor mundur/acak/multi-tahun,
#                   perlindungan metadata pegawai terbaru, batas historis <2008,
#                   perpanjangan eksternal bebas urutan, dan pencocokan PDF ke riwayat.
# CARI            : [CARI: test bulk import bebas urutan, riwayat upload pdf, tahun target pdf]
# TITIK UBAH UTAMA: TestBulkImportOrderIndependent
# ============================================================================

import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import Workbook  # noqa: E402

from main import app  # noqa: E402
from config.database import SessionLocal  # noqa: E402

client = TestClient(app)

CERT_MGR_17_HEAD = [
    "No", "File Asal", "Nama File Baru", "NID", "Nama Pegawai", "Jabatan", "Unit Kerja",
    "Tipe Dokumen", "Judul Sertifikat / Pelatihan", "Level (Khusus SKP)", "Peran Kompetensi (Khusus SKP)",
    "Resource Code", "Nomor Sertifikat", "Tanggal Terbit", "Tanggal Expired",
    "Status Validasi", "Keterangan / Alasan Review",
]
STD_HEAD = [
    "NID", "Nama_Pegawai", "Email_Korporat", "Kode_Jabatan", "Kategori_Data",
    "Kode_Sertifikasi", "Nomor_Sertifikat", "Judul_Sertifikasi_Atau_Pelatihan",
    "Tahun", "Tanggal_Terbit_Atau_Mulai", "Unit_Kerja",
]
EXT_HEAD = [
    "Nama_Peserta", "Instansi", "Email", "No_Telepon", "Nomor_Sertifikat",
    "Judul_Pelatihan", "Tanggal_Pelaksanaan", "Tanggal_Terbit",
    "Masa_Berlaku_Tahun", "Predikat",
]


def _login(nid: str, pw: str = "pln12345"):
    r = client.post("/api/auth/login", json={"username_nid": nid, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _xlsx(rows, head):
    wb = Workbook()
    ws = wb.active
    ws.append(head)
    for row in rows:
        ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _import_xlsx(headers, rows, head, mode="internal", dry_run=False, fname="import.xlsx"):
    files = {
        "file": (
            fname,
            _xlsx(rows, head),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
    }
    return client.post(
        f"/api/import/excel?dry_run={'true' if dry_run else 'false'}&mode={mode}",
        files=files,
        headers=headers,
    )


def _small_pdf(tag: str) -> bytes:
    return b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%" + tag.encode() + b"\n%%EOF\n"


class TestBulkImportOrderIndependent(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tag = "".join(chr(65 + (b % 26)) for b in os.urandom(4))
        cls.staff = _login("9210002B")
        cls.viewer = _login("9510004D")

    def _snapshot_cert_state(self, nid: str, judul: str):
        s_list = [
            x
            for x in client.get(f"/api/sertifikasi?nid={nid}", headers=self.staff).json()["data"]
            if judul.lower() in x["judul_sertifikasi"].lower()
        ]
        self.assertEqual(len(s_list), 1, f"Harus ada tepat 1 sertifikat aktif untuk {nid}: {s_list}")
        active = s_list[0]
        riw = client.get(
            f"/api/sertifikasi/{active['id_sertifikasi']}/riwayat", headers=self.staff
        ).json()["history"]
        riw_norm = sorted(
            (
                int(h["tahun_sertifikasi_lama"]),
                int(h["perpanjangan_ke"]),
                h["nomor_sertifikat_lama"],
                h["tgl_terbit_lama"],
            )
            for h in riw
        )
        return {
            "tahun": int(active["tahun_sertifikasi"]),
            "perpanjangan_ke": int(active["perpanjangan_ke"]),
            "nomor": active["nomor_sertifikat"],
            "tgl_terbit": active["tgl_terbit"],
            "tgl_expired": active["tgl_expired"],
            "riwayat": riw_norm,
        }

    def test_01_permutasi_urutan_tahun_impor_hasil_akhir_identik(self):
        t = self._tag
        judul = f"Sertifikasi Turbin Generator Bebas Urutan {t}"

        def cm_row(nid, nama, year, nomor, unit="UP Gresik", jab="Engineer"):
            return [
                1, "asal.pdf", f"{nid}_{nama}.pdf", nid, nama, jab, unit,
                "SKP Ketenagalistrikan", judul, "Level 3", "Pelaksana Utama",
                "BAMT", nomor, f"{year}-05-10", f"{year + 3}-05-10", "VALID", "-",
            ]

        n1, n2, n3, n4 = f"8701{t}A", f"8701{t}B", f"8701{t}C", f"8701{t}D"

        # 1) Maju: 2018 -> 2021 -> 2025
        for yr, no in [(2018, "NO-2018"), (2021, "NO-2021"), (2025, "NO-2025")]:
            r = _import_xlsx(self.staff, [cm_row(n1, f"Pegawai Maju {t}", yr, no)], CERT_MGR_17_HEAD)
            self.assertEqual(r.status_code, 200, r.text)

        # 2) Mundur: 2025 -> 2021 -> 2018
        for yr, no in [(2025, "NO-2025"), (2021, "NO-2021"), (2018, "NO-2018")]:
            r = _import_xlsx(self.staff, [cm_row(n2, f"Pegawai Mundur {t}", yr, no)], CERT_MGR_17_HEAD)
            self.assertEqual(r.status_code, 200, r.text)

        # 3) Acak: 2021 -> 2025 -> 2018
        for yr, no in [(2021, "NO-2021"), (2025, "NO-2025"), (2018, "NO-2018")]:
            r = _import_xlsx(self.staff, [cm_row(n3, f"Pegawai Acak {t}", yr, no)], CERT_MGR_17_HEAD)
            self.assertEqual(r.status_code, 200, r.text)

        # 4) Satu berkas Excel multi-tahun tidak berurutan [2025, 2018, 2021] (menguji fast-path flush!)
        r_single = _import_xlsx(
            self.staff,
            [
                cm_row(n4, f"Pegawai Multi File {t}", 2025, "NO-2025"),
                cm_row(n4, f"Pegawai Multi File {t}", 2018, "NO-2018"),
                cm_row(n4, f"Pegawai Multi File {t}", 2021, "NO-2021"),
            ],
            CERT_MGR_17_HEAD,
        )
        self.assertEqual(r_single.status_code, 200, r_single.text)
        body_single = r_single.json()
        self.assertEqual(body_single["error_count"], 0, body_single)
        # Laporan baris dikembalikan urut nomor baris Excel asal (2, 3, 4)
        self.assertEqual([x["baris"] for x in body_single["rows"]], [2, 3, 4])

        expected = {
            "tahun": 2025,
            "perpanjangan_ke": 2,
            "nomor": "NO-2025",
            "tgl_terbit": "2025-05-10",
            "tgl_expired": "2028-05-10",
            "riwayat": [
                (2018, 0, "NO-2018", "2018-05-10"),
                (2021, 1, "NO-2021", "2021-05-10"),
            ],
        }
        for nid in (n1, n2, n3, n4):
            self.assertEqual(self._snapshot_cert_state(nid, judul), expected, f"Mismatch state untuk {nid}")

    def test_02_proteksi_metadata_pegawai_terbaru_dan_sdm_master(self):
        t = self._tag
        nid_mod = f"8702{t}A"
        nid_sdm = f"8702{t}B"
        nid_ph = f"8702{t}C"
        em_mod = f"budi.modern.{t.lower()}@contoh.co.id"
        em_sdm = f"siti.sdm.{t.lower()}@contoh.co.id"
        em_ph = f"ph.{t.lower()}@contoh.co.id"

        # 1) Pegawai sudah punya data tahun 2025 (UP Gresik / JBT-KIT-01) -> impor arsip 2018 (UP Paiton) tidak menimpa
        r_new = _import_xlsx(
            self.staff,
            [[
                nid_mod, f"Budi Modern {t}", em_mod, "JBT-KIT-01",
                "SERTIFIKASI", "SKT-KIT-01", f"MOD-{t}-2025", "Sertifikasi Proteksi Metadata",
                2025, "2025-02-01", "UP Gresik",
            ]],
            STD_HEAD,
        )
        self.assertEqual(r_new.status_code, 200, r_new.text)

        r_old = _import_xlsx(
            self.staff,
            [[
                nid_mod, f"Budi Versi Lawas {t}", f"budi.lawas.{t.lower()}@contoh.co.id", "JBT-TDC-01",
                "SERTIFIKASI", "SKT-KIT-01", f"MOD-{t}-2018", "Sertifikasi Proteksi Metadata",
                2018, "2018-02-01", "UP Paiton",
            ]],
            STD_HEAD,
        )
        self.assertEqual(r_old.status_code, 200, r_old.text)
        self.assertEqual(r_old.json()["archived_count"], 1, r_old.json())

        peg = client.get(f"/api/pegawai?search={nid_mod}", headers=self.staff).json()["data"][0]
        self.assertEqual(peg["nama_lengkap"], f"Budi Modern {t}")
        self.assertEqual(peg["unit_kerja"], "UP Gresik")
        self.assertEqual(peg["kode_jabatan"], "JBT-KIT-01")
        self.assertEqual(peg["email_korporat"], em_mod)

        # 2) Pegawai Master SDM dibuat langsung (0 sertifikat, UP Muara Karang) -> impor Cert Manager 2019 tidak menimpa SDM
        r_sdm = client.post(
            "/api/pegawai",
            headers=self.staff,
            json={
                "nid": nid_sdm,
                "nama_lengkap": f"Siti Master SDM {t}",
                "id_jabatan": 1,
                "email_korporat": em_sdm,
                "unit_kerja": "UP Muara Karang",
            },
        )
        self.assertIn(r_sdm.status_code, (200, 201), r_sdm.text)

        r_cm_old = _import_xlsx(
            self.staff,
            [[
                1, "siti.pdf", f"{nid_sdm}_Siti.pdf", nid_sdm, "Siti Nama Scan Lama", "Jabatan Scan", "UP Lama",
                "Sertifikat Standar", "Sertifikasi K3 Master SDM", "-", "-", "N010",
                f"SDM-{t}-2019", "2019-03-01", "2024-03-01", "VALID", "-",
            ]],
            CERT_MGR_17_HEAD,
        )
        self.assertEqual(r_cm_old.status_code, 200, r_cm_old.text)
        peg_sdm = client.get(f"/api/pegawai?search={nid_sdm}", headers=self.staff).json()["data"][0]
        self.assertEqual(peg_sdm["unit_kerja"], "UP Muara Karang")
        self.assertEqual(peg_sdm["nama_lengkap"], f"Siti Master SDM {t}")

        # 3) Jika pegawai eksisting masih placeholder ('Belum ditentukan' / 'BELUM-DITENTUKAN'), baris lama tetap boleh melengkapi
        r_ph = _import_xlsx(
            self.staff,
            [[
                nid_ph, f"Pegawai Placeholder {t}", em_ph, "",
                "SERTIFIKASI", "SKT-KIT-01", f"PH-{t}-2025", "Sertifikasi Placeholder Upgrade",
                2025, "2025-03-01", "",
            ]],
            STD_HEAD,
        )
        self.assertEqual(r_ph.status_code, 200, r_ph.text)
        r_fill = _import_xlsx(
            self.staff,
            [[
                nid_ph, f"Pegawai Placeholder {t}", em_ph, "JBT-KIT-01",
                "SERTIFIKASI", "SKT-KIT-01", f"PH-{t}-2019", "Sertifikasi Placeholder Upgrade",
                2019, "2019-03-01", "UP Tanjung Priok",
            ]],
            STD_HEAD,
        )
        self.assertEqual(r_fill.status_code, 200, r_fill.text)
        peg_ph = client.get(f"/api/pegawai?search={nid_ph}", headers=self.staff).json()["data"][0]
        self.assertEqual(peg_ph["unit_kerja"], "UP Tanjung Priok")
        self.assertEqual(peg_ph["kode_jabatan"], "JBT-KIT-01")

    def test_03_eksternal_bebas_urutan_dan_batas_historis_sebelum_2008(self):
        t = self._tag
        ext_nama = f"Peserta Eksternal Order {t}"
        ext_email = f"ext.order.{t.lower()}@mitra.co.id"
        # Eksternal: 2026 lalu 2022 -> tetap 1 baris aktif (2026) tanpa duplikat terbalik
        r_ext_new = _import_xlsx(
            self.staff,
            [[
                ext_nama, "PT Mitra Uji", ext_email, "0812345678",
                f"EXT-ORD-{t}-2026", "Pelatihan Eksternal Order", "1-3 Mei 2026", "2026-05-03", 3, "Kompeten",
            ]],
            EXT_HEAD,
            mode="external",
        )
        self.assertEqual(r_ext_new.status_code, 200, r_ext_new.text)
        self.assertEqual(r_ext_new.json()["inserted_count"], 1)

        r_ext_old = _import_xlsx(
            self.staff,
            [[
                ext_nama, "PT Mitra Uji", ext_email, "0812345678",
                f"EXT-ORD-{t}-2022", "Pelatihan Eksternal Order", "1-3 Mei 2022", "2022-05-03", 3, "Kompeten",
            ]],
            EXT_HEAD,
            mode="external",
        )
        self.assertEqual(r_ext_old.status_code, 200, r_ext_old.text)
        self.assertEqual(r_ext_old.json()["inserted_count"], 0)
        self.assertEqual(r_ext_old.json()["skipped_duplicates_count"], 1)

        from models.sertifikat_eksternal import SertifikatEksternal
        db = SessionLocal()
        try:
            ext_rows = (
                db.query(SertifikatEksternal)
                .filter(SertifikatEksternal.nama_peserta == ext_nama)
                .all()
            )
            self.assertEqual(len(ext_rows), 1)
            self.assertEqual(ext_rows[0].nomor_sertifikat, f"EXT-ORD-{t}-2026")
        finally:
            db.close()

        # Sertifikat lawas pra-2008 (mis. 1995) diterima
        r_pre2008 = _import_xlsx(
            self.staff,
            [[
                f"8703{t}A", f"Pegawai Lawas 1995 {t}", f"lawas1995.{t.lower()}@contoh.co.id", "JBT-KIT-01",
                "SERTIFIKASI", "SKT-KIT-01", f"LAWAS-{t}-1995", "Sertifikasi Dasar Pembangkitan 1995",
                1995, "1995-08-17", "UP Gresik",
            ]],
            STD_HEAD,
        )
        self.assertEqual(r_pre2008.status_code, 200, r_pre2008.text)
        self.assertEqual(r_pre2008.json()["inserted_count"], 1, r_pre2008.json())

    def test_04_upload_pdf_massal_ke_riwayat_sadar_tahun_dan_anti_timpa(self):
        t = self._tag
        nid = f"8704{t}A"
        nama = f"Dewi Arsip PDF {t}"
        judul = "Sertifikasi Operator Boiler"

        # Import mundur: 2025 dulu (aktif), lalu 2021 dan 2018 (arsip)
        for yr, no in [(2025, f"BLR-{t}-2025"), (2021, f"BLR-{t}-2021"), (2018, f"BLR-{t}-2018")]:
            r = _import_xlsx(
                self.staff,
                [[nid, nama, f"dewi.arsip.{t.lower()}@contoh.co.id", "JBT-KIT-01", "SERTIFIKASI", "SKT-KIT-01",
                  no, judul, yr, f"{yr}-06-01", "UP Paiton"]],
                STD_HEAD,
            )
            self.assertEqual(r.status_code, 200, r.text)

        snap = self._snapshot_cert_state(nid, judul)
        self.assertEqual(snap["perpanjangan_ke"], 2)
        active = [
            x for x in client.get(f"/api/sertifikasi?nid={nid}", headers=self.staff).json()["data"]
            if x["judul_sertifikasi"] == judul
        ][0]
        sid = active["id_sertifikasi"]
        riw_list = client.get(f"/api/sertifikasi/{sid}/riwayat", headers=self.staff).json()["history"]
        riw_by_year = {int(h["tahun_sertifikasi_lama"]): h["id_riwayat"] for h in riw_list}
        self.assertEqual(set(riw_by_year.keys()), {2018, 2021})

        base_pdf_name = f"{nid}_Dewi_Arsip_PDF_{t}_Sertifikasi_Operator_Boiler.pdf"

        # 1) Unggah PDF aktif 2025 tanpa parameter tahun -> masuk sertifikasi aktif 2025
        up_2025 = client.post(
            "/api/dokumen/unggah-berdasarkan-nama",
            headers=self.staff,
            files={"file": (base_pdf_name, _small_pdf("PDF-2025"), "application/pdf")},
        )
        self.assertEqual(up_2025.status_code, 200, up_2025.text)
        self.assertEqual(up_2025.json()["jenis"], "sertifikasi")
        self.assertEqual(up_2025.json()["tahun"], 2025)

        # 2) Tanpa ?tahun dan tanpa akhiran _TAHUN saat ada 2 arsip kosong (2018 & 2021) -> harus tolak 409 AMBIGU_TAHUN (tidak menimpa 2025!)
        ambig = client.post(
            "/api/dokumen/unggah-berdasarkan-nama",
            headers=self.staff,
            files={"file": (base_pdf_name, _small_pdf("AMBIG"), "application/pdf")},
        )
        self.assertEqual(ambig.status_code, 409, ambig.text)
        self.assertEqual(ambig.json()["detail"]["error_code"], "AMBIGU_TAHUN")
        self.assertEqual(client.get(f"/api/sertifikasi/{sid}/download-pdf", headers=self.staff).content, _small_pdf("PDF-2025"))

        # 3) Unggah PDF arsip 2021 dengan ?tahun=2021 (dan timpa=true!) -> masuk ke riwayat 2021, TIDAK menyentuh aktif 2025
        up_2021 = client.post(
            "/api/dokumen/unggah-berdasarkan-nama?tahun=2021&timpa=true",
            headers=self.staff,
            files={"file": (base_pdf_name, _small_pdf("PDF-2021"), "application/pdf")},
        )
        self.assertEqual(up_2021.status_code, 200, up_2021.text)
        self.assertEqual(up_2021.json()["jenis"], "riwayat")
        self.assertEqual(up_2021.json()["id"], riw_by_year[2021])
        self.assertEqual(up_2021.json()["tahun"], 2021)
        self.assertEqual(client.get(f"/api/sertifikasi/{sid}/download-pdf", headers=self.staff).content, _small_pdf("PDF-2025"))
        self.assertEqual(client.get(f"/api/riwayat/{riw_by_year[2021]}/download-pdf", headers=self.staff).content, _small_pdf("PDF-2021"))

        # 4) Sekarang hanya tersisa 1 arsip kosong (2018): tanpa ?tahun pun otomatis mengarah aman ke 2018!
        up_2018_auto = client.post(
            "/api/dokumen/unggah-berdasarkan-nama",
            headers=self.staff,
            files={"file": (base_pdf_name, _small_pdf("PDF-2018-AUTO"), "application/pdf")},
        )
        self.assertEqual(up_2018_auto.status_code, 200, up_2018_auto.text)
        self.assertEqual(up_2018_auto.json()["jenis"], "riwayat")
        self.assertEqual(up_2018_auto.json()["id"], riw_by_year[2018])
        self.assertEqual(
            client.get(f"/api/riwayat/{riw_by_year[2018]}/download-pdf", headers=self.staff).content,
            _small_pdf("PDF-2018-AUTO"),
        )

        # 5) Ganti PDF arsip 2018 lewat akhiran nama file _2018.pdf + timpa=true
        up_2018_suffix = client.post(
            "/api/dokumen/unggah-berdasarkan-nama?timpa=true",
            headers=self.staff,
            files={"file": (f"{nid}_Dewi_Arsip_PDF_{t}_Sertifikasi_Operator_Boiler_2018.pdf", _small_pdf("PDF-2018-SUFFIX"), "application/pdf")},
        )
        self.assertEqual(up_2018_suffix.status_code, 200, up_2018_suffix.text)
        self.assertEqual(up_2018_suffix.json()["jenis"], "riwayat")
        self.assertEqual(up_2018_suffix.json()["id"], riw_by_year[2018])
        self.assertEqual(
            client.get(f"/api/riwayat/{riw_by_year[2018]}/download-pdf", headers=self.staff).content,
            _small_pdf("PDF-2018-SUFFIX"),
        )

        # 6) Tahun eksplisit yang tidak ada (mis. ?tahun=2020) ditolak 404 tanpa menimpa data lain
        miss_yr = client.post(
            "/api/dokumen/unggah-berdasarkan-nama?tahun=2020",
            headers=self.staff,
            files={"file": (base_pdf_name, _small_pdf("MISS"), "application/pdf")},
        )
        self.assertEqual(miss_yr.status_code, 404, miss_yr.text)
        self.assertIn("2020", miss_yr.json()["detail"]["message"])

        # 7) Unggah langsung via POST /api/riwayat/{id_riwayat}/upload-pdf + RBAC viewer 403 + Audit Log
        forbid = client.post(
            f"/api/riwayat/{riw_by_year[2021]}/upload-pdf",
            headers=self.viewer,
            files={"file": ("manual.pdf", _small_pdf("NOPE"), "application/pdf")},
        )
        self.assertEqual(forbid.status_code, 403)

        direct_up = client.post(
            f"/api/riwayat/{riw_by_year[2021]}/upload-pdf",
            headers=self.staff,
            files={"file": ("manual.pdf", _small_pdf("PDF-2021-MANUAL"), "application/pdf")},
        )
        self.assertEqual(direct_up.status_code, 200, direct_up.text)
        self.assertEqual(
            client.get(f"/api/riwayat/{riw_by_year[2021]}/download-pdf", headers=self.staff).content,
            _small_pdf("PDF-2021-MANUAL"),
        )

        from models import AuditLog
        db = SessionLocal()
        try:
            audit_hit = (
                db.query(AuditLog)
                .filter(
                    AuditLog.aksi == "UNGGAH_PDF_RIWAYAT",
                    AuditLog.entitas_id == str(riw_by_year[2021]),
                )
                .first()
            )
            self.assertIsNotNone(audit_hit)
        finally:
            db.close()


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=2).result
    sys.exit(0 if result.wasSuccessful() else 1)
