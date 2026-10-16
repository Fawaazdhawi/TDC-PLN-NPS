-- ============================================================================
-- SKEMA DATABASE POSTGRESQL (Neon) — Sistem Monitoring Sertifikasi & Pelatihan
-- PT PLN Nusantara Power Services (Divisi TDC)
--
-- DOKUMEN REFERENSI (dibuat otomatis dari hasil migrasi Alembic, revisi 0002_fase3).
-- JANGAN dijalankan manual di produksi: skema dikelola oleh migrasi di folder
-- migrations/ dan dijalankan otomatis oleh aplikasi (atau: `alembic upgrade head`).
--
-- Ringkasan tabel:
--   kode_jabatan, pegawai (soft delete: deleted_at), users (RBAC 4 aktor),
--   master_jenis_sertifikasi (3/5 tahun), sertifikasi (perpanjangan_ke, id_dokumen),
--   riwayat_sertifikasi (arsip periode lama + id_dokumen versi lama), pelatihan (non-expired),
--   dokumen (PDF BYTEA berversi + sha256), log_notifikasi_email (periode_key idempoten),
--   audit_log, login_attempt (rate limit), kpi_snapshot (tren bulanan),
--   dokumen_sertifikasi/_pelatihan/_riwayat (LEGACY base64, hanya sumber migrasi).
-- ============================================================================

-- Name: status_kirim_enum; Type: TYPE; Schema: public; Owner: -

CREATE TYPE public.status_kirim_enum AS ENUM (
    'SENT',
    'FAILED',
    'PENDING'
);

-- Name: status_sertifikasi_enum; Type: TYPE; Schema: public; Owner: -

CREATE TYPE public.status_sertifikasi_enum AS ENUM (
    'AKTIF',
    'WARNING',
    'EXPIRED'
);

-- Name: tipe_pengingat_enum; Type: TYPE; Schema: public; Owner: -

CREATE TYPE public.tipe_pengingat_enum AS ENUM (
    'H-60',
    'H-30',
    'H-7',
    'EXPIRED'
);

-- Name: user_role_enum; Type: TYPE; Schema: public; Owner: -

CREATE TYPE public.user_role_enum AS ENUM (
    'admin',
    'staff',
    'manajemen',
    'viewer'
);

-- Name: alembic_version; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.alembic_version (
    version_num character varying(32) NOT NULL
);

-- Name: audit_log; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.audit_log (
    id_audit integer NOT NULL,
    waktu timestamp without time zone DEFAULT now(),
    id_user integer,
    nid character varying(30),
    nama character varying(150),
    role character varying(20),
    aksi character varying(40) NOT NULL,
    entitas character varying(40) NOT NULL,
    entitas_id character varying(40),
    rincian text,
    ip character varying(64)
);

-- Name: audit_log_id_audit_seq; Type: SEQUENCE; Schema: public; Owner: -

CREATE SEQUENCE public.audit_log_id_audit_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

-- Name: audit_log_id_audit_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -

ALTER SEQUENCE public.audit_log_id_audit_seq OWNED BY public.audit_log.id_audit;

-- Name: dokumen; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.dokumen (
    id_dokumen integer NOT NULL,
    kategori character varying(20) NOT NULL,
    ref_id integer NOT NULL,
    id_pegawai integer,
    file_name character varying(255) NOT NULL,
    mime_type character varying(100) DEFAULT 'application/pdf'::character varying NOT NULL,
    isi bytea NOT NULL,
    ukuran integer NOT NULL,
    ukuran_asli integer,
    sha256 character varying(64) NOT NULL,
    uploaded_at timestamp without time zone DEFAULT now(),
    uploaded_by integer
);

-- Name: dokumen_id_dokumen_seq; Type: SEQUENCE; Schema: public; Owner: -

CREATE SEQUENCE public.dokumen_id_dokumen_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

-- Name: dokumen_id_dokumen_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -

ALTER SEQUENCE public.dokumen_id_dokumen_seq OWNED BY public.dokumen.id_dokumen;

-- Name: dokumen_pelatihan; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.dokumen_pelatihan (
    id_pelatihan integer NOT NULL,
    file_name character varying(255),
    mime_type character varying(100),
    file_base64 text,
    file_size integer,
    uploaded_at timestamp without time zone DEFAULT now()
);

