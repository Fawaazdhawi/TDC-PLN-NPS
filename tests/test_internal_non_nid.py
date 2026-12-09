# ============================================================================
# KATEGORI        : TESTING - PEGAWAI & SERTIFIKAT INTERNAL TANPA NID (NON-NID)
# FUNGSI          : Menguji SSOT nid_utils, bulk import internal tanpa NID
#                   (deduplikasi & bebas urutan lintas berkas), penamaan &
#                   pencocokan PDF tanpa prefix NON-NID-, CLI bulk ingest,
#                   guard email/auth/user, promosi NID resmi, & merge ACID.
# CARI            : [CARI: test non-nid, synthetic nid, merge pegawai ACID, promosi nid, bulk ingest non-nid]
# TITIK UBAH UTAMA: TestInternalNonNid
# ============================================================================

import io
import os
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main

from fastapi.testclient import TestClient  # noqa: E402
from openpyxl import Workbook, load_workbook  # noqa: E402

from config.database import SessionLocal  # noqa: E402
from config.timeutil import today_wib  # noqa: E402
from main import app  # noqa: E402
from models import AuditLog, Dokumen, Pegawai, Pelatihan, RiwayatSertifikasi, Sertifikasi  # noqa: E402
from services.nid_utils import (  # noqa: E402
    compute_non_nid_hex,
    format_email_display,
    format_nid_display,
    is_missing_nid_token,
    is_placeholder_email,
    is_synthetic_nid,
    make_synthetic_email,
    make_synthetic_nid,
    normalize_person_name,
)
from services.pdf_storage_service import build_download_filename, build_standardized_pdf_filename  # noqa: E402

client = TestClient(app)

STD_10_HEAD = [
    "NID", "Nama_Pegawai", "Email_Korporat", "Kode_Jabatan", "Kategori_Data",
    "Kode_Sertifikasi", "Nomor_Sertifikat", "Judul_Sertifikasi_Atau_Pelatihan",
    "Tahun", "Tanggal_Terbit_Atau_Mulai",
]
CERT_MGR_17_HEAD = [
    "No", "File Asal", "Nama File Baru", "NID", "Nama Pegawai", "Jabatan", "Unit Kerja",
    "Tipe Dokumen", "Judul Sertifikat / Pelatihan", "Level (Khusus SKP)", "Peran Kompetensi (Khusus SKP)",
    "Resource Code", "Nomor Sertifikat", "Tanggal Terbit", "Tanggal Expired",
    "Status Validasi", "Keterangan / Alasan Review",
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


def _import_xlsx(headers, rows, head, mode="internal", dry_run=False, fname="non_nid.xlsx"):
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


def _valid_pdf(tag: str = "NON_NID") -> bytes:
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), f"PLN TDC {tag}")
    return doc.tobytes()


