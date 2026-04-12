# New Tool Checklist — Bainona-EG Extension

A step-by-step guide for adding a new tool to the Bainona-EG PyRevit extension.
Written against the state of the codebase as of April 2026.

---

## 1. Two Tool Types

Every tool in this extension is one of two types. Pick the right one before you write a line of code.

| | **Simple tool** | **WPF tool** |
|---|---|---|
| **UI** | TaskDialog + rpw FlexForm | Custom WPF window (XAML) |
| **Files** | `script.py` only | `script.py` + `_window.py` + `.xaml` |
| **Reference** | `Family Reloader`, `Sync Link Coords` | `Views From Levels` |
| **When to use** | Linear flow, 1-3 inputs | Table editing, multi-step, progress bar |

---

## 2. How PyRevit Discovers Tools

PyRevit reads the folder structure, not a config file. The names of folders control
what appears in the Revit ribbon.

```
Bainona-EG.extension/
└── Bainona.tab/              <-- one ribbon tab
    └── {Panel Name}.panel/   <-- one ribbon panel
        └── MyTool.pushbutton/    <-- one button  (simple)
            └── {Stack Name}.stack/   <-- a stack of 2-3 buttons
                └── MyTool.pushbutton/
            └── {Name}.pulldown/      <-- a dropdown group
                └── MyTool.pushbutton/
```

**Rules:**
- Folder suffix controls the UI element: `.pushbutton`, `.panel`, `.stack`, `.pulldown`
- The folder name before the suffix becomes the button label (spaces allowed)
- `__title__` in `script.py` overrides the folder name (supports `\n` for two lines)
- PyRevit automatically adds `lib/` to `sys.path`, so `from oa_utils import ...` works anywhere
- `__revit__` is injected by PyRevit at runtime — the `# noqa: F821` comment silences the IDE warning

---

## 3. Required Files per Tool

### Simple tool (minimum)
```
MyTool.pushbutton/
├── script.py        ← required — the entire tool
├── icon.png         ← required — 32x32 px, light theme
└── icon.dark.png    ← required — 32x32 px, dark theme
```

### WPF tool
```
MyTool.pushbutton/
├── script.py        ← thin entry point — imports window, calls ShowDialog()
├── my_window.py     ← Window subclass + all event handlers
├── MyToolUI.xaml    ← XAML layout
├── icon.png
└── icon.dark.png
```

Icons: if you don't have custom icons yet, copy the ones from an existing tool as
a placeholder so PyRevit doesn't show a broken button.

---

## 4. Step-by-Step: Adding a Simple Tool

### Step 1 — Create the folder

Pick which panel and stack/pulldown the button belongs in, then create the folder:

```
Bainona-EG.extension/Bainona.tab/{Panel}.panel/MyTool.pushbutton/
```

### Step 2 — Write script.py

Use this exact boilerplate. Fill in every section marked with `<`:

```python
# -*- coding: ascii -*-
# <One-line description of what this tool does>
# Author: Omar Abdelaziz

__title__  = 'Display\nName'     # \n = line break on the ribbon button
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0
Date    = DD.MM.YYYY
_____________________________________________________________________
Description:
<What the tool does and why>
_____________________________________________________________________
How-To:
1. <Step one>
2. <Step two>
_____________________________________________________________________
TODO:
[FEATURE] - <Future ideas>
_____________________________________________________________________
Last Updates:
- [DD.MM.YYYY] v1.0 -- Initial release
_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

import traceback

from Autodesk.Revit.DB import (
    Transaction,
    FilteredElementCollector,
    # ... only what you actually use
)
from Autodesk.Revit.UI import (
    TaskDialog,
    TaskDialogCommonButtons,
    TaskDialogResult,
)
from pyrevit import script as pyscript
# from oa_utils import some_helper   <-- import shared helpers as needed

output = pyscript.get_output()
logger = pyscript.get_logger()

uidoc = __revit__.ActiveUIDocument   # noqa: F821
doc   = uidoc.Document
app   = __revit__.Application        # noqa: F821

output.print_md('**[STEP 1] Imports -- OK**')


# =============================================================================
# STEP 2 -- HELPERS  (add private functions here, one per logical task)
# =============================================================================

output.print_md('**[STEP 2] Helpers ready -- OK**')


# =============================================================================
# STEP 3 -- MAIN
# =============================================================================

def main():

    output.print_md('## <Tool Name>')

    # [3-A] <First action>
    output.print_md('**[3-A] <Doing first thing>...**')
    try:
        pass  # your code here
    except Exception as ex:
        output.print_md('**[ERROR] [3-A] <What failed>:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Error [3-A]', str(ex))
        return

    # [3-B] Transaction
    output.print_md('**[3-B] Starting transaction...**')
    t = Transaction(doc, '<Descriptive name for undo stack>')
    try:
        t.Start()
        # do work here
        t.Commit()
        output.print_md('**[3-B] Transaction committed -- OK**')
    except Exception as ex:
        try:
            t.RollBack()
        except Exception:
            pass
        output.print_md('**[ERROR] [3-B] Transaction failed:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('Error [3-B]', str(ex))
        return

    # [3-C] Summary
    output.print_md('---')
    output.print_md(
        '## Summary\n| | |\n|---|---|\n'
        '| Done | {0} |\n'
        '| Errors | {1} |'.format(0, 0)   # replace with real counts
    )
    TaskDialog.Show('<Tool Name> -- Done', '<Result message>')


if __name__ == '__main__':
    main()
```

