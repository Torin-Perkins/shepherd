// ---------- Site password ----------
// When the deploy has SITE_PASSWORD set, the lost sheep lists are published only as shepherd.enc.json,
// encrypted with that password (AES-256-GCM, key from PBKDF2-SHA-256, gzipped first). The page asks
// for the password, checks it by decrypting, and remembers it on this device. Without the password
// the page shows only the lock screen. Without SITE_PASSWORD the site works as before (shepherd.json).
const SITE_PW_KEY = "sitePassword";
const lockB64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
async function siteDecrypt(blob, pw) {
  const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(pw), "PBKDF2", false, ["deriveKey"]);
  const key = await crypto.subtle.deriveKey({ name: "PBKDF2", hash: "SHA-256", salt: lockB64(blob.salt), iterations: blob.iter }, base,
    { name: "AES-GCM", length: 256 }, false, ["decrypt"]);
  let pt = await crypto.subtle.decrypt({ name: "AES-GCM", iv: lockB64(blob.iv) }, key, lockB64(blob.ct));
  if (blob.v >= 2) pt = await new Response(new Blob([pt]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer();
  return JSON.parse(new TextDecoder().decode(pt));
}
const sitePw = (v) => { try { if (v === undefined) return localStorage.getItem(SITE_PW_KEY) || ""; if (v) localStorage.setItem(SITE_PW_KEY, v); else localStorage.removeItem(SITE_PW_KEY); } catch {} return ""; };

// "Lock" in the header: forget the password on this device and go back to the lock screen.
document.addEventListener("DOMContentLoaded", () => {
  const b = document.getElementById("lockBtn");
  if (b) b.onclick = () => { sitePw(""); location.reload(); };
});

// SITE_DATA resolves to the decrypted lost sheep lists (or null when the site isn't locked), once unlocked.
const SITE_DATA = (async () => {
  document.documentElement.classList.add("site-locked"); // hidden until we know whether it's locked
  const res = await fetch(`shepherd.enc.json?_=${Date.now()}`).catch(() => null);
  if (!res || !res.ok) { document.documentElement.classList.remove("site-locked"); return null; } // not locked: shepherd.js reads shepherd.json
  const blob = await res.json();
  document.documentElement.classList.add("site-locked", "site-has-lock");
  const saved = sitePw();
  if (saved) {
    try { const data = await siteDecrypt(blob, saved); document.documentElement.classList.remove("site-locked"); return data; }
    catch { sitePw(""); }
  }
  const lock = document.createElement("div");
  lock.id = "siteLock";
  lock.innerHTML = `<form class="lock-card" autocomplete="on">
      <img src="usapt-logo.png" alt="USA Personal Training" width="232" height="139">
      <h1>Shepherd</h1>
      <p class="sub">Enter the team password to open the site.</p>
      <input id="sitePwInput" type="password" autocomplete="current-password" placeholder="Password" required>
      <button type="submit">Unlock</button>
      <p id="sitePwStatus" class="status" role="status"></p>
    </form>`;
  document.body.appendChild(lock);
  lock.querySelector("input").focus();
  return new Promise((resolve) => {
    lock.querySelector("form").onsubmit = async (e) => {
      e.preventDefault();
      const pw = lock.querySelector("input").value, st = lock.querySelector("#sitePwStatus");
      st.textContent = "Checking…"; st.classList.remove("bad");
      try {
        const data = await siteDecrypt(blob, pw);
        sitePw(pw);
        lock.remove();
        document.documentElement.classList.remove("site-locked");
        resolve(data);
      } catch {
        st.textContent = "That password isn't right."; st.classList.add("bad");
      }
    };
  });
})();
