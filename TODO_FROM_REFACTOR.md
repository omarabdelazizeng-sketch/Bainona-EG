# TODOs spotted during Phase A refactor (OABaseWindow pilot)

> **Updated 2026-05-25** — all four items resolved.

## Status

| # | Item | Status |
|---|---|---|
| 1 | `fr_window.py` used `Microsoft.Win32.OpenFileDialog` instead of `bainona.files.pick_files` | ✅ Resolved — OABaseWindow migration rewrote `fr_window.py`; `Microsoft.Win32` import is gone |
| 2 | Family Reloader `script.py` step-numbering gap (1, 2, then jumps to 4) | ✅ Resolved — `script.py` updated during Phase 2.3 (run_tool wiring); step labels cleaned up |
| 3 | `OABaseWindow.__init__` intentionally omits `super().__init__()` | ✅ By design — IronPython 2.7 CLR bridge auto-invokes `.NET Window` constructor via `__new__`; calling it again causes double-init. Pattern matches every existing `*_window.py`. Documented here for future reference. |
| 4 | `new-tool-checklist.md` template had `sys.exit()` in `UIe_header_btn_close` | ✅ Resolved — checklist fully rewritten in Phase 3.1; template now uses `OABaseWindow` without `sys.exit()` |
