"""Hermetic tests for portal visibility, agenda PIC redaction, TV card footer removal, and default-off cert instansi."""
from pathlib import Path
from unittest.mock import patch

import tests._isolated_env  # noqa: F401  # MUST be imported before app/db

from fastapi.testclient import TestClient

from main import app
from config.database import Base, SessionLocal, engine
from models import KodeJabatan, Pegawai, Pelatihan
from models.tdc_reservasi import Agenda, Room
from services.sertifikat_eksternal_service import generate_certificate_for_pelatihan
from tests._isolated_env import ROOT

Base.metadata.create_all(bind=engine)
client = TestClient(app)


def _user_dict(username: str, group: str, role: str, user_id: int = 1, can_approve: bool = False) -> dict:
    return {
        "username": username,
        "id_user": user_id,
        "nid": username.upper(),
        "fullname": username,
        "role": "admin" if role == "admin" else ("staff" if role == "staff" else "viewer"),
        "group": group,
        "reservasi_role": role,
        "can_approve_reservasi": can_approve,
        "can_access_dashboard": role in ("admin", "staff", "manajemen"),
        "can_manage_master": role == "admin",
        "is_admin": role == "admin",
    }


def test_display_agenda_and_matrix_hide_pic_except_admin_staff():
    from controllers.reservasi.agenda_controller import get_tdc_user_optional

    db = SessionLocal()
    try:
        room = db.query(Room).first()
        if not room:
            room = Room(room_nama="Ruang Uji PIC", room_kapasitas="20")
            db.add(room)
            db.commit()
            db.refresh(room)
        ag = Agenda(
            agenda_kode="REV-PIC-TEST-01",
            agenda_nama="Rapat Uji Sembunyi PIC",
            agenda_detail="Uji visibilitas PIC",
            agenda_tempat=str(room.room_id),
            tgl_agenda="2036-08-12",
            tgl_selesai="2036-08-12",
            waktu="09:00",
            waktu_selesai="11:00",
            agenda_pic_nama="Danang Rahasia",
            agenda_pic_kontak="081234567890",
            jenis_agenda=1,
            user_id=1,
        )
        db.add(ag)
        db.commit()
        ag_id = ag.agenda_id
        room_id = room.room_id
    finally:
        db.close()

    try:
        cases_hidden = [
            ("guest", None),
            ("viewer", _user_dict("viewer_pic", "Pegawai", "viewer", user_id=901, can_approve=False)),
            ("manajemen", _user_dict("mgmt_pic", "Manajemen TDC", "manajemen", user_id=902, can_approve=False)),
        ]
        cases_visible = [
            ("staff", _user_dict("staff_pic", "Staff TDC", "staff", user_id=903, can_approve=True)),
            ("admin", _user_dict("admin_pic", "Administrator", "admin", user_id=1, can_approve=True)),
        ]

        # Guest, viewer, manajemen: NO pic_nama, NO pic_kontak
        for label, usr in cases_hidden:
            app.dependency_overrides[get_tdc_user_optional] = (lambda u=usr: u)
            ev = [e for e in client.get("/api/display/agenda").json()["data"] if e["id"] == str(ag_id)][0]
            assert "pic_nama" not in ev, f"{label} leaked pic_nama in display_agenda"
            assert "pic_kontak" not in ev, f"{label} leaked pic_kontak in display_agenda"

            mat = client.get("/api/agenda/matrix?target_date=2036-08-12").json()["data"]
            rm = [r for r in mat if r["room_id"] == room_id][0]
            s9 = [s for s in rm["slots"] if s["hour"] == "09:00"][0]
            assert s9["pic_nama"] is None, f"{label} leaked pic_nama in matrix"

        # Staff & admin: CAN see pic_nama & pic_kontak
        for label, usr in cases_visible:
            app.dependency_overrides[get_tdc_user_optional] = (lambda u=usr: u)
            ev = [e for e in client.get("/api/display/agenda").json()["data"] if e["id"] == str(ag_id)][0]
            assert ev["pic_nama"] == "Danang Rahasia", f"{label} missing pic_nama"
            assert ev["pic_kontak"] == "081234567890", f"{label} missing pic_kontak"

            mat = client.get("/api/agenda/matrix?target_date=2036-08-12").json()["data"]
            rm = [r for r in mat if r["room_id"] == room_id][0]
            s9 = [s for s in rm["slots"] if s["hour"] == "09:00"][0]
            assert s9["pic_nama"] == "Danang Rahasia", f"{label} missing pic_nama in matrix"
    finally:
        app.dependency_overrides.pop(get_tdc_user_optional, None)
        db = SessionLocal()
        try:
            db.query(Agenda).filter(Agenda.agenda_id == ag_id).delete()
            db.commit()
        finally:
            db.close()


