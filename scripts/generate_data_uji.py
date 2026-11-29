# ============================================================================
# KATEGORI        : SCRIPTS - GENERATOR DATA UJI EXCEL & PDF
# FUNGSI          : Menghasilkan 23 skenario spreadsheet Excel/CSV uji, PDF scan
#                   dummy berbasis Pillow/PyMuPDF, dan paket demo presentasi.
# CARI            : [CARI: data uji, generate_data_uji, skenario import excel, pdf dummy]
# TITIK UBAH UTAMA: Gen, make_pdf, build, build_demo_mas_risanto, main
# ============================================================================

"""
Generator DATA UJI — Sistem Monitoring Sertifikasi PLN NPS TDC
==============================================================
Membuat 23 berkas import (Excel/CSV) yang mencakup seluruh skenario + PDF contoh bernama
{NID}_{Nama}_{Judul}.pdf, ke folder data_uji/.

Tanggal dihitung RELATIF terhadap "hari acuan" (default: hari ini WIB) supaya skenario
H-7 / H-30 / H-60 / expired tetap tepat. Jalankan ulang tepat sebelum mengimpor:

    python scripts/generate_data_uji.py                 # acuan = hari ini
    python scripts/generate_data_uji.py --acuan 2026-10-20
    python scripts/generate_data_uji.py --tanpa-pdf     # hanya Excel

Semua email pegawai uji memakai domain placeholder aman (`@example.invalid`) secara default
atau dapat di-override via env `UJI_EMAIL_DAFA` / `UJI_EMAIL_FAWAZ` / `UJI_EMAIL_THEO`.
"""

import argparse
import csv
import io
import os
import random
import sys
from datetime import date, datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from openpyxl import Workbook  # noqa: E402
from openpyxl.styles import Alignment, Font, PatternFill  # noqa: E402

from services.pdf_storage_service import build_download_filename  # noqa: E402

EMAIL_TIM = {
    "dafa": os.getenv("UJI_EMAIL_DAFA", "dafa.uji@example.invalid"),
    "fawaz": os.getenv("UJI_EMAIL_FAWAZ", "fawaz.uji@example.invalid"),
    "theo": os.getenv("UJI_EMAIL_THEO", "theo.uji@example.invalid"),
}


def _team_email(key: str, tag: str = "") -> str:
    base = EMAIL_TIM[key]
    if not tag:
        return base
    local, dom = base.split("@", 1)
    return f"{local}+{tag}@{dom}"
HEAD = ["NID", "Nama_Pegawai", "Email_Korporat", "Kode_Jabatan", "Kategori_Data", "Kode_Sertifikasi",
        "Nomor_Sertifikat", "Judul_Sertifikasi_Atau_Pelatihan", "Tahun", "Tanggal_Terbit_Atau_Mulai", "Unit_Kerja"]
# Master yang sudah ada di Neon produksi (seed awal). Ubah bila kode di produksi berbeda.
MASTER = {
    "SKT-KIT-01": (3, "Sertifikasi Kompetensi Pemeliharaan Turbin Uap Level 3"),
    "SKT-KIT-02": (3, "Sertifikasi Kompetensi Pengoperasian Generator Pembangkit"),
    "AK3-UMUM-05": (5, "Ahli K3 Umum & Keselamatan Ketenagalistrikan"),
    "SKK-KON-05": (5, "Sertifikat Kompetensi Kerja Konstruksi Ketenagalistrikan"),
}
JABATAN = ["JBT-KIT-01", "JBT-TDC-02", "JBT-TDC-01", "JBT-MGT-01"]
UNIT = ["UP Gresik", "UP Paiton", "UP Muara Karang", "UP Brantas", "UP Grati", "Divisi TDC Pusat"]
NAMA_DEPAN = ["Agus", "Bayu", "Citra", "Dewi", "Eko", "Fitri", "Gilang", "Hana", "Indra", "Joko", "Kartika", "Lukman",
              "Maya", "Nanda", "Oki", "Putri", "Rizky", "Sari", "Teguh", "Umi", "Vina", "Wahyu", "Yusuf", "Zahra"]
NAMA_BELAKANG = ["Pratama", "Saputra", "Lestari", "Wijaya", "Nugroho", "Rahmawati", "Hidayat", "Kusuma", "Santoso",
                 "Permata", "Setiawan", "Maharani", "Firmansyah", "Anggraini", "Siregar", "Nasution"]
PELATIHAN = ["Refreshment K3 Ketenagalistrikan", "Pelatihan Operasi Boiler PLTU", "Pelatihan Proteksi Sistem Tenaga",
             "Leadership Supervisor Pembangkit", "Pelatihan Predictive Maintenance", "Pelatihan Pemadam Kebakaran Dasar",
             "Pelatihan Pengelolaan Limbah B3", "Pelatihan SCADA Pembangkit"]


# Generator data pegawai dan baris sertifikasi/pelatihan acak berbasis tanggal acuan relatif
class Gen:
    def __init__(self, acuan: date, seed: int = 2026):
        self.acuan = acuan
        self.rnd = random.Random(seed)
        self.seq = 0
        self.used_names = set()
        self.registry = {}   # nid -> (nama, email, jabatan, unit)
        self.pdf_targets = []  # (nid, nama, judul, kategori, gaya)

    def person(self, inbox: str, tag: str):
        self.seq += 1
        while True:
            nama = f"{self.rnd.choice(NAMA_DEPAN)} {self.rnd.choice(NAMA_BELAKANG)}"
            if nama not in self.used_names:
                self.used_names.add(nama)
                break
        nid = f"99{self.seq:04d}{chr(65 + self.seq % 26)}"
        local, dom = EMAIL_TIM[inbox].split("@")
        email = f"{local}+{tag}{self.seq}@{dom}"
        p = (nid, nama, email, self.rnd.choice(JABATAN), self.rnd.choice(UNIT))
        self.registry[nid] = p
        return p

    def terbit_for(self, sisa_hari: int, masa: int) -> date:
        exp = self.acuan + timedelta(days=sisa_hari)
        try:
            return exp.replace(year=exp.year - masa)
        except ValueError:
            return exp.replace(year=exp.year - masa, day=28)

    def sert_row(self, p, kode, sisa_hari, judul=None, nomor=None, pdf=None):
        masa, nama_master = MASTER[kode]
        terbit = self.terbit_for(sisa_hari, masa)
        judul = judul or nama_master
        nomor = nomor or f"No. {self.rnd.randint(100, 999)}/{kode}/{terbit.year}"
        if pdf:
            self.pdf_targets.append((p[0], p[1], judul, "sertifikasi", pdf, nomor, terbit, masa))
        return [p[0], p[1], p[2], p[3], "SERTIFIKASI", kode, nomor, judul, terbit.year, terbit.isoformat(), p[4]]

    def pel_row(self, p, judul, hari_lalu, pdf=None):
        mulai = self.acuan - timedelta(days=hari_lalu)
        if pdf:
            self.pdf_targets.append((p[0], p[1], judul, "pelatihan", pdf, f"PLT/{mulai.year}/{self.rnd.randint(10, 99)}", mulai, 0))
        return [p[0], p[1], p[2], p[3], "PELATIHAN", "", f"PLT-{mulai.year}-{self.rnd.randint(100, 999)}", judul,
                mulai.year, mulai.isoformat(), p[4]]


def save_xlsx(path, rows, head=HEAD, note=None):
    wb = Workbook()
    ws = wb.active
    ws.title = "Data_Import"
    ws.append(head)
    fill = PatternFill(start_color="003366", end_color="003366", fill_type="solid")
    for i in range(1, len(head) + 1):
        c = ws.cell(row=1, column=i)
        c.fill, c.font, c.alignment = fill, Font(bold=True, color="FFFFFF"), Alignment(horizontal="center")
    for r in rows:
        ws.append(r)
    for col, w in zip("ABCDEFGHIJKLM", (12, 24, 36, 14, 14, 14, 26, 52, 8, 14, 18, 14, 14)):
        ws.column_dimensions[col].width = w
    if note:
        ws2 = wb.create_sheet("Keterangan")
        for line in note:
            ws2.append([line])
        ws2.column_dimensions["A"].width = 120
    wb.save(path)


