# TEST_CASES — HTML Window Test

A developer test of an HTML/CSS/JS tool window (WebView2). Read-only.
Do a FULL Revit restart first: this version adds `lib/bainona/webview.py`.

## 1.0.0.0 (pending test)

- [ ] The button appears in Dev panel, third in the stack, with its icon (light and dark theme)
- [ ] Click → the window opens over Revit within about 1 s, navy header, no white flash
- [ ] Hero line shows the model name and the row count; the Bridge ms tile fills in
- [ ] Filter box filters as you type; Esc in a non-empty filter clears it (window stays open)
- [ ] All / Views / Levels switch and column-header sorting work
- [ ] Ticking rows updates the Selected tile; Reload selected is greyed out with 0 ticked
- [ ] A toast "Python called this through ExecuteScriptAsync" appears once after opening
- [ ] Drag the window by the navy header; resize from an edge
- [ ] Click Reload selected with 2 rows ticked → window closes; output lists `reload` and both elements by name
- [ ] Cancel, Esc and the X each close with "closed / cancelled"
- [ ] Output: "Document modified: before False, after False" on a freshly opened model
- [ ] Output: "Browser while open: 5-6 processes" and a "right after closing" line
- [ ] Open it 3 times in a row: the "Revit private memory ... after" figure does not keep growing
- [ ] No "Errors inside the window" section in the output
- [ ] Shift+click → F12 opens DevTools; right-click shows the browser menu
- [ ] Plain click → F12, F5, Ctrl+P and right-click do nothing
- [ ] Revit stays responsive after the window closes, with no error on any of the 3 opens
- [ ] Revit 2025: same checks (in the agent test it took ~2.4 s to show the page, against ~0.85 s on 2023)
- [ ] Report Bug shows a `[LAUNCH]` entry for HTML Window Test
