# ============================================================================
# KATEGORI        : BACKEND CONTROLLER - DATABASE EXPLORER & ERD (DEV ONLY)
# FUNGSI          : Endpoint DB Viewer read-only dan halaman HTML ERD khusus
#                   lingkungan non-strict ketika ENABLE_DB_VIEWER=1 diaktifkan.
# CARI            : [CARI: db viewer, database explorer, query read-only web, ERD]
# TITIK UBAH UTAMA: _require_db_viewer_enabled, _validate_readonly_query, list_tables_info, get_table_data, execute_readonly_query
# ============================================================================

"""
Controller: Visual Database Explorer & ERD Visualizer (Theo — Database Engineer)
Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)

Menyediakan:
1. Web GUI Database Explorer & ERD di URL /db-viewer untuk audit & presentasi Theo
2. REST API /api/database/tables & /api/database/table/{name}
3. Eksekusi kueri SELECT interaktif untuk audit data & pembuktian relasi
4. Visualisasi ERD 8 Tabel & Class Models Diagram (Mermaid.js) untuk Hari Presentasi

Author: Theo Kawalisa Pinem (Database Engineer)
"""

import os
import re
from typing import Any, Dict, Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy import text
from config.database import engine, ACTIVE_DB_MODE, ensure_tables_and_seed
from config.settings import is_strict_env, settings
from services.rbac_middleware import require_admin

# Kolom rahasia yang tidak pernah ditampilkan Database Explorer
HIDDEN_COLUMNS = {"password_hash", "file_base64", "isi"}
MAX_ROWS = 500

router = APIRouter(tags=["Database Viewer (Theo)"])

ALLOWED_TABLES = [
    "kode_jabatan",
    "pegawai",
    "users",
    "master_jenis_sertifikasi",
    "sertifikasi",
    "riwayat_sertifikasi",
    "pelatihan",
    "log_notifikasi_email",
    "dokumen",
    "audit_log",
    "kpi_snapshot",
]
_ALLOWED_TABLES_SET = frozenset(ALLOWED_TABLES)
_FORBIDDEN_SQL_TOKENS_RE = re.compile(
    r"(--|/\*|\*/|\b(?:password_hash|file_base64|isi|settings|sys_security_state|sys_rate_limit|sys_cache|"
    r"sqlite_master|sqlite_schema|sqlite_temp_master|information_schema|pg_catalog|pg_shadow|pg_authid|"
    r"pg_roles|pg_stat_activity|pragma|attach|detach|load_extension|copy|reservasi)\b)",
    re.IGNORECASE,
)
_TABLE_REF_RE = re.compile(
    r"\b(?:FROM|JOIN)\s+([`\"'\[]?[A-Za-z_][A-Za-z0-9_.\"`'\]]*)",
    re.IGNORECASE,
)


def _require_db_viewer_enabled() -> None:
    """Blokir total di staging/production; di dev/test wajib ENABLE_DB_VIEWER=1 secara eksplisit."""
    if is_strict_env() or not settings.enable_db_viewer:
        raise HTTPException(status_code=404, detail="Not Found")


# Validator SQL read-only berbasis whitelist tabel dan pemblokiran token/kolom sensitif
def _validate_readonly_query(q: str) -> None:
    upper = q.upper()
    if not (upper.startswith("SELECT") or upper.startswith("WITH")):
        raise HTTPException(status_code=400, detail="Hanya kueri SELECT (Read-Only) yang diizinkan pada Database Explorer.")
    if ";" in q:
        raise HTTPException(status_code=400, detail="Hanya satu pernyataan SQL yang diizinkan (tanpa tanda ';' di tengah kueri).")
    if _FORBIDDEN_SQL_TOKENS_RE.search(q):
        raise HTTPException(
            status_code=400,
            detail="Kueri ditolak: komentar SQL, kolom rahasia (termasuk alias), atau tabel/skema sensitif tidak diizinkan.",
        )
    refs = _TABLE_REF_RE.findall(q)
    if not refs:
        raise HTTPException(status_code=400, detail="Kueri wajib merujuk minimal satu tabel dalam daftar ALLOWED_TABLES.")
    for raw_ref in refs:
        cleaned = raw_ref.strip("`\"'[]").lower()
        if "." in cleaned:
            schema_name, tbl_name = cleaned.split(".", 1)
            schema_name = schema_name.strip("`\"'[]")
            tbl_name = tbl_name.strip("`\"'[]")
            if schema_name != "public" or tbl_name not in _ALLOWED_TABLES_SET:
                raise HTTPException(
                    status_code=400,
                    detail=f"Tabel '{cleaned}' tidak diizinkan pada Database Explorer.",
                )
        elif cleaned not in _ALLOWED_TABLES_SET:
            raise HTTPException(
                status_code=400,
                detail=f"Tabel '{cleaned}' tidak diizinkan pada Database Explorer.",
            )


