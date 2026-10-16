"""
Automated Test Suite — Day 2 (Dafa):
- Kalkulasi Otomatis Masa Berlaku 3 Tahun vs 5 Tahun dari Master Kode Sertifikasi
- Auto-Rename PDF Standar ({NID}_{Nama}_{KodeSertifikasi}_{Tahun}.pdf) & Hook Auto-Slicer
- Transaksi ACID Perpanjangan Sertifikat & Penyimpanan History di `riwayat_sertifikasi` (Data Lama Tetap Stay!)
- Pelatihan Biasa Non-Expired
- Agregasi Statistik Dashboard Eksekutif Manajemen (Bar/Oval Chart Hijau-Kuning-Merah + Toggle 'Lihat Detail')
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main: isolasi DB & SMTP dari produksi

from fastapi.testclient import TestClient
from main import app
from services.file_ingest_service import parse_standardized_pdf_filename

client = TestClient(app)


def get_token(nid: str) -> str:
    res = client.post("/api/auth/login", json={"username_nid": nid, "password": "pln12345"})
    assert res.status_code == 200
    return res.json()["access_token"]


def run_day2_tests():
    print("=" * 78)
    print("PENGUJIAN OTOMATIS DAY 2 (DAFA): SERTIFIKASI 3/5 THN, HISTORY ACID, & DASHBOARD")
    print("=" * 78)

    staff_token = get_token("9210002B")      # Staff TDC (Mbak Sekar)
    manajemen_token = get_token("8510003C")  # Manajemen (Pak Hendra)
    viewer_token = get_token("9510004D")     # Viewer / Pegawai (Budi Santoso)

    headers_staff = {"Authorization": f"Bearer {staff_token}"}
    headers_manajemen = {"Authorization": f"Bearer {manajemen_token}"}
    headers_viewer = {"Authorization": f"Bearer {viewer_token}"}

    # 1. Test Input Sertifikasi Baru Durasi 5 Tahun (SKK-KON-05) + Auto-Rename PDF
    res_create = client.post(
        "/api/sertifikasi",
        headers=headers_staff,
        json={
            "id_pegawai": 4,
            "id_jenis_sertifikasi": 4,  # SKK-KON-05 -> Masa Berlaku 5 Tahun
            "nomor_sertifikat": "No. 777/LPJK-KON/2026",
            "judul_sertifikasi": "Sertifikat Kompetensi Kerja Konstruksi Ketenagalistrikan",
            "tahun_sertifikasi": 2026,
            "tgl_terbit": "2026-03-10",
            "nama_file_pdf": "scan_mentah_acak.pdf"
        }
    )
    assert res_create.status_code == 200, res_create.text
    created_data = res_create.json()["data"]
    assert created_data["masa_berlaku_tahun"] == 5
    assert created_data["tgl_expired"] == "2031-03-10"
    assert created_data["file_pdf_path"] == "storage/sertifikat/9510004D_Budi_Santoso_SKK-KON-05_2026.pdf"
    print(
        f"[PASS] 1. Input Sertifikasi 5 Tahun -> Expired Otomatis: {created_data['tgl_expired']} | "
        f"Auto-Rename PDF: {created_data['standardized_pdf_name']}"
    )

    # 2. Test Validasi Penolakan File Bukan .PDF (Loop-back ke SertifikasiModalView)
    res_bad_file = client.post(
        "/api/sertifikasi",
        headers=headers_staff,
        json={
            "id_pegawai": 4,
            "id_jenis_sertifikasi": 1,
            "nomor_sertifikat": "No. 111/TEST/2026",
            "judul_sertifikasi": "Sertifikasi Test File Salah",
            "tahun_sertifikasi": 2026,
            "tgl_terbit": "2026-03-10",
            "nama_file_pdf": "bukan_pdf.docx"
        }
    )
    assert res_bad_file.status_code == 400
    assert res_bad_file.json()["detail"]["mvc_trace"]["loop_back_view"] == "SertifikasiModalView"
    print("[PASS] 2. Validasi File Bukan .PDF  -> 400 Bad Request (Loop-back ke SertifikasiModalView)")

    # 3. Test Perpanjangan Sertifikat (ID=3 milik Sekar yang EXPIRED tahun 2022 -> Diperpanjang ke 2026)
    # Pastikan data lama (2022) pindah ke riwayat_sertifikasi (TIDAK HILANG!)
    res_renew = client.post(
        "/api/sertifikasi/3/renew",
        headers=headers_staff,
        json={
            "nomor_sertifikat_baru": "No. 999/LSP-GEN-RENEW/2026",
            "tahun_sertifikasi_baru": 2026,
            "tgl_terbit_baru": "2026-05-01",
            "nama_file_pdf_baru": "scan_baru_2026.pdf"
        }
    )
    assert res_renew.status_code == 200, res_renew.text
    renew_json = res_renew.json()
    updated_cert = renew_json["updated_sertifikasi"]
    archived_hist = renew_json["archived_history"]

    # Sertifikat baru (SKT-KIT-02 durasi 3 tahun: 2026-05-01 -> 2029-05-01)
    assert updated_cert["nomor_sertifikat"] == "No. 999/LSP-GEN-RENEW/2026"
    assert updated_cert["tgl_expired"] == "2029-05-01"
    assert updated_cert["status_masa_berlaku"] == "AKTIF"
    # Sertifikat lama (2022) tetap tersimpan utuh di History!
    assert archived_hist["nomor_sertifikat_lama"] == "No. 019/LSP-GEN/2022"
    assert archived_hist["tahun_sertifikasi_lama"] == 2022
    assert archived_hist["file_pdf_lama_path"] == "storage/sertifikat/9210002B_Sekar_Ayu_Ningrum_SKT-KIT-02_2022.pdf"
    print(
        f"[PASS] 3. Perpanjangan ACID Sukses  -> Data Baru Expired: {updated_cert['tgl_expired']} | "
        f"Data Lama ({archived_hist['nomor_sertifikat_lama']}) Tersimpan Utuh di History!"
    )

    # 4. Verifikasi Endpoint GET /api/sertifikasi/3/riwayat (Untuk Modal Riwayat Fawwaz)
    res_hist = client.get("/api/sertifikasi/3/riwayat", headers=headers_staff)
    assert res_hist.status_code == 200
    assert res_hist.json()["total_history"] == 1
    print("[PASS] 4. Cek Tabel History (GET /riwayat) -> 1 Arsip Sertifikat Lama Ditemukan")

    # 5. Test Input Pelatihan Biasa (Non-Expired)
    res_pel = client.post(
        "/api/pelatihan",
        headers=headers_staff,
        json={
            "id_pegawai": 4,
            "judul_pelatihan": "Pelatihan Keselamatan Kerja Ruang Terbatas (Confined Space)",
            "penyelenggara": "PLN Pusdiklat",
            "tahun_pelaksanaan": 2026,
            "tgl_mulai": "2026-04-01",
            "tgl_selesai": "2026-04-03"
        }
    )
    assert res_pel.status_code == 200
    assert res_pel.json()["data"]["is_non_expired"] == 1
    print("[PASS] 5. Input Pelatihan Biasa     -> Tersimpan dengan Status NON-EXPIRED (is_non_expired=1)")

    # 6. Test Dashboard Eksekutif Aktor Manajemen (Bar/Oval Chart Hijau-Kuning-Merah + Toggle Lihat Detail)
    res_dash = client.get("/api/dashboard/summary?tahun=2026", headers=headers_manajemen)
    assert res_dash.status_code == 200
    dash = res_dash.json()
    assert "AKTIF" in dash["status_counts"] and "WARNING" in dash["status_counts"] and "EXPIRED" in dash["status_counts"]
    assert dash["manajemen_ui_config"]["hide_detail_table_by_default"] is True
    assert dash["manajemen_ui_config"]["toggle_button_label"] == "Lihat Detail"
    print(
        f"[PASS] 6. Dashboard Manajemen       -> Counts: {dash['status_counts']} | "
        f"Persentase: {dash['status_percentages']} | Hide Tabel Awal: True"
    )

    # 7. Test Hook Parser Nama File Standar untuk Proyek Pribadi Auto-Slicer PDF Dafa
    parsed = parse_standardized_pdf_filename("9510004D_Budi_Santoso_SKT-KIT-01_2026.pdf")
    assert parsed is not None
    assert parsed["nid"] == "9510004D" and parsed["kode_sertifikasi"] == "SKT-KIT-01" and parsed["tahun"] == 2026
    print("[PASS] 7. Hook Auto-Slicer PDF      -> Parser Nama File Standar Siap Plug-and-Play!")

    print("=" * 78)
    print("SEMUA PENGUJIAN DAY 2 (DAFA) LULUS 100% TANPA ERROR!")
    print("=" * 78)


if __name__ == "__main__":
    run_day2_tests()
