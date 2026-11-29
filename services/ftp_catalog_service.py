# ============================================================================
# KATEGORI        : BACKEND CORE [LOCKED] - REPOSITORY KATALOG ARSIP FTP
# FUNGSI          : Kontrak FtpCatalogRepository dan implementasi in-process
#                   berbasis inverted index (array + bisect_left) untuk mencari
#                   ribuan arsip sertifikat dan pelatihan dari indeks FTP Synology.
# CARI            : [CARI: katalog FTP, synology arsip, pencarian arsip FTP, FtpCatalogRepository, search_ftp_catalog]
# TITIK UBAH UTAMA: FtpCatalogRepository, InProcessFtpCatalogRepository, get_ftp_catalog_repository, get_ftp_catalog_summary, search_ftp_catalog
# ============================================================================

"""
Service Pencarian Katalog Arsip NAS/FTP Synology TDC (`synology_ftp_catalog.json` — 6.214 Folder, 82.989 File)
PIC: Ahmad Dafa Salam (Dafa)

Wave 5 Upgrade:
- Abstraksi `FtpCatalogRepository` + `InProcessFtpCatalogRepository`.
- Inverted index `O(log N)` berbasis `array('I')` + `bisect_left` pada token alfanumerik & sub-kata CamelCase.
- Mendukung konfigurasi dinamis `settings.ftp_catalog_path` / `FTP_CATALOG_PATH` dengan safe empty fallback.
"""

from abc import ABC, abstractmethod
from array import array
from bisect import bisect_left
from collections import defaultdict
import json
import os
import re
import threading
from typing import Any, Dict, List, Optional, Sequence, Set

from config.settings import settings

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG_PATH = settings.ftp_catalog_path or os.path.join(ROOT_DIR, "synology_ftp_catalog.json")

_WORD_RE = re.compile(r"[A-Za-z0-9]{2,}")
_CAMEL_OR_NUM_RE = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|[0-9]+")
_YEAR_RE = re.compile(r"\b(201[5-9]|202[0-7])\b")

# Kategori top-level resmi sesuai SYNOLOGY_FTP_CATALOG_SUMMARY.md
SYNOLOGY_CATEGORIES = [
    {"name": "Sertifikat Ketenagalistrikan", "folders": 2094, "files": 44366, "share_pct": 53.5, "resource_Focus": "D002 (SKP DJK ESDM)"},
    {"name": "Sertifikat K3", "folders": 1244, "files": 14337, "share_pct": 17.3, "resource_Focus": "D001 (Kemnaker Pembinaan & Lisensi SIO)"},
    {"name": "Sertifikat Akademi (Diklat & Pelatihan)", "folders": 913, "files": 8399, "share_pct": 10.1, "resource_Focus": "Pelatihan Internal/Eksternal"},
    {"name": "Sertifikat BNSP", "folders": 937, "files": 7648, "share_pct": 9.2, "resource_Focus": "D001 (LSP / BNSP)"},
    {"name": "Non Akademi (IHT & OJT)", "folders": 281, "files": 3749, "share_pct": 4.5, "resource_Focus": "In-House & On-Job Training"},
    {"name": "Workshop, Seminar, Sosialisasi, Webinar", "folders": 234, "files": 1976, "share_pct": 2.4, "resource_Focus": "Knowledge Sharing"},
    {"name": "Sertifikat Lingkungan", "folders": 288, "files": 964, "share_pct": 1.2, "resource_Focus": "D001 (PPA, PPU, PLB3, AMDAL)"},
    {"name": "Piagam Penghargaan", "folders": 100, "files": 825, "share_pct": 1.0, "resource_Focus": "Apresiasi"},
    {"name": "Onboarding", "folders": 25, "files": 540, "share_pct": 0.7, "resource_Focus": "Induksi Pegawai Baru"},
    {"name": "Sertifikasi Kompetensi Kerja (SKK)", "folders": 72, "files": 115, "share_pct": 0.1, "resource_Focus": "LPJK / Konstruksi"},
    {"name": "Sertifikat Kompetensi Asesor", "folders": 26, "files": 70, "share_pct": 0.1, "resource_Focus": "Asesor Kompetensi"},
]

