-- ============================================================================
-- SKEMA DATABASE POSTGRESQL (Neon / Enterprise) — Portal Terpadu Divisi TDC
-- PT PLN Nusantara Power Services (Monitoring Sertifikasi + Manajemen TDC)
--
-- DOKUMEN REFERENSI SSOT (disinkronkan dengan Alembic revisi 0005_wave11_presensi_sertifikat).
-- JANGAN dijalankan manual di produksi: skema dikelola penuh oleh migrasi di folder
-- migrations/ (`alembic upgrade head`).
--
-- Total tabel ORM aktif: 28 (18 tabel public + 10 tabel reservasi.*)
-- Ditambah 3 tabel legacy base64 (dokumen_sertifikasi/_pelatihan/_riwayat) & alembic_version.
-- ============================================================================

CREATE SCHEMA IF NOT EXISTS reservasi;

CREATE TYPE public.status_kirim_enum AS ENUM ('SENT', 'FAILED', 'PENDING');
CREATE TYPE public.status_sertifikasi_enum AS ENUM ('AKTIF', 'WARNING', 'EXPIRED');
CREATE TYPE public.tipe_pengingat_enum AS ENUM ('H-60', 'H-30', 'H-20', 'H-7', 'EXPIRED');
CREATE TYPE public.user_role_enum AS ENUM ('admin', 'staff', 'manajemen', 'viewer', 'viewer_all');

CREATE TABLE IF NOT EXISTS public.alembic_version (
    version_num VARCHAR(32) NOT NULL PRIMARY KEY
);

-- Table: public.audit_log
CREATE TABLE audit_log (
	id_audit SERIAL NOT NULL, 
	waktu TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	id_user INTEGER, 
	nid VARCHAR(30), 
	nama VARCHAR(150), 
	role VARCHAR(20), 
	aksi VARCHAR(40) NOT NULL, 
	entitas VARCHAR(40) NOT NULL, 
	entitas_id VARCHAR(40), 
	rincian TEXT, 
	ip VARCHAR(64), 
	modul VARCHAR(40) DEFAULT 'sertifikasi' NOT NULL, 
	request_id VARCHAR(64), 
	user_agent VARCHAR(255), 
	changes_json TEXT, 
	PRIMARY KEY (id_audit)
);
CREATE INDEX ix_audit_log_aksi ON audit_log (aksi);
CREATE INDEX ix_audit_log_entitas_nid_modul ON audit_log (entitas, nid, modul);
CREATE INDEX ix_audit_log_modul ON audit_log (modul);
CREATE INDEX ix_audit_log_nid ON audit_log (nid);
CREATE INDEX ix_audit_log_waktu ON audit_log (waktu);

-- Table: public.dokumen
CREATE TABLE dokumen (
	id_dokumen SERIAL NOT NULL, 
	kategori VARCHAR(20) NOT NULL, 
	ref_id INTEGER NOT NULL, 
	id_pegawai INTEGER, 
	file_name VARCHAR(255) NOT NULL, 
	mime_type VARCHAR(100) NOT NULL, 
	isi BYTEA, 
	storage_backend VARCHAR(40) DEFAULT 'database' NOT NULL, 
	storage_key VARCHAR(500), 
	ukuran INTEGER NOT NULL, 
	ukuran_asli INTEGER, 
	sha256 VARCHAR(64) NOT NULL, 
	uploaded_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	uploaded_by INTEGER, 
	PRIMARY KEY (id_dokumen)
);
CREATE INDEX ix_dokumen_id_pegawai ON dokumen (id_pegawai);
CREATE INDEX ix_dokumen_ref ON dokumen (kategori, ref_id);
CREATE INDEX ix_dokumen_ref_id ON dokumen (ref_id);
CREATE INDEX ix_dokumen_sha256 ON dokumen (sha256);

-- Table: public.ellipse_sync_config
CREATE TABLE ellipse_sync_config (
	id_config SERIAL NOT NULL, 
	google_sheet_url VARCHAR(500), 
	auto_sync_enabled SMALLINT NOT NULL, 
	last_sync_at TIMESTAMP WITHOUT TIME ZONE, 
	last_sync_source VARCHAR(100), 
	last_sync_summary TEXT, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	PRIMARY KEY (id_config)
);

-- Table: public.jadwal_pelatihan_mingguan
CREATE TABLE jadwal_pelatihan_mingguan (
	id_jadwal SERIAL NOT NULL, 
	periode_minggu VARCHAR(100) NOT NULL, 
	judul_pelatihan VARCHAR(255) NOT NULL, 
	tanggal_pelaksanaan VARCHAR(120) NOT NULL, 
	lokasi_metode VARCHAR(150) NOT NULL, 
	pic_tdc VARCHAR(100) NOT NULL, 
	estimasi_peserta INTEGER NOT NULL, 
	status_pelaksanaan VARCHAR(40) NOT NULL, 
	catatan TEXT, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	PRIMARY KEY (id_jadwal)
);

