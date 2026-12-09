/* ============================================================================
 * KATEGORI        : FRONTEND - PORTAL RESERVASI & DASHBOARD (PRELOADER)
 * FUNGSI          : Mengelola transisi overlay preloader halaman (fadeout dan
 *                   showPreloader) beserta fallback pengaman saat load/pageshow.
 * CARI            : [CARI: preloader reservasi, hidePreloader, showPreloader, loading awal]
 * TITIK UBAH UTAMA: forceHideNow, fadeout, showPreloader
 * ============================================================================ */

(function () {
    "use strict";
    var hideTimer = null;
    var safetyTimer = null;

    // Sembunyikan preloader seketika (misal saat navigasi back/forward cache)
    function forceHideNow() {
        var p = document.querySelector(".preloader");
        if (!p) return;
        if (hideTimer) { clearTimeout(hideTimer); hideTimer = null; }
        if (safetyTimer) { clearTimeout(safetyTimer); safetyTimer = null; }
        p.classList.add("preloader-hidden");
        p.style.opacity = "0";
        p.style.display = "none";
    }

    // Jalankan transisi fade-out lalu sembunyikan elemen preloader
    function fadeout() {
        var p = document.querySelector(".preloader");
        if (p && !p.classList.contains("preloader-hidden")) {
            p.style.transition = "opacity 0.2s cubic-bezier(0.4, 0, 0.2, 1)";
            p.classList.add("preloader-hidden");
            p.style.opacity = "0";
            if (hideTimer) clearTimeout(hideTimer);
            hideTimer = setTimeout(function() {
                if (p.classList.contains("preloader-hidden")) {
                    p.style.display = "none";
                }
            }, 210);
        }
    }

    // Tampilkan preloader dengan fade-in halus sebelum halaman berpindah
    function showPreloader(onCoveredCallback, autoHideDelay) {
        var p = document.querySelector(".preloader");
        if (!p || autoHideDelay === false) {
            if (typeof onCoveredCallback === "function") onCoveredCallback();
            return;
        }
        if (hideTimer) {
            clearTimeout(hideTimer);
            hideTimer = null;
        }
        if (safetyTimer) {
            clearTimeout(safetyTimer);
            safetyTimer = null;
        }
        p.style.transition = "none";
        p.style.display = "table";
        p.style.opacity = "0";
        p.classList.remove("preloader-hidden");
        void p.offsetWidth;

        p.style.transition = "opacity 0.18s cubic-bezier(0.4, 0, 0.2, 1)";
        p.style.opacity = "1";

        setTimeout(function() {
            if (typeof onCoveredCallback === "function") {
                onCoveredCallback();
            }
            if (typeof autoHideDelay === "number") {
                setTimeout(fadeout, autoHideDelay);
            }
        }, 180);
        safetyTimer = setTimeout(fadeout, 4000);
    }

    window.addEventListener('load', function() {
        setTimeout(fadeout, 450);
    });
    window.addEventListener('pageshow', function(e) {
        if (e && e.persisted) {
            forceHideNow();
        } else {
            setTimeout(fadeout, 450);
        }
    });
    // Fallback if load is delayed or already fired
    setTimeout(fadeout, 1500);
    window.hidePreloader = fadeout;
    window.showPreloader = showPreloader;
})();
