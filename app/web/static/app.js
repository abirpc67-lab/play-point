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
    "Note (optional)": "নোট (ঐচ্ছিক)",
    "🔄 Auto-refresh on — numbers update every minute, no reload needed.": "🔄 অটো-রিফ্রেশ চালু — সংখ্যাগুলো প্রতি মিনিটে আপডেট হয়, রিলোড লাগে না।",
    "All numbers come from the live database — nothing here is hard-coded.": "সব সংখ্যা লাইভ ডাটাবেস থেকে আসে — এখানে কিছুই আগে থেকে লেখা নয়।",
    "⚡ Quick Actions · দ্রুত কাজ": "⚡ দ্রুত কাজ",
    "💰 Revenue · বিক্রয়": "💰 বিক্রয়",
    "⏳ Pending attention · অপেক্ষমাণ কাজ": "⏳ অপেক্ষমাণ কাজ",
    "Recent orders · সাম্প্রতিক অর্ডার": "সাম্প্রতিক অর্ডার",
    "Messages · Live Inbox": "মেসেজ · লাইভ ইনবক্স",
    "Edit Ready Message": "রেডি মেসেজ এডিট করুন",
    "📋 Orders": "📋 অর্ডার", "👥 Users": "👥 ইউজার",
    "⬇️ Deposits": "⬇️ ডিপোজিট", "⬆️ Withdrawals": "⬆️ উইথড্র",
    "One search for everything — order number, TrxID, user name, @username, Telegram ID, account number. Bangla লিখলেও খুঁজবে.": "একটাই খোঁজ — অর্ডার নম্বর, TrxID, user-এর নাম, @username, Telegram ID, অ্যাকাউন্ট নম্বর। বাংলা লিখলেও খুঁজবে।",
    "Type something in the search box above to find it.": "উপরের খোঁজার বাক্সে কিছু লিখে খুঁজুন।",
    "Last message": "শেষ মেসেজ", "Unread": "অপঠিত", "Time": "সময়",
    "Open": "খুলুন", "← All messages": "← সব মেসেজ", "LIVE": "লাইভ",
    "Connected": "সংযুক্ত", "Reconnecting…": "আবার সংযোগ হচ্ছে…",
    "No messages yet — user-রা bot-এ message করলেই এখানে live দেখাবে.": "এখনো কোনো মেসেজ নেই — user-রা bot-এ মেসেজ করলেই এখানে live দেখাবে।",
    "No messages yet.": "এখনো কোনো মেসেজ নেই।",
    "— নতুন message আসলেই এখানে দেখাবে (৫ সেকেন্ডে auto-refresh) ·": "— নতুন মেসেজ আসলেই এখানে দেখাবে (৫ সেকেন্ডে অটো-রিফ্রেশ) ·",
    "Admin Dashboard — sign in with your Telegram ID.": "অ্যাডমিন ড্যাশবোর্ড — আপনার Telegram ID দিয়ে সাইন ইন করুন।",
    "Localhost only. Your Telegram ID must be an admin (ADMIN_IDS or an admin role).": "শুধু Localhost। আপনার Telegram ID অ্যাডমিন হতে হবে (ADMIN_IDS বা অ্যাডমিন রোল)।",
    "Sign in · সাইন ইন": "সাইন ইন",
    "Telegram ID · টেলিগ্রাম আইডি": "টেলিগ্রাম আইডি",
    "Ready-made messages — pick one, copy it or send it to a user in one tap. Texts go out in the user's own language (Bangla / English).": "রেডি-মেড মেসেজ — একটা বেছে নাও, কপি করো বা ১ ট্যাপে ইউজারকে পাঠাও। মেসেজ ইউজারের নিজের ভাষায় (বাংলা / English) যাবে।",
    "✏️ Custom message — নিজের মতো করে লেখো": "✏️ কাস্টম মেসেজ — নিজের মতো করে লেখো",
    "Type anything — it goes out exactly as written, no translation.": "যা খুশি লেখো — যেমন লিখবে ঠিক তেমনই যাবে, কোনো অনুবাদ হবে না।",
    "Message": "মেসেজ",
    "Send to user — নাম বেছে নাও (ID লিখতে হবে না)": "ইউজারকে পাঠাও — নাম বেছে নাও (ID লিখতে হবে না)",
    "📩 Send custom message": "📩 কাস্টম মেসেজ পাঠাও",
    "📩 Send this message": "📩 এই মেসেজ পাঠাও",
    "🎁 Free Items": "🎁 ফ্রি আইটেম", "💬 General": "💬 সাধারণ",
    "Ask for login code": "লগইন কোড চাও",
    "Password incorrect — reset & send new": "পাসওয়ার্ড ভুল — রিসেট করে নতুনটা পাঠাও",
    "New password received — trying again": "নতুন পাসওয়ার্ড পেয়েছি — আবার চেষ্টা করছি",
    "Tap Yes / Approve on your phone": "ফোনে Yes / Approve চাপো",
    "Working on your account — please wait": "তোমার অ্যাকাউন্টের কাজ চলছে — অপেক্ষা করো",
    "Your free account is ready": "তোমার ফ্রি অ্যাকাউন্ট তৈরি",
    "Join our groups first": "আগে আমাদের গ্রুপে জয়েন করো",
    "Payment received": "পেমেন্ট পেয়েছি",
    "Order approved": "অর্ডার অ্যাপ্রুভ হয়েছে",
    "Contact support": "সাপোর্টে যোগাযোগ করো",
    "📋 Copy EN": "📋 ইংরেজি কপি", "📋 Copy BN": "📋 বাংলা কপি",
    "⏸️ Turn off": "⏸️ বন্ধ করুন", "▶️ Turn on": "▶️ চালু করুন",
    "🗑️ Delete": "🗑️ মুছুন",
    "No ready messages yet.": "এখনো কোনো রেডি মেসেজ নেই।",
    "Add new · নতুন যোগ করুন": "নতুন যোগ করুন",
    "Key (a-z, no spaces — যেমন: fa_ask_email)": "Key (a-z, স্পেস ছাড়া — যেমন: fa_ask_email)",
    "Title": "শিরোনাম",
    "English text": "ইংরেজি লেখা", "Bangla text": "বাংলা লেখা",
    "➕ Add message": "➕ মেসেজ যোগ করুন",
    "Key (can't change)": "Key (বদলানো যাবে না)",
    "💾 Save": "💾 সেভ করুন", "⬅️ Back": "⬅️ ফিরে যান",
    "Message — English": "মেসেজ — ইংরেজি",
    "Payment screenshot · পেমেন্টের স্ক্রিনশট": "পেমেন্টের স্ক্রিনশট",
    "❌ Reject · বাতিল": "❌ বাতিল",
    "❌ Reject": "❌ বাতিল করুন",
    "Rejection reason (optional) — the user is told this reason too": "বাতিলের কারণ (ঐচ্ছিক) — ইউজারকেও এই কারণ জানানো হয়",
    "🧾 Transaction fee · লেনদেন ফি": "🧾 লেনদেন ফি",
    "📝 Admin note · অ্যাডমিন নোট": "📝 অ্যাডমিন নোট",
    "⭐ Rating & 🎂 Birthday · রেটিং ও জন্মদিন": "⭐ রেটিং ও 🎂 জন্মদিন",
    "Steps · ধাপগুলো": "ধাপগুলো",
    "1 · Request received": "1 · অনুরোধ পেয়েছি",
    "2 · Code — received ✅": "2 · কোড — পাওয়া গেছে ✅",
    "2 · Code — requested…": "2 · কোড — চাওয়া হয়েছে…",
    "2 · Code (only if Google asks)": "2 · কোড (শুধু Google চাইলে)",
    "3 · Logged out on your phone": "3 · ফোনে লগআউট করেছি",
    "4 · Approved": "4 · অ্যাপ্রুভড",
    "🔑 Code চাই — Google যা code চায়": "🔑 Code চাই",
    "🔢 6-digit code": "🔢 ৬ সংখ্যার কোড",
    "📱 ফোনে Yes": "📱 ফোনে Yes দিন",
    "🔑 Backup code": "🔑 ব্যাকআপ কোড",
    "❓ অন্য code": "❓ অন্য কোড",
    "🚪 Logout": "🚪 লগআউট",
    "❌ Password ভুল — ভুল হলে এটা চাপো": "❌ পাসওয়ার্ড ভুল — ভুল হলে এটা চাপো",
    "❌ Password ভুল — নতুন password চাও": "❌ পাসওয়ার্ড ভুল — নতুন পাসওয়ার্ড চাও",
    "📩 Ready message পাঠাও — ১ tap-এ": "📩 রেডি মেসেজ পাঠাও",
    "Reply · উত্তর দিন": "উত্তর দিন",
    "Reply": "উত্তর", "Send reply": "উত্তর পাঠান",
    "Save": "সেভ করুন",
    "Value (true / false)": "মান (true / false)",
    "Min qty": "সর্বনিম্ন পরিমাণ", "Max qty": "সর্বোচ্চ পরিমাণ",
    "Buy price BDT": "কেনার দাম (BDT)", "Sell rate BDT": "বিক্রির রেট (BDT)",
    "Buy price BDT (optional)": "কেনার দাম (BDT, ঐচ্ছিক)",
    "Buy total BDT": "মোট কেনা (BDT)", "Buy total": "মোট কেনা",
    "Active": "সক্রিয়", "active": "সক্রিয়", "suspended": "সাসপেন্ডেড",
    "Transaction": "লেনদেন", "Direction": "দিক", "Reason": "কারণ",
    "File": "ফাইল", "Size": "আকার", "Role": "রোল",
    "Scheduled for": "নির্ধারিত সময়",
    "Send at (optional, Dhaka time)": "পাঠানোর সময় (ঐচ্ছিক, Dhaka time)",
    "Account (full)": "অ্যাকাউন্ট (পুরো)",
    "Account Name": "অ্যাকাউন্টের নাম", "Account name": "অ্যাকাউন্টের নাম",
    "Account number": "অ্যাকাউন্ট নম্বর",
    "Admin reply": "অ্যাডমিনের উত্তর",
    "Method name": "মাধ্যমের নাম", "Product name": "প্রোডাক্টের নাম",
    "Product ID (see ID column)": "প্রোডাক্ট আইডি (আইডি কলাম দেখুন)",
    "Buy price (blank = keep current)": "কেনার দাম (খালি = আগেরটাই থাকবে)",
    "Sell rate (blank = keep current)": "বিক্রির রেট (খালি = আগেরটাই থাকবে)",
    "Min qty (blank = keep current)": "সর্বনিম্ন পরিমাণ (খালি = আগেরটাই থাকবে)",
    "Max qty (blank = keep current)": "সর্বোচ্চ পরিমাণ (খালি = আগেরটাই থাকবে)",
    "Kind (buy / play_credit / gpc)": "ধরন (buy / play_credit / gpc)",
    "Role (super_admin / admin / order_manager / finance_manager / support_manager)": "রোল (super_admin / admin / order_manager / finance_manager / support_manager)",
    "Message (sent to ALL users)": "মেসেজ (সব ইউজারকে যাবে)",
    "Current admins": "বর্তমান অ্যাডমিন",
    "Free account requests": "ফ্রি অ্যাকাউন্টের অনুরোধ",
    "Recent orders": "সাম্প্রতিক অর্ডার",
    "Wallet transactions": "ওয়ালেট লেনদেন",
    "Status history": "স্ট্যাটাস হিস্টরি",
    "Weekly auto-backups": "সাপ্তাহিক অটো-ব্যাকআপ",
    "Order screenshot · Budget & history screenshot": "অর্ডারের স্ক্রিনশট · Budget ও history স্ক্রিনশট",
    "📧 Buyer email": "📧 ক্রেতার ইমেইল",
    "💬 Open in Telegram": "💬 টেলিগ্রামে খুলুন",
    "Approve cancellation": "বাতিল অ্যাপ্রুভ করুন",
    "Today — completed": "আজ — সম্পন্ন",
    "Today — volume (BDT)": "আজ — ভলিউম (BDT)",
    "Today — new users": "আজ — নতুন ইউজার",
    "Month — orders": "মাস — অর্ডার",
    "Month — completed": "মাস — সম্পন্ন",
    "Month — volume (BDT)": "মাস — ভলিউম (BDT)",
    "Total users": "মোট ইউজার", "Total orders": "মোট অর্ডার",
    "Orders CSV": "অর্ডার CSV", "Transactions CSV": "লেনদেন CSV",
    "Users CSV": "ইউজার CSV",
    "Changed by": "বদলেছে",
    "Old buy BDT": "আগের কেনার দাম (BDT)",
    "New buy BDT": "নতুন কেনার দাম (BDT)",
    "Old sell BDT": "আগের বিক্রির রেট (BDT)",
    "New sell BDT": "নতুন বিক্রির রেট (BDT)",
    "📷 attached — see below": "📷 সংযুক্ত — নিচে দেখুন",
    "Yes — already used on another record, check before approving.": "হ্যাঁ — অন্য রেকর্ডে আগেই ব্যবহার হয়েছে, অ্যাপ্রুভের আগে দেখে নিন।",
    "No — not used before": "না — আগে ব্যবহার হয়নি",
    "✅ Yes": "✅ হ্যাঁ", "❌ Not yet": "❌ এখনো না",
    "FREE": "ফ্রি",
    "Avira Phantom VPN — no accounts left to give away": "Avira Phantom VPN — দেওয়ার মতো আর কোনো অ্যাকাউন্ট নেই",
    "Free item out of stock": "ফ্রি আইটেম স্টক শেষ",
    "— no rating (0/5)": "— রেটিং নেই (0/5)",
    "Sent ✅": "পাঠানো ✅", "Failed ❌": "ব্যর্থ ❌",
    "sending": "পাঠানো হচ্ছে", "done": "সম্পন্ন"
  };
  /* Pattern translations (2 Dec 2026): UI strings with a number, ID or
     other data embedded — the exact-string dictionary cannot cover them.
     Tried in order after the exact dictionary; the captured data
     (numbers, IDs, waiting times) is copied through unchanged. */
  var PP_KIND_BN = {
    "buy": "কেনা", "sell": "বিক্রি", "quick_sell": "দ্রুত বিক্রি",
    "play_credit": "প্লে ক্রেডিট", "gpc": "GPC", "coupon": "কুপন",
    "playpass_offer": "PlayPass অফার", "point_sell": "পয়েন্ট বিক্রি",
    "star": "স্টার",
    "deposit": "ডিপোজিট", "withdrawal": "উইথড্র",
    "sell_credit": "বিক্রির ক্রেডিট", "sell_pending": "বিক্রি (পেন্ডিং)",
    "sell_release": "বিক্রি (রিলিজ)", "refund": "রিফান্ড",
    "adjustment": "সমন্বয়"
  };
  var PP_CODE_TYPE_BN = {
    "6-digit verification code": "৬ সংখ্যার ভেরিফিকেশন কোড",
    "Tap Yes / Approve on your phone": "ফোনে Yes / Approve চাপুন",
    "Backup code": "ব্যাকআপ কোড",
    "Other code (see note)": "অন্য কোড (নোট দেখুন)"
  };
  /* Waiting times come from the server as "5m" / "3h 20m" / "2d 5h" —
     translate only the unit letters, keep the numbers as-is. */
  function ppWaitingBn(s) {
    return s.replace(/(\d+)d (\d+)h/g, "$1দি $2ঘ")
            .replace(/(\d+)h (\d+)m/g, "$1ঘ $2মি")
            .replace(/(\d+)h/g, "$1ঘ")
            .replace(/(\d+)m/g, "$1মি");
  }
  var PP_I18N_PATTERNS = [
    { re: /^Signed in as (.+)$/, bn: function (m) { return m[1] + " হিসেবে সাইন ইন করা হয়েছে"; } },
    { re: /^👤 Admin: (.+)$/, bn: function (m) { return "👤 অ্যাডমিন: " + m[1]; } },
    { re: /^Deposit #(\d+)$/, bn: function (m) { return "ডিপোজিট #" + m[1]; } },
    { re: /^Withdrawal #(\d+)$/, bn: function (m) { return "উইথড্র #" + m[1]; } },
    { re: /^Cancellation #(\d+)$/, bn: function (m) { return "বাতিল #" + m[1]; } },
    { re: /^Ticket #(\d+)$/, bn: function (m) { return "টিকিট #" + m[1]; } },
    { re: /^Order (PP-\S+)$/, bn: function (m) { return "অর্ডার " + m[1]; } },
    { re: /^Free Account (FA-\d+)$/, bn: function (m) { return "ফ্রি অ্যাকাউন্ট " + m[1]; } },
    { re: /^User (\d+)$/, bn: function (m) { return "ইউজার " + m[1]; } },
    { re: /^Chat · @(.+)$/, bn: function (m) { return "চ্যাট · @" + m[1]; } },
    { re: /^(\d+) unread message\(s\) • ⏳ (.+)$/, bn: function (m) { return m[1] + "টি অপঠিত মেসেজ • ⏳ " + ppWaitingBn(m[2]); } },
    { re: /^(buy|sell|quick_sell) • (.+?) BDT • ⏳ (.+)$/, bn: function (m) { return PP_KIND_BN[m[1]] + " • " + m[2] + " BDT • ⏳ " + ppWaitingBn(m[3]); } },
    { re: /^ref (.+?) • ⏳ (.+)$/, bn: function (m) { return "রেফ: " + m[1] + " • ⏳ " + ppWaitingBn(m[2]); } },
    { re: /^Order (.+?) • (.*?) • ⏳ (.+)$/, bn: function (m) { return "অর্ডার " + m[1] + " • " + m[2] + " • ⏳ " + ppWaitingBn(m[3]); } },
    { re: /^(.+?) • ⏳ (.+)$/, bn: function (m) { return m[1] + " • ⏳ " + ppWaitingBn(m[2]); } },
    { re: /^(\d+) left$/, bn: function (m) { return m[1] + "টি বাকি"; } },
    { re: /^(\d+) \/ (\d+) shown$/, bn: function (m) { return m[1] + " / " + m[2] + "টি দেখানো হচ্ছে"; } },
    { re: /^No results for "(.*)"\.$/, bn: function (m) { return "কোনো ফলাফল নেই: \"" + m[1] + "\"।"; } },
    { re: /^Other orders by this user · @(.+)$/, bn: function (m) { return "এই ইউজারের অন্যান্য অর্ডার · @" + m[1]; } },
    { re: /^✏️ Edit — (.+)$/, bn: function (m) { return "✏️ এডিট — " + m[1]; } },
    { re: /^(.*?) · last (\d+) orders$/, bn: function (m) { return m[1] + " · শেষ " + m[2] + "টি অর্ডার"; } },
    { re: /^(.*?) · approved \+ completed orders$/, bn: function (m) { return m[1] + " · অ্যাপ্রুভড + সম্পন্ন অর্ডার"; } },
    { re: /^(.+?) → ⏳ waiting…$/, bn: function (m) { return (PP_CODE_TYPE_BN[m[1]] || m[1]) + " → ⏳ অপেক্ষা…"; } },
    { re: /^(.*?) ❌ WRONG \(attempts: (\d+)\)$/, bn: function (m) { return m[1] + " ❌ ভুল (চেষ্টা: " + m[2] + " বার)"; } },
    { re: /^📣 নতুন Broadcast — (\d+) জন active user$/, bn: function (m) { return "📣 নতুন ব্রডকাস্ট — " + m[1] + " জন সক্রিয় ইউজার"; } },
    { re: /^(\d+d \d+h|\d+h \d+m|\d+m)$/, bn: function (m) { return ppWaitingBn(m[1]); } }
  ];
  /* Table cells whose data-label names a code-word column — the value is
     a fixed code, never free text, so a per-column map is safe. */
  var PP_CELL_MAPS = {
    "Kind": PP_KIND_BN,
    "Category": PP_KIND_BN,
    "Direction": { "in": "আসা", "out": "যাওয়া" },
    "Active": { "yes": "হ্যাঁ", "no": "না" },
    "Buy price BDT": { "not set": "সেট করা হয়নি" },
    "Sell rate BDT": { "not set": "সেট করা হয়নি" }
  };
  /* Search-box placeholders (task item 5): the placeholder attribute is
     translated like text, keyed on the full English placeholder. */
  var PP_I18N_PH = {
    "🔍 Search order / user / TrxID…": "🔍 অর্ডার / ইউজার / TrxID খুঁজুন…",
    "🔍 Search menu… / মেনু খুঁজুন…": "🔍 মেনু খুঁজুন…",
    "Search… / খুঁজুন…": "খুঁজুন…",
    "🔍 Filter this list… / এই তালিকা ফিল্টার করুন…": "🔍 এই তালিকা ফিল্টার করুন…"
  };
  function ppTranslateText(text) {
    var bn = PP_I18N[text];
    if (bn !== undefined) return bn;
    /* "Title · ⏸️ Off" (ready-message cards): translate the title part. */
    var offSuffix = " · ⏸️ Off";
    if (text.slice(-offSuffix.length) === offSuffix) {
      var base = ppTranslateText(text.slice(0, -offSuffix.length));
      if (base !== undefined) return base + " · ⏸️ বন্ধ";
    }
    for (var i = 0; i < PP_I18N_PATTERNS.length; i++) {
      var m = PP_I18N_PATTERNS[i].re.exec(text);
      if (m) return PP_I18N_PATTERNS[i].bn(m);
    }
    return undefined;
  }
  var PP_LANG_SELECTORS = [
    ".nav-group", ".nav-item span:not(.nav-icon):not(.nav-badge)",
    ".side-foot a", "h1", "h2", "h3", "th", "button", "a.btn", ".chip",
    ".card-label", ".qa-label", ".qa-sub", ".attention-kind",
    ".attention-sub", ".attention-amount", ".attention-title a",
    ".status-name", ".badge", "td[colspan]", "label", ".muted",
    ".page-sub", ".admin-id", ".section-link", ".chart-sub",
    ".steps li", "#live-status", "strong", "p", ".filter-count", "option"
  ];
  function ppLang() {
    try { return localStorage.getItem("pp-lang") || "en"; } catch (e) { return "en"; }
  }
  /* Inline scripts (messages polling) need the current language too. */
  window.ppLang = ppLang;
  window.ppTr = function (en, bn) { return ppLang() === "bn" ? bn : en; };
  function ppTextNode(el) {
    for (var i = 0; i < el.childNodes.length; i++) {
      var node = el.childNodes[i];
      if (node.nodeType === 3 && node.nodeValue.trim()) return node;
    }
    return null;
  }
  /* The overview auto-refresh note is rewritten every 60s with a fresh
     timestamp, so it cannot use the stored-original trick: keep the last
     timestamp and re-render it in the current language. */
  var ppLastRefreshTime = null;
  function ppRefreshText(lang, time) {
    if (lang === "bn") return "🔄 অটো-রিফ্রেশ চালু — সর্বশেষ আপডেট " + time + "।";
    return "🔄 Auto-refresh on — last updated " + time + ".";
  }
  function ppRefreshNoteLang(lang) {
    var el = document.getElementById("pp-auto-refresh");
    if (!el) return;
    if (ppLastRefreshTime) {
      el.textContent = ppRefreshText(lang, ppLastRefreshTime);
      return;
    }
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
  }
  function ppTranslateNode(el, lang) {
    var node = ppTextNode(el);
    if (!node) return;
    var orig = el.dataset.i18nOrig;
    if (lang === "bn") {
      var key = orig !== undefined ? orig : node.nodeValue.trim();
      var bn = ppTranslateText(key);
      if (bn === undefined) return;
      if (orig === undefined) el.dataset.i18nOrig = key;
      node.nodeValue = bn;
    } else if (orig !== undefined) {
      node.nodeValue = orig;
    }
  }
  function ppSetLang(lang) {
    try { localStorage.setItem("pp-lang", lang); } catch (e) {}
    document.documentElement.lang = lang === "bn" ? "bn" : "en";
    var toggle = document.getElementById("pp-lang-toggle");
    if (toggle) toggle.textContent = lang === "bn" ? "🌐 English" : "🌐 বাংলা";
    document.querySelectorAll(PP_LANG_SELECTORS.join(",")).forEach(function (el) {
      if (el.id === "pp-lang-toggle") return;
      if (el.id === "pp-auto-refresh") { ppRefreshNoteLang(lang); return; }
      ppTranslateNode(el, lang);
    });
    /* Placeholders (search boxes): translate the placeholder attribute. */
    document.querySelectorAll("input[placeholder], textarea[placeholder]").forEach(function (el) {
      var orig = el.dataset.i18nPhOrig;
      if (lang === "bn") {
        var key = orig !== undefined ? orig : el.getAttribute("placeholder");
        var bn = PP_I18N_PH[key];
        if (bn === undefined) return;
        if (orig === undefined) el.dataset.i18nPhOrig = key;
        el.setAttribute("placeholder", bn);
      } else if (orig !== undefined) {
        el.setAttribute("placeholder", orig);
      }
    });
    /* Table cells whose data-label names a code-word column (Kind /
       Category / Direction / Active / price columns): the value is a
       fixed code, never free text, so a per-column map is safe. */
    document.querySelectorAll("td[data-label]").forEach(function (el) {
      var map = PP_CELL_MAPS[el.getAttribute("data-label")];
      if (!map) return;
      var node = ppTextNode(el);
      if (!node) return;
      var orig = el.dataset.i18nOrig;
      if (lang === "bn") {
        var key = orig !== undefined ? orig : node.nodeValue.trim();
        var bn = map[key];
        if (bn === undefined) return;
        if (orig === undefined) el.dataset.i18nOrig = key;
        node.nodeValue = bn;
      } else if (orig !== undefined) {
        node.nodeValue = orig;
      }
    });
    /* Plain table cells with no element children and no data-label
       (dashboard / search / broadcast tables, detail-page value cells):
       translate only when the whole cell is one known UI word or pattern
       — user data never matches these exact strings. Kind / category
       code words are tried first: they live in PP_KIND_BN, not the
       exact-string dictionary (a user message that is exactly "buy"
       must never translate — those cells carry data-label and are
       skipped here). */
    document.querySelectorAll("table td").forEach(function (el) {
      if (el.children.length) return;
      if (el.hasAttribute("data-label")) return;
      var node = ppTextNode(el);
      if (!node) return;
      var orig = el.dataset.i18nOrig;
      if (lang === "bn") {
        var key = orig !== undefined ? orig : node.nodeValue.trim();
        var bn = PP_KIND_BN[key];
        if (bn === undefined) bn = ppTranslateText(key);
        if (bn === undefined) return;
        if (orig === undefined) el.dataset.i18nOrig = key;
        node.nodeValue = bn;
      } else if (orig !== undefined) {
        node.nodeValue = orig;
      }
    });
  }
  window.ppApplyLang = function () { ppSetLang(ppLang()); };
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
        if (count) count.textContent = ppLang() === "bn"
          ? visible + " / " + rows.length + "টি দেখানো হচ্ছে"
          : visible + " / " + rows.length + " shown";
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
            ppLastRefreshTime = hh + ":" + mm + ":" + ss;
            refreshNote.textContent = ppRefreshText(ppLang(), ppLastRefreshTime);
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
          btn.textContent = ppLang() === "bn" ? "✅ কপি হয়েছে" : "✅ Copied";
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