-- Table: public.kode_jabatan
CREATE TABLE kode_jabatan (
	id_jabatan SERIAL NOT NULL, 
	kode_jabatan VARCHAR(30) NOT NULL, 
	nama_jabatan VARCHAR(120) NOT NULL, 
	divisi_unit VARCHAR(100) NOT NULL, 
	level_struktural VARCHAR(50), 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	PRIMARY KEY (id_jabatan)
);
CREATE UNIQUE INDEX ix_kode_jabatan_kode_jabatan ON kode_jabatan (kode_jabatan);

-- Table: public.kpi_snapshot
CREATE TABLE kpi_snapshot (
	bulan VARCHAR(7) NOT NULL, 
	total_sertifikasi INTEGER NOT NULL, 
	aktif INTEGER NOT NULL, 
	warning INTEGER NOT NULL, 
	expired INTEGER NOT NULL, 
	pelatihan_tahun_ini INTEGER NOT NULL, 
	total_pegawai INTEGER NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	PRIMARY KEY (bulan)
);

-- Table: public.login_attempt
CREATE TABLE login_attempt (
	id_attempt SERIAL NOT NULL, 
	nid VARCHAR(30) NOT NULL, 
	ip VARCHAR(64), 
	waktu TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	sukses SMALLINT NOT NULL, 
	PRIMARY KEY (id_attempt)
);
CREATE INDEX ix_login_attempt_ip ON login_attempt (ip);
CREATE INDEX ix_login_attempt_nid ON login_attempt (nid);
CREATE INDEX ix_login_attempt_waktu ON login_attempt (waktu);

-- Table: public.master_jenis_sertifikasi
CREATE TABLE master_jenis_sertifikasi (
	id_jenis_sertifikasi SERIAL NOT NULL, 
	kode_sertifikasi VARCHAR(50) NOT NULL, 
	nama_sertifikasi VARCHAR(200) NOT NULL, 
	masa_berlaku_tahun SMALLINT NOT NULL, 
	lembaga_penerbit VARCHAR(150), 
	kategori_bidang VARCHAR(100), 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	PRIMARY KEY (id_jenis_sertifikasi), 
	CONSTRAINT chk_masa_berlaku CHECK (masa_berlaku_tahun IN (0, 1, 2, 3, 4, 5))
);
CREATE UNIQUE INDEX ix_master_jenis_sertifikasi_kode_sertifikasi ON master_jenis_sertifikasi (kode_sertifikasi);

-- Table: reservasi.pages
CREATE TABLE reservasi.pages (
	page_id SERIAL NOT NULL, 
	page_title VARCHAR(255) NOT NULL, 
	page_title_en VARCHAR(255), 
	page_body TEXT, 
	page_body_en TEXT, 
	active INTEGER, 
	slug VARCHAR(100) NOT NULL, 
	user_id INTEGER, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	updated_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (page_id), 
	UNIQUE (slug)
);

-- Table: reservasi.room
CREATE TABLE reservasi.room (
	room_id SERIAL NOT NULL, 
	room_nama VARCHAR(255) NOT NULL, 
	room_kapasitas VARCHAR(100), 
	room_lantai VARCHAR(20), 
	room_kategori VARCHAR(100), 
	room_lokasi VARCHAR(255), 
	room_gambar VARCHAR(500), 
	room_warna VARCHAR(20), 
	room_fasilitas TEXT, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	updated_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (room_id)
);

-- Table: reservasi.settings
CREATE TABLE reservasi.settings (
	setting_id SERIAL NOT NULL, 
	setting_group VARCHAR(100), 
	setting_variable VARCHAR(100) NOT NULL, 
	setting_value TEXT, 
	setting_description VARCHAR(255), 
	updated_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (setting_id), 
	UNIQUE (setting_variable)
);

-- Table: reservasi.slideshow
CREATE TABLE reservasi.slideshow (
	slideshow_id SERIAL NOT NULL, 
	title_slide VARCHAR(255), 
	deskripsi_slide TEXT, 
	image_slide VARCHAR(255), 
	status INTEGER, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	updated_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (slideshow_id)
);

-- Table: reservasi.slideshow_media
CREATE TABLE reservasi.slideshow_media (
	media_id SERIAL NOT NULL, 
	filename VARCHAR(255) NOT NULL, 
	mime_type VARCHAR(100) NOT NULL, 
	isi BYTEA NOT NULL, 
	ukuran INTEGER NOT NULL, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (media_id), 
	UNIQUE (filename)
);

-- Table: public.sys_rate_limit
CREATE TABLE sys_rate_limit (
	bucket_key VARCHAR(160) NOT NULL, 
	hit_count INTEGER NOT NULL, 
	window_reset_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (bucket_key)
);
CREATE INDEX ix_sys_rate_limit_window_reset_at ON sys_rate_limit (window_reset_at);

-- Table: public.sys_security_state
CREATE TABLE sys_security_state (
	state_key VARCHAR(160) NOT NULL, 
	state_value TEXT NOT NULL, 
	expires_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	PRIMARY KEY (state_key)
);
CREATE INDEX ix_sys_security_state_expires_at ON sys_security_state (expires_at);

