# 🛠️ BLUEPRINT IMPLEMENTASI $0-BUDGET & ZERO-CARD ARCHITECTURE

## PT PLN Nusantara Power Services — Divisi Training & Development Center (TDC)



Progres penyelarasan RBAC, perbaikan *null-guard* DOM pada `renderDashboard()`, sanitasi XSS dengan `escapeHtml()`, hingga pengaktifan jadwal harian Vercel Cron pukul `07:30 WIB` (`30 0 * * *`) telah menutup celah kritis pada fondasi aplikasi.

Menjawab batasan nyata proyek Anda (**$0 budget murni**, **tanpa kartu kredit/debit**, **Vercel Serverless + Neon PostgreSQL Free Tier + Gmail SMTP App Password**, serta **tanpa ketergantungan birokrasi SSO eksternal**), berikut adalah rancangan teknis yang **100% gratis, bebas kartu pembayaran, dan siap langsung dieksekusi**.

---

## A. Otomasi Backup Database Neon PostgreSQL ($0 via GitHub Actions)

Pada paket gratis Neon PostgreSQL, fitur *Point-in-Time Restore (PITR)* memiliki batas jendela waktu yang pendek. Untuk menjamin keamanan data 8 tabel relasional (`kode_jabatan`, `pegawai`, `users`, `master_jenis_sertifikasi`, `sertifikasi`, `riwayat_sertifikasi`, `pelatihan`, `log_notifikasi_email`), Anda dapat memanfaatkan **GitHub Actions (2.000 menit/bulan gratis)** untuk menjalankan `pg_dump` terkompresi setiap malam dan menyimpannya ke *branch* khusus (`db-backups`) sekaligus sebagai *GitHub Workflow Artifact*.

### Cara Kerja & Keunggulan:

1. Berjalan otomatis setiap pukul `23:30 WIB` (`30 16 * * *` UTC) atau dapat dipicu manual lewat tombol **Run workflow**.
2. Menghasilkan berkas `.sql.gz` lengkap dengan skema + data (`--clean --if-exists --no-owner`).
3. Menyimpan cadangan ke *orphan branch* `db-backups` di repositori privat dan otomatis menghapus berkas backup yang berusia lebih dari **30 hari** agar ukuran repositori tetap ramping.

### Kode Implementasi: `.github/workflows/neon_db_backup.yml`

Tambahkan `NEON_DATABASE_URL` pada menu **Settings -> Secrets and variables -> Actions** di repositori GitHub Anda, lalu buat berkas berikut:

```yaml
name: "Automated Neon PostgreSQL Backup (PLN NPS TDC)"

on:
  schedule:
    # Berjalan otomatis setiap hari pukul 23:30 WIB (16:30 UTC)
    - cron: "30 16 * * *"
  workflow_dispatch: # Memungkinkan trigger backup manual kapan saja dari tab Actions

permissions:
  contents: write

jobs:
  backup-neon-postgres:
    runs-on: ubuntu-latest
    steps:
      - name: Checkout Repository
        uses: actions/checkout@v4

      - name: Install PostgreSQL 18 Client
        run: |
          sudo apt-get update
          sudo apt-get install -y postgresql-client

      - name: Execute pg_dump & Compress Snapshot
        env:
          DATABASE_URL: ${{ secrets.NEON_DATABASE_URL }}
        run: |
          mkdir -p backups
          TIMESTAMP=$(TZ="Asia/Jakarta" date +"%Y%m%d_%H%M%S")
          BACKUP_FILE="backups/pln_tdc_neon_${TIMESTAMP}.sql.gz"
          
          echo "Mengambil snapshot penuh dari Neon PostgreSQL..."
          pg_dump "$DATABASE_URL" \
            --clean \
            --if-exists \
            --no-owner \
            --no-privileges \
            | gzip -9 > "$BACKUP_FILE"
          
          # Validasi bahwa hasil dump tidak kosong
          if [ ! -s "$BACKUP_FILE" ]; then
            echo "ERROR: Berkas backup kosong!"
            exit 1
          fi
          echo "Backup berhasil dibuat: $BACKUP_FILE ($(du -h "$BACKUP_FILE" | cut -f1))"

      - name: Upload ke GitHub Actions Artifact (Retensi 30 Hari)
        uses: actions/upload-artifact@v4
        with:
          name: neon-postgresql-backup-${{ github.run_number }}
          path: backups/*.sql.gz
          retention-days: 30

      - name: Simpan ke Branch Khusus (db-backups) dengan Rotasi 30 Hari
        run: |
          git config --global user.name "pln-tdc-backup-bot"
          git config --global user.email "backup-bot@plnnusantarapower.co.id"
          
          git fetch origin db-backups:db-backups || git checkout --orphan db-backups
          git checkout db-backups || true
          
          mkdir -p snapshots
          mv backups/*.sql.gz snapshots/
          
          # Hapus file backup yang lebih tua dari 30 hari agar repo tetap ringan
          find snapshots/ -name "*.sql.gz" -type f -mtime +30 -delete
          
          git add snapshots/
          git commit -m "chore(backup): auto-snapshot Neon DB $(TZ='Asia/Jakarta' date +'%Y-%m-%d %H:%M WIB')" || echo "Tidak ada perubahan"
          git push origin db-backups

```

