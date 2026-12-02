/* End-to-end check of the dashboard language toggle (owner order 2 Dec 2026).
 *
 * Usage: node tests/jsdom_toggle_check.js <rendered-overview.html> <app.js>
 * Loads the REAL rendered page + the REAL app.js in jsdom, clicks the
 * #pp-lang-toggle button, and asserts the toggle label flips and the UI
 * translates to Bangla, then clicks again and asserts English is restored.
 *
 * Exits 0 + prints PASS on success, 1 + prints FAIL on failure, 3 when
 * jsdom is not installed (the pytest wrapper skips in that case).
 *
 * This is the test that would have caught the 2 Dec 2026 toggle bug: the
 * old static checks only asserted the button exists in the HTML and the
 * strings exist in the JS — they never executed the toggle. The live bug
 * was a stale cached app.js (no cache-busting) so toggleLang() was
 * undefined in the browser; this check runs the real code path.
 */
const fs = require("fs");

let JSDOM;
try {
  ({ JSDOM } = require("jsdom"));
} catch (e) {
  console.log("SKIP jsdom not installed (npm install jsdom --no-save)");
  process.exit(3);
}

const [htmlPath, jsPath, h1En, h1Bn] = process.argv.slice(2);
const expectH1En = h1En || "Overview";
const expectH1Bn = h1Bn || "ওভারভিউ";
const html = fs.readFileSync(htmlPath, "utf8");
const js = fs.readFileSync(jsPath, "utf8");

const dom = new JSDOM(html, {
  url: "https://play-point-3863.onrender.com/",
  runScripts: "dangerously",
  pretendToBeVisual: true,
});
const { window } = dom;
const errors = [];
window.addEventListener("error", (e) => errors.push("window.onerror: " + e.message));
// jsdom has no fetch; a real browser does. Stub it like a healthy server.
window.fetch = (url) =>
  Promise.resolve({ json: () => Promise.resolve(url.includes("nav-badges") ? {} : { cards: {}, pending: 0 }) });

window.eval(js);

function fail(msg) {
  console.log("FAIL " + msg + (errors.length ? " | errors: " + errors.join("; ") : ""));
  process.exit(1);
}