### Step 3 — Add icons

Place `icon.png` and `icon.dark.png` (32x32 px) in the pushbutton folder.

### Step 4 — Reload PyRevit

In Revit: **pyRevit tab → Reload**. Your button should appear in the ribbon.

### Step 5 — Self-review before calling it done

Re-read the full `script.py` and check:
- [ ] Every import is actually used
- [ ] No wildcard imports (`from X import *`)
- [ ] Every step that can fail is wrapped in its own try/except
- [ ] No bare `except: pass`
- [ ] Transaction has a rollback path
- [ ] Cancellable selections catch `Exception` (not just specific types)
- [ ] `main()` ends with a summary table + `TaskDialog`
- [ ] Any logic block of 3+ lines used elsewhere is moved to `oa_utils.py`

---

## 5. Step-by-Step: Adding a WPF Tool

### Step 1 — Create the folder

Same as simple tool. WPF tools also live in `.pushbutton/` folders.

### Step 2 — Write script.py (thin entry point)

```python
# -*- coding: ascii -*-
# <Tool description>
# Author: Omar Abdelaziz

__title__  = 'Tool\nName'
__author__ = 'Omar Abdelaziz'
__doc__    = """Version = 1.0
Date    = DD.MM.YYYY
_____________________________________________________________________
Description:
<What the tool does>
_____________________________________________________________________
How-To:
1. Click the button.
2. Configure the window.
3. Click Generate / Apply / OK.
_____________________________________________________________________
TODO:
_____________________________________________________________________
Last Updates:
- [DD.MM.YYYY] v1.0 -- Initial release
_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

import traceback

from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

from my_window import OA_MyToolWindow   # import your Window subclass

output = pyscript.get_output()
logger = pyscript.get_logger()
uidoc  = __revit__.ActiveUIDocument   # noqa: F821
doc    = uidoc.Document
app    = __revit__.Application        # noqa: F821

output.print_md('**[STEP 1] Imports -- OK**')


# =============================================================================
# STEP 2 -- MAIN
# =============================================================================

def main():

    output.print_md('**[2-A] Launching <Tool Name>...**')
    try:
        window = OA_MyToolWindow()
    except Exception as ex:
        output.print_md('**[ERROR] [2-A] Could not create window:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        TaskDialog.Show('OA-Tools Error', str(ex))
        return

    output.print_md('**[2-A] Window created -- OK**')
    window.ShowDialog()
    output.print_md('**[2-A] <Tool Name> closed.**')


if __name__ == '__main__':
    main()
```

### Step 3 — Write the XAML (MyToolUI.xaml)

Use the dark theme tokens from `Views From Levels` as your starting point.
All WPF windows must have these attributes on the root `<Window>`:

```xml
<Window xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"
        xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml"
        WindowStyle="None"
        AllowsTransparency="True"
        WindowStartupLocation="CenterScreen"
        Width="800" Height="500"
        Background="Transparent"
        FontFamily="Poppins"
        FontSize="12">

    <Window.Resources>
        <!-- Color tokens — always use these, never hardcode hex elsewhere -->
        <SolidColorBrush x:Key="accent" Color="#FF9A2E"/>
        <SolidColorBrush x:Key="bg1"    Color="#1C1C1C"/>
        <SolidColorBrush x:Key="bg2"    Color="#2B2B2B"/>
        <SolidColorBrush x:Key="bg3"    Color="#3A3A3A"/>
        <SolidColorBrush x:Key="white"  Color="#F2F2F2"/>
        <SolidColorBrush x:Key="gray"   Color="#999999"/>
    </Window.Resources>

    <!-- Wrap everything in a Border for the rounded dark background -->
    <Border Background="{StaticResource bg1}" CornerRadius="8"
            BorderBrush="{StaticResource bg3}" BorderThickness="1">
        <Grid>
            <Grid.RowDefinitions>
                <RowDefinition Height="40"/>  <!-- Header (drag bar + close) -->
                <RowDefinition Height="*"/>   <!-- Content                   -->
                <RowDefinition Height="46"/>  <!-- Footer (Cancel + OK)      -->
            </Grid.RowDefinitions>

            <!-- HEADER -->
            <Border Grid.Row="0" Background="{StaticResource bg2}"
                    CornerRadius="8,8,0,0" MouseLeftButtonDown="UIe_header_drag">
                <Grid>
                    <TextBlock Text="Tool Name" Foreground="{StaticResource white}"
                               FontWeight="SemiBold" FontSize="13"
                               VerticalAlignment="Center" Margin="14,0,0,0"/>
                    <Button Content="✕" HorizontalAlignment="Right" Margin="0,0,12,0"
                            Click="UIe_header_btn_close"
                            Background="Transparent" Foreground="{StaticResource gray}"
                            BorderThickness="0" Cursor="Hand" FontSize="14"
                            VerticalAlignment="Center"/>
                </Grid>
            </Border>

            <!-- CONTENT: add your controls here in Grid.Row="1" -->

            <!-- FOOTER -->
            <Border Grid.Row="2" Background="{StaticResource bg2}"
                    Margin="0,1,0,0" CornerRadius="0,0,8,8">
                <StackPanel Orientation="Horizontal" HorizontalAlignment="Right"
                            VerticalAlignment="Center" Margin="0,0,12,0">
                    <Button Content="Cancel" Click="UIe_btn_cancel"
                            Background="{StaticResource bg3}"
                            Foreground="{StaticResource gray}"
                            BorderThickness="0" Padding="12,6"
                            Cursor="Hand" FontFamily="Poppins" FontSize="12"
                            Margin="0,0,8,0"/>
                    <Button x:Name="UI_btn_ok"
                            Content="⚡  Apply"
                            Click="UIe_btn_ok"
                            Background="{StaticResource accent}"
                            Foreground="{StaticResource bg1}"
                            BorderThickness="0" Padding="18,8"
                            FontWeight="SemiBold" Cursor="Hand"
                            FontFamily="Poppins" FontSize="12"/>
                </StackPanel>
            </Border>
        </Grid>
    </Border>
</Window>
```

### Step 4 — Write the window class (my_window.py)

```python
# -*- coding: ascii -*-
# <Tool Name> -- main window class
# Author: Omar Abdelaziz

import os
import sys
import traceback

import clr
clr.AddReference('PresentationFramework')
clr.AddReference('PresentationCore')

import wpf
from System.Windows import Window, MessageBox, MessageBoxButton, MessageBoxResult, Thickness
from System.Windows.Input import MouseButtonState

from Autodesk.Revit.DB import Transaction
from Autodesk.Revit.UI import TaskDialog
from pyrevit import script as pyscript

# from oa_utils import some_helper   <-- import shared helpers as needed

output    = pyscript.get_output()
uidoc     = __revit__.ActiveUIDocument   # noqa: F821
doc       = uidoc.Document
PATH_XAML = os.path.join(os.path.dirname(__file__), 'MyToolUI.xaml')


class OA_MyToolWindow(Window):

    def __init__(self):
        wpf.LoadComponent(self, PATH_XAML)
        # initialize state
        self._load_data()

    # =========================================================================
    # SETUP
    # =========================================================================

    def _load_data(self):
        """Read whatever you need from the model on startup."""
        pass

    # =========================================================================
    # HELPERS
    # =========================================================================

    def _confirm(self, message):
        result = MessageBox.Show(message, 'OA-Tools | <Tool Name>', MessageBoxButton.YesNo)
        return result == MessageBoxResult.Yes

    def _alert(self, message):
        MessageBox.Show(message, 'OA-Tools | <Tool Name>', MessageBoxButton.OK)

    # =========================================================================
    # ACTION
    # =========================================================================

    def _apply(self):
        """Core logic. Called when the user clicks Apply / OK."""
        t = Transaction(doc, 'OA-Tools: <Tool Name>')
        try:
            t.Start()
            # do work
            t.Commit()
        except Exception as ex:
            try:
                t.RollBack()
            except Exception:
                pass
            output.print_md('**[ERROR] Transaction failed:** {0}'.format(str(ex)))
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
            TaskDialog.Show('OA-Tools Error', str(ex))
            return

        TaskDialog.Show('<Tool Name> -- Done', 'Completed successfully.')

    # =========================================================================
    # EVENT HANDLERS  (names must match Click="..." in the XAML)
    # =========================================================================

    def UIe_header_drag(self, sender, e):
        if e.LeftButton == MouseButtonState.Pressed:
            self.DragMove()

    def UIe_header_btn_close(self, sender, e):
        self.Close()
        sys.exit()

    def UIe_btn_cancel(self, sender, e):
        self.Close()

    def UIe_btn_ok(self, sender, e):
        self._apply()
```