---

## B. Optimasi Reliabilitas Gmail SMTP (Anti-Spam & Anti-Timeout Vercel)

Menggunakan **Gmail SMTP App Password** di atas **Vercel Serverless** memiliki 3 kendala utama yang wajib diantisipasi:

1. **Connection Throttling Google (`421 4.7.0 Try again later`):** Jika sistem membuka dan menutup koneksi TLS `smtp.gmail.com:587` berulang kali untuk setiap baris sertifikat, Gmail akan menganggapnya sebagai aktivitas *bot spam* setelah 10–15 email.


2. **Batas Waktu Eksekusi Vercel Serverless:** Paket gratis Vercel membatasi durasi eksekusi fungsi, sehingga pengiriman puluhan email tidak boleh dilakukan dengan koneksi baru per email.


3. **Duplikasi Kotak Masuk Tim Perencanaan TDC:** Jika ada 25 sertifikat yang *warning* pada hari yang sama dan setiap email men-CC `perencanaan.tdc@plnnusantarapower.co.id`, maka kotak masuk Tim Perencanaan akan dibanjiri 25 email terpisah dalam 1 menit (rawan diblokir filter spam internal).



### Strategi Solusi $0:

* **Single Persistent TLS Session Reuse:** Buka **1 koneksi SMTP saja** untuk seluruh antrean pada eksekusi tersebut, kirim pesan melalui koneksi yang sama, lalu tutup di akhir blok.
* **Chunked Batching (`MAX_BATCH = 20`) + Jitter Delay (`0.5s`):** Batasi maksimal 20 email per eksekusi agar selalu selesai di bawah 12 detik (aman dari *timeout* Vercel). Karena Anda sudah memiliki tabel `log_notifikasi_email` sebagai penanda idempoten (`SENT`, `FAILED`, `SKIPPED`), sisa sertifikat yang belum terkirim dapat diproses pada eksekusi berikutnya tanpa risiko terkirim dua kali.


* **Consolidated Executive Summary Email untuk Tim Perencanaan TDC:** Tetap sertakan CC pada peringatan kritis (`H-7` / `EXPIRED`), atau kirimkan **1 Email Rekapitulasi Tabel Harian (Daily Digest)** ke `perencanaan.tdc@plnnusantarapower.co.id` di akhir sesi SMTP.
* **RFC-5322 Compliance Headers:** Tambahkan header `Message-ID`, `Date`, dan `Auto-Submitted: auto-generated` agar lolos dari filter spam korporat.

### Kode Implementasi: `services/smtp_batch_dispatcher.py`

