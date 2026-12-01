"""Builds shepherd.json for the Shepherd site from the lost sheep reports in the shared
"USAPT Data" Drive folder (any folder with "lost sheep" in its name).

It uses only the public "Anyone with the link" views (no credentials). Each club's members (name,
cell number and outreach details; no email or address) are written as they are, not encrypted:
anyone with the site's link can read them.

With SITE_PASSWORD set, the lists are published only encrypted with it (shepherd.enc.json).

Usage: [SITE_PASSWORD=...] python scripts/build_shepherd.py [output folder]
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
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

import openpyxl
import xlrd

# The Drive folder with the data. Set the DRIVE_FOLDER_ID repo variable (or secret) to use another folder.
ROOT_FOLDER = os.environ.get("DRIVE_FOLDER_ID", "").strip() or "1mLoeOAb2twG-9sC97JyXfaTElyjwoPm9"

UA = {"User-Agent": "Mozilla/5.0 (drive-data)"}

# Drive access. With GOOGLE_SERVICE_ACCOUNT (a GitHub secret: the service account's JSON key) the build
# logs in to the Drive API as that service account, so the Drive folder can stay private (shared with
# the service account's email). Without it, the folder has to be shared "Anyone with the link".
_SA_TOKEN = {}


def _sa_token():
    raw = os.environ.get("GOOGLE_SERVICE_ACCOUNT", "").strip()
    if not raw:
        return ""
    if _SA_TOKEN.get("exp", 0) > time.time() + 60:
        return _SA_TOKEN["token"]
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    key = json.loads(raw)
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=")
    now = int(time.time())
    claims = {"iss": key["client_email"], "scope": "https://www.googleapis.com/auth/drive.readonly",
              "aud": "https://oauth2.googleapis.com/token", "iat": now, "exp": now + 3600}
    unsigned = b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode()) + b"." + b64(json.dumps(claims).encode())
    pk = serialization.load_pem_private_key(key["private_key"].encode(), password=None)
    jwt = unsigned + b"." + b64(pk.sign(unsigned, padding.PKCS1v15(), hashes.SHA256()))
    body = urllib.parse.urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": jwt.decode()}).encode()
    with urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=body, headers=UA), timeout=60) as r:
        tok = json.load(r)
    _SA_TOKEN.update(token=tok["access_token"], exp=now + int(tok.get("expires_in", 3600)))
    return _SA_TOKEN["token"]


def _api_url(url):
    """The Drive API equivalent of a public Drive / Sheets download link (for the service account)."""
    m = re.match(r"https://drive\.usercontent\.google\.com/download\?id=([\w-]+)", url)
    if m:
        return f"https://www.googleapis.com/drive/v3/files/{m.group(1)}?alt=media&supportsAllDrives=true"
    m = re.match(r"https://docs\.google\.com/spreadsheets/d/([\w-]+)/export\?format=(\w+)", url)
    if m:
        mime = {"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "csv": "text/csv"}[m.group(2)]
        return f"https://www.googleapis.com/drive/v3/files/{m.group(1)}/export?mimeType={urllib.parse.quote(mime)}"
    return url


def get(url, binary=False):
    token = _sa_token()
    headers = dict(UA, Authorization=f"Bearer {token}") if token else UA
    with urllib.request.urlopen(urllib.request.Request(_api_url(url) if token else url, headers=headers), timeout=120) as r:
        data = r.read()
    return data if binary else data.decode("utf-8", "replace")


def list_folder(folder_id, path):
    if _sa_token():
        files, page_token = [], ""
        while True:
            q = urllib.parse.urlencode({"q": f"'{folder_id}' in parents and trashed = false", "pageSize": 1000,
                                        "fields": "nextPageToken,files(id,name,mimeType)", "pageToken": page_token,
                                        "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"})
            res = json.loads(get(f"https://www.googleapis.com/drive/v3/files?{q}"))
            for f in res.get("files", []):
                if f["mimeType"] == "application/vnd.google-apps.folder":
                    files += list_folder(f["id"], path + [f["name"]])
                else:
                    kind = "sheet" if f["mimeType"] == "application/vnd.google-apps.spreadsheet" else "file"
                    files.append({"id": f["id"], "name": f["name"], "folder": "/".join(path), "kind": kind})
            page_token = res.get("nextPageToken", "")
            if not page_token:
                return files
    try:
        page = get(f"https://drive.google.com/embeddedfolderview?id={folder_id}")
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            sys.exit("The Drive folder isn't shared by link (it's private), so the build can't read it. Add the "
                     "GOOGLE_SERVICE_ACCOUNT repo secret (a service account JSON key; share the folder with its "
                     "email as Viewer) — see the README.")
        raise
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
    """Same format the Rates page writes (rates.js, v2): gzip, then AES-256-GCM with a key from
    PBKDF2-SHA-256 of the password. The page opens it with the rates password."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    salt, iv = os.urandom(16), os.urandom(12)
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=iterations).derive(password.encode())
    ct = AESGCM(key).encrypt(iv, gzip.compress(json.dumps(obj, separators=(",", ":")).encode()), None)
    b = lambda x: base64.b64encode(x).decode()
    return {"v": 2, "iter": iterations, "salt": b(salt), "iv": b(iv), "ct": b(ct)}


def write_shepherd(reports, generated, out_dir):
    """shepherd.json: each club's lost sheep (names, cell numbers and outreach details, no email or
    address). Not encrypted: anyone with the site's link can read it. The newest report per brand is used."""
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
    clubs = [{"key": c["key"], "company": c["company"], "club": c["club"], "count": len(c["members"]),
              "range": c["range"], "members": c["members"]}
             for c in sorted(by_club.values(), key=lambda c: (c["company"], c["club"]))]
    out = os.path.join(out_dir, "shepherd.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump({"generated": generated, "clubs": clubs}, fh, separators=(",", ":"))
    print(f"Wrote {out}: {sum(c['count'] for c in clubs)} lost sheep in {len(clubs)} clubs")
    # SITE_PASSWORD locks the site: publish the lists only encrypted with it (lock.js asks for it).
    password = os.environ.get("SITE_PASSWORD", "")
    if password:
        with open(out, encoding="utf-8") as fh:
            data = json.load(fh)
        with open(os.path.join(out_dir, "shepherd.enc.json"), "w", encoding="utf-8") as fh:
            json.dump(encrypt_for_page(data, password), fh)
        os.remove(out)
        print("Encrypted it with the site password as shepherd.enc.json")



def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else "."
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
    write_shepherd(reports, generated, out_dir)
    for e in errors:
        print("Skipped:", e)


if __name__ == "__main__":
    main()