setTimeout(() => {
  const doc = window.document;
  const toggle = doc.getElementById("pp-lang-toggle");
  const h1 = doc.querySelector("h1");
  if (!toggle) fail("toggle button #pp-lang-toggle missing");
  if (typeof window.toggleLang !== "function") fail("toggleLang() is not defined — stale app.js?");
  if (toggle.textContent !== "🌐 বাংলা") fail("toggle label before click is not '🌐 বাংলা': " + JSON.stringify(toggle.textContent));
  if (h1.textContent !== expectH1En) fail("h1 before click is not '" + expectH1En + "': " + JSON.stringify(h1.textContent));

  /* New-string coverage (2 Dec 2026): snapshot the English values BEFORE
     the click, then assert their Bangla form after it. Every check only
     runs when the element exists on this page, so the same script works
     for the overview, a detail page, a list page, or the login page. */
  const textOf = (sel) => { const el = doc.querySelector(sel); return el ? el.textContent : null; };
  const before = {
    pageSub: textOf(".page-sub"),
    adminId: textOf(".admin-id"),
    refreshNote: textOf("#pp-auto-refresh"),
    footer: Array.from(doc.querySelectorAll(".muted")).map((e) => e.textContent).find((t) => t.includes("live database")) || null,
    sectionLink: textOf(".section-link"),
    globalPh: doc.querySelector(".global-search input") ? doc.querySelector(".global-search input").getAttribute("placeholder") : null,
    navPh: doc.getElementById("nav-search") ? doc.getElementById("nav-search").getAttribute("placeholder") : null,
    h2s: Array.from(doc.querySelectorAll("h2")).map((e) => e.textContent.trim()),
    chartSubs: Array.from(doc.querySelectorAll(".chart-sub")).map((e) => e.textContent),
    hasKindSell: Array.from(doc.querySelectorAll("table td")).some((e) => e.textContent.trim() === "sell"),
    hasKindBuy: Array.from(doc.querySelectorAll("table td")).some((e) => e.textContent.trim() === "buy"),
    liveStatus: textOf("#live-status"),
  };

  toggle.click();
  if (toggle.textContent !== "🌐 English") fail("toggle label did not flip to '🌐 English': " + JSON.stringify(toggle.textContent));
  if (h1.textContent !== expectH1Bn) fail("h1 did not translate to Bangla: " + JSON.stringify(h1.textContent));
  const navBn = Array.from(window.document.querySelectorAll(".nav-item span:not(.nav-icon):not(.nav-badge)")).map((s) => s.textContent);
  if (!navBn.includes("ওভারভিউ") || !navBn.includes("অর্ডার")) fail("nav items did not translate: " + JSON.stringify(navBn.slice(0, 6)));
  if (window.localStorage.getItem("pp-lang") !== "bn") fail("pp-lang was not persisted as 'bn'");

  const mustBn = (label, cond) => { if (!cond) fail(label); };
  if (before.pageSub !== null) mustBn("page-sub did not translate 'Signed in as': " + JSON.stringify(textOf(".page-sub")), /হিসেবে সাইন ইন করা হয়েছে$/.test(textOf(".page-sub")));
  if (before.adminId !== null) mustBn("admin-id did not translate: " + JSON.stringify(textOf(".admin-id")), /অ্যাডমিন:/.test(textOf(".admin-id")));
  if (before.refreshNote !== null) mustBn("auto-refresh note did not translate: " + JSON.stringify(textOf("#pp-auto-refresh")), /অটো-রিফ্রেশ চালু/.test(textOf("#pp-auto-refresh")));
  if (before.footer !== null) mustBn("footer did not translate", Array.from(doc.querySelectorAll(".muted")).some((e) => e.textContent.includes("লাইভ ডাটাবেস")));
  if (before.sectionLink !== null) mustBn("section-link 'View all →' did not translate: " + JSON.stringify(textOf(".section-link")), textOf(".section-link") === "সব দেখুন →");
  if (before.globalPh !== null) mustBn("global search placeholder did not translate: " + JSON.stringify(doc.querySelector(".global-search input").getAttribute("placeholder")), doc.querySelector(".global-search input").getAttribute("placeholder") === "🔍 অর্ডার / ইউজার / TrxID খুঁজুন…");
  if (before.navPh !== null) mustBn("nav search placeholder did not translate: " + JSON.stringify(doc.getElementById("nav-search").getAttribute("placeholder")), doc.getElementById("nav-search").getAttribute("placeholder") === "🔍 মেনু খুঁজুন…");
  if (before.h2s.some((t) => t.startsWith("⚡ Quick Actions"))) mustBn("Quick Actions heading did not translate: " + JSON.stringify(before.h2s), Array.from(doc.querySelectorAll("h2")).some((e) => e.textContent.trim() === "⚡ দ্রুত কাজ"));
  if (before.h2s.some((t) => t.startsWith("💰 Revenue"))) mustBn("Revenue heading did not translate", Array.from(doc.querySelectorAll("h2")).some((e) => e.textContent.trim() === "💰 বিক্রয়"));
  if (before.h2s.some((t) => t.startsWith("⏳ Pending attention"))) mustBn("Pending attention heading did not translate", Array.from(doc.querySelectorAll("h2")).some((e) => e.textContent.trim() === "⏳ অপেক্ষমাণ কাজ"));
  if (before.chartSubs.length) mustBn("chart subtitles did not translate: " + JSON.stringify(Array.from(doc.querySelectorAll(".chart-sub")).map((e) => e.textContent)), Array.from(doc.querySelectorAll(".chart-sub")).every((e) => !e.textContent.includes("last ") && !e.textContent.includes("approved + completed")));
  if (before.hasKindSell || before.hasKindBuy) mustBn("kind cells did not translate", !Array.from(doc.querySelectorAll("table td")).some((e) => e.textContent.trim() === "sell" || e.textContent.trim() === "buy"));
  if (before.liveStatus !== null) mustBn("live status did not translate: " + JSON.stringify(textOf("#live-status")), textOf("#live-status") === "সংযুক্ত");

  toggle.click();
  if (toggle.textContent !== "🌐 বাংলা") fail("toggle label did not flip back to '🌐 বাংলা'");
  if (h1.textContent !== expectH1En) fail("h1 did not restore to English: " + JSON.stringify(h1.textContent));
  if (before.pageSub !== null && !/Signed in as /.test(textOf(".page-sub"))) fail("page-sub did not restore to English: " + JSON.stringify(textOf(".page-sub")));
  if (before.sectionLink !== null && textOf(".section-link") !== "View all →") fail("section-link did not restore to English: " + JSON.stringify(textOf(".section-link")));
  if (before.globalPh !== null && doc.querySelector(".global-search input").getAttribute("placeholder") !== "🔍 Search order / user / TrxID…") fail("global search placeholder did not restore to English");
  if ((before.hasKindSell || before.hasKindBuy) && !Array.from(doc.querySelectorAll("table td")).some((e) => e.textContent.trim() === "sell" || e.textContent.trim() === "buy")) fail("kind cells did not restore to English");
  if (window.localStorage.getItem("pp-lang") !== "en") fail("pp-lang was not persisted as 'en'");
  if (errors.length) fail("JS errors during toggle: " + errors.join("; "));

  console.log("PASS toggle flips label, translates UI to Bangla, persists pp-lang, restores English");
  process.exit(0);
}, 300);