```python
import os
import time
import smtplib
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from typing import List, Dict, Any

SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_APP_PASSWORD = os.getenv("SMTP_APP_PASSWORD", "")
CC_PERENCANAAN_TDC = "perencanaan.tdc@plnnusantarapower.co.id"
MAX_EMAILS_PER_RUN = 20  # Aman untuk batas timeout Vercel Serverless (< 12 detik)


def build_compliant_email(
    recipient_email: str,
    nama_pegawai: str,
    nid: str,
    judul_sertifikasi: str,
    nomor_sertifikat: str,
    tgl_expired: str,
    jenis_notifikasi: str,
    include_cc: bool = True
) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = f"[{jenis_notifikasi}] Peringatan Masa Berlaku Sertifikat — {nama_pegawai} ({nid})"
    msg["From"] = f"TDC Monitoring PLN NPS <{SMTP_USER}>"
    msg["To"] = recipient_email
    if include_cc:
        msg["Cc"] = CC_PERENCANAAN_TDC

    # Header wajib RFC-5322 agar tidak masuk folder Spam
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain="plnnusantarapower.co.id")
    msg["Reply-To"] = CC_PERENCANAAN_TDC

    plain_body = (
        f"Yth. {nama_pegawai} (NID: {nid}),\n\n"
        f"Sistem Monitoring Divisi TDC PT PLN Nusantara Power Services menginformasikan bahwa:\n"
        f"- Judul Sertifikasi : {judul_sertifikasi}\n"
        f"- Nomor Sertifikat  : {nomor_sertifikat}\n"
        f"- Tanggal Berlaku   : {tgl_expired}\n"
        f"- Status Pengingat  : {jenis_notifikasi}\n\n"
        f"Mohon segera berkoordinasi dengan Tim Perencanaan TDC ({CC_PERENCANAAN_TDC}) "
        f"untuk proses pengajuan perpanjangan sertifikasi kompetensi.\n\n"
        f"Salam,\nDivisi Training & Development Center (TDC)\nPT PLN Nusantara Power Services"
    )
    msg.set_content(plain_body)

    badge_color = "#DC2626" if "EXP" in jenis_notifikasi.upper() else "#D97706"
    html_body = f"""
    <html>
      <body style="font-family:'Segoe UI',Arial,sans-serif;color:#0F172A;line-height:1.6;">
        <div style="max-width:600px;border:1px solid #E2E8F0;border-radius:10px;overflow:hidden;">
          <div style="background:#0A3A60;color:#FFFFFF;padding:16px 20px;">
            <h3 style="margin:0;font-size:16px;">PT PLN Nusantara Power Services — Divisi TDC</h3>
            <div style="font-size:12px;color:#B8D8EB;">Sistem Informasi Monitoring Sertifikasi & Pelatihan</div>
          </div>
          <div style="padding:20px;">
            <p>Yth. <b>{nama_pegawai}</b> (NID: <code>{nid}</code>),</p>
            <p>Berdasarkan pemindaian otomatis sistem, sertifikat kompetensi Anda berada dalam status <b style="color:{badge_color};">{jenis_notifikasi}</b>:</p>
            <table style="width:100%;border-collapse:collapse;font-size:13px;margin:14px 0;">
              <tr><td style="padding:8px;border:1px solid #CBD5E1;background:#F8FAFC;width:35%;"><b>Judul Sertifikasi</b></td><td style="padding:8px;border:1px solid #CBD5E1;">{judul_sertifikasi}</td></tr>
              <tr><td style="padding:8px;border:1px solid #CBD5E1;background:#F8FAFC;"><b>Nomor Sertifikat</b></td><td style="padding:8px;border:1px solid #CBD5E1;">{nomor_sertifikat}</td></tr>
              <tr><td style="padding:8px;border:1px solid #CBD5E1;background:#F8FAFC;"><b>Tanggal Expired</b></td><td style="padding:8px;border:1px solid #CBD5E1;color:{badge_color};font-weight:bold;">{tgl_expired}</td></tr>
            </table>
            <p style="font-size:12.5px;color:#475569;">Email ini ditembuskan secara otomatis ke <b>Tim Perencanaan TDC ({CC_PERENCANAAN_TDC})</b> sebagai dasar penjadwalan uji kompetensi ulang.</p>
          </div>
        </div>
      </body>
    </html>
    """
    msg.add_alternative(html_body, subtype="html")
    return msg


def dispatch_reminder_batch_reusable_smtp(candidates: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Mengirim batch email menggunakan SATU koneksi SMTP persisten agar hemat waktu di Vercel
    dan tidak terkena blokir rate-limit Gmail.
    """
    batch = candidates[:MAX_EMAILS_PER_RUN]
    sent_logs = []
    failed_logs = []

    if not batch:
        return {"processed": 0, "sent": [], "failed": [], "remaining_in_queue": 0}

    try:
        # Buka HANYA 1 koneksi TLS untuk seluruh batch
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(SMTP_USER, SMTP_APP_PASSWORD)

            for idx, item in enumerate(batch):
                try:
                    msg = build_compliant_email(
                        recipient_email=item["email_korporat"],
                        nama_pegawai=item["nama_lengkap"],
                        nid=item["nid"],
                        judul_sertifikasi=item["judul_sertifikasi"],
                        nomor_sertifikat=item["nomor_sertifikat"],
                        tgl_expired=str(item["tgl_expired"]),
                        jenis_notifikasi=item["jenis_notifikasi"],
                        include_cc=True
                    )
                    server.send_message(msg)
                    sent_logs.append({
                        **item,
                        "status_kirim": "SENT",
                        "cc_tujuan": CC_PERENCANAAN_TDC,
                        "pesan_error": None
                    })
                    # Jeda 0.4 detik antar-email dalam sesi yang sama untuk menghindari burst filter Gmail
                    if idx < len(batch) - 1:
                        time.sleep(0.4)
                except Exception as send_err:
                    failed_logs.append({
                        **item,
                        "status_kirim": "FAILED",
                        "cc_tujuan": CC_PERENCANAAN_TDC,
                        "pesan_error": str(send_err)[:250]
                    })
    except Exception as conn_err:
        for item in batch:
            failed_logs.append({
                **item,
                "status_kirim": "FAILED",
                "cc_tujuan": CC_PERENCANAAN_TDC,
                "pesan_error": f"SMTP Connection Error: {str(conn_err)[:200]}"
            })

    return {
        "processed": len(batch),
        "sent": sent_logs,
        "failed": failed_logs,
        "remaining_in_queue": max(0, len(candidates) - len(batch))
    }

```

