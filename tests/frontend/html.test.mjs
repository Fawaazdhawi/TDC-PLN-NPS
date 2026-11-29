/* ============================================================================
 * KATEGORI        : TESTING - FRONTEND ESCAPE HTML & SANITASI (NODE)
 * FUNGSI          : Pengujian unit utilitas escape HTML (esc), tagged template
 *                   html/raw anti-XSS, dan pemformat ukuran kb().
 * CARI            : [CARI: unit test escape HTML, anti-XSS frontend, tagged template html, raw, kb]
 * TITIK UBAH UTAMA: esc, html, raw, kb
 * ============================================================================ */

// Unit test escape HTML & template aman (mencegah XSS dari data server / nama berkas).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { esc, html, raw, kb } from '../../public/js/utils/html.js';

test('esc meng-escape karakter berbahaya', () => {
  assert.equal(esc('<img src=x onerror="alert(1)">'), '&lt;img src=x onerror=&quot;alert(1)&quot;&gt;');
  assert.equal(esc("O'Neil & Co"), 'O&#39;Neil &amp; Co');
  assert.equal(esc(null), '');
  assert.equal(esc(0), '0');
});

test('html`` meng-escape interpolasi kecuali raw()', () => {
  const nama = '<script>x</script>';
  assert.equal(String(html`<b>${nama}</b>`), '<b>&lt;script&gt;x&lt;/script&gt;</b>');
  assert.equal(String(html`<i>${raw('<u>ok</u>')}</i>`), '<i><u>ok</u></i>');
  assert.equal(String(html`<ul>${['<a>', raw('<li>')]}</ul>`), '<ul>&lt;a&gt;<li></ul>');
});

test('kb membulatkan ukuran', () => {
  assert.equal(kb(512000), '500 KB');
  assert.equal(kb(undefined), '0 KB');
});
