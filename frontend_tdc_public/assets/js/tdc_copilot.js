/* ============================================================================
 * KATEGORI        : FRONTEND - AI COPILOT (WIDGET CHAT & AGENT)
 * FUNGSI          : Widget asisten AI lintas-portal (/, /dashboard, /monitoring),
 *                   BYOK sessionStorage, riwayat lokal per akun, Markdown, & konfirmasi HitL.
 * CARI            : [CARI: widget AI copilot, BYOK AI, konfirmasi agent HitL, chat AI, tdc_copilot]
 * TITIK UBAH UTAMA: buildHeaders, renderMarkdown, buildConfirmCard, submitChat, executeUiAction, window.TdcCopilot
 * ============================================================================ */

/* TDC Copilot (Dual-Mode Chat + Agent) — Frontend Widget & BYOK Adapter */
/* Portals: / (reservasi), /dashboard (control room), /monitoring (sertifikat) */
/* Strict security: zero inline handler, strict HTML escaping in Markdown */
(function () {
    'use strict';

    if (window.__TDC_COPILOT_MOUNTED__) return;
    window.__TDC_COPILOT_MOUNTED__ = true;

    const STORAGE_KEYS = {
        provider: 'tdc_ai_provider',
        model: 'tdc_ai_model',
        apiKey: 'tdc_ai_api_key',
        baseUrl: 'tdc_ai_base_url',
        mode: 'tdc_ai_mode',
        open: 'tdc_ai_open',
        winGeo: 'tdc_ai_window_geo',
        chatPrefix: 'tdc_ai_chat_v1:',
    };

    const MAX_UI_HISTORY = 8;
    const MAX_PERSIST_MESSAGES = 24;
    const HITL_TTL_MS = 270000;

    const QUICK_PROMPTS = {
        reservasi: [
            'Bagaimana cara mengajukan reservasi manual?',
            'Ruangan mana yang kosong besok jam 09:00-12:00?',
            'Buatkan draft reservasi Ruang 301 besok jam 09:00-12:00',
        ],
        dashboard: [
            'Berapa reservasi pending dan ringkasan KPI bulan ini?',
            'Buka tab Persetujuan & Antrean di Control Room',
            'Cek antrean pending lalu tawarkan aksi persetujuan',
        ],
        monitoring: {
            guest: [
                'Bagaimana cara login ke Portal Monitoring Sertifikat?',
                'Apa perbedaan sertifikat internal pegawai dan eksternal?',
                'Buka halaman login Portal Monitoring Sertifikat',
            ],
            viewer: [
                'Bagaimana status seluruh sertifikat aktif saya saat ini?',
                'Daftar pelatihan saya dan masa berlaku sertifikat terdekat',
                'Buka halaman Daftar Sertifikat Saya',
            ],
            privileged: [
                'Rekap KPI sertifikat kritis (<30 hari) dan expired saat ini',
                'Pegawai atau unit mana yang perlu perpanjangan sertifikat?',
                'Buka daftar sertifikasi internal dengan status kritis',
            ],
        },
    };

    function getBasePath() {
        try {
            const raw = window.__BASE_PATH__ || document.querySelector('meta[name="tdc-base-path"]')?.getAttribute('content') || '';
            const cleaned = String(raw).trim().replace(/\/+$/, '');
            if (!cleaned || cleaned === '/' || cleaned === '__BASE_PATH__') return '';
            return cleaned.startsWith('/') ? cleaned : '/' + cleaned;
        } catch (_e) {
            return '';
        }
    }

    function apiPath(path) {
        const p = String(path || '');
        if (!p.startsWith('/')) return p;
        const bp = getBasePath();
        if (!bp || p === bp || p.startsWith(bp + '/')) return p;
        return bp + p;
    }

    function detectPortal() {
        const bp = getBasePath();
        let p = (window.location.pathname || '/').toLowerCase();
        if (bp && p.startsWith(bp.toLowerCase())) {
            p = p.slice(bp.length) || '/';
        }
        if (p.startsWith('/dashboard')) return 'dashboard';
        if (p.startsWith('/monitoring')) return 'monitoring';
        return 'reservasi';
    }

    function getCsrfToken() {
        try {
            const m = document.cookie.match(/(?:^|;\s*)pln_csrf_token=([^;]+)/);
            return m ? decodeURIComponent(m[1]) : '';
        } catch (_e) {
            return '';
        }
    }

    // Bersihkan JWT & BYOK key dari localStorage agar aman dari risiko eksfiltrasi XSS
    try {
        localStorage.removeItem('pln_tdc_token');
        localStorage.removeItem('access_token');
        const legacyKey = localStorage.getItem(STORAGE_KEYS.apiKey);
        if (legacyKey && !sessionStorage.getItem(STORAGE_KEYS.apiKey)) {
            sessionStorage.setItem(STORAGE_KEYS.apiKey, legacyKey);
        }
        localStorage.removeItem(STORAGE_KEYS.apiKey);
    } catch (_e) { /* noop */ }

    // Baca preferensi provider/model dari localStorage dan API key sesi dari sessionStorage
    function getByokPrefs() {
        let keyVal = '';
        try { keyVal = (sessionStorage.getItem(STORAGE_KEYS.apiKey) || '').trim(); } catch (_e) { keyVal = ''; }
        return {
            provider: (localStorage.getItem(STORAGE_KEYS.provider) || '').trim(),
            model: (localStorage.getItem(STORAGE_KEYS.model) || '').trim(),
            apiKey: keyVal,
            baseUrl: (localStorage.getItem(STORAGE_KEYS.baseUrl) || '').trim(),
        };
    }

    // Bangun header request termasuk X-CSRF-Token dan header BYOK saat API key diisi
    function buildHeaders(includeJson) {
        const h = {};
        if (includeJson) {
            h['Content-Type'] = 'application/json';
            const csrf = getCsrfToken();
            if (csrf) h['X-CSRF-Token'] = csrf;
        }
        const prefs = getByokPrefs();
        // Hanya kirim header provider/model klien bila pengguna aktif memakai BYOK key pribadi
        if (prefs.apiKey) {
            h['X-AI-Api-Key'] = prefs.apiKey;
            if (prefs.provider) h['X-AI-Provider'] = prefs.provider;
            if (prefs.model) h['X-AI-Model'] = prefs.model;
            if (prefs.baseUrl) h['X-AI-Base-URL'] = prefs.baseUrl;
        }
        return h;
    }

    function detectIsDark() {
        const dt = document.documentElement.getAttribute('data-theme');
        if (dt === 'dark') return true;
        if (dt === 'light') return false;
        if (document.body && document.body.classList.contains('theme--dark')) return true;
        if (document.querySelector('.v-application.theme--dark')) return true;
        const stored = localStorage.getItem('dark_theme');
        if (stored !== null) return stored === 'true';
        return localStorage.getItem('pln_theme') === 'dark';
    }

    function escapeHtml(str) {
        return String(str || '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function formatInlineMarkdown(escapedLine) {
        return escapedLine
            .replace(/`([^`\n]+)`/g, '<code>$1</code>')
            .replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>')
            .replace(/\*([^*\n]+)\*/g, '<em>$1</em>');
    }

    function isTableSeparator(line) {
        const t = line.trim();
        return /^\|?(\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?$/.test(t);
    }

    function splitTableRow(line) {
        let t = line.trim();
        if (t.startsWith('|')) t = t.slice(1);
        if (t.endsWith('|')) t = t.slice(0, -1);
        return t.split('|').map((c) => formatInlineMarkdown(c.trim()));
    }

    // Render Markdown respons AI secara aman (escape HTML penuh sebelum format tag)
    function renderMarkdown(rawText) {
        const escaped = escapeHtml(rawText || '');
        const codeBlocks = [];
        const withPlaceholders = escaped.replace(/```(?:[\w-]+)?\n([\s\S]*?)```/g, function (_m, code) {
            const idx = codeBlocks.length;
            codeBlocks.push('<pre><code>' + code.trimEnd() + '</code></pre>');
            return '\n@@CODEBLOCK_' + idx + '@@\n';
        });

        const lines = withPlaceholders.split('\n');
        const out = [];
        let i = 0;

        while (i < lines.length) {
            const rawLine = lines[i];
            const trimmed = rawLine.trim();

            if (!trimmed) {
                i++;
                continue;
            }

            if (/^@@CODEBLOCK_\d+@@$/.test(trimmed)) {
                const idx = parseInt(trimmed.replace(/\D/g, ''), 10);
                out.push(codeBlocks[idx] || '');
                i++;
                continue;
            }

            // Markdown table
            if (trimmed.includes('|') && i + 1 < lines.length && isTableSeparator(lines[i + 1])) {
                const headers = splitTableRow(rawLine);
                i += 2;
                const rows = [];
                while (i < lines.length && lines[i].trim().includes('|') && !isTableSeparator(lines[i])) {
                    rows.push(splitTableRow(lines[i]));
                    i++;
                }
                let html = '<div class="tdc-ai-table-wrap"><table class="tdc-ai-table"><thead><tr>';
                headers.forEach((h) => { html += '<th>' + h + '</th>'; });
                html += '</tr></thead><tbody>';
                rows.forEach((cols) => {
                    html += '<tr>';
                    for (let c = 0; c < headers.length; c++) {
                        html += '<td>' + (cols[c] !== undefined ? cols[c] : '') + '</td>';
                    }
                    html += '</tr>';
                });
                html += '</tbody></table></div>';
                out.push(html);
                continue;
            }

            // Headings
            const hMatch = trimmed.match(/^(#{1,4})\s+(.+)$/);
            if (hMatch) {
                const level = hMatch[1].length <= 2 ? 'h3' : 'h4';
                out.push('<' + level + '>' + formatInlineMarkdown(hMatch[2]) + '</' + level + '>');
                i++;
                continue;
            }

            // Bullet list
            if (/^[-*•]\s+/.test(trimmed)) {
                out.push('<ul>');
                while (i < lines.length && /^[-*•]\s+/.test(lines[i].trim())) {
                    const item = lines[i].trim().replace(/^[-*•]\s+/, '');
                    out.push('<li>' + formatInlineMarkdown(item) + '</li>');
                    i++;
                }
                out.push('</ul>');
                continue;
            }

            // Ordered list
            if (/^\d+\.\s+/.test(trimmed)) {
                out.push('<ol>');
                while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
                    const item = lines[i].trim().replace(/^\d+\.\s+/, '');
                    out.push('<li>' + formatInlineMarkdown(item) + '</li>');
                    i++;
                }
                out.push('</ol>');
                continue;
            }

            // Paragraph
            const pLines = [];
            while (
                i < lines.length &&
                lines[i].trim() &&
                !lines[i].trim().match(/^(#{1,4}\s+|[-*•]\s+|\d+\.\s+|@@CODEBLOCK_\d+@@$)/) &&
                !(lines[i].trim().includes('|') && i + 1 < lines.length && isTableSeparator(lines[i + 1]))
            ) {
                pLines.push(formatInlineMarkdown(lines[i].trim()));
                i++;
            }
            if (pLines.length) {
                out.push('<p>' + pLines.join('<br>') + '</p>');
            }
        }

        return '<div class="tdc-cop-md">' + out.join('') + '</div>';
    }

    function createEl(tag, cls, text) {
        const el = document.createElement(tag);
        if (cls) el.className = cls;
        if (text !== undefined && text !== null) el.textContent = String(text);
        return el;
    }

    function svgIcon(pathD, size) {
        const ns = 'http://www.w3.org/2000/svg';
        const svg = document.createElementNS(ns, 'svg');
        svg.setAttribute('width', String(size || 16));
        svg.setAttribute('height', String(size || 16));
        svg.setAttribute('viewBox', '0 0 24 24');
        svg.setAttribute('fill', 'none');
        svg.setAttribute('stroke', 'currentColor');
        svg.setAttribute('stroke-width', '2');
        svg.setAttribute('stroke-linecap', 'round');
        svg.setAttribute('stroke-linejoin', 'round');
        svg.setAttribute('aria-hidden', 'true');
        const paths = Array.isArray(pathD) ? pathD : [pathD];
        paths.forEach((d) => {
            const p = document.createElementNS(ns, 'path');
            p.setAttribute('d', d);
            svg.appendChild(p);
        });
        return svg;
    }

    const state = {
        portal: detectPortal(),
        isOpen: false,
        expanded: false,
        showSettings: false,
        mode: 'auto',
        loading: false,
        abortController: null,
        status: null,
        messages: [],
        winGeo: null,
        restoreGeo: null,
        activeUserKey: 'guest',
        lastAuthUserKey: '',
    };

    try {
        const rawGeo = localStorage.getItem(STORAGE_KEYS.winGeo);
        if (rawGeo) {
            const parsed = JSON.parse(rawGeo);
            if (parsed && typeof parsed === 'object') {
                state.winGeo = parsed.geo || null;
                state.restoreGeo = parsed.restoreGeo || null;
                state.expanded = !!parsed.expanded;
            }
        }
    } catch (_e) {
        state.winGeo = null;
    }

    // Build DOM skeleton cleanly
    const root = createEl('div');
    root.id = 'tdc-copilot-root';
    root.setAttribute('data-cop-theme', detectIsDark() ? 'dark' : 'light');

    // Trigger FAB (Simbol Avatar AI tunggal tanpa label teks)
    const fab = createEl('button', 'tdc-cop-fab tdc-cop-fab--symbol');
    fab.type = 'button';
    fab.id = 'tdc-copilot-fab';
    fab.setAttribute('aria-label', 'Buka Asisten AI');
    fab.setAttribute('title', 'TDC Copilot AI');
    fab.setAttribute('aria-expanded', 'false');
    const fabDot = createEl('span', 'tdc-cop-fab-dot');
    const fabAvatar = createEl('span', 'tdc-cop-fab-avatar');
    // AI Robot/Person Avatar SVG Icon
    fabAvatar.innerHTML = `<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="display:block;"><rect x="4" y="8" width="16" height="12" rx="3.5"></rect><circle cx="9" cy="13" r="1.5" fill="currentColor"></circle><circle cx="15" cy="13" r="1.5" fill="currentColor"></circle><path d="M10 17h4"></path><path d="M12 4v4"></path><circle cx="12" cy="3" r="1.2" fill="currentColor"></circle><path d="M2 14h2"></path><path d="M20 14h2"></path></svg>`;
    fab.appendChild(fabDot);
    fab.appendChild(fabAvatar);

    // Main Panel (Draggable, Multi-Edge Resizable, Expandable, Minimize-to-FAB)
    const panel = createEl('section', 'tdc-cop-panel');
    panel.id = 'tdc-copilot-panel';
    panel.setAttribute('role', 'dialog');
    panel.setAttribute('aria-modal', 'false');
    panel.setAttribute('aria-label', 'TDC Copilot Dual-Mode Assistant');
    panel.hidden = true;

    ['n', 's', 'e', 'w', 'nw', 'ne', 'sw', 'se'].forEach((dir) => {
        const handle = createEl('div', 'tdc-cop-resizer tdc-cop-resizer-' + dir);
        handle.setAttribute('data-resize-dir', dir);
        handle.setAttribute('aria-hidden', 'true');
        panel.appendChild(handle);
    });

    // Header
    const header = createEl('header', 'tdc-cop-header');
    header.title = 'Seret untuk memindahkan jendela • Klik ganda untuk perbesar';
    const headerTop = createEl('div', 'tdc-cop-header-top');

    const brand = createEl('div', 'tdc-cop-brand');
    const dragDots = createEl('span', 'tdc-cop-drag-dots');
    dragDots.setAttribute('aria-hidden', 'true');
    dragDots.appendChild(svgIcon(['M9 5h.01', 'M9 12h.01', 'M9 19h.01', 'M15 5h.01', 'M15 12h.01', 'M15 19h.01'], 14));
    const logoBox = createEl('div', 'tdc-cop-logo');
    logoBox.innerHTML = `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="display:block;"><rect x="4" y="8" width="16" height="12" rx="3"></rect><circle cx="9" cy="13" r="1.5" fill="currentColor"></circle><circle cx="15" cy="13" r="1.5" fill="currentColor"></circle><path d="M10 17h4"></path><path d="M12 4v4"></path><circle cx="12" cy="3" r="1" fill="currentColor"></circle><path d="M2 14h2"></path><path d="M20 14h2"></path></svg>`;
    const titleWrap = createEl('div', 'tdc-cop-title-wrap');
    const titleEl = createEl('div', 'tdc-cop-title', 'TDC Copilot AI');
    const tierRow = createEl('div', 'tdc-cop-tier-pill');
    const tierTag = createEl('span', 'tdc-cop-tier-tag', 'Guest');
    tierTag.id = 'tdc-cop-tier-tag';
    const tierUser = createEl('span', '', 'Memuat peran...');
    tierUser.id = 'tdc-cop-user-label';
    tierRow.appendChild(tierTag);
    tierRow.appendChild(tierUser);
    titleWrap.appendChild(titleEl);
    titleWrap.appendChild(tierRow);
    brand.appendChild(dragDots);
    brand.appendChild(logoBox);
    brand.appendChild(titleWrap);

    const headerActions = createEl('div', 'tdc-cop-header-actions');
    const btnSettings = createEl('button', 'tdc-cop-icon-btn');
    btnSettings.type = 'button';
    btnSettings.id = 'tdc-cop-btn-settings';
    btnSettings.title = 'Pengaturan Provider & BYOK API Key';
    btnSettings.setAttribute('aria-label', 'Pengaturan Provider dan API Key');
    btnSettings.appendChild(svgIcon([
        'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
        'M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z'
    ], 15));

    const btnClear = createEl('button', 'tdc-cop-icon-btn');
    btnClear.type = 'button';
    btnClear.id = 'tdc-cop-btn-clear';
    btnClear.title = 'Bersihkan Percakapan';
    btnClear.setAttribute('aria-label', 'Bersihkan Percakapan');
    btnClear.appendChild(svgIcon(['M3 6h18', 'M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6', 'M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2'], 15));

    const btnExpand = createEl('button', 'tdc-cop-icon-btn');
    btnExpand.type = 'button';
    btnExpand.id = 'tdc-cop-btn-expand';
    btnExpand.title = 'Perbesar / Kembalikan Ukuran Jendela';
    btnExpand.setAttribute('aria-label', 'Perbesar atau kembalikan ukuran jendela');
    btnExpand.appendChild(svgIcon(['M15 3h6v6', 'M9 21H3v-6', 'M21 3l-7 7', 'M3 21l7-7'], 14));

    const btnMinimize = createEl('button', 'tdc-cop-icon-btn');
    btnMinimize.type = 'button';
    btnMinimize.id = 'tdc-cop-btn-minimize';
    btnMinimize.title = 'Perkecil / Tutup kembali ke TDC Copilot AI (Esc)';
    btnMinimize.setAttribute('aria-label', 'Perkecil dan tutup ke tombol TDC Copilot AI');
    btnMinimize.appendChild(svgIcon(['M5 12h14'], 15));

    headerActions.appendChild(btnSettings);
    headerActions.appendChild(btnClear);
    headerActions.appendChild(btnExpand);
    headerActions.appendChild(btnMinimize);
    headerTop.appendChild(brand);
    headerTop.appendChild(headerActions);

    const headerBar = createEl('div', 'tdc-cop-header-bar');
    const unifiedBadge = createEl('span', 'tdc-cop-unified-pill', 'Smart Copilot · Auto');
    unifiedBadge.id = 'tdc-cop-mode-unified';
    unifiedBadge.title = 'Satu antarmuka cerdas: jawab & panduan otomatis atau eksekusi aksi dengan konfirmasi';

    const providerChip = createEl('button', 'tdc-cop-provider-chip', 'Memeriksa provider...');
    providerChip.type = 'button';
    providerChip.id = 'tdc-cop-provider-chip';
    providerChip.setAttribute('aria-expanded', 'false');
    providerChip.title = 'Klik untuk buka/tutup konfigurasi Provider & BYOK API Key';

    headerBar.appendChild(unifiedBadge);
    headerBar.appendChild(providerChip);
    header.appendChild(headerTop);
    header.appendChild(headerBar);

    // Subbar (Quota + BYOK shortcut)
    const subbar = createEl('div', 'tdc-cop-subbar');
    const quotaEl = createEl('span', 'tdc-cop-quota-pill', 'Kuota: --');
    quotaEl.id = 'tdc-cop-quota-pill';
    const byokLink = createEl('button', 'tdc-cop-quota-link', 'Atur BYOK / Model');
    byokLink.type = 'button';
    subbar.appendChild(quotaEl);
    subbar.appendChild(byokLink);

    // Body wrapper
    const body = createEl('div', 'tdc-cop-body');

    // Chat container
    const chatContainer = createEl('div', 'tdc-cop-body');
    const messagesEl = createEl('div', 'tdc-cop-messages');
    messagesEl.id = 'tdc-cop-messages';
    const promptsEl = createEl('div', 'tdc-cop-prompts');
    promptsEl.id = 'tdc-cop-prompts';

    const footer = createEl('form', 'tdc-cop-footer');
    footer.id = 'tdc-cop-form';
    const inputRow = createEl('div', 'tdc-cop-input-row');
    const inputEl = createEl('textarea', 'tdc-cop-input');
    inputEl.id = 'tdc-cop-input';
    inputEl.rows = 1;
    inputEl.placeholder = 'Tanya ruangan, jadwal, atau sertifikat...';
    inputEl.setAttribute('aria-label', 'Pesan untuk TDC Copilot');
    const sendBtn = createEl('button', 'tdc-cop-send-btn', 'Kirim');
    sendBtn.type = 'submit';
    sendBtn.id = 'tdc-cop-send';
    inputRow.appendChild(inputEl);
    inputRow.appendChild(sendBtn);
    footer.appendChild(inputRow);

    chatContainer.appendChild(messagesEl);
    chatContainer.appendChild(promptsEl);
    chatContainer.appendChild(footer);

    // BYOK & Provider Settings View
    const settingsView = createEl('div', 'tdc-cop-settings');
    settingsView.id = 'tdc-cop-settings';
    settingsView.hidden = true;

    const settingsTitle = createEl('h3', '', 'Pengaturan Provider & BYOK API Key');
    const settingsDesc = createEl(
        'p',
        'tdc-cop-settings-desc',
        'Pilih provider pribadi Anda (disimpan lokal di browser) atau gunakan default server. Untuk Google Gemini Free Tier disarankan model gemini-3.5-flash-lite.'
    );

    const fieldProv = createEl('div', 'tdc-cop-field');
    fieldProv.appendChild(createEl('label', 'tdc-cop-label', 'Provider Aktif'));
    const selProv = createEl('select', 'tdc-cop-control');
    selProv.id = 'tdc-cop-set-provider';
    fieldProv.appendChild(selProv);

    const fieldModel = createEl('div', 'tdc-cop-field');
    fieldModel.appendChild(createEl('label', 'tdc-cop-label', 'Model / Preset'));
    const selModel = createEl('select', 'tdc-cop-control');
    selModel.id = 'tdc-cop-set-model';
    fieldModel.appendChild(selModel);

    const fieldBase = createEl('div', 'tdc-cop-field');
    fieldBase.id = 'tdc-cop-field-baseurl';
    fieldBase.appendChild(createEl('label', 'tdc-cop-label', 'Base URL Omniroute (Admin Dev Only)'));
    const inpBase = createEl('input', 'tdc-cop-control');
    inpBase.type = 'url';
    inpBase.id = 'tdc-cop-set-baseurl';
    inpBase.placeholder = 'Kosongkan untuk default server';
    fieldBase.appendChild(inpBase);

    const fieldKey = createEl('div', 'tdc-cop-field');
    const fieldKeyHead = createEl('div', 'tdc-cop-label-row');
    const lblKey = createEl('label', 'tdc-cop-label', 'API Key Google Gemini BYOK (Opsional)');
    lblKey.htmlFor = 'tdc-cop-set-apikey';
    const btnGetKey = createEl('a', 'tdc-cop-get-key-btn', 'Dapatkan API Key ↗');
    btnGetKey.id = 'tdc-cop-btn-get-key';
    btnGetKey.href = 'https://aistudio.google.com/api-keys';
    btnGetKey.target = '_blank';
    btnGetKey.rel = 'noopener noreferrer';
    btnGetKey.title = 'Buka Google AI Studio untuk membuat atau menyalin API Key Gemini';
    fieldKeyHead.appendChild(lblKey);
    fieldKeyHead.appendChild(btnGetKey);
    fieldKey.appendChild(fieldKeyHead);
    const inpKey = createEl('input', 'tdc-cop-control');
    inpKey.type = 'password';
    inpKey.id = 'tdc-cop-set-apikey';
    inpKey.autocomplete = 'off';
    inpKey.placeholder = 'AIza... (API Key Google Gemini pribadi Anda)';
    fieldKey.appendChild(inpKey);

    const adminGlobalBox = createEl('div', 'tdc-cop-alert');
    adminGlobalBox.id = 'tdc-cop-admin-global-box';
    adminGlobalBox.hidden = true;
    const adminGlobalTitle = createEl('div', 'tdc-cop-label', 'Konfigurasi Global Server (Admin)');
    const adminGlobalHint = createEl('div', 'tdc-cop-settings-desc', 'Simpan API Key & provider ke database terenkripsi agar semua user & tamu langsung memakai server.');
    adminGlobalHint.id = 'tdc-cop-admin-global-hint';
    adminGlobalHint.style.marginTop = '3px';
    const chkGlobalLabel = createEl('label', 'tdc-cop-label-row');
    chkGlobalLabel.style.marginTop = '8px';
    chkGlobalLabel.style.justifyContent = 'flex-start';
    chkGlobalLabel.style.cursor = 'pointer';
    const chkGlobal = createEl('input');
    chkGlobal.type = 'checkbox';
    chkGlobal.id = 'tdc-cop-set-global-chk';
    chkGlobal.checked = true;
    const chkGlobalText = createEl('span', '', 'Terapkan sebagai Default Global untuk Semua User & Tamu');
    chkGlobalText.style.fontSize = '11.5px';
    chkGlobalText.style.fontWeight = '700';
    chkGlobalLabel.appendChild(chkGlobal);
    chkGlobalLabel.appendChild(chkGlobalText);
    const adminGlobalBtns = createEl('div', 'tdc-cop-confirm-btns');
    adminGlobalBtns.style.marginTop = '8px';
    const btnClearGlobal = createEl('button', 'tdc-cop-btn tdc-cop-btn-danger', 'Hapus Global Override');
    btnClearGlobal.type = 'button';
    btnClearGlobal.id = 'tdc-cop-btn-clear-global';
    adminGlobalBtns.appendChild(btnClearGlobal);
    adminGlobalBox.appendChild(adminGlobalTitle);
    adminGlobalBox.appendChild(adminGlobalHint);
    adminGlobalBox.appendChild(chkGlobalLabel);
    adminGlobalBox.appendChild(adminGlobalBtns);

    const setStatusAlert = createEl('div', 'tdc-cop-alert', '');
    setStatusAlert.id = 'tdc-cop-set-status';
    setStatusAlert.hidden = true;

    const setBtnRow = createEl('div', 'tdc-cop-confirm-btns');
    const btnTestConn = createEl('button', 'tdc-cop-btn tdc-cop-btn-outline', 'Uji Koneksi');
    btnTestConn.type = 'button';
    btnTestConn.id = 'tdc-cop-btn-test';
    const btnSaveByok = createEl('button', 'tdc-cop-btn tdc-cop-btn-primary', 'Simpan & Pakai');
    btnSaveByok.type = 'button';
    btnSaveByok.id = 'tdc-cop-btn-save';
    const btnResetByok = createEl('button', 'tdc-cop-btn tdc-cop-btn-outline', 'Reset Default');
    btnResetByok.type = 'button';
    btnResetByok.id = 'tdc-cop-btn-reset';
    const btnBackChat = createEl('button', 'tdc-cop-btn tdc-cop-btn-outline', 'Kembali ke Chat');
    btnBackChat.type = 'button';
    setBtnRow.appendChild(btnSaveByok);
    setBtnRow.appendChild(btnTestConn);
    setBtnRow.appendChild(btnResetByok);
    setBtnRow.appendChild(btnBackChat);

    settingsView.appendChild(settingsTitle);
    settingsView.appendChild(settingsDesc);
    settingsView.appendChild(fieldProv);
    settingsView.appendChild(fieldModel);
    settingsView.appendChild(fieldBase);
    settingsView.appendChild(fieldKey);
    settingsView.appendChild(adminGlobalBox);
    settingsView.appendChild(setStatusAlert);
    settingsView.appendChild(setBtnRow);

    body.appendChild(chatContainer);
    body.appendChild(settingsView);

    panel.appendChild(header);
    panel.appendChild(subbar);
    panel.appendChild(body);

    root.appendChild(fab);
    root.appendChild(panel);
    document.body.appendChild(root);

    function renderProviderOptions() {
        const st = state.status || {};
        const isAdminUser = Boolean(st.can_user_admin);
        const prefs = getByokPrefs();
        const prev = selProv.value || prefs.provider || '';
        const opts = [
            ['', 'Default Server (Otomatis)'],
            ['gemini', 'Google Gemini (BYOK / API Key Pribadi)'],
        ];
        if (isAdminUser) {
            opts.splice(1, 0, ['omniroute', 'Omniroute (Internal Admin Router)']);
        }
        selProv.innerHTML = '';
        opts.forEach(([v, t]) => {
            const opt = document.createElement('option');
            opt.value = v;
            opt.textContent = t;
            selProv.appendChild(opt);
        });
        const validVals = opts.map(([v]) => v);
        selProv.value = validVals.includes(prev) ? prev : '';
        if (!isAdminUser && prefs.provider === 'omniroute') {
            localStorage.removeItem(STORAGE_KEYS.provider);
            localStorage.removeItem(STORAGE_KEYS.baseUrl);
        }
    }

    function populateModelSelect() {
        const st = state.status || {};
        const isAdminUser = Boolean(st.can_user_admin);
        const chosenProv = selProv.value;
        const effectiveProv = chosenProv || (isAdminUser ? (st.provider || 'omniroute') : 'gemini');
        const omniModels = st.omniroute_models || ['Agent', 'Agentic-main', 'Agentic-hard'];
        const gemModels = st.gemini_models || ['gemini-3.5-flash-lite', 'gemini-flash-lite-latest', 'gemini-4-hydrogen', 'gemini-4-argon'];
        const curModel = (localStorage.getItem(STORAGE_KEYS.model) || '').trim();

        selModel.innerHTML = '';
        const optDefault = document.createElement('option');
        optDefault.value = '';
        if (!chosenProv && !isAdminUser) {
            optDefault.textContent = 'Default Server (Dikelola TDC)';
            selModel.appendChild(optDefault);
            fieldModel.style.display = 'none';
            fieldBase.style.display = 'none';
            return;
        }
        fieldModel.style.display = 'flex';
        optDefault.textContent = 'Default Provider (' + (effectiveProv === 'gemini' ? (st.default_gemini_model || 'gemini-3.5-flash-lite') : (st.default_omniroute_model || 'Agent')) + ')';
        selModel.appendChild(optDefault);

        const list = effectiveProv === 'gemini' ? gemModels : omniModels;
        list.forEach((m) => {
            const opt = document.createElement('option');
            opt.value = m;
            opt.textContent = m;
            selModel.appendChild(opt);
        });
        if (curModel && list.includes(curModel)) {
            selModel.value = curModel;
        }
        fieldBase.style.display = (isAdminUser && effectiveProv === 'omniroute') ? 'flex' : 'none';
    }

    renderProviderOptions();
    populateModelSelect();

    async function loadAdminServerAiSettings() {
        const st = state.status || {};
        if (!st.can_user_admin) return;
        try {
            const resp = await fetch(apiPath('/api/ai/settings'), { credentials: 'same-origin' });
            if (!resp.ok) return;
            const body = await resp.json().catch(() => ({}));
            const d = (body && body.data) || {};
            const hasDbKey = Boolean(d.has_ai_api_key || d.has_gemini_api_key || d.has_omniroute_api_key);
            const effProv = d.ai_provider || st.provider || 'gemini';
            adminGlobalHint.textContent = hasDbKey
                ? 'Override Global aktif di server (' + effProv.toUpperCase() + ' · sumber: ' + (d.effective_key_source || 'database') + '). Kosongkan API Key bila hanya mengubah model.'
                : 'Belum ada Override API Key global di database server (memakai .env atau BYOK pengguna).';
            inpKey.placeholder = hasDbKey
                ? '•••••••• (Tersimpan aman di server — isi jika ingin mengganti)'
                : 'AIza... (API Key Google Gemini atau Omniroute)';
            const prefs = getByokPrefs();
            if (!prefs.apiKey && chkGlobal.checked) {
                if (d.ai_provider && selProv.querySelector('option[value="' + d.ai_provider + '"]')) {
                    selProv.value = d.ai_provider;
                }
                if (d.ai_omniroute_base_url) inpBase.value = d.ai_omniroute_base_url;
                populateModelSelect();
                const dbModel = effProv === 'gemini' ? d.ai_gemini_model : d.ai_omniroute_model;
                if (dbModel && selModel.querySelector('option[value="' + dbModel + '"]')) {
                    selModel.value = dbModel;
                }
            }
        } catch (_e) { /* noop */ }
    }

    function openSettingsView(open) {
        state.showSettings = !!open;
        chatContainer.hidden = state.showSettings;
        settingsView.hidden = !state.showSettings;
        providerChip.classList.toggle('is-active', state.showSettings);
        btnSettings.classList.toggle('is-active', state.showSettings);
        providerChip.setAttribute('aria-expanded', state.showSettings ? 'true' : 'false');
        byokLink.textContent = state.showSettings ? 'Kembali ke Chat' : 'Atur BYOK / Model';
        if (state.showSettings) {
            const prefs = getByokPrefs();
            const isAdminUser = Boolean(state.status && state.status.can_user_admin);
            adminGlobalBox.hidden = !isAdminUser;
            renderProviderOptions();
            if (prefs.apiKey && selProv.querySelector('option[value="' + prefs.provider + '"]')) {
                selProv.value = prefs.provider || '';
            } else {
                selProv.value = '';
            }
            inpBase.value = prefs.apiKey ? (prefs.baseUrl || '') : '';
            inpKey.value = prefs.apiKey || '';
            populateModelSelect();
            if (prefs.apiKey && prefs.model && selModel.querySelector('option[value="' + prefs.model + '"]')) {
                selModel.value = prefs.model;
            }
            setStatusAlert.hidden = true;
            if (isAdminUser) {
                loadAdminServerAiSettings();
            }
        }
    }

    function syncUnifiedComposer() {
        inputEl.placeholder = 'Tanya panduan, jadwal/sertifikat, atau draft reservasi...';
        renderQuickPrompts();
    }

    function renderQuickPrompts() {
        promptsEl.innerHTML = '';
        if (state.messages.length > 1) {
            promptsEl.style.display = 'none';
            return;
        }
        promptsEl.style.display = 'flex';
        let list = [];
        const tier = (state.status && state.status.tier) || 'guest';
        if (state.portal === 'monitoring') {
            const key = tier === 'guest' ? 'guest' : tier === 'viewer' ? 'viewer' : 'privileged';
            list = QUICK_PROMPTS.monitoring[key] || QUICK_PROMPTS.monitoring.guest;
        } else {
            list = QUICK_PROMPTS[state.portal] || QUICK_PROMPTS.reservasi;
        }
        list.forEach((txt) => {
            const chip = createEl('button', 'tdc-cop-chip', txt);
            chip.type = 'button';
            chip.addEventListener('click', () => {
                inputEl.value = txt;
                submitChat();
            });
            promptsEl.appendChild(chip);
        });
    }

    function updateStatusUI(st) {
        if (!st) return;
        state.status = st;
        const resolvedKey = (st.is_authenticated && st.nid)
            ? String(st.nid).trim().toLowerCase()
            : 'guest';
        if (resolvedKey !== state.activeUserKey) {
            if (state.activeUserKey && state.activeUserKey !== 'guest' && resolvedKey === 'guest') {
                clearStoredUserChat(state.activeUserKey);
            }
            state.activeUserKey = resolvedKey;
            if (resolvedKey !== 'guest') state.lastAuthUserKey = resolvedKey;
            else state.lastAuthUserKey = '';
            loadChatHistoryForUser(resolvedKey);
        } else if (resolvedKey !== 'guest') {
            state.lastAuthUserKey = resolvedKey;
        }
        tierTag.textContent = st.tier_label || st.tier || 'Guest';
        tierUser.textContent = st.is_authenticated ? (st.fullname || st.nid || 'Akun Aktif') : 'Akses Publik';

        const ok = !!st.configured;
        fabDot.classList.toggle('is-warn', !ok);
        const isAdminUser = Boolean(st.can_user_admin);
        const keySource = st.key_source || 'none';
        const isServerManaged = ok && (keySource === 'database' || keySource === 'env');
        const provLabel = st.provider === 'gemini' ? 'Gemini' : 'Omniroute';
        const modelLabel = st.model || (st.provider === 'gemini' ? 'gemini-3.5-flash-lite' : 'Agent');
        if (st.provider === 'gemini') {
            if (isServerManaged) {
                providerChip.textContent = 'Gemini · ' + modelLabel + ' (Aktif via Server TDC)';
            } else if (ok) {
                providerChip.textContent = 'Gemini · ' + modelLabel + ' (BYOK)';
            } else {
                providerChip.textContent = 'Gemini · ' + modelLabel + ' (Belum ada key)';
            }
        } else if (isAdminUser) {
            if (isServerManaged) {
                providerChip.textContent = 'Omniroute · ' + modelLabel + ' (Aktif via Server TDC)';
            } else if (ok) {
                providerChip.textContent = 'Omniroute · ' + modelLabel + ' (BYOK)';
            } else {
                providerChip.textContent = 'Omniroute · ' + modelLabel + ' (Belum ada key)';
            }
        } else {
            providerChip.textContent = ok
                ? (provLabel + ' · ' + modelLabel + ' (Aktif via Server TDC)')
                : 'TDC AI · Butuh Key BYOK';
        }
        adminGlobalBox.hidden = !isAdminUser;

        const q = st.quota || {};
        const dayLimit = q.daily_limit ?? q.day_limit;
        const dayRem = q.daily_remaining ?? q.day_remaining;
        const minLimit = q.per_minute_limit ?? q.minute_limit;
        const minRem = q.per_minute_remaining ?? q.minute_remaining;
        if (dayLimit) {
            quotaEl.textContent = 'Kuota: ' + dayRem + '/' + dayLimit + ' hr · ' + minRem + '/' + minLimit + ' mnt';
        } else if (minLimit) {
            quotaEl.textContent = 'Limit: ' + minRem + '/' + minLimit + ' req/mnt';
        }
        renderProviderOptions();
        if (state.showSettings) populateModelSelect();
        renderQuickPrompts();
    }

    async function refreshStatus() {
        try {
            const resp = await fetch(apiPath('/api/ai/status'), { credentials: 'same-origin', headers: buildHeaders(false) });
            if (!resp.ok) return;
            const data = await resp.json();
            updateStatusUI(data);
        } catch (_err) {
            providerChip.textContent = 'Offline / Reconnect';
        }
    }

    // Navigasi lintas tab internal portal atau pengalihan URL relatif aman
    function executeUiAction(action) {
        if (!action) return;
        const targetPortal = action.portal || 'reservasi';
        const params = action.params || {};
        if (targetPortal === state.portal) {
            if (targetPortal === 'reservasi' && window.app) {
                if (params.search !== undefined) window.app.agendaSearch = params.search;
                if (params.date) {
                    window.app.matrixDate = params.date;
                    window.app.finderDate = params.date;
                }
                if (action.view === 'book' && typeof window.app.openBookingStepper === 'function') {
                    window.app.openBookingStepper(1);
                } else if (action.view === 'track' && typeof window.app.modalTrackOpen === 'function') {
                    window.app.modalTrackOpen();
                } else if (typeof window.app.setView === 'function') {
                    window.app.setView(action.view || 'home');
                }
            } else if (targetPortal === 'dashboard' && window.app && typeof window.app.setView === 'function') {
                if (params.search !== undefined) {
                    if (action.view === 'approvals') window.app.approvalSearch = params.search;
                    else window.app.agendaSearch = params.search;
                }
                window.app.setView(action.view || 'overview');
            } else if (targetPortal === 'monitoring' && typeof window.tdcMonitoringNav === 'function') {
                window.tdcMonitoringNav(action);
            }
            if (window.innerWidth <= 640) togglePanel(false);
            return;
        }
        const rawUrl = String(action.url || '/').trim();
        const safeRel = /^\/(?!\/)/.test(rawUrl) ? rawUrl : '/';
        window.location.href = apiPath(safeRel);
    }

    function refreshPortalAfterMutation(actionType) {
        window.dispatchEvent(new CustomEvent('tdc-ai-mutated', { detail: { action_type: actionType } }));
        if (!window.app) return;
        try {
            if (typeof window.app.getEvent === 'function') window.app.getEvent();
            if (typeof window.app.loadRoomMatrix === 'function') window.app.loadRoomMatrix();
            if (typeof window.app.loadAdminApprovals === 'function') window.app.loadAdminApprovals();
            if (typeof window.app.getDashboard === 'function') window.app.getDashboard();
            if (typeof window.app.loadAgendaData === 'function') window.app.loadAgendaData();
            if (typeof window.app.loadJadwalBridge === 'function') window.app.loadJadwalBridge();
            if (typeof window.app.loadUsers === 'function' && actionType === 'reset_user_password') {
                window.app.loadUsers();
            }
        } catch (_e) {
            // noop
        }
    }

    function getActiveUserKey() {
        if (state.status && typeof state.status.is_authenticated === 'boolean') {
            if (state.status.is_authenticated && state.status.nid) {
                return String(state.status.nid).trim().toLowerCase();
            }
            return 'guest';
        }
        return state.activeUserKey || 'guest';
    }

    function getChatStorageKey(userKey) {
        return STORAGE_KEYS.chatPrefix + (userKey || 'guest');
    }

    function clearStoredUserChat(userKey) {
        if (!userKey) return;
        try {
            localStorage.removeItem(getChatStorageKey(userKey));
        } catch (_e) {
            // noop
        }
    }

    function clearAllAuthenticatedChats() {
        try {
            const toRemove = [];
            for (let i = 0; i < localStorage.length; i++) {
                const k = localStorage.key(i);
                if (k && k.startsWith(STORAGE_KEYS.chatPrefix) && k !== getChatStorageKey('guest')) {
                    toRemove.push(k);
                }
            }
            toRemove.forEach((k) => localStorage.removeItem(k));
        } catch (_e) {
            // noop
        }
    }

    function sanitizePendingActionForStorage(pa) {
        if (!pa || typeof pa !== 'object') return null;
        return {
            action_id: pa.action_id,
            action_type: pa.action_type,
            title: pa.title,
            summary: pa.summary,
            summary_lines: Array.isArray(pa.summary_lines) ? pa.summary_lines.slice(0, 8) : [],
            payload: pa.payload && typeof pa.payload === 'object' ? pa.payload : {},
            warnings: Array.isArray(pa.warnings) ? pa.warnings.slice(0, 6) : [],
            risk_level: pa.risk_level || 'medium',
            _createdAt: Number(pa._createdAt || Date.now()),
            _resolvedStatus: pa._resolvedStatus || '',
            _resolvedMessage: pa._resolvedMessage || '',
        };
    }

    function saveChatHistory() {
        const userKey = getActiveUserKey();
        const nonWelcome = (state.messages || [])
            .filter((m) => m && !m.isWelcome && !m.isError && (m.role === 'user' || m.role === 'assistant'))
            .slice(-MAX_PERSIST_MESSAGES)
            .map((m) => ({
                role: m.role,
                content: String(m.content || ''),
                isError: !!m.isError,
                mode: m.mode || '',
                thinking_level: m.thinking_level || '',
                tools_used: Array.isArray(m.tools_used) ? m.tools_used.slice(0, 12) : [],
                ui_actions: Array.isArray(m.ui_actions) ? m.ui_actions.slice(0, 4) : [],
                pending_actions: Array.isArray(m.pending_actions)
                    ? m.pending_actions.map(sanitizePendingActionForStorage).filter(Boolean)
                    : [],
                tokens_used: Number(m.tokens_used || 0),
                _ts: Number(m._ts || Date.now()),
            }));
        try {
            const key = getChatStorageKey(userKey);
            if (!nonWelcome.length) {
                localStorage.removeItem(key);
            } else {
                localStorage.setItem(key, JSON.stringify({
                    v: 1,
                    userKey,
                    updatedAt: Date.now(),
                    messages: nonWelcome,
                }));
            }
        } catch (_err) {
            try {
                const key = getChatStorageKey(userKey);
                localStorage.setItem(key, JSON.stringify({
                    v: 1,
                    userKey,
                    updatedAt: Date.now(),
                    messages: nonWelcome.slice(-10),
                }));
            } catch (_err2) {
                // noop
            }
        }
        updateFabChatState();
    }

    function updateFabChatState() {
        const hasHistory = (state.messages || []).filter((m) => m && !m.isWelcome).length > 0;
        fab.classList.toggle('has-chat', hasHistory);
        fab.title = hasHistory
            ? 'Buka kembali percakapan TDC Copilot AI'
            : 'Buka Asisten AI TDC Copilot';
    }

    function buildWelcomeMessage() {
        return {
            role: 'assistant',
            isWelcome: true,
            content: 'Halo! Saya **TDC Copilot** terpadu: tanyakan panduan langkah manual, cek jadwal/sertifikat, atau minta buatkan draf reservasi otomatis dengan konfirmasi aman (masuk antrean persetujuan Admin TDC).\nHak akses data dan alat mengikuti akun aktif Anda di backend.',
        };
    }

    // Bangun kartu konfirmasi Human-in-the-Loop (HitL) dengan TTL 4,5 menit sebelum eksekusi mutasi
    function buildConfirmCard(pa) {
        const isDanger = pa.risk_level === 'high' || pa.action_type === 'reset_user_password' || pa.action_type === 'reject_agenda';
        const resolvedStatus = pa._resolvedStatus || '';
        const ageMs = pa._createdAt ? (Date.now() - Number(pa._createdAt)) : 0;
        const isExpired = !resolvedStatus && ageMs > HITL_TTL_MS;

        const card = createEl(
            'div',
            'tdc-cop-confirm-card' +
                (isDanger && !resolvedStatus && !isExpired ? ' is-danger' : '') +
                (resolvedStatus ? ' is-resolved' : '') +
                (isExpired ? ' is-expired' : '')
        );
        const head = createEl('div', 'tdc-cop-confirm-title');
        head.appendChild(createEl('span', '', pa.title || 'Konfirmasi Aksi Agent'));
        const badgeText = resolvedStatus
            ? (resolvedStatus === 'executed' ? 'Dieksekusi' : 'Dibatalkan')
            : isExpired
                ? 'Kedaluwarsa'
                : (isDanger ? 'Konfirmasi Risiko Tinggi' : 'Menunggu Konfirmasi');
        const badge = createEl('span', 'tdc-cop-confirm-badge', badgeText);
        head.appendChild(badge);
        card.appendChild(head);

        if (Array.isArray(pa.summary_lines) && pa.summary_lines.length) {
            const kv = createEl('div', 'tdc-cop-confirm-kv');
            pa.summary_lines.slice(0, 8).forEach((line) => {
                const str = String(line || '');
                const sepIdx = str.indexOf(':');
                if (sepIdx > 0 && sepIdx < 32) {
                    kv.appendChild(createEl('div', 'tdc-cop-confirm-k', str.slice(0, sepIdx).trim()));
                    kv.appendChild(createEl('div', 'tdc-cop-confirm-v', str.slice(sepIdx + 1).trim()));
                } else {
                    kv.appendChild(createEl('div', 'tdc-cop-confirm-k', 'Detail'));
                    kv.appendChild(createEl('div', 'tdc-cop-confirm-v', str));
                }
            });
            card.appendChild(kv);
        } else if (pa.summary) {
            card.appendChild(createEl('div', 'tdc-cop-confirm-summary', pa.summary));
        }

        const payload = pa.payload || {};
        const entries = Object.entries(payload).filter(([, v]) => v !== null && v !== undefined && v !== '');
        if (entries.length) {
            const kv = createEl('div', 'tdc-cop-confirm-kv');
            entries.slice(0, 8).forEach(([k, v]) => {
                kv.appendChild(createEl('div', 'tdc-cop-confirm-k', k.replace(/_/g, ' ')));
                kv.appendChild(createEl('div', 'tdc-cop-confirm-v', Array.isArray(v) ? v.join(', ') : String(v)));
            });
            card.appendChild(kv);
        }

        if (Array.isArray(pa.warnings) && pa.warnings.length) {
            const ul = createEl('ul', 'tdc-cop-confirm-warnings');
            pa.warnings.forEach((w) => ul.appendChild(createEl('li', '', w)));
            card.appendChild(ul);
        }

        const resultArea = createEl('div', '');
        card.appendChild(resultArea);

        if (resolvedStatus) {
            resultArea.appendChild(
                createEl(
                    'div',
                    'tdc-cop-alert ' + (resolvedStatus === 'executed' ? 'is-ok' : ''),
                    pa._resolvedMessage || (resolvedStatus === 'executed' ? 'Aksi telah dieksekusi.' : 'Aksi dibatalkan.')
                )
            );
            return card;
        }

        if (isExpired) {
            resultArea.appendChild(
                createEl(
                    'div',
                    'tdc-cop-alert',
                    'Token konfirmasi (> 4,5 menit) sudah kedaluwarsa. Minta Copilot membuat draf baru jika masih diperlukan.'
                )
            );
            return card;
        }

        const btns = createEl('div', 'tdc-cop-confirm-btns');
        const btnOk = createEl(
            'button',
            'tdc-cop-btn ' + (isDanger ? 'tdc-cop-btn-danger' : 'tdc-cop-btn-primary'),
            'Konfirmasi & Jalankan'
        );
        btnOk.type = 'button';
        const btnCancel = createEl('button', 'tdc-cop-btn tdc-cop-btn-outline', 'Batalkan');
        btnCancel.type = 'button';

        async function resolveAction(decision) {
            btnOk.disabled = true;
            btnCancel.disabled = true;
            try {
                const resp = await fetch(apiPath('/api/ai/agent/confirm'), {
                    method: 'POST',
                    credentials: 'same-origin',
                    headers: buildHeaders(true),
                    body: JSON.stringify({ action_id: pa.action_id, decision }),
                });
                const data = await resp.json();
                if (!resp.ok) {
                    throw new Error(data.detail || data.message || 'Gagal mengeksekusi aksi');
                }
                btns.style.display = 'none';
                card.classList.remove('is-danger');
                card.classList.add('is-resolved');
                badge.textContent = data.status === 'executed' ? 'Dieksekusi' : 'Dibatalkan';
                pa._resolvedStatus = data.status || 'resolved';
                pa._resolvedMessage = data.message || 'Selesai.';
                saveChatHistory();

                const alertBox = createEl(
                    'div',
                    'tdc-cop-alert ' + (data.status === 'executed' ? 'is-ok' : ''),
                    pa._resolvedMessage
                );
                resultArea.appendChild(alertBox);

                if (data.one_time_temp_password) {
                    const pwdBox = createEl('div', 'tdc-cop-pwd-box');
                    const pwdSpan = createEl('span', '', 'Password Baru: ' + data.one_time_temp_password);
                    const copyBtn = createEl('button', 'tdc-cop-btn tdc-cop-btn-outline', 'Salin');
                    copyBtn.type = 'button';
                    copyBtn.addEventListener('click', () => {
                        if (navigator.clipboard) {
                            navigator.clipboard.writeText(data.one_time_temp_password).then(() => {
                                copyBtn.textContent = 'Tersalin!';
                            });
                        }
                    });
                    pwdBox.appendChild(pwdSpan);
                    pwdBox.appendChild(copyBtn);
                    resultArea.appendChild(pwdBox);
                }

                if (data.status === 'executed') {
                    refreshPortalAfterMutation(data.action_type);
                }
            } catch (err) {
                btnOk.disabled = false;
                btnCancel.disabled = false;
                resultArea.innerHTML = '';
                resultArea.appendChild(createEl('div', 'tdc-cop-alert is-err', err.message || 'Error eksekusi'));
            }
        }

        btnOk.addEventListener('click', () => resolveAction('confirm'));
        btnCancel.addEventListener('click', () => resolveAction('cancel'));
        btns.appendChild(btnOk);
        btns.appendChild(btnCancel);
        card.appendChild(btns);
        return card;
    }

    function appendMessageNode(msg) {
        const wrap = createEl('div', 'tdc-cop-msg ' + (msg.role === 'user' ? 'is-user' : 'is-assistant') + (msg.isError ? ' is-error' : ''));
        const bubble = createEl('div', 'tdc-cop-bubble');
        if (msg.role === 'user') {
            bubble.textContent = msg.content;
        } else {
            bubble.innerHTML = renderMarkdown(msg.content);
        }
        wrap.appendChild(bubble);

        if (Array.isArray(msg.ui_actions) && msg.ui_actions.length) {
            const navRow = createEl('div', 'tdc-cop-nav-actions');
            msg.ui_actions.forEach((act) => {
                const btn = createEl('button', 'tdc-cop-nav-btn', act.label || 'Buka Halaman');
                btn.type = 'button';
                btn.addEventListener('click', () => executeUiAction(act));
                navRow.appendChild(btn);
            });
            wrap.appendChild(navRow);
        }

        if (Array.isArray(msg.pending_actions) && msg.pending_actions.length) {
            msg.pending_actions.forEach((pa) => {
                wrap.appendChild(buildConfirmCard(pa));
            });
        }

        if (msg.role === 'assistant' && !msg.isWelcome) {
            const meta = createEl('div', 'tdc-cop-meta');
            const infoParts = [];
            if (msg.mode) infoParts.push(msg.mode.toUpperCase());
            if (msg.thinking_level) infoParts.push('think:' + msg.thinking_level);
            if (msg.tokens_used) infoParts.push(msg.tokens_used + ' tok');
            if (infoParts.length) {
                meta.appendChild(createEl('span', '', infoParts.join(' · ')));
            }
            if (Array.isArray(msg.tools_used)) {
                msg.tools_used.forEach((t) => meta.appendChild(createEl('span', 'tdc-cop-tool-tag', t)));
            }
            if (meta.childNodes.length) wrap.appendChild(meta);
        }

        messagesEl.appendChild(wrap);
        messagesEl.scrollTop = messagesEl.scrollHeight;
    }

    function seedWelcomeMessage(clearStorage) {
        if (clearStorage) {
            clearStoredUserChat(getActiveUserKey());
        }
        state.messages = [buildWelcomeMessage()];
        messagesEl.innerHTML = '';
        appendMessageNode(state.messages[0]);
        renderQuickPrompts();
        updateFabChatState();
    }

    function loadChatHistoryForUser(userKey) {
        const key = userKey || getActiveUserKey();
        state.messages = [buildWelcomeMessage()];
        messagesEl.innerHTML = '';
        appendMessageNode(state.messages[0]);
        try {
            const raw = localStorage.getItem(getChatStorageKey(key));
            if (raw) {
                const parsed = JSON.parse(raw);
                const saved = Array.isArray(parsed && parsed.messages) ? parsed.messages : [];
                saved.slice(-MAX_PERSIST_MESSAGES).forEach((m) => {
                    if (!m || (m.role !== 'user' && m.role !== 'assistant') || !m.content) return;
                    const msgObj = {
                        role: m.role,
                        content: String(m.content),
                        isError: !!m.isError,
                        mode: m.mode || '',
                        thinking_level: m.thinking_level || '',
                        tools_used: Array.isArray(m.tools_used) ? m.tools_used : [],
                        ui_actions: Array.isArray(m.ui_actions) ? m.ui_actions : [],
                        pending_actions: Array.isArray(m.pending_actions) ? m.pending_actions : [],
                        tokens_used: Number(m.tokens_used || 0),
                        _ts: Number(m._ts || Date.now()),
                    };
                    state.messages.push(msgObj);
                    appendMessageNode(msgObj);
                });
            }
        } catch (_e) {
            // noop
        }
        renderQuickPrompts();
        updateFabChatState();
    }

    function showTypingNode() {
        const wrap = createEl('div', 'tdc-cop-msg is-assistant');
        wrap.id = 'tdc-cop-typing-node';
        const bubble = createEl('div', 'tdc-cop-bubble');
        const row = createEl('div', 'tdc-cop-typing');
        row.appendChild(createEl('span', '', 'Memproses dengan TDC Copilot...'));
        const dots = createEl('span', 'tdc-cop-typing-dots');
        dots.appendChild(createEl('span'));
        dots.appendChild(createEl('span'));
        dots.appendChild(createEl('span'));
        row.appendChild(dots);
        bubble.appendChild(row);
        wrap.appendChild(bubble);
        messagesEl.appendChild(wrap);
        messagesEl.scrollTop = messagesEl.scrollHeight;
        return wrap;
    }

    // Kirim pesan percakapan ke /api/ai/chat beserta riwayat pendek dan dukungan AbortController
    async function submitChat() {
        if (state.loading) {
            if (state.abortController) state.abortController.abort();
            return;
        }
        const text = (inputEl.value || '').trim();
        if (!text) return;

        inputEl.value = '';
        inputEl.style.height = 'auto';

        const userMsg = { role: 'user', content: text, _ts: Date.now() };
        state.messages.push(userMsg);
        appendMessageNode(userMsg);
        renderQuickPrompts();
        saveChatHistory();

        state.loading = true;
        sendBtn.textContent = 'Stop';
        sendBtn.classList.add('is-stop');
        const typingNode = showTypingNode();
        const ctrl = new AbortController();
        state.abortController = ctrl;

        try {
            const cleanHistory = state.messages
                .slice(0, -1)
                .filter((m) => !m.isWelcome && !m.isError && (m.role === 'user' || m.role === 'assistant'))
                .slice(-MAX_UI_HISTORY)
                .map((m) => ({ role: m.role, content: m.content }));

            const resp = await fetch(apiPath('/api/ai/chat'), {
                method: 'POST',
                credentials: 'same-origin',
                headers: buildHeaders(true),
                signal: ctrl.signal,
                body: JSON.stringify({
                    message: text,
                    mode: state.mode,
                    portal: state.portal,
                    history: cleanHistory,
                }),
            });

            const data = await resp.json().catch(() => ({}));
            typingNode.remove();

            if (!resp.ok) {
                const detail = data.detail || data.message || ('Terjadi kesalahan (HTTP ' + resp.status + ').');
                const errMsg = { role: 'assistant', content: detail, isError: true, _ts: Date.now() };
                state.messages.push(errMsg);
                appendMessageNode(errMsg);
                saveChatHistory();
                return;
            }

            if (data.quota && state.status) {
                state.status.quota = data.quota;
                updateStatusUI(state.status);
            }

            const nowTs = Date.now();
            const stampedPending = Array.isArray(data.pending_actions)
                ? data.pending_actions.map((pa) => Object.assign({}, pa, { _createdAt: pa._createdAt || nowTs }))
                : [];
            const botMsg = {
                role: 'assistant',
                content: data.reply || '(Tidak ada respons teks)',
                mode: data.mode,
                thinking_level: data.thinking_level,
                tools_used: data.tools_used || [],
                pending_actions: stampedPending,
                ui_actions: data.ui_actions || [],
                tokens_used: data.tokens_used || 0,
                _ts: nowTs,
            };
            state.messages.push(botMsg);
            appendMessageNode(botMsg);
            saveChatHistory();
        } catch (err) {
            typingNode.remove();
            const isAbort = err && err.name === 'AbortError';
            const errMsg = {
                role: 'assistant',
                content: isAbort ? 'Permintaan dibatalkan oleh pengguna.' : (err.message || 'Gagal menghubungi TDC Copilot.'),
                isError: !isAbort,
                _ts: Date.now(),
            };
            state.messages.push(errMsg);
            appendMessageNode(errMsg);
            saveChatHistory();
        } finally {
            state.loading = false;
            state.abortController = null;
            sendBtn.textContent = 'Kirim';
            sendBtn.classList.remove('is-stop');
        }
    }

    function saveWindowState() {
        try {
            localStorage.setItem(
                STORAGE_KEYS.winGeo,
                JSON.stringify({
                    geo: state.winGeo,
                    restoreGeo: state.restoreGeo,
                    expanded: state.expanded,
                })
            );
        } catch (_e) {
            // noop
        }
    }

    function updateWindowActionIcons() {
        btnMinimize.innerHTML = '';
        btnMinimize.appendChild(svgIcon(['M5 12h14'], 15));
        btnMinimize.title = 'Perkecil / Tutup kembali ke TDC Copilot AI (Esc)';
        btnMinimize.setAttribute('aria-label', 'Perkecil dan tutup ke tombol TDC Copilot AI');

        btnExpand.innerHTML = '';
        btnExpand.appendChild(
            state.expanded
                ? svgIcon(['M4 14h6v6', 'M20 10h-6V4', 'M14 10l7-7', 'M3 21l7-7'], 14)
                : svgIcon(['M15 3h6v6', 'M9 21H3v-6', 'M21 3l-7 7', 'M3 21l7-7'], 14)
        );
        btnExpand.title = state.expanded ? 'Kembalikan Ukuran Normal' : 'Perbesar Jendela';
        btnExpand.setAttribute('aria-label', btnExpand.title);
    }

    function captureCurrentRect() {
        const rect = panel.getBoundingClientRect();
        if (!rect.width || !rect.height) return null;
        return {
            left: Math.round(rect.left),
            top: Math.round(rect.top),
            width: Math.round(rect.width),
            height: Math.round(rect.height),
        };
    }

    // Terapkan posisi dan ukuran jendela melayang agar tetap di dalam batas viewport
    function applyWindowGeometry() {
        panel.classList.toggle('is-expanded', state.expanded);
        updateWindowActionIcons();

        const vw = window.innerWidth || 1280;
        const vh = window.innerHeight || 720;
        if (vw <= 640 || !state.winGeo) {
            panel.style.left = '';
            panel.style.top = '';
            panel.style.right = '';
            panel.style.bottom = '';
            panel.style.width = '';
            panel.style.height = '';
            return;
        }

        const w = Math.max(320, Math.min(state.winGeo.width || 432, vw - 16));
        const h = Math.max(300, Math.min(state.winGeo.height || 670, vh - 16));
        const maxLeft = Math.max(8, vw - w - 8);
        const maxTop = Math.max(8, vh - h - 8);
        const l = Math.max(8, Math.min(state.winGeo.left ?? maxLeft, maxLeft));
        const t = Math.max(8, Math.min(state.winGeo.top ?? maxTop, maxTop));

        state.winGeo = { left: l, top: t, width: w, height: h };
        panel.style.left = l + 'px';
        panel.style.top = t + 'px';
        panel.style.right = 'auto';
        panel.style.bottom = 'auto';
        panel.style.width = w + 'px';
        panel.style.height = h + 'px';
    }

    function setExpanded(forceExp) {
        if (window.innerWidth <= 640) return;
        const next = forceExp !== undefined ? !!forceExp : !state.expanded;
        if (next === state.expanded) return;

        const vw = window.innerWidth || 1280;
        const vh = window.innerHeight || 720;
        if (next) {
            state.restoreGeo = state.winGeo ? Object.assign({}, state.winGeo) : captureCurrentRect();
            const expW = Math.min(860, vw - 32);
            const expH = Math.min(820, vh - 36);
            state.winGeo = {
                left: Math.max(16, Math.round((vw - expW) / 2)),
                top: Math.max(16, Math.round((vh - expH) / 2)),
                width: expW,
                height: expH,
            };
            state.expanded = true;
        } else {
            state.expanded = false;
            state.winGeo = state.restoreGeo ? Object.assign({}, state.restoreGeo) : null;
        }
        applyWindowGeometry();
        saveWindowState();
    }

    function resetWindowGeometry() {
        state.expanded = false;
        state.winGeo = null;
        state.restoreGeo = null;
        localStorage.removeItem(STORAGE_KEYS.winGeo);
        applyWindowGeometry();
    }

    // Header Drag Interaction (Desktop > 640px)
    header.addEventListener('pointerdown', (e) => {
        if (window.innerWidth <= 640 || e.button > 0) return;
        if (e.target && e.target.closest('button, input, select, textarea, a, .tdc-cop-mode-switch')) return;

        const rect = panel.getBoundingClientRect();
        const startGeo = {
            left: Math.round(rect.left),
            top: Math.round(rect.top),
            width: Math.round(rect.width),
            height: Math.round(rect.height),
        };
        const startX = e.clientX;
        const startY = e.clientY;
        let moved = false;

        panel.classList.add('is-interacting', 'is-dragging');
        if (header.setPointerCapture) {
            try { header.setPointerCapture(e.pointerId); } catch (_err) {}
        }

        const onMove = (ev) => {
            const dx = ev.clientX - startX;
            const dy = ev.clientY - startY;
            if (!moved && Math.abs(dx) < 3 && Math.abs(dy) < 3) return;
            moved = true;
            const vw = window.innerWidth || 1280;
            const vh = window.innerHeight || 720;
            const nextL = Math.max(8, Math.min(startGeo.left + dx, vw - startGeo.width - 8));
            const nextT = Math.max(8, Math.min(startGeo.top + dy, vh - Math.min(startGeo.height, vh - 16) - 8));
            state.winGeo = { left: nextL, top: nextT, width: startGeo.width, height: startGeo.height };
            if (state.expanded) state.expanded = false;
            panel.style.left = nextL + 'px';
            panel.style.top = nextT + 'px';
            panel.style.right = 'auto';
            panel.style.bottom = 'auto';
            panel.style.width = startGeo.width + 'px';
            panel.style.height = startGeo.height + 'px';
        };

        const onUp = () => {
            panel.classList.remove('is-interacting', 'is-dragging');
            window.removeEventListener('pointermove', onMove, true);
            window.removeEventListener('pointerup', onUp, true);
            window.removeEventListener('pointercancel', onUp, true);
            if (moved) {
                applyWindowGeometry();
                saveWindowState();
            }
        };

        window.addEventListener('pointermove', onMove, true);
        window.addEventListener('pointerup', onUp, true);
        window.addEventListener('pointercancel', onUp, true);
    });

    header.addEventListener('dblclick', (e) => {
        if (window.innerWidth <= 640) return;
        if (e.target && e.target.closest('button, .tdc-cop-mode-switch')) return;
        setExpanded();
    });

    // 8-Direction Resize Interaction (Desktop > 640px)
    panel.querySelectorAll('.tdc-cop-resizer').forEach((handle) => {
        handle.addEventListener('pointerdown', (e) => {
            if (window.innerWidth <= 640 || e.button > 0) return;
            e.preventDefault();
            e.stopPropagation();
            const dir = handle.getAttribute('data-resize-dir') || '';
            const rect = panel.getBoundingClientRect();
            const start = {
                left: rect.left,
                top: rect.top,
                width: rect.width,
                height: rect.height,
                x: e.clientX,
                y: e.clientY,
            };
            panel.classList.add('is-interacting');
            if (handle.setPointerCapture) {
                try { handle.setPointerCapture(e.pointerId); } catch (_err) {}
            }

            const onMove = (ev) => {
                const vw = window.innerWidth || 1280;
                const vh = window.innerHeight || 720;
                const minW = 320;
                const minH = 300;
                const dx = ev.clientX - start.x;
                const dy = ev.clientY - start.y;

                let left = start.left;
                let top = start.top;
                let width = start.width;
                let height = start.height;

                if (dir.includes('e')) {
                    width = Math.max(minW, Math.min(start.width + dx, vw - left - 8));
                }
                if (dir.includes('s')) {
                    height = Math.max(minH, Math.min(start.height + dy, vh - top - 8));
                }
                if (dir.includes('w')) {
                    const maxShift = start.width - minW;
                    const clampedShift = Math.max(-(start.left - 8), Math.min(dx, maxShift));
                    left = start.left + clampedShift;
                    width = start.width - clampedShift;
                }
                if (dir.includes('n')) {
                    const maxShift = start.height - minH;
                    const clampedShift = Math.max(-(start.top - 8), Math.min(dy, maxShift));
                    top = start.top + clampedShift;
                    height = start.height - clampedShift;
                }

                state.expanded = false;
                state.winGeo = {
                    left: Math.round(left),
                    top: Math.round(top),
                    width: Math.round(width),
                    height: Math.round(height),
                };
                panel.style.left = state.winGeo.left + 'px';
                panel.style.top = state.winGeo.top + 'px';
                panel.style.right = 'auto';
                panel.style.bottom = 'auto';
                panel.style.width = state.winGeo.width + 'px';
                panel.style.height = state.winGeo.height + 'px';
            };

            const onUp = () => {
                panel.classList.remove('is-interacting');
                window.removeEventListener('pointermove', onMove, true);
                window.removeEventListener('pointerup', onUp, true);
                window.removeEventListener('pointercancel', onUp, true);
                applyWindowGeometry();
                saveWindowState();
            };

            window.addEventListener('pointermove', onMove, true);
            window.addEventListener('pointerup', onUp, true);
            window.addEventListener('pointercancel', onUp, true);
        });
    });

    window.addEventListener('resize', () => {
        if (state.isOpen) applyWindowGeometry();
    });

    function togglePanel(forceOpen) {
        const next = forceOpen !== undefined ? !!forceOpen : !state.isOpen;
        state.isOpen = next;
        panel.hidden = !next;
        fab.setAttribute('aria-expanded', next ? 'true' : 'false');
        localStorage.setItem(STORAGE_KEYS.open, next ? '1' : '0');
        if (next) {
            applyWindowGeometry();
            root.setAttribute('data-cop-theme', detectIsDark() ? 'dark' : 'light');
            refreshStatus();
            if (!state.showSettings) {
                setTimeout(() => inputEl.focus(), 40);
            }
        }
    }

    // Event bindings (Minimize & Exit merged -> collapses directly back to TDC Copilot AI pill)
    fab.addEventListener('click', () => togglePanel());
    btnMinimize.addEventListener('click', () => togglePanel(false));
    btnExpand.addEventListener('click', () => setExpanded());
    btnClear.addEventListener('click', () => seedWelcomeMessage(true));
    btnSettings.addEventListener('click', () => openSettingsView(!state.showSettings));
    providerChip.addEventListener('click', () => openSettingsView(!state.showSettings));
    byokLink.addEventListener('click', () => openSettingsView(!state.showSettings));
    btnBackChat.addEventListener('click', () => openSettingsView(false));

    selProv.addEventListener('change', () => populateModelSelect());

    btnSaveByok.addEventListener('click', async () => {
        const isAdminUser = Boolean(state.status && state.status.can_user_admin);
        const rawKey = inpKey.value.trim();

        if (isAdminUser && chkGlobal && chkGlobal.checked) {
            let targetProv = selProv.value || (state.status && state.status.provider) || 'gemini';
            if (rawKey.startsWith('AIza') && (!selProv.value || selProv.value === 'omniroute') && !inpBase.value.trim()) {
                targetProv = 'gemini';
            }
            const payload = { ai_provider: targetProv };
            if (targetProv === 'gemini' && selModel.value) payload.ai_gemini_model = selModel.value;
            if (targetProv === 'omniroute' && selModel.value) payload.ai_omniroute_model = selModel.value;
            if (targetProv === 'omniroute' && inpBase.value.trim()) payload.ai_omniroute_base_url = inpBase.value.trim();
            if (rawKey) payload.ai_api_key = rawKey;

            btnSaveByok.disabled = true;
            setStatusAlert.hidden = false;
            setStatusAlert.className = 'tdc-cop-alert';
            setStatusAlert.textContent = 'Menyimpan konfigurasi global ke server...';
            try {
                const headers = { 'Content-Type': 'application/json' };
                const csrf = getCsrfToken();
                if (csrf) headers['X-CSRF-Token'] = csrf;
                const resp = await fetch(apiPath('/api/ai/settings'), {
                    method: 'POST',
                    credentials: 'same-origin',
                    headers,
                    body: JSON.stringify(payload),
                });
                const data = await resp.json().catch(() => ({}));
                if (!resp.ok) {
                    throw new Error(data.detail || data.message || ('HTTP ' + resp.status));
                }
                localStorage.removeItem(STORAGE_KEYS.provider);
                localStorage.removeItem(STORAGE_KEYS.model);
                localStorage.removeItem(STORAGE_KEYS.baseUrl);
                localStorage.removeItem(STORAGE_KEYS.apiKey);
                try { sessionStorage.removeItem(STORAGE_KEYS.apiKey); } catch (_e) { /* noop */ }
                inpKey.value = '';
                setStatusAlert.className = 'tdc-cop-alert is-ok';
                setStatusAlert.textContent = 'Konfigurasi Global Server disimpan terenkripsi untuk semua user & tamu.';
                await refreshStatus();
                await loadAdminServerAiSettings();
            } catch (err) {
                setStatusAlert.className = 'tdc-cop-alert is-err';
                setStatusAlert.textContent = 'Gagal menyimpan Global Server: ' + (err.message || err);
            } finally {
                btnSaveByok.disabled = false;
            }
            return;
        }

        if (rawKey) {
            if (selProv.value) localStorage.setItem(STORAGE_KEYS.provider, selProv.value);
            else localStorage.removeItem(STORAGE_KEYS.provider);

            if (selModel.value) localStorage.setItem(STORAGE_KEYS.model, selModel.value);
            else localStorage.removeItem(STORAGE_KEYS.model);

            if (inpBase.value.trim()) localStorage.setItem(STORAGE_KEYS.baseUrl, inpBase.value.trim());
            else localStorage.removeItem(STORAGE_KEYS.baseUrl);

            try {
                sessionStorage.setItem(STORAGE_KEYS.apiKey, rawKey);
                localStorage.removeItem(STORAGE_KEYS.apiKey);
            } catch (_e) { /* noop */ }
            setStatusAlert.hidden = false;
            setStatusAlert.className = 'tdc-cop-alert is-ok';
            setStatusAlert.textContent = 'Preferensi & API Key sesi (sessionStorage) disimpan aman di browser Anda.';
        } else {
            localStorage.removeItem(STORAGE_KEYS.provider);
            localStorage.removeItem(STORAGE_KEYS.model);
            localStorage.removeItem(STORAGE_KEYS.baseUrl);
            localStorage.removeItem(STORAGE_KEYS.apiKey);
            try { sessionStorage.removeItem(STORAGE_KEYS.apiKey); } catch (_e) { /* noop */ }
            setStatusAlert.hidden = false;
            setStatusAlert.className = 'tdc-cop-alert is-ok';
            setStatusAlert.textContent = 'Menggunakan konfigurasi Default Server TDC (tanpa override BYOK lokal).';
        }
        await refreshStatus();
    });

    btnClearGlobal.addEventListener('click', async () => {
        const st = state.status || {};
        if (!st.can_user_admin) return;
        btnClearGlobal.disabled = true;
        setStatusAlert.hidden = false;
        setStatusAlert.className = 'tdc-cop-alert';
        setStatusAlert.textContent = 'Menghapus Global Override API Key dari server...';
        try {
            const headers = { 'Content-Type': 'application/json' };
            const csrf = getCsrfToken();
            if (csrf) headers['X-CSRF-Token'] = csrf;
            const resp = await fetch(apiPath('/api/ai/settings'), {
                method: 'POST',
                credentials: 'same-origin',
                headers,
                body: JSON.stringify({ clear_ai_api_key: true }),
            });
            const data = await resp.json().catch(() => ({}));
            if (!resp.ok) {
                throw new Error(data.detail || data.message || ('HTTP ' + resp.status));
            }
            inpKey.value = '';
            try { sessionStorage.removeItem(STORAGE_KEYS.apiKey); } catch (_e) { /* noop */ }
            localStorage.removeItem(STORAGE_KEYS.apiKey);
            setStatusAlert.className = 'tdc-cop-alert is-ok';
            setStatusAlert.textContent = 'Global Override API Key berhasil dihapus dari server.';
            await refreshStatus();
            await loadAdminServerAiSettings();
        } catch (err) {
            setStatusAlert.className = 'tdc-cop-alert is-err';
            setStatusAlert.textContent = 'Gagal menghapus Global Override: ' + (err.message || err);
        } finally {
            btnClearGlobal.disabled = false;
        }
    });

    btnResetByok.addEventListener('click', async () => {
        localStorage.removeItem(STORAGE_KEYS.provider);
        localStorage.removeItem(STORAGE_KEYS.model);
        localStorage.removeItem(STORAGE_KEYS.apiKey);
        localStorage.removeItem(STORAGE_KEYS.baseUrl);
        try { sessionStorage.removeItem(STORAGE_KEYS.apiKey); } catch (_e) { /* noop */ }
        selProv.value = '';
        inpBase.value = '';
        inpKey.value = '';
        populateModelSelect();
        setStatusAlert.hidden = false;
        setStatusAlert.className = 'tdc-cop-alert is-ok';
        setStatusAlert.textContent = 'Direset ke konfigurasi default server.';
        await refreshStatus();
    });

    btnTestConn.addEventListener('click', async () => {
        btnTestConn.disabled = true;
        setStatusAlert.hidden = false;
        setStatusAlert.className = 'tdc-cop-alert';
        setStatusAlert.textContent = 'Menguji konektivitas ke provider...';
        try {
            const resp = await fetch(apiPath('/api/ai/test-connection'), {
                method: 'POST',
                credentials: 'same-origin',
                headers: buildHeaders(true),
                body: JSON.stringify({
                    provider: selProv.value || undefined,
                    model: selModel.value || undefined,
                    base_url: inpBase.value.trim() || undefined,
                    api_key: inpKey.value.trim() || undefined,
                }),
            });
            const data = await resp.json().catch(() => ({}));
            setStatusAlert.className = 'tdc-cop-alert ' + (data.ok ? 'is-ok' : 'is-err');
            setStatusAlert.textContent =
                (data.ok ? 'Terhubung (' + (data.latency_ms || 0) + ' ms · ' + data.provider + '/' + data.model + '): ' : 'Gagal: ') +
                (data.message || 'Status tidak diketahui');
        } catch (err) {
            setStatusAlert.className = 'tdc-cop-alert is-err';
            setStatusAlert.textContent = 'Gagal menguji koneksi: ' + (err.message || err);
        } finally {
            btnTestConn.disabled = false;
        }
    });

    footer.addEventListener('submit', (e) => {
        e.preventDefault();
        submitChat();
    });

    inputEl.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            submitChat();
        }
    });

    inputEl.addEventListener('input', () => {
        inputEl.style.height = 'auto';
        inputEl.style.height = Math.min(108, inputEl.scrollHeight) + 'px';
    });

    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && state.isOpen) {
            if (state.showSettings) openSettingsView(false);
            else togglePanel(false);
        }
    });

    // Observe theme changes on html[data-theme], body, and #app (.v-application.theme--dark)
    const syncCopTheme = () => {
        root.setAttribute('data-cop-theme', detectIsDark() ? 'dark' : 'light');
    };
    const themeObs = new MutationObserver(syncCopTheme);
    themeObs.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme', 'class'] });
    themeObs.observe(document.body, { attributes: true, attributeFilter: ['data-theme', 'class'] });
    const appHost = document.getElementById('app') || document.querySelector('.v-application');
    if (appHost) {
        themeObs.observe(appHost, { attributes: true, attributeFilter: ['class', 'data-theme'] });
    }

    function handleAuthChange(reason) {
        if (reason === 'logout') {
            if (state.lastAuthUserKey) {
                clearStoredUserChat(state.lastAuthUserKey);
                state.lastAuthUserKey = '';
            }
            try {
                sessionStorage.removeItem(STORAGE_KEYS.apiKey);
                localStorage.removeItem(STORAGE_KEYS.apiKey);
            } catch (_e) { /* noop */ }
            if (inpKey) inpKey.value = '';
            clearAllAuthenticatedChats();
            state.activeUserKey = 'guest';
            loadChatHistoryForUser('guest');
            seedWelcomeMessage(false);
        }
        state.status = null;
        if (state.isOpen) refreshStatus();
    }

    window.addEventListener('storage', (e) => {
        if (e.key === 'pln_tdc_token' || e.key === 'access_token') {
            handleAuthChange(e.newValue ? 'login' : 'logout');
        } else if (e.key === 'dark_theme' || e.key === 'pln_theme') {
            root.setAttribute('data-cop-theme', detectIsDark() ? 'dark' : 'light');
        } else if (e.key && e.key === getChatStorageKey(getActiveUserKey())) {
            loadChatHistoryForUser(getActiveUserKey());
        }
    });

    window.addEventListener('tdc-auth-changed', (ev) => {
        const action = ev && ev.detail && ev.detail.action ? ev.detail.action : '';
        handleAuthChange(action);
    });

    // Expose tiny bridge for external hooks
    window.TdcCopilot = {
        open: () => togglePanel(true),
        close: () => togglePanel(false),
        minimize: () => togglePanel(false),
        expand: (v) => setExpanded(v),
        resetWindow: resetWindowGeometry,
        refreshStatus,
        clearChat: () => seedWelcomeMessage(true),
    };

    // Init (status dimuat lazy saat widget Copilot dibuka untuk menghemat request awal)
    updateWindowActionIcons();
    syncUnifiedComposer();
    loadChatHistoryForUser(state.activeUserKey);
    if (localStorage.getItem(STORAGE_KEYS.open) === '1') {
        togglePanel(true);
    }
})();