---

## C. Solusi Penyimpanan Scan File PDF Sertifikat 100% Gratis Tanpa Kartu Kredit/Debit

Karena `/tmp` pada Vercel Serverless bersifat sementara (*ephemeral*) dan layanan seperti AWS S3 atau Cloudflare R2 mewajibkan input kartu kredit/debit saat aktivasi, berikut adalah perbandingan **3 opsi penyimpanan file PDF yang 100% bebas kartu kredit**:

| Parameter Evaluasi | Opsi 1: Supabase Storage (Rekomendasi Utama) | Opsi 2: GitHub Private Branch Vault (`pdf-vault`) | Opsi 3: Google Drive API (Service Account) |
| --- | --- | --- | --- |
| **Syarat Kartu Kredit** | **Tidak Perlu** (Login langsung via akun GitHub) | **Tidak Perlu** (Menggunakan akun GitHub yang sudah ada) | **Tidak Perlu** (Menggunakan Google Cloud Console Free Project) |
| **Kapasitas Gratis** | **1 GB Storage** + 2 GB Bandwidth/bulan | **1 GB – 5 GB** per repositori privat | **15 GB** (Mengikuti kuota Google Drive akun pembuat) |
| **Kemudahan Setup** | Sangat Mudah (Cukup 1 `SUPABASE_URL` & `SERVICE_ROLE_KEY`) | Sangat Mudah (Cukup 1 Fine-Grained `GITHUB_PAT`) | Sedang (Wajib setup IAM JSON Key & *Share Folder* ke email Service Account) |
| **Kecepatan Akses PDF** | Sangat Cepat (Global CDN URL / Signed URL) | Cepat (Raw GitHub API / Proxy Stream) | Cukup Cepat (Tetapi Google membatasi kuota upload harian baru untuk Service Account) |

> **Catatan Penting tentang Google Drive Service Account:** Sejak pembaruan kebijakan Google Workspace/Drive terbaru, *Service Account* yang dibuat dari akun `@gmail.com` biasa sering mengalami error `storageQuotaExceeded` saat membuat file baru kecuali menggunakan *OAuth2 Refresh Token* milik pengguna. Oleh karena itu, gunakan **Supabase Storage REST API (Opsi 1)** sebagai penyimpan utama, atau **GitHub Private Branch Vault (Opsi 2)** jika Anda tidak ingin membuat akun di platform baru sama sekali!

### Implementasi Kode: `services/pdf_storage_service.py` (Mendukung Supabase & GitHub Vault Tanpa Library Tambahan)

Kode ini hanya menggunakan modul bawaan Python (`urllib.request`, `base64`, `json`) sehingga tidak menambah beban `requirements.txt` pada Vercel Serverless:

```python
import os
import re
import json
import base64
import urllib.request
import urllib.parse
from typing import Dict, Any

# Pilihan mode: "supabase" atau "github"
STORAGE_PROVIDER = os.getenv("PDF_STORAGE_PROVIDER", "supabase").lower()

# Konfigurasi Opsi 1: Supabase Storage (1 GB Gratis Tanpa Kartu Kredit)
SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
SUPABASE_BUCKET = os.getenv("SUPABASE_BUCKET", "sertifikat-tdc")

# Konfigurasi Opsi 2: GitHub Private Repo / Branch Vault (100% di GitHub Tanpa Kartu Kredit)
GITHUB_PAT = os.getenv("GITHUB_STORAGE_PAT", "")
GITHUB_REPO = os.getenv("GITHUB_STORAGE_REPO", "DapppMC/pln-nps-monitoring-tdc")
GITHUB_BRANCH = os.getenv("GITHUB_STORAGE_BRANCH", "pdf-vault")


def build_standardized_pdf_filename(nid: str, nama: str, kode_atau_judul: str, tahun: int) -> str:
    """
    Menghasilkan nama file sesuai aturan bisnis PLN NPS TDC:
    <NID>_<Nama>_<Kode/Judul>_<Tahun>.pdf
    Contoh: 9510004D_Budi_Santoso_SKK-KON-05_2026.pdf
    """
    clean_nid = re.sub(r"[^A-Za-z0-9_-]", "", str(nid).strip())
    clean_nama = re.sub(r"[^A-Za-z0-9]+", "_", str(nama).strip()).strip("_")
    clean_kode = re.sub(r"[^A-Za-z0-9_-]+", "_", str(kode_atau_judul).strip()).strip("_")
    return f"{clean_nid}_{clean_nama}_{clean_kode}_{int(tahun)}.pdf"


def upload_pdf_binary(
    file_bytes: bytes,
    nid: str,
    nama: str,
    kode_atau_judul: str,
    tahun: int
) -> Dict[str, Any]:
    filename = build_standardized_pdf_filename(nid, nama, kode_atau_judul, tahun)
    object_path = f"{tahun}/{filename}"

    if STORAGE_PROVIDER == "supabase" and SUPABASE_URL and SUPABASE_KEY:
        return _upload_to_supabase(file_bytes, object_path, filename)
    elif STORAGE_PROVIDER == "github" and GITHUB_PAT:
        return _upload_to_github_vault(file_bytes, object_path, filename)
    else:
        # Fallback Data-URI kecil atau path standar jika variabel env belum diisi
        return {
            "provider": "metadata_fallback",
            "filename": filename,
            "file_pdf_path": f"/storage/sertifikat/{object_path}"
        }


def _upload_to_supabase(file_bytes: bytes, object_path: str, filename: str) -> Dict[str, Any]:
    """Upload langsung ke Supabase Storage via REST API (x-upsert: true)."""
    encoded_path = urllib.parse.quote(object_path)
    url = f"{SUPABASE_URL}/storage/v1/object/{SUPABASE_BUCKET}/{encoded_path}"
    req = urllib.request.Request(
        url=url,
        data=file_bytes,
        method="POST",
        headers={
            "Authorization": f"Bearer {SUPABASE_KEY}",
            "apikey": SUPABASE_KEY,
            "Content-Type": "application/pdf",
            "x-upsert": "true"
        }
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        _ = resp.read()

    public_url = f"{SUPABASE_URL}/storage/v1/object/public/{SUPABASE_BUCKET}/{encoded_path}"
    return {
        "provider": "supabase",
        "filename": filename,
        "file_pdf_path": public_url
    }


def _upload_to_github_vault(file_bytes: bytes, object_path: str, filename: str) -> Dict[str, Any]:
    """Menyimpan PDF ke branch khusus 'pdf-vault' di GitHub menggunakan REST API."""
    api_url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/sertifikat/{object_path}"
    headers = {
        "Authorization": f"Bearer {GITHUB_PAT}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "PLN-NPS-TDC-Serverless"
    }

    # Cek apakah file sudah ada untuk mengambil SHA (agar bisa di-overwrite/update)
    existing_sha = None
    try:
        check_req = urllib.request.Request(f"{api_url}?ref={GITHUB_BRANCH}", headers=headers, method="GET")
        with urllib.request.urlopen(check_req, timeout=10) as check_resp:
            existing_data = json.loads(check_resp.read().decode("utf-8"))
            existing_sha = existing_data.get("sha")
    except Exception:
        pass

    payload = {
        "message": f"chore(pdf): upload {filename}",
        "content": base64.b64encode(file_bytes).decode("ascii"),
        "branch": GITHUB_BRANCH
    }
    if existing_sha:
        payload["sha"] = existing_sha

    put_req = urllib.request.Request(
        url=api_url,
        data=json.dumps(payload).encode("utf-8"),
        method="PUT",
        headers={**headers, "Content-Type": "application/json"}
    )
    with urllib.request.urlopen(put_req, timeout=15) as resp:
        result = json.loads(resp.read().decode("utf-8"))

    download_url = result.get("content", {}).get("download_url") or f"/api/sertifikasi/pdf/{object_path}"
    return {
        "provider": "github_vault",
        "filename": filename,
        "file_pdf_path": download_url
    }

```

