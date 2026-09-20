# Bainona-EG Extension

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

- **Pull the latest code:** `git pull` in this repo.
- **Reload in Revit:** pyRevit tab → **Reload** (no Revit restart needed for `.py`/`.xaml` changes).
- **Push to the office server** (maintainer only): `sync-to-server.bat`.

## Development

- Project guide & conventions: [`CLAUDE.md`](CLAUDE.md)
- Repository-health policy and manual Revit smoke-test evidence: [`docs/repository-health.md`](docs/repository-health.md)
- Delivery status, priority, and release-acceptance limits: [`docs/delivery-backlog.md`](docs/delivery-backlog.md)
- Complete automated gate (validator + Ramp Builder offline tests): `python dev-scripts/run_checks.py` ([runner](dev-scripts/run_checks.py)). Requires CPython 3; invoke the same command with an absolute CPython executable when `python` is not on `PATH`.
- Version: see [`Bainona-EG.extension/VERSION.md`](Bainona-EG.extension/VERSION.md) · changelog: [`Bainona-EG.extension/CHANGELOG.md`](Bainona-EG.extension/CHANGELOG.md)

## License

See [`LICENSE`](LICENSE).
