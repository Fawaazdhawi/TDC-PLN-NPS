"""
CLI Database Explorer: Alat Terminal untuk Memeriksa & Melihat Database (Theo)
Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai — PT PLN Nusantara Power Services (Divisi TDC)

Penggunaan:
  python db_cli.py tables              -> Melihat daftar 8 tabel dan jumlah barisnya
  python db_cli.py show <nama_tabel>   -> Melihat isi baris tabel (contoh: python db_cli.py show pegawai)
  python db_cli.py sql "<kueri SELECT>"-> Menjalankan kueri SQL langsung di terminal

Author: Theo Kawalisa Pinem (Database Engineer)
"""

import sys
from sqlalchemy import text
from config.database import engine, ACTIVE_DB_MODE, ensure_tables_and_seed


def print_table(columns, rows):
    if not rows:
        print("    (Tabel kosong / tidak ada data)")
        return

    # Hitung lebar maksimum tiap kolom
    col_widths = {c: len(c) for c in columns}
    for r in rows:
        for c in columns:
            val_str = str(r.get(c, "")) if r.get(c) is not None else "NULL"
            col_widths[c] = max(col_widths[c], min(len(val_str), 35))

    header = " | ".join(f"{c:<{col_widths[c]}}" for c in columns)
    separator = "-+-".join("-" * col_widths[c] for c in columns)
    print("    " + header)
    print("    " + separator)

    for r in rows:
        line = []
        for c in columns:
            val = r.get(c)
            val_str = str(val) if val is not None else "NULL"
            if len(val_str) > 35:
                val_str = val_str[:32] + "..."
            line.append(f"{val_str:<{col_widths[c]}}")
        print("    " + " | ".join(line))


def show_tables():
    ensure_tables_and_seed()
    print(f"\n⚡ MODE DATABASE AKTIF: {ACTIVE_DB_MODE}\n")
    print(f"    {'-' * 45}")
    print(f"    {'No. Nama Tabel':<30} | {'Jumlah Baris'}")
    print(f"    {'-' * 45}")

    tables = [
        "kode_jabatan",
        "pegawai",
        "users",
        "master_jenis_sertifikasi",
        "sertifikasi",
        "riwayat_sertifikasi",
        "pelatihan",
        "log_notifikasi_email"
    ]

    with engine.connect() as conn:
        for idx, t in enumerate(tables, 1):
            try:
                res = conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar() or 0
                print(f"    {idx}. {t:<27} | {res:>6} baris")
            except Exception:
                print(f"    {idx}. {t:<27} |      0 baris")
    print(f"    {'-' * 45}\n")
    print("💡 Ketik: python db_cli.py show <nama_tabel> untuk melihat rincian datanya.\n")


def show_table_data(table_name):
    ensure_tables_and_seed()
    print(f"\n📂 ISI TABEL: '{table_name}' ({ACTIVE_DB_MODE})\n")
    with engine.connect() as conn:
        try:
            result = conn.execute(text(f"SELECT * FROM {table_name} LIMIT 50"))
            columns = list(result.keys())
            rows = [dict(zip(columns, row)) for row in result.fetchall()]
            print_table(columns, rows)
            print(f"\n    Total: {len(rows)} baris ditampilkan.\n")
        except Exception as e:
            print(f"❌ Error: {str(e)}\n")


def run_sql(query_str):
    ensure_tables_and_seed()
    print(f"\n⚡ MENJALANKAN SQL: {query_str} ({ACTIVE_DB_MODE})\n")
    with engine.connect() as conn:
        try:
            result = conn.execute(text(query_str))
            columns = list(result.keys())
            rows = [dict(zip(columns, row)) for row in result.fetchall()]
            print_table(columns, rows)
            print(f"\n    Total: {len(rows)} baris diperoleh.\n")
        except Exception as e:
            print(f"❌ Error SQL: {str(e)}\n")


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("tables", "list"):
        show_tables()
    elif args[0] == "show" and len(args) > 1:
        show_table_data(args[1])
    elif args[0] == "sql" and len(args) > 1:
        run_sql(args[1])
    else:
        print("\nPerintah tidak dikenal. Pilihan perintah:")
        print("  python db_cli.py tables")
        print("  python db_cli.py show pegawai")
        print("  python db_cli.py show sertifikasi")
        print("  python db_cli.py sql \"SELECT * FROM pegawai\"\n")


if __name__ == "__main__":
    main()
