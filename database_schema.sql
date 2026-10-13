-- ============================================================================
-- SKEMA DATABASE RELASIONAL MYSQL 8.0 (REVISI EVALUASI MAS RISANTO - DIVISI TDC)
-- Proyek : Sistem Informasi Monitoring Pelatihan & Sertifikasi Pegawai
-- Instansi: PT PLN Nusantara Power Services (Divisi TDC)
-- Tim ITS : Ahmad Dafa Salam (Dafa), Theo Kawalisa Pinem (Theo), Muhammad Fawwaz Dhawi (Fawwaz)
-- ============================================================================

CREATE DATABASE IF NOT EXISTS db_monitoring_tdc_pln
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE db_monitoring_tdc_pln;

-- Matikan sementara foreign key check untuk kemudahan reset/migrasi ulang
SET FOREIGN_KEY_CHECKS = 0;

DROP TABLE IF EXISTS log_notifikasi_email;
DROP TABLE IF EXISTS pelatihan;
DROP TABLE IF EXISTS riwayat_sertifikasi;
DROP TABLE IF EXISTS sertifikasi;
DROP TABLE IF EXISTS master_jenis_sertifikasi;
DROP TABLE IF EXISTS users;
DROP TABLE IF EXISTS pegawai;
DROP TABLE IF EXISTS kode_jabatan;

SET FOREIGN_KEY_CHECKS = 1;

