# Direktori `services/` — Logika Bisnis, Keamanan, Adapter Enterprise & AI Copilot

Direktori ini menampung seluruh lapisan layanan aplikasi (independen dari transport HTTP FastAPI), kontrak pluggable enterprise adapter seams, layanan AI Copilot, pemrosesan sertifikat/PDF, serta sub-paket [`reservasi/`](./reservasi/__init__.py) dan [`assets/`](./assets/__init__.py).

## 1. Keamanan Inti & Enterprise Adapter Seams

| Berkas | Status | Peran & Simbol Utama |
| :--- | :--- | :--- |
| [`auth_service.py`](./auth_service.py) | `[LOCKED]` | Penerbitan & dekode JWT (`create_access_token`, `decode_access_token`), revokasi JTI (`revoke_token_jti`, `is_token_jti_revoked`), kebijakan password, dan rate limit login. |
| [`rbac_middleware.py`](./rbac_middleware.py) | `[LOCKED]` | Dependensi fail-closed RBAC (`get_current_user`, `require_roles`, `require_permission`, `require_tdc_auth`, `require_reservasi_operator`, `require_reservasi_admin`, `require_reservasi_analytics`) dan penegakan CSRF double-submit cookie (`_enforce_cookie_csrf`). |
| [`crypto_service.py`](./crypto_service.py) | `[LOCKED]` | Enkripsi simetris Fernet at-rest (`encrypt_secret`, `decrypt_secret`, `encrypt_blob`, `decrypt_blob`) serta masking/redaksi PII (`mask_email`, `mask_nid`, `redact_sensitive_dict`). |
| [`audit_service.py`](./audit_service.py) | `[LOCKED]` | Pencatatan audit trail atomik (`record_audit`), query log terindeks (`list_audit`), daftar aktor, dan telemetri. |
| [`state_backend.py`](./state_backend.py) | `[LOCKED]` | Kontrak `StateBackend` (`DatabaseStateBackend`, `RedisStateBackend`, `get_state_backend`) untuk JTI revocation, rate limit atomik, WS ticket, dan HitL token lintas worker. |
| [`storage_backend.py`](./storage_backend.py) | `[LOCKED]` | Kontrak `DocumentStorageAdapter` (`DatabaseByteaStorageAdapter`, `LocalFilesystemStorageAdapter`, `S3CompatibleStorageAdapter`, `get_storage_backend`). |
| [`task_queue_backend.py`](./task_queue_backend.py) | `[LOCKED]` | Kontrak `TaskQueueAdapter` (`InlineBackgroundTaskAdapter`, `RedisWorkerQueueAdapter`, `CircuitBreaker`, `get_job_status`) untuk job berat terpantau di `/api/jobs/{job_id}`. |
| [`upload_security.py`](./upload_security.py) | `[LOCKED]` | Streaming cap `413`, validasi magic bytes PDF/gambar, proteksi XLSX zip-bomb, guard MediaBox PyMuPDF, dan Pillow decode verification. |
| [`export_security.py`](./export_security.py) | `[LOCKED]` | Sanitasi formula sel spreadsheet (`sanitize_spreadsheet_cell`), `make_write_only_cell`, dan header `Content-Disposition` aman. |
| [`dokumen_service.py`](./dokumen_service.py) | `[LOCKED]` | Manajemen dokumen PDF berversi, kompresi `optimize_pdf`, dan batch loader `read_dokumen_batch` bebas N+1. |
| [`ftp_catalog_service.py`](./ftp_catalog_service.py) | `[LOCKED]` | Kontrak `FtpCatalogRepository` & `InProcessFtpCatalogRepository` untuk indeks pencarian arsip Synology FTP. |
| [`ttl_cache.py`](./ttl_cache.py) | Aktif | Utilitas cache TTL in-process berbatas ukuran. |

## 2. AI Copilot, Backup, Restore & Reset

| Berkas | Peran & Simbol Utama |
| :--- | :--- |
| [`ai_copilot_service.py`](./ai_copilot_service.py) | Orkestrator LLM multi-provider (Gemini / Omniroute), resolusi prioritas `BYOK -> Database Fernet -> Env` (`resolve_ai_config`), kuota, klasifikasi intent, dan circuit breaker. |
| [`ai_tools_registry.py`](./ai_tools_registry.py) | Registri 20 tool internal dengan gate kapabilitas RBAC 4-tier (`resolve_copilot_caps`, `get_allowed_tools`, `execute_tool_call`, `execute_confirmed_action`). |
| [`restore_service.py`](./restore_service.py) | Mesin Controlled Database Restore 8 lapis (`decompress_gzip_safely`, `preview_restore`, `execute_restore`) untuk snapshot Monitoring dan Reservasi. |
| [`backup_monitoring_service.py`](./backup_monitoring_service.py) | Pembuatan, daftar, resolusi path, dan penghapusan snapshot backup Monitoring. |
| [`reset_service.py`](./reset_service.py) | Layanan zona uji reset data dan pemulihan baseline demo (terkunci flag `ALLOW_DATA_RESET`). |

