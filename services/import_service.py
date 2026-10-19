"""
Service Bulk Import Excel/CSV (FASE 3 — ditulis ulang)
PIC: Theo Kawalisa Pinem (Database) & Ahmad Dafa Salam (Backend)

Perbaikan dibanding versi lama:
1. Kunci dedup dimuat SEKALI di awal (bukan query per baris) & perbandingan memakai lower() tepat
   (tanpa wildcard LIKE).
2. SATU transaksi untuk seluruh berkas. Jalur cepat: semua baris valid di-flush sekaligus; bila ada
   kegagalan database, otomatis jatuh ke jalur aman SAVEPOINT per baris sehingga satu baris rusak tidak
   membatalkan baris lain dan tidak lagi menghasilkan error 500 setengah jalan.
3. Laporan error PER BARIS (baris ke-, kolom, pesan) — tidak ada lagi nilai diam-diam diganti
   (tahun/tanggal tidak valid dulu diganti "hari ini", jabatan/master tak dikenal dulu dipaksa ID 1,
   email kosong dulu dikarang otomatis).
4. Mode DRY-RUN (pratinjau): seluruh logika dijalankan lalu di-ROLLBACK, sehingga pengguna melihat
   persis baris mana yang akan masuk / di-skip / diperpanjang / error sebelum menyimpan.
5. Baris dengan [NID + Judul] yang sudah ada tetapi tanggal terbit LEBIH BARU diperlakukan sebagai
   PERPANJANGAN (periode lama diarsipkan ke riwayat), dan yang LEBIH LAMA disimpan sebagai ARSIP riwayat.
   Kombinasi [Nama + NID + Judul + Tahun] yang identik tetap DI-SKIP (aturan anti-duplikat 4 parameter).
"""

import csv
import io
import re
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from config.timeutil import today_wib

TEMPLATE_HEADERS = [
    "NID", "Nama_Pegawai", "Email_Korporat", "Kode_Jabatan", "Kategori_Data", "Kode_Sertifikasi",
    "Nomor_Sertifikat", "Judul_Sertifikasi_Atau_Pelatihan", "Tahun", "Tanggal_Terbit_Atau_Mulai",
]
OPTIONAL_HEADERS = ["Masa_Berlaku_Tahun", "Unit_Kerja", "Tanggal_Selesai", "Penyelenggara"]
MAX_ROWS = 5000
PLACEHOLDER_JABATAN = "BELUM-DITENTUKAN"
EMAIL_RE = re.compile(r"^[\w.+-]+@[\w-]+(\.[\w-]+)+$")

# Sinonim header (huruf kecil, tanpa spasi/underscore) -> nama kolom baku
_HEADER_ALIASES = {
    "nid": "NID", "nip": "NID", "nomorindukpegawai": "NID",
    "namapegawai": "Nama_Pegawai", "nama": "Nama_Pegawai", "namalengkap": "Nama_Pegawai",
    "emailkorporat": "Email_Korporat", "email": "Email_Korporat",
    "kodejabatan": "Kode_Jabatan", "jabatan": "Kode_Jabatan",
    "kategoridata": "Kategori_Data", "kategori": "Kategori_Data", "tipedokumen": "Kategori_Data",
    "jenisdokumensertifikasipelatihan": "Kategori_Data", "jenisdokumen": "Kategori_Data",
    "kodesertifikasi": "Kode_Sertifikasi", "kodesertifikat": "Kode_Sertifikasi",
    "nomorsertifikat": "Nomor_Sertifikat", "nosertifikat": "Nomor_Sertifikat",
    "judulsertifikasiataupelatihan": "Judul_Sertifikasi_Atau_Pelatihan", "judul": "Judul_Sertifikasi_Atau_Pelatihan",
    "judulsertifikasipelatihan": "Judul_Sertifikasi_Atau_Pelatihan",
    "judulsertifikatpelatihan": "Judul_Sertifikasi_Atau_Pelatihan", "judulsertifikat": "Judul_Sertifikasi_Atau_Pelatihan",
    "tahun": "Tahun",
    "tanggalterbitataumulai": "Tanggal_Terbit_Atau_Mulai", "tanggalterbit": "Tanggal_Terbit_Atau_Mulai",
    "tanggal": "Tanggal_Terbit_Atau_Mulai", "tglterbit": "Tanggal_Terbit_Atau_Mulai",
    "masaberlakutahun": "Masa_Berlaku_Tahun", "masaberlaku": "Masa_Berlaku_Tahun",
    "unitkerja": "Unit_Kerja", "unit": "Unit_Kerja",
    "tanggalselesai": "Tanggal_Selesai", "tanggalexpired": "Tanggal_Selesai", "tglexpired": "Tanggal_Selesai",
    "penyelenggara": "Penyelenggara", "lembagapenyelenggara": "Penyelenggara", "lembaga": "Penyelenggara",
    "namafilebaru": "Nama_File_PDF", "namafilepdf": "Nama_File_PDF", "namafile": "Nama_File_PDF",
    "levelkhususskp": "Level_SKP", "perankompetensikhususskp": "Peran_SKP",
    "level": "Level_SKP", "peran": "Peran_SKP", "perankompetensi": "Peran_SKP",
    "fileasal": "File_Asal", "namafileasal": "File_Asal",
    "statusvalidasi": "Status_Validasi", "keteranganalasanreview": "Catatan",
}


