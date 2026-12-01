/* PLAY POINT Admin — small dependency-free helpers (no CDN, works offline). */
(function () {
  "use strict";

  /* Theme: light is the default (v3.2); honour a saved choice.
     The key is versioned — the old "pp-theme" key held a stale "dark"
     saved under the old dark default, which overrode the new light
     default on hard refresh (found 1 Dec 2026). Old key is cleaned. */
  var root = document.documentElement;
  try {
    localStorage.removeItem("pp-theme");
    var saved = localStorage.getItem("pp-theme-v3");
    if (saved) root.dataset.theme = saved;
  } catch (e) { /* storage unavailable — keep default */ }

  window.toggleTheme = function () {
    root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
    try { localStorage.setItem("pp-theme-v3", root.dataset.theme); } catch (e) {}
  };

  /* Mobile sidebar. */
  window.toggleSidebar = function () {
    document.body.classList.toggle("sidebar-open");
  };
  window.closeSidebar = function () {
    document.body.classList.remove("sidebar-open");
  };

  document.addEventListener("DOMContentLoaded", function () {
    /* Sidebar nav filter (filters the grouped nav links). */
    var navSearch = document.getElementById("nav-search");
    if (navSearch) {
      navSearch.addEventListener("input", function () {
        var q = navSearch.value.trim().toLowerCase();
        document.querySelectorAll(".nav-item").forEach(function (item) {
          item.style.display = item.textContent.toLowerCase().indexOf(q) === -1 ? "none" : "";
        });
        document.querySelectorAll(".nav-group").forEach(function (group) {
          var next = group.nextElementSibling;
          var anyVisible = false;
          while (next && !next.classList.contains("nav-group")) {
            if (next.classList.contains("nav-item") && next.style.display !== "none") { anyVisible = true; break; }
            next = next.nextElementSibling;
          }
          group.style.display = anyVisible || !q ? "" : "none";
        });
      });
    }

    /* Live client-side filter for list tables (complements server search). */
    function wireTableFilter(inputId, tableId, countId) {
      var input = document.getElementById(inputId);
      var table = document.getElementById(tableId);
      var count = document.getElementById(countId);
      if (!input || !table) return;
      var rows = Array.prototype.slice.call(table.querySelectorAll("tbody tr"));
      input.addEventListener("input", function () {
        var q = input.value.trim().toLowerCase();
        var visible = 0;
        rows.forEach(function (row) {
          var show = !q || row.textContent.toLowerCase().indexOf(q) !== -1;
          row.style.display = show ? "" : "none";
          if (show) visible++;
        });
        if (count) count.textContent = visible + " / " + rows.length + " shown";
      });
    }
    wireTableFilter("table-filter", "pp-table", "filter-count");
    wireTableFilter("table-filter-2", "pp-table-2", "filter-count-2");

    /* Nav badges (v3): pending counts on sidebar items, loaded live
       from /api/nav-badges so no page render needs the counts. */
    fetch("/api/nav-badges").then(function (r) { return r.json(); }).then(function (data) {
      document.querySelectorAll("[data-badge-url]").forEach(function (el) {
        var n = data[el.getAttribute("data-badge-url")];
        if (n) { el.textContent = n; el.style.display = ""; }
      });
    }).catch(function () { /* badges are a nicety — ignore failures */ });

    /* Overview auto-refresh (smart batch 4 #43): every 60s, refresh the
       stat-card numbers in place from /api/overview.json. The pending
       count is the tripwire — when it changes, the attention list
       (server-rendered) is stale, so the page reloads once. */
    var statCards = document.getElementById("pp-stat-cards");
    var refreshNote = document.getElementById("pp-auto-refresh");
    if (statCards) {
      var lastPending = null;
      function refreshOverview() {
        fetch("/api/overview.json").then(function (r) { return r.json(); }).then(function (data) {
          if (!data || !data.cards) return;
          if (lastPending === null) lastPending = data.pending;
          statCards.querySelectorAll(".card").forEach(function (card) {
            var label = card.querySelector(".card-label");
            var value = card.querySelector(".card-value");
            if (label && value && data.cards[label.textContent.trim()] !== undefined) {
              value.textContent = data.cards[label.textContent.trim()];
            }
          });
          if (refreshNote) {
            var now = new Date();
            var hh = String(now.getHours()).padStart(2, "0");
            var mm = String(now.getMinutes()).padStart(2, "0");
            var ss = String(now.getSeconds()).padStart(2, "0");
            refreshNote.textContent = "🔄 Auto-refresh on — last updated " + hh + ":" + mm + ":" + ss + ".";
          }
          if (data.pending !== lastPending) { window.location.reload(); }
        }).catch(function () { /* auto-refresh is a nicety — ignore failures */ });
      }
      setInterval(refreshOverview, 60000);
    }

    /* Copy-to-clipboard buttons on detail pages (TrxID, Telegram ID…). */
    document.querySelectorAll(".copy-btn").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var text = btn.getAttribute("data-copy") || "";
        function done() {
          var old = btn.textContent;
          btn.textContent = "✅ Copied";
          setTimeout(function () { btn.textContent = old; }, 1500);
        }
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(text).then(done, function () { fallbackCopy(text); done(); });
        } else {
          fallbackCopy(text);
          done();
        }
      });
    });
    function fallbackCopy(text) {
      try {
        var ta = document.createElement("textarea");
        ta.value = text;
        document.body.appendChild(ta);
        ta.select();
        document.execCommand("copy");
        document.body.removeChild(ta);
      } catch (e) { /* clipboard unavailable — ignore */ }
    }

    /* Colour status words inside plain table cells as badges. */
    var STATUSES = ["pending", "under_review", "completed", "cancelled", "rejected", "approved", "active", "suspended"];
    document.querySelectorAll("table td").forEach(function (td) {
      var text = td.textContent.trim();
      if (STATUSES.indexOf(text) !== -1 && !td.querySelector(".badge") && !td.querySelector("a")) {
        var span = document.createElement("span");
        span.className = "badge badge-" + text;
        span.textContent = text;
        td.textContent = "";
        td.appendChild(span);
      }
    });
  });
})();
