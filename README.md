# Shepherd

A simple outreach list for USA Personal Training trainers to win back their club's **lost sheep**.
A trainer enters their name, picks their club and types the club's code, and sees that club's lost sheep
(from the newest lost sheep report per brand), most likely to come back first, each with a text ready to send.

- **Ranking:** paid sessions they haven't used (the strongest sign), still paying by autopay, paid before (inactive
  or expired), and a recent last session raise the score; no-shows, a cancellation and being contacted in the last
  1–2 weeks lower it. Frozen memberships and members sent to collections are parked. Hot ≥ 70, Warm ≥ 40, else Cool.
- **Texts:** each member gets a message for their situation (sessions waiting, lapsed, active but not training,
  never started), signed with the trainer's name; edit it or Shuffle for another version. **Text** opens the phone's
  Messages app with the number and message filled in, sent from the trainer's own phone. An optional
  "Reply STOP to opt out" line can be added.
- **Team log:** Text and the status menu (Replied, Booked, Not interested, Wrong number) are logged in the
  **Shepherd log** spreadsheet through its own Apps Script (`apps-script/Code.gs`; member ID, status, trainer; no
  numbers or messages), so the team doesn't double-text.

## Files

| File | What it is |
| --- | --- |
| `index.html`, `style.css` | The page (same styling as the gym map) |
| `common.js` | Helpers, decryption, the log's web app URL, and the managers' **Club codes** download |
| `apps-script/Code.gs` | The Shepherd log's Apps Script (attached to the Shepherd log sheet) |
| `shepherd.js` | Sign in, ranking, messages, the list and the team log |
| `scripts/build_shepherd.py` | Builds `shepherd.json` from the lost sheep reports in the USAPT Data Drive folder |
| `.github/workflows/deploy.yml` | Builds and publishes the site to GitHub Pages every 3 hours and on each push to `main` |

## Privacy

Client phone numbers never go on the site unencrypted. The deploy writes `shepherd.json` with each club's members
(name, cell number and outreach details; no email or address) encrypted with that club's code (AES-256-GCM, key from
PBKDF2-SHA-256), so a code only opens its own club. `shepherd.json` is never committed.

Club codes are derived from the **`SHEPHERD_PASSWORD`** secret, so they need no storage and change when it changes.
Managers download them with **Club codes** (top right) and that same password. Using the same value as the gym map's
`RATES_PASSWORD` keeps the codes the same as the gym map's.

## Setup

1. **Secret:** Settings → Secrets and variables → Actions → New repository secret: `SHEPHERD_PASSWORD`.
2. **Pages:** Settings → Pages → Source: **GitHub Actions**.
3. **Deploy:** Actions → Deploy Shepherd → Run workflow (it also runs on every push to `main` and every 3 hours).
4. **Team log:** open the **Shepherd log** sheet → Extensions → Apps Script, paste in `apps-script/Code.gs`, and
   save. Deploy → New deployment → type **Web app**, Execute as **Me**, Who has access **Anyone** → Deploy, and
   allow access. Put the web app URL in `common.js` (`TRACKER_DB.url`). Until then texting works but the log is
   only on each phone.

## Later: a company number

Sending from one business number (with replies in Shepherd) would go through Twilio or similar from the Apps Script.
It needs US carrier registration (A2P 10DLC, roughly $20 up front plus a few dollars a month), about 1¢ per text,
opt-out handling and consent records. The log already records the channel, so it can sit alongside phone texts.