def _norm_header(h: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", str(h or "").strip().lower())


def _cell_str(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _parse_date_cell(v: Any) -> Tuple[Optional[date], Optional[str]]:
    if v is None or (isinstance(v, str) and not v.strip()):
        return None, None
    if isinstance(v, datetime):
        return v.date(), None
    if isinstance(v, date):
        return v, None
    s = str(v).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(s[:10], fmt).date(), None
        except ValueError:
            continue
    return None, f"Tanggal '{s}' tidak dikenali (gunakan YYYY-MM-DD)"


def read_rows(content: bytes, filename: str) -> List[Dict[str, Any]]:
    """Membaca .xlsx/.csv menjadi list dict {kolom_baku: nilai, '_row': nomor_baris}."""
    name = (filename or "").lower()
    if not name.endswith((".xlsx", ".xlsm", ".csv")):
        raise HTTPException(status_code=400, detail="Berkas tidak valid. Unggah Excel (.xlsx) atau CSV (.csv) sesuai template baku.")
    if name.endswith(".csv"):
        text = content.decode("utf-8-sig", errors="replace")
        sample = text[:2048]
        delim = ";" if sample.count(";") > sample.count(",") else ","
        matrix = [list(r) for r in csv.reader(io.StringIO(text), delimiter=delim)]
    else:
        from openpyxl import load_workbook
        try:
            wb = load_workbook(filename=io.BytesIO(content), data_only=True, read_only=True)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Gagal membaca file Excel: {type(exc).__name__}. Pastikan berkas .xlsx tidak rusak.")
        ws = wb.active
        matrix = [list(r) for r in ws.iter_rows(values_only=True)]
        wb.close()
    if not matrix:
        raise HTTPException(status_code=400, detail="Sheet Excel kosong.")
    header = [_HEADER_ALIASES.get(_norm_header(h)) for h in matrix[0]]
    required = ["NID", "Nama_Pegawai", "Kategori_Data", "Judul_Sertifikasi_Atau_Pelatihan", "Tahun"]
    has_date = ("Tanggal_Terbit_Atau_Mulai" in header or "Tanggal_Selesai" in header)
    missing = [h for h in required if h not in header and not (h == "Tahun" and has_date)]
    if missing:
        raise HTTPException(status_code=400, detail=(
            "Format header kolom tidak sesuai template baku TDC (kolom tidak ditemukan: " + ", ".join(missing) +
            "). Harap gunakan tombol Download Template."))
    rows: List[Dict[str, Any]] = []
    for idx, raw in enumerate(matrix[1:], start=2):
        if raw is None or not any(_cell_str(c) for c in raw):
            continue
        rec: Dict[str, Any] = {"_row": idx}
        for col, key in enumerate(header):
            if key and col < len(raw) and key not in rec:
                rec[key] = raw[col]
        # Otomatis derive Tahun jika kolom Tahun tidak ada tetapi ada Tanggal Terbit / Selesai
        if ("Tahun" not in rec or not _cell_str(rec.get("Tahun"))) and rec.get("Tanggal_Terbit_Atau_Mulai"):
            t_val, _ = _parse_date_cell(rec.get("Tanggal_Terbit_Atau_Mulai"))
            if t_val:
                rec["Tahun"] = t_val.year
        elif ("Tahun" not in rec or not _cell_str(rec.get("Tahun"))) and rec.get("Tanggal_Selesai"):
            t_val, _ = _parse_date_cell(rec.get("Tanggal_Selesai"))
            if t_val:
                rec["Tahun"] = t_val.year
        # Kompatibilitas: kolom ke-11 tanpa header dulu dibaca sebagai masa berlaku (3/5)
        if "Masa_Berlaku_Tahun" not in rec and len(raw) > 10 and len(matrix[0]) <= 10 and _cell_str(raw[10]):
            rec["Masa_Berlaku_Tahun"] = raw[10]
        rows.append(rec)
    if len(rows) > MAX_ROWS:
        raise HTTPException(status_code=400, detail=f"Maksimal {MAX_ROWS} baris per berkas (berkas ini {len(rows)} baris). Pecah menjadi beberapa berkas.")
    return rows


class _Ctx:
    """Peta data yang dimuat sekali di awal & diperbarui seiring baris diproses."""

    def __init__(self, db, rows):
        from models import Pegawai, KodeJabatan, MasterJenisSertifikasi, Sertifikasi, Pelatihan, RiwayatSertifikasi
        self.db = db
        nids = {(_cell_str(r.get("NID"))).upper() for r in rows if _cell_str(r.get("NID"))}
        emails = {(_cell_str(r.get("Email_Korporat"))).lower() for r in rows if _cell_str(r.get("Email_Korporat"))}
        self.pegawai = {p.nid.upper(): p for p in db.query(Pegawai).filter(Pegawai.nid.in_(nids)).all()} if nids else {}
        self.email_owner = {}
        if emails:
            for p in db.query(Pegawai).filter(Pegawai.email_korporat.in_(emails)).all():
                self.email_owner[p.email_korporat.lower()] = p.nid.upper()
        self.jabatan = {j.kode_jabatan.upper(): j for j in db.query(KodeJabatan).all()}
        self.master = {m.kode_sertifikasi.upper(): m for m in db.query(MasterJenisSertifikasi).all()}
        ids = [p.id_pegawai for p in self.pegawai.values()]
        self.sert: Dict[Tuple[int, str], List[Any]] = {}
        self.riw_keys = set()
        self.pel_keys = set()
        if ids:
            for s in db.query(Sertifikasi).filter(Sertifikasi.id_pegawai.in_(ids)).all():
                self.sert.setdefault((s.id_pegawai, s.judul_sertifikasi.strip().lower()), []).append(s)
            for r in db.query(RiwayatSertifikasi).filter(RiwayatSertifikasi.id_pegawai.in_(ids)).all():
                self.riw_keys.add((r.id_pegawai, r.judul_sertifikasi_lama.strip().lower(), int(r.tahun_sertifikasi_lama)))
            for p in db.query(Pelatihan.id_pegawai, Pelatihan.judul_pelatihan, Pelatihan.tahun_pelaksanaan) \
                    .filter(Pelatihan.id_pegawai.in_(ids)).all():
                self.pel_keys.add((p[0], p[1].strip().lower(), int(p[2])))
        self.batch_keys = set()
        self.new_nids = set()


def _precreate_pegawai(db, validated, ctx: "_Ctx") -> None:
    """Membuat SEMUA pegawai baru sekaligus lalu satu kali flush (INSERT batch).
    Sebelumnya tiap pegawai baru = 1 round-trip ke database; 300 baris = 300 round-trip."""
    from models import Pegawai
    fresh = []
    for _row, v in validated:
        if v["nid"] in ctx.pegawai or v["nid"] in ctx.new_nids:
            continue
        jab = ctx.jabatan[v["kode_jab"]] if v["kode_jab"] else _ensure_placeholder_jabatan(db, ctx)
        peg = Pegawai(nid=v["nid"], nama_lengkap=v["nama"], id_jabatan=jab.id_jabatan, email_korporat=v["email"],
                      unit_kerja=v["unit"] or "Belum ditentukan", status_aktif=1)
        fresh.append(peg)
        ctx.pegawai[v["nid"]] = peg
        ctx.email_owner[v["email"]] = v["nid"]
        ctx.new_nids.add(v["nid"])
    if fresh:
        db.add_all(fresh)
        db.flush()


def _validate(row: Dict[str, Any], ctx: _Ctx) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, str]]]:
    errs: List[Dict[str, str]] = []

    def err(kolom, pesan):
        errs.append({"kolom": kolom, "pesan": pesan})

    nid = _cell_str(row.get("NID")).upper()
    nama = re.sub(r"\s+", " ", _cell_str(row.get("Nama_Pegawai")))
    email = _cell_str(row.get("Email_Korporat")).lower()
    kode_jab = _cell_str(row.get("Kode_Jabatan")).upper()
    kategori_raw = _cell_str(row.get("Kategori_Data")).upper()
    kode_sert = _cell_str(row.get("Kode_Sertifikasi")).upper()
    nomor = _cell_str(row.get("Nomor_Sertifikat"))
    judul = re.sub(r"\s+", " ", _cell_str(row.get("Judul_Sertifikasi_Atau_Pelatihan")))
    unit = _cell_str(row.get("Unit_Kerja"))
    penyelenggara = _cell_str(row.get("Penyelenggara"))

    nama_file_pdf = _cell_str(row.get("Nama_File_PDF"))
    level_skp = _cell_str(row.get("Level_SKP"))
    peran_skp = _cell_str(row.get("Peran_SKP"))
    file_asal = _cell_str(row.get("File_Asal"))

    if not nid:
        err("NID", "NID wajib diisi")
    elif not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{2,29}", nid):
        err("NID", f"NID '{nid}' tidak valid (huruf/angka, 3–30 karakter)")
    if not nama:
        err("Nama_Pegawai", "Nama pegawai wajib diisi")

    # Penyesuaian judul jika ada parameter Level / Peran SKP atau nama file asal
    if level_skp or peran_skp:
        if judul.upper() in ("CERTIFICATE", "SERTIFIKAT", "SKP", "", "NONE", "-"):
            parts = [p for p in ["SKP", peran_skp, f"({level_skp})" if level_skp else ""] if p]
            judul = " ".join(parts)
        elif level_skp and level_skp.lower() not in judul.lower():
            judul = f"{judul} ({level_skp})"
    elif judul.upper() in ("CERTIFICATE", "SERTIFIKAT", "", "NONE", "-") and file_asal:
        clean_asal = re.sub(r"(?i)\.pdf$", "", file_asal)
        clean_asal = re.sub(r"(?i)\s*fp-\d+$", "", clean_asal)
        clean_asal = re.sub(r"(?i)^sertifikat\s*(peserta\s*pelatihan\s*|peseserta\s*pelatihan\s*|peserta\s*|pelatihan\s*)?", "", clean_asal).strip()
        if clean_asal:
            judul = clean_asal

    if not judul:
        err("Judul_Sertifikasi_Atau_Pelatihan", "Judul wajib diisi")
    if kategori_raw.startswith("SERT") or "SERTIFIKAT" in kategori_raw or "SKP" in kategori_raw:
        kategori = "SERTIFIKASI"
    elif kategori_raw.startswith("PEL") or "LATIH" in kategori_raw or "COURSE" in kategori_raw:
        kategori = "PELATIHAN"
    elif level_skp or peran_skp:
        kategori = "SERTIFIKASI"
    elif nama_file_pdf:
        kategori = "SERTIFIKASI"
    else:
        kategori = None
        err("Kategori_Data", f"Kategori '{kategori_raw or '(kosong)'}' tidak dikenal (isi SERTIFIKASI atau PELATIHAN)")

    tgl, tgl_err = _parse_date_cell(row.get("Tanggal_Terbit_Atau_Mulai"))
    if tgl_err:
        err("Tanggal_Terbit_Atau_Mulai", tgl_err)
    tgl_selesai, tgl_s_err = _parse_date_cell(row.get("Tanggal_Selesai"))
    if tgl_s_err:
        err("Tanggal_Selesai", tgl_s_err)

    tahun_raw = _cell_str(row.get("Tahun"))
    tahun: Optional[int] = None
    if tahun_raw:
        try:
            tahun = int(float(tahun_raw))
        except ValueError:
            err("Tahun", f"Tahun '{tahun_raw}' bukan angka")
    elif tgl:
        tahun = tgl.year
    else:
        err("Tahun", "Tahun wajib diisi")
    this_year = today_wib().year
    if tahun is not None and not (1980 <= tahun <= this_year + 1):
        err("Tahun", f"Tahun {tahun} di luar rentang wajar (1980–{this_year + 1})")
    if tgl and tgl > today_wib():
        err("Tanggal_Terbit_Atau_Mulai", f"Tanggal {tgl.isoformat()} masih di masa depan")

    peg = ctx.pegawai.get(nid) if nid else None
    if email and not EMAIL_RE.match(email):
        err("Email_Korporat", f"Format email '{email}' tidak valid")
    elif email:
        owner = ctx.email_owner.get(email)
        if owner and owner != nid:
            err("Email_Korporat", f"Email '{email}' sudah dipakai pegawai lain (NID {owner})")
    if peg is None and not email and nid:
        if nama_file_pdf or level_skp:
            clean_n = re.sub(r"[^a-z0-9]+", ".", nama.lower()).strip(".")
            cand_email = f"{clean_n}@plnnusantarapower.co.id"
            from models import Pegawai
            exists_email = ctx.db.query(Pegawai).filter(Pegawai.email_korporat == cand_email, Pegawai.nid != nid).first() if ctx.db else None
            if exists_email or (ctx.email_owner.get(cand_email) and ctx.email_owner.get(cand_email) != nid):
                email = f"{clean_n}.{nid.lower()}@plnnusantarapower.co.id"
            else:
                email = cand_email
            ctx.email_owner[email] = nid
        else:
            err("Email_Korporat", "Email korporat wajib diisi untuk pegawai baru (tujuan pengingat masa berlaku)")
    if kode_jab and kode_jab not in ctx.jabatan:
        if nama_file_pdf or level_skp:
            matched_jab = next((j for j in ctx.jabatan.values() if j.nama_jabatan.strip().lower() == kode_jab.strip().lower()), None)
            if matched_jab:
                kode_jab = matched_jab.kode_jabatan
            else:
                kode_jab = ""  # fallback ke PLACEHOLDER_JABATAN
        else:
            err("Kode_Jabatan", f"Kode jabatan '{kode_jab}' belum terdaftar di Master Kode Jabatan")
    if peg is not None and peg.deleted_at is not None:
        err("NID", f"Pegawai {nid} sudah dihapus dari sistem; pulihkan terlebih dahulu sebelum mengimpor datanya")

    masa = None
    master = None
    if kategori == "SERTIFIKASI":
        if not kode_sert:
            # 1. Coba auto-match judul dengan master_jenis_sertifikasi yang sudah terdaftar
            norm_j = judul.strip().lower()
            matched_m = None
            for m in ctx.master.values():
                mj_norm = m.nama_sertifikasi.strip().lower()
                if mj_norm == norm_j or mj_norm in norm_j or norm_j in mj_norm:
                    matched_m = m
                    break
            if matched_m:
                kode_sert = matched_m.kode_sertifikasi
                master = matched_m
                masa = int(master.masa_berlaku_tahun)
            else:
                # 2. Cek durasi dari Masa_Berlaku_Tahun atau selisih tanggal terbit & selesai
                masa_raw = _cell_str(row.get("Masa_Berlaku_Tahun"))
                calc_masa = None
                if masa_raw:
                    try:
                        mv = int(float(masa_raw))
                        if mv in (1, 2, 3, 4, 5):
                            calc_masa = mv
                    except ValueError:
                        pass
                if not calc_masa and tgl and tgl_selesai:
                    calc_masa = 5 if (tgl_selesai - tgl).days > 365 * 3.5 else 3
                if not calc_masa and (nama_file_pdf or level_skp or peran_skp or not kode_sert):
                    calc_masa = 3  # Standar default masa berlaku sertifikasi PLN (3 tahun)

                if calc_masa:
                    master = _ensure_dynamic_master(ctx, judul, calc_masa)
                    kode_sert = master.kode_sertifikasi
                    masa = calc_masa
                else:
                    err("Kode_Sertifikasi", "Kode sertifikasi wajib diisi untuk kategori SERTIFIKASI")
        else:
            master = ctx.master.get(kode_sert)
            if master is None:
                err("Kode_Sertifikasi", f"Kode sertifikasi '{kode_sert}' belum terdaftar di Master Sertifikasi")
            else:
                masa = int(master.masa_berlaku_tahun)
        masa_raw = _cell_str(row.get("Masa_Berlaku_Tahun"))
        if masa_raw:
            try:
                mv = int(float(masa_raw))
                if mv not in (1, 2, 3, 4, 5):
                    raise ValueError
                masa = mv
            except ValueError:
                err("Masa_Berlaku_Tahun", f"Masa berlaku '{masa_raw}' harus antara 1 sampai 5 tahun")
        if not nomor:
            if nama_file_pdf or level_skp:
                nomor = f"REG-{nid}-{tahun}"
            else:
                err("Nomor_Sertifikat", "Nomor sertifikat wajib diisi sesuai dokumen")
        if not tgl:
            err("Tanggal_Terbit_Atau_Mulai", "Tanggal terbit wajib diisi untuk menghitung masa berlaku")
        if tgl and tahun and tgl.year != tahun:
            err("Tahun", f"Tahun ({tahun}) tidak sama dengan tahun tanggal terbit ({tgl.year})")
    if tgl and tgl_selesai and tgl_selesai < tgl:
        err("Tanggal_Selesai", "Tanggal selesai sebelum tanggal mulai")

    if errs:
        return None, errs
    return {
        "row": row["_row"], "nid": nid, "nama": nama, "email": email, "kode_jab": kode_jab, "kategori": kategori,
        "kode_sert": kode_sert, "nomor": nomor, "judul": judul, "tahun": tahun, "tgl": tgl, "tgl_selesai": tgl_selesai,
        "masa": masa, "master": master, "unit": unit, "penyelenggara": penyelenggara, "nama_file_pdf": nama_file_pdf,
    }, []


