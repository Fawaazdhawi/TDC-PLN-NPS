"""
Automated Test Suite — Day 1 (Dafa): AuthController, Loop-Back Validation, & RBAC 4 Aktor
Menguji kesesuaian kode dengan Diagram Swimlane MVC 1 (diagram_aset/mvc_1_auth_login.png)
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._isolated_env  # noqa: F401,E402 — WAJIB sebelum import main: isolasi DB & SMTP dari produksi

from fastapi.testclient import TestClient
from main import app

client = TestClient(app)


def run_day1_tests():
    print("=" * 72)
    print("PENGUJIAN OTOMATIS DAY 1 (DAFA): AUTHENTICATION & RBAC 4 ROLE AKTOR")
    print("=" * 72)

    # 1. Test Validasi Form Kosong (Loop-Back ke LoginView)
    r1 = client.post("/api/auth/login", json={"username_nid": "", "password": ""})
    assert r1.status_code == 400
    assert r1.json()["detail"]["mvc_trace"]["loop_back_view"] == "LoginView"
    print("[PASS] 1. Validasi Input Kosong -> 400 Bad Request (Loop-back ke LoginView)")

    # 2. Test NID Tidak Terdaftar (Loop-Back ke LoginView + Anti-Enumerasi)
    r2 = client.post("/api/auth/login", json={"username_nid": "9999999X", "password": "pln12345"})
    assert r2.status_code == 401
    assert r2.json()["detail"]["error_code"] == "INVALID_CREDENTIALS"
    assert r2.json()["detail"]["mvc_trace"]["loop_back_view"] == "LoginView"
    print("[PASS] 2. NID Tidak Terdaftar   -> 401 Unauthorized INVALID_CREDENTIALS (Loop-back ke LoginView)")

    # 3. Test Password Salah (Loop-Back ke LoginView + Pesan & error_code identik)
    r3 = client.post("/api/auth/login", json={"username_nid": "8810001A", "password": "salahpassword"})
    assert r3.status_code == 401
    assert r3.json()["detail"]["error_code"] == "INVALID_CREDENTIALS"
    assert r3.json()["detail"]["error_code"] == r2.json()["detail"]["error_code"]
    assert r3.json()["detail"]["message"] == r2.json()["detail"]["message"]
    assert r3.json()["detail"]["mvc_trace"]["loop_back_view"] == "LoginView"
    print("[PASS] 3. Password Bcrypt Salah -> 401 Unauthorized INVALID_CREDENTIALS (Anti-Enumerasi)")

    # 4. Test Login Sukses untuk Ke-4 Role Aktor & Verifikasi Target View Routing
    expected_actors = [
        ("8810001A", "admin", "AdminDashboardView", True, False),
        ("9210002B", "staff", "StaffDashboardView", False, False),
        ("8510003C", "manajemen", "ManajemenDashboardView", False, True),
        ("9510004D", "viewer", "ViewerProfileView", False, False),
    ]
    tokens = {}

    for nid, expected_role, expected_view, can_jabatan, hide_table in expected_actors:
        res = client.post("/api/auth/login", json={"username_nid": nid, "password": "pln12345"})
        assert res.status_code == 200, f"Gagal login untuk {nid}: {res.text}"
        data = res.json()
        assert data["user"]["role"] == expected_role
        assert data["routing"]["target_view"] == expected_view
        assert data["routing"]["permissions"]["can_manage_kode_jabatan"] == can_jabatan
        assert data["routing"]["hide_detail_table_by_default"] == hide_table
        tokens[expected_role] = data["access_token"]
        print(
            f"[PASS] 4. Login Role '{expected_role.upper():9s}' ({nid}) -> "
            f"Target View: {expected_view} | Kelola Jabatan: {can_jabatan} | Hide Tabel Awal: {hide_table}"
        )

    # 5. Test Guard Eksklusif Admin: Kelola Kode Jabatan (Aturan Mas Risanto)
    # Admin harus diizinkan (200 OK)
    res_admin = client.post(
        "/api/auth/verify-jabatan-access",
        headers={"Authorization": f"Bearer {tokens['admin']}"}
    )
    assert res_admin.status_code == 200
    print("[PASS] 5a. Guard Kode Jabatan diakses ADMIN     -> 200 Authorized")

    # Staff, Manajemen, dan Viewer harus ditolak (403 Forbidden)
    for forbidden_role in ["staff", "manajemen", "viewer"]:
        res_forbid = client.post(
            "/api/auth/verify-jabatan-access",
            headers={"Authorization": f"Bearer {tokens[forbidden_role]}"}
        )
        assert res_forbid.status_code == 403
        print(f"[PASS] 5b. Guard Kode Jabatan diakses {forbidden_role.upper():9s} -> 403 Forbidden (Ditolak Sesuai Aturan)")

    # 6. Test Endpoint Daftar Akun Terdaftar untuk Autocomplete Login
    res_accounts = client.get("/api/auth/registered-accounts")
    assert res_accounts.status_code == 200
    data_accounts = res_accounts.json()
    assert data_accounts["status"] == "success"
    assert isinstance(data_accounts["accounts"], list)
    assert len(data_accounts["accounts"]) >= 4
    # Pastikan data aman (tanpa password_hash) dan memiliki kunci nid & nama
    first_acc = data_accounts["accounts"][0]
    assert "nid" in first_acc and "nama" in first_acc and "role" in first_acc
    assert "password_hash" not in first_acc
    print(f"[PASS] 6. Endpoint Registered-Accounts -> 200 OK ({len(data_accounts['accounts'])} akun terdeteksi untuk autocomplete)")

    print("=" * 72)
    print("SEMUA PENGUJIAN DAY 1 (DAFA) LULUS 100% TANPA ERROR!")
    print("=" * 72)


if __name__ == "__main__":
    run_day1_tests()
