"""Hermetic tests for Bulk Import Data Pegawai (.xls BIFF8 / .xlsx / .csv), template download & certificate matching."""

import io
import os
import struct
import sys
import unittest
from datetime import date

import openpyxl

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import tests._isolated_env as _iso  # noqa: E402, F401
from fastapi.testclient import TestClient  # noqa: E402

from config.database import SessionLocal, ensure_tables_and_seed  # noqa: E402
from main import app  # noqa: E402
from models import (  # noqa: E402
    AuditLog,
    Dokumen,
    KodeJabatan,
    MasterJenisSertifikasi,
    Pegawai,
    Pelatihan,
    Sertifikasi,
    User,
)
from services.auth_service import hash_password  # noqa: E402
from services.nid_utils import is_placeholder_email, make_synthetic_email, make_synthetic_nid  # noqa: E402
from services.pegawai_import_service import (  # noqa: E402
    PEGAWAI_TEMPLATE_HEADERS,
    read_pegawai_import_rows,
)


def _make_xlsx_bytes(headers, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(list(headers))
    for r in rows:
        ws.append(list(r))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _make_minimal_biff8_xls(sheet_name: str, rows: list[list[str]]) -> bytes:
    """Build a valid minimal OLE2 Compound Document containing a BIFF8 Workbook stream."""
    def rec(rt: int, payload: bytes) -> bytes:
        return struct.pack("<HH", rt, len(payload)) + payload

    def biff_str(s: str, len_bytes: int = 2) -> bytes:
        enc = s.encode("cp1252", errors="replace")
        if len_bytes == 1:
            return struct.pack("<BB", len(enc), 0) + enc
        return struct.pack("<HB", len(enc), 0) + enc

    # Build sheet records first
    sheet_bof = rec(0x0809, struct.pack("<HHHHII", 0x0600, 0x0010, 0, 0, 0, 0))
    cell_recs = bytearray()
    for r_idx, row in enumerate(rows):
        for c_idx, val in enumerate(row):
            if val is None or val == "":
                continue
            s_val = str(val)
            cell_recs.extend(rec(0x0204, struct.pack("<HHH", r_idx, c_idx, 0) + biff_str(s_val, 2)))
    sheet_stream = sheet_bof + bytes(cell_recs) + rec(0x000A, b"")

    # Globals stream (BOF + CODEPAGE + BOUNDSHEET + EOF)
    glob_bof = rec(0x0809, struct.pack("<HHHHII", 0x0600, 0x0005, 0, 0, 0, 0))
    codepage = rec(0x0042, struct.pack("<H", 1252))
    eof = rec(0x000A, b"")
    bs_placeholder = rec(0x0085, struct.pack("<IH", 0, 0) + biff_str(sheet_name, 1))
    sheet_offset = len(glob_bof) + len(codepage) + len(bs_placeholder) + len(eof)
    boundsheet = rec(0x0085, struct.pack("<IH", sheet_offset, 0) + biff_str(sheet_name, 1))
    wb_stream = glob_bof + codepage + boundsheet + eof + sheet_stream

    # Pad workbook stream to >= 4096 bytes so it uses regular FAT sectors directly
    if len(wb_stream) < 4096:
        wb_stream += b"\x00" * (4096 - len(wb_stream))

    sec_size = 512
    wb_secs = (len(wb_stream) + sec_size - 1) // sec_size
    wb_padded = wb_stream + b"\x00" * (wb_secs * sec_size - len(wb_stream))

    # Sector layout:
    # 0..wb_secs-1 : Workbook stream
    # wb_secs      : Directory sector
    # wb_secs+1    : FAT sector
    dir_sec = wb_secs
    fat_sec = wb_secs + 1
    total_secs = fat_sec + 1

    def dir_entry(name: str, etype: int, start_sec: int, size: int, child: int = 0xFFFFFFFF) -> bytes:
        ent = bytearray(128)
        if name:
            nb = (name + "\x00").encode("utf-16le")
            ent[: len(nb)] = nb
            struct.pack_into("<H", ent, 64, len(nb))
        ent[66] = etype
        ent[67] = 1  # black
        struct.pack_into("<III", ent, 68, 0xFFFFFFFF, 0xFFFFFFFF, child)
        struct.pack_into("<II", ent, 116, start_sec, size)
        return bytes(ent)

    directory = (
        dir_entry("Root Entry", 5, 0xFFFFFFFE, 0, child=1)
        + dir_entry("Workbook", 2, 0, len(wb_stream), child=0xFFFFFFFF)
        + dir_entry("", 0, 0, 0, child=0xFFFFFFFF)
        + dir_entry("", 0, 0, 0, child=0xFFFFFFFF)
    )

    fat = [0xFFFFFFFF] * 128
    for i in range(wb_secs - 1):
        fat[i] = i + 1
    fat[wb_secs - 1] = 0xFFFFFFFE
    fat[dir_sec] = 0xFFFFFFFE
    fat[fat_sec] = 0xFFFFFFFD  # FATSECT
    fat_bytes = struct.pack("<128I", *fat)

    header = bytearray(512)
    header[:8] = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
    struct.pack_into("<HHHHHH", header, 24, 0x003E, 0x0003, 0xFFFE, 9, 6, 0)
    struct.pack_into("<II", header, 44, 1, dir_sec)
    struct.pack_into("<IIIII", header, 56, 4096, 0xFFFFFFFE, 0, 0xFFFFFFFE, 0)
    difat = [fat_sec] + [0xFFFFFFFF] * 108
    struct.pack_into("<109I", header, 76, *difat)

    assert total_secs <= 128
    return bytes(header) + wb_padded + directory + fat_bytes


class TestPegawaiBulkImport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ensure_tables_and_seed()
        cls.client = TestClient(app)

        db = SessionLocal()
        try:
            jab = db.query(KodeJabatan).filter(KodeJabatan.kode_jabatan == "PIMP-TEST-01").first()
            if not jab:
                jab = KodeJabatan(
                    kode_jabatan="PIMP-TEST-01",
                    nama_jabatan="Teknisi Awal",
                    divisi_unit="UP Lama",
                    level_struktural="Staf",
                )
                db.add(jab)
                db.flush()
            cls.jab_id = jab.id_jabatan

            mj = db.query(MasterJenisSertifikasi).filter(MasterJenisSertifikasi.kode_sertifikasi == "PIMP-SERT-01").first()
            if not mj:
                mj = MasterJenisSertifikasi(
                    kode_sertifikasi="PIMP-SERT-01",
                    nama_sertifikasi="Sertifikasi Uji Bulk Pegawai",
                    masa_berlaku_tahun=3,
                    lembaga_penerbit="ESDM",
                    kategori_bidang="Teknik",
                )
                db.add(mj)
                db.flush()
            cls.mj_id = mj.id_jenis_sertifikasi

            def _ensure_user(nid, nama, email, role, unit="UP Gresik"):
                p = db.query(Pegawai).filter(Pegawai.nid == nid).first()
                if not p:
                    p = Pegawai(
                        nid=nid,
                        nama_lengkap=nama,
                        id_jabatan=cls.jab_id,
                        email_korporat=email,
                        unit_kerja=unit,
                        status_aktif=1,
                    )
                    db.add(p)
                    db.flush()
                u = db.query(User).filter(User.username_nid == nid).first()
                if not u:
                    u = User(
                        id_pegawai=p.id_pegawai,
                        username_nid=nid,
                        password_hash=hash_password("PegImp#2026"),
                        role=role,
                        is_active=1,
                    )
                    db.add(u)
                    db.flush()
                else:
                    u.role = role
                    u.password_hash = hash_password("PegImp#2026")
                    u.is_active = 1
                    u.deleted_at = None
                return p

            _ensure_user("7701001A", "Admin Import Peg", "admin.pimp@plnnps.test", "admin")
            _ensure_user("7701002S", "Staff Import Peg", "staff.pimp@plnnps.test", "staff")
            _ensure_user("7701003M", "Mgmt Import Peg", "mgmt.pimp@plnnps.test", "manajemen")
            _ensure_user("7701004V", "Viewer Import Peg", "viewer.pimp@plnnps.test", "viewer")
            _ensure_user("7701005W", "ViewerAll Import Peg", "vall.pimp@plnnps.test", "viewer_all")

            # Existing pegawai whose data will be overwritten in-place while preserving email & cert/training links
            cls.existing_nid = "7702001K"
            p_exist = db.query(Pegawai).filter(Pegawai.nid == cls.existing_nid).first()
            if not p_exist:
                p_exist = Pegawai(
                    nid=cls.existing_nid,
                    nama_lengkap="Agus Pratama Lama",
                    id_jabatan=cls.jab_id,
                    email_korporat="agus.pratama@plnnps.test",
                    unit_kerja="UP Gresik",
                    status_aktif=1,
                )
                db.add(p_exist)
                db.flush()
                db.add(Sertifikasi(
                    id_pegawai=p_exist.id_pegawai,
                    id_jenis_sertifikasi=cls.mj_id,
                    nomor_sertifikat="PIMP-CERT-001",
                    judul_sertifikasi="Sertifikasi Turbin Uji Bulk Pegawai",
                    tahun_sertifikasi=2025,
                    tgl_terbit=date(2025, 3, 1),
                    tgl_expired=date(2028, 3, 1),
                    status_masa_berlaku="AKTIF",
                ))
                db.add(Pelatihan(
                    id_pegawai=p_exist.id_pegawai,
                    judul_pelatihan="Pelatihan Boiler Uji Bulk Pegawai",
                    penyelenggara="TDC",
                    tahun_pelaksanaan=2025,
                ))
            cls.existing_peg_id = p_exist.id_pegawai

            # Unique NON-NID pegawai (should auto-merge into official NID 7703001Z)
            nn_unique_nama = "Hendra Wijaya Unik"
            nn_unique_nid = make_synthetic_nid(nn_unique_nama)
            p_nn1 = db.query(Pegawai).filter(Pegawai.nid == nn_unique_nid).first()
            if not p_nn1:
                p_nn1 = Pegawai(
                    nid=nn_unique_nid,
                    nama_lengkap=nn_unique_nama,
                    id_jabatan=cls.jab_id,
                    email_korporat=make_synthetic_email(nn_unique_nid),
                    unit_kerja="Belum Ditentukan",
                    status_aktif=1,
                )
                db.add(p_nn1)
                db.flush()
                doc = Dokumen(
                    id_pegawai=p_nn1.id_pegawai,
                    kategori="sertifikasi",
                    ref_id=1,
                    file_name="hendra.pdf",
                    mime_type="application/pdf",
                    ukuran_asli=10,
                    ukuran=10,
                    sha256="a" * 64,
                    isi=b"%PDF-1.4\n%%EOF",
                )
                db.add(doc)
                db.flush()
                db.add(Sertifikasi(
                    id_pegawai=p_nn1.id_pegawai,
                    id_jenis_sertifikasi=cls.mj_id,
                    nomor_sertifikat="PIMP-NN-001",
                    judul_sertifikasi="Sertifikat NON-NID Unik",
                    tahun_sertifikasi=2024,
                    tgl_terbit=date(2024, 5, 1),
                    tgl_expired=date(2027, 5, 1),
                    status_masa_berlaku="AKTIF",
                    id_dokumen=doc.id_dokumen,
                ))
                db.add(Pelatihan(
                    id_pegawai=p_nn1.id_pegawai,
                    judul_pelatihan="Pelatihan NON-NID Unik",
                    penyelenggara="TDC",
                    tahun_pelaksanaan=2024,
                ))
            cls.nn_unique_nid = nn_unique_nid
            cls.nn_unique_peg_id = p_nn1.id_pegawai

            # Homonym NON-NID pegawai (name appears twice in import file -> MUST NOT auto-merge)
            nn_hom_nama = "Rudi Santoso Kembar"
            nn_hom_nid = make_synthetic_nid(nn_hom_nama)
            p_nn2 = db.query(Pegawai).filter(Pegawai.nid == nn_hom_nid).first()
            if not p_nn2:
                p_nn2 = Pegawai(
                    nid=nn_hom_nid,
                    nama_lengkap=nn_hom_nama,
                    id_jabatan=cls.jab_id,
                    email_korporat=make_synthetic_email(nn_hom_nid),
                    unit_kerja="Belum Ditentukan",
                    status_aktif=1,
                )
                db.add(p_nn2)
                db.flush()
            cls.nn_hom_nid = nn_hom_nid

            db.commit()
        finally:
            db.close()

        cls.admin_hdr = cls._login("7701001A")
        cls.staff_hdr = cls._login("7701002S")
        cls.mgmt_hdr = cls._login("7701003M")
        cls.viewer_hdr = cls._login("7701004V")
        cls.vall_hdr = cls._login("7701005W")

    @classmethod
    def _login(cls, nid):
        r = cls.client.post("/api/auth/login", json={"username_nid": nid, "password": "PegImp#2026"})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    def test_01_download_pegawai_template_structure_and_rbac(self):
        for hdr in (self.mgmt_hdr, self.viewer_hdr, self.vall_hdr):
            r_deny = self.client.get("/api/pegawai/import/template", headers=hdr)
            self.assertEqual(r_deny.status_code, 403)

        r_unauth = self.client.get("/api/pegawai/import/template")
        self.assertEqual(r_unauth.status_code, 401)

        for hdr in (self.admin_hdr, self.staff_hdr):
            r = self.client.get("/api/pegawai/import/template", headers=hdr)
            self.assertEqual(r.status_code, 200)
            self.assertIn("Template_Bulk_Import_Pegawai_TDC.xlsx", r.headers.get("content-disposition", ""))
            wb = openpyxl.load_workbook(io.BytesIO(r.content), data_only=True)
            self.assertIn("Data_Pegawai", wb.sheetnames)
            self.assertIn("Petunjuk", wb.sheetnames)
            ws = wb["Data_Pegawai"]
            header_row = [c.value for c in next(ws.iter_rows(min_row=1, max_row=1))]
            self.assertEqual(header_row, list(PEGAWAI_TEMPLATE_HEADERS))
            wb.close()

    def test_02_biff8_xls_dry_run_commit_overwrite_and_cert_matching(self):
        # 16 headers mirroring pegawai.xls exactly (including duplicate JABATAN at col 11)
        peg_xls_headers = [
            "NID", "NAMA", "DIREKTORAT", "UNIT", "SUBDIREKTORAT", "JABATAN",
            "TANGGAL LAHIR", "JENIS KELAMIN", "JENJANG PENDIDIKAN", "JURUSAN",
            "STATUS KARYAWAN", "JABATAN", "AKHIR KONTRAK", "LOKASI UNIT", "BIDANG", "ALAMAT",
        ]
        xls_rows = [
            peg_xls_headers,
            # Invalid NID like row 2 in real pegawai.xls -> ERROR without blocking valid rows
            ["asdl;kashdiuhnb", "Yogi Pragindo Uji", "AUDIT", "PT PLN NPS PLTU AMURANG", "", "KOMITE AUDIT", "", "", "", "", "", "", "", "", "", ""],
            # Existing pegawai -> TIMPA in-place, email preserved, cert/training matched!
            [self.existing_nid, "Agus Pratama Baru", "PEMASARAN DAN OPERASI", "PT PLN NPS PLTU PAITON", "O&M", "SPV OPERASI BARU", "", "MALE", "S1", "", "", "", "", "", "OPERASI", ""],
            # New pegawai with blank UNIT -> fallback "Belum Ditentukan" + placeholder email
            ["7702002B", "Dewi Lestari Baru", "SDM", "", "HC", "OFFICER HC", "", "FEMALE", "S1", "", "", "", "", "", "HC", ""],
            # Resign pegawai -> status_aktif = 0
            ["7702003R", "Eko Resign", "OPERASI", "KARYAWAN RESIGN", "O&M", "OPERATOR", "", "MALE", "", "", "", "", "", "", "", ""],
            # Intra-file duplicate (row below wins)
            ["7702004D", "Fajar Dup Lama", "OPERASI", "UNIT A", "O&M", "OP A", "", "MALE", "", "", "", "", "", "", "", ""],
            ["7702004D", "Fajar Dup Baru", "OPERASI", "UNIT B", "O&M", "OP B", "", "MALE", "", "", "", "", "", "", "", ""],
        ]
        xls_bytes = _make_minimal_biff8_xls("Report", xls_rows)

        # Dry-run preview
        r_prev = self.client.post(
            "/api/pegawai/import/preview?merge_non_nid=false",
            headers=self.admin_hdr,
            files={"file": ("pegawai.xls", xls_bytes, "application/vnd.ms-excel")},
        )
        self.assertEqual(r_prev.status_code, 200, r_prev.text)
        pj = r_prev.json()
        self.assertTrue(pj["dry_run"])
        self.assertEqual(pj["detected_format"], "xls")
        self.assertEqual(pj["error_count"], 1)
        self.assertEqual(pj["overwritten_count"], 1)
        self.assertEqual(pj["inserted_count"], 3)
        self.assertEqual(pj["intra_file_duplicates_count"], 1)
        self.assertEqual(pj["matched_certificates_count"], 1)
        self.assertEqual(pj["matched_trainings_count"], 1)

        # Ensure dry-run did NOT modify DB
        db = SessionLocal()
        try:
            p_chk = db.query(Pegawai).filter(Pegawai.nid == self.existing_nid).first()
            self.assertEqual(p_chk.unit_kerja, "UP Gresik")
            self.assertIsNone(db.query(Pegawai).filter(Pegawai.nid == "7702002B").first())
        finally:
            db.close()

        # Commit import
        r_com = self.client.post(
            "/api/pegawai/import?dry_run=false&merge_non_nid=false",
            headers=self.admin_hdr,
            files={"file": ("pegawai.xls", xls_bytes, "application/vnd.ms-excel")},
        )
        self.assertEqual(r_com.status_code, 200, r_com.text)
        cj = r_com.json()
        self.assertFalse(cj["dry_run"])
        self.assertEqual(cj["inserted_count"], 3)
        self.assertEqual(cj["overwritten_count"], 1)

        # Verify DB state & FK certificate/training propagation
        db = SessionLocal()
        try:
            p_ex = db.query(Pegawai).filter(Pegawai.nid == self.existing_nid).first()
            self.assertEqual(p_ex.id_pegawai, self.existing_peg_id)  # in-place!
            self.assertEqual(p_ex.nama_lengkap, "Agus Pratama Baru")
            self.assertEqual(p_ex.unit_kerja, "PT PLN NPS PLTU PAITON")
            self.assertEqual(p_ex.jabatan.nama_jabatan, "SPV OPERASI BARU")  # duplicate empty col 11 did NOT clobber col 5
            self.assertEqual(p_ex.email_korporat, "agus.pratama@plnnps.test")  # existing email preserved!

            p_blank = db.query(Pegawai).filter(Pegawai.nid == "7702002B").first()
            self.assertIsNotNone(p_blank)
            self.assertEqual(p_blank.unit_kerja, "Belum Ditentukan")
            self.assertEqual(p_blank.email_korporat, "7702002B@pln-npservices.com")

            p_resign = db.query(Pegawai).filter(Pegawai.nid == "7702003R").first()
            self.assertIsNotNone(p_resign)
            self.assertEqual(p_resign.status_aktif, 0)

            p_dup = db.query(Pegawai).filter(Pegawai.nid == "7702004D").first()
            self.assertEqual(p_dup.nama_lengkap, "Fajar Dup Baru")
            self.assertEqual(p_dup.unit_kerja, "UNIT B")

            audit = db.query(AuditLog).filter(AuditLog.aksi == "BULK_IMPORT_PEGAWAI").order_by(AuditLog.id_audit.desc()).first()
            self.assertIsNotNone(audit)
        finally:
            db.close()

        # Verify certificates API reflects updated unit_kerja & jabatan automatically
        r_cert = self.client.get(f"/api/sertifikasi?nid={self.existing_nid}", headers=self.admin_hdr)
        self.assertEqual(r_cert.status_code, 200)
        cdata = r_cert.json()["data"]
        self.assertTrue(len(cdata) >= 1)
        self.assertEqual(cdata[0]["unit_kerja"], "PT PLN NPS PLTU PAITON")
        self.assertEqual(cdata[0]["jabatan"], "SPV OPERASI BARU")

        # Verify read-only parse of real host pegawai.xls if present (ZERO DB writes!)
        real_xls = "/home/dapp/Projects/cert_slicer/pegawai.xls"
        if os.path.exists(real_xls):
            with open(real_xls, "rb") as fh:
                real_rows, real_meta = read_pegawai_import_rows(fh.read(), "pegawai.xls")
            self.assertEqual(real_meta["detected_format"], "xls")
            self.assertEqual(len(real_rows), 10483)

    def test_03_auto_merge_non_nid_one_to_one_and_homonym_guard(self):
        xlsx = _make_xlsx_bytes(
            ["NID", "NAMA", "UNIT", "JABATAN", "EMAIL"],
            [
                # Unique match -> auto-merged from NON-NID
                ["7703001Z", "Hendra Wijaya Unik", "PT PLN NPS PLTU REMBANG", "ENGINEER", "hendra.unik@plnnps.test"],
                # Two distinct NIDs with same name matching 1 NON-NID -> MUST NOT auto-merge
                ["7703002A", "Rudi Santoso Kembar", "UNIT 1", "OP 1", ""],
                ["7703003B", "Rudi Santoso Kembar", "UNIT 2", "OP 2", ""],
            ],
        )
        r = self.client.post(
            "/api/pegawai/import?dry_run=false&merge_non_nid=true",
            headers=self.admin_hdr,
            files={"file": ("merge_test.xlsx", xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(r.status_code, 200, r.text)
        res = r.json()
        self.assertEqual(res["merged_non_nid_count"], 1)
        self.assertEqual(len(res["homonym_non_nid_warnings"]), 1)
        self.assertIn("Rudi Santoso Kembar", res["homonym_non_nid_warnings"][0])

        db = SessionLocal()
        try:
            p_off = db.query(Pegawai).filter(Pegawai.nid == "7703001Z").first()
            p_old = db.query(Pegawai).filter(Pegawai.id_pegawai == self.nn_unique_peg_id).first()
            p_hom = db.query(Pegawai).filter(Pegawai.nid == self.nn_hom_nid).first()
            self.assertIsNotNone(p_off)
            self.assertIsNotNone(p_old.deleted_at)  # soft-deleted
            self.assertIsNone(p_hom.deleted_at)    # homonym NOT merged!

            moved_certs = db.query(Sertifikasi).filter(Sertifikasi.id_pegawai == p_off.id_pegawai, Sertifikasi.deleted_at.is_(None)).all()
            moved_pels = db.query(Pelatihan).filter(Pelatihan.id_pegawai == p_off.id_pegawai, Pelatihan.deleted_at.is_(None)).all()
            moved_docs = db.query(Dokumen).filter(Dokumen.id_pegawai == p_off.id_pegawai).all()
            self.assertEqual(len(moved_certs), 1)
            self.assertEqual(len(moved_pels), 1)
            self.assertEqual(len(moved_docs), 1)
        finally:
            db.close()

    def test_04_csv_import_and_security_guards(self):
        csv_bytes = "NID;NAMA;UNIT;JABATAN;EMAIL\n7704001C;Sari CSV;UP BRANTAS;ANALIS;sari.csv@plnnps.test\n".encode("utf-8")
        r_csv = self.client.post(
            "/api/pegawai/import?dry_run=false&merge_non_nid=false",
            headers=self.staff_hdr,
            files={"file": ("pegawai.csv", csv_bytes, "text/csv")},
        )
        self.assertEqual(r_csv.status_code, 200, r_csv.text)
        self.assertEqual(r_csv.json()["detected_format"], "csv")
        self.assertEqual(r_csv.json()["inserted_count"], 1)

        # Viewer denied
        r_deny = self.client.post(
            "/api/pegawai/import/preview",
            headers=self.viewer_hdr,
            files={"file": ("pegawai.csv", csv_bytes, "text/csv")},
        )
        self.assertEqual(r_deny.status_code, 403)

        # Spoofed magic bytes rejected with 400
        r_spoof = self.client.post(
            "/api/pegawai/import/preview",
            headers=self.admin_hdr,
            files={"file": ("fake.xls", b"%PDF-1.7\nnot spreadsheet", "application/vnd.ms-excel")},
        )
        self.assertEqual(r_spoof.status_code, 400)

        # >15 MB rejected with 413 on /api/pegawai/import
        big_16mb = b"%PDF-1.4\n" + (b"0" * (16 * 1024 * 1024))
        r_big = self.client.post(
            "/api/pegawai/import",
            headers=self.admin_hdr,
            files={"file": ("big.xlsx", big_16mb, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(r_big.status_code, 413)

        # Existing /api/pegawai/sync-ellipse STILL enforces 4 MB cap (5 MB -> 413)
        big_5mb = b"%PDF-1.4\n" + (b"0" * (5 * 1024 * 1024))
        r_ell = self.client.post(
            "/api/pegawai/sync-ellipse",
            headers=self.admin_hdr,
            files={"file": ("big.xlsx", big_5mb, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        self.assertEqual(r_ell.status_code, 413)


if __name__ == "__main__":
    unittest.main()