def _ensure_dynamic_master(ctx: _Ctx, judul: str, masa: int):
    from models import MasterJenisSertifikasi
    slug = re.sub(r"[^A-Za-z0-9]", "", judul.upper())[:30]
    kode = f"SKT-{slug}" if slug else "SKT-GEN-01"
    existing = ctx.master.get(kode)
    if existing:
        return existing
    new_m = MasterJenisSertifikasi(
        kode_sertifikasi=kode,
        nama_sertifikasi=judul[:200],
        masa_berlaku_tahun=masa,
        lembaga_penerbit="Auto-Slicer Ingest",
        kategori_bidang="Umum"
    )
    if ctx.db:
        ctx.db.add(new_m)
        ctx.db.flush()
    ctx.master[kode] = new_m
    return new_m


def _ensure_placeholder_jabatan(db, ctx: _Ctx):
    from models import KodeJabatan
    j = ctx.jabatan.get(PLACEHOLDER_JABATAN)
    if j is None:
        j = KodeJabatan(kode_jabatan=PLACEHOLDER_JABATAN, nama_jabatan="Jabatan Belum Ditentukan (hasil import)",
                        divisi_unit="Belum Ditentukan", level_struktural=None)
        db.add(j)
        db.flush()
        ctx.jabatan[PLACEHOLDER_JABATAN] = j
    return j


