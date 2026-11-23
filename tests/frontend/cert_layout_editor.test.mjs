import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  PAGE_W_PT,
  PAGE_H_PT,
  LAYER_META,
  DEFAULT_V2_LAYOUT,
  normalizeLayoutToV2,
  pxToPt,
  ptToPx,
  computeSnapPosition,
  HistoryStack,
} from '../../public/js/features/cert_layout_math.js';

test('normalizeLayoutToV2 melengkapi 14 layer & menjaga koordinat v1 lama', () => {
  assert.equal(LAYER_META.length, 14);
  const v1 = {
    nomor: { x: 250, y: 120, size: 12, align: 'left' },
    show_subtitle: true,
    show_signer: false,
    cover_nomor_box: true,
    qr_code: { x: 600, y: 420, size: 80, caption: 'Cek QR', with_logo: false },
  };
  const v2 = normalizeLayoutToV2(v1);
  assert.equal(v2.layout_version, 2);
  assert.equal(v2.nomor.x, 250);
  assert.equal(v2.nomor.y, 120);
  assert.equal(v2.nomor.align, 'left');
  assert.equal(v2.nomor.bold, true);
  assert.equal(v2.nomor.color, '#0D0D0D');
  assert.equal(v2.show_subtitle, true);
  assert.equal(v2.subtitle.visible, true);
  assert.equal(v2.show_signer, false);
  assert.equal(v2.signer.visible, false);
  assert.equal(v2.cover_nomor_box, true);
  assert.equal(v2.cover_nomor_rect.visible, true);
  assert.equal(v2.qr_code.size, 80);
  assert.equal(v2.qr_code.with_logo, false);
  assert.equal(v2.qr_with_logo, false);
  assert.equal(v2.nama.color, '#0A2652');
});

test('pxToPt dan ptToPx mengonversi proporsional terhadap lebar kanvas A4 Landscape', () => {
  const canvasW = 1262.88; // 1.5x dari 841.92
  assert.equal(pxToPt(canvasW / 2, canvasW), 420.96);
  assert.equal(ptToPx(PAGE_W_PT, canvasW), 1262.88);
  assert.equal(pxToPt(100, 0), 0);
  assert.equal(ptToPx(100, -10), 0);
});

test('computeSnapPosition melakukan snap ke sumbu tengah, margin, & layer lain, serta menghormati Alt', () => {
  const center = computeSnapPosition({
    key: 'nama',
    nextX: 419.1,
    nextY: 299.2,
    allItems: [],
  });
  assert.equal(center.x, 420.96);
  assert.equal(center.y, round2(PAGE_H_PT / 2));
  assert.equal(center.guides.length, 2);
  assert.equal(center.guides[0].kind, 'center');

  const aligned = computeSnapPosition({
    key: 'nid',
    nextX: 198.5,
    nextY: 140.0,
    allItems: [
      { key: 'nama', x: 200.0, y: 110.0, visible: true },
      { key: 'judul', x: 300.0, y: 142.0, visible: true },
    ],
  });
  assert.equal(aligned.x, 200.0);
  assert.equal(aligned.y, 142.0);
  assert.ok(aligned.guides.some((g) => g.kind === 'align'));

  const bypassed = computeSnapPosition({
    key: 'nama',
    nextX: 419.1,
    nextY: 299.2,
    allItems: [],
    disableSnap: true,
  });
  assert.equal(bypassed.x, 419.1);
  assert.equal(bypassed.y, 299.2);
  assert.equal(bypassed.guides.length, 0);
});

function round2(n) {
  return Math.round(n * 100) / 100;
}

test('HistoryStack menangani push, undo, redo, branch truncation, & batas maxSize', () => {
  const base = normalizeLayoutToV2(DEFAULT_V2_LAYOUT);
  const hist = new HistoryStack(base, 3);
  assert.equal(hist.canUndo(), false);
  assert.equal(hist.canRedo(), false);

  const s1 = { ...base, nama: { ...base.nama, y: 260 } };
  const s2 = { ...base, nama: { ...base.nama, y: 270 } };
  const s3 = { ...base, nama: { ...base.nama, y: 280 } };
  assert.equal(hist.push(s1), true);
  assert.equal(hist.push(s1), false); // duplikat tidak didorong
  assert.equal(hist.push(s2), true);
  assert.equal(hist.push(s3), true); // kapasitas max 3 -> base digeser keluar

  assert.equal(hist.canUndo(), true);
  const u1 = hist.undo();
  assert.equal(u1.nama.y, 270);
  assert.equal(hist.canRedo(), true);

  // Push cabang baru membuang redo branch lama
  const sBranch = { ...base, nama: { ...base.nama, y: 315 } };
  assert.equal(hist.push(sBranch), true);
  assert.equal(hist.canRedo(), false);
  assert.equal(hist.current().nama.y, 315);

  const u2 = hist.undo();
  assert.equal(u2.nama.y, 270);
  const r1 = hist.redo();
  assert.equal(r1.nama.y, 315);
});
