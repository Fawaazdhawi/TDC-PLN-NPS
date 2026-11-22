(function () {
    "use strict";
    var hideTimer = null;
    var safetyTimer = null;

    function forceHideNow() {
        var p = document.querySelector(".preloader");
        if (!p) return;
        if (hideTimer) { clearTimeout(hideTimer); hideTimer = null; }
        if (safetyTimer) { clearTimeout(safetyTimer); safetyTimer = null; }
        p.classList.add("preloader-hidden");
        p.style.opacity = "0";
        p.style.display = "none";
    }

    function fadeout() {
        var p = document.querySelector(".preloader");
        if (p && !p.classList.contains("preloader-hidden")) {
            p.style.transition = "opacity 0.25s cubic-bezier(0.4, 0, 0.2, 1)";
            p.classList.add("preloader-hidden");
            p.style.opacity = "0";
            if (hideTimer) clearTimeout(hideTimer);
            hideTimer = setTimeout(function() {
                if (p.classList.contains("preloader-hidden")) {
                    p.style.display = "none";
                }
            }, 260);
        }
    }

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
        p.style.opacity = "1";
        p.classList.remove("preloader-hidden");
        void p.offsetWidth;

        requestAnimationFrame(function() {
            if (typeof onCoveredCallback === "function") {
                onCoveredCallback();
            }
            var delay = typeof autoHideDelay === "number" ? autoHideDelay : 260;
            setTimeout(fadeout, delay);
        });
        safetyTimer = setTimeout(fadeout, 3500);
    }

    window.addEventListener('load', function() {
        setTimeout(fadeout, 200);
    });
    window.addEventListener('pageshow', function(e) {
        if (e && e.persisted) {
            forceHideNow();
        } else {
            setTimeout(fadeout, 150);
        }
    });
    // Fallback if load is delayed or already fired
    setTimeout(fadeout, 1500);
    window.hidePreloader = fadeout;
    window.showPreloader = showPreloader;
})();
