# Relinquish All Mine — Test Cases

Version under test: 1.0.0.0 (`pending test`). Use a throw-away copy of a
central model on the office server, never a live project central.

The first line of every run prints the tool version and the path of the
`script.py` that ran. Check it before anything else: if the path is not the
folder you meant to test, you are testing other code.

## Setup

- A test central `<TEST>_Central.rvt` saved in the Revit version under test,
  on a server share you can reach BOTH through a mapped drive (e.g. `S:\`)
  and through its UNC path (`\\server\share\...`).
- In a local of it, borrow a few elements and make a user workset editable
  (Collaborate > Worksets > Editable = Yes), sync once, then close the local
  WITHOUT relinquishing.
- Optional: a second central saved in an older Revit version.

## Cases

| # | Revit | Case | Expected |
|---|---|---|---|
| 1 | 2024 / 2025 / 2026 / 2027 | Button with NO model open (start screen) | Button visible and enabled; window opens; header shows the Revit version and username |
| 2 | any | + Add Files → the test central | Row "Ready", ticked, Saved In = current version |
| 3 | any | + Add Files → a LOCAL of the test central | Row shows the CENTRAL's name and folder, status "Ready: you picked local copy …; this runs on its central", **unticked** |
| 4 | any | + Add Files → a non-workshared .rvt | Row "Not workshared", checkbox disabled |
| 5 | any | + Add Files → central saved in an older version | "Saved in Revit 20xx: run this tool in Revit 20xx", checkbox disabled, file never opened |
| 6 | any | + Add Folder → folder holding centrals, backups and `_backup` folders | Only centrals/locals listed; `.0001.rvt` and `_backup` contents skipped |
| 7 | any | Add the same central twice, once via `S:\…` and once via `\\server\…` | Second add reports "already listed" |
| 8 | any | Open a project that LINKS the test central, then Re-check | "Loaded as a link in an open model", disabled |
| 9 | any | Open a local of the test central **made through the UNC path**, add the central through the **mapped drive**, Re-check | "A local copy is open here …", disabled |
| 10 | any | Run on the test central (setup above) | Output: Released; summary dialog Released 1. Open a new local as a second user: the elements/workset are no longer owned by the first user (Collaborate > Worksets, Owner column empty) |
| 11 | any | Run with Compact ticked | Released, detail "Synchronized + compacted" |
| 12 | any | Sync comment | Collaborate > Show History on the central shows the comment |
| 13 | any | Close and reopen the tool | List, Compact and comment restored; every row "Not checked yet", unticked; window opens without a pause |
| 14 | any | Re-check after 13 | Rows read; NOTHING ticked until you tick it |
| 15 | any | Cancel / ✕ | Nothing opened; output window stays empty |
| 16 | any | Run while another user is syncing the same central | Either waits and Releases or reports "Sync failed: …" — no crash, file closed |

Not testable by hand: `relinquish_one` never closes a document that was open
before it called `OpenDocumentFile`. That guard only matters if the open-model
check in the window ever misses a spelling of a path; the window is modal, so
the session cannot change while it is open.
