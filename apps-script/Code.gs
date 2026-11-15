/**
 * Shepherd team log: who was texted, replied, booked… so trainers don't double-text.
 *
 * Standalone Apps Script for the Shepherd site, attached to the "Shepherd log" spreadsheet
 * (Extensions → Apps Script from that sheet). It only reads and writes that sheet's "Log" tab:
 * When, Club, Member ID, Status, By, Channel. No phone numbers or messages are stored.
 *
 *   GET  <web app url>?shepherd=<club key>   -> { ok, log: [{ id, status, by, channel, at }] }
 *        Latest entry per member for that club ("Clear" entries hide the member's status).
 *   POST <web app url>  body (JSON as text/plain):
 *        { shepherd: { club, id, status, by, channel } }  -> { ok }
 *
 * Setup: see README.md in the Shepherd repo (deploy as a web app: Execute as Me, Who has access: Anyone).
 */

const LOG_TAB = "Log";
const HEADERS = ["When", "Club", "Member ID", "Status", "By", "Channel"];
const STATUSES = ["Texted", "Replied", "Booked", "Not interested", "Wrong number", "Clear"];

function doGet(e) {
  const club = e && e.parameter && e.parameter.shepherd;
  if (!club) return json_({ ok: true, app: "shepherd" });
  return json_({ ok: true, log: clubLog_(String(club)) });
}

function doPost(e) {
  let body;
  try {
    body = JSON.parse(e.postData.contents);
  } catch (err) {
    return json_({ ok: false, error: "Bad request" });
  }
  if (!body || !body.shepherd) return json_({ ok: false, error: "Bad request" });
  return json_(logEntry_(body.shepherd));
}

function logSheet_() {
  const ss = SpreadsheetApp.getActiveSpreadsheet();
  let sheet = ss.getSheetByName(LOG_TAB);
  if (!sheet) {
    sheet = ss.getSheets().length === 1 && ss.getSheets()[0].getLastRow() === 0
      ? ss.getSheets()[0].setName(LOG_TAB)
      : ss.insertSheet(LOG_TAB);
  }
  if (sheet.getLastRow() === 0) {
    sheet.appendRow(HEADERS);
    sheet.setFrozenRows(1);
    sheet.getRange("C:C").setNumberFormat("@"); // keep member IDs as text
  }
  return sheet;
}

function logEntry_(s) {
  const club = String(s.club || "").slice(0, 120);
  const id = String(s.id || "");
  const status = String(s.status || "");
  if (!club || !/^\d{1,20}$/.test(id) || STATUSES.indexOf(status) < 0) return { ok: false, error: "Bad request" };
  const lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    logSheet_().appendRow([new Date(), club, id, status, String(s.by || "").slice(0, 60), String(s.channel || "").slice(0, 20)]);
  } finally {
    lock.releaseLock();
  }
  return { ok: true };
}

function clubLog_(club) {
  const rows = logSheet_().getDataRange().getValues().slice(1);
  const latest = {};
  rows.forEach((r) => {
    if (String(r[1]) !== club) return;
    latest[String(r[2])] = {
      id: String(r[2]), status: String(r[3]), by: String(r[4] || ""), channel: String(r[5] || ""),
      at: r[0] instanceof Date ? r[0].toISOString() : String(r[0]),
    };
  });
  return Object.values(latest).filter((x) => x.status !== "Clear");
}

// Optional: run once from the editor to set up the Log tab and check the script can write.
function setup() {
  const sheet = logSheet_();
  Logger.log("Shepherd log ready: " + sheet.getParent().getUrl());
}

function json_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}
