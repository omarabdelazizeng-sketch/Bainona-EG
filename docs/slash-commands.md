# Bainona-EG Slash Commands

Custom Claude Code commands for the Bainona-EG PyRevit extension.
Type any command in the Claude Code prompt bar to invoke it.

---

## `/new-tool`
**Scaffold a complete new pushbutton from scratch.**

Tell Claude what tool you want to build. It will create every file needed
so you can reload PyRevit and the button appears immediately.

**What it does:**
1. Asks for tool name, panel, type (Simple or WPF), and a one-line description
2. Reads `oa_utils.py`, `OAStyles.xaml`, and `new-tool-checklist.md` first
3. Creates `script.py`, `bundle.yaml`, and (for WPF) `_window.py` + `UI.xaml`
4. Updates the backlog in `docs/plugin-ideas.html` if the tool is listed there
5. Reports what still needs to be done manually (icons, Revit test)

**Example:**
```
/new-tool  I want a tool called "Sheet Batch Creator" in the Views panel.
           It should let the user pick a title block and generate sheets
           from a list of sheet numbers and names.
```

---

## `/plan`
**Challenge a tool idea before writing any code.**

Acts as a skeptical senior BIM developer. Catches scope creep, API
limitations, and UX problems early — before they become bugs.

**What it does:**
1. Asks what the tool does, who uses it, and what the manual workflow is today
2. Challenges scope, Revit API feasibility, UX edge cases, and maintenance risk
3. Checks the backlog scores in `docs/plugin-ideas.html`
4. Recommends Simple or WPF tool type and explains why
5. Produces a structured build plan with phases, API classes, and risks

**When to use it:** Before every new tool. Run `/plan` first, then `/new-tool`.

**Example:**
```
/plan  I want to build a tool that copies all room data from the AR model
       into MEP spaces automatically.
```

---

## `/debug`
**Diagnose a bug in any Bainona-EG tool systematically.**

Reads the actual code before suggesting anything. Never guesses.

**What it does:**
1. Asks for the error message, which tool, what triggered it, and if it's a regression
2. Reads all files for the failing tool (`script.py`, `_window.py`, `UI.xaml`)
3. Runs `python dev-scripts/validate.py` and fixes any issues it finds first
4. Works through a checklist: encoding, imports, WPF/transaction architecture,
   Revit API gotchas, ObservableCollection refresh
5. Shows exact before/after lines to change and explains *why* it broke
6. Reminds you to reload PyRevit and retest

**When to use it:** Any time a tool crashes or behaves unexpectedly in Revit.

**Example:**
```
/debug  The Link Manager crashes when I click "Remove" on a selected link.
        Error: "Object reference not set to an instance of an object"
        It was working yesterday.
```

---

## `/pr`
**Prepare a pull request — version bump, CHANGELOG, and PR description.**

Run this when a tool is built and tested. It handles all the release
bookkeeping so nothing gets forgotten.

**What it does:**
1. Asks what you built/fixed, or reads `git diff main` itself
2. Runs `python dev-scripts/validate.py` — stops if there are errors
3. Determines the correct version bump (patch / minor / major)
4. Updates `VERSION.md` with the new version string
5. Prepends a new entry to `CHANGELOG.md`
6. Generates a complete PR title, summary, change list, and testing checklist
7. Reminds you to run `sync-to-server.bat` after merging

**When to use it:** After testing is done and you're ready to merge.

**Example:**
```
/pr  Just finished the Sheet Batch Creator tool. All tests passed in Revit.
```

---

## Recommended workflow for every new tool

```
1. /plan      ← challenge the idea, get a build plan
2. /new-tool  ← scaffold all files
3. (build it)
4. /debug     ← if something breaks in Revit
5. /pr        ← when done and tested
```