# ------------------------------------------------------------------------------------------------
# PDF contoh: sertifikat ber-"scan" (gambar besar, menguji kompresi) atau PDF digital kecil
# ------------------------------------------------------------------------------------------------
def make_certificate_image(nama, nid, judul, nomor, terbit, masa, kategori, rnd, dpi=200, landscape=True):
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    w_in, h_in = (11.69, 8.27) if landscape else (8.27, 11.69)
    W, H = int(w_in * dpi), int(h_in * dpi)
    img = Image.new("RGB", (W, H), (252, 250, 243))
    d = ImageDraw.Draw(img)
    for _ in range(int(W * H / 60)):  # tekstur kertas hasil scan
        x, y = rnd.randrange(W), rnd.randrange(H)
        c = rnd.randint(215, 250)
        d.point((x, y), (c, c - 2, c - 8))

    def font(size, bold=False):
        names = ["DejaVuSerif-Bold.ttf" if bold else "DejaVuSerif.ttf", "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"]
        for n in names:
            for base in ("/usr/share/fonts/truetype/dejavu/", "C:/Windows/Fonts/"):
                try:
                    return ImageFont.truetype(base + n, size)
                except OSError:
                    continue
        return ImageFont.load_default()

    s = dpi / 100
    m = int(40 * s)
    d.rectangle([m, m, W - m, H - m], outline=(0, 51, 102), width=int(9 * s))
    d.rectangle([m + int(14 * s), m + int(14 * s), W - m - int(14 * s), H - m - int(14 * s)], outline=(0, 162, 185), width=int(3 * s))
    d.ellipse([int(90 * s), int(80 * s), int(170 * s), int(160 * s)], fill=(0, 51, 102))
    d.polygon([(int(130 * s), int(92 * s)), (int(112 * s), int(126 * s)), (int(130 * s), int(126 * s)), (int(120 * s), int(150 * s)),
               (int(150 * s), int(112 * s)), (int(132 * s), int(112 * s)), (int(140 * s), int(92 * s))], fill=(255, 204, 0))
    d.text((int(190 * s), int(92 * s)), "PT PLN NUSANTARA POWER SERVICES", fill=(0, 51, 102), font=font(int(26 * s), True))
    d.text((int(190 * s), int(126 * s)), "Training & Development Center — DOKUMEN UJI SISTEM (BUKAN SERTIFIKAT ASLI)",
           fill=(90, 90, 90), font=font(int(13 * s)))
    title = "SERTIFIKAT KOMPETENSI" if kategori == "sertifikasi" else "SERTIFIKAT PELATIHAN"
    cx = W // 2
    d.text((cx, int(220 * s)), title, fill=(0, 51, 102), font=font(int(44 * s), True), anchor="mm")
    d.text((cx, int(275 * s)), f"Nomor: {nomor}", fill=(40, 40, 40), font=font(int(17 * s)), anchor="mm")
    d.text((cx, int(330 * s)), "Diberikan kepada", fill=(80, 80, 80), font=font(int(18 * s)), anchor="mm")
    d.text((cx, int(385 * s)), nama.upper(), fill=(15, 23, 42), font=font(int(40 * s), True), anchor="mm")
    d.text((cx, int(430 * s)), f"NID {nid}", fill=(60, 60, 60), font=font(int(18 * s)), anchor="mm")
    teks = "telah dinyatakan KOMPETEN pada bidang:" if kategori == "sertifikasi" else "telah menyelesaikan pelatihan:"
    d.text((cx, int(480 * s)), teks, fill=(80, 80, 80), font=font(int(18 * s)), anchor="mm")
    d.text((cx, int(525 * s)), judul[:70], fill=(0, 110, 130), font=font(int(24 * s), True), anchor="mm")
    if kategori == "sertifikasi":
        if masa == 0:
            d.text((cx, int(575 * s)), f"Terbit: {terbit.strftime('%d-%m-%Y')} · Berlaku s/d: - (SELAMANYA / ALWAYS ACTIVE)",
                   fill=(3, 105, 161), font=font(int(17 * s), True), anchor="mm")
        else:
            exp = terbit.replace(year=terbit.year + masa) if not (terbit.month == 2 and terbit.day == 29) else terbit.replace(year=terbit.year + masa, day=28)
            d.text((cx, int(575 * s)), f"Berlaku {terbit.strftime('%d-%m-%Y')} s/d {exp.strftime('%d-%m-%Y')} ({masa} tahun)",
                   fill=(40, 40, 40), font=font(int(17 * s)), anchor="mm")
    else:
        d.text((cx, int(575 * s)), f"Dilaksanakan {terbit.strftime('%d-%m-%Y')}", fill=(40, 40, 40), font=font(int(17 * s)), anchor="mm")
    d.ellipse([W - int(330 * s), H - int(250 * s), W - int(170 * s), H - int(90 * s)], outline=(170, 20, 30), width=int(5 * s))
    d.text((W - int(250 * s), H - int(170 * s)), "TDC", fill=(170, 20, 30), font=font(int(30 * s), True), anchor="mm")
    d.line([int(140 * s), H - int(130 * s), int(420 * s), H - int(130 * s)], fill=(30, 30, 30), width=int(2 * s))
    d.text((int(280 * s), H - int(110 * s)), "Manajer TDC", fill=(50, 50, 50), font=font(int(15 * s)), anchor="mm")
    img = img.rotate(rnd.uniform(-0.6, 0.6), resample=Image.BICUBIC, expand=False, fillcolor=(245, 245, 240))
    return img.filter(ImageFilter.GaussianBlur(0.35 * s))


def make_pdf(target, rnd, out_dir):
    import pymupdf
    nid, nama, judul, kategori, gaya, nomor, terbit, masa = target
    fname = build_download_filename(nid, nama, judul)
    doc = pymupdf.open()
    pages = 2 if gaya == "scan2" else 1
    for i in range(pages):
        if gaya in ("scan", "scan2"):
            img = make_certificate_image(nama, nid, judul, nomor, terbit, masa, kategori, rnd, dpi=300, landscape=(i == 0))
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=93)
            page = doc.new_page(width=842 if i == 0 else 595, height=595 if i == 0 else 842)
            page.insert_image(page.rect, stream=buf.getvalue())
        else:  # "digital": hasil cetak ulang ringan (sudah < 500 KB → disimpan apa adanya)
            img = make_certificate_image(nama, nid, judul, nomor, terbit, masa, kategori, rnd, dpi=110, landscape=True)
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=70)
            page = doc.new_page(width=842, height=595)
            page.insert_image(page.rect, stream=buf.getvalue())
    path = os.path.join(out_dir, fname)
    doc.save(path, garbage=3, deflate=True)
    return path