-- Table: public.template_sertifikat_eksternal
CREATE TABLE template_sertifikat_eksternal (
	id_template SERIAL NOT NULL, 
	nama_template VARCHAR(200) NOT NULL, 
	kategori_template VARCHAR(80) NOT NULL, 
	file_name VARCHAR(255) NOT NULL, 
	mime_type VARCHAR(100) NOT NULL, 
	ukuran_bytes INTEGER NOT NULL, 
	isi_bytes BYTEA, 
	storage_backend VARCHAR(40) DEFAULT 'database' NOT NULL, 
	storage_key VARCHAR(500), 
	lebar_px INTEGER, 
	tinggi_px INTEGER, 
	is_active BOOLEAN, 
	catatan TEXT, 
	layout_config TEXT, 
	id_dokumen_ttd INTEGER, 
	uploaded_by INTEGER, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	PRIMARY KEY (id_template), 
	CONSTRAINT fk_tpl_sert_eks_id_dokumen_ttd FOREIGN KEY(id_dokumen_ttd) REFERENCES dokumen (id_dokumen) ON DELETE SET NULL
);
CREATE INDEX ix_template_sertifikat_eksternal_is_active ON template_sertifikat_eksternal (is_active);

-- Table: public.pegawai
CREATE TABLE pegawai (
	id_pegawai SERIAL NOT NULL, 
	nid VARCHAR(30) NOT NULL, 
	nama_lengkap VARCHAR(150) NOT NULL, 
	id_jabatan INTEGER NOT NULL, 
	email_korporat VARCHAR(150) NOT NULL, 
	unit_kerja VARCHAR(100) NOT NULL, 
	status_aktif SMALLINT NOT NULL, 
	deleted_at TIMESTAMP WITHOUT TIME ZONE, 
	merged_into_pegawai_id INTEGER, 
	tgl_mutasi DATE, 
	direktorat VARCHAR(150), 
	subdit VARCHAR(150), 
	fungsi VARCHAR(150), 
	jenjang VARCHAR(80), 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	PRIMARY KEY (id_pegawai), 
	FOREIGN KEY(id_jabatan) REFERENCES kode_jabatan (id_jabatan), 
	CONSTRAINT fk_pegawai_merged_into_pegawai_id FOREIGN KEY(merged_into_pegawai_id) REFERENCES pegawai (id_pegawai) ON DELETE SET NULL
);
CREATE INDEX ix_pegawai_deleted_at ON pegawai (deleted_at);
CREATE UNIQUE INDEX ix_pegawai_email_korporat ON pegawai (email_korporat);
CREATE INDEX ix_pegawai_merged_into_pegawai_id ON pegawai (merged_into_pegawai_id);
CREATE UNIQUE INDEX ix_pegawai_nid ON pegawai (nid);
CREATE INDEX ix_pegawai_unit_deleted_jabatan ON pegawai (unit_kerja, deleted_at, id_jabatan);

-- Table: reservasi.agenda
CREATE TABLE reservasi.agenda (
	agenda_id SERIAL NOT NULL, 
	agenda_kode VARCHAR(50), 
	agenda_nama VARCHAR(255) NOT NULL, 
	agenda_detail TEXT, 
	agenda_tempat VARCHAR(100) NOT NULL, 
	room_id INTEGER, 
	tgl_agenda VARCHAR(50) NOT NULL, 
	tgl_selesai VARCHAR(50), 
	waktu VARCHAR(20), 
	waktu_selesai VARCHAR(20), 
	jenis_agenda INTEGER, 
	agenda_pic_nama VARCHAR(255), 
	agenda_pic_kontak VARCHAR(100), 
	agenda_pic_email VARCHAR(255), 
	agenda_pic_nid VARCHAR(50), 
	kategori_pemohon VARCHAR(20) DEFAULT 'INTERNAL' NOT NULL, 
	agenda_pic_instansi VARCHAR(150), 
	user_id INTEGER NOT NULL, 
	id_jadwal_pelatihan INTEGER, 
	presensi_token VARCHAR(64), 
	presensi_wajib_foto SMALLINT NOT NULL, 
	presensi_token_created_at TIMESTAMP WITHOUT TIME ZONE, 
	estimasi_peserta INTEGER, 
	created_at TIMESTAMP WITHOUT TIME ZONE, 
	updated_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (agenda_id), 
	UNIQUE (agenda_kode), 
	CONSTRAINT fk_agenda_room_id FOREIGN KEY(room_id) REFERENCES reservasi.room (room_id) ON DELETE SET NULL, 
	UNIQUE (id_jadwal_pelatihan), 
	UNIQUE (presensi_token)
);
CREATE INDEX ix_agenda_kategori_pemohon ON reservasi.agenda (kategori_pemohon);
CREATE INDEX ix_agenda_pic_email_created ON reservasi.agenda (agenda_pic_email, created_at);
CREATE INDEX ix_agenda_tempat_status_tgl ON reservasi.agenda (agenda_tempat, jenis_agenda, tgl_agenda, tgl_selesai);
CREATE INDEX ix_reservasi_agenda_agenda_pic_nid ON reservasi.agenda (agenda_pic_nid);
CREATE INDEX ix_reservasi_agenda_jenis_agenda ON reservasi.agenda (jenis_agenda);
CREATE INDEX ix_reservasi_agenda_room_id ON reservasi.agenda (room_id);
CREATE INDEX ix_reservasi_agenda_tgl_agenda ON reservasi.agenda (tgl_agenda);
CREATE INDEX ix_reservasi_agenda_user_id ON reservasi.agenda (user_id);

