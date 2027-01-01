const KEY = "PASTE_YOUR_SECRET_HERE";

function doPost(e) {
  const q = JSON.parse(e.postData.contents);
  if (q.key !== KEY) return out({error: "bad key"});
  const lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    const ss = SpreadsheetApp.getActiveSpreadsheet();
    let sh = ss.getSheetByName(q.tab);
    if (!sh) { sh = ss.insertSheet(q.tab); sh.appendRow(q.header); }
    const text = v => typeof v === "string" ? "'" + v : v;   // keeps leading zeros, blocks formulas
    if (q.op === "append") sh.appendRow(q.values.map(text));
    if (q.op === "cell") sh.getRange(q.row, q.col).setValue(text(q.value));
    if (q.op === "row") sh.getRange(q.row, 1, 1, q.values.length).setValues([q.values.map(text)]);
    SpreadsheetApp.flush();
    return out({data: q.op === "read" ? sh.getDataRange().getValues() : null});
  } finally {
    lock.releaseLock();
  }
}

function out(o) {
  return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON);
}