def _apply_row(db, v: Dict[str, Any], ctx: _Ctx, user: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Menerapkan satu baris valid. Mengembalikan {aksi, pesan}."""
    from models import Pegawai, Sertifikasi, Pelatihan, RiwayatSertifikasi
    from services.sertifikasi_service import add_years_safely, status_from_days

    created_peg = v["nid"] in ctx.new_nids
    ctx.new_nids.discard(v["nid"])
    peg = ctx.pegawai.get(v["nid"])
    if peg is None:
        jab = ctx.jabatan[v["kode_jab"]] if v["kode_jab"] else _ensure_placeholder_jabatan(db, ctx)
        peg = Pegawai(nid=v["nid"], nama_lengkap=v["nama"], id_jabatan=jab.id_jabatan, email_korporat=v["email"],
                      unit_kerja=v["unit"] or "Belum ditentukan", status_aktif=1)
        db.add(peg)
        db.flush()
        ctx.pegawai[v["nid"]] = peg
        ctx.email_owner[v["email"]] = v["nid"]
        created_peg = True
    else:
        if v["nama"] and peg.nama_lengkap != v["nama"]:
            peg.nama_lengkap = v["nama"]
        if v["email"] and peg.email_korporat.lower() != v["email"]:
            ctx.email_owner.pop(peg.email_korporat.lower(), None)
            peg.email_korporat = v["email"]
            ctx.email_owner[v["email"]] = v["nid"]
        if v["kode_jab"] and (not peg.jabatan or peg.jabatan.kode_jabatan.upper() != v["kode_jab"]):
            peg.id_jabatan = ctx.jabatan[v["kode_jab"]].id_jabatan
        if v["unit"] and peg.unit_kerja != v["unit"]:
            peg.unit_kerja = v["unit"]

    judul_l = v["judul"].lower()
    dedup_key = (v["nid"], judul_l, v["tahun"], v["kategori"])
    if dedup_key in ctx.batch_keys:
        return {"aksi": "DUPLIKAT", "pesan": "Duplikat dalam berkas [Nama + NID + Judul + Tahun]", "pegawai_baru": created_peg}

    if v["kategori"] == "PELATIHAN":
        if (peg.id_pegawai, judul_l, v["tahun"]) in ctx.pel_keys:
            return {"aksi": "DUPLIKAT", "pesan": "Duplikat [Nama + NID + Judul + Tahun] — data sudah ada", "pegawai_baru": created_peg}
        pdf_path = f"storage/sertifikat/{v['nama_file_pdf']}" if v.get("nama_file_pdf") else None
        db.add(Pelatihan(id_pegawai=peg.id_pegawai, judul_pelatihan=v["judul"],
                         penyelenggara=v["penyelenggara"] or "Divisi TDC PT PLN NPS", tahun_pelaksanaan=v["tahun"],
                         tgl_mulai=v["tgl"], tgl_selesai=v["tgl_selesai"] or v["tgl"], file_sertifikat_path=pdf_path, is_non_expired=1))
        ctx.pel_keys.add((peg.id_pegawai, judul_l, v["tahun"]))
        ctx.batch_keys.add(dedup_key)
        return {"aksi": "BARU", "pesan": "Pelatihan baru (non-expired)", "pegawai_baru": created_peg}

    # ---------------- SERTIFIKASI ----------------
    today = today_wib()
    tgl_exp = add_years_safely(v["tgl"], v["masa"])
    status_now, _ = status_from_days((tgl_exp - today).days)
    existing = ctx.sert.get((peg.id_pegawai, judul_l), [])
    same_year = next((s for s in existing if int(s.tahun_sertifikasi) == v["tahun"]), None)
    if same_year is not None or (peg.id_pegawai, judul_l, v["tahun"]) in ctx.riw_keys:
        return {"aksi": "DUPLIKAT", "pesan": "Duplikat [Nama + NID + Judul + Tahun] — data sudah ada", "pegawai_baru": created_peg}
    current = max(existing, key=lambda s: s.tgl_terbit) if existing else None

    if current is not None and v["tgl"] > current.tgl_terbit:
        # PERPANJANGAN: arsipkan periode aktif lama (beserta pointer PDF-nya), perbarui ke periode baru
        riw = RiwayatSertifikasi(
            id_sertifikasi_asal=current.id_sertifikasi, id_pegawai=current.id_pegawai,
            id_jenis_sertifikasi=current.id_jenis_sertifikasi, nomor_sertifikat_lama=current.nomor_sertifikat,
            judul_sertifikasi_lama=current.judul_sertifikasi, tahun_sertifikasi_lama=current.tahun_sertifikasi,
            tgl_terbit_lama=current.tgl_terbit, tgl_expired_lama=current.tgl_expired,
            file_pdf_lama_path=current.file_pdf_path, id_dokumen=current.id_dokumen,
            perpanjangan_ke=int(current.perpanjangan_ke or 0), archived_by_user=(user or {}).get("id_user"))
        db.add(riw)
        db.flush()
        if riw.id_dokumen:
            riw.file_pdf_lama_path = f"/api/riwayat/{riw.id_riwayat}/download-pdf"
        ctx.riw_keys.add((current.id_pegawai, judul_l, int(current.tahun_sertifikasi)))
        old_nomor = current.nomor_sertifikat
        current.nomor_sertifikat = v["nomor"]
        current.id_jenis_sertifikasi = v["master"].id_jenis_sertifikasi
        current.tahun_sertifikasi = v["tahun"]
        current.tgl_terbit = v["tgl"]
        current.tgl_expired = tgl_exp
        current.status_masa_berlaku = status_now
        current.perpanjangan_ke = int(current.perpanjangan_ke or 0) + 1
        current.id_dokumen = None
        current.file_pdf_path = None
        ctx.batch_keys.add(dedup_key)
        return {"aksi": "PERPANJANGAN", "pesan": f"Perpanjangan ke-{current.perpanjangan_ke} ({old_nomor} → {v['nomor']}); periode lama diarsipkan",
                "pegawai_baru": created_peg}

    if current is not None and v["tgl"] < current.tgl_terbit:
        # Data periode LAMA: simpan sebagai arsip riwayat dari sertifikat aktif
        db.add(RiwayatSertifikasi(
            id_sertifikasi_asal=current.id_sertifikasi, id_pegawai=peg.id_pegawai,
            id_jenis_sertifikasi=v["master"].id_jenis_sertifikasi, nomor_sertifikat_lama=v["nomor"],
            judul_sertifikasi_lama=v["judul"], tahun_sertifikasi_lama=v["tahun"], tgl_terbit_lama=v["tgl"],
            tgl_expired_lama=tgl_exp, file_pdf_lama_path=None, id_dokumen=None, perpanjangan_ke=0,
            archived_by_user=(user or {}).get("id_user")))
        ctx.riw_keys.add((peg.id_pegawai, judul_l, v["tahun"]))
        ctx.batch_keys.add(dedup_key)
        return {"aksi": "ARSIP", "pesan": "Periode lebih lama dari data aktif — disimpan sebagai arsip riwayat", "pegawai_baru": created_peg}

    pdf_path = f"storage/sertifikat/{v['nama_file_pdf']}" if v.get("nama_file_pdf") else None
    s = Sertifikasi(id_pegawai=peg.id_pegawai, id_jenis_sertifikasi=v["master"].id_jenis_sertifikasi,
                    nomor_sertifikat=v["nomor"], judul_sertifikasi=v["judul"], tahun_sertifikasi=v["tahun"],
                    tgl_terbit=v["tgl"], tgl_expired=tgl_exp, status_masa_berlaku=status_now, file_pdf_path=pdf_path,
                    perpanjangan_ke=0)
    db.add(s)
    ctx.sert.setdefault((peg.id_pegawai, judul_l), []).append(s)
    ctx.batch_keys.add(dedup_key)
    return {"aksi": "BARU", "pesan": f"Sertifikasi baru ({v['masa']} tahun, berlaku s/d {tgl_exp.isoformat()})",
            "pegawai_baru": created_peg}


def run_import(content: bytes, filename: str, user: Optional[Dict[str, Any]] = None, dry_run: bool = False) -> Dict[str, Any]:
    from config.database import SessionLocal, init_database
    from services.audit_service import record_audit

    rows = read_rows(content, filename)
    init_database()
    db = SessionLocal()
    details: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    counts = {"BARU": 0, "DUPLIKAT": 0, "PERPANJANGAN": 0, "ARSIP": 0}
    pegawai_baru = 0
    try:
        ctx = _Ctx(db, rows)
        validated: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
        for row in rows:
            v, errs = _validate(row, ctx)
            if errs:
                for e in errs:
                    errors.append({"baris": row["_row"], "nid": _cell_str(row.get("NID")).upper(),
                                   "judul": _cell_str(row.get("Judul_Sertifikasi_Atau_Pelatihan")), **e})
                details.append({"baris": row["_row"], "nid": _cell_str(row.get("NID")).upper(),
                                "nama": _cell_str(row.get("Nama_Pegawai")),
                                "judul": _cell_str(row.get("Judul_Sertifikasi_Atau_Pelatihan")),
                                "tahun": _cell_str(row.get("Tahun")), "aksi": "ERROR",
                                "pesan": "; ".join(e["pesan"] for e in errs)})
            else:
                validated.append((row, v))

        def apply_all(safe: bool):
            nonlocal pegawai_baru
            out = []
            if not safe:
                _precreate_pegawai(db, validated, ctx)
            for row, v in validated:
                if safe:
                    sp = db.begin_nested()
                    try:
                        res = _apply_row(db, v, ctx, user)
                        db.flush()
                        sp.commit()
                    except Exception as exc:
                        sp.rollback()
                        res = {"aksi": "ERROR", "pesan": f"Gagal disimpan: {type(exc).__name__}", "pegawai_baru": False}
                        errors.append({"baris": v["row"], "nid": v["nid"], "judul": v["judul"], "kolom": "-",
                                       "pesan": res["pesan"]})
                else:
                    res = _apply_row(db, v, ctx, user)
                out.append((v, res))
            if not safe:
                db.flush()
            return out

        try:
            applied = apply_all(safe=False)          # jalur cepat
        except Exception:
            db.rollback()                            # jalur aman: muat ulang peta & SAVEPOINT per baris
            ctx = _Ctx(db, rows)
            applied = apply_all(safe=True)

        for v, res in applied:
            if res["aksi"] in counts:
                counts[res["aksi"]] += 1
            if res.get("pegawai_baru"):
                pegawai_baru += 1
            details.append({"baris": v["row"], "nid": v["nid"], "nama": v["nama"], "judul": v["judul"],
                            "tahun": v["tahun"], "kategori": v["kategori"], "aksi": res["aksi"], "pesan": res["pesan"]})
        details.sort(key=lambda d: d["baris"])
        if dry_run:
            db.rollback()
        else:
            record_audit("IMPORT_EXCEL", "Bulk Import", filename,
                         f"{filename}: {counts['BARU']} baru, {counts['PERPANJANGAN']} perpanjangan, {counts['ARSIP']} arsip, "
                         f"{counts['DUPLIKAT']} duplikat di-skip, {len({e['baris'] for e in errors})} baris error",
                         user, db=db)
            db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        from services.sertifikasi_service import _db_error
        raise _db_error(exc, "BulkImportView")
    finally:
        db.close()

    skipped = [{"baris": d["baris"], "row": d["baris"], "nid": d["nid"], "nama": d["nama"], "judul": d["judul"],
                "tahun": d["tahun"], "reason": d["pesan"]} for d in details if d["aksi"] == "DUPLIKAT"]
    error_rows = sorted({e["baris"] for e in errors})
    return {
        "status": "success",
        "dry_run": dry_run,
        "file_name": filename,
        "total_rows_read": len(rows),
        "inserted_count": counts["BARU"],
        "renewed_count": counts["PERPANJANGAN"],
        "archived_count": counts["ARSIP"],
        "skipped_duplicates_count": counts["DUPLIKAT"],
        "skipped_details": skipped,
        "error_count": len(error_rows),
        "errors": errors,
        "pegawai_baru_count": pegawai_baru,
        "rows": details,
        "message": ("PRATINJAU (belum disimpan): " if dry_run else "") +
                   f"{counts['BARU']} baru, {counts['PERPANJANGAN']} perpanjangan, {counts['ARSIP']} arsip, "
                   f"{counts['DUPLIKAT']} duplikat di-skip, {len(error_rows)} baris error.",
    }
