import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';

const indexHtmlPath = path.resolve('views/reservasi/index.html');
const indexHtml = fs.readFileSync(indexHtmlPath, 'utf8');

function extractSnippet(startMarker, endMarker) {
    const start = indexHtml.indexOf(startMarker);
    assert.ok(start !== -1, `Missing start marker: ${startMarker}`);
    const end = indexHtml.indexOf(endMarker, start);
    assert.ok(end !== -1, `Missing end marker: ${endMarker}`);
    return indexHtml.slice(start, end);
}

const amenitiesSrc = extractSnippet('getRoomAmenities(room) {', 'openPillarTarget(pillar) {');
const iconSrc = extractSnippet('getRoomIcon(name, kategori) {', 'showEvent({ nativeEvent, event }) {');
const filterSrc = extractSnippet('function _hmFilterRooms(', 'function _hmSyncDocumentTheme(');

const methods = vm.runInNewContext(`({ ${amenitiesSrc} ${iconSrc} })`);
const _hmFilterRooms = vm.runInNewContext(`${filterSrc} _hmFilterRooms;`);

test('getRoomAmenities displays all facilities without slicing to 3 and cleans conjunctions', () => {
    const items = methods.getRoomAmenities({
        room_nama: 'Simulator PLTU',
        room_kategori: 'Simulator',
        room_fasilitas: 'AC, Proyektor, LCD HD, Kursi, Meja, Flipchart, Papan Tulis, Pointer, dan Akses WIFI, & Instruktur Simulator, AC',
    });
    assert.deepEqual(Array.from(items), [
        'AC',
        'Proyektor',
        'LCD HD',
        'Kursi',
        'Meja',
        'Flipchart',
        'Papan Tulis',
        'Pointer',
        'Akses WIFI',
        'Instruktur Simulator',
    ]);
});

test('getRoomAmenities falls back using room_kategori before room_nama', () => {
    const items = methods.getRoomAmenities({
        room_nama: 'Ruang 999',
        room_kategori: 'Workshop',
        room_fasilitas: '',
    });
    assert.deepEqual(Array.from(items), ['Bengkel Praktik K3', 'Alat Uji', 'Wi-Fi PLN']);
    const classItems = methods.getRoomAmenities({
        room_nama: 'Ruang 202',
        room_kategori: 'Kelas & Auditorium',
        room_fasilitas: '',
    });
    assert.deepEqual(Array.from(classItems), ['AC & Proyektor', 'Papan Tulis', 'Wi-Fi PLN']);
});

test('getRoomIcon prioritizes room_kategori over room_nama', () => {
    assert.equal(methods.getRoomIcon('Ruang 301', 'Simulator'), 'mdi-monitor');
    assert.equal(methods.getRoomIcon('Ruang 302', 'Workshop'), 'mdi-tools');
    assert.equal(methods.getRoomIcon('Ruang Auditorium', ''), 'mdi-theater');
    assert.equal(methods.getRoomIcon('Ruang Biasa', 'Kelas & Auditorium'), 'mdi-chair-school');
});

test('_hmFilterRooms matches search queries inside room_fasilitas', () => {
    const rooms = [
        { room_id: 9, room_nama: 'Workshop Instrument', room_lantai: '1', room_kategori: 'Workshop', room_lokasi: 'Lantai 1 · Gedung TDC', room_fasilitas: 'AC, Tools dan Alat Uji Praktik' },
        { room_id: 13, room_nama: 'Ruang Auditorium', room_lantai: '2', room_kategori: 'Kelas & Auditorium', room_lokasi: 'Lantai 2 · Gedung TDC', room_fasilitas: 'Audio Konferensi, Kursi Bioskop' },
    ];
    const res = _hmFilterRooms(rooms, 'all', 'all', 'kursi bioskop');
    assert.equal(res.length, 1);
    assert.equal(res[0].room_id, 13);
});