-- Name: dokumen_pelatihan_id_pelatihan_seq; Type: SEQUENCE; Schema: public; Owner: -

CREATE SEQUENCE public.dokumen_pelatihan_id_pelatihan_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

-- Name: dokumen_pelatihan_id_pelatihan_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -

ALTER SEQUENCE public.dokumen_pelatihan_id_pelatihan_seq OWNED BY public.dokumen_pelatihan.id_pelatihan;

-- Name: dokumen_riwayat; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.dokumen_riwayat (
    id_riwayat integer NOT NULL,
    file_name character varying(255),
    mime_type character varying(100),
    file_base64 text,
    file_size integer,
    uploaded_at timestamp without time zone DEFAULT now()
);

-- Name: dokumen_riwayat_id_riwayat_seq; Type: SEQUENCE; Schema: public; Owner: -

CREATE SEQUENCE public.dokumen_riwayat_id_riwayat_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

-- Name: dokumen_riwayat_id_riwayat_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -

ALTER SEQUENCE public.dokumen_riwayat_id_riwayat_seq OWNED BY public.dokumen_riwayat.id_riwayat;

-- Name: dokumen_sertifikasi; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.dokumen_sertifikasi (
    id_sertifikasi integer NOT NULL,
    file_name character varying(255),
    mime_type character varying(100),
    file_base64 text,
    file_size integer,
    uploaded_at timestamp without time zone DEFAULT now()
);

-- Name: dokumen_sertifikasi_id_sertifikasi_seq; Type: SEQUENCE; Schema: public; Owner: -

CREATE SEQUENCE public.dokumen_sertifikasi_id_sertifikasi_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

-- Name: dokumen_sertifikasi_id_sertifikasi_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -

ALTER SEQUENCE public.dokumen_sertifikasi_id_sertifikasi_seq OWNED BY public.dokumen_sertifikasi.id_sertifikasi;

-- Name: kode_jabatan; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.kode_jabatan (
    id_jabatan integer NOT NULL,
    kode_jabatan character varying(30) NOT NULL,
    nama_jabatan character varying(120) NOT NULL,
    divisi_unit character varying(100) NOT NULL,
    level_struktural character varying(50),
    created_at timestamp without time zone DEFAULT now(),
    updated_at timestamp without time zone DEFAULT now()
);

-- Name: kode_jabatan_id_jabatan_seq; Type: SEQUENCE; Schema: public; Owner: -

CREATE SEQUENCE public.kode_jabatan_id_jabatan_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

-- Name: kode_jabatan_id_jabatan_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -

ALTER SEQUENCE public.kode_jabatan_id_jabatan_seq OWNED BY public.kode_jabatan.id_jabatan;

-- Name: kpi_snapshot; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.kpi_snapshot (
    bulan character varying(7) NOT NULL,
    total_sertifikasi integer DEFAULT 0 NOT NULL,
    aktif integer DEFAULT 0 NOT NULL,
    warning integer DEFAULT 0 NOT NULL,
    expired integer DEFAULT 0 NOT NULL,
    pelatihan_tahun_ini integer DEFAULT 0 NOT NULL,
    total_pegawai integer DEFAULT 0 NOT NULL,
    updated_at timestamp without time zone DEFAULT now()
);

-- Name: log_notifikasi_email; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.log_notifikasi_email (
    id_notifikasi integer NOT NULL,
    id_sertifikasi integer NOT NULL,
    id_pegawai integer NOT NULL,
    email_tujuan character varying(150) NOT NULL,
    cc_tim_perencanaan character varying(150) DEFAULT 'perencanaan.tdc@plnnusantarapower.co.id'::character varying NOT NULL,
    tipe_pengingat public.tipe_pengingat_enum NOT NULL,
    status_kirim public.status_kirim_enum DEFAULT 'PENDING'::public.status_kirim_enum NOT NULL,
    waktu_kirim timestamp without time zone DEFAULT now(),
    pesan_error text,
    periode_key character varying(80)
);

-- Name: log_notifikasi_email_id_notifikasi_seq; Type: SEQUENCE; Schema: public; Owner: -

CREATE SEQUENCE public.log_notifikasi_email_id_notifikasi_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

-- Name: log_notifikasi_email_id_notifikasi_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -

ALTER SEQUENCE public.log_notifikasi_email_id_notifikasi_seq OWNED BY public.log_notifikasi_email.id_notifikasi;

-- Name: login_attempt; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.login_attempt (
    id_attempt integer NOT NULL,
    nid character varying(30) NOT NULL,
    ip character varying(64),
    waktu timestamp without time zone DEFAULT now(),
    sukses smallint DEFAULT '0'::smallint NOT NULL
);

-- Name: login_attempt_id_attempt_seq; Type: SEQUENCE; Schema: public; Owner: -

CREATE SEQUENCE public.login_attempt_id_attempt_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

-- Name: login_attempt_id_attempt_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -

ALTER SEQUENCE public.login_attempt_id_attempt_seq OWNED BY public.login_attempt.id_attempt;

-- Name: master_jenis_sertifikasi; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.master_jenis_sertifikasi (
    id_jenis_sertifikasi integer NOT NULL,
    kode_sertifikasi character varying(50) NOT NULL,
    nama_sertifikasi character varying(200) NOT NULL,
    masa_berlaku_tahun smallint NOT NULL,
    lembaga_penerbit character varying(150),
    kategori_bidang character varying(100),
    created_at timestamp without time zone DEFAULT now(),
    updated_at timestamp without time zone DEFAULT now(),
    CONSTRAINT chk_masa_berlaku CHECK ((masa_berlaku_tahun = ANY (ARRAY[1, 2, 3, 4, 5])))
);

-- Name: master_jenis_sertifikasi_id_jenis_sertifikasi_seq; Type: SEQUENCE; Schema: public; Owner: -

CREATE SEQUENCE public.master_jenis_sertifikasi_id_jenis_sertifikasi_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

-- Name: master_jenis_sertifikasi_id_jenis_sertifikasi_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -

ALTER SEQUENCE public.master_jenis_sertifikasi_id_jenis_sertifikasi_seq OWNED BY public.master_jenis_sertifikasi.id_jenis_sertifikasi;

-- Name: pegawai; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.pegawai (
    id_pegawai integer NOT NULL,
    nid character varying(30) NOT NULL,
    nama_lengkap character varying(150) NOT NULL,
    id_jabatan integer NOT NULL,
    email_korporat character varying(150) NOT NULL,
    unit_kerja character varying(100) NOT NULL,
    status_aktif smallint DEFAULT '1'::smallint NOT NULL,
    created_at timestamp without time zone DEFAULT now(),
    updated_at timestamp without time zone DEFAULT now(),
    deleted_at timestamp without time zone
);

-- Name: pegawai_id_pegawai_seq; Type: SEQUENCE; Schema: public; Owner: -

CREATE SEQUENCE public.pegawai_id_pegawai_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

-- Name: pegawai_id_pegawai_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -

ALTER SEQUENCE public.pegawai_id_pegawai_seq OWNED BY public.pegawai.id_pegawai;

-- Name: pelatihan; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.pelatihan (
    id_pelatihan integer NOT NULL,
    id_pegawai integer NOT NULL,
    judul_pelatihan character varying(200) NOT NULL,
    penyelenggara character varying(150),
    tahun_pelaksanaan integer NOT NULL,
    tgl_mulai date,
    tgl_selesai date,
    file_sertifikat_path character varying(255),
    is_non_expired smallint DEFAULT '1'::smallint NOT NULL,
    created_at timestamp without time zone DEFAULT now(),
    id_dokumen integer
);

-- Name: pelatihan_id_pelatihan_seq; Type: SEQUENCE; Schema: public; Owner: -

CREATE SEQUENCE public.pelatihan_id_pelatihan_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

-- Name: pelatihan_id_pelatihan_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -

ALTER SEQUENCE public.pelatihan_id_pelatihan_seq OWNED BY public.pelatihan.id_pelatihan;

-- Name: riwayat_sertifikasi; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.riwayat_sertifikasi (
    id_riwayat integer NOT NULL,
    id_sertifikasi_asal integer NOT NULL,
    id_pegawai integer NOT NULL,
    id_jenis_sertifikasi integer NOT NULL,
    nomor_sertifikat_lama character varying(100) NOT NULL,
    judul_sertifikasi_lama character varying(200) NOT NULL,
    tahun_sertifikasi_lama integer NOT NULL,
    tgl_terbit_lama date NOT NULL,
    tgl_expired_lama date NOT NULL,
    file_pdf_lama_path character varying(255),
    archived_at timestamp without time zone DEFAULT now(),
    archived_by_user integer,
    id_dokumen integer,
    perpanjangan_ke integer DEFAULT 0 NOT NULL
);

