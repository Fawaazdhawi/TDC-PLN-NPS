import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

const ROOT = process.cwd();

test('VIEW_ACCESS restricts kodeEllipse to admin & staff and keeps viewer_all pure view-only', () => {
  const sessionSrc = fs.readFileSync(path.join(ROOT, 'public/js/core/session.js'), 'utf8');
  assert.match(sessionSrc, /admin:\s*\[[^\]]*'kodeEllipse'/);
  assert.match(sessionSrc, /staff:\s*\[[^\]]*'kodeEllipse'/);
  assert.match(sessionSrc, /manajemen:\s*\[(?![^\]]*'kodeEllipse')[^\]]*\]/);
  assert.match(sessionSrc, /viewer:\s*\['dataPribadi'\]/);
  assert.match(sessionSrc, /viewer_all:\s*\['dataPribadi',\s*'sertifikasi',\s*'history',\s*'sertifikatEksternal',\s*'pelatihan',\s*'pegawai'\]/);
  assert.match(sessionSrc, /ROLE_LABEL[\s\S]*viewer_all:/);
});

test('Kode Ellipse UI uses zero inline event handlers and exposes all 3 sub-tabs', () => {
  const html = fs.readFileSync(path.join(ROOT, 'views/index.html'), 'utf8');
  assert.match(html, /id="nav-kodeEllipse"/);
  assert.match(html, /id="view-kodeEllipse"/);
  assert.match(html, /id="ellipse-panel-records"/);
  assert.match(html, /id="ellipse-panel-catalog"/);
  assert.match(html, /id="ellipse-panel-missing"/);
  assert.match(html, /id="ellipseExportMode"[^>]*class="tab-action-select"/);
  assert.match(html, /class="inline-check tab-action-check"/);
  assert.match(html, /value="invalid"/);
  assert.doesNotMatch(html, /\son(click|change|input|submit)=/i);

  const css = fs.readFileSync(path.join(ROOT, 'public/css/app.css'), 'utf8');
  assert.match(css, /\.tab-action-select\b/);
  assert.doesNotMatch(css, /(linear|radial|conic)-gradient/i);

  const modSrc = fs.readFileSync(path.join(ROOT, 'public/js/features/kode_ellipse.js'), 'utf8');
  assert.match(modSrc, /export function initKodeEllipse/);
  assert.match(modSrc, /\/api\/kode-ellipse\/export-for-nps/);
  assert.match(modSrc, /\/api\/kode-ellipse\/catalog/);
  assert.match(modSrc, /\/api\/kode-ellipse\/missing/);
  assert.match(modSrc, /\/api\/kode-ellipse\/assign/);
});
