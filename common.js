// ---------- Shared helpers for Shepherd ----------
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtNum = (v, d = 0) => (v == null || isNaN(v) ? "—" : v.toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d }));
const fmtDay = (d) => new Date(`${d}T12:00`).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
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

// The Shepherd log's Apps Script web app (apps-script/Code.gs, attached to the "Shepherd log" sheet).
// Paste its web app URL here after deploying it.
const TRACKER_DB = { url: "https://script.google.com/macros/s/AKfycbwbW8lQkDfcE0h5ktXjRb7URT9J9PKsgRPd4DGT41_x2SAqk7wshNINJ5TKsOGeN7lbSw/exec" };

