"""
Controller: Visual Database Explorer (Theo — Database Engineer)
Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)

Menyediakan:
1. Web GUI Database Explorer di URL /db-viewer untuk melihat langsung isi 8 tabel database di browser
2. REST API /api/database/tables & /api/database/table/{name}
3. Eksekusi kueri SELECT interaktif untuk audit data

Author: Theo Kawalisa Pinem (Database Engineer)
"""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy import text
from config.database import engine, ACTIVE_DB_MODE, ensure_tables_and_seed

router = APIRouter(tags=["Database Viewer (Theo)"])

ALLOWED_TABLES = [
    "kode_jabatan",
    "pegawai",
    "users",
    "master_jenis_sertifikasi",
    "sertifikasi",
    "riwayat_sertifikasi",
    "pelatihan",
    "log_notifikasi_email"
]


class QueryRequest(BaseModel):
    query: str


@router.get("/api/database/tables")
def list_tables_info():
    """Mengembalikan daftar 8 tabel relasional beserta jumlah barisnya."""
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
def get_table_data(table_name: str, limit: int = 100):
    """Mengambil isi baris dan kolom dari tabel tertentu."""
    if table_name not in ALLOWED_TABLES:
        raise HTTPException(status_code=400, detail=f"Tabel '{table_name}' tidak dikenal. Pilihan: {ALLOWED_TABLES}")

    ensure_tables_and_seed()
    with engine.connect() as conn:
        result = conn.execute(text(f"SELECT * FROM {table_name} LIMIT {limit}"))
        columns = list(result.keys())
        rows = [dict(zip(columns, row)) for row in result.fetchall()]

    return {
        "status": "success",
        "table": table_name,
        "total_fetched": len(rows),
        "columns": columns,
        "rows": rows
    }


@router.post("/api/database/query")
def execute_readonly_query(payload: QueryRequest):
    """Menjalankan kueri SQL SELECT interaktif untuk melihat database."""
    q = payload.query.strip()
    if not q.upper().startswith("SELECT"):
        raise HTTPException(status_code=400, detail="Hanya kueri SELECT (Read-Only) yang diizinkan pada Database Viewer.")

    ensure_tables_and_seed()
    with engine.connect() as conn:
        try:
            result = conn.execute(text(q))
            columns = list(result.keys())
            rows = [dict(zip(columns, row)) for row in result.fetchall()]
            return {
                "status": "success",
                "total_rows": len(rows),
                "columns": columns,
                "rows": rows
            }
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"Syntax Error / Database Error: {str(e)}")


