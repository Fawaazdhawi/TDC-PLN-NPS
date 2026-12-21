/* ============================================================================
 * KATEGORI        : FRONTEND UTIL - DRAG & DROP FOLDER & FILTER EKSTENSI
 * FUNGSI          : Menelusuri berkas & folder bersarang dari DataTransfer
 *                   (termasuk loop pagination readEntries() Chromium >100 entri),
 *                   melewati berkas sampah/temp OS, mengurutkan deterministik,
 *                   dan memfilter berdasarkan ekstensi (.xlsx, .csv, .pdf, dll.).
 * CARI            : [CARI: drag drop folder, webkitGetAsEntry, readEntries, filterFilesByExtensions]
 * TITIK UBAH UTAMA: extractFilesFromDataTransfer, filterFilesByExtensions, getFileRelativePath
 * ============================================================================ */

const IGNORED_FILE_RE = /^(~\$|\._|\.DS_Store$|Thumbs\.db$|desktop\.ini$)/i;

/** Kembalikan path relatif berkas (jika berasal dari folder) atau nama berkas biasa. */
export function getFileRelativePath(file) {
  if (!file) return '';
  const rel = file._relPath || file.webkitRelativePath || file.name || '';
  return String(rel).replace(/^\/+/, '');
}

function attachRelPath(file, relPath) {
  if (!file) return file;
  const clean = String(relPath || file.webkitRelativePath || file.name || '').replace(/^\/+/, '');
  try {
    Object.defineProperty(file, '_relPath', { value: clean, configurable: true, enumerable: false });
  } catch {
    file._relPath = clean;
  }
  return file;
}

function readAllDirectoryEntries(dirReader) {
  return new Promise((resolve) => {
    const all = [];
    const readBatch = () => {
      dirReader.readEntries(
        (entries) => {
          if (!entries || !entries.length) {
            resolve(all);
            return;
          }
          for (const e of entries) all.push(e);
          // Loop sampai readEntries() kosong (menghindari batas 100 entri Chromium)
          readBatch();
        },
        () => resolve(all),
      );
    };
    readBatch();
  });
}

function entryToFile(entry) {
  return new Promise((resolve) => {
    entry.file(
      (file) => resolve(file),
      () => resolve(null),
    );
  });
}

async function traverseEntry(entry, prefix = '') {
  if (!entry) return [];
  if (entry.isFile) {
    const f = await entryToFile(entry);
    if (!f) return [];
    const rel = prefix ? `${prefix}/${f.name}` : f.name;
    return [attachRelPath(f, rel)];
  }
  if (entry.isDirectory) {
    const reader = entry.createReader();
    const children = await readAllDirectoryEntries(reader);
    const nextPrefix = prefix ? `${prefix}/${entry.name}` : entry.name;
    const collected = [];
    for (const child of children) {
      const nested = await traverseEntry(child, nextPrefix);
      for (const f of nested) collected.push(f);
    }
    return collected;
  }
  return [];
}

/**
 * Ekstrak seluruh File dari DataTransfer, termasuk isi folder bersarang.
 * Fallback ke Array.from(dataTransfer.files) bila webkitGetAsEntry tidak tersedia.
 */
export async function extractFilesFromDataTransfer(dataTransfer) {
  if (!dataTransfer) return [];
  const items = dataTransfer.items ? Array.from(dataTransfer.items) : [];
  const hasEntryApi = items.some((it) => typeof it?.webkitGetAsEntry === 'function');

  if (!hasEntryApi) {
    return Array.from(dataTransfer.files || []).map((f) => attachRelPath(f, f.webkitRelativePath || f.name));
  }

  const files = [];
  for (const item of items) {
    if (item.kind && item.kind !== 'file') continue;
    const entry = typeof item.webkitGetAsEntry === 'function' ? item.webkitGetAsEntry() : null;
    if (entry) {
      const found = await traverseEntry(entry, '');
      for (const f of found) files.push(f);
    } else if (typeof item.getAsFile === 'function') {
      const f = item.getAsFile();
      if (f) files.push(attachRelPath(f, f.webkitRelativePath || f.name));
    }
  }

  if (!files.length && dataTransfer.files && dataTransfer.files.length) {
    return Array.from(dataTransfer.files).map((f) => attachRelPath(f, f.webkitRelativePath || f.name));
  }

  files.sort((a, b) => getFileRelativePath(a).localeCompare(getFileRelativePath(b), 'id', { numeric: true, sensitivity: 'base' }));
  return files;
}

/**
 * Filter daftar File berdasarkan ekstensi yang diizinkan (case-insensitive),
 * melewati berkas temporer/sistem OS (`~$*`, `._*`, `.DS_Store`, `Thumbs.db`),
 * dan mengurutkan hasilnya secara deterministik berdasarkan path relatif.
 */
export function filterFilesByExtensions(files, allowedExts) {
  const list = Array.from(files || []);
  const normExts = (allowedExts || []).map((e) => {
    const s = String(e || '').trim().toLowerCase();
    return s.startsWith('.') ? s : `.${s}`;
  });
  const matched = [];
  let skippedCount = 0;

  for (const f of list) {
    const name = String(f?.name || '').trim();
    if (!name || IGNORED_FILE_RE.test(name)) {
      skippedCount += 1;
      continue;
    }
    const low = name.toLowerCase();
    if (normExts.some((ext) => low.endsWith(ext))) {
      matched.push(f);
    } else {
      skippedCount += 1;
    }
  }

  matched.sort((a, b) => getFileRelativePath(a).localeCompare(getFileRelativePath(b), 'id', { numeric: true, sensitivity: 'base' }));
  return { matched, skippedCount };
}