class QueryRequest(BaseModel):
    query: str


def _redact(columns, rows):
    cols = [c for c in columns if c not in HIDDEN_COLUMNS]
    return cols, [{c: r.get(c) for c in cols} for r in rows]


@router.get("/api/database/tables")
def list_tables_info(current_user: Dict[str, Any] = Depends(require_admin)):
    """Mengembalikan daftar tabel relasional yang diizinkan beserta jumlah barisnya."""
    _require_db_viewer_enabled()
    ensure_tables_and_seed()
    tables = []
    with engine.connect() as conn:
        for tbl in ALLOWED_TABLES:
            try:
                res = conn.execute(text(f"SELECT COUNT(*) AS total FROM {tbl}"))
                count = res.scalar() or 0
                tables.append({"table_name": tbl, "row_count": count})
            except Exception:
                tables.append({"table_name": tbl, "row_count": 0})

    return {
        "status": "success",
        "active_mode": ACTIVE_DB_MODE,
        "tables": tables
    }


@router.get("/api/database/table/{table_name}")
def get_table_data(table_name: str, limit: int = 100, current_user: Dict[str, Any] = Depends(require_admin)):
    """Mengambil isi baris dan kolom dari tabel tertentu."""
    _require_db_viewer_enabled()
    if table_name not in ALLOWED_TABLES:
        raise HTTPException(status_code=400, detail=f"Tabel '{table_name}' tidak dikenal. Pilihan: {ALLOWED_TABLES}")

    ensure_tables_and_seed()
    limit = max(1, min(int(limit), MAX_ROWS))
    with engine.connect() as conn:
        result = conn.execute(text(f"SELECT * FROM {table_name} LIMIT {limit}"))
        columns = list(result.keys())
        rows = [dict(zip(columns, row)) for row in result.fetchall()]
    columns, rows = _redact(columns, rows)

    return {
        "status": "success",
        "table": table_name,
        "total_fetched": len(rows),
        "columns": columns,
        "rows": rows
    }


@router.post("/api/database/query")
def execute_readonly_query(payload: QueryRequest, current_user: Dict[str, Any] = Depends(require_admin)):
    """
    Menjalankan SATU kueri SELECT (khusus Admin, hanya saat ENABLE_DB_VIEWER=1 di luar staging/production)
    pada ALLOWED_TABLES dalam transaksi READ ONLY dengan batas waktu.
    """
    _require_db_viewer_enabled()
    q = payload.query.strip().rstrip(";").strip()
    _validate_readonly_query(q)

    from config.database import set_transaction_read_only, reset_transaction_read_only

    ensure_tables_and_seed()
    with engine.connect() as conn:
        trans = conn.begin()
        try:
            set_transaction_read_only(conn, statement_timeout_ms=5000)
            result = conn.execute(text(q))
            columns = list(result.keys())
            rows = [dict(zip(columns, row)) for row in result.fetchmany(MAX_ROWS)]
            columns, rows = _redact(columns, rows)
            return {
                "status": "success",
                "total_rows": len(rows),
                "columns": columns,
                "rows": rows
            }
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Syntax Error / Database Error: {str(e)[:300]}")
        finally:
            try:
                trans.rollback()
            except Exception:
                pass
            reset_transaction_read_only(conn)