-- Name: riwayat_sertifikasi_id_riwayat_seq; Type: SEQUENCE; Schema: public; Owner: -

CREATE SEQUENCE public.riwayat_sertifikasi_id_riwayat_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

-- Name: riwayat_sertifikasi_id_riwayat_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -

ALTER SEQUENCE public.riwayat_sertifikasi_id_riwayat_seq OWNED BY public.riwayat_sertifikasi.id_riwayat;

-- Name: sertifikasi; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.sertifikasi (
    id_sertifikasi integer NOT NULL,
    id_pegawai integer NOT NULL,
    id_jenis_sertifikasi integer NOT NULL,
    nomor_sertifikat character varying(100) NOT NULL,
    judul_sertifikasi character varying(200) NOT NULL,
    tahun_sertifikasi integer NOT NULL,
    tgl_terbit date NOT NULL,
    tgl_expired date NOT NULL,
    status_masa_berlaku public.status_sertifikasi_enum DEFAULT 'AKTIF'::public.status_sertifikasi_enum NOT NULL,
    file_pdf_path character varying(255),
    created_at timestamp without time zone DEFAULT now(),
    updated_at timestamp without time zone DEFAULT now(),
    id_dokumen integer,
    perpanjangan_ke integer DEFAULT 0 NOT NULL
);

-- Name: sertifikasi_id_sertifikasi_seq; Type: SEQUENCE; Schema: public; Owner: -

CREATE SEQUENCE public.sertifikasi_id_sertifikasi_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

-- Name: sertifikasi_id_sertifikasi_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -

ALTER SEQUENCE public.sertifikasi_id_sertifikasi_seq OWNED BY public.sertifikasi.id_sertifikasi;

-- Name: users; Type: TABLE; Schema: public; Owner: -

CREATE TABLE public.users (
    id_user integer NOT NULL,
    id_pegawai integer NOT NULL,
    username_nid character varying(30) NOT NULL,
    password_hash character varying(255) NOT NULL,
    role public.user_role_enum DEFAULT 'viewer'::public.user_role_enum NOT NULL,
    is_active smallint DEFAULT '1'::smallint NOT NULL,
    last_login timestamp without time zone,
    created_at timestamp without time zone DEFAULT now()
);

-- Name: users_id_user_seq; Type: SEQUENCE; Schema: public; Owner: -

CREATE SEQUENCE public.users_id_user_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;

-- Name: users_id_user_seq; Type: SEQUENCE OWNED BY; Schema: public; Owner: -

ALTER SEQUENCE public.users_id_user_seq OWNED BY public.users.id_user;

-- Name: audit_log id_audit; Type: DEFAULT; Schema: public; Owner: -

ALTER TABLE ONLY public.audit_log ALTER COLUMN id_audit SET DEFAULT nextval('public.audit_log_id_audit_seq'::regclass);

-- Name: dokumen id_dokumen; Type: DEFAULT; Schema: public; Owner: -

ALTER TABLE ONLY public.dokumen ALTER COLUMN id_dokumen SET DEFAULT nextval('public.dokumen_id_dokumen_seq'::regclass);

-- Name: dokumen_pelatihan id_pelatihan; Type: DEFAULT; Schema: public; Owner: -

ALTER TABLE ONLY public.dokumen_pelatihan ALTER COLUMN id_pelatihan SET DEFAULT nextval('public.dokumen_pelatihan_id_pelatihan_seq'::regclass);

-- Name: dokumen_riwayat id_riwayat; Type: DEFAULT; Schema: public; Owner: -

ALTER TABLE ONLY public.dokumen_riwayat ALTER COLUMN id_riwayat SET DEFAULT nextval('public.dokumen_riwayat_id_riwayat_seq'::regclass);

-- Name: dokumen_sertifikasi id_sertifikasi; Type: DEFAULT; Schema: public; Owner: -

