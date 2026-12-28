# ============================================================================
# KATEGORI        : BACKEND SERVICE - UNIFIED PORTAL CMS (BERANDA & TENTANG KAMI)
# FUNGSI          : Skema terpadu DEFAULT_PORTAL_CMS untuk seluruh teks, foto,
#                   dan video di halaman Beranda & Tentang Kami; sanitasi nh3 &
#                   validasi URL media; penyimpanan di reservasi.settings; GC
#                   media orphan /images/portal/; audit trail; & WS broadcast.
# CARI            : [CARI: portal cms, beranda tentang kami, DEFAULT_PORTAL_CMS, get_portal_cms, save_portal_cms]
# TITIK UBAH UTAMA: DEFAULT_PORTAL_CMS, normalize_and_validate_portal_cms, get_portal_cms, save_portal_cms, reset_portal_cms
# ============================================================================

"""Layanan CMS Terpadu untuk halaman Beranda & Tentang Kami pada Portal TDC."""

from __future__ import annotations

import copy
import json
import os
import re
from typing import Any, Dict, List, Optional, Set
from urllib.parse import urlparse

import nh3
from fastapi import HTTPException, Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from models.tdc_reservasi import Page, Room, Setting, Slideshow
from services.audit_service import record_audit
from services.reservasi.media_helper import PORTAL_DOC_FOLDER, cleanup_media_file, is_video_url
from services.reservasi.realtime import broadcast_event
from services.sertifikasi_service import escape_like
from services.ttl_cache import cached_call, invalidate_cache

PORTAL_CMS_SETTING_KEY = "portal_cms_content_json"
PORTAL_CMS_CACHE_KEY = "portal_cms:data"
SLIDESHOW_SEED_FLAG = "slideshow_defaults_seeded"
PAGES_SEED_FLAG = "pages_defaults_seeded"

DEFAULT_HOME_SLIDES: List[Dict[str, Any]] = [
    {
        "title_slide": "Training Development Center",
        "deskripsi_slide": "Fasilitas pembelajaran teknik ketenagalistrikan dan sertifikasi kompetensi terintegrasi PT PLN NPS.",
        "image_slide": "/images/carousels/1767681229_1f3c6f863e675dc97e64.jpg",
        "status": 1,
    },
    {
        "title_slide": "Simulator Pembangkit Digital",
        "deskripsi_slide": "Simulasi operasi PLTU & PLTMG berstandar kontrol ruang kendali pembangkit modern.",
        "image_slide": "/images/carousels/1767680150_06d8e20f04eba2aaaf94.jpg",
        "status": 1,
    },
    {
        "title_slide": "Auditorium & Ruang Kelas",
        "deskripsi_slide": "Dukungan seminar teknis, asesmen kompetensi, dan koordinasi operasional hingga 58 peserta.",
        "image_slide": "/images/carousels/1767680189_4d60ca375d50aa5701dc.jpg",
        "status": 1,
    },
    {
        "title_slide": "Workshop Praktik Pembangkit",
        "deskripsi_slide": "Area bengkel listrik, mekanik, dan instrumentasi dengan standar prosedur K3 ketenagalistrikan.",
        "image_slide": "/images/carousels/1767836510_c0e60479ffceec077111.jpg",
        "status": 1,
    },
]

DEFAULT_PORTAL_PAGES: List[Dict[str, Any]] = [
    {
        "slug": "terms",
        "page_title": "Syarat & Ketentuan Layanan",
        "page_title_en": "Terms & Conditions",
        "page_body": (
            "<h3>Ketentuan Umum Reservasi Fasilitas TDC</h3>"
            "<p>Layanan reservasi ruangan, simulator, workshop, dan auditorium Training Development Center (TDC) "
            "PT PLN Nusantara Power Services diperuntukkan bagi kegiatan pelatihan, sertifikasi, asesmen kompetensi, "
            "dan rapat dinas resmi.</p>"
            "<ul>"
            "<li><strong>Pengajuan &amp; Verifikasi:</strong> Permohonan reservasi diproses oleh Sekretariat TDC "
            "berdasarkan ketersediaan slot dan prioritas program kediklatan.</li>"
            "<li><strong>Tata Tertib &amp; K3:</strong> Seluruh peserta dan pemohon wajib mematuhi prosedur keselamatan "
            "kerja (K3) serta menjaga kebersihan dan keutuhan peralatan simulator/workshop.</li>"
            "<li><strong>Perubahan &amp; Pembatalan:</strong> Perubahan jadwal atau pembatalan kegiatan wajib "
            "dikonfirmasikan ke Sekretariat TDC paling lambat H-1 sebelum pelaksanaan.</li>"
            "</ul>"
        ),
        "active": 1,
    },
    {
        "slug": "privacy",
        "page_title": "Kebijakan Privasi",
        "page_title_en": "Privacy Policy",
        "page_body": (
            "<h3>Perlindungan Data Reservasi &amp; Presensi Digital</h3>"
            "<p>Portal Manajemen TDC mengumpulkan data identitas pemohon reservasi (nama, NID, unit/instansi, email, "
            "dan nomor WhatsApp) serta data presensi digital peserta semata-mata untuk keperluan administrasi "
            "penjadwalan, notifikasi status reservasi, dan dokumentasi daftar hadir resmi.</p>"
            "<ul>"
            "<li>Data tidak dibagikan kepada pihak ketiga di luar kepentingan operasional kediklatan PT PLN NPS.</li>"
            "<li>Media foto dan tanda tangan presensi dikelola dengan pembatasan akses berbasis peran (RBAC) "
            "dan kebijakan retensi internal.</li>"
            "</ul>"
        ),
        "active": 1,
    },
    {
        "slug": "contact",
        "page_title": "Catatan Sekretariat TDC",
        "page_title_en": "TDC Secretariat Notes",
        "page_body": (
            "<p>Untuk kebutuhan kunjungan survei ruangan, penjadwalan pelatihan berskala besar, atau koordinasi "
            "fasilitas simulator &amp; workshop di luar jam kerja reguler, silakan hubungi narahubung Sekretariat TDC "
            "melalui WhatsApp atau email resmi di bawah ini.</p>"
        ),
        "active": 1,
    },
    {
        "slug": "today",
        "page_title": "Pengantar Agenda Harian",
        "page_title_en": "Daily Schedule Introduction",
        "page_body": (
            "<p>Pantau linimasa pelatihan dan jadwal seluruh ruangan TDC secara real-time. Gunakan tautan presensi "
            "digital pada agenda aktif untuk pencatatan kehadiran peserta hari ini.</p>"
        ),
        "active": 1,
    },
]

_NH3_ALLOWED_TAGS = {
    "p", "br", "strong", "b", "em", "i", "u", "s", "del",
    "h1", "h2", "h3", "h4", "h5", "h6",
    "ul", "ol", "li", "blockquote", "pre", "code",
    "a", "img", "table", "thead", "tbody", "tr", "th", "td",
    "hr", "span", "div", "figure", "figcaption", "sub", "sup",
}
_NH3_ALLOWED_ATTRS = {
    "a": {"href", "title", "target"},
    "img": {"src", "alt", "title", "width", "height"},
    "th": {"colspan", "rowspan"},
    "td": {"colspan", "rowspan"},
}
_NH3_ALLOWED_URL_SCHEMES = {"http", "https", "mailto"}