-- Table: public.sertifikat_eksternal
CREATE TABLE sertifikat_eksternal (
	id_sertifikat_eksternal SERIAL NOT NULL, 
	nomor_sertifikat VARCHAR(100) NOT NULL, 
	nama_peserta VARCHAR(200) NOT NULL, 
	nid VARCHAR(50), 
	instansi VARCHAR(200) NOT NULL, 
	email VARCHAR(150), 
	no_telepon VARCHAR(50), 
	judul_pelatihan VARCHAR(255) NOT NULL, 
	penyelenggara VARCHAR(200), 
	divisi_penyelenggara VARCHAR(200), 
	tgl_pelaksanaan VARCHAR(100), 
	tgl_terbit DATE NOT NULL, 
	kota_terbit VARCHAR(100), 
	masa_berlaku_tahun INTEGER NOT NULL, 
	tgl_expired DATE, 
	status_masa_berlaku VARCHAR(20) NOT NULL, 
	predikat VARCHAR(100), 
	nama_penandatangan VARCHAR(150), 
	jabatan_penandatangan VARCHAR(150), 
	unit_penandatangan VARCHAR(150), 
	include_competencies BOOLEAN, 
	id_template INTEGER, 
	id_dokumen INTEGER, 
	id_dokumen_ttd INTEGER, 
	qr_token VARCHAR(100), 
	file_pdf_path VARCHAR(255), 
	catatan TEXT, 
	is_revoked BOOLEAN, 
	revoked_at TIMESTAMP WITHOUT TIME ZONE, 
	revoked_reason VARCHAR(255), 
	source_origin VARCHAR(40), 
	kategori_sertifikat VARCHAR(20) DEFAULT 'PELATIHAN' NOT NULL, 
	source_meta_json TEXT, 
	deleted_at TIMESTAMP WITHOUT TIME ZONE, 
	created_by INTEGER, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	PRIMARY KEY (id_sertifikat_eksternal), 
	UNIQUE (nomor_sertifikat), 
	CONSTRAINT fk_sertifikat_eksternal_id_template FOREIGN KEY(id_template) REFERENCES template_sertifikat_eksternal (id_template) ON DELETE SET NULL, 
	UNIQUE (qr_token)
);
CREATE INDEX ix_sertifikat_eksternal_id_dokumen ON sertifikat_eksternal (id_dokumen);
CREATE INDEX ix_sertifikat_eksternal_id_dokumen_ttd ON sertifikat_eksternal (id_dokumen_ttd);
CREATE INDEX ix_sertifikat_eksternal_id_template ON sertifikat_eksternal (id_template);
CREATE INDEX ix_sertifikat_eksternal_instansi ON sertifikat_eksternal (instansi);
CREATE INDEX ix_sertifikat_eksternal_is_revoked ON sertifikat_eksternal (is_revoked);
CREATE INDEX ix_sertifikat_eksternal_judul_pelatihan ON sertifikat_eksternal (judul_pelatihan);
CREATE INDEX ix_sertifikat_eksternal_nama_peserta ON sertifikat_eksternal (nama_peserta);
CREATE INDEX ix_sertifikat_eksternal_nid ON sertifikat_eksternal (nid);
CREATE INDEX ix_sertifikat_eksternal_source_origin ON sertifikat_eksternal (source_origin);
CREATE INDEX ix_sertifikat_eksternal_kategori_sertifikat ON sertifikat_eksternal (kategori_sertifikat);
CREATE INDEX ix_sertifikat_eksternal_deleted_at ON sertifikat_eksternal (deleted_at);

-- Table: public.pelatihan
CREATE TABLE pelatihan (
	id_pelatihan SERIAL NOT NULL, 
	id_pegawai INTEGER NOT NULL, 
	judul_pelatihan VARCHAR(200) NOT NULL, 
	penyelenggara VARCHAR(150), 
	tahun_pelaksanaan INTEGER NOT NULL, 
	tgl_mulai DATE, 
	tgl_selesai DATE, 
	file_sertifikat_path VARCHAR(255), 
	id_dokumen INTEGER, 
	is_non_expired SMALLINT NOT NULL, 
	qr_token VARCHAR(100), 
	nomor_sertifikat VARCHAR(100), 
	kota_terbit VARCHAR(100), 
	predikat VARCHAR(100), 
	nama_penandatangan VARCHAR(150), 
	jabatan_penandatangan VARCHAR(150), 
	unit_penandatangan VARCHAR(150), 
	id_template INTEGER, 
	id_dokumen_ttd INTEGER, 
	is_revoked BOOLEAN, 
	deleted_at TIMESTAMP WITHOUT TIME ZONE, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	PRIMARY KEY (id_pelatihan), 
	CONSTRAINT uq_pelatihan_anti_duplikat UNIQUE (id_pegawai, judul_pelatihan, tahun_pelaksanaan), 
	FOREIGN KEY(id_pegawai) REFERENCES pegawai (id_pegawai) ON DELETE CASCADE, 
	UNIQUE (qr_token)
);
CREATE INDEX ix_pelatihan_deleted_at ON pelatihan (deleted_at);
CREATE INDEX ix_pelatihan_id_dokumen ON pelatihan (id_dokumen);
CREATE INDEX ix_pelatihan_id_dokumen_ttd ON pelatihan (id_dokumen_ttd);
CREATE INDEX ix_pelatihan_nomor_sertifikat ON pelatihan (nomor_sertifikat);
CREATE INDEX ix_pelatihan_tahun_pelaksanaan ON pelatihan (tahun_pelaksanaan);