ALTER TABLE ONLY public.dokumen_sertifikasi ALTER COLUMN id_sertifikasi SET DEFAULT nextval('public.dokumen_sertifikasi_id_sertifikasi_seq'::regclass);

-- Name: kode_jabatan id_jabatan; Type: DEFAULT; Schema: public; Owner: -

ALTER TABLE ONLY public.kode_jabatan ALTER COLUMN id_jabatan SET DEFAULT nextval('public.kode_jabatan_id_jabatan_seq'::regclass);

-- Name: log_notifikasi_email id_notifikasi; Type: DEFAULT; Schema: public; Owner: -

ALTER TABLE ONLY public.log_notifikasi_email ALTER COLUMN id_notifikasi SET DEFAULT nextval('public.log_notifikasi_email_id_notifikasi_seq'::regclass);

-- Name: login_attempt id_attempt; Type: DEFAULT; Schema: public; Owner: -

ALTER TABLE ONLY public.login_attempt ALTER COLUMN id_attempt SET DEFAULT nextval('public.login_attempt_id_attempt_seq'::regclass);

-- Name: master_jenis_sertifikasi id_jenis_sertifikasi; Type: DEFAULT; Schema: public; Owner: -

ALTER TABLE ONLY public.master_jenis_sertifikasi ALTER COLUMN id_jenis_sertifikasi SET DEFAULT nextval('public.master_jenis_sertifikasi_id_jenis_sertifikasi_seq'::regclass);

-- Name: pegawai id_pegawai; Type: DEFAULT; Schema: public; Owner: -

ALTER TABLE ONLY public.pegawai ALTER COLUMN id_pegawai SET DEFAULT nextval('public.pegawai_id_pegawai_seq'::regclass);

-- Name: pelatihan id_pelatihan; Type: DEFAULT; Schema: public; Owner: -

ALTER TABLE ONLY public.pelatihan ALTER COLUMN id_pelatihan SET DEFAULT nextval('public.pelatihan_id_pelatihan_seq'::regclass);

-- Name: riwayat_sertifikasi id_riwayat; Type: DEFAULT; Schema: public; Owner: -

ALTER TABLE ONLY public.riwayat_sertifikasi ALTER COLUMN id_riwayat SET DEFAULT nextval('public.riwayat_sertifikasi_id_riwayat_seq'::regclass);

-- Name: sertifikasi id_sertifikasi; Type: DEFAULT; Schema: public; Owner: -

ALTER TABLE ONLY public.sertifikasi ALTER COLUMN id_sertifikasi SET DEFAULT nextval('public.sertifikasi_id_sertifikasi_seq'::regclass);

-- Name: users id_user; Type: DEFAULT; Schema: public; Owner: -

ALTER TABLE ONLY public.users ALTER COLUMN id_user SET DEFAULT nextval('public.users_id_user_seq'::regclass);

-- Name: alembic_version alembic_version_pkc; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.alembic_version
    ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num);

-- Name: audit_log audit_log_pkey; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.audit_log
    ADD CONSTRAINT audit_log_pkey PRIMARY KEY (id_audit);

-- Name: dokumen_pelatihan dokumen_pelatihan_pkey; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.dokumen_pelatihan
    ADD CONSTRAINT dokumen_pelatihan_pkey PRIMARY KEY (id_pelatihan);

-- Name: dokumen dokumen_pkey; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.dokumen
    ADD CONSTRAINT dokumen_pkey PRIMARY KEY (id_dokumen);

-- Name: dokumen_riwayat dokumen_riwayat_pkey; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.dokumen_riwayat
    ADD CONSTRAINT dokumen_riwayat_pkey PRIMARY KEY (id_riwayat);

-- Name: dokumen_sertifikasi dokumen_sertifikasi_pkey; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.dokumen_sertifikasi
    ADD CONSTRAINT dokumen_sertifikasi_pkey PRIMARY KEY (id_sertifikasi);

-- Name: kode_jabatan kode_jabatan_pkey; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.kode_jabatan
    ADD CONSTRAINT kode_jabatan_pkey PRIMARY KEY (id_jabatan);

-- Name: kpi_snapshot kpi_snapshot_pkey; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.kpi_snapshot
    ADD CONSTRAINT kpi_snapshot_pkey PRIMARY KEY (bulan);

