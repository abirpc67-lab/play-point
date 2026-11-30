/* PLAY POINT Admin — small dependency-free helpers (no CDN, works offline). */
(function () {
  "use strict";

  /* Theme: dark is the default; honour a saved choice. */
  var root = document.documentElement;
  try {
    var saved = localStorage.getItem("pp-theme");
    if (saved) root.dataset.theme = saved;
  } catch (e) { /* storage unavailable — keep default */ }

  window.toggleTheme = function () {
    root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
    try { localStorage.setItem("pp-theme", root.dataset.theme); } catch (e) {}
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
    var tableFilter = document.getElementById("table-filter");
    var table = document.getElementById("pp-table");
    var count = document.getElementById("filter-count");
    if (tableFilter && table) {
      var rows = Array.prototype.slice.call(table.querySelectorAll("tbody tr"));
      tableFilter.addEventListener("input", function () {
        var q = tableFilter.value.trim().toLowerCase();
        var visible = 0;
        rows.forEach(function (row) {
          var show = !q || row.textContent.toLowerCase().indexOf(q) !== -1;
          row.style.display = show ? "" : "none";
          if (show) visible++;
        });
        if (count) count.textContent = visible + " / " + rows.length + " shown";
      });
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