-- Table: reservasi.email_log_reservasi
CREATE TABLE reservasi.email_log_reservasi (
	id_log SERIAL NOT NULL, 
	agenda_id INTEGER, 
	jenis_email VARCHAR(50) NOT NULL, 
	email_tujuan VARCHAR(255) NOT NULL, 
	subjek VARCHAR(255) NOT NULL, 
	transport VARCHAR(30) DEFAULT 'smtp' NOT NULL, 
	status_kirim VARCHAR(20) DEFAULT 'PENDING' NOT NULL, 
	retry_count INTEGER DEFAULT '0' NOT NULL, 
	pesan_error TEXT, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	sent_at TIMESTAMP WITHOUT TIME ZONE, 
	PRIMARY KEY (id_log), 
	CONSTRAINT fk_email_log_reservasi_agenda_id FOREIGN KEY(agenda_id) REFERENCES reservasi.agenda (agenda_id) ON DELETE SET NULL
);
CREATE INDEX ix_email_log_reservasi_status_created ON reservasi.email_log_reservasi (status_kirim, created_at);
CREATE INDEX ix_reservasi_email_log_reservasi_agenda_id ON reservasi.email_log_reservasi (agenda_id);

-- Table: reservasi.presensi_peserta
CREATE TABLE reservasi.presensi_peserta (
	presensi_id SERIAL NOT NULL, 
	agenda_id INTEGER NOT NULL, 
	tgl_presensi VARCHAR(20) NOT NULL, 
	nama_lengkap VARCHAR(255) NOT NULL, 
	nid VARCHAR(50) NOT NULL, 
	nid_norm VARCHAR(50), 
	is_eksternal SMALLINT NOT NULL, 
	unit_bidang VARCHAR(255) NOT NULL, 
	unit_kerja VARCHAR(150), 
	jabatan VARCHAR(150), 
	asal_instansi VARCHAR(200), 
	email VARCHAR(255) NOT NULL, 
	email_norm VARCHAR(255) NOT NULL, 
	no_hp VARCHAR(50) NOT NULL, 
	has_foto SMALLINT NOT NULL, 
	foto_mime VARCHAR(60), 
	foto_size_bytes INTEGER NOT NULL, 
	foto_purged_at TIMESTAMP WITHOUT TIME ZONE, 
	foto_purged_by VARCHAR(100), 
	has_ttd SMALLINT DEFAULT 0 NOT NULL, 
	ttd_mime VARCHAR(60), 
	ttd_size_bytes INTEGER DEFAULT 0 NOT NULL, 
	submitted_ip VARCHAR(64), 
	user_agent VARCHAR(255), 
	submitted_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (presensi_id), 
	CONSTRAINT uq_presensi_agenda_tgl_email UNIQUE (agenda_id, tgl_presensi, email_norm), 
	CONSTRAINT uq_presensi_agenda_tgl_nid UNIQUE (agenda_id, tgl_presensi, nid_norm), 
	FOREIGN KEY(agenda_id) REFERENCES reservasi.agenda (agenda_id) ON DELETE CASCADE
);
CREATE INDEX ix_presensi_agenda_tgl ON reservasi.presensi_peserta (agenda_id, tgl_presensi);
CREATE INDEX ix_reservasi_presensi_peserta_agenda_id ON reservasi.presensi_peserta (agenda_id);
CREATE INDEX ix_reservasi_presensi_peserta_email_norm ON reservasi.presensi_peserta (email_norm);
CREATE INDEX ix_reservasi_presensi_peserta_nid_norm ON reservasi.presensi_peserta (nid_norm);
CREATE INDEX ix_reservasi_presensi_peserta_submitted_at ON reservasi.presensi_peserta (submitted_at);
CREATE INDEX ix_reservasi_presensi_peserta_tgl_presensi ON reservasi.presensi_peserta (tgl_presensi);