@router.get("/db-viewer", response_class=HTMLResponse)
def serve_db_viewer_html():
    """Tampilan Web GUI Database Explorer berpalet warna resmi PLN (Teal #035B71)."""
    return """<!DOCTYPE html>
<html lang="id">
<head>
  <meta charset="UTF-8">
  <title>PLN NPS TDC — Database Explorer (Theo)</title>
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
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
    .brand h2 { font-size: 15px; font-weight: 700; letter-spacing: 0.5px; }
    .brand p { font-size: 11px; opacity: 0.75; margin-top: 4px; }
    .table-list { flex: 1; overflow-y: auto; padding: 12px 10px; }
    .table-item { display: flex; justify-content: space-between; align-items: center; padding: 10px 14px; border-radius: 8px; color: #dff3fa; cursor: pointer; margin-bottom: 4px; font-size: 13px; transition: all 0.15s; }
    .table-item:hover { background: rgba(255,255,255,0.08); }
    .table-item.active { background: var(--pln-cyan); color: #002530; font-weight: 700; }
    .badge { background: rgba(255,255,255,0.2); padding: 2px 8px; border-radius: 12px; font-size: 11px; }
    .table-item.active .badge { background: #002530; color: #fff; }
    
    /* Main Area */
    .main { flex: 1; display: flex; flex-direction: column; min-width: 0; }
    .topbar { background: #fff; padding: 14px 24px; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center; }
    .topbar h3 { font-size: 17px; color: var(--pln-teal); display: flex; align-items: center; gap: 8px; }
    .mode-pill { background: #E4F7EC; color: var(--ok); padding: 4px 12px; border-radius: 20px; font-size: 11px; font-weight: 700; }
    
    .content { flex: 1; overflow-y: auto; padding: 20px 24px; }
    
    /* SQL Query Box */
    .query-box { background: #fff; border-radius: 12px; padding: 16px; margin-bottom: 20px; border: 1px solid var(--border); box-shadow: 0 2px 6px rgba(0,0,0,0.03); }
    .query-box textarea { width: 100%; height: 60px; padding: 10px; border: 1px solid var(--border); border-radius: 8px; font-family: monospace; font-size: 13px; resize: none; outline: none; }
    .query-box textarea:focus { border-color: var(--pln-blue); }
    .query-actions { display: flex; justify-content: space-between; align-items: center; margin-top: 10px; }
    .btn { padding: 8px 16px; border-radius: 8px; border: none; font-size: 12px; font-weight: 600; cursor: pointer; transition: 0.15s; }
    .btn-primary { background: var(--pln-teal); color: #fff; }
    .btn-primary:hover { background: #024759; }
    
    /* Data Table */
    .table-container { background: #fff; border-radius: 12px; border: 1px solid var(--border); overflow: hidden; box-shadow: 0 2px 8px rgba(0,0,0,0.03); }
    .table-header { padding: 14px 18px; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center; }
    .table-header h4 { font-size: 14px; color: var(--pln-teal); }
    .table-responsive { max-height: calc(100vh - 350px); overflow: auto; }
    table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
    th { background: #F0F5F6; color: var(--pln-teal); text-align: left; padding: 10px 14px; position: sticky; top: 0; font-size: 11px; text-transform: uppercase; letter-spacing: 0.5px; border-bottom: 1px solid var(--border); }
    td { padding: 10px 14px; border-bottom: 1px solid #EEF2F3; white-space: nowrap; max-width: 250px; overflow: hidden; text-overflow: ellipsis; }
    tr:hover td { background: #F7FBFC; }
    .null-val { color: #A0AEC0; font-style: italic; }
  </style>
</head>
<body>

  <!-- Sidebar -->
  <div class="sidebar">
    <div class="brand">
      <h2><i class="fa-solid fa-database"></i> DATABASE EXPLORER</h2>
      <p>PT PLN NPS — Divisi TDC (Theo)</p>
    </div>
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

    <div class="content">
      <!-- Query Box -->
      <div class="query-box">
        <textarea id="sqlQuery" placeholder="Tulis kueri SELECT SQL di sini... (Contoh: SELECT * FROM pegawai JOIN kode_jabatan ON pegawai.id_jabatan = kode_jabatan.id_jabatan)"></textarea>
        <div class="query-actions">
          <span style="font-size: 11px; color: #7F8080;"><i class="fa-solid fa-info-circle"></i> Eksekusi kueri langsung ke database aktif</span>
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
  </div>

  <script>
    let activeTable = 'pegawai';

    async function loadTables() {
      try {
        const res = await fetch('/api/database/tables');
        const data = await res.json();
        document.getElementById('dbModeBadge').textContent = 'Mode: ' + data.active_mode;

        const listEl = document.getElementById('tableList');
        listEl.innerHTML = '';

        data.tables.forEach(t => {
          const item = document.createElement('div');
          item.className = 'table-item' + (t.table_name === activeTable ? ' active' : '');
          item.dataset.table = t.table_name;
          item.onclick = () => selectTable(t.table_name);
          item.innerHTML = `<span><i class="fa-solid fa-table"></i> ${t.table_name}</span> <span class="badge">${t.row_count}</span>`;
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
      document.getElementById('sqlQuery').value = `SELECT * FROM ${tableName}`;
      loadTableData(tableName);
    }

    async function loadTableData(tableName) {
      document.getElementById('currentTableTitle').innerHTML = `<i class="fa-solid fa-table"></i> Tabel: ${tableName}`;
      document.getElementById('tableHeaderLabel').textContent = `Isi Tabel '${tableName}'`;
      
      try {
        const res = await fetch(`/api/database/table/${tableName}`);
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
        const res = await fetch('/api/database/query', {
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
      thead.innerHTML = columns.map(c => `<th>${c}</th>`).join('');

      const tbody = document.getElementById('tbodyRows');
      if (rows.length === 0) {
        tbody.innerHTML = `<tr><td colspan="${columns.length}" style="text-align:center; padding: 30px; color:#A0AEC0;">Belum ada data pada tabel ini.</td></tr>`;
        return;
      }

      tbody.innerHTML = rows.map(r => {
        return '<tr>' + columns.map(c => {
          const val = r[c];
          if (val === null || val === undefined) return '<td class="null-val">NULL</td>';
          return `<td>${val}</td>`;
        }).join('') + '</tr>';
      }).join('');
    }

    window.onload = loadTables;
  </script>
</body>
</html>
"""
