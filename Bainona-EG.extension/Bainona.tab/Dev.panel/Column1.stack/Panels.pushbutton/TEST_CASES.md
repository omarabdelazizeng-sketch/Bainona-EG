# Ribbon Panels 1.0.0.0 -- pending test

Offline checks do not establish Revit acceptance. Run these in Revit 2022-2026
(including a pre-2025 .NET Framework host and a 2025/2026 .NET 8 host), light and
dark themes. Initial install changes shared lib modules: fully restart Revit.

- [ ] **Placement/open:** Dev has About, Theme and View Logs in Column1 plus a
  separate large Panels button. Open with/without a project; 12 panels in tab
  layout order, correct titles, stack children flattened, pulldowns listed once.
  Tooltips show recursive pushbutton counts (Sheets = 5, Template = 20).
- [ ] **Chrome/cancel:** Resize/maximize/minimize; close via Cancel, Escape,
  header X and Alt+F4 after editing ticks and groups. Ribbon and panels.json
  stay unchanged. Keyboard focus, space on checkboxes and Enter on Apply work.
- [ ] **Design:** Blue chamfered presets, auto width, 80% checkboxes, logo/divider,
  disabled Dev/Help, muted unticked rows, chips, tooltips and footer in both themes.
  Long custom names, empty groups and a long list scroll without overlap.
- [ ] **Presets:** All; Structural (includes Coordination); Mechanical/Plumbing
  (include MEP/Coordination); Electrical; Architecture. All-tagged panels remain
  shown, Dev/Help stay locked. Exactly matching presets use the primary style;
  an unmatched manual combination highlights none. Equivalent presets may both
  highlight. Show all ticks everything and updates group states and counts.
- [ ] **Group ticks:** Checked -> hides members; unchecked/partial -> shows all.
  Mixed groups have indeterminate state. Empty custom group's toggle is disabled.
- [ ] **Create/rename:** Trim names; reject blank, duplicate (case insensitive),
  Always on and Ungrouped names. Canceling a prompt changes nothing. Unicode
  names persist. Automatic groups have no Rename/Delete links.
- [ ] **Delete:** Decline confirmation -> unchanged; accept -> members move to
  Ungrouped, keeping their ticks; custom-group count updates.
- [ ] **Move:** Move to menu lists other custom groups and Ungrouped (even if
  empty), never Always on; moving preserves ticks. Empty Ungrouped disappears.
- [ ] **Drag:** Only the handle starts dragging, after the standard drag threshold.
  Drop on another group's header, empty header, panel name, checkbox or row body
  moves once and preserves ticks. Same group/Always on/outside/Escape cancels.
  Dev/Help cannot drag or move; scrolling/repeated moves still work.
- [ ] **Apply:** Hide Electrical, Apply -> it disappears immediately, summary
  reports shown/hidden/applied. Reopen -> ticks match. Show all + Apply restores
  the previously invisible panel. No Transaction/Undo item/model modification.
- [ ] **Persistence/reload:** Apply groups and ticks, restart Revit -> restored
  after the first Idling callback. Repeat using pyRevit Reload -> restored after
  rebuild. Several Reloads do not leave duplicate Idling subscriptions/errors.
- [ ] **New/removed panel:** On a test copy add a panel AND register it in the
  Bainona.tab layout, Reload -> shown in Ungrouped. Remove it -> no stale row or
  hidden entry after Apply. Existing preferences survive extension updates.
- [ ] **Corrupt/missing JSON:** Back up settings first. Missing, malformed, invalid
  schema or unsupported-version panels.json -> Always on + Ungrouped, all shown;
  startup continues. Apply replaces corrupt JSON with valid preferences.
- [ ] **Locked/identity:** Add Dev/Help to hidden manually -> startup/Apply forces
  both visible and keeps them in Always on. On a test copy give a panel a bundle
  title differing from its folder -> matching still works. Unavailable/ambiguous
  panel reports its folder name without changing an unrelated panel/tab.
- [ ] **IO/API failure:** Denied settings write reports an error, preserves old
  JSON and leaves ribbon unchanged. Missing Bainona tab/property-set failure is
  reported and never prevents startup. Settings remain a valid saved intention
  if a live ribbon panel cannot be updated; next startup retries it.

Implementation evidence:

- Offline verification on 15.11.2026: `run_checks.py` passed all 6 suites;
  `test_panel_prefs.py` passed 14 tests, including ribbon/event doubles (not a
  live Revit test). All 6 new Python files passed AST parsing.
- The real WPF renderer loaded the production XAML at 860x800 in light/dark,
  both empty and with the approved sample groups injected as preview data.
  The requested `powershell -NoProfile -STA -File ...` commands were blocked by
  this PC's script execution policy. The same renderer body ran successfully
  inline with its repository root supplied explicitly; no policy/settings change.

- No local pyRevit installation was accessible during implementation; inspected
  upstream primary sources instead.
- [Loader order, pyRevit 4.8.16](https://github.com/pyrevitlabs/pyRevit/blob/v4.8.16.24121%2B2117/pyrevitlib/pyrevit/loader/sessionmgr.py):
  `_new_session` runs extension startup before `update_pyrevit_ui`/cleanup;
  `execute_extension_startup_script` uses a persistent engine. Always defer to
  one Idling event, also on Reload when the old tab may already exist.
- [Ribbon implementation](https://github.com/pyrevitlabs/pyRevit/blob/master/pyrevitlib/pyrevit/coreutils/ribbon.py):
  `get_adwindows_object` uses `panel.Source.Title`; native wrappers filter
  invisible panels. Use `Autodesk.Windows.ComponentManager.Ribbon` directly and
  set `RibbonPanel.IsVisible`, so hidden panels can be restored. AdWindows ships
  with the target Revit versions; actual behavior still needs the host tests above.
- [Component parser](https://github.com/pyrevitlabs/pyRevit/blob/master/pyrevitlib/pyrevit/extensions/parser.py)
  iterates `os.listdir`; [container iteration](https://github.com/pyrevitlabs/pyRevit/blob/master/pyrevitlib/pyrevit/extensions/genericcomps.py)
  respects explicit layout lists. Dev.panel/bundle.yaml fixes the requested order.