-- Table: public.sertifikasi
CREATE TABLE sertifikasi (
	id_sertifikasi SERIAL NOT NULL, 
	id_pegawai INTEGER NOT NULL, 
	id_jenis_sertifikasi INTEGER NOT NULL, 
	nomor_sertifikat VARCHAR(100) NOT NULL, 
	judul_sertifikasi VARCHAR(200) NOT NULL, 
	tahun_sertifikasi INTEGER NOT NULL, 
	tgl_terbit DATE NOT NULL, 
	tgl_expired DATE NOT NULL, 
	status_masa_berlaku status_sertifikasi_enum NOT NULL, 
	file_pdf_path VARCHAR(255), 
	id_dokumen INTEGER, 
	perpanjangan_ke INTEGER DEFAULT '0' NOT NULL, 
	resource_code VARCHAR(20), 
	level_skp VARCHAR(40), 
	peran_skp VARCHAR(200), 
	institute_code VARCHAR(10), 
	subfolder_ftp VARCHAR(150), 
	deleted_at TIMESTAMP WITHOUT TIME ZONE, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	PRIMARY KEY (id_sertifikasi), 
	CONSTRAINT uq_sertifikasi_anti_duplikat UNIQUE (id_pegawai, judul_sertifikasi, tahun_sertifikasi), 
	FOREIGN KEY(id_pegawai) REFERENCES pegawai (id_pegawai) ON DELETE CASCADE, 
	FOREIGN KEY(id_jenis_sertifikasi) REFERENCES master_jenis_sertifikasi (id_jenis_sertifikasi), 
	CONSTRAINT fk_sertifikasi_id_dokumen FOREIGN KEY(id_dokumen) REFERENCES dokumen (id_dokumen) ON DELETE SET NULL
);
CREATE INDEX ix_sertifikasi_deleted_at ON sertifikasi (deleted_at);
CREATE INDEX ix_sertifikasi_id_dokumen ON sertifikasi (id_dokumen);
CREATE INDEX ix_sertifikasi_jenis_pegawai_exp ON sertifikasi (id_jenis_sertifikasi, id_pegawai, tgl_expired);
CREATE INDEX ix_sertifikasi_resource_code ON sertifikasi (resource_code);

-- Table: public.users
CREATE TABLE users (
	id_user SERIAL NOT NULL, 
	id_pegawai INTEGER NOT NULL, 
	username_nid VARCHAR(30) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	role user_role_enum NOT NULL, 
	is_active SMALLINT NOT NULL, 
	last_login TIMESTAMP WITHOUT TIME ZONE, 
	deleted_at TIMESTAMP WITHOUT TIME ZONE, 
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	PRIMARY KEY (id_user), 
	UNIQUE (id_pegawai), 
	FOREIGN KEY(id_pegawai) REFERENCES pegawai (id_pegawai) ON DELETE CASCADE
);
CREATE INDEX ix_users_deleted_at ON users (deleted_at);
CREATE UNIQUE INDEX ix_users_username_nid ON users (username_nid);

-- Table: public.log_notifikasi_email
CREATE TABLE log_notifikasi_email (
	id_notifikasi SERIAL NOT NULL, 
	id_sertifikasi INTEGER NOT NULL, 
	id_pegawai INTEGER NOT NULL, 
	email_tujuan VARCHAR(150) NOT NULL, 
	cc_tim_perencanaan VARCHAR(150) NOT NULL, 
	tipe_pengingat tipe_pengingat_enum NOT NULL, 
	status_kirim status_kirim_enum NOT NULL, 
	waktu_kirim TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	pesan_error TEXT, 
	periode_key VARCHAR(80), 
	PRIMARY KEY (id_notifikasi), 
	FOREIGN KEY(id_sertifikasi) REFERENCES sertifikasi (id_sertifikasi) ON DELETE CASCADE, 
	FOREIGN KEY(id_pegawai) REFERENCES pegawai (id_pegawai) ON DELETE CASCADE
);
CREATE INDEX ix_log_email_pegawai_waktu_status ON log_notifikasi_email (id_pegawai, waktu_kirim, status_kirim);
CREATE UNIQUE INDEX uq_email_periode ON log_notifikasi_email (id_sertifikasi, tipe_pengingat, periode_key) WHERE status_kirim IN ('SENT','PENDING') AND periode_key IS NOT NULL;

-- Table: reservasi.portal_user_access
CREATE TABLE reservasi.portal_user_access (
	id_access SERIAL NOT NULL, 
	id_user INTEGER NOT NULL, 
	username_nid VARCHAR(30) NOT NULL, 
	reservasi_role VARCHAR(20) NOT NULL, 
	can_approve_reservasi SMALLINT NOT NULL, 
	can_manage_master SMALLINT NOT NULL, 
	catatan_skenario VARCHAR(200), 
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	PRIMARY KEY (id_access), 
	UNIQUE (id_user), 
	CONSTRAINT fk_portal_user_access_id_user FOREIGN KEY(id_user) REFERENCES users (id_user) ON DELETE CASCADE, 
	UNIQUE (username_nid)
);