DEFAULT_PORTAL_CMS: Dict[str, Any] = {
    "branding": {
        "primary_logo_url": "/assets/images/pln_logo.png",
        "secondary_logo_url": "/assets/images/tdc_logo.png",
        "show_secondary_logo": True,
        "portal_name": "Manajemen TDC",
        "console_name": "Manajemen TDC",
        "monitoring_name": "Monitoring TDC",
        "org_subtitle": "PT PLN NPS · DIVISI TDC",
    },
    "home": {
        "hero_title": "Ruang kelas, workshop, dan simulator dalam satu jadwal.",
        "hero_lead": "Periksa ketersediaan slot per 30 menit pada {room_count} fasilitas TDC PT PLN NPS dan ajukan reservasi dalam satu alur.",
        "hero_cta_primary": "Ajukan Reservasi",
        "hero_cta_secondary": "Lacak Status",
        "finder_date_label": "Tanggal Kegiatan",
        "finder_start_label": "Mulai (WIB)",
        "finder_end_label": "Selesai (WIB)",
        "finder_button_label": "Cari Ruangan Tersedia",
        "facility_section_title": "Ekosistem Fasilitas & Akses Cepat",
        "facility_section_lead": "Empat klaster pelatihan visual di tiga lantai gedung TDC — klik kartu untuk langsung menyaring katalog atau jadwal.",
        "facility_catalog_cta": "Katalog {room_count} Ruangan",
        "facility_cards": [
            {
                "id": "ch1",
                "tag": "01 · KLASTER",
                "title": "Simulator Pembangkit",
                "desc": "Simulator PLTU & PLTMG untuk simulasi gangguan sistem, manuver start-up/shut-down, dan asesmen operator unit.",
                "media_type": "image",
                "media_url": "/images/carousels/1767680150_06d8e20f04eba2aaaf94.jpg",
                "poster_url": "",
                "portrait": False,
                "cta_label": "Lihat Simulator",
                "target_view": "services",
                "target_type_filter": "Simulator",
            },
            {
                "id": "ch2",
                "tag": "02 · KLASTER",
                "title": "Workshop & Praktik K3",
                "desc": "Workshop Listrik, Mekanik, dan Instrumentasi untuk penguasaan pemeliharaan pembangkit serta simulasi prosedur keselamatan K3.",
                "media_type": "image",
                "media_url": "/images/carousels/1767836510_c0e60479ffceec077111.jpg",
                "poster_url": "",
                "portrait": True,
                "cta_label": "Cek Workshop",
                "target_view": "services",
                "target_type_filter": "Workshop",
            },
            {
                "id": "ch3",
                "tag": "03 · KLASTER",
                "title": "Kelas, Lab Bahasa & Auditorium",
                "desc": "Ruang kelas Lantai 2 & 3 berkapasitas 10–40 peserta, Lab Bahasa, serta Ruang Auditorium 58 kursi untuk seminar nasional.",
                "media_type": "image",
                "media_url": "/images/carousels/1767680189_4d60ca375d50aa5701dc.jpg",
                "poster_url": "",
                "portrait": False,
                "cta_label": "Jadwal Hari Ini",
                "target_view": "agenda",
                "target_type_filter": "Kelas & Auditorium",
            },
            {
                "id": "ch4",
                "tag": "04 · KLASTER",
                "title": "Sistem Reservasi & Matriks Presisi",
                "desc": "Penjadwalan transparan dengan validasi bentrok slot hingga presisi 30 menit dan persetujuan terstruktur oleh Sekretariat TDC.",
                "media_type": "image",
                "media_url": "/images/carousels/1767681229_1f3c6f863e675dc97e64.jpg",
                "poster_url": "",
                "portrait": False,
                "cta_label": "Buka Matriks Slot",
                "target_view": "matrix",
                "target_type_filter": "",
            },
        ],
        "floor_explorer_tag": "EKSPLORASI LANTAI · DETAIL RUANG",
        "floor_explorer_title": "Cek Jadwal Ruangan Hari Ini",
        "floor_explorer_all_label": "Semua ({room_count})",
        "ops_flow_tag": "OPERASIONAL & ALUR RESERVASI",
        "ops_flow_title": "Status Hari Ini & 4 Langkah Cepat",
        "ops_flow_cta": "Agenda & Kalender",
        "steps": [
            {"step": "01", "title": "Pilih Ruang", "sub": "Sesuai kapasitas ruang"},
            {"step": "02", "title": "Cek Slot", "sub": "Tanggal & durasi acara"},
            {"step": "03", "title": "Isi Form", "sub": "Acara, PIC & WA"},
            {"step": "04", "title": "Konfirmasi", "sub": "Kode REV- / Email"},
        ],
    },
    "about": {
        "meta_code": "PROFIL & INFRASTRUKTUR DIVISI",
        "meta_org": "PT PLN NUSANTARA POWER SERVICES • DIVISI TDC",
        "hero_title": "Training Development Center",
        "hero_title_accent": "(TDC)",
        "hero_lead": "Pusat pengembangan kompetensi SDM ketenagalistrikan PT PLN Nusantara Power Services dengan Simulator PLTU/PLTMG, bengkel kejuruan, Lab VR VIOLA, Auditorium, dan LMS berbasis AI.",
        "hero_body_html": "",
        "cta_brochure_label": "Brosur Fasilitas",
        "cta_training_catalog_label": "Katalog Pelatihan TDC",
        "cta_catalog_label": "Fasilitas Ruangan",
        "cta_contact_label": "Kontak Pengelola",
        "hero_media_mode": "media",
        "hero_media_type": "video",
        "hero_media_url": "/assets/media/tdc_beranda_hero.mp4",
        "hero_media_poster_url": "/assets/media/tdc_beranda_hero_poster.jpg",
        "hero_media_alt": "Fasilitas Training Development Center PT PLN NPS",
        "hero_media_caption_left": "TDC HQ · KOMPLEKS PELATIHAN & SIMULATOR",
        "hero_media_caption_right": "SIDOARJO • JATIM",
        "brochure_url": "/assets/images/tdc_about_brochure.jpg",
        "brochure_title": "Brosur Resmi Fasilitas & Layanan TDC PLN NPS",
        "catalog_doc_title": "Katalog Resmi Program Pelatihan TDC PT PLN Nusantara Power Services",
        "catalog_doc_sub": "41 program dalam 7 kategori (Simulator, Workshop, Control, Maintenance, Operation, O&M, Training Lainnya) • In-Class, In-House, Blended & Custom Training.",
        "catalog_doc_cta_label": "Lihat Dokumen Asli (PDF)",
        "catalog_doc_pdf_url": "/assets/docs/Katalog_Pelatihan_TDC_PLN_NPS.pdf",
        "catalog_doc_docx_url": "/assets/docs/Katalog_Pelatihan_TDC_PLN_NPS.docx",
        "indicators": [
            {"label": "INDIKATOR 01", "value": "100+", "sub": "Mitra Industri & BUMN Terlayani"},
            {"label": "INDIKATOR 02", "value": "200+", "sub": "Silabus Modul Teknik & Manajerial"},
            {"label": "INDIKATOR 03", "value": "100+", "sub": "Instruktur & Praktisi Tersertifikasi"},
            {"label": "INDIKATOR 04", "value": "Certified", "sub": "Personnel & Standards — SDM Lulusan & Tenaga Teknik Berkualifikasi"},
        ],
        "clusters_kicker": "INFRASTRUKTUR VISUAL",
        "clusters_title": "Klaster Fasilitas Utama TDC",
        "clusters": [
            {
                "id": "simulator",
                "category": "simulator",
                "tag": "SIMULATOR · LT. 3",
                "title": "Ruang Simulator PLTU & PLTMG",
                "desc": "Simulasi operasi normal, start-up, shutdown, dan tanggap darurat CFB Boiler, USC, dan PLTMG.",
                "media_type": "image",
                "media_url": "/images/carousels/1767680150_06d8e20f04eba2aaaf94.jpg",
                "poster_url": "",
                "portrait": False,
                "specs": ["CFB BOILER", "USC STEAM", "PLTMG"],
                "cta_label": "Cek Simulator",
                "target_view": "services",
                "target_type_filter": "Simulator",
            },
            {
                "id": "workshop",
                "category": "workshop",
                "tag": "WORKSHOP · LT. 1",
                "title": "Workshop Praktikum Kejuruan",
                "desc": "Bengkel / Ruang Workshop Listrik (proteksi, motor), Instrumen (kalibrasi sensor/valve), dan Mekanik (turbin, pompa).",
                "media_type": "image",
                "media_url": "/images/carousels/1767836510_c0e60479ffceec077111.jpg",
                "poster_url": "",
                "portrait": True,
                "specs": ["LISTRIK", "INSTRUMEN", "MEKANIK"],
                "cta_label": "Cek Workshop",
                "target_view": "services",
                "target_type_filter": "Workshop",
            },
            {
                "id": "digital",
                "category": "digital",
                "tag": "AUDITORIUM & KELAS · LT. 2–3",
                "title": "Auditorium, Kelas & VIOLA VR",
                "desc": "Auditorium 58 kursi, Ruang Kelas Lantai 2–3, Lab Bahasa, Lab VR VIOLA 3D, serta AI LMS (Self Learning - Power Learning).",
                "media_type": "image",
                "media_url": "/images/carousels/1767680189_4d60ca375d50aa5701dc.jpg",
                "poster_url": "",
                "portrait": False,
                "specs": ["58 KURSI", "VIOLA VR 3D", "AI LMS (POWER LEARNING)"],
                "cta_label": "Cek Kelas & Auditorium",
                "target_view": "services",
                "target_type_filter": "Kelas & Auditorium",
            },
            {
                "id": "library",
                "category": "digital",
                "tag": "PERPUSTAKAAN · TDC HQ",
                "title": "Perpustakaan Fisik & E-Library",
                "desc": "Menyediakan Perpustakaan Fisik dengan referensi teknis pembangkitan dan manual book peralatan industri, serta E-Library bagi peserta diklat.",
                "media_type": "image",
                "media_url": "/images/carousels/1767681229_1f3c6f863e675dc97e64.jpg",
                "poster_url": "",
                "portrait": False,
                "specs": ["REFERENSI TEKNIS", "MANUAL PERALATAN INDUSTRI", "E-LIBRARY"],
                "cta_label": "Ajukan Reservasi",
                "target_view": "booking",
                "target_type_filter": "",
            },
        ],
        "curriculum_kicker": "SILABUS PROGRAM PELATIHAN",
        "curriculum_title": "Kurikulum Teknis & Manajerial TDC",
        "curriculum_cluster_a_title": "Cluster A — Pelatihan Teknis Pembangkitan",
        "curriculum_cluster_b_title": "Cluster B — K3, Keuangan, Administrasi & SCM",
        "curriculum_search_placeholder": "Saring silabus modul (mis. PLTU, PLTMG, K3, Proteksi, SCM, AVR)...",
        "tech_curriculums": [
            "Pelatihan Simulator PLTU (CFB Boiler & Ultra Super Critical)",
            "Pelatihan Simulator PLTMG (High Fidelity Control)",
            "Pelatihan Operasi Pembangkit (Power Plant Operation)",
            "Pelatihan Pemeliharaan Pembangkit (Maintenance & Overhaul)",
            "Pelatihan Asset Management Ketenagalistrikan",
            "Pelatihan Sistem Proteksi Tenaga Listrik",
            "Pelatihan Spesialis: AVR, Vibration Analysis, Safety Valve & Balancing Rotating Machinery",
        ],
        "non_tech_curriculums": [
            "Pelatihan K3 Pembangkitan (Keselamatan & Kesehatan Kerja)",
            "Pelatihan Keuangan Pembangkit (Power Plant Finance)",
            "Pelatihan Administrasi & Umum",
            "Pelatihan Supply Chain Management (SCM)",
        ],
        "partners_kicker": "MITRA & CUSTOMER RESMI",
        "partners_title": "Entitas Industri Pengguna Layanan TDC",
        "partners_badge": "07 ENTITAS TERVERIFIKASI",
        "partners": [
            {"name": "PT Petrokimia Gresik", "logo_url": "/assets/images/partners/petrokimia.png?v=2"},
            {"name": "PT PLN (Persero)", "logo_url": "/assets/images/partners/pln_holding.png?v=2"},
            {"name": "PT KPJB (Komipo Pembangkitan Jawa Bali)", "logo_url": "/assets/images/partners/kpjb.png?v=2"},
            {"name": "Daesang Ingredients Indonesia", "logo_url": "/assets/images/partners/daesang_final.png?v=2"},
            {"name": "PT PLN Nusantara Power", "logo_url": "/assets/images/partners/pln_nusantara_power.png?v=2"},
            {"name": "SMK PGRI 3 Malang (Skariga - Success by Discipline)", "logo_url": "/assets/images/partners/smk_pgri_3_user.png?v=2"},
            {"name": "PT Geo Dipa Energi (Persero)", "logo_url": "/assets/images/partners/geodipa_final.png?v=2"},
        ],
    },
    "contact": {
        "meta_code": "SEKRETARIAT & PUSAT BANTUAN RESMI",
        "status_open_label": "SEKRETARIAT BUKA (WIB)",
        "status_closed_label": "DI LUAR JAM LAYANAN (07:30–16:30 WIB)",
        "hero_title": "Hubungi Sekretariat",
        "hero_title_accent": "Divisi TDC",
        "hero_lead": "Koordinasi penjadwalan pelatihan, simulator/workshop, serta informasi kemitraan PT PLN NPS.",
        "cta_wa_label": "WhatsApp Sekretariat",
        "cta_brochure_label": "Brosur HD",
        "cta_catalog_label": "Katalog Ruangan",
        "brochure_title": "Brosur Resmi Katalog Pelatihan TDC PLN NPS",
        "brochure_url": "/assets/images/tdc_contact_brochure.jpg?v=2",
        "directory_kicker": "SALURAN RESMI",
        "directory_title": "Sekretariat & Lokasi Kantor",
        "pic_section_label": "NARAHUBUNG & PIC RESERVASI",
        "email_section_label": "ALAMAT EMAIL RESMI",
        "headoffice_section_label": "KANTOR PUSAT & GEDUNG TDC",
        "jakarta_section_label": "KANTOR JAKARTA & JAM LAYANAN",
        "helpdesk_kicker": "HELPDESK SEKRETARIAT",
        "helpdesk_title": "Kirim Pesan / Konsultasi Pemakaian Fasilitas",
        "helpdesk_badge": "FORMULIR KONTAK",
        "helpdesk_note": "* WAJIB DIISI • RESPONS VIA WHATSAPP ATAU EMAIL",
        "helpdesk_submit_label": "Kirim Pesan ke Helpdesk",
        "helpdesk_categories": [
            "Pertanyaan Reservasi Ruangan",
            "Permohonan Fasilitas Simulator & Workshop",
            "Konfirmasi / Reschedule Jadwal",
            "Kerjasama Program Pelatihan Diklat",
            "Lainnya",
        ],
        "map_kicker": "KOORDINAT LOKASI · -7.37826, 112.73752",
        "map_title": "Gedung Training Development Center — Kawasan Bandara Juanda, Sidoarjo",
        "map_cta_label": "Buka Google Maps",
        "map_url": "https://maps.app.goo.gl/qA8GqQG5VCTrZvja8",
    },
    "services": {
        "meta_code": "KATALOG FASILITAS & STANDAR OPERASIONAL",
        "meta_count_template": "MENAMPILKAN {filtered_count} DARI {room_count} RUANGAN TERDAFTAR",
        "hero_title": "Layanan & Katalog",
        "hero_title_accent": "{room_count} Ruangan TDC",
        "hero_lead": "Jelajahi spesifikasi tiap ruangan, cek agenda hari ini pada foto kartu, lalu pesan sesuai prosedur K3 & 5S.",
        "cta_primary_label": "Ajukan Reservasi",
        "cta_secondary_label": "Matriks Slot Hari Ini",
        "search_placeholder": "Cari nama ruangan, lantai, atau kapasitas (mis. Auditorium, PLTU, Workshop, 40)...",
        "empty_title": "Tidak Ada Ruangan Sesuai Filter",
        "empty_subtitle": "Atur ulang filter lantai, kategori fasilitas, atau kata kunci pencarian Anda.",
        "empty_reset_label": "Reset Filter Katalog",
        "sop_summary_title": "SOP · 4 Tahap Standar Peminjaman Ruangan TDC",
        "sop_summary_meta": "KLIK UNTUK BUKA",
        "sop_cta_label": "Ajukan Sekarang",
        "sop_steps": [
            {
                "title": "Pengajuan Online",
                "icon": "mdi-calendar-plus",
                "summary": "Isi formulir reservasi minimal H-1 sebelum kegiatan beserta nama acara & kontak PIC.",
                "detail": "Gunakan Quick Slot Finder atau Matriks Slot untuk mengisi jam otomatis.",
            },
            {
                "title": "Verifikasi Jadwal",
                "icon": "mdi-clock-check-outline",
                "summary": "Validasi interval per 30 menit memblokir jadwal bentrok dan memeriksa kesiapan sarana.",
                "detail": "Sistem mengecek konflik lintas tanggal & jam operasional 08:00–16:00 WIB.",
            },
            {
                "title": "Konfirmasi & Email",
                "icon": "mdi-email-check-outline",
                "summary": "Operator / Admin TDC menerbitkan persetujuan dan notifikasi email resmi otomatis.",
                "detail": "Pantau perkembangan real-time lewat Kode Booking REV-... di Lacak Status.",
            },
            {
                "title": "Pelaksanaan & 5S",
                "icon": "mdi-shield-check-outline",
                "summary": "Lapor ke Sekretariat TDC sebelum mulai dan pastikan ruangan rapi pasca kegiatan.",
                "detail": "Matikan AC/proyektor & kembalikan layout meja sesuai standar K3 & 5S.",
            },
        ],
        "k3_summary_title": "REGULASI · Tata Tertib K3 & 5S Penggunaan Fasilitas",
        "k3_summary_meta": "6 ATURAN WAJIB",
        "k3_rules": [
            {
                "idx": "01",
                "title": "Budaya K3 & No Smoking",
                "desc": "Dilarang keras merokok di seluruh area gedung, lorong, dan fasilitas workshop praktikum TDC.",
            },
            {
                "idx": "02",
                "title": "Efisiensi Energi Listrik",
                "desc": "Wajib mematikan unit AC, proyektor, mik wireless, dan lampu penerangan saat meninggalkan ruangan.",
            },
            {
                "idx": "03",
                "title": "Tanggung Jawab Sarana",
                "desc": "Pemohon bertanggung jawab penuh atas keutuhan proyektor, mik wireless, simulator, dan mebelair selama acara.",
            },
            {
                "idx": "04",
                "title": "Pemberitahuan Pembatalan",
                "desc": "Pembatalan atau pergeseran jadwal wajib dikonfirmasi ke Sekretariat TDC minimal 12 jam sebelum mulai.",
            },
            {
                "idx": "05",
                "title": "Kerapian Layout (5S)",
                "desc": "Kembalikan susunan meja, kursi, dan papan tulis ke konfigurasi standar setelah kegiatan berakhir.",
            },
            {
                "idx": "06",
                "title": "Konsumsi & Sampah",
                "desc": "Sampah sisa konsumsi atau kotak snack wajib dibuang pada tempat sampah terpilah (Organik/Anorganik).",
            },
        ],
    },
    "agenda": {
        "meta_code": "AGENDA HARIAN & KALENDER KEGIATAN",
        "hero_title": "Agenda Harian &",
        "hero_title_accent": "Kalender TDC",
        "hero_lead_fallback": "Pantau linimasa pelatihan dan jadwal seluruh ruangan TDC secara real-time.",
        "cta_primary_label": "Ajukan Reservasi",
        "cta_secondary_label": "Matriks Slot 08–16",
        "search_placeholder": "Cari agenda, PIC...",
        "list_kicker": "DAFTAR TERSTRUKTUR",
        "timeline_kicker": "TIMELINE KEGIATAN",
        "timeline_hint": "KLIK BARIS UNTUK RINCIAN",
        "legend_title": "WARNA RUANGAN:",
        "legend_note": "Hanya status Disetujui",
        "empty_title": "Tidak Ada Kegiatan Sesuai Filter",
        "empty_subtitle": "Coba ubah cakupan ke \"Bulan\", ganti filter status atau kata kunci, atau ajukan pemakaian ruangan baru.",
    },
    "matrix": {
        "meta_code": "KETERSEDIAAN JAM OPERASIONAL",
        "meta_count_template": "{free} / {total} SLOT TERSEDIA",
        "hero_title": "Matriks Slot",
        "hero_title_accent": "08:00–16:00 WIB",
        "hero_lead": "Klik satu slot kosong atau seret (drag) rentang jam untuk langsung mengisi formulir peminjaman.",
        "cta_primary_label": "Reservasi Manual",
        "cta_secondary_label": "Agenda Hari Ini",
        "table_room_header": "KODE & FASILITAS RUANGAN",
        "legend_free": "Kosong",
        "legend_busy": "Terisi",
        "legend_pending": "Menunggu",
        "legend_drag": "Dipilih",
        "drag_hint": "LEPAS KLIK UNTUK MEMBUKA FORM RESERVASI",
    },
    "chrome": {
        "nav_home": "Beranda",
        "nav_facility": "Facility Booking",
        "nav_services": "Layanan",
        "nav_services_drawer": "Layanan & Ruangan",
        "nav_agenda": "Agenda & Kalender",
        "nav_matrix": "Slot Ruangan",
        "nav_contact": "Kontak Kami",
        "nav_track": "Lacak Status Booking",
        "nav_book": "Reservasi Ruangan",
        "footer_org_label": "PT PLN NPS",
        "footer_org_url": "https://www.pln-npservices.com",
        "footer_tagline": "Divisi Training Development Center.",
        "footer_terms_label": "Syarat & Ketentuan",
        "footer_privacy_label": "Kebijakan Privasi",
    },
}