def test_generate_certificate_for_pelatihan_omits_instansi_by_default():
    db = SessionLocal()
    try:
        jbt = db.query(KodeJabatan).first()
        if not jbt:
            jbt = KodeJabatan(kode_jabatan="JBT-UJI-OM", nama_jabatan="Staff Uji", divisi_unit="TDC")
            db.add(jbt)
            db.commit()
            db.refresh(jbt)
        peg = db.query(Pegawai).filter(Pegawai.nid == "UNITTEST_OM_01").first()
        if not peg:
            peg = Pegawai(
                nid="UNITTEST_OM_01",
                nama_lengkap="Danang Uji OM",
                id_jabatan=jbt.id_jabatan,
                unit_kerja="OM",
                email_korporat="danang.uji@pln.co.id",
            )
            db.add(peg)
            db.commit()
            db.refresh(peg)
        pel = Pelatihan(
            id_pegawai=peg.id_pegawai,
            judul_pelatihan="Pelatihan Uji Default Tanpa Unit",
            penyelenggara="PT PLN Nusantara Power Services",
            tahun_pelaksanaan=2026,
            is_non_expired=1,
        )
        db.add(pel)
        db.commit()
        db.refresh(pel)

        captured = {}

        def _fake_render(pdf_data, db=None):
            captured.clear()
            captured.update(pdf_data)
            return b"%PDF-1.4\n%fake\n"

        with patch("services.sertifikat_eksternal_service.generate_certificate_pdf", side_effect=_fake_render):
            # Default (no include_instansi flag): instansi MUST be empty string
            generate_certificate_for_pelatihan(
                db,
                pel.id_pelatihan,
                {
                    "nama_penandatangan": "Pejabat Uji",
                    "jabatan_penandatangan": "GM Uji",
                },
            )
            assert captured["instansi"] == ""

            # Explicit include_instansi=True: includes unit kerja
            generate_certificate_for_pelatihan(
                db,
                pel.id_pelatihan,
                {
                    "nama_penandatangan": "Pejabat Uji",
                    "jabatan_penandatangan": "GM Uji",
                    "include_instansi": True,
                },
            )
            assert "OM" in captured["instansi"]
    finally:
        try:
            if "pel" in locals() and pel.id_pelatihan:
                db.query(Pelatihan).filter(Pelatihan.id_pelatihan == pel.id_pelatihan).delete()
            if "peg" in locals() and peg.id_pegawai:
                db.query(Pegawai).filter(Pegawai.id_pegawai == peg.id_pegawai).delete()
            db.commit()
        except Exception:
            db.rollback()
        db.close()


def test_ui_templates_enforce_visibility_and_defaults():
    portal = (Path(ROOT) / "views/reservasi/index.html").read_text(encoding="utf-8")
    assert '<v-btn v-if="isLoggedIn" text @click="setView(\'agenda\')"' in portal
    assert '<v-btn v-if="isLoggedIn" text @click="setView(\'matrix\')"' in portal
    assert 'aria-label="Pencari Slot Ruangan Instan"' in portal
    assert '<!-- PIC Pemohon (khusus admin & staff pengelola) -->\n                                <v-col v-if="canApproveReservasi"' in portal
    assert '<!-- Kontak WhatsApp (khusus admin & staff pengelola) -->\n                                <v-col v-if="canApproveReservasi"' in portal
    assert '<th v-if="canApproveReservasi">PIC</th>' in portal

    tv = (Path(ROOT) / "views/reservasi/tv_signage.html").read_text(encoding="utf-8")
    assert 'Detail &amp; QR Presensi &rarr;' not in tv
    assert '<div class="tv-card-foot">' not in tv

    dash = (Path(ROOT) / "views/reservasi/dashboard.html").read_text(encoding="utf-8")
    assert 'Klik untuk Detail &amp; QR &rarr;' not in dash
    assert '<div class="tv-card-foot">' not in dash

    mon = (Path(ROOT) / "views/index.html").read_text(encoding="utf-8")
    assert 'id="genSingleIncludeInstansi"' in mon
    assert 'id="genSingleInstansi"' in mon and 'disabled>' in mon
    assert 'id="bulkOptIncludeInstansi"\n                        data-change="onBulkMappingChange">' in mon
