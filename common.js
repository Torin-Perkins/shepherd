// ---------- Shared helpers for Shepherd ----------
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtNum = (v, d = 0) => (v == null || isNaN(v) ? "—" : v.toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d }));
const fmtDay = (d) => new Date(`${d}T12:00`).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
const csvCell = (v) => (/[",\n]/.test(String(v ?? "")) ? `"${String(v).replace(/"/g, '""')}"` : String(v ?? ""));
function pref(k, v) {
  try {
    if (v === undefined) return localStorage.getItem(k) || "";
    localStorage.setItem(k, v);
  } catch {}
  return "";
}

const BRANDS = {
  GRIP: { label: "GRIP @ LA Fitness", color: "#6a3fb5" },
  Elevate: { label: "Elevate @ Fitness Connection", color: "#2b8a3e" },
  Lighthouse: { label: "Lighthouse @ 10GYM", color: "#c8102e" },
};

// The trainer tracker's Apps Script web app (from the gym map). Shepherd only uses its outreach log
// calls, which keep the log in a separate "Shepherd log" spreadsheet next to the tracker.
const TRACKER_DB = { url: "https://script.google.com/macros/s/AKfycbwjGu8JWkeHRO5g_2mTZCTeSG84TQ_BxJOX9Z8h4ECiThaqdwHApQCWrtb8HSKs7X1NMg/exec" };

// ---------- Decryption ----------
// shepherd.json blobs: AES-256-GCM with a PBKDF2-SHA-256 key, gzipped first (v2).
const unb64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
const gunzip = (bytes) => new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer();
async function deriveKey(pw, salt, iter) {
  const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(pw), "PBKDF2", false, ["deriveKey"]);
  return crypto.subtle.deriveKey({ name: "PBKDF2", hash: "SHA-256", salt, iterations: iter }, base,
    { name: "AES-GCM", length: 256 }, false, ["decrypt"]);
}
// Throws on a wrong password or code.
async function decryptRates(blob, pw) {
  const b = JSON.parse(blob);
  const key = await deriveKey(pw, unb64(b.salt), b.iter);
  let pt = await crypto.subtle.decrypt({ name: "AES-GCM", iv: unb64(b.iv) }, key, unb64(b.ct));
  if (b.v >= 2) pt = await gunzip(pt);
  return { data: JSON.parse(new TextDecoder().decode(pt)) };
}

// ---------- Managers: club codes ----------
$("codesBtn").onclick = () => { $("codesStatus").textContent = ""; $("codesPw").value = ""; $("codesDialog").showModal(); };
$("codesClose").onclick = () => $("codesDialog").close();
$("codesForm").onsubmit = async (e) => {
  e.preventDefault();
  const st = $("codesStatus");
  st.textContent = "Opening…";
  st.classList.remove("bad");
  try {
    const res = await fetch(`shepherd.json?_=${Date.now()}`);
    if (!res.ok) throw new Error("Shepherd isn't built yet: add the SHEPHERD_PASSWORD secret to the GitHub repo and redeploy");
    const d = await res.json();
    let codes;
    try { codes = (await decryptRates(JSON.stringify(d.codes), $("codesPw").value)).data; }
    catch { throw new Error("That password isn't right."); }
    const lines = ["Company,Club,Lost sheep,Shepherd code"].concat(d.clubs.map((c) => [c.company, c.club, c.count, codes[c.key] || ""].map(csvCell).join(",")));
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/csv" }));
    a.download = "shepherd-club-codes.csv";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    st.textContent = `Downloaded codes for ${d.clubs.length} clubs.`;
  } catch (err) {
    st.textContent = err.message;
    st.classList.add("bad");
  }
};
