# Sheet Studio (old), archived

The first Sheet Studio button (ribbon title "Sheet Studio (old)"), last version 1.4.1.0.
It lived in `Bainona-EG.extension/Bainona.tab/Sheets.panel/col1.stack/Sheet Studio.pushbutton`.
Tabs: Sheets, Placeholders, Revisions, Export. It closed and reopened for every action.
Replaced by the new Sheet Studio 1.14.1.0 (`Sheets.panel/Sheet Studio Next.pushbutton`), which has every page.
Retired in extension 1.77.0. This folder is outside `Bainona-EG.extension`, so pyRevit does not load it.
No test loads code from here; the shared modules it used stay in `lib/bainona/`.
History of the moved files: `git log --follow -- "archive/sheet-studio-old/script.py"`.
