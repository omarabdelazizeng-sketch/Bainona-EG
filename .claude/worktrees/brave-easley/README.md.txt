# Bainona-EG — PyRevit Extension

A PyRevit extension for Revit users that automates repetitive coordination and family management workflows.

---

## 🛠️ Tools

### 1. Sync Link Coords

**The problem it solves:**
Normally, syncing coordinates between a host model and its linked files means opening each linked file individually, navigating to *Manage → Coordinates → Acquire/Publish*, repeating for every file, then manually placing copies of each link with the correct acquired coordinates in the federated model. On projects with many linked files, this is slow, error-prone, and easy to forget a file.

**What this tool does:**
Automatically publishes shared coordinates from the host model to all linked files in one operation — no need to open each file manually or repeat the process file by file.

---

### 2. Family Reloader

**The problem it solves:**
Reloading updated families into multiple Revit files is a manual, repetitive process — open a file, load the family, confirm overwrite, repeat for every file.

**What this tool does:**
Select one or more loadable families and reload them into one or more RVT files in a single operation.

---

## ⚙️ Requirements

- [PyRevit](https://github.com/pyrevitlabs/pyRevit) installed
- Tested on **Revit 2024** — other versions may work but are untested

---

## 📦 Installation

### Option A — Manual
1. Download or clone this repository
2. Copy the `Bainona-EG.extension` folder into your PyRevit extensions directory
   - Default path: `%AppData%\pyRevit\Extensions\`
   - Or your custom extensions path if you configured one in PyRevit settings
3. Restart Revit — the **Bainona-EG** tab will appear in the ribbon

### Option B — Clone + Symlink (recommended for developers)
```bash
git clone https://github.com/YOUR_USERNAME/Bainona-EG.git C:\Users\YourName\Dev\Bainona-EG
```
Then create a symlink pointing to your extensions folder:
```cmd
mklink /D "C:\Path\To\Extensions\Bainona-EG.extension" "C:\Users\YourName\Dev\Bainona-EG\Bainona-EG.extension"
```

---

## 🚀 Usage

### Sync Link Coords
1. Open your **host model** in Revit
2. Make sure all linked files are loaded
3. Navigate to **Bainona-EG tab → Sync Link Coords**
4. Run the tool — coordinates will be published to all linked files automatically

### Family Reloader
1. Navigate to **Bainona-EG tab → Family Reloader**
2. Select the family file(s) you want to reload
3. Select the target RVT file(s)
4. Confirm — families will be reloaded into all selected files

---

## 🤝 Contributing

Contributions, bug reports, and feature requests are welcome.

1. Fork the repository
2. Create a new branch: `git checkout -b feature/your-feature-name`
3. Commit your changes and open a Pull Request

Please open an **Issue** before starting work on large changes so we can discuss the approach first.

---

## 📄 License

This project is licensed under the [MIT License](LICENSE).

---

## 👤 Author

**Omar** — [@omarabdelazizeng-sketch](https://github.com/omarabdelazizeng-sketch)

If this tool saves you time on a project, consider giving the repo a ⭐ — it helps others find it.