-- Table: reservasi.presensi_media
CREATE TABLE reservasi.presensi_media (
	media_id SERIAL NOT NULL, 
	presensi_id INTEGER NOT NULL, 
	agenda_id INTEGER NOT NULL, 
	jenis_media VARCHAR(20) DEFAULT 'foto' NOT NULL, 
	storage_backend VARCHAR(40) NOT NULL, 
	storage_key VARCHAR(500) NOT NULL, 
	mime_type VARCHAR(60) NOT NULL, 
	ukuran_bytes INTEGER NOT NULL, 
	isi BYTEA, 
	created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL, 
	PRIMARY KEY (media_id), 
	CONSTRAINT uq_presensi_media_peserta_jenis UNIQUE (presensi_id, jenis_media), 
	FOREIGN KEY(presensi_id) REFERENCES reservasi.presensi_peserta (presensi_id) ON DELETE CASCADE, 
	FOREIGN KEY(agenda_id) REFERENCES reservasi.agenda (agenda_id) ON DELETE CASCADE
);
CREATE INDEX ix_reservasi_presensi_media_agenda_id ON reservasi.presensi_media (agenda_id);
CREATE INDEX ix_presensi_media_presensi_id ON reservasi.presensi_media (presensi_id);

-- Table: reservasi.tdc_training_catalog
CREATE TABLE reservasi.tdc_training_catalog (
	catalog_id SERIAL NOT NULL,
	kategori VARCHAR(80) NOT NULL,
	kategori_fokus VARCHAR(255),
	kategori_durasi_ringkas VARCHAR(60),
	kategori_deskripsi TEXT,
	nama_pelatihan VARCHAR(255) NOT NULL,
	durasi VARCHAR(60) NOT NULL,
	durasi_hari INTEGER,
	materi TEXT,
	catatan TEXT,
	urutan INTEGER DEFAULT 0 NOT NULL,
	is_active SMALLINT DEFAULT 1 NOT NULL,
	created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(),
	updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(),
	PRIMARY KEY (catalog_id)
);
CREATE INDEX ix_tdc_training_catalog_kategori ON reservasi.tdc_training_catalog (kategori);
CREATE INDEX ix_tdc_training_catalog_nama_pelatihan ON reservasi.tdc_training_catalog (nama_pelatihan);
CREATE INDEX ix_tdc_training_catalog_kategori_active ON reservasi.tdc_training_catalog (kategori, is_active);

-- Table: public.riwayat_sertifikasi
CREATE TABLE riwayat_sertifikasi (
	id_riwayat SERIAL NOT NULL, 
	id_sertifikasi_asal INTEGER NOT NULL, 
	id_pegawai INTEGER NOT NULL, 
	id_jenis_sertifikasi INTEGER NOT NULL, 
	nomor_sertifikat_lama VARCHAR(100) NOT NULL, 
	judul_sertifikasi_lama VARCHAR(200) NOT NULL, 
	tahun_sertifikasi_lama INTEGER NOT NULL, 
	tgl_terbit_lama DATE NOT NULL, 
	tgl_expired_lama DATE NOT NULL, 
	file_pdf_lama_path VARCHAR(255), 
	id_dokumen INTEGER, 
	perpanjangan_ke INTEGER DEFAULT '0' NOT NULL, 
	resource_code VARCHAR(20), 
	level_skp VARCHAR(40), 
	peran_skp VARCHAR(200), 
	institute_code VARCHAR(10), 
	subfolder_ftp VARCHAR(150), 
	archived_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(), 
	archived_by_user INTEGER, 
	PRIMARY KEY (id_riwayat), 
	FOREIGN KEY(id_sertifikasi_asal) REFERENCES sertifikasi (id_sertifikasi) ON DELETE CASCADE, 
	FOREIGN KEY(id_pegawai) REFERENCES pegawai (id_pegawai) ON DELETE CASCADE, 
	CONSTRAINT fk_riwayat_id_jenis_sertifikasi FOREIGN KEY(id_jenis_sertifikasi) REFERENCES master_jenis_sertifikasi (id_jenis_sertifikasi) ON DELETE RESTRICT
);
CREATE INDEX ix_riwayat_id_pegawai ON riwayat_sertifikasi (id_pegawai);
CREATE INDEX ix_riwayat_sertifikasi_id_dokumen ON riwayat_sertifikasi (id_dokumen);
CREATE INDEX ix_riwayat_sertifikasi_resource_code ON riwayat_sertifikasi (resource_code);

