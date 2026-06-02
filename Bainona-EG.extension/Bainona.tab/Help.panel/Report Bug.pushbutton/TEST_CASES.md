# TEST_CASES — Report Bug

## v1.0 baseline

- [ ] Click button → TaskDialog opens showing Revit version and username
- [ ] No errors.log exists yet → dialog shows "(no log file yet)" message, not crash
- [ ] errors.log exists → last 25 lines shown in dialog content
- [ ] CommandLink 1 "Open GitHub Issues" → default browser opens to GitHub new-issue form
- [ ] CommandLink 2 "Open Log Folder" → Explorer opens at %APPDATA%\Bainona-EG\
- [ ] Log folder doesn't exist yet → CommandLink 2 creates folder, then opens Explorer
- [ ] Close button → dialog closes, nothing opened
