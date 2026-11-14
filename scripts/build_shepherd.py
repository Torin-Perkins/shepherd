"""Builds shepherd.json for the Shepherd site from the lost sheep reports in the shared
"USAPT Data" Drive folder (any folder with "lost sheep" in its name).

It uses only the public "Anyone with the link" views (no credentials). Each club's members (name,
cell number and outreach details; no email or address) are encrypted with that club's code, which
is derived from SHEPHERD_PASSWORD, so the file is safe to publish: a code opens only its own club.
The club codes list is encrypted with SHEPHERD_PASSWORD itself (the manager password on the page).
Nothing is written unencrypted, and without the password nothing is built.

Usage: SHEPHERD_PASSWORD=... python scripts/build_shepherd.py [output folder]
Needs: pip install xlrd openpyxl cryptography
"""
import base64
import gzip
import html
import io
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

import openpyxl
import xlrd

ROOT_FOLDER = "1mLoeOAb2twG-9sC97JyXfaTElyjwoPm9"

UA = {"User-Agent": "Mozilla/5.0 (drive-data)"}


def get(url, binary=False):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
        data = r.read()
    return data if binary else data.decode("utf-8", "replace")


def list_folder(folder_id, path):
    page = get(f"https://drive.google.com/embeddedfolderview?id={folder_id}")
    entries = re.findall(r'id="entry-([\w-]+)".*?href="([^"]+)".*?flip-entry-title">([^<]*)<', page, re.S)
    files = []
    for fid, href, title in entries:
        title, href = html.unescape(title).strip(), html.unescape(href)
        if "/drive/folders/" in href:
            files += list_folder(fid, path + [title])
            continue
        kind = "sheet" if "docs.google.com/spreadsheets" in href else "file"
        files.append({"id": fid, "name": title, "folder": "/".join(path), "kind": kind})
    return files


def read_workbook(file_id, name):
    """Returns {sheet name: rows} for a shared .xls or .xlsx file, or a Google Sheet (exported as .xlsx)."""
    if len(file_id) > 40:  # Google Sheets have long ids and can't be downloaded as files
        data = get(f"https://docs.google.com/spreadsheets/d/{file_id}/export?format=xlsx", binary=True)
    else:
        data = get(f"https://drive.usercontent.google.com/download?id={file_id}&export=download", binary=True)
    if data[:2] == b"PK":  # .xlsx
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        sheets = {ws.title: [list(r) for r in ws.iter_rows(values_only=True)] for ws in wb.worksheets}
    elif data[:4] == bytes.fromhex("d0cf11e0"):  # legacy .xls
        wb = xlrd.open_workbook(file_contents=data)
        sheets = {s.name: [s.row_values(i) for i in range(s.nrows)] for s in wb.sheets()}
    else:
        raise ValueError(f"{name}: not an Excel file")
    # Pad ragged rows so every column index is safe to read.
    for rows in sheets.values():
        width = max((len(r) for r in rows), default=0)
        for r in rows:
            r.extend([None] * (width - len(r)))
    return sheets


def text(v):
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return "" if v is None else str(v).strip()


def number(v):
    try:
        return float(str(v).replace(",", "")) if text(v) else 0.0
    except ValueError:
        return 0.0


def iso_date(v):
    """Excel date serial, datetime or M/D/YYYY text -> "YYYY-MM-DD" ("" if blank or unreadable)."""
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, (int, float)) and 20000 < v < 80000:
        return (datetime(1899, 12, 30) + timedelta(days=float(v))).strftime("%Y-%m-%d")
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", text(v))  # "2026-09-02 00:00:00"
    if m:
        return m.group(0)
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", text(v))
    return f"{m.group(3)}-{int(m.group(1)):02d}-{int(m.group(2)):02d}" if m else ""


def header_index(rows, first_col):
    for i, r in enumerate(rows):
        if any(text(v).lower() == first_col for v in r):
            return i, [text(v).lower() for v in r]
    return None, None


def read_lost_sheep(f, members=None):
    """Lost sheep report: one row per member without a completed booking in the report window.
    A lost sheep belongs to the trainer of their last session ("Last Booking With"). The report is
    full of client contact details, so only per-trainer counts go into drive-data.json. When
    `members` is a list (Shepherd), each member's outreach details are added to it; those are only
    ever written encrypted (see write_shepherd)."""
    sheets = read_workbook(f["id"], f["name"])
    rows = next(iter(sheets.values()))
    hi, h = header_index(rows, "last booking with")
    if hi is None:
        return None
    c = {k: h.index(k) for k in ("location name", "user id", "last booking with")}
    col = lambda k: h.index(k) if k in h else None
    counts, total, no_booking = {}, 0, 0
    for r in rows[hi + 1:]:
        loc = text(r[c["location name"]])
        if not text(r[c["user id"]]) or re.search(r" - demo$", loc, re.I):  # Demo = test logins
            continue
        if members is not None:
            g = lambda k: text(r[col(k)]) if col(k) is not None else ""
            phone = re.sub(r"\D", "", g("cell phone") or g("phone"))
            members.append({
                "location": loc, "id": g("user id"), "name": g("member name"), "phone": phone[-10:] if len(phone) >= 10 else "",
                "status": g("membership status"), "eft": g("active eft?").lower().startswith("y"),
                "sessions": int(number(g("sessions remaining"))), "lastBooking": iso_date(r[col("last booking")]) if col("last booking") is not None else "",
                "lastWith": g("last booking with"), "noShows": int(number(g("no show count"))),
                "frozen": g("frozen").lower().startswith("y"), "freezeEnds": iso_date(r[col("freeze ends")]) if col("freeze ends") is not None else "",
                "expires": iso_date(r[col("membership expiration")]) if col("membership expiration") is not None else "",
                "lastContact": iso_date(r[col("last contact date")]) if col("last contact date") is not None else "",
                "contactedBy": g("contacted by"), "contactType": g("contact type"), "cancelReason": g("cancel reason"),
                "type": g("membership type"),
            })
        total += 1
        trainer = text(r[c["last booking with"]])
        if not trainer:
            no_booking += 1
            continue
        counts[(trainer, loc)] = counts.get((trainer, loc), 0) + 1
    notes = [text(r[0]) for r in rows[:hi] if text(r[0])]
    return {"file": f["name"], "title": " ".join(notes), "total": total, "noBooking": no_booking,
            "rows": [{"trainer": t, "location": loc, "count": n} for (t, loc), n in sorted(counts.items())]}