class TestInternalNonNid(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tag = "".join(chr(65 + (b % 26)) for b in os.urandom(4))
        cls.admin = _login("8810001A")
        cls.staff = _login("9210002B")
        cls.viewer = _login("9510004D")

    def test_01_nid_utils_ssot_deterministik_dan_formatter(self):
        self.assertEqual(normalize_person_name("  José   Müller, S.T.  "), "jose muller s t")
        h1 = compute_non_nid_hex("Agus Salim")
        h2 = compute_non_nid_hex("  agus   salim ")
        self.assertEqual(h1, h2)
        self.assertEqual(len(h1), 12)
        syn = make_synthetic_nid("Agus Salim")
        self.assertTrue(syn.startswith("NON-NID-"))
        self.assertEqual(syn, f"NON-NID-{h1}")
        em = make_synthetic_email(syn)
        self.assertEqual(em, f"non-nid.{h1.lower()}@no-email.invalid")
        self.assertEqual(em, make_synthetic_email("Agus Salim"))

        for tok in ("", "-", "--", "N/A", "NON-NID", "Tanpa NID", "NULL"):
            self.assertTrue(is_missing_nid_token(tok), tok)
        self.assertFalse(is_missing_nid_token("9510004D"))
        self.assertTrue(is_synthetic_nid(syn))
        self.assertTrue(is_synthetic_nid("non-nid"))
        self.assertFalse(is_synthetic_nid("9510004D"))
        self.assertTrue(is_placeholder_email(em))
        self.assertFalse(is_placeholder_email("agus@plnnusantarapower.co.id"))
        self.assertEqual(format_nid_display(syn), "-")
        self.assertEqual(format_nid_display("9510004d"), "9510004D")
        self.assertEqual(format_email_display(em), "-")
        self.assertEqual(format_email_display("Agus@PLN.co.id"), "agus@pln.co.id")

    def test_02_bulk_import_internal_non_nid_dedup_dan_bebas_urutan(self):
        # 1. Pastikan validasi ketat template 10 kolom ber-NID resmi TIDAK rusak (wajib email untuk NID resmi)
        bad_official = _import_xlsx(
            self.staff,
            [["8899001A", "Resmi Tanpa Email", "", "", "SERTIFIKASI", "SKT-KIT-01", "NO-1", "Uji Resmi", 2024, "2024-02-01"]],
            STD_10_HEAD,
            mode="auto",
        )
        self.assertEqual(bad_official.status_code, 200)
        self.assertEqual(bad_official.json()["error_count"], 1)
        self.assertEqual(bad_official.json()["errors"][0]["kolom"], "Email_Korporat")

        # 2. Import internal tanpa NID lintas variasi token ('', '-', 'NON-NID') & lintas urutan tahun
        t = self._tag
        agus_name = f"Agus Non Nid {t}"
        dewi_name = f"Dewi Non Nid {t}"
        rina_name = f"Rina Non Nid {t}"
        agus_email = f"agus.{t.lower()}@plnnusantarapower.co.id"
        syn_agus = make_synthetic_nid(agus_name)
        r1 = _import_xlsx(
            self.staff,
            [
                ["", agus_name, "", "", "SERTIFIKASI", "SKT-KIT-01", f"NN-{t}-2025", "K3 Pembangkitan", 2025, "2025-05-10"],
                ["-", dewi_name, "", "", "PELATIHAN", "", f"PLT-NN-{t}", "Pelatihan Boiler Dasar", 2024, "2024-03-15"],
            ],
            STD_10_HEAD,
            mode="auto",
        )
        self.assertEqual(r1.status_code, 200, r1.text)
        b1 = r1.json()
        self.assertEqual(b1["import_mode"], "internal")
        self.assertEqual(b1["inserted_count"], 2, b1)
        self.assertEqual(b1["error_count"], 0, b1)
        self.assertEqual(b1["rows"][0]["nid"], syn_agus)
        self.assertEqual(b1["rows"][0]["nid_display"], "-")
        self.assertTrue(b1["rows"][0]["is_non_nid"])

        # 3. File kedua: baris duplikat (token berbeda 'NON-NID') + periode lebih lama 2022 -> ARSIP, tidak duplikasi pegawai
        r2 = _import_xlsx(
            self.staff,
            [
                ["NON-NID", f"  Agus   Non Nid {t.lower()} ", "", "", "SERTIFIKASI", "SKT-KIT-01", f"NN-{t}-2025", "K3 Pembangkitan", 2025, "2025-05-10"],
                ["-", agus_name, agus_email, "", "SERTIFIKASI", "SKT-KIT-01", f"NN-{t}-2022", "K3 Pembangkitan", 2022, "2022-05-10"],
            ],
            STD_10_HEAD,
            mode="internal",
        )
        self.assertEqual(r2.status_code, 200, r2.text)
        b2 = r2.json()
        self.assertEqual(b2["skipped_duplicates_count"], 1, b2)
        self.assertEqual(b2["archived_count"], 1, b2)

        # 4. Format Cert Manager 17 kolom tanpa NID (tanpa kolom Email) tetap masuk internal dengan placeholder email
        r3 = _import_xlsx(
            self.staff,
            [[
                1, "Asal.pdf", f"Rina_Non_Nid_{t}_Pengoperasian_PLTD.pdf", "NON-NID", rina_name,
                "Operator", "UP Bawean", "SKP Ketenagalistrikan", "Pengoperasian PLTD",
                "Level 2", "Pelaksana Madya", "B6P5", "", "2024-06-01", "2027-06-01", "VALID", "-",
            ]],
            CERT_MGR_17_HEAD,
            mode="internal",
        )
        self.assertEqual(r3.status_code, 200, r3.text)
        self.assertEqual(r3.json()["inserted_count"], 1, r3.json())

        db = SessionLocal()
        try:
            peg_agus = db.query(Pegawai).filter(Pegawai.nid == syn_agus, Pegawai.deleted_at.is_(None)).first()
            self.assertIsNotNone(peg_agus)
            # Email nyata dari file ke-2 meng-upgrade placeholder tanpa menimpa balik
            self.assertEqual(peg_agus.email_korporat, agus_email)
            peg_rina = db.query(Pegawai).filter(Pegawai.nid == make_synthetic_nid(rina_name)).first()
            self.assertIsNotNone(peg_rina)
            self.assertTrue(is_placeholder_email(peg_rina.email_korporat))
        finally:
            db.close()

    def test_03_pdf_filename_matching_tanpa_prefix_dan_bulk_ingest_cli(self):
        from scripts.bulk_ingest_migration import run_bulk_ingest

        syn_budi = make_synthetic_nid("Budi Tanpa Nid")
        self.assertEqual(
            build_download_filename(syn_budi, "Budi Tanpa Nid", "Ahli K3 Umum"),
            "Budi_Tanpa_Nid_Ahli_K3_Umum.pdf",
        )
        self.assertEqual(
            build_standardized_pdf_filename(syn_budi, "Budi Tanpa Nid", "AK3-05", 2025),
            "Budi_Tanpa_Nid_AK3-05_2025.pdf",
        )

        t = self._tag
        budi_name = f"Budi Tanpa Nid {t}"
        citra_name = f"Citra Cli Non Nid {t}"

        # Impor sertifikat 2025 & 2022 + pelatihan untuk pegawai internal tanpa NID
        r_imp = _import_xlsx(
            self.staff,
            [
                ["-", budi_name, "", "", "SERTIFIKASI", "AK3-UMUM-05", f"BTN-{t}-2025", "Ahli K3 Umum", 2025, "2025-02-01"],
                ["-", budi_name, "", "", "SERTIFIKASI", "AK3-UMUM-05", f"BTN-{t}-2022", "Ahli K3 Umum", 2022, "2022-02-01"],
                ["-", budi_name, "", "", "PELATIHAN", "", f"BTN-PLT-{t}", "Pelatihan Turbin Gas", 2024, "2024-07-01"],
            ],
            STD_10_HEAD,
            mode="internal",
        )
        self.assertEqual(r_imp.status_code, 200, r_imp.text)
        self.assertEqual(r_imp.json()["inserted_count"], 2)
        self.assertEqual(r_imp.json()["renewed_count"], 1)

        pdf_bytes = _valid_pdf("NON_NID_PDF")

        # 1. Unggah sertifikat aktif tanpa prefix NON-NID ({Nama}_{Judul}.pdf)
        up1 = client.post(
            "/api/dokumen/unggah-berdasarkan-nama?mode=auto",
            headers=self.staff,
            files={"file": (f"Budi_Tanpa_Nid_{t}_Ahli_K3_Umum.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(up1.status_code, 200, up1.text)
        self.assertEqual(up1.json()["jenis"], "sertifikasi")
        self.assertEqual(up1.json()["tahun"], 2025)
        self.assertEqual(up1.json()["file_name"], f"Budi_Tanpa_Nid_{t}_Ahli_K3_Umum.pdf")

        # 2. Unggah arsip riwayat dengan akhiran tahun ({Nama}_{Judul}_{Tahun}.pdf)
        up2 = client.post(
            "/api/dokumen/unggah-berdasarkan-nama?mode=auto",
            headers=self.staff,
            files={"file": (f"Budi_Tanpa_Nid_{t}_Ahli_K3_Umum_2022.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(up2.status_code, 200, up2.text)
        self.assertEqual(up2.json()["jenis"], "riwayat")
        self.assertEqual(up2.json()["tahun"], 2022)

        # 3. Unggah pelatihan via prefix opsional NON-NID_{Nama}_{Judul}.pdf
        up3 = client.post(
            "/api/dokumen/unggah-berdasarkan-nama?mode=auto",
            headers=self.staff,
            files={"file": (f"NON-NID_Budi_Tanpa_Nid_{t}_Pelatihan_Turbin_Gas.pdf", pdf_bytes, "application/pdf")},
        )
        self.assertEqual(up3.status_code, 200, up3.text)
        self.assertEqual(up3.json()["jenis"], "pelatihan")

        # 4. Cek unduhan PDF memakai Content-Disposition tanpa prefix NON-NID-
        sid = up1.json()["id"]
        dl = client.get(f"/api/sertifikasi/{sid}/download-pdf?download=1", headers=self.staff)
        self.assertEqual(dl.status_code, 200)
        self.assertIn(f"Budi_Tanpa_Nid_{t}_Ahli_K3_Umum.pdf", dl.headers.get("content-disposition", ""))
        self.assertNotIn("NON-NID-", dl.headers.get("content-disposition", ""))

        # 5. CLI bulk_ingest_migration.py otomatis mendukung file tanpa NID
        r_cli_imp = _import_xlsx(
            self.staff,
            [["-", citra_name, "", "", "SERTIFIKASI", "AK3-UMUM-05", f"CC-{t}-2025", "K3 Listrik Dasar", 2025, "2025-04-01"]],
            STD_10_HEAD,
            mode="internal",
        )
        self.assertEqual(r_cli_imp.status_code, 200)
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            in_dir = root / "pdfs"
            in_dir.mkdir()
            (in_dir / f"Citra_Cli_Non_Nid_{t}_K3_Listrik_Dasar.pdf").write_bytes(pdf_bytes)
            summary = run_bulk_ingest(
                str(in_dir),
                mode="auto",
                manifest_jsonl=str(root / "ckpt.jsonl"),
                oversize_csv=str(root / "oversize.csv"),
                unmatched_csv=str(root / "unmatched.csv"),
                workers=1,
            )
            self.assertEqual(summary["ok"], 1, summary)
            self.assertEqual(summary["unmatched"], 0, summary)

    def test_04_email_reminder_skip_non_nid_dan_placeholder_invalid(self):
        from services.email_service import is_recipient_allowed, scan_reminder_candidates, send_test_email

        t = self._tag
        syn_mail = make_synthetic_nid(f"Dodi Tanpa Email {t}")
        exp_35_days = today_wib() + timedelta(days=35)
        terbit_date = exp_35_days.replace(year=exp_35_days.year - 3)
        r_imp = _import_xlsx(
            self.staff,
            [[
                "-", f"Dodi Tanpa Email {t}", "", "", "SERTIFIKASI", "SKT-KIT-01",
                f"DODI-{t}-H35", "K3 Reminder Skip", terbit_date.year, terbit_date.isoformat(),
            ]],
            STD_10_HEAD,
            mode="internal",
        )
        self.assertEqual(r_imp.status_code, 200, r_imp.text)

        self.assertFalse(is_recipient_allowed(make_synthetic_email(syn_mail)))
        scan = scan_reminder_candidates(schedule_mode="TDC_2X")
        cand_nids = {c["nid"] for c in scan["candidates"]}
        self.assertNotIn(syn_mail, cand_nids)

        test_mail = send_test_email(make_synthetic_email(syn_mail), tipe="H-30")
        self.assertFalse(test_mail["terkirim"])
        self.assertEqual(test_mail["mode"], "INVALID_EMAIL")

    def test_05_auth_dan_user_management_blokir_non_nid(self):
        syn = make_synthetic_nid("Eko Blokir Login")
        syn_email = make_synthetic_email(syn)

        r_login = client.post("/api/auth/login", json={"username_nid": syn, "password": "PasswordKuat123!"})
        self.assertEqual(r_login.status_code, 403, r_login.text)
        self.assertEqual(r_login.json()["detail"]["error_code"], "NON_NID_LOGIN_BLOCKED")

        r_req = client.post("/auth/request-account", json={
            "nid": syn, "fullname": "Eko Blokir Login", "email": "eko@plnnusantarapower.co.id", "password": "PasswordKuat123!",
        })
        self.assertEqual(r_req.status_code, 400, r_req.text)

        r_req_mail = client.post("/auth/request-account", json={
            "nid": "9988776A", "fullname": "Eko Email Invalid", "email": syn_email, "password": "PasswordKuat123!",
        })
        self.assertEqual(r_req_mail.status_code, 400, r_req_mail.text)

        r_create = client.post("/api/users", headers=self.admin, json={
            "nid": syn, "role": "viewer", "fullname": "Eko", "email": "eko@plnnusantarapower.co.id",
        })
        self.assertEqual(r_create.status_code, 400, r_create.text)

        r_save = client.post("/api/user/save", headers=self.admin, json={
            "nid": syn, "password": "PasswordKuat123!", "fullname": "Eko", "email": syn_email,
        })
        self.assertEqual(r_save.status_code, 400, r_save.text)

    def test_06_promosi_nid_resmi_dan_export_masking(self):
        t = self._tag
        fajar_name = f"Fajar Promosi {t}"
        nid_prom = f"9977{t}Z"
        fajar_email = f"fajar.{t.lower()}@plnnusantarapower.co.id"
        r_imp = _import_xlsx(
            self.staff,
            [["-", fajar_name, "", "", "SERTIFIKASI", "SKT-KIT-01", f"FP-{t}", "Uji Promosi NID", 2025, "2025-01-10"]],
            STD_10_HEAD,
            mode="internal",
        )
        self.assertEqual(r_imp.status_code, 200, r_imp.text)
        syn = r_imp.json()["rows"][0]["nid"]

        peg_list = client.get(f"/api/pegawai?search={syn}", headers=self.staff).json()["data"]
        self.assertEqual(len(peg_list), 1)
        pid = peg_list[0]["id_pegawai"]

        # Cek export Excel sebelum promosi: tampil '-' (tidak membocorkan NON-NID- / @no-email.invalid)
        exp_before = client.get("/api/export/excel?kategori=SERTIFIKASI", headers=self.staff)
        self.assertEqual(exp_before.status_code, 200)
        wb = load_workbook(io.BytesIO(exp_before.content))
        ws = wb["Rekap_Sertifikasi"]
        rows_fajar = [r for r in ws.iter_rows(values_only=True) if r[2] == fajar_name]
        self.assertEqual(len(rows_fajar), 1)
        self.assertEqual(str(rows_fajar[0][1]).lstrip("'"), "-")
        self.assertEqual(str(rows_fajar[0][4]).lstrip("'"), "-")
        self.assertNotIn("NON-NID", str(rows_fajar[0][1]))
        self.assertNotIn(".invalid", str(rows_fajar[0][4]))

        # Tolak upaya menurunkan ke NON-NID
        r_bad = client.put(f"/api/pegawai/{pid}", headers=self.staff, json={"nid": "NON-NID"})
        self.assertEqual(r_bad.status_code, 400)

        # Tolak promosi ke NID yang sudah dimiliki pegawai lain (409 + hint merge)
        r_dup = client.put(f"/api/pegawai/{pid}", headers=self.staff, json={"nid": "9510004D"})
        self.assertEqual(r_dup.status_code, 409)
        self.assertIn("merge-to", r_dup.json()["detail"])

        # Promosi ke NID resmi baru berhasil + audit PROMOSI_NID_PEGAWAI
        r_prom = client.put(
            f"/api/pegawai/{pid}",
            headers=self.staff,
            json={"nid": nid_prom, "email_korporat": fajar_email},
        )
        self.assertEqual(r_prom.status_code, 200, r_prom.text)
        self.assertEqual(r_prom.json()["data"]["nid"], nid_prom)

        db = SessionLocal()
        try:
            aud = db.query(AuditLog).filter(AuditLog.aksi == "PROMOSI_NID_PEGAWAI", AuditLog.entitas_id == nid_prom).first()
            self.assertIsNotNone(aud)
        finally:
            db.close()

    def test_07_merge_pegawai_non_nid_acid(self):
        t = self._tag
        nid_tgt = f"9988{t}M"
        gita_email = f"gita.{t.lower()}@plnnusantarapower.co.id"
        gita_src_name = f"Gita Tanpa Nid {t}"
        # Buat target resmi + 1 sertifikat aktif (2023) & 1 pelatihan (2024, tanpa PDF)
        r_tgt_imp = _import_xlsx(
            self.staff,
            [
                [nid_tgt, f"Gita Target Resmi {t}", gita_email, "JBT-KIT-01", "SERTIFIKASI", "SKT-KIT-01", f"GT-{t}-2023", "Sertifikat Turbin Merge", 2023, "2023-03-01"],
                [nid_tgt, f"Gita Target Resmi {t}", gita_email, "JBT-KIT-01", "SERTIFIKASI", "SKT-KIT-02", f"GT-{t}-SAME", "Sertifikat Sama Tahun", 2024, "2024-04-01"],
                [nid_tgt, f"Gita Target Resmi {t}", gita_email, "JBT-KIT-01", "PELATIHAN", "", f"GT-{t}-PLT", "Pelatihan Sama Merge", 2024, "2024-05-01"],
            ],
            STD_10_HEAD,
            mode="internal",
        )
        self.assertEqual(r_tgt_imp.status_code, 200, r_tgt_imp.text)

        # Buat sumber NON-NID dengan:
        # 1. Sertifikat lebih baru 2025 untuk 'Sertifikat Turbin Merge' (+ PDF) -> harus mempromosikan & mengarsipkan 2023 ke riwayat
        # 2. Sertifikat sama tahun 2024 'Sertifikat Sama Tahun' (+ PDF) -> harus mengisi PDF target tanpa duplikat
        # 3. Sertifikat unik 'Sertifikat Eksklusif Non-NID' (+ PDF) -> harus berpindah utuh
        # 4. Pelatihan sama 2024 (+ PDF) -> memperkaya PDF pelatihan target
        # 5. Pelatihan baru 2025 -> berpindah utuh
        r_src_imp = _import_xlsx(
            self.staff,
            [
                ["-", gita_src_name, "", "", "SERTIFIKASI", "SKT-KIT-01", f"GS-{t}-2025", "Sertifikat Turbin Merge", 2025, "2025-03-01"],
                ["-", gita_src_name, "", "", "SERTIFIKASI", "SKT-KIT-02", f"GS-{t}-SAME", "Sertifikat Sama Tahun", 2024, "2024-04-01"],
                ["-", gita_src_name, "", "", "SERTIFIKASI", "AK3-UMUM-05", f"GS-{t}-UNIK", "Sertifikat Eksklusif Non-NID", 2025, "2025-06-01"],
                ["-", gita_src_name, "", "", "PELATIHAN", "", f"GS-{t}-PLT1", "Pelatihan Sama Merge", 2024, "2024-05-01"],
                ["-", gita_src_name, "", "", "PELATIHAN", "", f"GS-{t}-PLT2", "Pelatihan Baru Non-NID", 2025, "2025-07-01"],
            ],
            STD_10_HEAD,
            mode="internal",
        )
        self.assertEqual(r_src_imp.status_code, 200, r_src_imp.text)
        syn_src = r_src_imp.json()["rows"][0]["nid"]

        pdf_bytes = _valid_pdf("MERGE_PDF")
        for fname in (
            f"Gita_Tanpa_Nid_{t}_Sertifikat_Turbin_Merge.pdf",
            f"Gita_Tanpa_Nid_{t}_Sertifikat_Sama_Tahun.pdf",
            f"Gita_Tanpa_Nid_{t}_Sertifikat_Eksklusif_Non-NID.pdf",
            f"Gita_Tanpa_Nid_{t}_Pelatihan_Sama_Merge.pdf",
        ):
            up = client.post(
                "/api/dokumen/unggah-berdasarkan-nama?mode=internal",
                headers=self.staff,
                files={"file": (fname, pdf_bytes, "application/pdf")},
            )
            self.assertEqual(up.status_code, 200, f"{fname}: {up.text}")

        id_src = client.get(f"/api/pegawai?search={syn_src}", headers=self.staff).json()["data"][0]["id_pegawai"]
        id_tgt = client.get(f"/api/pegawai?search={nid_tgt}", headers=self.staff).json()["data"][0]["id_pegawai"]

        # Guard: viewer ditolak 403, self-merge ditolak 400, sumber bukan NON-NID ditolak 400
        self.assertEqual(client.post(f"/api/pegawai/{id_src}/merge-to/{id_tgt}", headers=self.viewer).status_code, 403)
        self.assertEqual(client.post(f"/api/pegawai/{id_src}/merge-to/{id_src}", headers=self.staff).status_code, 400)
        self.assertEqual(client.post(f"/api/pegawai/{id_tgt}/merge-to/{id_src}", headers=self.staff).status_code, 400)

        # Eksekusi merge ACID
        res_merge = client.post(f"/api/pegawai/{id_src}/merge-to/{id_tgt}", headers=self.staff)
        self.assertEqual(res_merge.status_code, 200, res_merge.text)
        m_sum = res_merge.json()["summary"]
        self.assertTrue(m_sum["sumber_soft_deleted"])

        db = SessionLocal()
        try:
            src_row = db.query(Pegawai).filter(Pegawai.id_pegawai == id_src).first()
            self.assertIsNotNone(src_row)
            self.assertIsNotNone(src_row.deleted_at)
            self.assertEqual(src_row.status_aktif, 0)

            tgt_serts = db.query(Sertifikasi).filter(Sertifikasi.id_pegawai == id_tgt, Sertifikasi.deleted_at.is_(None)).all()
            by_title = {s.judul_sertifikasi: s for s in tgt_serts}
            self.assertIn("Sertifikat Turbin Merge", by_title)
            self.assertEqual(by_title["Sertifikat Turbin Merge"].tahun_sertifikasi, 2025)
            self.assertIsNotNone(by_title["Sertifikat Turbin Merge"].id_dokumen)
            self.assertEqual(by_title["Sertifikat Turbin Merge"].perpanjangan_ke, 1)

            riws = db.query(RiwayatSertifikasi).filter(
                RiwayatSertifikasi.id_sertifikasi_asal == by_title["Sertifikat Turbin Merge"].id_sertifikasi
            ).all()
            self.assertEqual(len(riws), 1)
            self.assertEqual(riws[0].tahun_sertifikasi_lama, 2023)

            self.assertIsNotNone(by_title["Sertifikat Sama Tahun"].id_dokumen)
            self.assertIn("Sertifikat Eksklusif Non-NID", by_title)
            self.assertIsNotNone(by_title["Sertifikat Eksklusif Non-NID"].id_dokumen)

            tgt_pels = db.query(Pelatihan).filter(Pelatihan.id_pegawai == id_tgt, Pelatihan.deleted_at.is_(None)).all()
            pel_titles = {p.judul_pelatihan: p for p in tgt_pels}
            self.assertIn("Pelatihan Sama Merge", pel_titles)
            self.assertIsNotNone(pel_titles["Pelatihan Sama Merge"].id_dokumen)
            self.assertIn("Pelatihan Baru Non-NID", pel_titles)

            # Seluruh dokumen berpindah ke id_pegawai target
            leftover_docs = db.query(Dokumen).filter(Dokumen.id_pegawai == id_src).count()
            self.assertEqual(leftover_docs, 0)

            aud = db.query(AuditLog).filter(AuditLog.aksi == "MERGE_PEGAWAI", AuditLog.entitas_id == nid_tgt).first()
            self.assertIsNotNone(aud)
        finally:
            db.close()


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=2).result
    sys.exit(0 if result.wasSuccessful() else 1)