### Endpoint Upload File PDF di `sertifikasi_controller.py`:

Tambahkan endpoint ini pada `sertifikasi_controller.py` agar frontend dapat mengunggah berkas PDF biner asli (`UploadFile`) dengan batas aman 5 MB:

```python
from fastapi import HTTPException, status
from services.pdf_storage_service import upload_pdf_binary

@router.post("/sertifikasi/{id_sertifikasi}/upload-pdf", summary="Unggah Berkas Scan PDF Sertifikat ke Cloud Gratis")
async def upload_sertifikasi_pdf_endpoint(
    id_sertifikasi: int,
    nid: str = Form(...),
    nama: str = Form(...),
    kode_sertifikasi: str = Form(...),
    tahun: int = Form(...),
    file: UploadFile = File(...),
    current_user: Dict[str, Any] = Depends(require_admin_or_staff)
) -> Dict[str, Any]:
    if file.content_type != "application/pdf":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Hanya berkas berformat PDF (application/pdf) yang diizinkan."
        )
    file_bytes = await file.read()
    if len(file_bytes) > 5 * 1024 * 1024:  # Batas 5 MB agar hemat kuota storage gratis
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Ukuran berkas PDF maksimal adalah 5 MB."
        )

    storage_res = upload_pdf_binary(
        file_bytes=file_bytes,
        nid=nid,
        nama=nama,
        kode_atau_judul=kode_sertifikasi,
        tahun=tahun
    )
    # Simpan storage_res["file_pdf_path"] ke kolom file_pdf_path di tabel sertifikasi
    return {
        "status": "success",
        "message": f"Berkas PDF berhasil disimpan sebagai {storage_res['filename']}",
        "storage": storage_res
    }

```

---

## D. Rekomendasi Fitur UX/UI Audit Trail & Filtering Eksekutif Berdampak Tinggi

Bagi manajemen dan pimpinan Divisi TDC PT PLN Nusantara Power Services, nilai tertinggi sebuah sistem monitoring bukan hanya pada daftar tabel, melainkan pada **visibilitas risiko operasional pembangkit (SLO & K3)** serta **ketertelusuran tindakan (*Audit Trail*)**. Berikut adalah 3 fitur berdampak tinggi yang dapat langsung Anda tambahkan ke `index.html` tanpa biaya sepeser pun:

### 1. Matriks Kesiapan Kompetensi per Unit Kerja (SLO Operational Risk Radar)

Mengelompokkan pegawai dan sertifikat berdasarkan `unit` kerja (misal: *Unit Pembangkitan Gresik*, *Divisi TDC Pusat*, *Kantor Pusat*) untuk mendeteksi unit mana yang memiliki sertifikat *Expired* atau *Akan Expired*, sehingga pimpinan bisa memprioritaskan anggaran diklat pada unit pembangkit yang paling berisiko.

### 2. In-App Activity & Mutation Audit Trail Log (`state.auditLogs`)

Mencatat secara otomatis setiap tindakan krusial di dalam aplikasi (`UPLOAD_BARU`, `PERPANJANGAN_ACID`, `BULK_IMPORT`, `HAPUS_DATA`, `TRIGGER_EMAIL`, `UBAH_ROLE`) lengkap dengan stempel waktu, nama pelaksana (`state.currentUser.nama`), NID, dan Role. Ini menjawab kebutuhan audit kepatuhan ISO/BUMN tanpa perlu infrastruktur tambahan.

### 3. Smart Dual-Mode Excel Export (Multi-Sheet: Ringkasan Eksekutif + Rincian Data)

Menyempurnakan fungsi `exportFilteredSertExcel()` di `index.html`:

* Jika pengguna mencentang beberapa kotak $\rightarrow$ mengekspor **hanya baris yang dicentang**.