### Step 5 — Wire up XAML event names

Every `Click="..."` attribute in the XAML must have a matching method in the window
class. The naming convention used in this project:

- `UIe_` prefix for all event handlers (UI Event)
- `UI_` prefix for all named controls (`x:Name="UI_my_button"`)
- `_` prefix for all private helper methods

### Step 6 — Add icons, then reload PyRevit

Same as the simple tool.

### Step 7 — Self-review before calling it done

Same checklist as simple tools, plus:
- [ ] Every `x:Name` in the XAML has a matching `UIe_` handler in the window class
- [ ] `sys.exit()` is called in the close-button handler (required for WPF in PyRevit)
- [ ] Any `TransactionGroup` is wrapped in try/except with `tg.RollBack()` on failure
- [ ] No `Dispatcher.Invoke` between transactions (causes API context loss in Revit)
- [ ] No `TransactionGroup` wrapping WPF event handler transactions — `TransactionGroup.Assimilate()` silently discards all changes when called from inside a WPF `ShowDialog()` event handler. Use individual `Transaction` per item instead.
- [ ] DataGrid boolean columns use `DataGridCheckBoxColumn`, not `DataGridTemplateColumn`
      (the template version overwrites initial `True` values to `False` on first render)

---

## 6. Shared Library — oa_utils.py

Before writing any helper function, check `lib/oa_utils.py`. It already has:

| Function | What it does |
|---|---|
| `get_link_type_name_map(doc, output)` | Dict of `ElementId → link type name` |
| `get_link_type_name(name_map, inst, output)` | Name for a single link instance |
| `get_link_instances_by_name(doc, name_map, name, output)` | All instances of a named link |
| `pick_files(title, file_filter)` | Windows multi-select file picker |
| `get_save_method(doc)` | Returns `'save'` or `'sync'` for a document |
| `do_save(doc)` | Plain local save |
| `do_sync(doc, output)` | Sync to central |
| `get_family_owner(doc, family_name, output)` | Checkout owner or None |
| `get_all_views(doc)` | All non-template views |
| `get_view_templates(doc)` | Dict of `name → ElementId` for templates |
| `get_scope_boxes(doc, output)` | Dict of `name → ElementId` for scope boxes |
| `get_user_worksets(doc, output)` | Dict of `name → WorksetId` |
| `make_unique_view_name(doc, desired_name)` | Appends (2), (3)... if name exists |
| `get_all_levels(doc)` | All Level elements sorted by elevation |
| `get_plan_view_types(doc)` | Dict of `ViewFamily → ViewFamilyType` |
| `transforms_are_distinct(transforms)` | True if origins differ by > 0.01 ft |

**When to add to oa_utils.py:** any helper used by more than one tool, or any block
of 3+ lines that you would otherwise copy-paste. One place to fix, everywhere fixed.

---

## 7. IronPython 2.7 Gotchas

Things that work in CPython but will break here:

| Do NOT use | Use instead |
|---|---|
| f-strings `f'hello {x}'` | `'hello {0}'.format(x)` |
| `print(x)` | `output.print_md(...)` |
| `pip install` anything | Everything must already be in the Revit/PyRevit runtime |
| `from X import *` | Explicit imports only |
| `except Exception as e:` then ignore it | Always log + surface the error |
| `revit.doc` (rpw shortcut) | `__revit__.ActiveUIDocument.Document` |
| `clr.AddReference` after first import | Put all `clr.AddReference` calls at the top of the file |

---

## 8. Quick Pre-Merge Checklist

Before committing a new tool:

- [ ] Folder name ends with `.pushbutton`
- [ ] `script.py` has the full file header (`__title__`, `__author__`, `__doc__`)
- [ ] `icon.png` and `icon.dark.png` exist
- [ ] All imports are explicit (no wildcards)
- [ ] `doc` comes from `uidoc.Document`, never from `revit.doc`
- [ ] Every step has its own try/except with `output.print_md` + `TaskDialog`
- [ ] No bare `except: pass`
- [ ] Transactions have rollback paths
- [ ] `main()` ends with a summary table + result TaskDialog
- [ ] Any shared logic is in `oa_utils.py`, not copy-pasted
- [ ] Full file re-read done — no leftover unused imports, no missing names