ACTIVE_YEARS_DISTRIBUTION = {
    "2021": 3307,
    "2022": 3168,
    "2023": 3095,
    "2024": 4113,
    "2025": 3080,
    "2026": 174,
}


def _extract_year(path_str: str) -> Optional[int]:
    m = _YEAR_RE.search(path_str)
    return int(m.group(1)) if m else None


def _classify_folder_category(path_str: str) -> str:
    p = path_str.lower()
    if "ketenagalistrikan" in p or "djk" in p or "hake" in p or "lsk" in p or "skp" in p:
        return "Sertifikat Ketenagalistrikan"
    if "k3" in p or "kemnaker" in p or "kemenker" in p or "lisensi" in p or "sio" in p:
        return "Sertifikat K3"
    if "bnsp" in p or "lsp" in p:
        return "Sertifikat BNSP"
    if "lingkungan" in p or "plb3" in p or "ppa" in p or "ppu" in p or "amdal" in p:
        return "Sertifikat Lingkungan"
    if "iht" in p or "ojt" in p or "non akademi" in p:
        return "Non Akademi (IHT & OJT)"
    if "workshop" in p or "seminar" in p or "webinar" in p or "sosialisasi" in p:
        return "Workshop, Seminar, Sosialisasi, Webinar"
    if "pelatihan" in p or "diklat" in p or "akademi" in p:
        return "Sertifikat Akademi (Diklat & Pelatihan)"
    return "Arsip Sertifikat Umum"


def _tokenize_for_index(text: str) -> Set[str]:
    """Extract lowercase tokens + CamelCase/numeric subtokens for inverted index lookup."""
    tokens: Set[str] = set()
    for word in _WORD_RE.findall(text):
        low = word.lower()
        tokens.add(low)
        for sub in _CAMEL_OR_NUM_RE.findall(word):
            sub_low = sub.lower()
            if len(sub_low) >= 2:
                tokens.add(sub_low)
    return tokens


def _tokenize_query(text: str) -> List[str]:
    """Extract normalized lowercase query tokens (>= 2 chars, deduplicated while preserving order)."""
    seen: Set[str] = set()
    out: List[str] = []
    for raw_tok in re.split(r"[^a-z0-9]+", (text or "").lower()):
        if len(raw_tok) >= 2 and raw_tok not in seen:
            seen.add(raw_tok)
            out.append(raw_tok)
    return out


class FtpCatalogRepository(ABC):
    """Repository seam for Synology FTP archive search (`in-process` or future external search)."""

    @abstractmethod
    def get_summary(self) -> Dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def search(
        self,
        q: Optional[str] = None,
        nid: Optional[str] = None,
        year: Optional[int] = None,
        category: Optional[str] = None,
        limit: int = 50,
    ) -> Dict[str, Any]:
        raise NotImplementedError