-- ============================================================================
-- 1. TABEL KODE JABATAN (Model: JabatanModel)
-- Aturan Bisnis: Hanya Role 'admin' (Admin TDC) yang berhak melakukan CRUD
-- ============================================================================
CREATE TABLE kode_jabatan (
    id_jabatan INT AUTO_INCREMENT PRIMARY KEY,
    kode_jabatan VARCHAR(30) NOT NULL UNIQUE COMMENT 'Contoh: JBT-TDC-01, JBT-KIT-02',
    nama_jabatan VARCHAR(120) NOT NULL,
    divisi_unit VARCHAR(100) NOT NULL,
    level_struktural VARCHAR(50) DEFAULT NULL COMMENT 'Staf / Supervisor / Manajer / Eksekutif',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- ============================================================================
-- 2. TABEL PEGAWAI (Model: PegawaiModel)
-- Aturan Bisnis: email_korporat WAJIB (NOT NULL) untuk pengiriman pengingat Email
-- ============================================================================
CREATE TABLE pegawai (
    id_pegawai INT AUTO_INCREMENT PRIMARY KEY,
    nid VARCHAR(30) NOT NULL UNIQUE COMMENT 'Nomor Induk Pegawai PLN NPS',
    nama_lengkap VARCHAR(150) NOT NULL,
    id_jabatan INT NOT NULL,
    email_korporat VARCHAR(150) NOT NULL UNIQUE COMMENT 'Wajib email resmi kantor (@plnnusantarapower.co.id)',
    unit_kerja VARCHAR(100) NOT NULL,
    status_aktif TINYINT(1) NOT NULL DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_pegawai_jabatan FOREIGN KEY (id_jabatan)
        REFERENCES kode_jabatan(id_jabatan)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB;

-- ============================================================================
-- 3. TABEL USERS & HAK AKSES 4 ROLE (Model: UserModel)
-- Aturan Bisnis: 4 Aktor (admin, staff, manajemen [BARU], viewer)
-- ============================================================================
CREATE TABLE users (
    id_user INT AUTO_INCREMENT PRIMARY KEY,
    id_pegawai INT NOT NULL UNIQUE,
    username_nid VARCHAR(30) NOT NULL UNIQUE COMMENT 'Login menggunakan NID Pegawai',
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('admin', 'staff', 'manajemen', 'viewer') NOT NULL DEFAULT 'viewer',
    is_active TINYINT(1) NOT NULL DEFAULT 1,
    last_login TIMESTAMP NULL DEFAULT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_users_pegawai FOREIGN KEY (id_pegawai)
        REFERENCES pegawai(id_pegawai)
        ON UPDATE CASCADE ON DELETE CASCADE
) ENGINE=InnoDB;

-- ============================================================================
-- 4. TABEL MASTER JENIS SERTIFIKASI (Model: MasterSertifikasiModel)
-- Aturan Bisnis: Menyimpan Kode Sertifikasi (data Mbak Sekar) & Masa Berlaku (3 atau 5 Tahun)
-- ============================================================================
CREATE TABLE master_jenis_sertifikasi (
    id_jenis_sertifikasi INT AUTO_INCREMENT PRIMARY KEY,
    kode_sertifikasi VARCHAR(50) NOT NULL UNIQUE COMMENT 'Kode standar sertifikasi TDC',
    nama_sertifikasi VARCHAR(200) NOT NULL,
    masa_berlaku_tahun TINYINT NOT NULL COMMENT 'Durasi masa berlaku: 3 atau 5 (dalam Tahun)',
    lembaga_penerbit VARCHAR(150) DEFAULT NULL,
    kategori_bidang VARCHAR(100) DEFAULT NULL COMMENT 'Pembangkitan / K3 / Konstruksi / Manajemen',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT chk_masa_berlaku CHECK (masa_berlaku_tahun IN (1, 2, 3, 4, 5))
) ENGINE=InnoDB;

-- ============================================================================
-- 5. TABEL SERTIFIKASI AKTIF (Model: SertifikasiModel)
-- Aturan Bisnis:
-- - tgl_expired dihitung otomatis dari tgl_terbit + masa_berlaku_tahun (3/5 tahun)
-- - Anti-Duplikat saat Bulk Import: kombinasi (id_pegawai, judul_sertifikasi, tahun_sertifikasi)
-- - Format PDF standar: {NID}_{Nama}_{KodeSertifikasi}_{Tahun}.pdf
-- ============================================================================
CREATE TABLE sertifikasi (
    id_sertifikasi INT AUTO_INCREMENT PRIMARY KEY,
    id_pegawai INT NOT NULL,
    id_jenis_sertifikasi INT NOT NULL,
    nomor_sertifikat VARCHAR(100) NOT NULL,
    judul_sertifikasi VARCHAR(200) NOT NULL,
    tahun_sertifikasi YEAR NOT NULL,
    tgl_terbit DATE NOT NULL,
    tgl_expired DATE NOT NULL,
    status_masa_berlaku ENUM('AKTIF', 'WARNING', 'EXPIRED') NOT NULL DEFAULT 'AKTIF',
    file_pdf_path VARCHAR(255) DEFAULT NULL COMMENT 'Format standar: {NID}_{Nama}_{Kode}_{Tahun}.pdf',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_sert_pegawai FOREIGN KEY (id_pegawai)
        REFERENCES pegawai(id_pegawai)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT fk_sert_master FOREIGN KEY (id_jenis_sertifikasi)
        REFERENCES master_jenis_sertifikasi(id_jenis_sertifikasi)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    UNIQUE KEY uq_sertifikasi_anti_duplikat (id_pegawai, judul_sertifikasi, tahun_sertifikasi)
) ENGINE=InnoDB;

-- ============================================================================
-- 6. TABEL RIWAYAT / HISTORY SERTIFIKASI LAMA (Model: RiwayatSertifikasiModel)
-- Aturan Bisnis: Saat sertifikat diperpanjang, data & file PDF lama WAJIB dipindahkan
-- ke tabel ini agar rekam jejak tahun-tahun sebelumnya tetap tersimpan (stay).
-- ============================================================================
CREATE TABLE riwayat_sertifikasi (
    id_riwayat INT AUTO_INCREMENT PRIMARY KEY,
    id_sertifikasi_asal INT NOT NULL,
    id_pegawai INT NOT NULL,
    id_jenis_sertifikasi INT NOT NULL,
    nomor_sertifikat_lama VARCHAR(100) NOT NULL,
    judul_sertifikasi_lama VARCHAR(200) NOT NULL,
    tahun_sertifikasi_lama YEAR NOT NULL,
    tgl_terbit_lama DATE NOT NULL,
    tgl_expired_lama DATE NOT NULL,
    file_pdf_lama_path VARCHAR(255) DEFAULT NULL,
    archived_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    archived_by_user INT DEFAULT NULL,
    CONSTRAINT fk_riwayat_sert FOREIGN KEY (id_sertifikasi_asal)
        REFERENCES sertifikasi(id_sertifikasi)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT fk_riwayat_pegawai FOREIGN KEY (id_pegawai)
        REFERENCES pegawai(id_pegawai)
        ON UPDATE CASCADE ON DELETE CASCADE
) ENGINE=InnoDB;

-- ============================================================================
-- 7. TABEL PELATIHAN NON-EXPIRED (Model: PelatihanModel)
-- Aturan Bisnis: Pelatihan biasa TIDAK memiliki masa expired (is_non_expired = 1)
-- ============================================================================
CREATE TABLE pelatihan (
    id_pelatihan INT AUTO_INCREMENT PRIMARY KEY,
    id_pegawai INT NOT NULL,
    judul_pelatihan VARCHAR(200) NOT NULL,
    penyelenggara VARCHAR(150) DEFAULT NULL,
    tahun_pelaksanaan YEAR NOT NULL,
    tgl_mulai DATE DEFAULT NULL,
    tgl_selesai DATE DEFAULT NULL,
    file_sertifikat_path VARCHAR(255) DEFAULT NULL,
    is_non_expired TINYINT(1) NOT NULL DEFAULT 1 COMMENT 'Selalu 1 karena pelatihan biasa tidak memiliki expired',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_pelatihan_pegawai FOREIGN KEY (id_pegawai)
        REFERENCES pegawai(id_pegawai)
        ON UPDATE CASCADE ON DELETE CASCADE,
    UNIQUE KEY uq_pelatihan_anti_duplikat (id_pegawai, judul_pelatihan, tahun_pelaksanaan)
) ENGINE=InnoDB;

-- ============================================================================
-- 8. TABEL LOG NOTIFIKASI EMAIL (Model: EmailNotificationModel)
-- Aturan Bisnis: Mencatat pengiriman pengingat H-60 & H-30 ke Email Korporat Pegawai
-- beserta CC ke Tim Perencanaan TDC untuk penganggaran pelatihan ulang.
-- ============================================================================
CREATE TABLE log_notifikasi_email (
    id_notifikasi INT AUTO_INCREMENT PRIMARY KEY,
    id_sertifikasi INT NOT NULL,
    id_pegawai INT NOT NULL,
    email_tujuan VARCHAR(150) NOT NULL,
    cc_tim_perencanaan VARCHAR(150) NOT NULL DEFAULT 'perencanaan.tdc@plnnusantarapower.co.id',
    tipe_pengingat ENUM('H-60', 'H-30', 'EXPIRED') NOT NULL,
    status_kirim ENUM('SENT', 'FAILED', 'PENDING') NOT NULL DEFAULT 'PENDING',
    waktu_kirim TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    pesan_error TEXT DEFAULT NULL,
    CONSTRAINT fk_notif_sert FOREIGN KEY (id_sertifikasi)
        REFERENCES sertifikasi(id_sertifikasi)
        ON UPDATE CASCADE ON DELETE CASCADE,
    CONSTRAINT fk_notif_pegawai FOREIGN KEY (id_pegawai)
        REFERENCES pegawai(id_pegawai)
        ON UPDATE CASCADE ON DELETE CASCADE
) ENGINE=InnoDB;

-- ============================================================================
-- DATA AWAL (SEEDER) UNTUK PENGUJIAN 4 ROLE & MASTER KODE SERTIFIKASI (3 / 5 TAHUN)
-- ============================================================================

INSERT INTO kode_jabatan (kode_jabatan, nama_jabatan, divisi_unit, level_struktural) VALUES
('JBT-TDC-01', 'Senior Officer Administrasi Sistem TDC', 'Divisi Training & Development Center (TDC)', 'Supervisor'),
('JBT-TDC-02', 'Officer Operasional Pelatihan & Sertifikasi', 'Divisi Training & Development Center (TDC)', 'Staf'),
('JBT-MGT-01', 'Manajer Perencanaan & Pengembangan Kompetensi', 'Manajemen Eksekutif TDC', 'Manajer'),
('JBT-KIT-01', 'Teknisi Pemeliharaan Turbin & Generator', 'Unit Pemeliharaan Pembangkitan', 'Staf');

INSERT INTO pegawai (nid, nama_lengkap, id_jabatan, email_korporat, unit_kerja, status_aktif) VALUES
('8810001A', 'Risanto Wibowo', 1, 'risanto.wibowo@plnnusantarapower.co.id', 'Divisi TDC Pusat', 1),
('9210002B', 'Sekar Ayu Ningrum', 2, 'sekar.ayu@plnnusantarapower.co.id', 'Divisi TDC Pusat', 1),
('8510003C', 'Hendra Kusuma (Manajemen)', 3, 'hendra.kusuma@plnnusantarapower.co.id', 'Manajemen TDC', 1),
('9510004D', 'Budi Santoso', 4, 'budi.santoso@plnnusantarapower.co.id', 'Unit Pembangkitan Gresik', 1);

-- Password default untuk ke-4 akun sampel di bawah ini adalah: pln12345
INSERT INTO users (id_pegawai, username_nid, password_hash, role, is_active) VALUES
(1, '8810001A', '$2b$12$gDPbjRc5CzPThL1s4zourOM9jrkqM1pTkpfI/o8nmd8PAl.VKY5DO', 'admin', 1),
(2, '9210002B', '$2b$12$gDPbjRc5CzPThL1s4zourOM9jrkqM1pTkpfI/o8nmd8PAl.VKY5DO', 'staff', 1),
(3, '8510003C', '$2b$12$gDPbjRc5CzPThL1s4zourOM9jrkqM1pTkpfI/o8nmd8PAl.VKY5DO', 'manajemen', 1),
(4, '9510004D', '$2b$12$gDPbjRc5CzPThL1s4zourOM9jrkqM1pTkpfI/o8nmd8PAl.VKY5DO', 'viewer', 1);

INSERT INTO master_jenis_sertifikasi (kode_sertifikasi, nama_sertifikasi, masa_berlaku_tahun, lembaga_penerbit, kategori_bidang) VALUES
('SKT-KIT-01', 'Sertifikasi Kompetensi Pemeliharaan Turbin Uap Level 3', 3, 'DJK Kementerian ESDM', 'Pembangkitan'),
('SKT-KIT-02', 'Sertifikasi Kompetensi Pengoperasian Generator Pembangkit', 3, 'LSP PLN', 'Pembangkitan'),
('AK3-UMUM-05', 'Ahli K3 Umum & Keselamatan Ketenagalistrikan', 5, 'Kemnaker RI', 'K3 & Keselamatan'),
('SKK-KON-05', 'Sertifikat Kompetensi Kerja Konstruksi Ketenagalistrikan', 5, 'LPJK / BNSP', 'Konstruksi');
