# Bainona-EG Extension

[![Checks](https://github.com/omarabdelazizeng-sketch/Bainona-EG/actions/workflows/checks.yml/badge.svg)](https://github.com/omarabdelazizeng-sketch/Bainona-EG/actions/workflows/checks.yml)

A [pyRevit](https://github.com/pyrevitlabs/pyRevit) extension for Autodesk Revit
that adds a custom **Bainona** ribbon tab with BIM workflow-automation tools
(links, views, sheets, parameters, family management, coordination, and more).

- **Language:** IronPython 2.7 · WPF (XAML) · Revit API
- **Revit support:** 2021 – 2026
- **Author:** Omar Abdelaziz — omarabdelazizeng@gmail.com

> The extension itself lives in `Bainona-EG.extension/`. pyRevit discovers tools
> by folder suffix (`.panel`, `.pushbutton`, `.pulldown`, `.stack`).

## Install

You need pyRevit installed first: https://github.com/pyrevitlabs/pyRevit/releases

Then run **one** of the installers from this repo:

| Installer | Use when |
|---|---|
| `install-extension-local.bat` | You're on the office network/VPN — connects Revit to the shared copy on the `W:` server (auto-updates). |
| `install-extension.bat` | You're working off the server — registers your local clone of this repo. |

Restart Revit and look for the **Bainona** tab in the ribbon.

## Updating

**The easy way — double-click `update-plugin.bat`.** No git commands, no GitHub Desktop.
It pulls the latest code into this repo, then lists **every** copy of the extension pyRevit
could load, each with its version, so it is obvious when Revit is reading a different folder
from the one you just updated.

That last part matters. pyRevit can have more than one extension path registered — your own
clone *and* the office server copy that `install-extension-local.bat` adds — and it silently
loads one of them. The ribbon tooltip is a cached string that survives a Reload and a full
Revit restart, so it can show an old version number while the code underneath is current, or
the reverse. Do not trust it; trust the banner the tool prints when it runs.

If your local copy has drifted (GitHub Desktop sometimes merges instead of pulling), the
script saves a `backup-<timestamp>` branch before resetting, and parks uncommitted edits with
`git stash`. Nothing is thrown away.

Doing it by hand instead:

- **Pull the latest code:** `git pull` in this repo.
- **Reload in Revit:** pyRevit tab → **Reload** — enough for a tool's own `.py`/`.xaml`.
- **Restart Revit fully** if anything under `Bainona-EG.extension/lib/` changed. IronPython
  caches shared modules in `sys.modules` for the whole Revit session, so a Reload keeps
  running the old copy — and a tool importing a new helper from a stale cached module
  fails with `ImportError`. When in doubt, restart.
- **Push to the office server** (maintainer only): `sync-to-server.bat`.

## Testing a branch before it reaches `main`

`install-extension.bat` installs via `pyrevit extend`, which git-clones this repo
into pyRevit's Extensions folder — so that copy is a normal git checkout and can
simply change branch. `main` is never touched, and one command puts it back.

```bat
test-branch.bat claude/my-fix-branch   :: switch to a branch and test it
test-branch.bat main                   :: go back to normal
```

Then **pyRevit → Reload** (or a full Revit restart if anything under `lib/`
changed). Or do it by hand:

```bat
git -C "%APPDATA%\pyRevit\Extensions\Bainona-EG.extension" fetch origin
git -C "%APPDATA%\pyRevit\Extensions\Bainona-EG.extension" checkout <branch>
```

If you installed with `install-extension-local.bat`, Revit is loading the copy on
the office server instead — **do not** switch that to a test branch, everyone reads
it. Run `install-extension.bat` to point Revit at your own clone, test, then
`install-extension-local.bat` to go back.

## Contributing

Work arrives through pull requests only: every PR must pass the automatic `checks`, gets an AI
review from CodeRabbit, and is approved by the maintainer before it merges. The full routine
(setup, branch naming, code rules, Revit testing) is in [`CONTRIBUTING.md`](CONTRIBUTING.md).
Security problems: [`SECURITY.md`](SECURITY.md).

## Development

- Project guide & conventions: [`CLAUDE.md`](CLAUDE.md)
- Repository-health policy and manual Revit smoke-test evidence: [`docs/repository-health.md`](docs/repository-health.md)
- Delivery status, priority, and release-acceptance limits: [`docs/delivery-backlog.md`](docs/delivery-backlog.md)
- Complete automated gate (validator + Ramp Builder and link-coords offline tests; also run by CI): `python dev-scripts/run_checks.py` ([runner](dev-scripts/run_checks.py)). Requires CPython 3; invoke the same command with an absolute CPython executable when `python` is not on `PATH`.
- Version: see [`Bainona-EG.extension/VERSION.md`](Bainona-EG.extension/VERSION.md) · changelog: [`Bainona-EG.extension/CHANGELOG.md`](Bainona-EG.extension/CHANGELOG.md)

## License

See [`LICENSE`](LICENSE).