class InProcessFtpCatalogRepository(FtpCatalogRepository):
    """
    In-process inverted-index repository backed by `synology_ftp_catalog.json`.
    Uses sorted vocabulary + `bisect_left` prefix search and `array('I')` posting lists
    for sub-millisecond multi-token lookups across 82,989+ entries.
    """

    def __init__(self, catalog_path: Optional[str] = None) -> None:
        self._explicit_path = catalog_path
        self._lock = threading.Lock()
        self._loaded_path: Optional[str] = None
        self._meta: Optional[Dict[str, Any]] = None
        self._entries: Optional[List[Dict[str, Any]]] = None
        self._token_postings: Dict[str, array] = {}
        self._sorted_tokens: List[str] = []
        self._year_postings: Dict[int, array] = {}
        self._cat_postings: Dict[str, array] = {}

    def _resolve_path(self) -> str:
        if self._explicit_path:
            return self._explicit_path
        env_path = os.environ.get("FTP_CATALOG_PATH")
        if env_path is not None:
            return env_path
        return settings.ftp_catalog_path or os.path.join(ROOT_DIR, "synology_ftp_catalog.json")

    def _default_missing_meta(self) -> Dict[str, Any]:
        return {
            "available": False,
            "root": "/FTP-TDC_WDC/sertifikat",
            "total_folders": 6214,
            "total_files": 82989,
            "active_2021_2026_files": 16937,
        }

    def _ensure_loaded(self) -> None:
        target_path = self._resolve_path()
        if self._entries is not None and self._loaded_path == target_path:
            return
        with self._lock:
            target_path = self._resolve_path()
            if self._entries is not None and self._loaded_path == target_path:
                return

            self._loaded_path = target_path
            self._token_postings = {}
            self._sorted_tokens = []
            self._year_postings = {}
            self._cat_postings = {}

            if not target_path or not os.path.exists(target_path):
                self._meta = self._default_missing_meta()
                self._entries = []
                return

            try:
                with open(target_path, "r", encoding="utf-8") as fp:
                    raw = json.load(fp)
                tree = raw.get("tree") or {}
                entries: List[Dict[str, Any]] = []
                temp_postings: Dict[str, array] = defaultdict(lambda: array("I"))
                year_postings: Dict[int, array] = defaultdict(lambda: array("I"))
                cat_postings: Dict[str, array] = defaultdict(lambda: array("I"))

                for folder_path, node in tree.items():
                    files = node.get("files") or []
                    if not files:
                        continue
                    cat = _classify_folder_category(folder_path)
                    cat_low = cat.lower()
                    folder_year = _extract_year(folder_path)
                    folder_tokens = _tokenize_for_index(folder_path)
                    for f in files:
                        fname = f.get("name") or ""
                        fpath = f.get("path") or f"{folder_path}/{fname}"
                        yr = _extract_year(fname) or folder_year
                        idx = len(entries)
                        search_str = f"{fname} {folder_path}".lower()
                        entries.append({
                            "name": fname,
                            "path": fpath,
                            "folder": folder_path,
                            "category": cat,
                            "year": yr,
                            "size": int(f.get("size") or 0),
                            "_search": search_str,
                        })
                        for tok in (folder_tokens | _tokenize_for_index(fname)):
                            temp_postings[tok].append(idx)
                        if yr is not None:
                            year_postings[yr].append(idx)
                        cat_postings[cat_low].append(idx)

                self._token_postings = dict(temp_postings)
                self._sorted_tokens = sorted(self._token_postings.keys())
                self._year_postings = dict(year_postings)
                self._cat_postings = dict(cat_postings)
                self._meta = {
                    "available": True,
                    "root": raw.get("root", "/FTP-TDC_WDC/sertifikat"),
                    "scanned_at": raw.get("scanned_at"),
                    "total_folders": int(raw.get("total_folders", len(tree))),
                    "total_files": int(raw.get("total_files", len(entries))),
                    "active_2021_2026_files": 16937,
                }
                self._entries = entries
            except Exception:
                self._meta = self._default_missing_meta()
                self._entries = []

    def _prefix_candidates(self, token: str) -> Set[int]:
        """Collect all entry indices whose indexed token starts with `token` via O(log V) bisect."""
        candidates: Set[int] = set()
        pos = bisect_left(self._sorted_tokens, token)
        n = len(self._sorted_tokens)
        while pos < n:
            vocab_tok = self._sorted_tokens[pos]
            if not vocab_tok.startswith(token):
                break
            candidates.update(self._token_postings[vocab_tok])
            pos += 1
        return candidates

    def _candidate_indices(
        self,
        tokens: Sequence[str],
        year: Optional[int],
        cat_filter: str,
    ) -> Optional[List[int]]:
        """
        Compute narrowed candidate indices using inverted-index posting intersection.
        Returns sorted list of candidate indices, or None to indicate scan all (no narrowing key).
        """
        sets: List[Set[int]] = []
        if year:
            yr_arr = self._year_postings.get(int(year))
            if not yr_arr:
                return []
            sets.append(set(yr_arr))

        if cat_filter:
            cat_matches: Set[int] = set()
            for k, arr in self._cat_postings.items():
                if cat_filter in k:
                    cat_matches.update(arr)
            # Also match folder/file tokens if category string is non-standard
            cat_matches.update(self._prefix_candidates(cat_filter))
            if not cat_matches:
                return []
            sets.append(cat_matches)

        for tok in tokens:
            tok_cands = self._prefix_candidates(tok)
            if not tok_cands:
                return []
            sets.append(tok_cands)

        if not sets:
            return None

        sets.sort(key=len)
        inter = set(sets[0])
        for s in sets[1:]:
            inter &= s
            if not inter:
                return []
        return sorted(inter)

    def get_summary(self) -> Dict[str, Any]:
        self._ensure_loaded()
        meta = self._meta or self._default_missing_meta()
        return {
            "status": "success",
            "total_folders": meta.get("total_folders", 6214),
            "total_files": meta.get("total_files", 82989),
            "active_2021_2026_files": meta.get("active_2021_2026_files", 16937),
            "catalog": meta,
            "categories": SYNOLOGY_CATEGORIES,
            "active_years_2021_2026": ACTIVE_YEARS_DISTRIBUTION,
        }

    def search(
        self,
        q: Optional[str] = None,
        nid: Optional[str] = None,
        year: Optional[int] = None,
        category: Optional[str] = None,
        limit: int = 50,
    ) -> Dict[str, Any]:
        self._ensure_loaded()
        limit = min(max(1, int(limit or 50)), 200)
        combined_q = " ".join(x for x in [nid, q] if x).strip()
        tokens = _tokenize_query(combined_q)
        raw_tokens = [t for t in re.split(r"\s+", combined_q.lower()) if len(t) >= 2]
        cat_filter = (category or "").strip().lower()

        entries = self._entries or []
        cand_indices = self._candidate_indices(tokens, year=year, cat_filter=cat_filter)

        results: List[Dict[str, Any]] = []
        total_matched = 0

        if cand_indices is None:
            iterable = entries
        else:
            iterable = (entries[i] for i in cand_indices)

        yr_int = int(year) if year else None
        for item in iterable:
            if yr_int and item.get("year") != yr_int:
                continue
            if cat_filter and cat_filter not in (item.get("category") or "").lower() and cat_filter not in item["_search"]:
                continue
            if raw_tokens and not all(tok in item["_search"] for tok in raw_tokens):
                continue
            total_matched += 1
            if len(results) < limit:
                results.append({
                    "name": item["name"],
                    "filename": item["name"],
                    "path": item["path"],
                    "ftp_path": item["path"],
                    "folder": item["folder"],
                    "subfolder": item["folder"],
                    "category": item["category"],
                    "year": item["year"],
                    "size": item["size"],
                })

        return {
            "status": "success",
            "query": combined_q,
            "year": year,
            "category": category,
            "total_matched": total_matched,
            "returned_count": len(results),
            "catalog_meta": self._meta,
            "results": results,
            "data": results,
        }