def sanitize_portal_cms_html(raw_html: Optional[str]) -> str:
    """Sanitasi HTML CMS server-side memakai `nh3` allowlist ketat (blokir XSS & data: URI)."""
    txt = str(raw_html or "")
    if not txt.strip():
        return ""
    cleaned = nh3.clean(
        txt,
        tags=_NH3_ALLOWED_TAGS,
        attributes=_NH3_ALLOWED_ATTRS,
        url_schemes=_NH3_ALLOWED_URL_SCHEMES,
        link_rel="noopener noreferrer",
        strip_comments=True,
    )
    cleaned = re.sub(r"<img(?![^>]*\bsrc=)[^>]*>", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"<p>\s*(?:&nbsp;|\s|<br\s*/?>)*\s*</p>", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def sanitize_media_url(raw_url: Optional[str], *, allow_empty: bool = True) -> str:
    """Validasi URL media lokal/eksternal yang aman dan tolak skema berbahaya (`javascript:`, `data:`, dll.)."""
    val = str(raw_url or "").strip()
    if not val:
        return "" if allow_empty else "/"
    low = val.lower()
    if low.startswith(("javascript:", "data:", "vbscript:", "file:")):
        raise HTTPException(status_code=400, detail="Skema URL media tidak diizinkan.")
    if val.startswith("//"):
        raise HTTPException(status_code=400, detail="URL media protocol-relative (//) tidak diizinkan.")
    if val.startswith("/"):
        return val[:500]
    if val.startswith(("images/", "assets/")):
        return ("/" + val)[:500]
    parsed = urlparse(val)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return val[:500]
    raise HTTPException(
        status_code=400,
        detail=f"URL media tidak valid: {val[:80]}. Gunakan path relatif (/images/...) atau http(s)://.",
    )


def _clean_text(val: Any, fallback: str, *, max_len: int = 240, allow_empty: bool = False) -> str:
    if val is None:
        return fallback
    txt = re.sub(r"[\r\n\t]+", " ", str(val)).strip()
    if not txt:
        return "" if allow_empty else fallback
    return txt[:max_len]


def _resolve_media_type(explicit_type: Any, media_url: str) -> str:
    t = str(explicit_type or "").strip().lower()
    if is_video_url(media_url):
        return "video"
    if t in ("video", "image"):
        return t
    return "image"


def _normalize_facility_cards(raw_cards: Any, defaults: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not isinstance(raw_cards, list):
        return copy.deepcopy(defaults)
    cleaned: List[Dict[str, Any]] = []
    valid_views = {"services", "agenda", "matrix", "about", "contact", "home", "booking", "facility-booking"}
    for idx, item in enumerate(raw_cards[:12]):
        if not isinstance(item, dict):
            continue
        fb = defaults[idx] if idx < len(defaults) else defaults[-1]
        m_url = sanitize_media_url(item.get("media_url") or fb["media_url"])
        p_url = sanitize_media_url(item.get("poster_url") or "")
        m_type = _resolve_media_type(item.get("media_type"), m_url)
        target_view = str(item.get("target_view") or fb["target_view"]).strip().lower()
        if target_view not in valid_views:
            target_view = "services"
        cleaned.append(
            {
                "id": _clean_text(item.get("id"), f"ch{idx + 1}", max_len=32) or f"ch{idx + 1}",
                "tag": _clean_text(item.get("tag"), f"0{idx + 1} · KLASTER", max_len=40),
                "title": _clean_text(item.get("title"), fb["title"], max_len=120),
                "desc": _clean_text(item.get("desc"), fb["desc"], max_len=400),
                "media_type": m_type,
                "media_url": m_url or fb["media_url"],
                "poster_url": p_url,
                "portrait": bool(item.get("portrait", False)),
                "cta_label": _clean_text(item.get("cta_label"), fb["cta_label"], max_len=60),
                "target_view": target_view,
                "target_type_filter": _clean_text(item.get("target_type_filter"), "", max_len=60, allow_empty=True),
            }
        )
    return cleaned if cleaned else copy.deepcopy(defaults)


def _normalize_steps(raw_steps: Any, defaults: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not isinstance(raw_steps, list):
        return copy.deepcopy(defaults)
    cleaned: List[Dict[str, Any]] = []
    for idx, item in enumerate(raw_steps[:8]):
        if not isinstance(item, dict):
            continue
        fb = defaults[idx] if idx < len(defaults) else {"step": f"0{idx + 1}", "title": "Langkah", "sub": ""}
        cleaned.append(
            {
                "step": _clean_text(item.get("step"), f"0{idx + 1}", max_len=10),
                "title": _clean_text(item.get("title"), fb["title"], max_len=60),
                "sub": _clean_text(item.get("sub"), fb["sub"], max_len=120, allow_empty=True),
            }
        )
    return cleaned if cleaned else copy.deepcopy(defaults)


def _normalize_indicators(raw_ind: Any, defaults: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not isinstance(raw_ind, list):
        return copy.deepcopy(defaults)
    cleaned: List[Dict[str, Any]] = []
    for idx, item in enumerate(raw_ind[:8]):
        if not isinstance(item, dict):
            continue
        fb = defaults[idx] if idx < len(defaults) else defaults[-1]
        cleaned.append(
            {
                "label": _clean_text(item.get("label"), fb["label"], max_len=40),
                "value": _clean_text(item.get("value"), fb["value"], max_len=40),
                "sub": _clean_text(item.get("sub"), fb["sub"], max_len=160),
            }
        )
    return cleaned if cleaned else copy.deepcopy(defaults)


def _normalize_clusters(raw_clusters: Any, defaults: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not isinstance(raw_clusters, list):
        return copy.deepcopy(defaults)
    cleaned: List[Dict[str, Any]] = []
    valid_cats = {"simulator", "workshop", "digital"}
    valid_views = {"services", "agenda", "matrix", "about", "contact", "home", "booking", "facility-booking"}
    for idx, item in enumerate(raw_clusters[:12]):
        if not isinstance(item, dict):
            continue
        fb = defaults[idx] if idx < len(defaults) else defaults[-1]
        m_url = sanitize_media_url(item.get("media_url") or fb["media_url"])
        p_url = sanitize_media_url(item.get("poster_url") or "")
        cat = str(item.get("category") or fb["category"]).strip().lower()
        if cat not in valid_cats:
            cat = "digital"
        target_view = str(item.get("target_view") or fb["target_view"]).strip().lower()
        if target_view not in valid_views:
            target_view = "services"
        raw_specs = item.get("specs")
        specs: List[str] = []
        if isinstance(raw_specs, list):
            specs = [_clean_text(s, "", max_len=48, allow_empty=True) for s in raw_specs[:8]]
            specs = [s for s in specs if s]
        elif isinstance(raw_specs, str):
            specs = [s.strip()[:48] for s in raw_specs.split(",") if s.strip()][:8]
        else:
            specs = list(fb.get("specs") or [])
        cleaned.append(
            {
                "id": _clean_text(item.get("id"), f"cluster-{idx + 1}", max_len=32),
                "category": cat,
                "tag": _clean_text(item.get("tag"), fb["tag"], max_len=60),
                "title": _clean_text(item.get("title"), fb["title"], max_len=120),
                "desc": _clean_text(item.get("desc"), fb["desc"], max_len=450),
                "media_type": _resolve_media_type(item.get("media_type"), m_url),
                "media_url": m_url or fb["media_url"],
                "poster_url": p_url,
                "portrait": bool(item.get("portrait", False)),
                "specs": specs,
                "cta_label": _clean_text(item.get("cta_label"), fb["cta_label"], max_len=60),
                "target_view": target_view,
                "target_type_filter": _clean_text(item.get("target_type_filter"), "", max_len=60, allow_empty=True),
            }
        )
    return cleaned if cleaned else copy.deepcopy(defaults)


def _normalize_string_list(raw_list: Any, defaults: List[str]) -> List[str]:
    if not isinstance(raw_list, list):
        return list(defaults)
    items = [_clean_text(x, "", max_len=240, allow_empty=True) for x in raw_list[:40]]
    return [x for x in items if x]


def _normalize_partners(raw_partners: Any, defaults: List[Dict[str, str]]) -> List[Dict[str, str]]:
    if not isinstance(raw_partners, list):
        return copy.deepcopy(defaults)
    cleaned: List[Dict[str, str]] = []
    for idx, item in enumerate(raw_partners[:24]):
        if not isinstance(item, dict):
            continue
        name = _clean_text(item.get("name"), "", max_len=120, allow_empty=True)
        logo = sanitize_media_url(item.get("logo_url") or "")
        if not name and not logo:
            continue
        cleaned.append(
            {
                "name": name or f"Mitra {idx + 1}",
                "logo_url": logo or "/assets/images/pln_logo.png",
            }
        )
    return cleaned if cleaned else copy.deepcopy(defaults)


def _normalize_sop_steps(raw_steps: Any, defaults: List[Dict[str, str]]) -> List[Dict[str, str]]:
    if not isinstance(raw_steps, list):
        return copy.deepcopy(defaults)
    cleaned: List[Dict[str, str]] = []
    for idx, item in enumerate(raw_steps[:12]):
        if not isinstance(item, dict):
            continue
        fb = defaults[idx] if idx < len(defaults) else {
            "title": f"Tahap {idx + 1}",
            "icon": "mdi-check-circle-outline",
            "summary": "",
            "detail": "",
        }
        icon = _clean_text(item.get("icon"), fb["icon"], max_len=50)
        if not re.match(r"^mdi-[a-z0-9-]+$", icon):
            icon = fb["icon"]
        cleaned.append(
            {
                "title": _clean_text(item.get("title"), fb["title"], max_len=80),
                "icon": icon,
                "summary": _clean_text(item.get("summary"), fb["summary"], max_len=240, allow_empty=True),
                "detail": _clean_text(item.get("detail"), fb["detail"], max_len=260, allow_empty=True),
            }
        )
    return cleaned if cleaned else copy.deepcopy(defaults)


def _normalize_k3_rules(raw_rules: Any, defaults: List[Dict[str, str]]) -> List[Dict[str, str]]:
    if not isinstance(raw_rules, list):
        return copy.deepcopy(defaults)
    cleaned: List[Dict[str, str]] = []
    for idx, item in enumerate(raw_rules[:20]):
        if not isinstance(item, dict):
            continue
        fb = defaults[idx] if idx < len(defaults) else {
            "idx": str(idx + 1).zfill(2),
            "title": f"Aturan {idx + 1}",
            "desc": "",
        }
        cleaned.append(
            {
                "idx": _clean_text(item.get("idx"), str(idx + 1).zfill(2), max_len=10),
                "title": _clean_text(item.get("title"), fb["title"], max_len=100),
                "desc": _clean_text(item.get("desc"), fb["desc"], max_len=320, allow_empty=True),
            }
        )
    return cleaned if cleaned else copy.deepcopy(defaults)


def normalize_and_validate_portal_cms(raw_payload: Any) -> Dict[str, Any]:
    """Gabungkan payload CMS ke skema default, sanitasi teks/HTML (`nh3`), dan validasi seluruh URL media."""
    data = raw_payload if isinstance(raw_payload, dict) else {}
    def_branding = DEFAULT_PORTAL_CMS["branding"]
    def_home = DEFAULT_PORTAL_CMS["home"]
    def_about = DEFAULT_PORTAL_CMS["about"]
    def_contact = DEFAULT_PORTAL_CMS["contact"]
    def_services = DEFAULT_PORTAL_CMS["services"]
    def_agenda = DEFAULT_PORTAL_CMS["agenda"]
    def_matrix = DEFAULT_PORTAL_CMS["matrix"]
    def_chrome = DEFAULT_PORTAL_CMS["chrome"]

    in_branding = data.get("branding") if isinstance(data.get("branding"), dict) else {}
    in_home = data.get("home") if isinstance(data.get("home"), dict) else {}
    in_about = data.get("about") if isinstance(data.get("about"), dict) else {}
    in_contact = data.get("contact") if isinstance(data.get("contact"), dict) else {}
    in_services = data.get("services") if isinstance(data.get("services"), dict) else {}
    in_agenda = data.get("agenda") if isinstance(data.get("agenda"), dict) else {}
    in_matrix = data.get("matrix") if isinstance(data.get("matrix"), dict) else {}
    in_chrome = data.get("chrome") if isinstance(data.get("chrome"), dict) else {}

    primary_logo_url = sanitize_media_url(in_branding.get("primary_logo_url") or def_branding["primary_logo_url"])
    secondary_logo_url = sanitize_media_url(in_branding.get("secondary_logo_url") or def_branding["secondary_logo_url"])
    if is_video_url(primary_logo_url) or is_video_url(secondary_logo_url):
        raise HTTPException(status_code=400, detail="Logo header wajib berupa gambar (PNG, JPG, WEBP, atau GIF).")

    raw_show_sec = in_branding.get("show_secondary_logo", def_branding["show_secondary_logo"])
    if isinstance(raw_show_sec, str):
        show_secondary_logo = raw_show_sec.strip().lower() not in ("0", "false", "no", "off")
    else:
        show_secondary_logo = bool(raw_show_sec)

    normalized_branding = {
        "primary_logo_url": primary_logo_url or def_branding["primary_logo_url"],
        "secondary_logo_url": secondary_logo_url or def_branding["secondary_logo_url"],
        "show_secondary_logo": show_secondary_logo,
        "portal_name": _clean_text(in_branding.get("portal_name"), def_branding["portal_name"], max_len=80),
        "console_name": _clean_text(in_branding.get("console_name"), def_branding["console_name"], max_len=80),
        "monitoring_name": _clean_text(in_branding.get("monitoring_name"), def_branding["monitoring_name"], max_len=80),
        "org_subtitle": _clean_text(in_branding.get("org_subtitle"), def_branding["org_subtitle"], max_len=100),
    }

    hero_media_url = sanitize_media_url(in_about.get("hero_media_url") or def_about["hero_media_url"])
    hero_poster_url = sanitize_media_url(in_about.get("hero_media_poster_url") or "")
    brochure_url = sanitize_media_url(in_about.get("brochure_url") or def_about["brochure_url"])
    catalog_doc_pdf_url = sanitize_media_url(in_about.get("catalog_doc_pdf_url") or def_about["catalog_doc_pdf_url"])
    catalog_doc_docx_url = sanitize_media_url(in_about.get("catalog_doc_docx_url") or def_about["catalog_doc_docx_url"])

    normalized_home = {
        "hero_title": _clean_text(in_home.get("hero_title"), def_home["hero_title"], max_len=180),
        "hero_lead": _clean_text(in_home.get("hero_lead"), def_home["hero_lead"], max_len=400),
        "hero_cta_primary": _clean_text(in_home.get("hero_cta_primary"), def_home["hero_cta_primary"], max_len=60),
        "hero_cta_secondary": _clean_text(in_home.get("hero_cta_secondary"), def_home["hero_cta_secondary"], max_len=60),
        "finder_date_label": _clean_text(in_home.get("finder_date_label"), def_home["finder_date_label"], max_len=60),
        "finder_start_label": _clean_text(in_home.get("finder_start_label"), def_home["finder_start_label"], max_len=60),
        "finder_end_label": _clean_text(in_home.get("finder_end_label"), def_home["finder_end_label"], max_len=60),
        "finder_button_label": _clean_text(in_home.get("finder_button_label"), def_home["finder_button_label"], max_len=60),
        "facility_section_title": _clean_text(in_home.get("facility_section_title"), def_home["facility_section_title"], max_len=160),
        "facility_section_lead": _clean_text(in_home.get("facility_section_lead"), def_home["facility_section_lead"], max_len=400),
        "facility_catalog_cta": _clean_text(in_home.get("facility_catalog_cta"), def_home["facility_catalog_cta"], max_len=80),
        "facility_cards": _normalize_facility_cards(in_home.get("facility_cards"), def_home["facility_cards"]),
        "floor_explorer_tag": _clean_text(in_home.get("floor_explorer_tag"), def_home["floor_explorer_tag"], max_len=80),
        "floor_explorer_title": _clean_text(in_home.get("floor_explorer_title"), def_home["floor_explorer_title"], max_len=140),
        "floor_explorer_all_label": _clean_text(in_home.get("floor_explorer_all_label"), def_home["floor_explorer_all_label"], max_len=60),
        "ops_flow_tag": _clean_text(in_home.get("ops_flow_tag"), def_home["ops_flow_tag"], max_len=80),
        "ops_flow_title": _clean_text(in_home.get("ops_flow_title"), def_home["ops_flow_title"], max_len=140),
        "ops_flow_cta": _clean_text(in_home.get("ops_flow_cta"), def_home["ops_flow_cta"], max_len=60),
        "steps": _normalize_steps(in_home.get("steps"), def_home["steps"]),
    }

    raw_mode = str(in_about.get("hero_media_mode") or def_about.get("hero_media_mode") or "media").strip().lower()
    hero_media_mode = "slideshow" if raw_mode == "slideshow" else "media"
    normalized_about = {
        "meta_code": _clean_text(in_about.get("meta_code"), def_about["meta_code"], max_len=80),
        "meta_org": _clean_text(in_about.get("meta_org"), def_about["meta_org"], max_len=120),
        "hero_title": _clean_text(in_about.get("hero_title"), def_about["hero_title"], max_len=140),
        "hero_title_accent": _clean_text(in_about.get("hero_title_accent"), def_about["hero_title_accent"], max_len=60, allow_empty=True),
        "hero_lead": _clean_text(in_about.get("hero_lead"), def_about["hero_lead"], max_len=500),
        "hero_body_html": sanitize_portal_cms_html(in_about.get("hero_body_html")),
        "cta_brochure_label": _clean_text(in_about.get("cta_brochure_label"), def_about["cta_brochure_label"], max_len=60),
        "cta_training_catalog_label": _clean_text(in_about.get("cta_training_catalog_label"), def_about["cta_training_catalog_label"], max_len=60),
        "cta_catalog_label": _clean_text(in_about.get("cta_catalog_label"), def_about["cta_catalog_label"], max_len=60),
        "cta_contact_label": _clean_text(in_about.get("cta_contact_label"), def_about["cta_contact_label"], max_len=60),
        "hero_media_mode": hero_media_mode,
        "hero_media_type": _resolve_media_type(in_about.get("hero_media_type"), hero_media_url),
        "hero_media_url": hero_media_url or def_about["hero_media_url"],
        "hero_media_poster_url": hero_poster_url,
        "hero_media_alt": _clean_text(in_about.get("hero_media_alt"), def_about["hero_media_alt"], max_len=180),
        "hero_media_caption_left": _clean_text(in_about.get("hero_media_caption_left"), def_about["hero_media_caption_left"], max_len=120),
        "hero_media_caption_right": _clean_text(in_about.get("hero_media_caption_right"), def_about["hero_media_caption_right"], max_len=80),
        "brochure_url": brochure_url or def_about["brochure_url"],
        "brochure_title": _clean_text(in_about.get("brochure_title"), def_about["brochure_title"], max_len=140),
        "catalog_doc_title": _clean_text(in_about.get("catalog_doc_title"), def_about["catalog_doc_title"], max_len=160),
        "catalog_doc_sub": _clean_text(in_about.get("catalog_doc_sub"), def_about["catalog_doc_sub"], max_len=300),
        "catalog_doc_cta_label": _clean_text(in_about.get("catalog_doc_cta_label"), def_about["catalog_doc_cta_label"], max_len=80),
        "catalog_doc_pdf_url": catalog_doc_pdf_url or def_about["catalog_doc_pdf_url"],
        "catalog_doc_docx_url": catalog_doc_docx_url or def_about["catalog_doc_docx_url"],
        "indicators": _normalize_indicators(in_about.get("indicators"), def_about["indicators"]),
        "clusters_kicker": _clean_text(in_about.get("clusters_kicker"), def_about["clusters_kicker"], max_len=80),
        "clusters_title": _clean_text(in_about.get("clusters_title"), def_about["clusters_title"], max_len=140),
        "clusters": _normalize_clusters(in_about.get("clusters"), def_about["clusters"]),
        "curriculum_kicker": _clean_text(in_about.get("curriculum_kicker"), def_about["curriculum_kicker"], max_len=80),
        "curriculum_title": _clean_text(in_about.get("curriculum_title"), def_about["curriculum_title"], max_len=140),
        "curriculum_cluster_a_title": _clean_text(in_about.get("curriculum_cluster_a_title"), def_about["curriculum_cluster_a_title"], max_len=140),
        "curriculum_cluster_b_title": _clean_text(in_about.get("curriculum_cluster_b_title"), def_about["curriculum_cluster_b_title"], max_len=140),
        "curriculum_search_placeholder": _clean_text(in_about.get("curriculum_search_placeholder"), def_about["curriculum_search_placeholder"], max_len=160),
        "tech_curriculums": _normalize_string_list(in_about.get("tech_curriculums"), def_about["tech_curriculums"]),
        "non_tech_curriculums": _normalize_string_list(in_about.get("non_tech_curriculums"), def_about["non_tech_curriculums"]),
        "partners_kicker": _clean_text(in_about.get("partners_kicker"), def_about["partners_kicker"], max_len=80),
        "partners_title": _clean_text(in_about.get("partners_title"), def_about["partners_title"], max_len=140),
        "partners_badge": _clean_text(in_about.get("partners_badge"), def_about["partners_badge"], max_len=80, allow_empty=True),
        "partners": _normalize_partners(in_about.get("partners"), def_about["partners"]),
    }

    contact_brochure_url = sanitize_media_url(in_contact.get("brochure_url") or def_contact["brochure_url"])
    if is_video_url(contact_brochure_url):
        raise HTTPException(status_code=400, detail="Brosur HD wajib berupa file gambar (PNG, JPG, WEBP, atau GIF).")

    raw_map_url = str(in_contact.get("map_url") or "").strip()
    if raw_map_url:
        map_url = sanitize_media_url(raw_map_url)
        if not map_url.lower().startswith(("http://", "https://")):
            raise HTTPException(status_code=400, detail="URL Google Maps harus diawali http:// atau https://.")
    else:
        map_url = def_contact["map_url"]

    helpdesk_categories = _normalize_string_list(in_contact.get("helpdesk_categories"), def_contact["helpdesk_categories"])
    if not helpdesk_categories:
        helpdesk_categories = list(def_contact["helpdesk_categories"])

    normalized_contact = {
        "meta_code": _clean_text(in_contact.get("meta_code"), def_contact["meta_code"], max_len=100),
        "status_open_label": _clean_text(in_contact.get("status_open_label"), def_contact["status_open_label"], max_len=80),
        "status_closed_label": _clean_text(in_contact.get("status_closed_label"), def_contact["status_closed_label"], max_len=100),
        "hero_title": _clean_text(in_contact.get("hero_title"), def_contact["hero_title"], max_len=120),
        "hero_title_accent": _clean_text(in_contact.get("hero_title_accent"), def_contact["hero_title_accent"], max_len=60, allow_empty=True),
        "hero_lead": _clean_text(in_contact.get("hero_lead"), def_contact["hero_lead"], max_len=400),
        "cta_wa_label": _clean_text(in_contact.get("cta_wa_label"), def_contact["cta_wa_label"], max_len=60),
        "cta_brochure_label": _clean_text(in_contact.get("cta_brochure_label"), def_contact["cta_brochure_label"], max_len=60),
        "cta_catalog_label": _clean_text(in_contact.get("cta_catalog_label"), def_contact["cta_catalog_label"], max_len=60),
        "brochure_title": _clean_text(in_contact.get("brochure_title"), def_contact["brochure_title"], max_len=140),
        "brochure_url": contact_brochure_url or def_contact["brochure_url"],
        "directory_kicker": _clean_text(in_contact.get("directory_kicker"), def_contact["directory_kicker"], max_len=80),
        "directory_title": _clean_text(in_contact.get("directory_title"), def_contact["directory_title"], max_len=120),
        "pic_section_label": _clean_text(in_contact.get("pic_section_label"), def_contact["pic_section_label"], max_len=80),
        "email_section_label": _clean_text(in_contact.get("email_section_label"), def_contact["email_section_label"], max_len=80),
        "headoffice_section_label": _clean_text(in_contact.get("headoffice_section_label"), def_contact["headoffice_section_label"], max_len=80),
        "jakarta_section_label": _clean_text(in_contact.get("jakarta_section_label"), def_contact["jakarta_section_label"], max_len=80),
        "helpdesk_kicker": _clean_text(in_contact.get("helpdesk_kicker"), def_contact["helpdesk_kicker"], max_len=80),
        "helpdesk_title": _clean_text(in_contact.get("helpdesk_title"), def_contact["helpdesk_title"], max_len=140),
        "helpdesk_badge": _clean_text(in_contact.get("helpdesk_badge"), def_contact["helpdesk_badge"], max_len=60),
        "helpdesk_note": _clean_text(in_contact.get("helpdesk_note"), def_contact["helpdesk_note"], max_len=180),
        "helpdesk_submit_label": _clean_text(in_contact.get("helpdesk_submit_label"), def_contact["helpdesk_submit_label"], max_len=80),
        "helpdesk_categories": helpdesk_categories,
        "map_kicker": _clean_text(in_contact.get("map_kicker"), def_contact["map_kicker"], max_len=100),
        "map_title": _clean_text(in_contact.get("map_title"), def_contact["map_title"], max_len=160),
        "map_cta_label": _clean_text(in_contact.get("map_cta_label"), def_contact["map_cta_label"], max_len=60),
        "map_url": map_url,
    }

    raw_footer_url = str(in_chrome.get("footer_org_url") or "").strip()
    if raw_footer_url:
        footer_org_url = sanitize_media_url(raw_footer_url)
        if not footer_org_url.lower().startswith(("http://", "https://")):
            raise HTTPException(status_code=400, detail="URL organisasi footer harus diawali http:// atau https://.")
    else:
        footer_org_url = def_chrome["footer_org_url"]

    normalized_services = {
        "meta_code": _clean_text(in_services.get("meta_code"), def_services["meta_code"], max_len=100),
        "meta_count_template": _clean_text(in_services.get("meta_count_template"), def_services["meta_count_template"], max_len=120),
        "hero_title": _clean_text(in_services.get("hero_title"), def_services["hero_title"], max_len=120),
        "hero_title_accent": _clean_text(in_services.get("hero_title_accent"), def_services["hero_title_accent"], max_len=80, allow_empty=True),
        "hero_lead": _clean_text(in_services.get("hero_lead"), def_services["hero_lead"], max_len=400),
        "cta_primary_label": _clean_text(in_services.get("cta_primary_label"), def_services["cta_primary_label"], max_len=60),
        "cta_secondary_label": _clean_text(in_services.get("cta_secondary_label"), def_services["cta_secondary_label"], max_len=60),
        "search_placeholder": _clean_text(in_services.get("search_placeholder"), def_services["search_placeholder"], max_len=160),
        "empty_title": _clean_text(in_services.get("empty_title"), def_services["empty_title"], max_len=100),
        "empty_subtitle": _clean_text(in_services.get("empty_subtitle"), def_services["empty_subtitle"], max_len=240),
        "empty_reset_label": _clean_text(in_services.get("empty_reset_label"), def_services["empty_reset_label"], max_len=60),
        "sop_summary_title": _clean_text(in_services.get("sop_summary_title"), def_services["sop_summary_title"], max_len=140),
        "sop_summary_meta": _clean_text(in_services.get("sop_summary_meta"), def_services["sop_summary_meta"], max_len=60),
        "sop_cta_label": _clean_text(in_services.get("sop_cta_label"), def_services["sop_cta_label"], max_len=60),
        "sop_steps": _normalize_sop_steps(in_services.get("sop_steps"), def_services["sop_steps"]),
        "k3_summary_title": _clean_text(in_services.get("k3_summary_title"), def_services["k3_summary_title"], max_len=140),
        "k3_summary_meta": _clean_text(in_services.get("k3_summary_meta"), def_services["k3_summary_meta"], max_len=60),
        "k3_rules": _normalize_k3_rules(in_services.get("k3_rules"), def_services["k3_rules"]),
    }

    normalized_agenda = {
        "meta_code": _clean_text(in_agenda.get("meta_code"), def_agenda["meta_code"], max_len=100),
        "hero_title": _clean_text(in_agenda.get("hero_title"), def_agenda["hero_title"], max_len=120),
        "hero_title_accent": _clean_text(in_agenda.get("hero_title_accent"), def_agenda["hero_title_accent"], max_len=80, allow_empty=True),
        "hero_lead_fallback": _clean_text(in_agenda.get("hero_lead_fallback"), def_agenda["hero_lead_fallback"], max_len=400),
        "cta_primary_label": _clean_text(in_agenda.get("cta_primary_label"), def_agenda["cta_primary_label"], max_len=60),
        "cta_secondary_label": _clean_text(in_agenda.get("cta_secondary_label"), def_agenda["cta_secondary_label"], max_len=60),
        "search_placeholder": _clean_text(in_agenda.get("search_placeholder"), def_agenda["search_placeholder"], max_len=120),
        "list_kicker": _clean_text(in_agenda.get("list_kicker"), def_agenda["list_kicker"], max_len=80),
        "timeline_kicker": _clean_text(in_agenda.get("timeline_kicker"), def_agenda["timeline_kicker"], max_len=80),
        "timeline_hint": _clean_text(in_agenda.get("timeline_hint"), def_agenda["timeline_hint"], max_len=80),
        "legend_title": _clean_text(in_agenda.get("legend_title"), def_agenda["legend_title"], max_len=60),
        "legend_note": _clean_text(in_agenda.get("legend_note"), def_agenda["legend_note"], max_len=80),
        "empty_title": _clean_text(in_agenda.get("empty_title"), def_agenda["empty_title"], max_len=100),
        "empty_subtitle": _clean_text(in_agenda.get("empty_subtitle"), def_agenda["empty_subtitle"], max_len=240),
    }

    normalized_matrix = {
        "meta_code": _clean_text(in_matrix.get("meta_code"), def_matrix["meta_code"], max_len=100),
        "meta_count_template": _clean_text(in_matrix.get("meta_count_template"), def_matrix["meta_count_template"], max_len=100),
        "hero_title": _clean_text(in_matrix.get("hero_title"), def_matrix["hero_title"], max_len=120),
        "hero_title_accent": _clean_text(in_matrix.get("hero_title_accent"), def_matrix["hero_title_accent"], max_len=80, allow_empty=True),
        "hero_lead": _clean_text(in_matrix.get("hero_lead"), def_matrix["hero_lead"], max_len=400),
        "cta_primary_label": _clean_text(in_matrix.get("cta_primary_label"), def_matrix["cta_primary_label"], max_len=60),
        "cta_secondary_label": _clean_text(in_matrix.get("cta_secondary_label"), def_matrix["cta_secondary_label"], max_len=60),
        "table_room_header": _clean_text(in_matrix.get("table_room_header"), def_matrix["table_room_header"], max_len=80),
        "legend_free": _clean_text(in_matrix.get("legend_free"), def_matrix["legend_free"], max_len=40),
        "legend_busy": _clean_text(in_matrix.get("legend_busy"), def_matrix["legend_busy"], max_len=40),
        "legend_pending": _clean_text(in_matrix.get("legend_pending"), def_matrix["legend_pending"], max_len=40),
        "legend_drag": _clean_text(in_matrix.get("legend_drag"), def_matrix["legend_drag"], max_len=40),
        "drag_hint": _clean_text(in_matrix.get("drag_hint"), def_matrix["drag_hint"], max_len=100),
    }

    normalized_chrome = {
        "nav_home": _clean_text(in_chrome.get("nav_home"), def_chrome["nav_home"], max_len=40),
        "nav_facility": _clean_text(in_chrome.get("nav_facility"), def_chrome["nav_facility"], max_len=40),
        "nav_services": _clean_text(in_chrome.get("nav_services"), def_chrome["nav_services"], max_len=40),
        "nav_services_drawer": _clean_text(in_chrome.get("nav_services_drawer"), def_chrome["nav_services_drawer"], max_len=50),
        "nav_agenda": _clean_text(in_chrome.get("nav_agenda"), def_chrome["nav_agenda"], max_len=40),
        "nav_matrix": _clean_text(in_chrome.get("nav_matrix"), def_chrome["nav_matrix"], max_len=40),
        "nav_contact": _clean_text(in_chrome.get("nav_contact"), def_chrome["nav_contact"], max_len=40),
        "nav_track": _clean_text(in_chrome.get("nav_track"), def_chrome["nav_track"], max_len=50),
        "nav_book": _clean_text(in_chrome.get("nav_book"), def_chrome["nav_book"], max_len=50),
        "footer_org_label": _clean_text(in_chrome.get("footer_org_label"), def_chrome["footer_org_label"], max_len=80),
        "footer_org_url": footer_org_url,
        "footer_tagline": _clean_text(in_chrome.get("footer_tagline"), def_chrome["footer_tagline"], max_len=140),
        "footer_terms_label": _clean_text(in_chrome.get("footer_terms_label"), def_chrome["footer_terms_label"], max_len=60),
        "footer_privacy_label": _clean_text(in_chrome.get("footer_privacy_label"), def_chrome["footer_privacy_label"], max_len=60),
    }

    return {
        "branding": normalized_branding,
        "home": normalized_home,
        "about": normalized_about,
        "contact": normalized_contact,
        "services": normalized_services,
        "agenda": normalized_agenda,
        "matrix": normalized_matrix,
        "chrome": normalized_chrome,
    }


def _collect_portal_media_refs(cms_data: Dict[str, Any]) -> Set[str]:
    """Kumpulkan seluruh nama file `/images/portal/<filename>` yang dirujuk oleh CMS Beranda, Tentang Kami & Branding."""
    urls: List[str] = []
    branding = cms_data.get("branding") or {}
    if isinstance(branding, dict):
        urls.append(str(branding.get("primary_logo_url") or ""))
        urls.append(str(branding.get("secondary_logo_url") or ""))
    home = cms_data.get("home") or {}
    for card in home.get("facility_cards") or []:
        if isinstance(card, dict):
            urls.append(str(card.get("media_url") or ""))
            urls.append(str(card.get("poster_url") or ""))
    about = cms_data.get("about") or {}
    urls.append(str(about.get("hero_media_url") or ""))
    urls.append(str(about.get("hero_media_poster_url") or ""))
    urls.append(str(about.get("brochure_url") or ""))
    urls.append(str(about.get("catalog_doc_pdf_url") or ""))
    urls.append(str(about.get("catalog_doc_docx_url") or ""))
    for cl in about.get("clusters") or []:
        if isinstance(cl, dict):
            urls.append(str(cl.get("media_url") or ""))
            urls.append(str(cl.get("poster_url") or ""))
    for pt in about.get("partners") or []:
        if isinstance(pt, dict):
            urls.append(str(pt.get("logo_url") or ""))
    contact = cms_data.get("contact") or {}
    if isinstance(contact, dict):
        urls.append(str(contact.get("brochure_url") or ""))

    refs: Set[str] = set()
    for raw in urls:
        clean = raw.strip().split("?", 1)[0].split("#", 1)[0].lstrip("/")
        if clean.startswith("images/portal/"):
            leaf = os.path.basename(clean)
            if leaf:
                refs.add(leaf)
    return refs


def collect_portal_cms_media_refs(db: Session) -> Set[str]:
    """Ambil himpunan nama berkas `/images/portal/<filename>` yang aktif di CMS database."""
    row = db.query(Setting).filter(Setting.setting_variable == PORTAL_CMS_SETTING_KEY).first()
    if not row or not row.setting_value:
        return set()
    try:
        parsed = json.loads(row.setting_value)
        return _collect_portal_media_refs(parsed if isinstance(parsed, dict) else {})
    except Exception:
        return set()


def _collect_portal_doc_refs(cms_data: Dict[str, Any]) -> Set[str]:
    """Kumpulkan seluruh nama file `/docs/portal/<filename>` yang dirujuk oleh dokumen katalog CMS."""
    about = cms_data.get("about") or {}
    urls = [
        str(about.get("catalog_doc_pdf_url") or ""),
        str(about.get("catalog_doc_docx_url") or ""),
    ]
    refs: Set[str] = set()
    for raw in urls:
        clean = raw.strip().split("?", 1)[0].split("#", 1)[0].lstrip("/")
        if clean.startswith("docs/portal/"):
            leaf = os.path.basename(clean)
            if leaf:
                refs.add(leaf)
    return refs


def collect_portal_cms_doc_refs(db: Session) -> Set[str]:
    """Ambil himpunan nama berkas `/docs/portal/<filename>` yang aktif di CMS database."""
    row = db.query(Setting).filter(Setting.setting_variable == PORTAL_CMS_SETTING_KEY).first()
    if not row or not row.setting_value:
        return set()
    try:
        parsed = json.loads(row.setting_value)
        return _collect_portal_doc_refs(parsed if isinstance(parsed, dict) else {})
    except Exception:
        return set()


def _gc_orphan_portal_docs(db: Session, old_refs: Set[str], new_refs: Set[str]) -> None:
    """Bersihkan dokumen `/docs/portal/` yang sudah tidak lagi dirujuk oleh CMS."""
    for fn in old_refs - new_refs:
        cleanup_media_file(
            db,
            f"/docs/portal/{fn}",
            folder=PORTAL_DOC_FOLDER,
            url_path_prefix="docs/portal/",
        )


def _gc_orphan_portal_media(db: Session, old_refs: Set[str], new_refs: Set[str]) -> None:
    """Bersihkan file media `/images/portal/` yang tidak lagi dirujuk oleh CMS, Slideshow, maupun Ruangan."""
    removed = old_refs - new_refs
    for fn in removed:
        pattern = f"%{escape_like(fn)}"
        used_slide = db.query(Slideshow).filter(Slideshow.image_slide.ilike(pattern, escape="\\")).count() > 0
        used_room = db.query(Room).filter(Room.room_gambar.ilike(pattern, escape="\\")).count() > 0
        if not used_slide and not used_room:
            cleanup_media_file(db, f"/images/portal/{fn}", folder="portal")


def get_portal_cms_uncached(db: Session) -> Dict[str, Any]:
    """Muat konten CMS Beranda & Tentang Kami langsung dari DB dengan fallback ke `DEFAULT_PORTAL_CMS`."""
    row = db.query(Setting).filter(Setting.setting_variable == PORTAL_CMS_SETTING_KEY).first()
    if not row or not row.setting_value:
        return copy.deepcopy(DEFAULT_PORTAL_CMS)
    try:
        parsed = json.loads(row.setting_value)
        return normalize_and_validate_portal_cms(parsed)
    except HTTPException:
        return copy.deepcopy(DEFAULT_PORTAL_CMS)
    except Exception:
        return copy.deepcopy(DEFAULT_PORTAL_CMS)


def get_portal_cms(db: Session) -> Dict[str, Any]:
    """Ambil konten CMS Beranda & Tentang Kami (cached 60 detik)."""
    return cached_call(PORTAL_CMS_CACHE_KEY, lambda: get_portal_cms_uncached(db), ttl_seconds=60.0)


def save_portal_cms(
    db: Session,
    payload: Dict[str, Any],
    *,
    admin: Optional[Dict[str, Any]],
    request: Optional[Request],
) -> Dict[str, Any]:
    """Validasi, sanitasi `nh3`, simpan ke `reservasi.settings`, GC orphan, audit log, & broadcast WS."""
    old_refs = collect_portal_cms_media_refs(db)
    old_doc_refs = collect_portal_cms_doc_refs(db)
    normalized = normalize_and_validate_portal_cms(payload)
    new_refs = _collect_portal_media_refs(normalized)
    new_doc_refs = _collect_portal_doc_refs(normalized)
    encoded = json.dumps(normalized, ensure_ascii=False, separators=(",", ":"))

    row = db.query(Setting).filter(Setting.setting_variable == PORTAL_CMS_SETTING_KEY).first()
    if row:
        row.setting_group = "cms"
        row.setting_value = encoded
        row.setting_description = "Konten terstruktur CMS Beranda & Tentang Kami Portal TDC"
    else:
        db.add(
            Setting(
                setting_group="cms",
                setting_variable=PORTAL_CMS_SETTING_KEY,
                setting_value=encoded,
                setting_description="Konten terstruktur CMS Beranda & Tentang Kami Portal TDC",
            )
        )
    db.flush()
    _gc_orphan_portal_media(db, old_refs, new_refs)
    _gc_orphan_portal_docs(db, old_doc_refs, new_doc_refs)
    record_audit(
        "UPDATE_PORTAL_CMS",
        "PortalCMS",
        None,
        "Memperbarui konten terstruktur CMS Beranda & Tentang Kami",
        admin,
        request,
        db=db,
    )
    db.commit()
    invalidate_cache("portal_cms:")
    invalidate_cache("setting:")
    invalidate_cache("training_catalog:")
    try:
        from services.ai_tools_registry import invalidate_copilot_cache

        invalidate_copilot_cache()
    except Exception:
        pass
    broadcast_event("pages_updated", {"scope": "portal_cms"})
    return normalized


def reset_portal_cms(
    db: Session,
    *,
    admin: Optional[Dict[str, Any]],
    request: Optional[Request],
) -> Dict[str, Any]:
    """Kembalikan konten CMS Beranda & Tentang Kami ke bawaan sistem + bersihkan media orphan."""
    old_refs = collect_portal_cms_media_refs(db)
    old_doc_refs = collect_portal_cms_doc_refs(db)
    row = db.query(Setting).filter(Setting.setting_variable == PORTAL_CMS_SETTING_KEY).first()
    if row:
        db.delete(row)
        db.flush()
    _gc_orphan_portal_media(db, old_refs, set())
    _gc_orphan_portal_docs(db, old_doc_refs, set())
    record_audit(
        "RESET_PORTAL_CMS",
        "PortalCMS",
        None,
        "Mengembalikan konten CMS Beranda & Tentang Kami ke konfigurasi default",
        admin,
        request,
        db=db,
    )
    db.commit()
    invalidate_cache("portal_cms:")
    invalidate_cache("setting:")
    invalidate_cache("training_catalog:")
    try:
        from services.ai_tools_registry import invalidate_copilot_cache

        invalidate_copilot_cache()
    except Exception:
        pass
    broadcast_event("pages_updated", {"scope": "portal_cms", "reset": True})
    return copy.deepcopy(DEFAULT_PORTAL_CMS)


def _upsert_cms_flag(db: Session, var_name: str, val: str, desc: str) -> None:
    row = db.query(Setting).filter(Setting.setting_variable == var_name).first()
    if row:
        row.setting_group = "cms"
        row.setting_value = val
        row.setting_description = desc
    else:
        db.add(Setting(setting_group="cms", setting_variable=var_name, setting_value=val, setting_description=desc))


def ensure_default_slideshow_seeded(
    db: Session,
    *,
    force: bool = False,
    admin: Optional[Dict[str, Any]] = None,
    request: Optional[Request] = None,
) -> int:
    """Isi 4 slide bawaan TDC secara idempoten bila belum pernah di-seed (atau saat diminta admin)."""
    if not force:
        if db.query(Slideshow.slideshow_id).count() > 0:
            return 0
        flag_row = db.query(Setting).filter(Setting.setting_variable == SLIDESHOW_SEED_FLAG).first()
        if flag_row and (flag_row.setting_value or "").strip() == "1":
            return 0

    existing_keys = {
        (str(s.image_slide or "").strip().lstrip("/"), str(s.title_slide or "").strip())
        for s in db.query(Slideshow).all()
    }
    inserted = 0
    for item in DEFAULT_HOME_SLIDES:
        key = (item["image_slide"].strip().lstrip("/"), item["title_slide"].strip())
        if key in existing_keys:
            continue
        db.add(
            Slideshow(
                title_slide=item["title_slide"],
                deskripsi_slide=item["deskripsi_slide"],
                image_slide=item["image_slide"],
                status=int(item.get("status", 1)),
            )
        )
        inserted += 1

    _upsert_cms_flag(
        db,
        SLIDESHOW_SEED_FLAG,
        "1",
        "Penanda slide bawaan portal beranda sudah diinisialisasi",
    )
    if admin is not None and (force or inserted > 0):
        record_audit(
            "SEED_DEFAULT_SLIDESHOW",
            "Slideshow",
            None,
            f"Memuat {inserted} slide bawaan portal beranda",
            admin,
            request,
            db=db,
        )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return 0

    if inserted > 0:
        invalidate_cache("slideshow:")
        if force:
            broadcast_event("slideshow_updated", {"seeded": inserted})
    return inserted


def ensure_default_pages_seeded(
    db: Session,
    *,
    force: bool = False,
    admin: Optional[Dict[str, Any]] = None,
    request: Optional[Request] = None,
) -> int:
    """Isi halaman legal & portal bawaan (`terms`, `privacy`, `contact`, `today`) secara idempoten."""
    if not force:
        flag_row = db.query(Setting).filter(Setting.setting_variable == PAGES_SEED_FLAG).first()
        if flag_row and (flag_row.setting_value or "").strip() == "1":
            return 0

    inserted = 0
    for item in DEFAULT_PORTAL_PAGES:
        if db.query(Page.page_id).filter(Page.slug == item["slug"]).first() is not None:
            continue
        db.add(
            Page(
                page_title=item["page_title"],
                page_title_en=item["page_title_en"],
                page_body=sanitize_portal_cms_html(item["page_body"]),
                page_body_en="",
                slug=item["slug"],
                active=int(item.get("active", 1)),
            )
        )
        inserted += 1

    _upsert_cms_flag(
        db,
        PAGES_SEED_FLAG,
        "1",
        "Penanda halaman legal & info portal bawaan sudah diinisialisasi",
    )
    if admin is not None and (force or inserted > 0):
        record_audit(
            "SEED_DEFAULT_PAGES",
            "Page",
            None,
            f"Memuat {inserted} halaman legal/portal bawaan",
            admin,
            request,
            db=db,
        )
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return 0

    if inserted > 0:
        invalidate_cache("setting:page")
        invalidate_cache("setting:home_pages")
        if force:
            broadcast_event("pages_updated", {"seeded": inserted})
    return inserted