-- Name: log_notifikasi_email log_notifikasi_email_pkey; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.log_notifikasi_email
    ADD CONSTRAINT log_notifikasi_email_pkey PRIMARY KEY (id_notifikasi);

-- Name: login_attempt login_attempt_pkey; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.login_attempt
    ADD CONSTRAINT login_attempt_pkey PRIMARY KEY (id_attempt);

-- Name: master_jenis_sertifikasi master_jenis_sertifikasi_pkey; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.master_jenis_sertifikasi
    ADD CONSTRAINT master_jenis_sertifikasi_pkey PRIMARY KEY (id_jenis_sertifikasi);

-- Name: pegawai pegawai_pkey; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.pegawai
    ADD CONSTRAINT pegawai_pkey PRIMARY KEY (id_pegawai);

-- Name: pelatihan pelatihan_pkey; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.pelatihan
    ADD CONSTRAINT pelatihan_pkey PRIMARY KEY (id_pelatihan);

-- Name: riwayat_sertifikasi riwayat_sertifikasi_pkey; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.riwayat_sertifikasi
    ADD CONSTRAINT riwayat_sertifikasi_pkey PRIMARY KEY (id_riwayat);

-- Name: sertifikasi sertifikasi_pkey; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.sertifikasi
    ADD CONSTRAINT sertifikasi_pkey PRIMARY KEY (id_sertifikasi);

-- Name: pelatihan uq_pelatihan_anti_duplikat; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.pelatihan
    ADD CONSTRAINT uq_pelatihan_anti_duplikat UNIQUE (id_pegawai, judul_pelatihan, tahun_pelaksanaan);

-- Name: sertifikasi uq_sertifikasi_anti_duplikat; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.sertifikasi
    ADD CONSTRAINT uq_sertifikasi_anti_duplikat UNIQUE (id_pegawai, judul_sertifikasi, tahun_sertifikasi);

-- Name: users users_id_pegawai_key; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_id_pegawai_key UNIQUE (id_pegawai);

-- Name: users users_pkey; Type: CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_pkey PRIMARY KEY (id_user);

-- Name: ix_audit_log_aksi; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_audit_log_aksi ON public.audit_log USING btree (aksi);

-- Name: ix_audit_log_waktu; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_audit_log_waktu ON public.audit_log USING btree (waktu);

-- Name: ix_dokumen_ref; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_dokumen_ref ON public.dokumen USING btree (kategori, ref_id);

-- Name: ix_dokumen_sha256; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_dokumen_sha256 ON public.dokumen USING btree (sha256);

-- Name: ix_kode_jabatan_kode_jabatan; Type: INDEX; Schema: public; Owner: -

CREATE UNIQUE INDEX ix_kode_jabatan_kode_jabatan ON public.kode_jabatan USING btree (kode_jabatan);

-- Name: ix_login_attempt_ip_waktu; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_login_attempt_ip_waktu ON public.login_attempt USING btree (ip, waktu);

-- Name: ix_login_attempt_nid_waktu; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_login_attempt_nid_waktu ON public.login_attempt USING btree (nid, waktu);

-- Name: ix_master_jenis_sertifikasi_kode_sertifikasi; Type: INDEX; Schema: public; Owner: -

CREATE UNIQUE INDEX ix_master_jenis_sertifikasi_kode_sertifikasi ON public.master_jenis_sertifikasi USING btree (kode_sertifikasi);

-- Name: ix_pegawai_deleted_at; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_pegawai_deleted_at ON public.pegawai USING btree (deleted_at);

-- Name: ix_pegawai_email_korporat; Type: INDEX; Schema: public; Owner: -

CREATE UNIQUE INDEX ix_pegawai_email_korporat ON public.pegawai USING btree (email_korporat);

-- Name: ix_pegawai_nid; Type: INDEX; Schema: public; Owner: -

CREATE UNIQUE INDEX ix_pegawai_nid ON public.pegawai USING btree (nid);

-- Name: ix_pelatihan_id_dokumen; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_pelatihan_id_dokumen ON public.pelatihan USING btree (id_dokumen);

-- Name: ix_pelatihan_id_pegawai; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_pelatihan_id_pegawai ON public.pelatihan USING btree (id_pegawai);

-- Name: ix_riwayat_id_dokumen; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_riwayat_id_dokumen ON public.riwayat_sertifikasi USING btree (id_dokumen);