## 3. Domain Monitoring Sertifikasi & Pelatihan

| Berkas | Peran & Simbol Utama |
| :--- | :--- |
| [`sertifikasi_service.py`](./sertifikasi_service.py) | Kalkulasi masa berlaku 3/5 tahun & always-active (`calculate_expiry_and_status`), CRUD sertifikasi, riwayat ACID, pelatihan, dan query paginasi. |
| [`sertifikat_eksternal_service.py`](./sertifikat_eksternal_service.py) | Generator PDF sertifikat 15 layer (`generate_certificate_pdf`), Studio layout v2 (`_sanitize_layout_config`), kompresi HD TTD `<= 45 KB` (`_process_and_compress_signature`, `_encode_compact_hd_signature_png`), template `.xlsx`, dan verifikasi token QR. |
| [`import_service.py`](./import_service.py) | Parser impor massal Excel SDM, sertifikasi internal/eksternal, level SKP 1-9, dan dry-run preview. |
| [`ellipse_sync_service.py`](./ellipse_sync_service.py) | Sinkronisasi data master pegawai dari dump Ellipse / Google Sheet CSV (`sync_ellipse_master_sdm`, `sync_ellipse_from_google_sheet`). |
| [`bulk_audit_service.py`](./bulk_audit_service.py) | Parser teks WhatsApp/Excel untuk audit massal peserta pelatihan, laporan highlight, dan ZIP koreksi. |
| [`email_service.py`](./email_service.py) | Adapter transport email (`SmtpEmailTransportAdapter`, `GoogleOAuthEmailTransportAdapter`, `MsGraphEmailTransportAdapter`), pemindai pengingat H-60/H-30/H-7, dan CC tim perencanaan TDC. |
| [`file_ingest_service.py`](./file_ingest_service.py) | Standardisasi penamaan dan penyimpanan unggahan PDF tunggal. |
| [`pdf_storage_service.py`](./pdf_storage_service.py) | Pembentukan dan parsing nama berkas PDF terstandar untuk unduhan. |

## 4. Sub-Direktori `services/reservasi/` & `services/assets/`

| Berkas | Status | Peran & Simbol Utama |
| :--- | :--- | :--- |
| [`reservasi/realtime.py`](./reservasi/realtime.py) | `[LOCKED]` | Broker WebSocket (`RealtimeBroker`, `InMemoryBroker`, `RedisPubSubBroker`, `RealtimeManager`, `broadcast_event`) dengan pembersihan saat shutdown. |
| [`reservasi/presensi_service.py`](./reservasi/presensi_service.py) | Aktif | Gate hari-H WIB (`evaluate_presensi_gate`), resolusi URL presensi lokal vs produksi (`get_presensi_url`), kompresi foto EXIF-strip, sanitasi PNG TTD, dan ZIP handoff. |
| [`reservasi/presensi_pdf_service.py`](./reservasi/presensi_pdf_service.py) | Aktif | Generator PDF Daftar Hadir resmi berbasis PyMuPDF (`generate_daftar_hadir_pdf_bytes`) dengan auto-fit dan paginasi `> 15` baris. |
| [`reservasi/bridge_service.py`](./reservasi/bridge_service.py) | Aktif | Jembatan autofill pegawai Monitoring dan sinkronisasi jadwal pelatihan mingguan ke agenda ruangan (`sync_jadwal_mingguan_to_agenda`). |
| [`reservasi/email_service.py`](./reservasi/email_service.py) | Aktif | Pengiriman notifikasi reservasi dengan validasi target relay (`validate_smtp_target`) dan routing penerima. |
| [`reservasi/google_oauth_email.py`](./reservasi/google_oauth_email.py) | Aktif | Alur OAuth 2.0 Gmail API (konfigurasi terenkripsi Fernet, state CSRF, dan manajemen token). |
| [`reservasi/media_helper.py`](./reservasi/media_helper.py) | Aktif | Optimasi dan penyimpanan media gambar ruangan/slideshow (`optimize_uploaded_image`, `save_uploaded_media`). |
| [`reservasi/room_meta.py`](./reservasi/room_meta.py) | Aktif | Normalisasi warna heksadesimal kalender, lantai, dan metadata standar ruangan (`infer_room_defaults`, `serialize_room`). |
| [`assets/__init__.py`](./assets/__init__.py) | Aktif | Aset statis backend: [`assets/certificate_template_base.jpg`](./assets/certificate_template_base.jpg) dan aset kop/ttd Daftar Hadir di `services/assets/daftar_hadir/` (`image1.png`, `image2.jpeg`, `image3.png`). |
| [`assets/template_embedded.py`](./assets/template_embedded.py) | Auto-generated | **WAJIB SKIP:** base64 JPEG auto-generated dari [`scripts/generate_embedded_template.py`](../scripts/generate_embedded_template.py); jangan diedit manual. |