def company_of(text_):
    t = text_.lower()
    return ("Elevate" if re.search(r"elevate|fitness connection", t) else "GRIP" if re.search(r"grip|la fitness", t)
            else "Lighthouse" if re.search(r"lighthouse|10gym|\blfm\b", t) else "Other")


def encrypt_for_page(obj, password, iterations=600000):
    """Same format as the gym map Rates page (v2): gzip, then AES-256-GCM with a key from
    PBKDF2-SHA-256 of the password (or club code). common.js decryptRates opens it."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    salt, iv = os.urandom(16), os.urandom(12)
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=iterations).derive(password.encode())
    ct = AESGCM(key).encrypt(iv, gzip.compress(json.dumps(obj, separators=(",", ":")).encode()), None)
    b = lambda x: base64.b64encode(x).decode()
    return {"v": 2, "iter": iterations, "salt": b(salt), "iv": b(iv), "ct": b(ct)}


def shepherd_code(password, key):
    """A club's Shepherd code ("K7QF-3MXA"): derived from the rates password, so it needs no setup of
    its own, stays the same between builds, and changes when the rates password changes."""
    import hashlib
    import hmac
    raw = base64.b32encode(hmac.new(password.encode(), f"shepherd:{key}".encode(), hashlib.sha256).digest()).decode()
    code = raw.replace("O", "8").replace("I", "9")[:8]  # no O/0 or I/1 mix-ups when typing
    return f"{code[:4]}-{code[4:]}"


def write_shepherd(reports, password, generated, out_dir):
    """shepherd.json: each club's lost sheep (names, cell numbers and outreach details, no email or
    address), encrypted with that club's code, plus the list of club codes encrypted with the manager
    password (downloaded with "Club codes" on the page). The newest report per brand is used."""
    def end_date(title):
        m = re.findall(r"(\d{1,2})/(\d{1,2})/(\d{4})", title)
        return (int(m[-1][2]), int(m[-1][0]), int(m[-1][1])) if m else (0, 0, 0)
    newest = {}
    for rep in reports:
        co = company_of(rep["title"] + " " + (rep["members"][0]["location"] if rep["members"] else ""))
        if co not in newest or end_date(rep["title"]) > end_date(newest[co]["title"]):
            newest[co] = rep
    by_club = {}
    for co, rep in newest.items():
        rng = re.search(r"from (.+)$", rep["title"])
        for m in rep["members"]:
            club = re.sub(r"^.*?(fitness|connection|10gym)\s*-\s*", "", m["location"], flags=re.I).strip() or m["location"]
            key = f"{company_of(m['location'])}|{club}"
            c = by_club.setdefault(key, {"key": key, "company": company_of(m["location"]), "club": club,
                                         "range": rng.group(1).strip() if rng else "", "members": []})
            c["members"].append({k: v for k, v in m.items() if k != "location"})
    codes = {key: shepherd_code(password, key) for key in by_club}
    clubs = [{"key": c["key"], "company": c["company"], "club": c["club"], "count": len(c["members"]),
              "blob": encrypt_for_page({"range": c["range"], "members": c["members"]}, codes[c["key"]].replace("-", ""))}
             for c in sorted(by_club.values(), key=lambda c: (c["company"], c["club"]))]
    out = os.path.join(out_dir, "shepherd.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump({"generated": generated, "clubs": clubs, "codes": encrypt_for_page(codes, password)}, fh)
    print(f"Wrote {out}: {sum(c['count'] for c in clubs)} lost sheep in {len(clubs)} clubs (encrypted per club)")



def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else "."
    password = os.environ.get("SHEPHERD_PASSWORD") or os.environ.get("RATES_PASSWORD", "")
    if not password:
        sys.exit("Set SHEPHERD_PASSWORD (a GitHub secret): it makes the club codes and encrypts the data.")
    reports, errors = [], []
    for f in list_folder(ROOT_FOLDER, []):
        if f["kind"] != "file" or not re.search(r"lost sheep", f["folder"], re.I):
            continue
        if len(f["id"]) > 40:
            errors.append(f"{f['name']}: is a Google Doc, so its table can't be read")
            continue
        try:
            members = []
            ls = read_lost_sheep(f, members)
            if ls and members:
                reports.append({"title": ls["title"], "members": members})
        except Exception as e:  # keep going with the other reports
            errors.append(f"{f['name']}: {e}")
            print("ERROR", f["name"], e, file=sys.stderr)
    if not reports:
        sys.exit("No lost sheep reports found. " + "; ".join(errors))
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    write_shepherd(reports, password, generated, out_dir)
    for e in errors:
        print("Skipped:", e)


if __name__ == "__main__":
    main()