-- Name: ix_riwayat_id_sertifikasi_asal; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_riwayat_id_sertifikasi_asal ON public.riwayat_sertifikasi USING btree (id_sertifikasi_asal);

-- Name: ix_sertifikasi_id_dokumen; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_sertifikasi_id_dokumen ON public.sertifikasi USING btree (id_dokumen);

-- Name: ix_sertifikasi_id_pegawai; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_sertifikasi_id_pegawai ON public.sertifikasi USING btree (id_pegawai);

-- Name: ix_sertifikasi_id_sertifikasi; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_sertifikasi_id_sertifikasi ON public.sertifikasi USING btree (id_sertifikasi);

-- Name: ix_sertifikasi_tgl_expired; Type: INDEX; Schema: public; Owner: -

CREATE INDEX ix_sertifikasi_tgl_expired ON public.sertifikasi USING btree (tgl_expired);

-- Name: ix_users_username_nid; Type: INDEX; Schema: public; Owner: -

CREATE UNIQUE INDEX ix_users_username_nid ON public.users USING btree (username_nid);

-- Name: uq_email_periode; Type: INDEX; Schema: public; Owner: -

CREATE UNIQUE INDEX uq_email_periode ON public.log_notifikasi_email USING btree (id_sertifikasi, tipe_pengingat, periode_key) WHERE ((status_kirim = ANY (ARRAY['SENT'::public.status_kirim_enum, 'PENDING'::public.status_kirim_enum])) AND (periode_key IS NOT NULL));

-- Name: log_notifikasi_email log_notifikasi_email_id_pegawai_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.log_notifikasi_email
    ADD CONSTRAINT log_notifikasi_email_id_pegawai_fkey FOREIGN KEY (id_pegawai) REFERENCES public.pegawai(id_pegawai) ON DELETE CASCADE;

-- Name: log_notifikasi_email log_notifikasi_email_id_sertifikasi_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.log_notifikasi_email
    ADD CONSTRAINT log_notifikasi_email_id_sertifikasi_fkey FOREIGN KEY (id_sertifikasi) REFERENCES public.sertifikasi(id_sertifikasi) ON DELETE CASCADE;

-- Name: pegawai pegawai_id_jabatan_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.pegawai
    ADD CONSTRAINT pegawai_id_jabatan_fkey FOREIGN KEY (id_jabatan) REFERENCES public.kode_jabatan(id_jabatan);

-- Name: pelatihan pelatihan_id_pegawai_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.pelatihan
    ADD CONSTRAINT pelatihan_id_pegawai_fkey FOREIGN KEY (id_pegawai) REFERENCES public.pegawai(id_pegawai) ON DELETE CASCADE;

-- Name: riwayat_sertifikasi riwayat_sertifikasi_id_pegawai_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.riwayat_sertifikasi
    ADD CONSTRAINT riwayat_sertifikasi_id_pegawai_fkey FOREIGN KEY (id_pegawai) REFERENCES public.pegawai(id_pegawai) ON DELETE CASCADE;

-- Name: riwayat_sertifikasi riwayat_sertifikasi_id_sertifikasi_asal_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.riwayat_sertifikasi
    ADD CONSTRAINT riwayat_sertifikasi_id_sertifikasi_asal_fkey FOREIGN KEY (id_sertifikasi_asal) REFERENCES public.sertifikasi(id_sertifikasi) ON DELETE CASCADE;

-- Name: sertifikasi sertifikasi_id_jenis_sertifikasi_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.sertifikasi
    ADD CONSTRAINT sertifikasi_id_jenis_sertifikasi_fkey FOREIGN KEY (id_jenis_sertifikasi) REFERENCES public.master_jenis_sertifikasi(id_jenis_sertifikasi);

-- Name: sertifikasi sertifikasi_id_pegawai_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.sertifikasi
    ADD CONSTRAINT sertifikasi_id_pegawai_fkey FOREIGN KEY (id_pegawai) REFERENCES public.pegawai(id_pegawai) ON DELETE CASCADE;

-- Name: users users_id_pegawai_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -

ALTER TABLE ONLY public.users
    ADD CONSTRAINT users_id_pegawai_fkey FOREIGN KEY (id_pegawai) REFERENCES public.pegawai(id_pegawai) ON DELETE CASCADE;