_DEFAULT_REPO_LOCK = threading.Lock()
_DEFAULT_REPO: Optional[FtpCatalogRepository] = None


# Mengembalikan singleton repository katalog arsip Synology FTP yang aktif
def get_ftp_catalog_repository() -> FtpCatalogRepository:
    global _DEFAULT_REPO
    if _DEFAULT_REPO is None:
        with _DEFAULT_REPO_LOCK:
            if _DEFAULT_REPO is None:
                _DEFAULT_REPO = InProcessFtpCatalogRepository()
    return _DEFAULT_REPO


def set_ftp_catalog_repository(repo: Optional[FtpCatalogRepository]) -> None:
    """Override or reset the active repository (intended for tests or alternate backends)."""
    global _DEFAULT_REPO
    with _DEFAULT_REPO_LOCK:
        _DEFAULT_REPO = repo


# Mengembalikan ringkasan statistik jumlah folder, berkas, kategori, dan sebaran tahun katalog
def get_ftp_catalog_summary() -> Dict[str, Any]:
    return get_ftp_catalog_repository().get_summary()


def search_ftp_catalog(
    q: Optional[str] = None,
    nid: Optional[str] = None,
    year: Optional[int] = None,
    category: Optional[str] = None,
    limit: int = 50,
) -> Dict[str, Any]:
    """
    Mencari berkas sertifikat/pelatihan di dalam katalog 82.989 file Synology NAS (`/FTP-TDC_WDC/sertifikat`).
    Mendukung pencarian multi-token (mis. nama pegawai + judul atau NID) via inverted index O(log N).
    """
    return get_ftp_catalog_repository().search(q=q, nid=nid, year=year, category=category, limit=limit)