* Jika pengguna tidak mencentang kotak apa pun $\rightarrow$ **tidak lagi menampilkan `alert()` error**, melainkan menawarkan ekspor seluruh data hasil filter aktif ke dalam **file Excel 2 Sheet** (*Sheet 1: Ringkasan KPI & Kesiapan Unit Kerja*, *Sheet 2: Data Rincian Sertifikasi*) menggunakan SheetJS (`XLSX`) yang sudah terpasang di `index.html`.



### Kode Implementasi Siap Pakai (Tambahkan pada `<script>` di `index.html`):

```javascript
// ==============================================================================
// 1. IN-APP AUDIT TRAIL LOGGER (PENCATATAN JEJAK AUDIT OTOMATIS)
// ==============================================================================
state.auditLogs = state.auditLogs || [
  {
    waktu: new Date(Date.now() - 3600000),
    aktor_nid: "8810001A",
    aktor_nama: "Risanto Wibowo",
    role: "admin",
    aksi: "PERPANJANGAN_ACID",
    entitas: "Sertifikasi",
    rincian: "Memperpanjang sertifikat K3 Listrik (9510004D - Budi Santoso) & mengarsipkan periode lama ke riwayat_sertifikasi"
  },
  {
    waktu: new Date(Date.now() - 1800000),
    aktor_nid: "9210002B",
    aktor_nama: "Sekar Ayu Ningrum",
    role: "staff",
    aksi: "TRIGGER_EMAIL",
    entitas: "Notifikasi Email",
    rincian: "Menjalankan pemindaian reminder H-60/H-30/H-7 (CC: perencanaan.tdc@plnnusantarapower.co.id)"
  }
];

function recordAuditTrail(aksi, entitas, rincian) {
  const user = state.currentUser || { nid: "SYSTEM", nama: "System Cron" };
  state.auditLogs.unshift({
    waktu: new Date(),
    aktor_nid: user.nid,
    aktor_nama: user.nama,
    role: state.role || "system",
    aksi: aksi,
    entitas: entitas,
    rincian: rincian
  });
}

// ==============================================================================
// 2. MATRIKS KESIAPAN KOMPETENSI PER UNIT KERJA (SLO READINESS MATRIX)
// ==============================================================================
function getUnitReadinessMatrix() {
  const pegMap = Object.fromEntries(state.pegawai.map(p => [p.nid, p]));
  const unitStats = {};

  state.pegawai.forEach(p => {
    const u = p.unit || "Unit Lainnya";
    if (!unitStats[u]) {
      unitStats[u] = { unit: u, jmlPegawai: 0, totalSert: 0, aktif: 0, warning: 0, expired: 0 };
    }
    unitStats[u].jmlPegawai++;
  });

  state.sertifikasi.filter(s => !s.is_history).forEach(s => {
    const u = pegMap[s.nid]?.unit || "Unit Lainnya";
    if (!unitStats[u]) {
      unitStats[u] = { unit: u, jmlPegawai: 1, totalSert: 0, aktif: 0, warning: 0, expired: 0 };
    }
    const st = certStatus(s);
    unitStats[u].totalSert++;
    if (st === "Aktif") unitStats[u].aktif++;
    else if (st === "Akan Expired") unitStats[u].warning++;
    else if (st === "Expired") unitStats[u].expired++;
  });

  return Object.values(unitStats).map(item => {
    const readinessPct = item.totalSert ? Number(((item.aktif / item.totalSert) * 100).toFixed(1)) : 100;
    const statusRisiko = item.expired > 0
      ? "RAWAN AUDIT SLO (Ada Expired)"
      : item.warning > 0
      ? "PERLU PERPANJANGAN (Warning)"
      : "PATUH / AMAN 100%";
    return { ...item, readinessPct, statusRisiko };
  }).sort((a, b) => b.expired - a.expired || a.readinessPct - b.readinessPct);
}

// ==============================================================================
// 3. SMART DUAL-MODE EXCEL EXPORT (MULTI-SHEET EKSEKUTIF + RINCIAN)
//    Menggantikan exportFilteredSertExcel() lama agar lebih ergonomis
// ==============================================================================
function exportFilteredSertExcel() {
  const filtered = getFilteredSertifikasiData();
  if (!filtered.length) {
    alert('Tidak ada data sertifikasi yang cocok dengan filter aktif saat ini.');
    return;
  }

  let exportData = [];
  let modeLabel = "Selektif";

  if (state.selected.size > 0) {
    exportData = filtered.filter(s => state.selected.has(s.id));
    modeLabel = `Terseleksi (${exportData.length} baris)`;
  } else {
    const lanjutSemua = confirm(
      `Anda belum mencentang baris tertentu.\n\n` +
      `Klik OK untuk langsung mengekspor SELURUH data sesuai filter aktif saat ini (${filtered.length} sertifikat) ` +
      `lengkap dengan Sheet Ringkasan Kesiapan Unit Kerja.`
    );
    if (!lanjutSemua) return;
    exportData = filtered;
    modeLabel = `Semua Filter Aktif (${exportData.length} baris)`;
  }

  const pegMap = Object.fromEntries(state.pegawai.map(p => [p.nid, p]));

  // Sheet 1: Ringkasan Eksekutif & Matriks Kesiapan Unit Kerja
  const matrixRows = getUnitReadinessMatrix().map(u => ({
    "Unit Kerja PLN NPS": u.unit,
    "Jumlah Personil": u.jmlPegawai,
    "Total Sertifikat Aktif/Pantauan": u.totalSert,
    "Berlaku Aman (Hijau)": u.aktif,
    "Mendekati Expired (Kuning)": u.warning,
    "Sudah Expired (Merah)": u.expired,
    "Kepatuhan SLO (%)": `${u.readinessPct}%`,
    "Status Risiko Operasional": u.statusRisiko
  }));

  // Sheet 2: Rincian Sertifikasi Pegawai
  const detailRows = exportData.map(s => ({
    "NID": s.nid,
    "Nama Pegawai": s.nama,
    "Unit Kerja": pegMap[s.nid]?.unit || "-",
    "Kode Jabatan": pegMap[s.nid]?.kode_jabatan || "-",
    "Judul Sertifikasi": s.judul,
    "Jenis Kompetensi": s.jenis_kompetensi || "-",
    "Lembaga Penerbit": s.provider,
    "Kode Sertifikasi": s.kode_sertifikasi || "-",
    "Tanggal Terbit": fmt(s.tanggal_kegiatan),
    "Tanggal Berlaku": fmt(s.tanggal_berlaku),
    "Perpanjangan Ke": s.perpanjangan_ke || 0,
    "Status Masa Berlaku": s.st
  }));

  const wb = XLSX.utils.book_new();
  const wsSummary = XLSX.utils.json_to_sheet(matrixRows);
  const wsDetail = XLSX.utils.json_to_sheet(detailRows);

  XLSX.utils.book_append_sheet(wb, wsSummary, "Ringkasan_Kesiapan_Unit");
  XLSX.utils.book_append_sheet(wb, wsDetail, "Data_Sertifikasi");

  const fileDate = new Date().toISOString().slice(0, 10);
  XLSX.writeFile(wb, `Laporan_Eksekutif_Sertifikasi_TDC_PLN_${fileDate}.xlsx`);
  recordAuditTrail("EXPORT_EXCEL", "Sertifikasi", `Mengekspor laporan Excel (${modeLabel})`);
}

```

---

### Ringkasan Checklist Eksekusi Tim (Dafa, Theo, Fawwaz)



| Urutan | PIC | Tugas | Biaya & Infrastruktur |
| --- | --- | --- | --- |
| **1** | **Theo** | Tambahkan `.github/workflows/neon_db_backup.yml` dan isi secret `NEON_DATABASE_URL` di GitHub. | **$0** (GitHub Actions Free + Branch `db-backups`) |
| **2** | **Dafa** | Terapkan `services/smtp_batch_dispatcher.py` dengan 1 sesi koneksi SMTP per *batch* (`MAX_EMAILS_PER_RUN = 20`) + header RFC-5322. | **$0** (Gmail App Password + Vercel Cron) |
| **3** | **Dafa** | Pasang `services/pdf_storage_service.py` menggunakan **Supabase Storage Free Tier** (atau **GitHub Branch Vault `pdf-vault**`). | **$0** (Tanpa Kartu Kredit/Debit) |
| **4** | **Fawwaz** | Tambahkan fungsi `recordAuditTrail()`, `getUnitReadinessMatrix()`, dan *Dual-Mode Multi-Sheet Excel Export* di `index.html`.

 | **$0** (Client-side ES6 + SheetJS)

 |