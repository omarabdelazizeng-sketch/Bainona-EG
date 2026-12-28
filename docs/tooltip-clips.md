# Tooltip clips

A short drawn clip that plays in a button's ribbon tooltip and shows how to use the tool. pyRevit does this by itself:
a file named `tooltip.mp4` in the button's folder is played, in a loop, under the tooltip text. The tool needs no code.

The idea and the look (ribbon strip on top, the tool in the middle, one caption at the bottom) come from
[IMM-Tools](https://github.com/sliver301/IMM-Tools) by Islam Abohadia (MIT). Its clip maker is not published, so the one
here is our own; no file of IMM-Tools is copied.

## Rules

**The clip**
- Name `tooltip.mp4`, in the button's own folder. 640 x 400, no sound, 6 to 12 seconds, **at most 250 KB** (every office
  PC downloads it). `test_tooltip_clips.py` checks this on every PR.
- **Revit shows the clip at about half size (330 pixels wide).** Judge it at that size: what must be read is the caption;
  the window only has to be recognised.
- One clip = the tool's main path, once: click the button, 2 or 3 actions, the result. Options and special cases belong in
  the docs site.
- First caption `1. Click <button>`. Then numbered actions, starting with a verb: `2. Tick what to number`. The last
  caption is the result, without a number, held about 1.5 s: `The doors are numbered in order`.
- A caption is at most 34 characters, simple English, the same words as the tool's window.
- End on the changed model or sheet, not on the open window.
- The window is the tool's real `.xaml`, never a redrawn copy. Show it at 0.8 of its size or larger (`w` 900 for a
  window 1120 wide) and move it to the part the step is about, instead of shrinking it to fit.
- **Made-up data only.** No project, client, person or server names, and no screenshot of a real model: the repo is public.
- Colours by name from `lib/themes/OAColors.Light.xaml`; fonts from `lib/fonts`. The maker does both.

**The tooltip text** stays as it is (version, How-To, Last Updates in `bundle.yaml`). The clip comes on top of it.

**When**
- A new tool gets its clip when its first Revit test has passed, not before: the window still changes until then.
- A change to a window or a workflow that the clip shows: make the clip again in the same PR.
- No clip for a button without a workflow (Theme, View Logs, a settings toggle).
- A clip changes no tool version and needs no Last Updates line. In Revit, check once that it plays: pyRevit **Reload** (it keeps showing the old clip until then),
  then rest the mouse on the button until the tooltip opens fully.
- Tutorial videos are something else: long, real Revit footage, never in this repo (`docs/docs-site-notes.md`).

## Make one

Nothing to install: Windows draws it (WPF) and encodes it (its own H.264 encoder).

1. Copy `dev-scripts/tooltip_clips/scenes/renumber.json` to `<tool>.json` and change it.
2. Look at the sheet, one picture with the end of every step. View it at half size. Repeat until it reads well without
   explanation:
   `powershell -NoProfile -STA -File dev-scripts/make_tooltip_clip.ps1 -Scene <tool> -Sheet .scratch/sheet.png`
3. Make the clip, which goes straight into the button's folder:
   `powershell -NoProfile -STA -File dev-scripts/make_tooltip_clip.ps1 -Scene <tool>`
4. Play it once. Too large: `-Quality 50` (default 60), or fewer changes of the whole picture.
5. `py -3 dev-scripts/test_tooltip_clips.py`, then commit the scene and the clip together.

## The scene file

```json
{
 "button": "Bainona-EG.extension/Bainona.tab/model.panel/col1.stack/Renumber.pushbutton",
 "label": "Renumber",
 "items": [ ... ],
 "steps": [ ... ]
}
```

**Items** are drawn in this order, later ones on top. The free area is x 0-640, y 44-340. Every item has an `id`; it is
hidden until a step shows it, unless `"visible": true`.

| `type` | Words |
|---|---|
| `window` | `xaml` (file in the button's folder), `x`, `y`, `w` (width in the clip); `width`, `height` (window size, not below its own minimum), `tab`, `theme` (`dark`), `data`, `props` |
| `rect`, `ellipse` | `x`, `y`, `w`, `h`, `fill`, `stroke`, `thickness`, `radius` |
| `line` | `x`, `y`, `x2`, `y2`, `stroke`, `thickness` |
| `text` | `text`, `x`, `y`, `size`, `bold`, `font` (`body`, `heading`, `mono`), `align`, `fill` |
| `image` | `file` (in the button's folder), `x`, `y`, `w`, `h` |

- All types also take `opacity` (0 to 1) and `shadow` (`true`; windows always have one).
- `"like": "<id>"` starts from an earlier item; write only what differs. Use it for the next state of a window.
- `data` fills lists and grids by control name, with the property names the `.xaml` binds to.
- `props` sets properties of named controls: `{"UI_prefix": {"Text": "DR"}, "UI_empty_msg": {"Visibility": "Collapsed"}}`.
  `"Items": ["Mark"]` fills a combo box.

**Steps** run one after the other:

| Word | Meaning |
|---|---|
| `caption` | Text at the bottom. The same caption twice in a row does not fade again |
| `target` | Where the mouse goes: `"button"`, `[x, y]`, `{"in": "<window id>", "control": "UI_btn_apply"}` or `{"in": "<window id>", "at": [x, y]}` in window pixels |
| `click` | `true` draws the click ring |
| `key` | A key shown beside the mouse, such as `"Shift"` |
| `show`, `hide` | Item ids that appear or disappear when the mouse arrives |
| `move`, `hold` | Seconds: mouse travel (0.7) and the pause after it (0.9) |

## Which buttons have one

Look for the file: `git ls-files "*tooltip.mp4"`. The four Worksets clips came with that panel and have no scene file; if
one of those windows changes, write a scene for it.