# Membangun seluruh 23 berkas skenario Excel/CSV dan aset PDF uji ke folder keluaran
def build(acuan: date, out: str, with_pdf: bool = True):
    g = Gen(acuan)
    xl = os.path.join(out, "excel")
    os.makedirs(xl, exist_ok=True)
    files = []

    def add(name, rows, note, head=HEAD):
        save_xlsx(os.path.join(xl, name), rows, head, note)
        files.append((name, note[0]))

    # 01 & 02 — sertifikat masih lama (AKTIF)
    rows = []
    for i in range(10):
        p = g.person("dafa" if i % 3 == 0 else "fawaz" if i % 3 == 1 else "theo", "aktif5-")
        rows.append(g.sert_row(p, "AK3-UMUM-05" if i % 2 else "SKK-KON-05", g.rnd.randint(400, 1700),
                               pdf="digital" if i < 3 else None))
    add("01_sertifikat_aktif_masa_berlaku_5_tahun.xlsx", rows,
        ["Skenario: 10 pegawai baru + sertifikat 5 tahun yang masih lama berlaku (status AKTIF, tanpa pengingat).",
         "Hasil yang diharapkan: 10 BARU, 0 duplikat, 0 error."])
    batch02 = []
    for i in range(10):
        p = g.person("theo" if i % 2 else "fawaz", "aktif3-")
        batch02.append(g.sert_row(p, "SKT-KIT-01" if i % 2 else "SKT-KIT-02", g.rnd.randint(120, 900),
                                  pdf="scan" if i < 2 else None))
    add("02_sertifikat_aktif_masa_berlaku_3_tahun.xlsx", batch02,
        ["Skenario: 10 sertifikat 3 tahun, sisa 120–900 hari (AKTIF).", "Hasil: 10 BARU."])

    # 03 & 04 — expired
    rows03 = []
    for i, sisa in enumerate([-3, -10, -25, -45]):
        p = g.person(["dafa", "fawaz", "theo", "dafa"][i], "exp-")
        rows03.append(g.sert_row(p, "SKT-KIT-02", sisa, pdf="scan" if i == 0 else None))
    add("03_expired_baru_kurang_90_hari.xlsx", rows03,
        ["Skenario: 4 sertifikat EXPIRED 3–45 hari lalu → email 'Peringatan Expired' (maks. 1x/30 hari, s.d. 90 hari).",
         "Hasil import: 4 BARU. Cron berikutnya: 4 email EXPIRED."])
    rows = []
    for sisa in (-120, -400, -900):
        p = g.person("theo", "explama-")
        rows.append(g.sert_row(p, "SKT-KIT-01", sisa))
    add("04_expired_lama_lebih_90_hari.xlsx", rows,
        ["Skenario: 3 sertifikat expired >90 hari (data historis) → TIDAK dikirimi email (mencegah email massal).",
         "Hasil: 3 BARU, status EXPIRED di dashboard, 0 email."])

    # 05/06/07 — jendela pengingat
    rows05 = []
    for i, sisa in enumerate([0, 2, 5, 7]):
        p = g.person(["dafa", "fawaz", "theo", "dafa"][i], "h7-")
        rows05.append(g.sert_row(p, "SKT-KIT-01", sisa, pdf="digital" if i < 2 else None))
    add("05_h7_sisa_0_sampai_7_hari_pengingat_harian.xlsx", rows05,
        ["Skenario: sisa 0, 2, 5, 7 hari → pengingat HARIAN (H-7) setiap hari s.d. tanggal expired.",
         "Hasil import: 4 BARU. Setiap cron pagi (09.00–10.00 WIB): 1 email per sertifikat."])
    rows06 = []
    for i, sisa in enumerate([8, 14, 23, 30]):
        p = g.person(["fawaz", "theo", "dafa", "fawaz"][i], "h30-")
        rows06.append(g.sert_row(p, "SKT-KIT-02", sisa, pdf="scan" if i == 0 else None))
    add("06_h30_sisa_8_sampai_30_hari_pengingat_mingguan.xlsx", rows06,
        ["Skenario: sisa 8, 14, 23, 30 hari → pengingat MINGGUAN (H-30): saat sisa 30, 23, 16, 9.",
         "Hasil import: 4 BARU. Cron pertama: 4 email; email berikutnya 7 hari kemudian."])
    rows07 = []
    for i, sisa in enumerate([31, 40, 52, 60]):
        p = g.person(["theo", "dafa", "fawaz", "theo"][i], "h60-")
        rows07.append(g.sert_row(p, "AK3-UMUM-05", sisa, pdf="scan2" if i == 0 else None))
    add("07_h60_sisa_31_sampai_60_hari_pengingat_bulanan.xlsx", rows07,
        ["Skenario: sisa 31, 40, 52, 60 hari → pemberitahuan awal BULANAN (H-60), sekali dalam jendela 31–60 hari.",
         "Hasil import: 4 BARU. Cron pertama: 4 email H-60, lalu berpindah ke H-30 saat sisa ≤ 30."])

    # 08 — batas tepat
    rows = []
    for sisa in (61, 60, 31, 30, 8, 7, 0, -1):
        p = g.person("dafa", f"batas{sisa}-".replace("-", "m"))
        rows.append(g.sert_row(p, "SKT-KIT-01", sisa, judul=f"Uji Batas Sisa {sisa} Hari"))
    add("08_batas_tepat_61_60_31_30_8_7_0_minus1.xlsx", rows,
        ["Skenario: batas aturan. 61=AKTIF tanpa email; 60 & 31=H-60; 30 & 8=H-30; 7 & 0=H-7; -1=EXPIRED.",
         "Hasil import: 8 BARU. Status 61 hari = AKTIF, 60 s.d. 0 = WARNING, -1 = EXPIRED."])

    # 09/10 — pelatihan & campuran
    rows09 = []
    for i, judul in enumerate(PELATIHAN):
        p = g.person(["fawaz", "theo", "dafa"][i % 3], "plt-")
        rows09.append(g.pel_row(p, judul, g.rnd.randint(10, 700), pdf="digital" if i < 3 else ("scan" if i == 3 else None)))
    add("09_pelatihan_non_expired.xlsx", rows09,
        ["Skenario: 8 pelatihan (kategori PELATIHAN) → tidak punya masa kedaluwarsa (NON-EXPIRED), tanpa pengingat.",
         "Hasil: 8 BARU."])
    rows = []
    for i in range(6):
        p = g.person(["dafa", "fawaz", "theo"][i % 3], "mix-")
        rows.append(g.sert_row(p, "SKK-KON-05", g.rnd.randint(200, 1200)))
        rows.append(g.pel_row(p, PELATIHAN[i], g.rnd.randint(30, 300)))
    add("10_campuran_sertifikasi_dan_pelatihan.xlsx", rows,
        ["Skenario: 6 pegawai, masing-masing 1 sertifikasi + 1 pelatihan.", "Hasil: 12 BARU (6 pegawai baru)."])

    # 11/12 — duplikat
    p = g.person("theo", "dup-")
    r = g.sert_row(p, "SKT-KIT-01", 300, judul="Uji Duplikat Dalam Berkas")
    rows = [r, list(r), [r[0], "  " + r[1].upper() + " ", r[2]] + r[3:7] + ["  uji duplikat DALAM berkas "] + r[8:]]
    rows.append(g.pel_row(p, "Pelatihan Uji Duplikat", 50))
    rows.append(list(rows[-1]))
    add("11_duplikat_dalam_satu_berkas.xlsx", rows,
        ["Skenario: baris kembar dalam berkas (termasuk beda spasi/huruf besar).",
         "Hasil: 2 BARU, 3 DUPLIKAT di-skip (aturan [Nama + NID + Judul + Tahun])."])
    add("12_duplikat_dengan_data_tersimpan_import_ulang_02.xlsx", [list(x) for x in batch02],
        ["Skenario: impor ULANG isi berkas 02 (IMPOR SETELAH berkas 02).",
         "Hasil: 0 BARU, 10 DUPLIKAT di-skip — data lama tidak ditimpa."])

    # 13 — salah format
    y = acuan.year
    p_ok = g.person("dafa", "fmt-")
    rows = [
        g.sert_row(p_ok, "SKT-KIT-01", 500, judul="Baris Valid Di Berkas Salah Format"),
        ["", "Tanpa NID", _team_email("dafa", "x1"), "", "SERTIFIKASI", "SKT-KIT-01", "E1", "Error NID Kosong", y, f"{y}-01-05", ""],
        ["9988001X", "Tanpa Email", "", "", "SERTIFIKASI", "SKT-KIT-01", "E2", "Error Email Kosong", y, f"{y}-01-05", ""],
        ["9988002X", "Email Salah", "bukan-email", "", "SERTIFIKASI", "SKT-KIT-01", "E3", "Error Email Format", y, f"{y}-01-05", ""],
        ["9988003X", "Tahun Huruf", _team_email("fawaz", "x4"), "", "SERTIFIKASI", "SKT-KIT-01", "E4", "Error Tahun", "dua ribu", f"{y}-01-05", ""],
        ["9988004X", "Tanggal Ngawur", _team_email("fawaz", "x5"), "", "SERTIFIKASI", "SKT-KIT-01", "E5", "Error Tanggal", y, "31/13/2025", ""],
        ["9988005X", "Kategori Asing", _team_email("theo", "x6"), "", "SEMINAR", "", "", "Error Kategori", y, f"{y}-01-05", ""],
        ["9988006X", "Nomor Kosong", _team_email("theo", "x7"), "", "SERTIFIKASI", "SKT-KIT-01", "", "Error Nomor", y, f"{y}-01-05", ""],
        ["9988007X", "Masa Depan", _team_email("theo", "x8"), "", "SERTIFIKASI", "SKT-KIT-01", "E8", "Error Masa Depan", y + 1, f"{y + 1}-12-01", ""],
        ["9988008X", "Tahun Beda", _team_email("dafa", "x9"), "", "SERTIFIKASI", "SKT-KIT-01", "E9", "Error Tahun Tidak Sama", y - 2, f"{y}-01-05", ""],
        ["9988009X", "Jabatan Asing", _team_email("dafa", "x10"), "JBT-TIDAK-ADA", "PELATIHAN", "", "", "Error Jabatan", y, f"{y}-01-05", ""],
        ["9988010X", "", _team_email("dafa", "x11"), "", "PELATIHAN", "", "", "Error Nama Kosong", y, f"{y}-01-05", ""],
        ["9988011X", "Judul Kosong", _team_email("dafa", "x12"), "", "PELATIHAN", "", "", "", y, f"{y}-01-05", ""],
    ]
    add("13_baris_salah_format.xlsx", rows,
        ["Skenario: 1 baris valid + 12 baris salah format (NID/email/tahun/tanggal/kategori/nomor/jabatan/nama/judul).",
         "Hasil: 1 BARU, 12 baris ERROR dengan nama kolom & alasan — tidak ada nilai yang dikarang otomatis."])

    # 14/15 — perpanjangan & arsip (impor SETELAH 03 & 05)
    rows = []
    for r in rows03[:2] + rows05[:2]:
        kode = r[5]
        masa = MASTER[kode][0]
        baru = acuan - timedelta(days=g.rnd.randint(1, 3))
        rows.append([r[0], r[1], r[2], r[3], "SERTIFIKASI", kode, f"No. RENEW-{g.rnd.randint(100, 999)}/{kode}/{baru.year}",
                     r[7], baru.year, baru.isoformat(), r[10]])
    add("14_perpanjangan_via_import.xlsx", rows,
        ["Skenario: IMPOR SETELAH berkas 03 & 05. NID + Judul sama, tanggal terbit lebih baru → PERPANJANGAN.",
         "Hasil: 4 PERPANJANGAN; periode lama otomatis masuk Riwayat, perpanjangan_ke = 1, pengingat berhenti."])
    rows = []
    for r in batch02[:3]:
        terbit = date.fromisoformat(r[9])
        lama = terbit.replace(year=terbit.year - MASTER[r[5]][0])
        rows.append([r[0], r[1], r[2], r[3], "SERTIFIKASI", r[5], f"No. LAMA-{g.rnd.randint(100, 999)}/{lama.year}", r[7],
                     lama.year, lama.isoformat(), r[10]])
    add("15_arsip_periode_lama_via_import.xlsx", rows,
        ["Skenario: IMPOR SETELAH berkas 02. NID + Judul sama, tanggal terbit LEBIH LAMA → disimpan sebagai ARSIP riwayat.",
         "Hasil: 3 ARSIP; data aktif tidak berubah."])

    # 16 — kolom ke-11 masa berlaku
    head16 = HEAD[:10] + ["Masa_Berlaku_Tahun", "Unit_Kerja"]
    rows = []
    for i, masa in enumerate((5, 3, 4)):
        p = g.person("fawaz", "masa-")
        r = g.sert_row(p, "SKT-KIT-01", 700 + i * 10, judul=f"Uji Override Masa Berlaku {masa} Tahun")
        rows.append(r[:10] + [masa, r[10]])
    add("16_override_masa_berlaku_kolom_11.xlsx", rows,
        ["Skenario: kolom opsional Masa_Berlaku_Tahun menimpa durasi master (3/5).",
         "Hasil: 2 BARU (5 & 3 tahun), 1 ERROR (nilai 4 tidak diizinkan)."], head=head16)

    # 17 — CSV (pemisah titik koma, format tanggal Indonesia)
    csv_path = os.path.join(xl, "17_format_csv_titik_koma.csv")
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as fp:
        w = csv.writer(fp, delimiter=";")
        w.writerow(HEAD)
        for i in range(5):
            p = g.person("theo", "csv-")
            r = g.sert_row(p, "SKK-KON-05", 300 + i * 40)
            r[9] = date.fromisoformat(r[9]).strftime("%d/%m/%Y")
            w.writerow(r)
    files.append(("17_format_csv_titik_koma.csv", "Skenario: CSV pemisah ';' dan tanggal DD/MM/YYYY. Hasil: 5 BARU."))

    # 18 — header salah
    add("18_header_salah_berkas_ditolak.xlsx", [["123", "X", "x@y.z", "", "SERTIFIKASI", "", "", "Judul", 2024, "2024-01-01"]],
        ["Skenario: header tidak sesuai template.", "Hasil: SELURUH berkas ditolak dengan pesan kolom yang hilang."],
        head=["Nomor", "Nama Lengkap Karyawan", "Surel", "Jab", "Jenis", "Kode", "No", "Title", "Year", "Date"])

    # 19 — kode master tidak dikenal
    rows = []
    for kode in ("SKT-EBT-03", "BNSP-K3-01"):
        p = g.person("dafa", "kode-")
        rows.append([p[0], p[1], p[2], p[3], "SERTIFIKASI", kode, "No. 1/X/2024", f"Sertifikat {kode}", 2024, "2024-05-05", p[4]])
    p = g.person("dafa", "kode-")
    rows.append(g.sert_row(p, "SKT-KIT-02", 800))
    add("19_kode_sertifikasi_belum_terdaftar.xlsx", rows,
        ["Skenario: kode sertifikasi yang belum ada di Master Sertifikasi.",
         "Hasil: 1 BARU, 2 ERROR ('belum terdaftar di Master Sertifikasi'). Tambahkan master dulu bila memang sah."])

    # 20 — volume
    rows = []
    for i in range(300):
        p = g.person(["dafa", "fawaz", "theo"][i % 3], "vol-")
        kode = list(MASTER)[i % 4]
        maks = MASTER[kode][0] * 365 - 30  # tanggal terbit tidak boleh di masa depan
        rows.append(g.sert_row(p, kode, g.rnd.randint(90, maks)) if i % 5 else g.pel_row(p, PELATIHAN[i % 8], g.rnd.randint(5, 900)))
    add("20_volume_300_baris.xlsx", rows,
        ["Skenario: 300 baris (240 sertifikasi AKTIF + 60 pelatihan) untuk uji kecepatan & batas waktu Vercel.",
         "Hasil: 300 BARU dalam satu transaksi, tanpa email (semua sisa > 60 hari)."])

    # 21 — sel bertipe tanggal Excel
    rows = []
    for i in range(4):
        p = g.person("fawaz", "tgl-")
        r = g.sert_row(p, "AK3-UMUM-05", 500 + i * 30)
        r[9] = datetime.combine(date.fromisoformat(r[9]), datetime.min.time())
        rows.append(r)
    add("21_tanggal_sebagai_sel_tanggal_excel.xlsx", rows,
        ["Skenario: kolom tanggal berupa sel bertipe Date (bukan teks).", "Hasil: 4 BARU."])

    # 22 — email bentrok & pembaruan data pegawai
    a = rows05[3]  # pegawai tanpa PDF contoh (nama berubah → nama berkas baku ikut berubah)
    rows = [
        [a[0], a[1] + " (Nama Diperbarui)", a[2], a[3], "PELATIHAN", "", "", "Pelatihan Update Data Pegawai", acuan.year,
         (acuan - timedelta(days=5)).isoformat(), "UP Paiton"],
        ["9988100Y", "Pemilik Email Bentrok", rows03[0][2], "", "PELATIHAN", "", "", "Pelatihan Email Bentrok", acuan.year,
         (acuan - timedelta(days=5)).isoformat(), ""],
    ]
    add("22_update_data_pegawai_dan_email_bentrok.xlsx", rows,
        ["Skenario: (1) NID lama dengan nama & unit baru → data pegawai diperbarui; (2) email sudah dipakai NID lain.",
         "Hasil: 1 BARU (pegawai diperbarui), 1 ERROR (email bentrok). IMPOR SETELAH 03 & 05."])

    # 23 — tim (email asli tanpa plus)
    tim = [("9924001A", "Ahmad Dafa Salam", EMAIL_TIM["dafa"]), ("9924002B", "Muhammad Fawwaz Dhawi", EMAIL_TIM["fawaz"]),
           ("9924003C", "Theo Kawalisa Pinem", EMAIL_TIM["theo"])]
    rows = []
    for (nid, nama, email), (kode, sisa, judul) in zip(tim, [("SKT-KIT-01", 6, None), ("SKT-KIT-02", 21, None), ("AK3-UMUM-05", 45, None)]):
        p = (nid, nama, email, "JBT-TDC-01", "Divisi TDC Pusat")
        g.registry[nid] = p
        rows.append(g.sert_row(p, kode, sisa, judul=judul, pdf="scan"))
        rows.append(g.pel_row(p, "Pelatihan Sistem Monitoring Sertifikasi TDC", 20, pdf="digital"))
    add("23_tim_dafa_fawaz_theo_email_asli.xlsx", rows,
        ["Skenario utama uji email: Dafa (sisa 6 hari → H-7 harian), Fawaz (21 hari → H-30 mingguan), Theo (45 hari → H-60).",
         "Hasil: 6 BARU. Cron berikutnya mengirim 3 email ke alamat asli; Dafa menerima lagi setiap hari s.d. expired."])

    pdfs = []
    if with_pdf:
        pdf_dir = os.path.join(out, "pdf")
        os.makedirs(pdf_dir, exist_ok=True)
        rnd = random.Random(99)
        for t in g.pdf_targets:
            pdfs.append(make_pdf(t, rnd, pdf_dir))
        # PDF yang sengaja TIDAK cocok (uji pesan "tidak cocok") & berkas rusak
        bogus = make_pdf(("9990000Z", "Pegawai Tidak Terdaftar", "Sertifikat Tanpa Data", "sertifikasi", "digital",
                          "No. 0/X/2026", acuan - timedelta(days=100), 3), rnd, pdf_dir)
        pdfs.append(bogus)
        broken = os.path.join(pdf_dir, "9924001A_Ahmad_Dafa_Salam_Berkas_Rusak_Bukan_PDF.pdf")
        with open(broken, "wb") as fp:
            fp.write(b"INI BUKAN PDF - uji validasi magic bytes\n" * 20)
        pdfs.append(broken)
    return files, pdfs, g


