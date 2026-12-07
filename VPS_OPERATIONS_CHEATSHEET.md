# Cheat Sheet Operasional VPS — Monitoring & Reservasi TDC PLN NPS

Target VPS: `tdc@103.157.97.105`  
Direktori Project di VPS: `~/pln-nps-monitoring-tdc`

---

## 1. Masuk SSH & Cek Kondisi Server

```bash
# Dari terminal laptop:
ssh tdc@103.157.97.105

# Di dalam VPS:
cd ~/pln-nps-monitoring-tdc
docker compose ps                   # status container (db, app, nginx)
free -h                             # pemakaian RAM & swap
df -h /                             # sisa disk VPS
curl -s http://127.0.0.1/readyz     # cek kesehatan app + database
```

---

## 2. Kontrol Container & Pantau Log

```bash
docker compose logs -f app          # log aplikasi live (Ctrl+C untuk keluar)
docker compose logs -f nginx        # log akses & error Nginx
docker compose logs -f db           # log PostgreSQL

docker compose restart app          # restart container app saja
docker compose up -d --force-recreate app   # terapkan perubahan .env.docker
docker compose down                 # matikan semua container (data DB aman di volume)
docker compose up -d                # nyalakan ulang semua container
```

---

## 3. Update Aplikasi Setelah Perubahan Kode

Setelah `git push` dari laptop, jalankan di VPS:

```bash
cd ~/pln-nps-monitoring-tdc
git pull
docker compose build app
docker compose run --rm app alembic upgrade head
docker compose up -d
```

---

## 4. Manajemen Akun User (`manage_users.py`)

```bash
# Lihat semua akun (read-only):
docker compose exec app python manage_users.py list

# Tambah / ubah akun (override APP_ENV=development khusus untuk 1 perintah ini):
docker compose exec -e APP_ENV=development app python manage_users.py set-password <NID>
docker compose exec -e APP_ENV=development app python manage_users.py create <NID> <role>
docker compose exec -e APP_ENV=development app python manage_users.py deactivate <NID>
docker compose exec -e APP_ENV=development app python manage_users.py activate <NID>
```

Role yang tersedia: `admin`, `staff`, `manajemen`, `viewer`.

---

## 5. Backup & Restore Database PostgreSQL

```bash
# Buat folder backup di luar repo:
mkdir -p ~/backups

# Backup DB ke file SQL:
docker compose exec -T db pg_dump -U tdc tdc_db > ~/backups/tdc_$(date +%F_%H%M).sql

# Download file backup dari VPS ke laptop (jalankan di terminal laptop):
scp tdc@103.157.97.105:~/backups/tdc_YYYY-MM-DD_HHMM.sql ~/Downloads/

# Restore DB dari file backup (jalankan di VPS):
docker compose exec -T db psql -U tdc -d tdc_db < ~/backups/nama_file.sql
```

---

## 6. Bersih-Bersih Disk Docker

```bash
docker system df                    # cek pemakaian disk oleh Docker
docker image prune -f               # hapus image lama/dangling yang tidak terpakai
docker builder prune -f             # hapus cache build lama
```

> **PERINGATAN:** Jangan pernah jalankan `docker compose down -v` atau `docker volume prune` di VPS produksi karena akan menghapus volume database PostgreSQL (`pg_data`).

---

## 7. Environment `/dev` (`http://103.157.97.105/dev`)

Folder di VPS: `~/pln-nps-monitoring-tdc-dev` (branch `dev`, memakai `docker-compose.dev.yml` + database terpisah `pg_data_dev`).

```bash
# Update & rebuild stack /dev:
cd ~/pln-nps-monitoring-tdc-dev
git pull origin dev
docker compose -f docker-compose.dev.yml build app-dev
docker compose -f docker-compose.dev.yml run --rm app-dev alembic upgrade head
docker compose -f docker-compose.dev.yml up -d

# Cek log /dev:
docker compose -f docker-compose.dev.yml logs -f app-dev
```