-- ============================================================================
-- LEGACY BASE64 PDF TABLES (dipertahankan dari 0001_baseline sebagai cadangan)
-- ============================================================================
CREATE TABLE IF NOT EXISTS public.dokumen_sertifikasi (
    id_sertifikasi INTEGER PRIMARY KEY,
    file_name VARCHAR(255),
    mime_type VARCHAR(100),
    file_base64 TEXT,
    file_size INTEGER,
    uploaded_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now()
);
CREATE TABLE IF NOT EXISTS public.dokumen_pelatihan (
    id_pelatihan INTEGER PRIMARY KEY,
    file_name VARCHAR(255),
    mime_type VARCHAR(100),
    file_base64 TEXT,
    file_size INTEGER,
    uploaded_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now()
);
CREATE TABLE IF NOT EXISTS public.dokumen_riwayat (
    id_riwayat INTEGER PRIMARY KEY,
    file_name VARCHAR(255),
    mime_type VARCHAR(100),
    file_base64 TEXT,
    file_size INTEGER,
    uploaded_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.account_requests (
    id SERIAL PRIMARY KEY,
    nid VARCHAR(30) NOT NULL,
    fullname VARCHAR(120) NOT NULL,
    email VARCHAR(150) NOT NULL,
    unit_kerja VARCHAR(120),
    password_hash VARCHAR(255) NOT NULL,
    requested_role VARCHAR(20) NOT NULL DEFAULT 'viewer',
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    catatan_admin TEXT,
    reviewed_by VARCHAR(50),
    reviewed_at TIMESTAMP WITHOUT TIME ZONE,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now(),
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_account_requests_nid ON public.account_requests (nid);
CREATE INDEX IF NOT EXISTS ix_account_requests_email ON public.account_requests (email);
CREATE INDEX IF NOT EXISTS ix_account_requests_status ON public.account_requests (status);

CREATE TABLE IF NOT EXISTS public.lampiran_kegiatan (
    id_lampiran SERIAL PRIMARY KEY,
    nama_file_asli VARCHAR(255) NOT NULL,
    kategori_lampiran VARCHAR(120),
    subfolder_ftp VARCHAR(150) NOT NULL,
    path_ftp_asli VARCHAR(500),
    tahun INTEGER,
    jumlah_halaman INTEGER,
    keterangan TEXT,
    sha256 VARCHAR(64) NOT NULL,
    id_dokumen INTEGER REFERENCES public.dokumen(id_dokumen) ON DELETE SET NULL,
    deleted_at TIMESTAMP WITHOUT TIME ZONE,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now(),
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_lampiran_kegiatan_subfolder_ftp ON public.lampiran_kegiatan (subfolder_ftp);
CREATE INDEX IF NOT EXISTS ix_lampiran_kegiatan_tahun ON public.lampiran_kegiatan (tahun);
CREATE INDEX IF NOT EXISTS ix_lampiran_kegiatan_sha256 ON public.lampiran_kegiatan (sha256);
CREATE INDEX IF NOT EXISTS ix_lampiran_kegiatan_id_dokumen ON public.lampiran_kegiatan (id_dokumen);
CREATE INDEX IF NOT EXISTS ix_lampiran_kegiatan_deleted_at ON public.lampiran_kegiatan (deleted_at);
CREATE INDEX IF NOT EXISTS ix_lampiran_subfolder_deleted ON public.lampiran_kegiatan (subfolder_ftp, deleted_at);

-- Table: public.master_kode_ellipse
CREATE TABLE IF NOT EXISTS public.master_kode_ellipse (
    id_kode_ellipse SERIAL PRIMARY KEY,
    resource_code VARCHAR(20) NOT NULL,
    bidang_kode VARCHAR(5) NOT NULL,
    bidang_nama VARCHAR(100) NOT NULL,
    judul_kompetensi VARCHAR(255) NOT NULL,
    level_referensi SMALLINT,
    jabatan VARCHAR(200),
    kemungkinan_jabatan VARCHAR(255),
    kode_mso010 VARCHAR(30),
    institute_code VARCHAR(10) NOT NULL DEFAULT 'D002',
    sumber VARCHAR(40) NOT NULL DEFAULT 'KOMPARASI_NPS_0726',
    is_active SMALLINT NOT NULL DEFAULT 1,
    created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(),
    updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now(),
    CONSTRAINT uq_master_kode_ellipse_resource_code UNIQUE (resource_code)
);
CREATE UNIQUE INDEX IF NOT EXISTS ix_master_kode_ellipse_resource_code ON public.master_kode_ellipse (resource_code);
CREATE INDEX IF NOT EXISTS ix_master_kode_ellipse_bidang_kode ON public.master_kode_ellipse (bidang_kode);
CREATE INDEX IF NOT EXISTS ix_master_kode_ellipse_institute_code ON public.master_kode_ellipse (institute_code);

-- Table: public.profile_change_requests
CREATE TABLE IF NOT EXISTS public.profile_change_requests (
    id SERIAL PRIMARY KEY,
    id_user INTEGER NOT NULL REFERENCES public.users(id_user) ON DELETE CASCADE,
    id_pegawai INTEGER NOT NULL REFERENCES public.pegawai(id_pegawai) ON DELETE CASCADE,
    current_nid VARCHAR(30) NOT NULL,
    current_nama VARCHAR(150) NOT NULL,
    current_email VARCHAR(150),
    requested_nid VARCHAR(30),
    requested_nama VARCHAR(150),
    requested_email VARCHAR(150),
    alasan TEXT,
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    catatan_admin TEXT,
    reviewed_by VARCHAR(50),
    reviewed_at TIMESTAMP WITHOUT TIME ZONE,
    created_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now(),
    updated_at TIMESTAMP WITHOUT TIME ZONE NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_profile_change_requests_id_user ON public.profile_change_requests (id_user);
CREATE INDEX IF NOT EXISTS ix_profile_change_requests_id_pegawai ON public.profile_change_requests (id_pegawai);
CREATE INDEX IF NOT EXISTS ix_profile_change_requests_status ON public.profile_change_requests (status);