def write_readme(out, acuan, files, pdfs):
    lines = [
        "# Data Uji — Sistem Monitoring Sertifikasi PLN NPS TDC", "",
        f"Dibuat oleh `scripts/generate_data_uji.py` dengan **hari acuan {acuan.isoformat()}**. "
        "Skenario H-7/H-30/H-60/expired dihitung dari tanggal ini — bila mengimpor di hari lain, jalankan ulang skrip "
        "(`python scripts/generate_data_uji.py`) agar sisa harinya tetap tepat.", "",
        "## Prasyarat", "",
        "- Master Sertifikasi berisi kode `SKT-KIT-01` (3 th), `SKT-KIT-02` (3 th), `AK3-UMUM-05` (5 th), `SKK-KON-05` (5 th).",
        "- Master Kode Jabatan berisi `JBT-TDC-01`, `JBT-TDC-02`, `JBT-MGT-01`, `JBT-KIT-01`.",
        "- Semua email pegawai uji menggunakan placeholder aman `@example.invalid` (override via env `UJI_EMAIL_*`).",
        "  Gmail mengirimkannya ke kotak masuk yang sama. Set `EMAIL_RECIPIENT_ALLOWLIST` di Vercel ke 3 alamat tim",
        "  agar selama masa uji tidak ada email ke alamat lain (termasuk CC Tim Perencanaan).", "",
        "## Urutan impor & hasil yang diharapkan", "",
        "Gunakan menu **Bulk Import** → *Pratinjau* dulu, lalu *Simpan*. Berkas bertanda (setelah …) bergantung pada berkas sebelumnya.", "",
        "| Berkas | Skenario & hasil yang diharapkan |", "|---|---|",
    ]
    for name, note in files:
        lines.append(f"| `{name}` | {note} |")
    lines += ["", "## PDF contoh", "",
              f"{len(pdfs)} berkas di folder `pdf/`, bernama `{{NID}}_{{Nama}}_{{Judul}}.pdf` (format sama dengan aplikasi *sertifikat manager*).",
              "Unggah sekaligus lewat **Bulk Import → Unggah PDF berdasarkan nama berkas**. Sistem mencocokkan nama berkas dengan data,",
              "mengoptimalkan berkas > 500 KB (hasil scan 300 DPI ±1–3 MB → ±150–450 KB), dan menolak:",
              "- `9990000Z_Pegawai_Tidak_Terdaftar_…pdf` → *NID tidak ditemukan* (sengaja).",
              "- `9924001A_Ahmad_Dafa_Salam_Berkas_Rusak_Bukan_PDF.pdf` → *bukan PDF valid* (sengaja).", "",
              "Semua PDF bertuliskan **DOKUMEN UJI SISTEM (BUKAN SERTIFIKAT ASLI)**.", "",
              "## Uji pengingat email", "",
              "1. Impor `23_tim_dafa_fawaz_theo_email_asli.xlsx` (dan 03, 05, 06, 07, 08 bila ingin volume lebih).",
              "2. Login Admin → menu **Pengingat Email** → *Lihat rencana hari ini* → *Jalankan pengecekan sekarang* (atau tunggu cron otomatis setiap pagi 09.00–10.00 WIB).",
              "3. Jalankan lagi di hari yang sama → 0 email (idempoten). Esok hari: hanya H-7 yang terkirim lagi; H-30 seminggu sekali.", "",
              "## Mengulang uji dari awal", "",
              "Menu **Bulk Import** → panel *3 · Zona uji — reset data* (khusus Admin, hanya selama mode uji) →",
              "*Reset data uji…* → ketik `RESET DATA UJI` + password Admin. Sertifikasi, riwayat, pelatihan, PDF, log email",
              "dan pegawai tanpa akun dihapus; akun login & master data tetap. Lalu mulai lagi dari berkas 01.",
              "Jika menguji di hari lain, jalankan ulang skrip ini dulu agar sisa hari H-7/H-30/H-60 tetap tepat.",
              ]
    with open(os.path.join(out, "README.md"), "w", encoding="utf-8") as fp:
        fp.write("\n".join(lines) + "\n")


