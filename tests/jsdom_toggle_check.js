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

const [htmlPath, jsPath] = process.argv.slice(2);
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
  const toggle = window.document.getElementById("pp-lang-toggle");
  const h1 = window.document.querySelector("h1");
  if (!toggle) fail("toggle button #pp-lang-toggle missing");
  if (typeof window.toggleLang !== "function") fail("toggleLang() is not defined — stale app.js?");
  if (toggle.textContent !== "🌐 বাংলা") fail("toggle label before click is not '🌐 বাংলা': " + JSON.stringify(toggle.textContent));
  if (h1.textContent !== "Overview") fail("h1 before click is not 'Overview': " + JSON.stringify(h1.textContent));

  toggle.click();
  if (toggle.textContent !== "🌐 English") fail("toggle label did not flip to '🌐 English': " + JSON.stringify(toggle.textContent));
  if (h1.textContent !== "ওভারভিউ") fail("h1 did not translate to Bangla: " + JSON.stringify(h1.textContent));
  const navBn = Array.from(window.document.querySelectorAll(".nav-item span:not(.nav-icon):not(.nav-badge)")).map((s) => s.textContent);
  if (!navBn.includes("ওভারভিউ") || !navBn.includes("অর্ডার")) fail("nav items did not translate: " + JSON.stringify(navBn.slice(0, 6)));
  if (window.localStorage.getItem("pp-lang") !== "bn") fail("pp-lang was not persisted as 'bn'");

  toggle.click();
  if (toggle.textContent !== "🌐 বাংলা") fail("toggle label did not flip back to '🌐 বাংলা'");
  if (h1.textContent !== "Overview") fail("h1 did not restore to English: " + JSON.stringify(h1.textContent));
  if (window.localStorage.getItem("pp-lang") !== "en") fail("pp-lang was not persisted as 'en'");
  if (errors.length) fail("JS errors during toggle: " + errors.join("; "));

  console.log("PASS toggle flips label, translates UI to Bangla, persists pp-lang, restores English");
  process.exit(0);
}, 300);
