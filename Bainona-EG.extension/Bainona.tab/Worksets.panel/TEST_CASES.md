# Worksets panel: test cases

Use a **detached copy saved as a new central**, never a live project model. Test in Revit 2024 and 2026, and in
the light and dark Bainona themes.

## Load
- [ ] The Worksets panel shows Live Watcher, Manage, Review and Check, with Settings in the
      slide-out. Updating from the version of 15.12.2026: Quick Status is gone.
- [ ] No error when Revit starts. Live Watcher is green (on) or red (off), matching the saved choice.
- [ ] Hover a button: a short tooltip, then (except Settings) a clip that plays and starts again.
- [ ] pyRevit Reload: the buttons still work, and a new element is moved only once.

## Live Watcher
- [ ] With a filter that sends Walls to workset A and workset B active, a new wall lands on A.
- [ ] One Undo removes the wall and the move together.
- [ ] Copy/paste of several elements: each lands on its filter's workset.
- [ ] Change a wall's type to one that belongs on another workset: it moves there and a notice says so.
- [ ] Switched off: a new wall stays on the active workset. The choice survives a Revit restart.
- [ ] Non-workshared model and family editor: nothing happens, no error.

## Workset Manager
- [ ] It stays open while you draw in Revit, and shows the changes when you go back to it.
- [ ] Opened after an hour of work, not only right after Revit starts, it opens without an error.
- [ ] Worksets page: New, Rename, Delete, Make active and Make editable each do what they say.
- [ ] Claim as mine, Claim as shared, Remove claim: after Synchronize, a second user sees the claim.
- [ ] Workset filters page: add a filter, pick categories and rules, choose a workset, Save, reopen: all kept.
- [ ] Types tab: pick exact types; only those types match.
- [ ] By category page: change the workset of two rows, Apply: the elements move, one Undo brings them back.
- [ ] Apply to model lists every move first. Cancel moves nothing; Apply reports how many moved.
- [ ] Export, then Import in another model.
- [ ] Esc clears the selection first and closes the window second. Maximise and restore work.

## Shared data with the author's IMM plugin
- [ ] A filter, a claim and an approval saved in one plugin show in the other after Refresh.
- [ ] With only the Bainona Live Watcher on, a filter saved in IMM works on the next new wall, without a sync.

## Review and Check
- [ ] Review opens the manager on its Review page: red rows first, then green.
- [ ] Show opens a view with the element; pressed again, the next view.
- [ ] Move to workset on Recommended moves red elements to their recommended workset. With a workset picked, it moves
      the selected elements there and approves them.
- [ ] Approve and Revoke approval change the rows and the counts. A second user sees the approval
      after both sync.
- [ ] The tip above the list shows on its own the first 5 times, plays 3 times and fades. Skip, Don't show again and ? work.
- [ ] Long names: the columns fit them, the window stays inside the screen, Show stays in view.
- [ ] Hover a greyed-out button under the table: its tooltip says why it is off.
- [ ] Grouping, collapsing a group and "Itemize every instance" work on a workset with thousands of elements.
- [ ] Check shows a notice. Expanded, it lists the elements; Show and Transfer act on one line.
- [ ] With no wrong elements, Check says so.

## Settings
- [ ] Live watcher does the same as the Live Watcher button, and the icon follows.
- [ ] Save keeps the values; Cancel and Esc do not. Restore defaults restores the original values in the form.
- [ ] A wrong number shows the red message and does not close the window.

## Notices
- [ ] A notice has Bainona colours in both themes, does not take focus from Revit, and fades on its own.
- [ ] Working on a workset a teammate claimed shows one notice, not one per element.