def build_demo_mas_risanto(acuan: date, out_dir: str):
    """
    Membuat paket Data Uji Presentasi End-to-End (Khusus Demo Mas Risanto) di folder `data/uji/`
    dengan acuan tanggal `acuan` (default 2026-11-04):
    1. `01_Master_Import_Sertifikasi_dan_Pelatihan_TDC_2026.xlsx`
    2. `02_pdf_scan_massal/*.pdf` (18 file PDF `{NID}_{Nama}_{Judul}.pdf` auto-match)
    3. `03_Daftar_Cek_Massal_WA.txt` & `03_Audit_Eksternal_Unit_Pembangkit.xlsx`
    4. `04_Sinkronisasi_Mutasi_SDM_Ellipse_Nov2026.xlsx`
    """
    os.makedirs(out_dir, exist_ok=True)
    pdf_dir = os.path.join(out_dir, "02_pdf_scan_massal")
    os.makedirs(pdf_dir, exist_ok=True)
    # Bersihkan PDF lama di 02_pdf_scan_massal agar jumlahnya presisi
    for old_f in os.listdir(pdf_dir):
        if old_f.endswith(".pdf"):
            try:
                os.remove(os.path.join(pdf_dir, old_f))
            except OSError:
                pass

    head_master = [
        "NID", "Nama_Pegawai", "Email_Korporat", "Kode_Jabatan", "Unit_Kerja",
        "Kategori_Data", "Kode_Sertifikasi", "Nomor_Sertifikat", "Judul_Sertifikasi_Atau_Pelatihan",
        "Penyelenggara", "Resource_Code", "Level_SKP", "Peran_SKP", "Institute_Code",
        "Tahun", "Tanggal_Terbit_Atau_Mulai", "Masa_Berlaku_Tahun", "Tanggal_Selesai", "Subfolder_FTP",
    ]

    def calc_dates(sisa_hari: int, masa: int):
        exp = acuan + timedelta(days=sisa_hari)
        try:
            terbit = exp.replace(year=exp.year - masa)
        except ValueError:
            terbit = exp.replace(year=exp.year - masa, day=28)
        return terbit, exp

    # Daftar 20 Sertifikasi (4 Expired, 4 H-20, 4 H-30, 3 H-60, 5 Aktif >60h termasuk 3 tanpa kode jabatan)
    sert_specs = [
        # --- 4 SUDAH EXPIRED (< 4 Nov 2026) ---
        ("9926001A", "Hendra Wijaya", _team_email("dafa", "exp1"), "JBT-KIT-01", "UP Gresik",
         "SKT-KIT-01", "No. 101/DJK/2023", "Sertifikasi Kompetensi Pemeliharaan Turbin Uap (Level 3)",
         "DJK Kementerian ESDM", "BAMT", "Level 3", "Pelaksana Utama", "D002", -5, 3, "SKP_DJK", True),
        ("9926002B", "Rina Kusumawati", _team_email("fawaz", "exp2"), "JBT-KIT-01", "UP Paiton",
         "SKT-KIT-02", "No. 102/DJK/2023", "Sertifikasi Kompetensi Pengoperasian Generator Pembangkit (Level 2)",
         "DJK Kementerian ESDM", "B6P5", "Level 2", "Pelaksana Madya", "D002", -14, 3, "SKP_DJK", True),
        ("9926003C", "Agus Setiawan", _team_email("theo", "exp3"), "JBT-TDC-02", "UP Muara Karang",
         "AK3-UMUM-05", "No. 103/K3/2021", "Ahli K3 Umum & Keselamatan Ketenagalistrikan (Level 3)",
         "Kemnaker RI", "N010", "Level 3", "Pelaksana Utama", "D001", -28, 5, "K3_KEMNAKER", False),
        ("9926004D", "Bambang Pamungkas", _team_email("dafa", "exp4"), "JBT-KIT-01", "UP Brantas",
         "SKT-KIT-01", "No. 104/K3L/2023", "Sertifikasi Teknisi K3 Listrik Pembangkit (Level 1)",
         "Kemnaker RI", "A6A4", "Level 1", "Pelaksana Muda", "D001", -42, 3, "K3_KEMNAKER", True),

        # --- 4 JENDELA H-20 (Sisa 1 s/d 20 Hari dari 4 Nov 2026 -> Pengingat Kedua TDC) ---
        ("9924001A", "Ahmad Dafa Salam", _team_email("dafa"), "JBT-TDC-01", "Divisi TDC Pusat",
         "SKT-KIT-02", "No. 201/TDC/2023", "Sertifikasi Kompetensi Pengoperasian Pembangkit PLTD (Level 2)",
         "DJK Kementerian ESDM", "B6P5", "Level 2", "Pelaksana Madya", "D002", 10, 3, "SKP_DJK", True),
        ("9926005E", "Gilang Ramadhan", _team_email("dafa", "h20a"), "JBT-KIT-01", "UP Gresik",
         "SKT-KIT-01", "No. 202/DJK/2023", "Sertifikasi Kompetensi Pemeliharaan Listrik PLTD (Level 2)",
         "DJK Kementerian ESDM", "BAO1", "Level 2", "Pelaksana Madya", "D002", 6, 3, "SKP_DJK", True),
        ("9926006F", "Dewi Sartika Putri", _team_email("fawaz", "h20b"), "JBT-TDC-02", "UP Paiton",
         "AK3-UMUM-05", "No. 203/K3/2021", "Sertifikasi Penanggulangan Bahaya Kebakaran (Level 1)",
         "Kemnaker RI", "PK21", "Level 1", "Pelaksana Muda", "D001", 15, 5, "K3_KEMNAKER", True),
        ("9926007G", "Eko Prasetyo Nugroho", _team_email("theo", "h20c"), "JBT-KIT-01", "UP Grati",
         "SKT-KIT-02", "No. 204/DJK/2023", "Sertifikasi Kompetensi Pemeliharaan Instrumen & Kontrol (Level 3)",
         "DJK Kementerian ESDM", "BAML", "Level 3", "Pelaksana Utama", "D002", 19, 3, "SKP_DJK", False),

        # --- 4 JENDELA H-30 (Sisa 21 s/d 30 Hari dari 4 Nov 2026 -> Pengingat Pertama TDC) ---
        ("9924002B", "Muhammad Fawwaz Dhawi", _team_email("fawaz"), "JBT-TDC-01", "Divisi TDC Pusat",
         "SKT-KIT-01", "No. 301/TDC/2023", "Sertifikasi Kompetensi Pemeliharaan Mekanik Pembangkit (Level 3)",
         "DJK Kementerian ESDM", "BAMT", "Level 3", "Pelaksana Utama", "D002", 25, 3, "SKP_DJK", True),
        ("9926008H", "Fitriani Rahmawati", _team_email("dafa", "h30a"), "JBT-KIT-01", "UP Muara Karang",
         "SKK-KON-05", "No. 302/SKK/2021", "Sertifikasi K3 Bekerja di Ketinggian TKBT (Level 1)",
         "Kemnaker RI", "BAN8", "Level 1", "Pelaksana Muda", "D001", 22, 5, "K3_KEMNAKER", True),
        ("9926009I", "Indra Lesmana Wijaya", _team_email("fawaz", "h30b"), "JBT-MGT-01", "UP Brantas",
         "SKT-KIT-01", "No. 303/PJT/2023", "Sertifikasi Kompetensi Penanggung Jawab Teknik PJT (Level 3)",
         "DJK Kementerian ESDM", "AA03", "Level 3", "Pelaksana Utama", "D002", 27, 3, "SKP_DJK", True),
        ("9926010J", "Kartika Sari Dewi", _team_email("theo", "h30c"), "JBT-TDC-02", "UP Gresik",
         "AK3-UMUM-05", "No. 304/P3K/2021", "Sertifikasi Petugas P3K First Aid Korporat (Level 2)",
         "Kemnaker RI", "BAM9", "Level 2", "Pelaksana Madya", "D001", 30, 5, "K3_KEMNAKER", False),

        # --- 3 JENDELA 31–60 HARI (H-60) ---
        ("9924003C", "Theo Kawalisa Pinem", _team_email("theo"), "JBT-TDC-01", "Divisi TDC Pusat",
         "AK3-UMUM-05", "No. 401/TDC/2021", "Sertifikasi Ahli K3 Umum & Keselamatan Ketenagalistrikan (Level 2)",
         "Kemnaker RI", "N010", "Level 2", "Pelaksana Madya", "D001", 45, 5, "K3_KEMNAKER", True),
        ("9926011K", "Nanda Pratama Putra", _team_email("dafa", "h60a"), "JBT-KIT-01", "UP Paiton",
         "SKT-KIT-02", "No. 402/DJK/2023", "Sertifikasi K3 Pesawat Angkat & Angkut Crane (Level 2)",
         "Kemnaker RI", "AK06", "Level 2", "Pelaksana Madya", "D001", 38, 3, "K3_KEMNAKER", True),
        ("9926012L", "Maya Anggraini Putri", _team_email("fawaz", "h60b"), "JBT-TDC-02", "UP Grati",
         "SKK-KON-05", "No. 403/ENV/2021", "Sertifikasi Pengelolaan Lingkungan & Limbah B3 (Level 3)",
         "BNSP", "BAKK", "Level 3", "Pelaksana Utama", "D001", 54, 5, "LINGKUNGAN", False),

        # --- 5 AKTIF / AMAN (> 60 Hari) termasuk 3 Pegawai dengan Kode_Jabatan kosong ("") ---
        ("9926013M", "Rizky Firmansyah", _team_email("dafa", "akt1"), "JBT-KIT-01", "UP Gresik",
         "SKT-KIT-01", "No. 501/DJK/2024", "Sertifikasi Kompetensi Pemeliharaan Turbin Uap (Level 2)",
         "DJK Kementerian ESDM", "BAMT", "Level 2", "Pelaksana Madya", "D002", 180, 3, "SKP_DJK", True),
        ("9926014N", "Lukman Hakim Siregar", _team_email("theo", "akt2"), "JBT-KIT-01", "UP Muara Karang",
         "SKT-KIT-02", "No. 502/DJK/2024", "Sertifikasi Kompetensi Pengoperasian Generator Pembangkit (Level 3)",
         "DJK Kementerian ESDM", "B6P5", "Level 3", "Pelaksana Utama", "D002", 310, 3, "SKP_DJK", True),
        ("9926015O", "Rendy Pratama Putra", _team_email("dafa", "nojb1"), "", "UP Gresik",
         "AK3-UMUM-05", "No. 503/K3/2023", "Sertifikasi Ahli K3 Umum Korporat (Level 1)",
         "Kemnaker RI", "N010", "Level 1", "Pelaksana Muda", "D001", 420, 5, "K3_KEMNAKER", True),
        ("9926016P", "Siti Nurbaya Kusuma", _team_email("fawaz", "nojb2"), "", "UP Paiton",
         "SKT-KIT-01", "No. 504/DJK/2025", "Sertifikasi Kompetensi Pemeliharaan Listrik Pembangkit (Level 1)",
         "DJK Kementerian ESDM", "BAO1", "Level 1", "Pelaksana Muda", "D002", 540, 3, "SKP_DJK", False),
        ("9926017Q", "Dimas Arya Nugraha", _team_email("theo", "nojb3"), "", "UP Brantas",
         "SKK-KON-05", "No. 505/SKK/2023", "Sertifikasi Kompetensi Konstruksi Ketenagalistrikan (Level 2)",
         "BNSP", "A6A4", "Level 2", "Pelaksana Madya", "D001", 720, 5, "SKP_DJK", False),
    ]

    # --- SERTIFIKAT TANPA MASA AKHIR (SELAMANYA / ALWAYS ACTIVE) ---
    perm_specs = [
        ("9924001A", "Ahmad Dafa Salam", _team_email("dafa"), "JBT-TDC-01", "Divisi TDC Pusat",
         "SKK-TETAP-00", "No. 601/BNSP-TETAP/2026", "Sertifikasi Kompetensi Asesor Kompetensi Ketenagalistrikan Tetap",
         "BNSP / LSP PLN", "ASESOR-01", "Level 6", "Teknisi / Analis Utama", "D001", date(acuan.year, 12, 30), "BNSP_TETAP", True),
        ("9924002B", "Muhammad Fawwaz Dhawi", _team_email("fawaz"), "JBT-TDC-01", "Divisi TDC Pusat",
         "SKK-TETAP-00", "No. 602/BNSP-TETAP/2026", "Sertifikasi Kompetensi Instruktur Ahli Pembangkitan Tetap",
         "BNSP / LSP PLN", "INST-02", "Level 5", "Teknisi / Analis Madya", "D001", date(acuan.year, 11, 7), "BNSP_TETAP", True),
        ("9924003C", "Theo Kawalisa Pinem", _team_email("theo"), "JBT-TDC-01", "Divisi TDC Pusat",
         "SKK-TETAP-00", "No. 603/PII-IPM/2024", "Sertifikasi Insinyur Profesional Madya (IPM) Ketenagalistrikan",
         "Persatuan Insinyur Indonesia (PII)", "PII-IPM", "Level 7", "Ahli Muda", "D002", date(2024, 5, 15), "PROFESI_TETAP", True),
        ("9926001A", "Hendra Wijaya", _team_email("dafa", "exp1"), "JBT-KIT-01", "UP Gresik",
         "SKK-TETAP-00", "No. 604/LSP-PLN/2008", "Sertifikasi Kompetensi Dasar Operasi Pembangkit Thermal",
         "LSP PT PLN (Persero)", "KIT-2008", "Level 3", "Pelaksana Utama", "D002", date(2008, 11, 7), "ARSIP_2008", True),
        ("9926013M", "Rizky Firmansyah", _team_email("dafa", "akt1"), "JBT-KIT-01", "UP Gresik",
         "SKK-TETAP-00", "No. 605/ISO-LA/2025", "Sertifikasi Lead Auditor ISO 45001 Sistem Manajemen K3",
         "IRCA / TUV Rheinland", "ISO-45001", "Level 5", "Teknisi / Analis Madya", "D001", date(2025, 8, 20), "ISO_TETAP", True),
    ]

    pel_specs = [
        ("9924001A", "Ahmad Dafa Salam", _team_email("dafa"), "JBT-TDC-01", "Divisi TDC Pusat",
         "PLT-2026-001", "Pelatihan Operasi & Proteksi Sistem Pembangkit Terintegrasi", "PLN Corporate University", 45, True),
        ("9924002B", "Muhammad Fawwaz Dhawi", _team_email("fawaz"), "JBT-TDC-01", "Divisi TDC Pusat",
         "PLT-2026-002", "Pelatihan Predictive Maintenance & Vibration Analysis", "PLN Corporate University", 30, True),
        ("9924003C", "Theo Kawalisa Pinem", _team_email("theo"), "JBT-TDC-01", "Divisi TDC Pusat",
         "PLT-2026-003", "Pelatihan Keselamatan Ketenagalistrikan & Tanggap Darurat", "Divisi TDC PT PLN NPS", 20, True),
        ("9926001A", "Hendra Wijaya", _team_email("dafa", "exp1"), "JBT-KIT-01", "UP Gresik",
         "PLT-2026-004", "Refreshment K3 Umum & Pemadam Kebakaran Dasar", "Divisi TDC PT PLN NPS", 90, True),
        ("9926005E", "Gilang Ramadhan", _team_email("dafa", "h20a"), "JBT-KIT-01", "UP Gresik",
         "PLT-2025-005", "Pelatihan SCADA & Otomasi Pembangkit Thermal", "PLN Corporate University", 380, False),
        ("9926013M", "Rizky Firmansyah", _team_email("dafa", "akt1"), "JBT-KIT-01", "UP Gresik",
         "PLT-2026-006", "Leadership Supervisor Operasi Pembangkit", "PLN Corporate University", 60, False),
    ]

    master_rows = []
    pdf_targets = []
    rnd = random.Random(20261104)

    for (nid, nama, email, jab, unit, kode_s, nomor, judul, prov, rc, lvl, peran, inst, sisa, masa, subf, make_p) in sert_specs:
        terbit, exp = calc_dates(sisa, masa)
        master_rows.append([
            nid, nama, email, jab, unit, "SERTIFIKASI", kode_s, nomor, judul,
            prov, rc, lvl, peran, inst, terbit.year, terbit.isoformat(), masa, exp.isoformat(), subf,
        ])
        if make_p:
            pdf_targets.append((nid, nama, judul, "sertifikasi", "digital", nomor, terbit, masa))

    perm_rows = []
    perm_pdf_targets = []
    for (nid, nama, email, jab, unit, kode_s, nomor, judul, prov, rc, lvl, peran, inst, terbit_dt, subf, make_p) in perm_specs:
        row_data = [
            nid, nama, email, jab, unit, "SERTIFIKASI", kode_s, nomor, judul,
            prov, rc, lvl, peran, inst, terbit_dt.year, terbit_dt.isoformat(), "SELAMANYA", "-", subf,
        ]
        perm_rows.append(row_data)
        master_rows.append(row_data)
        if make_p:
            target_tuple = (nid, nama, judul, "sertifikasi", "digital", nomor, terbit_dt, 0)
            perm_pdf_targets.append(target_tuple)
            pdf_targets.append(target_tuple)

    for (nid, nama, email, jab, unit, nomor, judul, prov, hari_lalu, make_p) in pel_specs:
        mulai = acuan - timedelta(days=hari_lalu)
        selesai = mulai + timedelta(days=2)
        master_rows.append([
            nid, nama, email, jab, unit, "PELATIHAN", "", nomor, judul,
            prov, "", "", "", "", mulai.year, mulai.isoformat(), "", selesai.isoformat(), "PELATIHAN_TDC",
        ])
        if make_p:
            pdf_targets.append((nid, nama, judul, "pelatihan", "digital", nomor, mulai, 0))

    master_xlsx = os.path.join(out_dir, "01_Master_Import_Sertifikasi_dan_Pelatihan_TDC_2026.xlsx")
    save_xlsx(
        master_xlsx,
        master_rows,
        head=head_master,
        note=[
            f"PAKET DATA MASTER DEMO MAS RISANTO — Acuan Tanggal: {acuan.isoformat()} (4 November 2026)",
            "Berisi 26 baris (20 Sertifikasi + 6 Pelatihan) dengan atribut Level 1/2/3, Resource Code, dan variasi masa berlaku:",
            "- 4 Sertifikat Sudah Expired (< 4 Nov 2026)",
            "- 4 Sertifikat Jendela H-20 (sisa 1–20 hari dari 4 Nov 2026) untuk uji Pengingat Email ke-2 TDC",
            "- 4 Sertifikat Jendela H-30 (sisa 21–30 hari dari 4 Nov 2026) untuk uji Pengingat Email ke-1 TDC",
            "- 3 Sertifikat Jendela H-60 (sisa 31–60 hari)",
            "- 5 Sertifikat Aktif (> 60 hari), termasuk 3 pegawai tanpa Kode Jabatan untuk uji Antrean Penetapan Jabatan",
            "- 6 Catatan Pelatihan (Non-Expired)",
        ],
    )

    for t in pdf_targets:
        make_pdf(t, rnd, pdf_dir)

    # 5. File Khusus Sertifikasi Tanpa Masa Akhir (Selamanya / Always Active) + Folder PDF-nya
    perm_pdf_dir = os.path.join(out_dir, "05_pdf_always_active_selamanya")
    os.makedirs(perm_pdf_dir, exist_ok=True)
    for old_f in os.listdir(perm_pdf_dir):
        if old_f.endswith(".pdf"):
            try:
                os.remove(os.path.join(perm_pdf_dir, old_f))
            except OSError:
                pass
    for t in perm_pdf_targets:
        make_pdf(t, rnd, perm_pdf_dir)

    perm_note = [
        "DATA UJI SERTIFIKASI TANPA MASA AKHIR (SELAMANYA / ALWAYS ACTIVE) — PT PLN NPS DIVISI TDC",
        "- Kategori_Data tetap SERTIFIKASI (bukan PELATIHAN).",
        "- Kode_Sertifikasi = SKK-TETAP-00 (atau Masa_Berlaku_Tahun = SELAMANYA / 0 / ALWAYS ACTIVE, Tanggal_Selesai = '-').",
        "- Di tabel Monitoring Sertifikasi akan tampil: Berlaku s/d = '-', Sisa = '-', Status = Always Active.",
        "- Mencakup uji Tanggal Terbit di akhir tahun berjalan (30 Desember 2026) serta batas tahun terendah katalog FTP (7 November 2008).",
        "- File PDF pasangan tersedia di folder 05_pdf_always_active_selamanya/ (dan juga di 02_pdf_scan_massal/).",
    ]
    perm_xlsx_1 = os.path.join(out_dir, "05_Sertifikasi_Always_Active_Selamanya_TDC.xlsx")
    perm_xlsx_2 = os.path.join(out_dir, "Dummy_Sertifikasi_Always_Active_Selamanya_TDC.xlsx")
    perm_xlsx_root = os.path.join(ROOT, "Dummy_Sertifikasi_Always_Active_Selamanya_TDC.xlsx")
    save_xlsx(perm_xlsx_1, perm_rows, head=head_master, note=perm_note)
    save_xlsx(perm_xlsx_2, perm_rows, head=head_master, note=perm_note)
    save_xlsx(perm_xlsx_root, perm_rows, head=head_master, note=perm_note)

    # 3A. File Teks Daftar Cek Massal WA
    wa_txt_path = os.path.join(out_dir, "03_Daftar_Cek_Massal_WA.txt")
    wa_text_content = (
        "*Daftar Pengecekan Sertifikat Personil Unit Pembangkit:*\n"
        "1. 9924001A - Ahmad Dafa Salam (Pengoperasian Pembangkit PLTD)\n"
        "2. 9924002B - Muhammad Fawwaz Dhawi (Pemeliharaan Mekanik Pembangkit)\n"
        "3. 9926013M - Rizky Firmansyah (Pemeliharaan Turbin Uap)\n"
        "4. 9926001A - Hendra Wijaya (Pemeliharaan Turbin Uap)\n"
        "5. 9926002B - Rina Kusumawati (Pengoperasian Generator Pembangkit)\n"
        "6. 9988771X - Zulfikar Pratama BelumAda (Ahli K3 Kimia Pembangkit)\n"
        "7. 9988772Y - Kevin Sanjaya BelumAda (Sertifikasi Operator Boiler Kelas 1)\n"
    )
    with open(wa_txt_path, "w", encoding="utf-8") as fp:
        fp.write(wa_text_content)

    # 3B. File Excel Audit Eksternal Unit Pembangkit
    audit_xlsx = os.path.join(out_dir, "03_Audit_Eksternal_Unit_Pembangkit.xlsx")
    head_audit = ["No", "NID", "Nama Pegawai", "Unit Kerja", "Kompetensi Dicari", "Judul Kegiatan VO"]
    rows_audit = [
        [1, "9924001A", "Ahmad Dafa Salam", "Divisi TDC Pusat", "Pengoperasian Pembangkit PLTD", "VO Sertifikasi Operasi PLTD Batch IV"],
        [2, "9924002B", "Muhammad Fawwaz Dhawi", "Divisi TDC Pusat", "Pemeliharaan Mekanik Pembangkit", "VO Sertifikasi HAR Mekanik Batch II"],
        [3, "9926013M", "Rizky Firmansyah", "UP Gresik", "Pemeliharaan Turbin Uap", "VO Sertifikasi HAR Mekanik Batch II"],
        [4, "9926001A", "Hendra Wijaya", "UP Gresik", "Pemeliharaan Turbin Uap", "VO Sertifikasi HAR Mekanik Batch II"],
        [5, "9926002B", "Rina Kusumawati", "UP Paiton", "Pengoperasian Generator Pembangkit", "VO Sertifikasi Operasi PLTD Batch IV"],
        [6, "9988771X", "Zulfikar Pratama BelumAda", "UP Tidore", "Ahli K3 Kimia Pembangkit", "VO Pembinaan K3 Kemnaker"],
        [7, "9988772Y", "Kevin Sanjaya BelumAda", "UP Tidore", "Sertifikasi Operator Boiler Kelas 1", "VO Pembinaan K3 Kemnaker"],
    ]
    save_xlsx(
        audit_xlsx,
        rows_audit,
        head=head_audit,
        note=["File simulasi kiriman Admin Unit Pembangkit untuk diuji pada fitur: Monitoring Sertifikasi -> Cek Massal / Audit Excel -> Tab Audit File Excel."],
    )

    # 4. File Excel Sinkronisasi Mutasi SDM (Ellipse / GSheets)
    ellipse_xlsx = os.path.join(out_dir, "04_Sinkronisasi_Mutasi_SDM_Ellipse_Nov2026.xlsx")
    head_ellipse = [
        "NID", "Nama_Lengkap", "Email_Korporat", "Kode_Jabatan", "Unit_Kerja",
        "Direktorat", "Subdit", "Fungsi", "Jenjang", "Tgl_Mutasi", "Status_Aktif",
    ]
    rows_ellipse = [
        # 3 Pegawai Lama mengalami Mutasi Unit Kerja / Jabatan
        ["9924001A", "Ahmad Dafa Salam", _team_email("dafa"), "JBT-TDC-02", "UP Paiton",
         "Direktorat Operasi", "Subdit Pembangkitan", "Operasi & Pemeliharaan", "Spesialis Madya", acuan.isoformat(), "AKTIF"],
        ["9924002B", "Muhammad Fawwaz Dhawi", _team_email("fawaz"), "JBT-TDC-02", "UP Gresik",
         "Direktorat Operasi", "Subdit Pembangkitan", "Pemeliharaan Mekanik", "Spesialis Utama", acuan.isoformat(), "AKTIF"],
        ["9926001A", "Hendra Wijaya", _team_email("dafa", "exp1"), "JBT-MGT-01", "UP Muara Karang",
         "Direktorat Operasi", "Subdit Kit Thermal", "Pemeliharaan Turbin", "Supervisor Atas", acuan.isoformat(), "AKTIF"],
        # 2 Pegawai Baru Masuk dari Rekrutmen / Mutasi Masuk
        ["9926091X", "Bagaskara Putra Mandiri", _team_email("dafa", "baru1"), "JBT-KIT-01", "UP Brantas",
         "Direktorat Operasi", "Subdit EBT", "Pemeliharaan Listrik", "Pelaksana Madya", acuan.isoformat(), "AKTIF"],
        ["9926092Y", "Nabila Putri Maharani", _team_email("fawaz", "baru2"), "JBT-TDC-01", "UP Grati",
         "Direktorat SDM", "Divisi TDC", "Perencanaan Diklat", "Analis Muda", acuan.isoformat(), "AKTIF"],
        # 1 Pegawai Lama Nonaktif / Purna Tugas
        ["9926014N", "Lukman Hakim Siregar", _team_email("theo", "akt2"), "JBT-KIT-01", "UP Muara Karang",
         "Direktorat Operasi", "Subdit Pembangkitan", "Operasi Generator", "Pelaksana Utama", acuan.isoformat(), "NONAKTIF"],
    ]
    save_xlsx(
        ellipse_xlsx,
        rows_ellipse,
        head=head_ellipse,
        note=[
            "File simulasi Export Master SDM Ellipse bulanan untuk diuji pada menu: Data Pegawai -> Sinkronisasi Mutasi SDM (Ellipse / GSheets).",
            "- 3 Pegawai Mutasi Unit Kerja: Ahmad Dafa Salam (Divisi TDC Pusat -> UP Paiton), Muhammad Fawwaz Dhawi (Divisi TDC Pusat -> UP Gresik), Hendra Wijaya (UP Gresik -> UP Muara Karang).",
            "- 2 Pegawai Baru Masuk: Bagaskara Putra Mandiri (9926091X) & Nabila Putri Maharani (9926092Y).",
            "- 1 Pegawai Nonaktif / Purna Tugas: Lukman Hakim Siregar (9926014N) -> masuk ke Arsip Pegawai Nonaktif.",
        ],
    )
    return len(master_rows), len(pdf_targets)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--acuan", help="Tanggal acuan YYYY-MM-DD (default hari ini WIB)")
    ap.add_argument("--out", default=os.path.join(ROOT, "data_uji"))
    ap.add_argument("--tanpa-pdf", action="store_true")
    a = ap.parse_args()
    if a.acuan:
        acuan = date.fromisoformat(a.acuan)
    else:
        from config.timeutil import today_wib
        acuan = today_wib()
    files, pdfs, _ = build(acuan, a.out, with_pdf=not a.tanpa_pdf)
    write_readme(a.out, acuan, files, pdfs)

    # Buat paket lengkap di data/uji/ (dan salin juga ke data_uji/)
    out_data_uji = os.path.join(ROOT, "data", "uji")
    n_rows, n_pdfs = build_demo_mas_risanto(acuan, out_data_uji)
    build_demo_mas_risanto(acuan, a.out)
    print(f"{len(files)} berkas skenario + {len(pdfs)} PDF dibuat di {a.out}")
    print(f"Paket Demo Mas Risanto ({n_rows} baris master + {n_pdfs} PDF + Audit WA/Excel + Mutasi Ellipse) dibuat di {out_data_uji} (acuan {acuan.isoformat()})")


if __name__ == "__main__":
    main()
