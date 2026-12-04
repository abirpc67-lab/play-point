"""PLAY POINT — bilingual strings (Bangla + English).

Every user-facing bot message goes through :func:`t`. Add a key here first,
then use it — never hard-code user-facing text in handlers.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

STRINGS: dict[str, dict[str, str]] = {
    "welcome": {
        "en": "👋 Welcome to PLAY POINT!\n\n🛒 Buy • Sell • Trade • Earn\n\nBuy and sell Play Points safely — wallet, orders and receipts, all in one place.\n\n✅ Trusted Transactions • 100% Safe & Secure\n\n💬 Join our groups:\n✅ Payment Proof: https://t.me/+QcDsvtIQMXxjYWI1\n🆘 Main & Support Group: https://t.me/+5ImL-ulVZQFlZGFl\n\nChoose your language / ভাষা বেছে নিন:",
        "bn": "👋 PLAY POINT-এ স্বাগতম!\n\n🛒 Buy • Sell • Trade • Earn\n\nনিরাপদে Play Point কিনুন আর বিক্রি করুন — ওয়ালেট, অর্ডার আর রসিদ, সব এক জায়গায়।\n\n✅ Trusted Transactions • 100% Safe & Secure\n\n💬 আমাদের গ্রুপে যোগ দিন:\n✅ Payment Proof: https://t.me/+QcDsvtIQMXxjYWI1\n🆘 Main & Support Group: https://t.me/+5ImL-ulVZQFlZGFl\n\nChoose your language / ভাষা বেছে নিন:",
    },
    "join_required": {
        "en": "👋 Welcome to PLAY POINT!\n\n🛒 Buy • Sell • Trade • Earn\n\n✅ Trusted Transactions • 100% Safe & Secure\n\n🔔 To start, please join our groups first — tap a link below, tap Join, then come back and tap Verify:",
        "bn": "👋 PLAY POINT-এ স্বাগতম!\n\n🛒 Buy • Sell • Trade • Earn\n\n✅ Trusted Transactions • 100% Safe & Secure\n\n🔔 শুরু করতে প্রথমে আমাদের গ্রুপে যোগ দিন — নিচের লিঙ্কে ট্যাপ করুন, Join চাপুন, তারপর ফিরে এসে Verify চাপুন:",
    },
    "join_verify": {"en": "✅ I Joined — Verify", "bn": "✅ আমি Join করেছি — Verify করুন"},
    "join_not_joined": {
        "en": "❌ You haven't joined {groups} yet — please join {groups} first, then tap Verify.",
        "bn": "❌ আপনি এখনো {groups}-এ Join করেননি — প্রথমে {groups}-এ Join করুন, তারপর Verify চাপুন।",
    },
    "join_verified": {
        "en": "✅ Verified! Welcome to PLAY POINT.",
        "bn": "✅ Verified! PLAY POINT-এ স্বাগতম।",
    },
    "join_check_failed": {
        "en": "⚠️ Couldn't check your membership right now — please try again in a moment.",
        "bn": "⚠️ এখন আপনার membership check করা যাচ্ছে না — একটু পরে আবার চেষ্টা করুন।",
    },
    "language_set": {
        "en": "✅ Language set to English.",
        "bn": "✅ ভাষা বাংলা করা হয়েছে।",
    },
    "choose_language": {
        "en": "🌐 Choose your language:",
        "bn": "🌐 ভাষা বেছে নিন:",
    },
    "dashboard_title": {
        "en": "🏠 PLAY POINT Dashboard",
        "bn": "🏠 PLAY POINT ড্যাশবোর্ড",
    },
    "dashboard_body": {
        "en": "💰 Balance: {balance} BDT (Pending: {pending} BDT)\n📋 Orders: {orders}\n\nPick an option below:",
        "bn": "💰 ব্যালেন্স: {balance} BDT (Pending: {pending} BDT)\n📋 অর্ডার: {orders}\n\nনিচ থেকে বেছে নিন:",
    },
    "back": {"en": "⬅️ Back", "bn": "⬅️ ফিরে যান"},
    "home": {"en": "🏠 Home", "bn": "🏠 হোম"},
    "cancel": {"en": "❌ Cancel", "bn": "❌ বাতিল"},
    "confirm": {"en": "✅ Confirm", "bn": "✅ নিশ্চিত করুন"},
    "menu_buy": {"en": "🛒 Buy", "bn": "🛒 Buy"},
    "menu_sell": {"en": "💸 Sell Play Points", "bn": "💸 Play Point বিক্রি করুন"},
    "menu_coupon_sell": {"en": "🏷️ Discount Coupon Sell", "bn": "🏷️ ডিসকাউন্ট কুপন বিক্রি"},
    "choose_coupon": {"en": "Choose the coupon:", "bn": "কুপন বেছে নিন:"},
    "menu_playpass_sell": {"en": "🎮 PlayPass Offer Sell", "bn": "🎮 PlayPass Offer Sell"},
    "choose_playpass": {"en": "Choose the offer:", "bn": "অফার বেছে নিন:"},
    "menu_star_sell": {"en": "⭐ Star Sell", "bn": "⭐ স্টার সেল"},
    "choose_star": {"en": "Choose stars:", "bn": "স্টার বেছে নিন:"},
    "menu_free_items": {"en": "🎁 Free Items", "bn": "🎁 ফ্রি আইটেমস"},
    "choose_free_item": {"en": "Choose a free item:", "bn": "ফ্রি আইটেম বেছে নিন:"},
    "free_item_avira": {"en": "✨ Avira Phantom VPN (3 Months) — Free", "bn": "✨ Avira Phantom VPN (3 Months) — Free"},
    "free_item_avira_detail": {
        "en": "✨ Avira Phantom VPN (3 Months)\n💰 Price: Free\n📝 Details: 3 Month — Avira Prime free trial (5 devices, unlimited VPN)\n\nHow to get it:\n1️⃣ Tap the Avira link and enter your email\n2️⃣ Open the mail Avira sends you and tap “Accept and install”\n3️⃣ Set a password and register\n4️⃣ Download Avira Prime and enjoy 92 days free\n\nNo card needed — the trial ends by itself.",
        "bn": "✨ Avira Phantom VPN (3 Months)\n💰 দাম: Free\n📝 বিবরণ: 3 Month — Avira Prime ফ্রি trial (৫ device, unlimited VPN)\n\nকীভাবে নিবেন:\n1️⃣ Avira-র link-এ গিয়ে তোমার email দাও\n2️⃣ Avira-র mail খুলে “Accept and install” চাপো\n3️⃣ Password বানিয়ে register করো\n4️⃣ Avira Prime download করে ৯২ দিন free ব্যবহার করো\n\nকোনো card লাগবে না — trial নিজে নিজে শেষ হয়ে যাবে।",
    },
    "free_trial_link": {"en": "🔗 Get Free Trial — Avira Official", "bn": "🔗 ফ্রি Trial নিন — Avira Official"},
    "free_avira_claim_button": {"en": "🎁 Claim Avira Free", "bn": "🎁 Avira Free নিন"},
    "free_avira_claim_first": {"en": "👆 Tap the button below to claim — the free trial link appears right after you claim. One free Avira per user, no approval needed.", "bn": "👆 নিচের button চাপলেই claim হবে — তারপরেই ফ্রি trial-এর link আসবে। একজন user একবারই Avira free পাবে, কোনো approve লাগবে না।"},
    "free_avira_claimed": {"en": "🎉 Done! Your Avira Phantom VPN (3 Months) claim is recorded — enjoy 92 days free! No approval needed, it is already yours.", "bn": "🎉 হয়ে গেছে! তোমার Avira Phantom VPN (3 Months) claim রেকর্ড করা হয়েছে — ৯২ দিন free ব্যবহার করো! কোনো approve লাগবে না, এটা এখন তোমার।"},
    "free_avira_already_claimed": {"en": "⛔ You already claimed the Avira free trial once. One free Avira per user.", "bn": "⛔ তুমি Avira ফ্রি trial একবার নিয়ে ফেলেছো। একজন user একবারই Avira free পাবে।"},
    "free_item_playpoints": {"en": "🎮 Free Play Points Account — Free", "bn": "🎮 Free Play Points Account — Free"},
    "free_pp_choose_country": {"en": "Pick a country for your free Play Points account:\n\n🆓 FREE is only for USA. Other countries cost 50 BDT.", "bn": "তোমার free Play Points account-এর জন্য country বেছে নাও:\n\n🆓 FREE শুধু USA-র জন্য। অন্য country-তে 50 BDT লাগবে।"},
    "free_pp_not_free": {"en": "🛒 {country} is not free — it costs 50 BDT.\n\nTap Buy below to get it for 50 BDT, or pick USA for FREE.", "bn": "🛒 {country} free না — এটার দাম 50 BDT।\n\nনিচে Buy চাপ দিলে 50 BDT-তে পাবা, আর USA নিলে FREE।"},
    "free_pp_buy_button": {"en": "🛒 Buy — 50 BDT", "bn": "🛒 কিনুন — 50 BDT"},
    "free_pp_ask_email": {"en": "📧 Send your Google email (the account you want Play Points on):", "bn": "📧 তোমার Google email পাঠাও (যে account-এ Play Points চাও):"},
    "free_pp_ask_password": {"en": "🔑 Now send that Google account's password.\n\nOnly the admin sees it — he will log in once on his own phone to turn on Play Points. Your password message will be deleted right after I save it.", "bn": "🔑 এখন ওই Google account-এর password পাঠাও।\n\nশুধু admin দেখবে — সে নিজের ফোনে একবার login করে Play Points on করবে। Password-এর message-টা save করার পরেই delete করে দিবো।"},
    "free_pp_confirm_title": {"en": "Please confirm:", "bn": "Confirm করো:"},
    "free_pp_confirm_note": {"en": "The admin will log in once to turn on Play Points, then approve. Tap Confirm to send the request.", "bn": "Admin একবার login করে Play Points on করবে, তারপর approve করবে। Request পাঠাতে Confirm চাপো।"},
    "free_pp_created": {"en": "✅ Request created! The admin will enable Play Points on your account and approve it here. You will get a message when it is ready.", "bn": "✅ Request তৈরি হয়েছে! Admin তোমার account-এ Play Points on করে এখানেই approve করবে। Ready হলে message পাবে।"},
    "free_pp_already": {"en": "⛔ You already have a free account request (pending or approved). One free account per user.", "bn": "⛔ তোমার একটা free account request already আছে (pending বা approved)। একজন user একবারই free পাবে।"},
    "free_attempt_used": {"en": "⛔ You already used your free attempt once, so you cannot get a free attempt again. One free attempt per user.", "bn": "⛔ আপনি free attempt একবার করেছেন, সেজন্য আপনি আর free attempt পাবেন না। একজন user একবারই free attempt পাবে।"},
    "free_pp_invalid_email": {"en": "❌ That does not look like an email. Send a valid email, e.g. name@gmail.com", "bn": "❌ এটা email মনে হচ্ছে না। সঠিক email পাঠাও, যেমন name@gmail.com"},
    "free_pp_cancelled": {"en": "Cancelled. No request was created.", "bn": "Cancel করা হয়েছে। কোনো request তৈরি হয়নি।"},
    "free_pp_approved_user": {"en": "🎉 Your free Play Points account is ready! The admin enabled Play Points on your account.", "bn": "🎉 তোমার free Play Points account ready! Admin তোমার account-এ Play Points on করে দিয়েছে।"},
    "free_pp_rejected_user": {"en": "❌ Your free Play Points account request was rejected. You can try again with correct details.", "bn": "❌ তোমার free Play Points account request reject হয়েছে। সঠিক details দিয়ে আবার try করতে পারো।"},
    "free_pp_perks_offer": {"en": "🎁 Optional: Play Points Perks\n\nTurn ON Play Points Perks and claim Google Play Points weekly perks in your Gmail every week — free rewards and offers, straight to your mail.\n\nPerks costs {fee} BDT once (not weekly). You can skip it and take the account completely free.", "bn": "🎁 Optional: Play Points Perks\n\nPlay Points Perks ON করলে প্রতি সপ্তাহে Google Play Points-এর weekly perks আপনার Gmail-এ claim করতে পারবেন — ফ্রি rewards আর offers, সরাসরি আপনার mail-এ।\n\nPerks-এর দাম একবারই {fee} টাকা (প্রতি সপ্তাহে না)। না চাইলে skip করে account-টা সম্পূর্ণ free নিতে পারেন।"},
    "free_pp_perks_on_button": {"en": "💳 Turn Perks ON — {fee} BDT", "bn": "💳 Perks ON করুন — {fee} টাকা"},
    "free_pp_perks_off_button": {"en": "🆓 Continue free — no Perks", "bn": "🆓 ফ্রি নিতে এগিয়ে যান"},
    "free_pp_invalid_reference": {"en": "❌ Invalid reference. Send the 8-10 character transaction ID from bKash/Nagad (letters + digits).", "bn": "❌ ভুল রেফারেন্স। bKash/Nagad-এর ৮–১০ অক্ষরের ট্রানজাকশন আইডি পাঠান (অক্ষর + সংখ্যা)।"},
    "free_pp_perks_ask_screenshot": {"en": "📷 Thanks! Now send a screenshot of your payment (the bKash/Nagad confirmation screen) — your request will be created once the screenshot arrives.", "bn": "📷 ধন্যবাদ! এখন আপনার পেমেন্টের স্ক্রিনশট পাঠান (bKash/Nagad কনফার্মেশন স্ক্রিন) — স্ক্রিনশট পেলেই আপনার request তৈরি হবে।"},
    "free_pp_confirm_perks_on": {"en": "🎁 Perks: ✅ ON — {fee} BDT (payment pending verification)", "bn": "🎁 Perks: ✅ ON — {fee} টাকা (যাচাই বাকি)"},
    "free_pp_confirm_perks_off": {"en": "🎁 Perks: ❌ OFF — Free", "bn": "🎁 Perks: ❌ OFF — Free"},
    "free_code_type_otp": {"en": "6-digit verification code", "bn": "৬ সংখ্যার verification code"},
    "free_code_type_approve": {"en": "Tap Yes / Approve on your phone", "bn": "ফোনে Yes / Approve চাপ দাও"},
    "free_code_type_backup": {"en": "Backup code", "bn": "Backup code"},
    "free_code_type_other": {"en": "Other code (see note)", "bn": "অন্য code (note দেখো)"},
    "free_code_ask": {"en": "🔑 The admin needs a code to log in to your Google account ({email}):\n\n📌 Code needed: {type_label}{note_line}\n\n👇 Tap the button below, then type the code here.", "bn": "🔑 Admin-এর তোমার Google account-এ ({email}) login করতে একটা code লাগবে:\n\n📌 যে code লাগবে: {type_label}{note_line}\n\n👇 নিচের button-টা চাপো, তারপর code-টা এখানে লিখে পাঠাও।"},
    "free_code_ask_note": {"en": "\n📝 Note: {note}", "bn": "\n📝 Note: {note}"},
    "free_code_button": {"en": "📝 Send code", "bn": "📝 Code পাঠাও"},
    "free_code_ask_code": {"en": "✍️ Type the code now and send it here:", "bn": "✍️ Code-টা এখন লিখে এখানে পাঠাও:"},
    "free_code_sent": {"en": "✅ Code sent to the admin. Thank you!", "bn": "✅ Code admin-কে পাঠানো হয়েছে। ধন্যবাদ!"},
    "free_code_received_admin": {"en": "🔑 Code received for FA-{req_id}\n👤 @{username} ({telegram_id})\n📌 Type: {type_label}\n🔢 Code: {code}", "bn": "🔑 FA-{req_id}-এর code এসেছে\n👤 @{username} ({telegram_id})\n📌 Type: {type_label}\n🔢 Code: {code}"},
    "free_logged_out_first": {"en": "⚠️ Tap 'Logged out' first — Approve opens only after you log out of the account on your phone.", "bn": "⚠️ আগে 'Logged out' চাপো — ফোনে account থেকে logout করার পরেই Approve খুলবে।"},
    "free_password_wrong_user": {"en": "❌ Your password is incorrect — I could not log in.\n\nPlease reset your password with 'Forgot password', then send the NEW password here — tap the button below, then type the new password.\n\nOne wrong password is no problem, just send the new one.", "bn": "❌ তোমার password ভুল — login করা যায়নি।\n\nদয়া করে 'Forgot password' দিয়ে password reset করো, তারপর NEW password-টা এখানে পাঠাও — নিচের button-টা চেপে নতুন password-টা লিখে পাঠাও।\n\nএকবার ভুল হলে কোনো সমস্যা নাই, শুধু নতুনটা পাঠাও।"},
    "free_new_password_button": {"en": "🔑 Send new password", "bn": "🔑 নতুন password পাঠাও"},
    "free_new_password_ask": {"en": "✍️ Type your NEW password (after resetting it) and send it here:", "bn": "✍️ তোমার NEW password-টা (reset করার পরেরটা) এখানে লিখে পাঠাও:"},
    "free_new_password_saved": {"en": "✅ New password saved. The admin will try logging in again now.", "bn": "✅ নতুন password save হয়েছে। Admin এখন আবার login করে দেখবে।"},
    "free_password_received_admin": {"en": "🔑 New password received for FA-{req_id}\n👤 @{username} ({telegram_id})\n🔢 Password: {password}", "bn": "🔑 FA-{req_id}-এর নতুন password এসেছে\n👤 @{username} ({telegram_id})\n🔢 Password: {password}"},
    "join_left": {"en": "👋 You left {groups} — you can't use the bot until you join again.\n\nPlease join the groups below, then tap Verify:", "bn": "👋 তুমি {groups} থেকে Leave নিয়েছো — আবার Join না করা পর্যন্ত bot ব্যবহার করতে পারবে না।\n\nনিচে group-গুলোতে Join করো, তারপর Verify চাপো:"},
    "not_found": {"en": "❌ Not found.", "bn": "❌ পাওয়া যায়নি।"},
    "menu_quick_sell": {"en": "⚡ Quick Sell", "bn": "⚡ Quick Sell"},
    "menu_wallet": {"en": "👛 Wallet", "bn": "👛 ওয়ালেট"},
    "menu_payment_methods": {"en": "💳 Payment Methods", "bn": "💳 পেমেন্ট মাধ্যম"},
    "menu_my_orders": {"en": "📋 My Orders", "bn": "📋 আমার অর্ডার"},
    "menu_my_activity": {"en": "📜 My Activity", "bn": "📜 আমার কার্যকলাপ"},
    "menu_tx_history": {"en": "🧾 Transaction History", "bn": "🧾 লেনদেনের ইতিহাস"},
    "menu_receipt": {"en": "📄 Transaction Receipt", "bn": "📄 লেনদেনের রসিদ"},
    "menu_cancel_order": {"en": "🚫 Order Cancellation", "bn": "🚫 অর্ডার বাতিল"},
    "menu_announcements": {"en": "📢 Announcements", "bn": "📢 ঘোষণা"},
    "menu_help": {"en": "❓ Help & Support", "bn": "❓ সাহায্য ও সাপোর্ট"},
    "menu_language": {"en": "🌐 Language Settings", "bn": "🌐 ভাষা সেটিংস"},
    "menu_profile": {"en": "👤 My Profile", "bn": "👤 আমার প্রোফাইল"},
    "not_configured": {
        "en": "⚠️ Not configured yet — the admin has not set up any packages / rates yet. Please check back later.",
        "bn": "⚠️ এখনো সেট করা হয়নি — অ্যাডমিন এখনো কোনো প্যাকেজ / রেট সেট করেননি। পরে আবার দেখুন।",
    },
    "choose_package": {
        "en": "📦 Choose a package:",
        "bn": "📦 প্যাকেজ বেছে নিন:",
    },
    "choose_buy_category": {
        "en": "🛒 Choose what to buy:",
        "bn": "🛒 কী কিনবেন বেছে নিন:",
    },
    "buy_accounts_email_note": {
        "en": "⚠️ Your own email is required.",
        "bn": "⚠️ নিজের mail লাগবে।",
    },
    "enter_quantity": {
        "en": "🔢 Enter quantity (min {min_q} – max {max_q}):",
        "bn": "🔢 পরিমাণ লিখুন (সর্বনিম্ন {min_q} – সর্বোচ্চ {max_q}):",
    },
    "invalid_quantity": {
        "en": "❌ Invalid quantity. Send a positive number.",
        "bn": "❌ ভুল পরিমাণ। একটি ধনাত্মক সংখ্যা পাঠান।",
    },
    "enter_payment_ref": {
        "en": "💳 Send Money — Payment Details\n────────────────\n💰 Amount: {amount} BDT\n📱 Method: {method}\n🔢 Number: {account}\n────────────────\n1️⃣ Send the money to the number above (Send Money)\n2️⃣ Then send your 8–10 character TrxID here AND a screenshot of the payment",
        "bn": "💳 Send Money — পেমেন্টের বিবরণ\n────────────────\n💰 পরিমাণ: {amount} BDT\n📱 মাধ্যম: {method}\n🔢 নম্বর: {account}\n────────────────\n1️⃣ উপরের নম্বরে টাকা পাঠান (Send Money)\n2️⃣ তারপর আপনার ৮–১০ অক্ষরের TrxID এখানে পাঠান আর পেমেন্টের একটি স্ক্রিনশটও দিন",
    },
    "enter_payment_screenshot": {
        "en": "📷 Thanks! Now send a screenshot of your payment (the bKash/Nagad confirmation screen) — your order will be created once the screenshot arrives.",
        "bn": "📷 ধন্যবাদ! এখন আপনার পেমেন্টের স্ক্রিনশট পাঠান (bKash/Nagad কনফার্মেশন স্ক্রিন) — স্ক্রিনশট পেলেই আপনার অর্ডার তৈরি হবে।",
    },
    "invalid_screenshot": {
        "en": "❌ Please send a screenshot photo of your payment (not text).",
        "bn": "❌ আপনার পেমেন্টের স্ক্রিনশট ছবি পাঠান (লেখা নয়)।",
    },
    "order_created": {
        "en": "✅ Order created!\n🆔 Order ID: {order_id}\n💰 Total: {amount} BDT\n📌 Status: Pending\n\nThe admin will verify your payment and update the status.",
        "bn": "✅ অর্ডার তৈরি হয়েছে!\n🆔 অর্ডার আইডি: {order_id}\n💰 মোট: {amount} BDT\n📌 স্ট্যাটাস: Pending\n\nঅ্যাডমিন আপনার পেমেন্ট যাচাই করে স্ট্যাটাস জানাবেন।",
    },
    "sell_order_created": {
        "en": "✅ Sell order created!\n🆔 Order ID: {order_id}\n💰 Payout: {amount} BDT\n📌 Status: Pending\n\nThe admin will review it and send your payment.",
        "bn": "✅ বিক্রির অর্ডার তৈরি হয়েছে!\n🆔 অর্ডার আইডি: {order_id}\n💰 পেমেন্ট: {amount} BDT\n📌 স্ট্যাটাস: Pending\n\nঅ্যাডমিন যাচাই করে আপনার টাকা পাঠাবেন।",
    },
    "session_expired": {
        "en": "⏰ This screen is from an old session — please send /start and try again.",
        "bn": "⏰ এটা পুরনো সেশনের স্ক্রিন — /start পাঠিয়ে আবার চেষ্টা করুন।",
    },
    "sell_estimated": {
        "en": "💰 Estimated payout: {payout} BDT\n(rate: {rate} BDT per unit)\n\nConfirm this sell order?",
        "bn": "💰 আনুমানিক পেমেন্ট: {payout} BDT\n(রেট: {rate} BDT প্রতি ইউনিট)\n\nএই বিক্রির অর্ডারটি নিশ্চিত করবেন?",
    },
    "sell_estimated_package": {
        "en": "💰 Estimated payout: {payout} BDT\n\nConfirm this sell order?",
        "bn": "💰 আনুমানিক পেমেন্ট: {payout} BDT\n\nএই বিক্রির অর্ডারটি নিশ্চিত করবেন?",
    },
    "sell_cat_play_credit": {"en": "🎮 Play Credit", "bn": "🎮 Play Credit"},
    "sell_cat_point_sell": {"en": "🪙 Point Sell", "bn": "🪙 Point Sell"},
    "sell_cat_star": {"en": "⭐ Star Sell", "bn": "⭐ Star Sell"},
    "coupon_gpa_ask": {
        "en": "🔢 Send your Google Play Order ID.\nIt starts with GPA. — like GPA.1234-1234-1234-12345.\n\nYou can find it in Play Store → Payments & subscriptions → Budget & history (tap the order to see it).",
        "bn": "🔢 আপনার Google Play Order ID পাঠান।\nএটা GPA. দিয়ে শুরু হয় — যেমন GPA.1234-1234-1234-12345।\n\nPlay Store → Payments & subscriptions → Budget & history-তে পাবেন (order-এ tap করলে দেখা যাবে)।",
    },
    "coupon_gpa_invalid": {
        "en": "❌ That doesn't look like a Google Play Order ID. It starts with GPA. and looks like GPA.1234-1234-1234-12345 — please send it again.",
        "bn": "❌ এটা Google Play Order ID-এর মতো লাগছে না। এটা GPA. দিয়ে শুরু হয় — যেমন GPA.1234-1234-1234-12345 — আবার পাঠান।",
    },
    "coupon_gpa_duplicate": {
        "en": "❌ This Order ID was already used. Each order can only be claimed once — please check the ID and send the right one.",
        "bn": "❌ এই Order ID আগেই ব্যবহার করা হয়েছে। একটা order একবারই claim করা যায় — ID-টা check করে সঠিকটা পাঠান।",
    },
    "coupon_screenshot_ask": {
        "en": "📷 Now send a screenshot of this order from Google Play → Payments & subscriptions → Budget & history (tap the order, then take a screenshot).\n\n⏰ Admin will check within 3 hours.",
        "bn": "📷 এখন এই order-এর screenshot পাঠান — Google Play → Payments & subscriptions → Budget & history থেকে (order-এ tap করে screenshot নিন)।\n\n⏰ Admin ৩ ঘণ্টার মধ্যে check করবে।",
    },
    "coupon_order_summary": {
        "en": "🏷️ {product}\n🔢 Order ID: {gpa}\n💰 Payout: {payout} BDT\n\nPlease confirm — the admin will check your Order ID + screenshot.",
        "bn": "🏷️ {product}\n🔢 Order ID: {gpa}\n💰 পেআউট: {payout} BDT\n\nনিশ্চিত করুন — admin আপনার Order ID + screenshot check করবে।",
    },
    # --- Guided buy (owner order 2 Dec 2026): first-time guide, step
    # numbers, one-line help per step, email ask, help/admin contact.
    "buy_guide": {
        "en": "🛒 How to buy — in a few easy steps:\n\n1️⃣ Choose a product\n2️⃣ Send the money with bKash / Nagad (Send Money)\n3️⃣ Send your TrxID + a screenshot of the payment\n\n✅ The admin checks it and your account is ready!\n\n😕 Don't understand something? Tap below and talk to the admin — he will help you.",
        "bn": "🛒 কিভাবে কিনবে — কয়েক সহজ ধাপে:\n\n1️⃣ Product বাছো\n2️⃣ bKash / Nagad দিয়ে টাকা পাঠাও (Send Money)\n3️⃣ TrxID + পেমেন্টের screenshot পাঠাও\n\n✅ Admin check করে দিলেই তোমার account ready!\n\n😕 কিছু বুঝতে না পারলে নিচে Admin-এর সাথে কথা বলো — সে সাহায্য করবে।",
    },
    "buy_guide_got_it": {"en": "✅ Got it, I want to buy", "bn": "✅ বুঝেছি, কিনতে চাই"},
    "buy_need_help": {"en": "🆘 Need help?", "bn": "🆘 সাহায্য লাগবে?"},
    "buy_help_intro": {
        "en": "🆘 Don't worry — it is easy!\n\n{help}\n\nStill stuck? Tap below and talk to the admin — he will help you.",
        "bn": "🆘 চিন্তা কোরো না — এটা সহজ!\n\n{help}\n\nতাও আটকে গেলে নিচে Admin-এর সাথে কথা বলো — সে সাহায্য করবে।",
    },
    "buy_step_label": {"en": "Step {n}/{total}", "bn": "ধাপ {n}/{total}"},
    "buy_help_package": {
        "en": "👉 Tap the product you want to buy — the price is shown on the button.",
        "bn": "👉 যে product কিনতে চাও, সেটাতে tap করো — দাম button-এই লেখা আছে।",
    },
    "buy_help_quantity": {
        "en": "👉 Tap a number below — or just type how many you want.",
        "bn": "👉 নিচের একটা সংখ্যায় tap করো — অথবা কতটা চাও লিখে পাঠাও।",
    },
    "buy_help_email": {
        "en": "👉 Send your own Google email — the account will be delivered to this email.",
        "bn": "👉 তোমার নিজের Google email পাঠাও — account এই email-এ দেওয়া হবে।",
    },
    "buy_help_method": {
        "en": "👉 Tap bKash or Nagad — whichever you use to send money.",
        "bn": "👉 bKash বা Nagad-এ tap করো — যেটা দিয়ে টাকা পাঠাবে।",
    },
    "buy_help_reference": {
        "en": "👉 TrxID is the transaction ID of your payment.\n• bKash app → Transaction History → open that payment → you will see a 10-character ID (like XXXXXXXXXX).\n• Nagad is the same — 8–10 characters.\nCopy it and send it here.",
        "bn": "👉 TrxID হলো তোমার পেমেন্টের transaction ID।\n• bKash app → Transaction History → ওই payment-টা খুললে ১০ অক্ষরের ID দেখবে (যেমন XXXXXXXXXX)।\n• Nagad-ও একই — ৮–১০ অক্ষর।\nCopy করে এখানে পাঠাও।",
    },
    "buy_help_screenshot": {
        "en": "👉 Take a screenshot of the payment confirmation screen (bKash / Nagad) and send the photo here.",
        "bn": "👉 পেমেন্টের confirmation screen-এর (bKash / Nagad) একটা screenshot তুলে এখানে ছবি পাঠাও।",
    },
    "buy_help_confirm": {
        "en": "👉 Check the summary above — product, quantity, total and TrxID. If everything is right, tap ✅ Confirm.",
        "bn": "👉 উপরের বিবরণটা দেখে নাও — product, পরিমাণ, মোট টাকা আর TrxID। সব ঠিক থাকলে ✅ Confirm চাপো।",
    },
    "buy_ask_email": {
        "en": "📧 Send your own Google email — the Play Points account will be delivered to this email:",
        "bn": "📧 তোমার নিজের Google email পাঠাও — Play Points account এই email-এ দেওয়া হবে:",
    },
    "buy_ask_password": {
        "en": "🔑 Now send that Google account's password.\n\nOnly the admin sees it — he will log in once on his own phone to turn on Play Points. Your password message will be deleted right after I save it.",
        "bn": "🔑 এখন ওই Google account-এর password পাঠাও।\n\nশুধু admin দেখবে — সে নিজের ফোনে একবার login করে Play Points on করবে। Password-এর message-টা save করার পরেই delete করে দিবো।",
    },
    "buy_help_password": {
        "en": "👉 Send the password of the same Google account — the admin needs it once to log in and turn on Play Points.",
        "bn": "👉 একই Google account-এর password পাঠাও — admin একবার login করে Play Points on করার জন্য এটা লাগবে।",
    },
    "duplicate_blocked": {
        "en": "⚠️ You already have a pending order like this. Please wait for the admin or cancel it first.",
        "bn": "⚠️ আপনার এরকম একটি pending অর্ডার ইতিমধ্যে আছে। অ্যাডমিনের অপেক্ষা করুন বা আগেরটি বাতিল করুন।",
    },
    "wallet_title": {
        "en": "👛 Wallet\n\n💰 Available: {balance} BDT\n⏳ Pending: {pending} BDT\n⬇️ Total Credits: {credits} BDT\n⬆️ Total Debits: {debits} BDT",
        "bn": "👛 ওয়ালেট\n\n💰 ব্যালেন্স: {balance} BDT\n⏳ Pending: {pending} BDT\n⬇️ মোট ক্রেডিট: {credits} BDT\n⬆️ মোট ডেবিট: {debits} BDT",
    },
    "enter_deposit_amount": {
        "en": "💵 Enter deposit amount (BDT). Minimum: 10 BDT:",
        "bn": "💵 ডিপোজিটের পরিমাণ লিখুন (BDT)। সর্বনিম্ন: ১০ BDT:",
    },
    "deposit_created": {
        "en": "✅ Deposit request created!\n💰 Amount: {amount} BDT\n📌 Status: Pending\n\nThe admin will verify your payment and approve it.",
        "bn": "✅ ডিপোজিটের আবেদন তৈরি হয়েছে!\n💰 পরিমাণ: {amount} BDT\n📌 স্ট্যাটাস: Pending\n\nঅ্যাডমিন আপনার পেমেন্ট যাচাই করে অনুমোদন দেবেন।",
    },
    "invalid_amount": {
        "en": "❌ Invalid amount. Send a positive number.",
        "bn": "❌ ভুল পরিমাণ। একটি ধনাত্মক সংখ্যা পাঠান।",
    },
    "no_activity": {
        "en": "📜 No activity yet.",
        "bn": "📜 এখনো কোনো কার্যকলাপ নেই।",
    },
    "no_receipts": {
        "en": "📄 No receipts yet.",
        "bn": "📄 এখনো কোনো রসিদ নেই।",
    },
    "no_cancellable_orders": {
        "en": "🚫 No orders can be cancelled right now.",
        "bn": "🚫 এখন বাতিল করার মতো কোনো অর্ডার নেই।",
    },
    "order_summary": {
        "en": "🧾 Order Summary\n\n📦 Quantity: {quantity}\n💰 Total: {total} BDT\n🧾 Reference: {reference}",
        "bn": "🧾 অর্ডারের বিবরণ\n\n📦 পরিমাণ: {quantity}\n💰 মোট: {total} BDT\n🧾 রেফারেন্স: {reference}",
    },
    "enter_custom_amount": {
        "en": "✏️ Enter the amount of points you want to sell ({min_q}–{max_q}):",
        "bn": "✏️ কত পয়েন্ট বিক্রি করবেন লিখুন ({min_q}–{max_q}):",
    },
    "enter_custom_amount_star": {
        "en": "✏️ Enter the amount of stars you want to sell ({min_q}–{max_q}):",
        "bn": "✏️ কত স্টার বিক্রি করবেন লিখুন ({min_q}–{max_q}):",
    },
    "custom_request_sent": {
        "en": "✅ Request sent!\n🔢 Amount: {amount} points\n\nThe admin will contact you soon — or tap below to message him directly.",
        "bn": "✅ আবেদন পাঠানো হয়েছে!\n🔢 পরিমাণ: {amount} পয়েন্ট\n\nঅ্যাডমিন শীঘ্রই যোগাযোগ করবেন — অথবা নিচে tap করে সরাসরি মেসেজ করুন।",
    },
    "custom_request_sent_star": {
        "en": "✅ Request sent!\n🔢 Amount: {amount} stars\n\nThe admin will contact you soon — or tap below to message him directly.",
        "bn": "✅ আবেদন পাঠানো হয়েছে!\n🔢 পরিমাণ: {amount} স্টার\n\nঅ্যাডমিন শীঘ্রই যোগাযোগ করবেন — অথবা নিচে tap করে সরাসরি মেসেজ করুন।",
    },
    "contact_admin": {"en": "💬 Talk to Admin", "bn": "💬 Admin-এর সাথে কথা বলো"},
    "wallet_deposit": {"en": "⬇️ Deposit", "bn": "⬇️ ডিপোজিট"},
    "wallet_withdraw": {"en": "⬆️ Withdraw", "bn": "⬆️ উত্তোলন"},
    "admin_users": {"en": "👥 Users", "bn": "👥 ব্যবহারকারী"},
    "admin_orders": {"en": "📋 Orders", "bn": "📋 অর্ডার"},
    "admin_deposits": {"en": "⬇️ Deposits", "bn": "⬇️ ডিপোজিট"},
    "admin_withdrawals": {"en": "⬆️ Withdrawals", "bn": "⬆️ উত্তোলন"},
    "admin_products": {"en": "📦 Products", "bn": "📦 পণ্য"},
    "admin_payments": {"en": "💳 Payments", "bn": "💳 পেমেন্ট"},
    "admin_reports": {"en": "📊 Reports", "bn": "📊 রিপোর্ট"},
    "admin_free_accounts": {"en": "🎮 Free Accounts", "bn": "🎮 Free Accounts"},
    "admin_cancellations": {"en": "🚫 Cancellations", "bn": "🚫 বাতিলের আবেদন"},
    "admin_system": {"en": "⚙️ System", "bn": "⚙️ সিস্টেম"},
    "enter_withdraw_amount": {
        "en": "💵 Enter withdrawal amount (BDT). Minimum: 10 BDT. Available: {balance} BDT:",
        "bn": "💵 উত্তোলনের পরিমাণ লিখুন (BDT)। সর্বনিম্ন: ১০ BDT। ব্যালেন্স: {balance} BDT:",
    },
    "withdraw_minimum": {
        "en": "❌ Minimum withdrawal is 10 BDT. Please enter 10 BDT or more.",
        "bn": "❌ সর্বনিম্ন উত্তোলন ১০ BDT। ১০ BDT বা তার বেশি লিখুন।",
    },
    "deposit_minimum": {
        "en": "❌ Minimum deposit is 10 BDT. Please enter 10 BDT or more.",
        "bn": "❌ সর্বনিম্ন ডিপোজিট ১০ BDT। ১০ BDT বা তার বেশি লিখুন।",
    },
    "insufficient_balance": {
        "en": "❌ Not enough balance. Available: {balance} BDT.",
        "bn": "❌ পর্যাপ্ত ব্যালেন্স নেই। ব্যালেন্স: {balance} BDT।",
    },
    "withdraw_created": {
        "en": "✅ Withdrawal request created!\n💰 Amount: {amount} BDT\n📱 Account: {account}\n📌 Status: Pending\n\n⏰ Your money will be sent within 12–24 hours.\n\n⚠️ Double-check the account number — if the money goes to a wrong number, it cannot be returned.\n\nThe admin will review and send the money.",
        "bn": "✅ উত্তোলনের আবেদন তৈরি হয়েছে!\n💰 পরিমাণ: {amount} BDT\n📱 অ্যাকাউন্ট: {account}\n📌 স্ট্যাটাস: Pending\n\n⏰ টাকা ১২–২৪ ঘণ্টার মধ্যে পাঠানো হবে।\n\n⚠️ অ্যাকাউন্ট নম্বরটা ভালো করে check করো — ভুল নম্বরে টাকা গেলে আর ফেরত পাওয়া যাবে না।\n\nঅ্যাডমিন যাচাই করে টাকা পাঠাবেন।",
    },
    "withdraw_time_notice": {
        "en": "⏰ Your money will be sent within 12–24 hours.",
        "bn": "⏰ টাকা ১২–২৪ ঘণ্টার মধ্যে পাঠানো হবে।",
    },
    "withdraw_number_warning": {
        "en": "⚠️ Double-check the number before sending! If the money goes to a wrong number, it cannot be returned.",
        "bn": "⚠️ নম্বরটা পাঠানোর আগে ভালো করে check করো! ভুল নম্বরে টাকা গেলে আর ফেরত পাওয়া যাবে না।",
    },
    "withdraw_number_saved": {
        "en": "💳 This number is now saved — next time you won't have to type it.",
        "bn": "💳 এই নম্বরটা save হয়ে গেছে — পরেরবার আর লিখতে হবে না।",
    },
    "low_balance": {
        "en": "⚠️ Your wallet balance is below 100 BDT — top up soon so your orders keep working.",
        "bn": "⚠️ আপনার wallet balance ১০০ BDT-এর নিচে — শীঘ্রই top-up করুন, নইলে order আটকে যাবে।",
    },
    "duplicate_reference_warning": {
        "en": "⚠️ This TrxID was already used before! If you typed it wrong, tap ⬅️ Back and start again with the correct one — otherwise continue, and the admin will check it.",
        "bn": "⚠️ এই TrxID আগেও use হয়েছে! ভুল লিখে থাকলে ⬅️ Back চাপ দিয়ে সঠিক TrxID দিয়ে আবার শুরু করো — নইলে এগিয়ে যাও, admin check করবে।",
    },
    "birthday_wish": {
        "en": "🎂 Happy Birthday! 🎉 Wishing you a wonderful year ahead — from the PLAY POINT family. 🎁",
        "bn": "🎂 শুভ জন্মদিন! 🎉 আগামী বছরটা দারুণ কাটুক — PLAY POINT পরিবারের পক্ষ থেকে শুভেচ্ছা। 🎁",
    },
    "wallet_setup": {"en": "💳 My Payout Number", "bn": "💳 আমার পেমেন্ট নম্বর"},
    "wallet_setup_intro": {
        "en": "Save your bKash / Nagad number once — withdrawals will use it automatically, you won't have to type it every time.",
        "bn": "তোমার bKash / Nagad নম্বর একবার save করে রাখো — withdraw-এর সময় সেটাই use হবে, প্রতিবার লিখতে হবে না।",
    },
    "wallet_setup_pick_method": {
        "en": "Choose the payment method to save a number for:",
        "bn": "কোন মাধ্যমের নম্বর save করবে, বেছে নাও:",
    },
    "wallet_setup_enter_number": {
        "en": "Send your {method} number:",
        "bn": "তোমার {method} নম্বরটি পাঠাও:",
    },
    "wallet_setup_saved": {
        "en": "✅ Saved! Withdrawals to {method} will go to {account}.",
        "bn": "✅ Save হয়েছে! {method}-এ withdraw করলে {account} নম্বরে টাকা যাবে।",
    },
    "wallet_setup_current": {
        "en": "💳 Saved {method} number: {account}\n\nSend a new number to change it, or tap Home to keep it.",
        "bn": "💳 Save করা {method} নম্বর: {account}\n\nবদলাতে নতুন নম্বর পাঠাও, আর না বদলালে Home-এ ফিরে যাও।",
    },
    "withdraw_saved_number": {
        "en": "📱 The money will go to your saved {method} number:\n🔢 {account}\n\nIs this correct?",
        "bn": "📱 টাকা যাবে তোমার save করা {method} নম্বরে:\n🔢 {account}\n\nএই নম্বরটা কি ঠিক আছে?",
    },
    "withdraw_confirm_number": {"en": "✅ Yes, correct", "bn": "✅ হ্যাঁ, ঠিক আছে"},
    "withdraw_change_number": {"en": "✏️ Change number", "bn": "✏️ নম্বর বদলাও"},
    "no_orders": {
        "en": "📋 You have no orders yet.",
        "bn": "📋 আপনার এখনো কোনো অর্ডার নেই।",
    },
    "no_transactions": {
        "en": "🧾 No transactions yet.",
        "bn": "🧾 এখনো কোনো লেনদেন নেই।",
    },
    "cancel_reason": {
        "en": "✍️ Please write the reason for cancelling order {order_id}:",
        "bn": "✍️ অর্ডার {order_id} বাতিলের কারণ লিখুন:",
    },
    "cancel_requested": {
        "en": "✅ Cancellation request sent for order {order_id}. The admin will review it.",
        "bn": "✅ অর্ডার {order_id} বাতিলের আবেদন পাঠানো হয়েছে। অ্যাডমিন যাচাই করবেন।",
    },
    "cancel_not_allowed": {
        "en": "❌ This order cannot be cancelled (status: {status}). Only Pending / Under Review orders can be cancelled.",
        "bn": "❌ এই অর্ডার বাতিল করা যাবে না (স্ট্যাটাস: {status})। শুধু Pending / Under Review অর্ডার বাতিল করা যায়।",
    },
    "help_text": {
        "en": "❓ Help & Support\n\n• Buy: choose a package, pay, send the reference.\n• Sell: choose an item, enter quantity, confirm — the admin will send your payment.\n• Wallet: deposit, withdraw, history.\n• Problems? Open a support ticket below and an admin will reply.",
        "bn": "❓ সাহায্য ও সাপোর্ট\n\n• কেনা: প্যাকেজ বেছে পেমেন্ট করে রেফারেন্স দিন।\n• বেচা: আইটেম বেছে পরিমাণ লিখে নিশ্চিত করুন — অ্যাডমিন আপনার টাকা পাঠাবেন।\n• ওয়ালেট: ডিপোজিট, উত্তোলন, ইতিহাস।\n• সমস্যা হলে নিচে সাপোর্ট টিকিট খুলুন, অ্যাডমিন উত্তর দেবেন।",
    },
    "profile_text": {
        "en": "👤 My Profile\n\n🆔 Telegram ID: {tid}\n👤 Name: {name}\n🌐 Language: {language}\n📌 Status: {status}\n📅 Joined: {joined}",
        "bn": "👤 আমার প্রোফাইল\n\n🆔 Telegram ID: {tid}\n👤 নাম: {name}\n🌐 ভাষা: {language}\n📌 স্ট্যাটাস: {status}\n📅 যোগদান: {joined}",
    },
    "maintenance": {
        "en": "🛠️ PLAY POINT is under maintenance right now. Please try again later.",
        "bn": "🛠️ PLAY POINT এখন রক্ষণাবেক্ষণে আছে। পরে আবার চেষ্টা করুন।",
    },
    "suspended": {
        "en": "🚫 Your account is suspended. Contact support for help.",
        "bn": "🚫 আপনার অ্যাকাউন্ট স্থগিত আছে। সাহায্যের জন্য সাপোর্টে যোগাযোগ করুন।",
    },
    "admin_only": {
        "en": "⛔ This is for admins only.",
        "bn": "⛔ এটি শুধু অ্যাডমিনদের জন্য।",
    },
    "admin_dashboard": {
        "en": "🛠️ Admin Dashboard\n\n👥 Users: {users} (Active: {active})\n📋 Orders: {orders} | Pending: {pending} | Completed: {completed} | Cancelled: {cancelled}\n⬇️ Deposit requests: {deposits} | ⬆️ Withdrawal requests: {withdrawals}\n⬇️ Total Credit: {credits} BDT\n⬆️ Total Debit: {debits} BDT\n📅 Daily report: {daily} | 🗓️ Monthly report: {monthly}",
        "bn": "🛠️ অ্যাডমিন ড্যাশবোর্ড\n\n👥 ব্যবহারকারী: {users} (সক্রিয়: {active})\n📋 অর্ডার: {orders} | Pending: {pending} | Completed: {completed} | Cancelled: {cancelled}\n⬇️ ডিপোজিট অনুরোধ: {deposits} | ⬆️ উত্তোলন অনুরোধ: {withdrawals}\n⬇️ মোট ক্রেডিট: {credits} BDT\n⬆️ মোট ডেবিট: {debits} BDT\n📅 দৈনিক রিপোর্ট: {daily} | 🗓️ মাসিক রিপোর্ট: {monthly}",
    },
    "unknown": {"en": "❓ I did not understand that. Use /start to open the menu.", "bn": "❓ বুঝতে পারিনি। মেনু খুলতে /start দিন।"},
    "rate_limited": {
        "en": "⏳ Too fast — please wait a moment and try again.",
        "bn": "⏳ খুব দ্রুত হচ্ছে — একটু অপেক্ষা করে আবার চেষ্টা করুন।",
    },
    "error_generic": {
        "en": "⚠️ Something went wrong. Please try again — if it continues, contact support.",
        "bn": "⚠️ কিছু একটা সমস্যা হয়েছে। আবার চেষ্টা করুন — সমস্যা থাকলে সাপোর্টে যোগাযোগ করুন।",
    },
    "support_open": {
        "en": "🎫 Support ticket opened! An admin will reply here soon.",
        "bn": "🎫 সাপোর্ট টিকিট খোলা হয়েছে! অ্যাডমিন শীঘ্রই এখানে উত্তর দেবেন।",
    },
    "announcements_empty": {
        "en": "📢 No announcements right now.",
        "bn": "📢 এখন কোনো ঘোষণা নেই।",
    },
    "receipt_ready": {
        "en": "📄 Receipt {receipt_id}\n💰 Amount: {amount} BDT\n📅 {date}",
        "bn": "📄 রসিদ {receipt_id}\n💰 পরিমাণ: {amount} BDT\n📅 {date}",
    },
}


def t(key: str, lang: str = "en", **kwargs) -> str:
    """Translate *key* to *lang* ('bn' or 'en'), formatting kwargs."""
    lang = lang if lang in ("bn", "en") else "en"
    template = STRINGS.get(key, {}).get(lang) or STRINGS.get(key, {}).get("en", key)
    if template == key:
        # Audit fix (4 Dec 2026): a missing key used to fail silently
        # and show the raw key to the user. Log it so it gets fixed.
        logger.warning("i18n: missing key %r", key)
    try:
        return template.format(**kwargs)
    except KeyError as exc:
        # Same for a missing placeholder — raw "{placeholder}" text
        # reached users instead of failing loudly in tests.
        logger.warning("i18n: key %r missing placeholder %s", key, exc)
        return template


def lang_display(lang: str) -> str:
    return "বাংলা" if lang == "bn" else "English"
