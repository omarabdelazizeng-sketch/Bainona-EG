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

## For another user (pending test)

Setup: the BIM lead runs `py -3 dev-scripts/set_relinquish_password.py` (creates
`other_user_gate.json` in this folder). A test user `<TEST_USER>` borrows
elements in the test central (Revit started with that username), syncs, closes
the local without relinquishing. Then restart Revit under your own name. Note
the `Username=` line of `%APPDATA%\Autodesk\Revit\Autodesk Revit 20xx\Revit.ini`.
Job files: `%APPDATA%\Bainona\relinquish_other_user\` (`job.json`, `job.log`).

| # | Revit | Case | Expected |
|---|---|---|---|
| 17 | any | Rename `other_user_gate.json` away, tick a model, click For another user... | Message "Not set up yet: the BIM lead runs dev-scripts/set_relinquish_password.py"; no dialog. Put the file back |
| 18 | any | For another user... with no model ticked | "Tick the models first" message; no dialog |
| 19 | any | Dialog: OK button with password, username or the warning tick missing | OK disabled until all three are filled/ticked; changing the username unticks the warning |
| 20 | any | Type your OWN username | "That is your own Revit username: use the normal Relinquish button …"; no attempt counted |
| 21 | any | Wrong password three times | Messages show 2, 1, 0 attempts left; OK stays disabled; reopening the dialog in the same session says "Too many wrong passwords"; a Revit restart allows 3 again |
| 22 | any | Correct password + `<TEST_USER>` on the test central | Output prints the header line and "Releasing for `<TEST_USER>` through a second Revit"; a second Revit opens (40-60 s), opens/syncs/closes the model, and closes by itself |
| 23 | any | After 22: Revit.ini | `Username=` line shows YOUR name again (byte-for-byte the line noted in Setup); all other lines may differ only by Revit's own changes |
| 24 | any | After 22: summary | TaskDialog in the FIRST Revit with Released / Skipped / Failed counts and one line per model |
| 25 | any | After 22: open a new local as a third user | Collaborate > Worksets: Owner column empty for `<TEST_USER>`'s worksets; borrowed elements editable; Show History comment "Relinquished for `<TEST_USER>` by `<you>` via Bainona" |
| 26 | any | Repeat 22, kill the second Revit in Task Manager while it syncs | Revit.ini username is yours; within seconds of moving the mouse in the first Revit the summary says the second Revit stopped (job.json `state` = `abandoned`) |
| 27 | any | After 22 and 26: close everything, start Revit normally | Options > General shows YOUR username; no "started under … by mistake" dialog |
| 32 | any | For another user on a real office central (e.g. IMD0202-BEC-XXX-XXX-MOD-XX-000000) where the colleague borrowed an element | Released; `%TEMP%\Bainona_RAM` is empty afterwards; the job log shows no "opening the central directly" fallback line |
| 33 | any | With Revit closed, delete the `Username=` line from Revit.ini (repeat with the whole `[Partitions]` section gone), then 22 | Released as in 22; the output says a Username line was added and is removed again; afterwards Revit.ini has no `Username=` line again, and `[Partitions]` is gone again only in the run where it was missing before |
| 29 | any | Open a host model that LINKS the test central, open the tool, add the central | Row status (caution colour) "Linked in an open model: For another user can run it; ..."; the Run box can be ticked; hovering the status shows the whole text; count line says "1 open here (For another user only)"; Relinquish (0) stays disabled |
| 30 | any | After 29: tick the linked row plus one Ready row, click Relinquish (1) | Confirm text starts "1 ticked model(s) are open or linked in this Revit and will be SKIPPED"; only the Ready model runs |
| 31 | any | After 29: tick the linked row, For another user... with `<TEST_USER>` | Second Revit releases `<TEST_USER>`'s elements in the central although the host model stays open in the first Revit |
| 28 | any | Start a job and, before the second Revit appears, start another Revit by hand | The hand-started Revit does NOT take the job (process id differs) and shows the "started under … by mistake" dialog; the real second Revit still runs the job |

Not testable by hand: `relinquish_one` never closes a document that was open
before it called `OpenDocumentFile`. That guard only matters if the open-model
check in the window ever misses a spelling of a path; the window is modal, so
the session cannot change while it is open.
