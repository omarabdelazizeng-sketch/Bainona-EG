# Relinquish All Mine — Test Cases

Version under test: 1.0.0.0 (`pending test`). Use a throw-away copy of a
central model on the office server, never a live project central.

## Setup

- A test central `<TEST>_Central.rvt` saved in the Revit version under test.
- In a local of it, borrow a few elements and make a user workset editable
  (Collaborate > Worksets > Editable = Yes), then close the local WITHOUT
  syncing or relinquishing.
- Optional: a second central saved in an older Revit version.

## Cases

| # | Revit | Case | Expected |
|---|---|---|---|
| 1 | 2024 / 2025 / 2026 / 2027 | Button with NO model open (start screen) | Button enabled; window opens; header shows the Revit version and username |
| 2 | any | + Add Files → the test central | Row "Ready", ticked, Saved In = current version |
| 3 | any | + Add Files → a LOCAL of the test central | Row shows the CENTRAL path, not the local |
| 4 | any | + Add Files → a non-workshared .rvt | Row "Not workshared", checkbox disabled |
| 5 | any | + Add Files → central saved in an older version | "Saved in Revit 20xx: run this tool in Revit 20xx", checkbox disabled, file never opened |
| 6 | any | + Add Folder → folder holding centrals, backups and `_backup` folders | Only centrals/locals listed; `.0001.rvt` and `_backup` contents skipped |
| 7 | any | Add the same central twice | Second add reports "already listed" |
| 8 | any | Open a project that LINKS the test central, then Re-check | "Loaded as a link in an open model", disabled |
| 9 | any | Open a local of the test central, then Re-check | "A local copy is open here…", disabled |
| 10 | any | Run on the test central (setup above) | Output: Released; summary dialog Released 1. Open a new local as a second user: the elements/workset are no longer owned by the first user (Collaborate > Worksets Owner column empty) |
| 11 | any | Run with Compact ticked | Released, detail "Synchronized + compacted" |
| 12 | any | Sync comment | Collaborate > Show History on the central shows the comment |
| 13 | any | Close and reopen the tool | List, Compact and comment restored |
| 14 | any | Cancel / ✕ | Nothing opened; output window stays empty |
| 15 | any | Run while another user is syncing the same central | Either waits and Releases or reports "Sync failed: …" — no crash, file closed |
| 16 | 2027 | Ribbon shows the button | Visible (`max_revit_ver: 2027`) |
