# Direktori `frontend_tdc_public/` — Aset Portal Reservasi, AI Copilot & Presensi

Direktori ini di-mount pada rute `/assets` (`frontend_tdc_public/assets`) serta menyediakan berkas root [`favicon.ico`](./favicon.ico) dan [`robots.txt`](./robots.txt). Isinya terbagi tegas menjadi **kode sumber milik tim**, **22 berkas vendor/SRI/stub yang wajib di-skip**, dan **aset biner statis**.

---

## 1. Kode Sumber Milik Tim (6 Berkas — Boleh Diubah & Dianotasi)

| Berkas | Peran Utama |
| :--- | :--- |
| [`assets/css/styles.css`](./assets/css/styles.css) | Stylesheet kustom Portal Reservasi TDC dan Control Room Dashboard. |
| [`assets/css/tdc_copilot.css`](./assets/css/tdc_copilot.css) | Stylesheet widget asisten AI Copilot (zero CSS gradient). |
| [`assets/js/main.js`](./assets/js/main.js) | Helper lifecycle portal reservasi (mis. pembersihan preloader BFCache `pageshow`). |
| [`assets/js/presensi-theme-init.js`](./assets/js/presensi-theme-init.js) | Inisialisasi tema terang/gelap awal pada halaman `/presensi/{token}` tanpa inline script. |
| [`assets/js/presensi.js`](./assets/js/presensi.js) | Logika form presensi QR (split field internal/eksternal, kamera `getUserMedia`, kompresi foto klien, Signature Pad). |
| [`assets/js/tdc_copilot.js`](./assets/js/tdc_copilot.js) | Widget chat AI Copilot lintas portal, manajemen BYOK `sessionStorage`, render Markdown, dan konfirmasi HitL. |

---

## 2. 22 Berkas Vendor, SRI & Stub (WAJIB SKIP 100% — DILARANG DIUBAH)

Jangan mengedit, memformat ulang, atau menyisipkan komentar pada 22 berkas berikut untuk menjaga kompatibilitas library pihak ketiga dan integritas hash SRI SHA-384 (seperti `xlsx.full.min.js` yang dirujuk oleh [`../public/js/utils/xlsx_loader.js`](../public/js/utils/xlsx_loader.js)):

1. [`assets/css/materialdesignicons.min.css`](./assets/css/materialdesignicons.min.css)
2. [`assets/css/vuetify.min.css`](./assets/css/vuetify.min.css)
3. [`assets/images/index.html`](./assets/images/index.html) (stub `403 Directory access is forbidden`)
4. [`assets/js/Chart.min.js`](./assets/js/Chart.min.js)
5. [`assets/js/axios.min.js`](./assets/js/axios.min.js)
6. [`assets/js/dayjs-locale-id.js`](./assets/js/dayjs-locale-id.js)
7. [`assets/js/dayjs.min.js`](./assets/js/dayjs.min.js)
8. [`assets/js/vue-chartjs.min.js`](./assets/js/vue-chartjs.min.js)
9. [`assets/js/vue.min.js`](./assets/js/vue.min.js)
10. [`assets/js/vuetify.min.js`](./assets/js/vuetify.min.js)
11. [`assets/vendor/fonts.css`](./assets/vendor/fonts.css) (definisi `@font-face` lokal air-gap)
12. [`assets/vendor/fonts/familjen-grotesk-500.woff2`](./assets/vendor/fonts/familjen-grotesk-500.woff2)
13. [`assets/vendor/fonts/ibm-plex-mono-400.woff2`](./assets/vendor/fonts/ibm-plex-mono-400.woff2)
14. [`assets/vendor/fonts/ibm-plex-mono-500.woff2`](./assets/vendor/fonts/ibm-plex-mono-500.woff2)
15. [`assets/vendor/fonts/ibm-plex-mono-600.woff2`](./assets/vendor/fonts/ibm-plex-mono-600.woff2)
16. [`assets/vendor/fonts/ibm-plex-sans-400.woff2`](./assets/vendor/fonts/ibm-plex-sans-400.woff2)
17. [`assets/vendor/fonts/jetbrains-mono-400.woff2`](./assets/vendor/fonts/jetbrains-mono-400.woff2)
18. [`assets/vendor/jspdf.umd.min.js`](./assets/vendor/jspdf.umd.min.js)
19. [`assets/vendor/pdf.min.js`](./assets/vendor/pdf.min.js)
20. [`assets/vendor/pdf.worker.min.js`](./assets/vendor/pdf.worker.min.js)
21. [`assets/vendor/purify.min.js`](./assets/vendor/purify.min.js) (`DOMPurify` lokal untuk sanitasi HTML CMS/v-html)
22. [`assets/vendor/xlsx.full.min.js`](./assets/vendor/xlsx.full.min.js) (SheetJS lokal dengan hash SRI SHA-384)

---

## 3. Aset Biner & Gambar Statis (WAJIB SKIP)

- Font ikon: [`assets/fonts/materialdesignicons-webfont.woff2`](./assets/fonts/materialdesignicons-webfont.woff2) dan [`favicon.ico`](./favicon.ico).
- Logo & brosur: [`assets/images/tdc_logo.png`](./assets/images/tdc_logo.png) (**dilarang dihapus** — dipakai oleh generator QR sertifikat di [`../services/sertifikat_eksternal_service.py`](../services/sertifikat_eksternal_service.py)), [`assets/images/pln_logo.png`](./assets/images/pln_logo.png), [`assets/images/default.png`](./assets/images/default.png), [`assets/images/tdc_about_brochure.jpg`](./assets/images/tdc_about_brochure.jpg), [`assets/images/tdc_contact_brochure.jpg`](./assets/images/tdc_contact_brochure.jpg), serta 4 gambar `assets/images/carousels/` dan 7 logo `assets/images/partners/`.