@router.get("/db-viewer", response_class=HTMLResponse)
def serve_db_viewer_html():
    """Tampilan Web GUI Database Explorer & ERD Presentasi Theo berpalet warna resmi PLN (#035B71)."""
    _require_db_viewer_enabled()
    return """<!DOCTYPE html>
<html lang="id">
<head>
  <meta charset="UTF-8">
  <title>PLN NPS TDC — Database Explorer & ERD</title>
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
  <script src="https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js"></script>
  <script>
    mermaid.initialize({
      startOnLoad: true,
      theme: 'default',
      themeVariables: {
        primaryColor: '#035B71',
        primaryTextColor: '#FFFFFF',
        primaryBorderColor: '#0078C1',
        lineColor: '#00A2B9',
        secondaryColor: '#EBF4F6',
        tertiaryColor: '#FFFFFF'
      }
    });
  </script>
  <style>
    :root {
      --pln-teal: #035B71;
      --pln-blue: #0078C1;
      --pln-cyan: #00A2B9;
      --bg: #F4F7F8;
      --card-bg: #FFFFFF;
      --text: #1C2B30;
      --border: #DFE0E1;
      --ok: #16A34A;
      --warn: #EAB308;
      --danger: #DC2626;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body { font-family: 'Segoe UI', Inter, sans-serif; background: var(--bg); color: var(--text); display: flex; height: 100vh; overflow: hidden; }
    
    /* Sidebar */
    .sidebar { width: 280px; background: linear-gradient(180deg, var(--pln-teal), #023647); color: #fff; display: flex; flex-direction: column; flex-shrink: 0; }
    .brand { padding: 20px; border-bottom: 1px solid rgba(255,255,255,0.12); }
    .brand h2 { font-size: 15px; font-weight: 700; letter-spacing: 0.5px; display: flex; align-items: center; gap: 8px; }
    .brand p { font-size: 11px; opacity: 0.75; margin-top: 4px; }
    
    .nav-tabs { display: flex; flex-direction: column; padding: 12px 10px; gap: 6px; border-bottom: 1px solid rgba(255,255,255,0.12); }
    .nav-tab-btn { display: flex; align-items: center; gap: 10px; padding: 10px 14px; border-radius: 8px; color: #dff3fa; background: transparent; border: none; font-size: 13px; font-weight: 600; cursor: pointer; text-align: left; transition: all 0.15s; }
    .nav-tab-btn:hover { background: rgba(255,255,255,0.08); }
    .nav-tab-btn.active { background: var(--pln-cyan); color: #002530; font-weight: 700; }
    
    .section-title { font-size: 11px; text-transform: uppercase; letter-spacing: 0.5px; padding: 14px 14px 6px; opacity: 0.65; }
    .table-list { flex: 1; overflow-y: auto; padding: 4px 10px 12px; }
    .table-item { display: flex; justify-content: space-between; align-items: center; padding: 9px 14px; border-radius: 8px; color: #dff3fa; cursor: pointer; margin-bottom: 3px; font-size: 12.5px; transition: all 0.15s; }
    .table-item:hover { background: rgba(255,255,255,0.08); }
    .table-item.active { background: rgba(255,255,255,0.18); font-weight: 700; border-left: 3px solid var(--pln-cyan); }
    .badge { background: rgba(255,255,255,0.2); padding: 2px 8px; border-radius: 12px; font-size: 11px; }
    .table-item.active .badge { background: var(--pln-cyan); color: #002530; font-weight: 700; }
    
    /* Main Area */
    .main { flex: 1; display: flex; flex-direction: column; min-width: 0; }
    .topbar { background: #fff; padding: 14px 24px; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center; }
    .topbar h3 { font-size: 16px; color: var(--pln-teal); display: flex; align-items: center; gap: 8px; }
    .mode-pill { background: #E4F7EC; color: var(--ok); padding: 4px 12px; border-radius: 20px; font-size: 11px; font-weight: 700; }
    
    .content { flex: 1; overflow-y: auto; padding: 20px 24px; }
    
    /* Presets */
    .preset-bar { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
    .preset-btn { background: #EBF4F6; color: var(--pln-teal); border: 1px solid #CFE2E6; padding: 5px 10px; border-radius: 6px; font-size: 11.5px; font-weight: 600; cursor: pointer; transition: 0.15s; }
    .preset-btn:hover { background: var(--pln-teal); color: #fff; }
    
    /* SQL Query Box */
    .query-box { background: #fff; border-radius: 12px; padding: 16px; margin-bottom: 20px; border: 1px solid var(--border); box-shadow: 0 2px 6px rgba(0,0,0,0.03); }
    .query-box textarea { width: 100%; height: 60px; padding: 10px; border: 1px solid var(--border); border-radius: 8px; font-family: monospace; font-size: 13px; resize: none; outline: none; }
    .query-box textarea:focus { border-color: var(--pln-blue); }
    .query-actions { display: flex; justify-content: space-between; align-items: center; margin-top: 10px; }
    .btn { padding: 8px 16px; border-radius: 8px; border: none; font-size: 12px; font-weight: 600; cursor: pointer; transition: 0.15s; display: inline-flex; align-items: center; gap: 6px; }
    .btn-primary { background: var(--pln-teal); color: #fff; }
    .btn-primary:hover { background: #024759; }
    
    /* Data Table */
    .table-container { background: #fff; border-radius: 12px; border: 1px solid var(--border); overflow: hidden; box-shadow: 0 2px 8px rgba(0,0,0,0.03); }
    .table-header { padding: 14px 18px; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center; }
    .table-header h4 { font-size: 14px; color: var(--pln-teal); }
    .table-responsive { max-height: calc(100vh - 380px); overflow: auto; }
    table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
    th { background: #F0F5F6; color: var(--pln-teal); text-align: left; padding: 10px 14px; position: sticky; top: 0; font-size: 11px; text-transform: uppercase; letter-spacing: 0.5px; border-bottom: 1px solid var(--border); }
    td { padding: 10px 14px; border-bottom: 1px solid #EEF2F3; white-space: nowrap; max-width: 250px; overflow: hidden; text-overflow: ellipsis; }
    tr:hover td { background: #F7FBFC; }
    .null-val { color: #A0AEC0; font-style: italic; }
    
    /* ERD View Tab */
    .erd-view { display: none; }
    .erd-card { background: #fff; border-radius: 12px; border: 1px solid var(--border); padding: 24px; margin-bottom: 20px; box-shadow: 0 2px 8px rgba(0,0,0,0.03); }
    .erd-card h3 { color: var(--pln-teal); font-size: 16px; margin-bottom: 14px; display: flex; align-items: center; gap: 8px; }
    .grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-top: 14px; }
    .spec-box { background: #F9FAFB; border: 1px solid var(--border); border-radius: 8px; padding: 14px; }
    .spec-box h4 { font-size: 13px; color: var(--pln-blue); margin-bottom: 6px; display: flex; align-items: center; gap: 6px; }
    .spec-box p, .spec-box li { font-size: 12px; color: #4B5563; line-height: 1.5; }
    .spec-box ul { padding-left: 18px; margin-top: 6px; }
    .code-pill { background: #E5E7EB; color: #1F2937; padding: 2px 6px; border-radius: 4px; font-family: monospace; font-size: 11px; }
  </style>
</head>
<body>

  <!-- Sidebar -->
  <div class="sidebar">
    <div class="brand">
      <h2><i class="fa-solid fa-database"></i> DATABASE EXPLORER</h2>
      <p>PT PLN NPS — Divisi TDC (Database Engine)</p>
    </div>
    
    <div class="nav-tabs">
      <button class="nav-tab-btn active" id="tabBtnExplorer" onclick="switchTab('explorer')">
        <i class="fa-solid fa-table-cells"></i> Data Explorer & SQL
      </button>
      <button class="nav-tab-btn" id="tabBtnErd" onclick="switchTab('erd')">
        <i class="fa-solid fa-diagram-project"></i> Relasi ERD & Class Models
      </button>
    </div>
    
    <div class="section-title">8 Tabel Relasional</div>
    <div class="table-list" id="tableList">
      <div style="padding: 10px; font-size: 12px; opacity: 0.6;">Memuat tabel...</div>
    </div>
  </div>

  <!-- Main Area -->
  <div class="main">
    <div class="topbar">
      <h3 id="currentTableTitle"><i class="fa-solid fa-table"></i> Memuat Data...</h3>
      <div style="display: flex; gap: 10px; align-items: center;">
        <span class="mode-pill" id="dbModeBadge">Database Aktif</span>
        <a href="/" class="btn btn-primary" style="text-decoration:none;"><i class="fa-solid fa-arrow-left"></i> Ke Web Monitoring</a>
      </div>
    </div>

    <!-- TAB 1: DATA EXPLORER & SQL CONSOLE -->
    <div class="content" id="explorerView">
      <!-- Preset Buttons -->
      <div class="preset-bar">
        <span style="font-size: 11.5px; font-weight: 600; color: #555; align-self: center;">Preset Kueri Standar:</span>
        <button class="preset-btn" onclick="applyPreset(1)"><i class="fa-solid fa-users"></i> Pegawai + Jabatan + Sertifikasi</button>
        <button class="preset-btn" onclick="applyPreset(2)"><i class="fa-solid fa-clock-rotate-left"></i> Audit ACID Riwayat Perpanjangan</button>
        <button class="preset-btn" onclick="applyPreset(3)"><i class="fa-solid fa-triangle-exclamation"></i> EWS Expired H-7 s/d H-30</button>
        <button class="preset-btn" onclick="applyPreset(4)"><i class="fa-solid fa-envelope"></i> Log Email SMTP Terkirim</button>
      </div>

      <!-- Query Box -->
      <div class="query-box">
        <textarea id="sqlQuery" placeholder="Tulis kueri SELECT SQL di sini... (Contoh: SELECT * FROM pegawai JOIN kode_jabatan ON pegawai.id_jabatan = kode_jabatan.id_jabatan)"></textarea>
        <div class="query-actions">
          <span style="font-size: 11px; color: #7F8080;"><i class="fa-solid fa-info-circle"></i> Eksekusi kueri SELECT langsung ke database aktif</span>
          <button class="btn btn-primary" onclick="runCustomQuery()"><i class="fa-solid fa-play"></i> Jalankan SQL</button>
        </div>
      </div>

      <!-- Table Card -->
      <div class="table-container">
        <div class="table-header">
          <h4 id="tableHeaderLabel">Rincian Data</h4>
          <span style="font-size: 12px; color: #7F8080;" id="rowCountLabel">0 baris</span>
        </div>
        <div class="table-responsive">
          <table id="dataTable">
            <thead><tr id="theadRow"></tr></thead>
            <tbody id="tbodyRows"></tbody>
          </table>
        </div>
      </div>
    </div>

    <!-- TAB 2: RELASI ERD & CLASS MODELS -->
    <div class="content erd-view" id="erdView">
      <!-- ERD Diagram Card -->
      <div class="erd-card">
        <h3><i class="fa-solid fa-diagram-project"></i> Diagram Relasi Entitas (ERD 8 Tabel Relasional)</h3>
        <p style="font-size: 12.5px; color: #666; margin-bottom: 16px;">
          Visualisasi relasi skema database MySQL 8.0 / PostgreSQL PLN NPS Divisi TDC. Menunjukkan relasi Primary Key (PK), Foreign Key (FK), dan kardinalitas antar entitas.
        </p>
        <div class="mermaid" style="background: #FAFCFD; border: 1px solid var(--border); border-radius: 8px; padding: 20px; overflow-x: auto;">
erDiagram
    KODE_JABATAN ||--o{ PEGAWAI : "memiliki jabatan"
    PEGAWAI ||--o| USERS : "memiliki akun login"
    PEGAWAI ||--o{ SERTIFIKASI : "memegang sertifikasi"
    MASTER_JENIS_SERTIFIKASI ||--o{ SERTIFIKASI : "mengklasifikasikan"
    SERTIFIKASI ||--o{ RIWAYAT_SERTIFIKASI : "riwayat perpanjangan"
    PEGAWAI ||--o{ RIWAYAT_SERTIFIKASI : "arsip sertifikat pegawai"
    PEGAWAI ||--o{ PELATIHAN : "mengikuti pelatihan"
    SERTIFIKASI ||--o{ LOG_NOTIFIKASI_EMAIL : "notifikasi sertifikat"
    PEGAWAI ||--o{ LOG_NOTIFIKASI_EMAIL : "penerima email EWS"

    KODE_JABATAN {
        int id_jabatan PK
        string kode_jabatan UK
        string nama_jabatan
        string divisi_unit
        string level_struktural
    }

    PEGAWAI {
        int id_pegawai PK
        string nid UK
        string nama_lengkap
        int id_jabatan FK
        string email_korporat UK
        string unit_kerja
        int status_aktif
    }

    USERS {
        int id_user PK
        int id_pegawai FK, UK
        string username_nid UK
        string password_hash
        string role
        int is_active
    }

    MASTER_JENIS_SERTIFIKASI {
        int id_jenis_sertifikasi PK
        string kode_sertifikasi UK
        string nama_sertifikasi
        int masa_berlaku_tahun
        string lembaga_penerbit
        string kategori_bidang
    }

    SERTIFIKASI {
        int id_sertifikasi PK
        int id_pegawai FK
        int id_jenis_sertifikasi FK
        string nomor_sertifikat
        string judul_sertifikasi
        int tahun_sertifikasi
        date tgl_terbit
        date tgl_expired
        string status_masa_berlaku
        string file_pdf_path
    }

    RIWAYAT_SERTIFIKASI {
        int id_riwayat PK
        int id_sertifikasi_asal FK
        int id_pegawai FK
        int id_jenis_sertifikasi FK
        string nomor_sertifikat_lama
        string judul_sertifikasi_lama
        int tahun_sertifikasi_lama
        date tgl_terbit_lama
        date tgl_expired_lama
        string file_pdf_lama_path
        timestamp archived_at
    }

    PELATIHAN {
        int id_pelatihan PK
        int id_pegawai FK
        string judul_pelatihan
        string penyelenggara
        int tahun_pelaksanaan
        date tgl_mulai
        date tgl_selesai
        string file_sertifikat_path
        int is_non_expired
    }

    LOG_NOTIFIKASI_EMAIL {
        int id_notifikasi PK
        int id_sertifikasi FK
        int id_pegawai FK
        string email_tujuan
        string cc_tim_perencanaan
        string tipe_pengingat
        string status_kirim
        timestamp waktu_kirim
        string pesan_error
    }
        </div>
      </div>

      <!-- Presentation Points Grid -->
      <div class="erd-card">
        <h3><i class="fa-solid fa-database"></i> Poin Arsitektur Database (Enterprise Relational Design)</h3>
        
        <div class="grid-2">
          <div class="spec-box">
            <h4><i class="fa-solid fa-shield-halved"></i> 1. Transaksi ACID Anti-Overwrite (Riwayat)</h4>
            <p>
              Saat sertifikat diperpanjang, sistem <strong>tidak pernah menimpa (UPDATE in-place)</strong> sertifikat lama. Record lama beserta file PDF masa lalunya dipindahkan secara atomik ke tabel <span class="code-pill">riwayat_sertifikasi</span>.
            </p>
            <ul>
              <li><strong>Audit Trail:</strong> Rekam jejak kepemilikan kompetensi bertahun-tahun tetap terjaga (stay).</li>
              <li><strong>Foreign Key:</strong> Terikat ke <span class="code-pill">id_sertifikasi_asal</span> dengan relasi 1:N.</li>
            </ul>
          </div>

          <div class="spec-box">
            <h4><i class="fa-solid fa-cubes"></i> 2. Pemisahan Sertifikasi vs Pelatihan</h4>
            <p>
              Sertifikasi memiliki masa expired (3 atau 5 tahun sesuai regulasi DJK ESDM / Kemnaker). Sedangkan Pelatihan umum <strong>tidak memiliki masa expired</strong> (<span class="code-pill">is_non_expired = 1</span>).
            </p>
            <ul>
              <li>Mencegah kekacauan Early Warning System (EWS).</li>
              <li>Penyelenggaraan pelatihan dicatat terpisah demi pemenuhan jam diklat korporat.</li>
            </ul>
          </div>

          <div class="spec-box">
            <h4><i class="fa-solid fa-fingerprint"></i> 3. Pencegahan Anomali & Dedup 4 Parameter</h4>
            <p>
              Saat Ingestion masal (Bulk Import Excel), database mencegah duplikasi data melalui pengecekan 4 parameter:
            </p>
            <ul>
              <li><span class="code-pill">[Nama Pegawai + NID + Judul + Tahun]</span></li>
              <li>Baris duplikat otomatis di-skip (tidak menimbulkan redudansi atau konflik kueri).</li>
            </ul>
          </div>

          <div class="spec-box">
            <h4><i class="fa-solid fa-network-wired"></i> 4. Normalisasi Database 3NF</h4>
            <p>
              Memenuhi kaidah <strong>Third Normal Form (3NF)</strong>:
            </p>
            <ul>
              <li><span class="code-pill">kode_jabatan</span> dinormalisasi: Mencegah update anomaly pada nama jabatan atau unit kerja.</li>
              <li><span class="code-pill">master_jenis_sertifikasi</span> dinormalisasi: Memastikan standardisasi durasi masa berlaku sertifikat DJK ESDM / Kemnaker.</li>
            </ul>
          </div>
        </div>
      </div>
    </div>
  </div>

  <script>
    let activeTable = 'pegawai';
    function esc(v) {
      return String(v).replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
    }
    function authHeaders(extra) {
      const h = Object.assign({}, extra || {});
      let t = null;
      try { t = localStorage.getItem('pln_tdc_token') || localStorage.getItem('token'); } catch (e) {}
      if (t) h['Authorization'] = 'Bearer ' + t;
      return h;
    }
    async function guardedFetch(url, opts) {
      const res = await fetch(url, Object.assign({}, opts || {}, { headers: authHeaders((opts || {}).headers) }));
      if (res.status === 401 || res.status === 403) {
        document.getElementById('tableList').innerHTML = '<div style="padding:10px;font-size:12px;">Akses ditolak. Login sebagai <b>Admin TDC</b> di aplikasi utama terlebih dahulu, lalu buka ulang halaman ini.</div>';
        throw new Error('unauthorized');
      }
      return res;
    }

    const PRESETS = {
      1: "SELECT p.nid, p.nama_lengkap, j.nama_jabatan, s.judul_sertifikasi, s.tgl_expired, s.status_masa_berlaku FROM pegawai p JOIN kode_jabatan j ON p.id_jabatan = j.id_jabatan LEFT JOIN sertifikasi s ON p.id_pegawai = s.id_pegawai ORDER BY p.nid ASC LIMIT 50;",
      2: "SELECT r.id_riwayat, p.nid, p.nama_lengkap, r.judul_sertifikasi_lama, r.nomor_sertifikat_lama, r.tgl_expired_lama, r.archived_at FROM riwayat_sertifikasi r JOIN pegawai p ON r.id_pegawai = p.id_pegawai ORDER BY r.archived_at DESC LIMIT 50;",
      3: "SELECT s.id_sertifikasi, p.nid, p.nama_lengkap, p.email_korporat, s.judul_sertifikasi, s.tgl_expired, s.status_masa_berlaku FROM sertifikasi s JOIN pegawai p ON s.id_pegawai = p.id_pegawai WHERE s.status_masa_berlaku IN ('WARNING', 'EXPIRED') ORDER BY s.tgl_expired ASC;",
      4: "SELECT id_notifikasi, email_tujuan, cc_tim_perencanaan, tipe_pengingat, status_kirim, waktu_kirim FROM log_notifikasi_email ORDER BY waktu_kirim DESC LIMIT 50;"
    };

    function switchTab(tab) {
      const isExplorer = tab === 'explorer';
      document.getElementById('explorerView').style.display = isExplorer ? 'block' : 'none';
      document.getElementById('erdView').style.display = isExplorer ? 'none' : 'block';
      document.getElementById('tabBtnExplorer').classList.toggle('active', isExplorer);
      document.getElementById('tabBtnErd').classList.toggle('active', !isExplorer);
      if (!isExplorer) {
        document.getElementById('currentTableTitle').innerHTML = '<i class="fa-solid fa-diagram-project"></i> Diagram Relasi ERD & Class Models';
      } else {
        document.getElementById('currentTableTitle').innerHTML = `<i class="fa-solid fa-table"></i> Tabel: ${activeTable}`;
      }
    }

    function applyPreset(id) {
      switchTab('explorer');
      const q = PRESETS[id];
      if (q) {
        document.getElementById('sqlQuery').value = q;
        runCustomQuery();
      }
    }

    async function loadTables() {
      try {
        const res = await guardedFetch('/api/database/tables');
        const data = await res.json();
        document.getElementById('dbModeBadge').textContent = 'Mode: ' + data.active_mode;

        const listEl = document.getElementById('tableList');
        listEl.innerHTML = '';

        data.tables.forEach(t => {
          const item = document.createElement('div');
          item.className = 'table-item' + (t.table_name === activeTable ? ' active' : '');
          item.dataset.table = t.table_name;
          item.onclick = () => {
            switchTab('explorer');
            selectTable(t.table_name);
          };
          item.innerHTML = `<span><i class="fa-solid fa-table"></i> ${esc(t.table_name)}</span> <span class="badge">${esc(t.row_count)}</span>`;
          listEl.appendChild(item);
        });

        loadTableData(activeTable);
      } catch (err) {
        console.error('Gagal memuat daftar tabel:', err);
      }
    }

    function selectTable(tableName) {
      activeTable = tableName;
      document.querySelectorAll('.table-item').forEach(el => {
        el.classList.toggle('active', el.dataset.table === tableName);
      });
      document.getElementById('sqlQuery').value = `SELECT * FROM ${tableName} LIMIT 50;`;
      loadTableData(tableName);
    }

    async function loadTableData(tableName) {
      document.getElementById('currentTableTitle').innerHTML = `<i class="fa-solid fa-table"></i> Tabel: ${tableName}`;
      document.getElementById('tableHeaderLabel').textContent = `Isi Tabel '${tableName}'`;
      
      try {
        const res = await guardedFetch(`/api/database/table/${tableName}`);
        const data = await res.json();
        renderTable(data.columns, data.rows);
      } catch (err) {
        console.error('Gagal memuat data tabel:', err);
      }
    }

    async function runCustomQuery() {
      const q = document.getElementById('sqlQuery').value.trim();
      if (!q) return;

      try {
        const res = await guardedFetch('/api/database/query', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ query: q })
        });
        const data = await res.json();
        if (res.ok) {
          document.getElementById('currentTableTitle').innerHTML = `<i class="fa-solid fa-terminal"></i> Hasil Kueri SQL`;
          document.getElementById('tableHeaderLabel').textContent = `Hasil Kueri Kustom`;
          renderTable(data.columns, data.rows);
        } else {
          alert('Error Kueri: ' + data.detail);
        }
      } catch (err) {
        alert('Gagal mengeksekusi kueri: ' + err.message);
      }
    }

    function renderTable(columns, rows) {
      document.getElementById('rowCountLabel').textContent = `${rows.length} baris ditampilkan`;

      const thead = document.getElementById('theadRow');
      thead.innerHTML = columns.map(c => `<th>${esc(c)}</th>`).join('');

      const tbody = document.getElementById('tbodyRows');
      if (rows.length === 0) {
        tbody.innerHTML = `<tr><td colspan="${columns.length}" style="text-align:center; padding: 30px; color:#A0AEC0;">Belum ada data pada tabel ini.</td></tr>`;
        return;
      }

      tbody.innerHTML = rows.map(r => {
        return '<tr>' + columns.map(c => {
          const val = r[c];
          if (val === null || val === undefined) return '<td class="null-val">NULL</td>';
          return `<td>${esc(val)}</td>`;
        }).join('') + '</tr>';
      }).join('');
    }

    window.onload = loadTables;
  </script>
</body>
</html>
"""
