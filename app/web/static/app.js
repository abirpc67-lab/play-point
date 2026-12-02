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

  /* Language toggle (owner order 2 Dec 2026): one click translates the
     whole dashboard UI chrome to Bangla, one more click back to English.
     Same persistence pattern as the theme toggle: localStorage key
     "pp-lang", applied on page load. Default English. Only UI chrome is
     translated — user data (names, IDs, amounts, dates, product names)
     is never touched: the walker only visits leaf chrome elements
     (nav, headings, buttons, table headers, detail labels, status
     badges), and every key is an exact English UI string. No external
     translation service is used — the dictionary below is the whole
     translation. */
  var PP_I18N = {
    "Main": "প্রধান", "Marketplace": "মার্কেটপ্লেস",
    "Money · টাকা": "টাকা", "Catalog · ক্যাটালগ": "ক্যাটালগ",
    "Support · সহায়তা": "সহায়তা", "Admin · প্রশাসন": "প্রশাসন",
    "Overview": "ওভারভিউ", "Users": "ইউজার", "Messages": "মেসেজ",
    "Ready Messages": "রেডি মেসেজ", "Orders": "অর্ডার",
    "Buy Orders": "Buy অর্ডার", "Sell Orders": "Sell অর্ডার",
    "Quick Sell Orders": "Quick Sell অর্ডার", "Free Accounts": "ফ্রি অ্যাকাউন্ট",
    "Wallet": "ওয়ালেট", "Deposits": "ডিপোজিট", "Withdrawals": "উইথড্র",
    "Payout Queue": "পেআউট কিউ", "Payment Methods": "পেমেন্ট মাধ্যম",
    "Transactions": "লেনদেন", "Products": "প্রোডাক্ট", "Pricing": "প্রাইসিং",
    "Price History": "প্রাইস হিস্টরি", "Cancellations": "বাতিল",
    "Announcements": "ঘোষণা", "Broadcast": "ব্রডকাস্ট", "Support": "সাপোর্ট",
    "Reports & Analytics": "রিপোর্ট ও বিশ্লেষণ", "Top Customers": "সেরা কাস্টমার",
    "Activity Log": "অ্যাক্টিভিটি লগ", "Admin Roles": "অ্যাডমিন রোল",
    "Notification Settings": "নোটিফিকেশন সেটিংস", "System Settings": "সিস্টেম সেটিংস",
    "Security Logs": "সিকিউরিটি লগ", "Database Backup": "ডাটাবেস ব্যাকআপ",
    "Approve": "অ্যাপ্রুভ", "Reject": "রিজেক্ট", "View": "দেখুন",
    "📋 Copy": "📋 কপি", "📋 Copy summary": "📋 সামারি কপি",
    "📋 Copy all": "📋 সব কপি করুন",
    "💾 Save note": "💾 নোট সেভ করুন", "💾 Save fee": "💾 ফি সেভ করুন",
    "💾 Save rating": "💾 রেটিং সেভ করুন", "💾 Save birthday": "💾 জন্মদিন সেভ করুন",
    "Search": "খুঁজুন", "Add": "যোগ করুন", "✏️ Edit": "✏️ এডিট",
    "Open →": "খুলুন →", "View all →": "সব দেখুন →",
    "📋 View all pending →": "📋 সব পেন্ডিং দেখুন →",
    "⬇️ Export CSV": "⬇️ CSV এক্সপোর্ট",
    "🚪 Logout": "🚪 লগআউট", "🌓 Theme": "🌓 থিম",
    "👤 User profile": "👤 ইউজার প্রোফাইল",
    "📩 Send ready message": "📩 রেডি মেসেজ পাঠান", "Login": "লগইন",
    "All": "সব", "⏳ Pending": "⏳ পেন্ডিং", "⏳ 24h+ waiting": "⏳ ২৪ ঘণ্টার বেশি",
    "✅ Approved": "✅ অ্যাপ্রুভড", "✔️ Completed": "✔️ সম্পন্ন",
    "❌ Rejected": "❌ রিজেক্টেড",
    "Order": "অর্ডার", "Kind": "ধরন", "Category": "ক্যাটাগরি", "Qty": "পরিমাণ",
    "Total BDT": "মোট (BDT)", "Status": "স্ট্যাটাস", "Proof": "প্রমাণ",
    "Created": "তৈরি", "Actions": "কাজ", "ID": "আইডি", "User": "ইউজার",
    "User ID": "ইউজার আইডি", "Amount BDT": "পরিমাণ (BDT)",
    "Reference": "রেফারেন্স", "TrxID": "TrxID", "Account": "অ্যাকাউন্ট",
    "Country": "দেশ", "Email": "ইমেইল", "Password": "পাসওয়ার্ড",
    "⏳ Waiting": "⏳ অপেক্ষা", "Payout BDT": "পেআউট (BDT)",
    "Available BDT": "ব্যালেন্স (BDT)", "Pending BDT": "পেন্ডিং (BDT)",
    "Total": "মোট", "Product": "প্রোডাক্ট", "When": "কখন", "Note": "নোট",
    "Method": "মাধ্যম", "Amount": "পরিমাণ", "Payout": "পেআউট",
    "Unit price": "একক মূল্য", "Quantity": "পরিমাণ",
    "Payment method": "পেমেন্ট মাধ্যম", "Telegram ID": "টেলিগ্রাম আইডি",
    "Payment ref": "পেমেন্ট রেফারেন্স", "🔢 GPA Order ID": "🔢 GPA অর্ডার আইডি",
    "⚠️ Duplicate TrxID?": "⚠️ ডুপ্লিকেট TrxID?",
    "Rejection reason": "বাতিলের কারণ",
    "🕐 All times shown are Dhaka time (GMT+6).": "🕐 সব সময় Dhaka time (GMT+6) অনুযায়ী দেখানো হয়।",
    "Payment proof": "পেমেন্টের প্রমাণ", "📷 Order screenshot": "📷 অর্ডারের স্ক্রিনশট",
    "Admin note": "অ্যাডমিন নোট", "🔢 TrxID": "🔢 TrxID",
    "Reviewed by": "যাচাই করেছেন", "Reviewed at": "যাচাইয়ের সময়",
    "Code": "কোড", "Logged out": "লগআউট হয়েছে",
    "⏳ Pending — waiting for admin": "⏳ পেন্ডিং — অ্যাডমিনের অপেক্ষায়",
    "👀 Under review": "👀 যাচাই চলছে", "🚫 Cancelled": "🚫 বাতিল",
    "↩️ Cancellation requested": "↩️ বাতিলের অনুরোধ",
    "Total Users": "মোট ইউজার", "Active Users": "সক্রিয় ইউজার",
    "Total Orders": "মোট অর্ডার", "Pending Orders": "পেন্ডিং অর্ডার",
    "Completed Orders": "সম্পন্ন অর্ডার", "Pending Deposits": "পেন্ডিং ডিপোজিট",
    "Pending Withdrawals": "পেন্ডিং উইথড্র", "Total Credits (BDT)": "মোট ক্রেডিট (BDT)",
    "Total Debits (BDT)": "মোট ডেবিট (BDT)", "Orders Today": "আজকের অর্ডার",
    "Today — orders": "আজ — অর্ডার", "Today — revenue": "আজ — বিক্রয়",
    "This month — orders": "এই মাস — অর্ডার", "This month — revenue": "এই মাস — বিক্রয়",
    "Today's pending": "আজকের পেন্ডিং", "All waiting items": "সব অপেক্ষমাণ আইটেম",
    "Approve / Reject": "অ্যাপ্রুভ / রিজেক্ট", "Live Messages": "লাইভ মেসেজ",
    "User chats, live": "ইউজার চ্যাট, লাইভ", "Login + approve": "লগইন + অ্যাপ্রুভ",
    "Send in one tap": "১ ট্যাপে পাঠান", "Announcement": "ঘোষণা",
    "Post a new one": "নতুন পোস্ট করুন", "Add / edit items": "যোগ / এডিট করুন",
    "Download the DB": "ডিবি ডাউনলোড", "Reports": "রিপোর্ট",
    "Sales & analytics": "বিক্রয় ও বিশ্লেষণ", "Backup": "ব্যাকআপ",
    "Deposit": "ডিপোজিট", "Withdrawal": "উইথড্র", "Cancellation": "বাতিল",
    "Free Account": "ফ্রি অ্যাকাউন্ট", "💬 Unread message": "💬 অপঠিত মেসেজ",
    "⚠️ Stock": "⚠️ স্টক",
    "No records yet.": "কোনো রেকর্ড নেই।", "No orders yet.": "এখনো কোনো অর্ডার নেই।",
    "No orders yet — chart will appear once orders come in.": "এখনো কোনো অর্ডার নেই — অর্ডার এলে চার্ট আসবে।",
    "No revenue yet — chart will appear once orders are approved.": "এখনো কোনো বিক্রয় নেই — অর্ডার অ্যাপ্রুভ হলে চার্ট আসবে।",
    "📈 Recent orders — total (BDT)": "📈 সাম্প্রতিক অর্ডার — মোট (BDT)",
    "🧾 Orders by status": "🧾 স্ট্যাটাস অনুযায়ী অর্ডার",
    "📈 Last 7 days — revenue (BDT)": "📈 গত ৭ দিন — বিক্রয় (BDT)",
    "pending": "পেন্ডিং", "under review": "পর্যালোচনাধীন",
    "completed": "সম্পন্ন", "cancelled": "বাতিল", "rejected": "রিজেক্টেড",
    "approved": "অ্যাপ্রুভড", "Maintenance mode": "মেইনটেন্যান্স মোড",
    "Downloads": "ডাউনলোড",
    "Star rating (0 = not rated)": "স্টার রেটিং (0 = রেটিং নেই)",
    "Birthday (the bot sends a wish on the day)": "জন্মদিন (সেদিন বট শুভেচ্ছা পাঠাবে)",
    "Fee in BDT (0 = no fee) — shown and applied on buy/sell confirms": "BDT-তে ফি (0 = কোনো ফি নেই) — buy/sell confirm-এ দেখাবে ও লাগবে",
    "Private note for this order (only admins see it)": "এই অর্ডারের প্রাইভেট নোট (শুধু অ্যাডমিন দেখবে)",
    "Note (optional)": "নোট (ঐচ্ছিক)"
  };
  var PP_LANG_SELECTORS = [
    ".nav-group", ".nav-item span:not(.nav-icon):not(.nav-badge)",
    ".side-foot a", "h1", "h2", "h3", "th", "button", "a.btn", ".chip",
    ".card-label", ".qa-label", ".qa-sub", ".attention-kind",
    ".status-name", ".badge", "td[colspan]", "label", ".muted"
  ];
  function ppLang() {
    try { return localStorage.getItem("pp-lang") || "en"; } catch (e) { return "en"; }
  }
  function ppTextNode(el) {
    for (var i = 0; i < el.childNodes.length; i++) {
      var node = el.childNodes[i];
      if (node.nodeType === 3 && node.nodeValue.trim()) return node;
    }
    return null;
  }
  function ppSetLang(lang) {
    try { localStorage.setItem("pp-lang", lang); } catch (e) {}
    document.documentElement.lang = lang === "bn" ? "bn" : "en";
    var toggle = document.getElementById("pp-lang-toggle");
    if (toggle) toggle.textContent = lang === "bn" ? "🌐 English" : "🌐 বাংলা";
    document.querySelectorAll(PP_LANG_SELECTORS.join(",")).forEach(function (el) {
      if (el.id === "pp-lang-toggle") return;
      var node = ppTextNode(el);
      if (!node) return;
      var orig = el.dataset.i18nOrig;
      if (lang === "bn") {
        var key = orig !== undefined ? orig : node.nodeValue.trim();
        var bn = PP_I18N[key];
        if (bn === undefined) return;
        if (orig === undefined) el.dataset.i18nOrig = key;
        node.nodeValue = bn;
      } else if (orig !== undefined) {
        node.nodeValue = orig;
      }
    });
  }
  window.toggleLang = function () {
    ppSetLang(ppLang() === "bn" ? "en" : "bn");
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
            /* The card label may be translated to Bangla (pp-lang) — look
               the number up by the stored English original. */
            var key = label && (label.dataset.i18nOrig || label.textContent.trim());
            if (label && value && key && data.cards[key] !== undefined) {
              value.textContent = data.cards[key];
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

    /* Colour status words inside plain table cells as badges.
       List cells now show friendly status text (Part 2, owner order
       2 Dec 2026 — e.g. "⏳ Pending — waiting for admin"), so map the
       leading emoji to the badge class; raw status words ("active",
       "suspended", …) still match exactly as before. */
    var STATUSES = ["pending", "under_review", "completed", "cancelled", "rejected", "approved", "active", "suspended"];
    var STATUS_EMOJI_CLASS = {"⏳": "pending", "👀": "under_review", "✅": "approved", "✔": "completed", "❌": "rejected", "🚫": "cancelled", "↩": "cancellation_requested"};
    document.querySelectorAll("table td").forEach(function (td) {
      var text = td.textContent.trim();
      if (td.querySelector(".badge") || td.querySelector("a")) return;
      var cls = null;
      if (td.getAttribute("data-label") === "Status") {
        cls = STATUS_EMOJI_CLASS[Array.from(text)[0]] || null;
      }
      if (!cls && STATUSES.indexOf(text) !== -1) cls = text;
      if (cls) {
        var span = document.createElement("span");
        span.className = "badge badge-" + cls;
        span.textContent = text;
        td.textContent = "";
        td.appendChild(span);
      }
    });

    /* Language toggle (Part 3): apply the saved language after the
       badges above are built, so status badge text translates too. */
    ppSetLang(ppLang());
  });
})();
