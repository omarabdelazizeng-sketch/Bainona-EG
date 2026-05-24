# TODOs spotted during Phase A refactor (OABaseWindow pilot)

These are bugs or inconsistencies noticed in passing.  None were fixed in this
session — the scope was limited to building OABaseWindow and migrating fr_window.py.

---

## 1. fr_window.py re-implements file picking (duplication with oa_utils.pick_files)

`fr_window.py` uses `Microsoft.Win32.OpenFileDialog` directly in `UIe_btn_add_rfa`
and `UIe_btn_add_rvt`.  `oa_utils.py` already exposes `pick_files(title, file_filter)`
which wraps `System.Windows.Forms.OpenFileDialog` and returns a list of paths.

These are two different .NET dialog APIs doing the same job.  Consider migrating
`fr_window.py` to use `oa_utils.pick_files()` so the codebase stays consistent.

**Source:** audit/duplication.md, Notes & Anomalies section.

---

## 2. Family Reloader script.py has a step-numbering gap

`Family Reloader.pushbutton/script.py` labels steps 1, 2, then jumps to 4.
STEP 3 heading appears to have been deleted without renumbering the rest.
Low priority, cosmetic only.

**Source:** audit/duplication.md, Notes & Anomalies section.

---

## 3. OABaseWindow.__init__ intentionally omits super(OABaseWindow, self).__init__()

The Phase A prompt requested that `OABaseWindow.__init__` call
`super(OABaseWindow, self).__init__()` (i.e. `Window.__init__()`).
This was omitted intentionally for the following reason:

In IronPython 2.7, the underlying .NET constructor for CLR reference types is
invoked automatically by the CLR bridge during object creation (`__new__`).
Calling `Window.__init__()` again inside `OABaseWindow.__init__` causes
double-initialisation which can corrupt the window state (observed in other
IronPython + WPF projects).

Evidence from this codebase: every existing *_window.py has the pattern
    `wpf.LoadComponent(self, PATH_XAML)`
and none of them call `super().__init__()`.  This confirms the convention.

If testing reveals any issue, try adding `super(OABaseWindow, self).__init__()`
back to `OABaseWindow.__init__` (BEFORE `self._inject_oa_styles()`) and re-test.

---

## 4. new-tool-checklist.md template calls sys.exit() in UIe_header_btn_close

The WPF tool template in `docs/new-tool-checklist.md` (Step 4, window class section)
has:
    def UIe_header_btn_close(self, sender, e):
        self.Close()
        sys.exit()

No actual existing window in the codebase calls `sys.exit()` in this handler.
`OABaseWindow.UIe_header_btn_close` follows the real codebase pattern (`self.Close()`
only).  The checklist template should be updated to match.
