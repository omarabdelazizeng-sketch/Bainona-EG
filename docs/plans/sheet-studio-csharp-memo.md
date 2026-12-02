<!-- Antigravity read-only memo, 2026-11-15. C# numbers are estimates; IronPython numbers measured in Revit 2025 on the office test model. -->
# Decision Memo: Python (pyRevit) vs. C# for Sheet Studio

**To:** Omar Abdelaziz, Lead Architect / BIM Lead  
**From:** Senior Revit API Engineering  
**Subject:** Performance & Architecture Evaluation: IronPython 2.7 vs. C# for Sheet Studio  
**Date:** November 15, 2026  

---

### 1. Where Time Actually Goes (Revit Engine vs. Our Code)

When a tool feels slow, it is almost always one of two things: **Revit doing heavy engine work** or **our code handling data and UI**. 

Here is how Sheet Studio divides that time on a typical 46-sheet project:

| Operation Type | Typical Duration | Who Owns the Time? | Will C# Speed It Up? |
| :--- | :--- | :--- | :--- |
| **PDF / DWG / IFC Export** | **4.1s median per sheet** *(up to 89s on heavy A0 covers)* | **Revit C++ graphics engine** (vectorizing geometry, rasterizing views, writing files). | **No (0% change).** Revit executes its internal C++ export code regardless of which language triggered it. |
| **Collecting Sheets & Parameters** | **750 – 1,000 ms** (IronPython snapshot) | Crossing the boundary between Python and Revit's .NET API to inspect parameters. | **Yes (~5x–8x faster, down to ~100–150 ms).** Saves under 1 second upfront. |
| **Applying Parameter Changes** | **500 – 1,500 ms** (batch of 100+ edits) | **Revit transaction commit** (dependency checks, element regeneration, undo stack). | **Barely (~10–15% faster).** Setting values in memory is faster, but Revit's database commit takes 90% of this time. |
| **WPF Window Construction** | **~1,000 ms** | Parsing XAML layouts on the fly at runtime. | **Yes (~3x–4x faster, down to ~250 ms)** because C# pre-compiles XAML into binary at build time. |
| **Grid Search & Filtering** | **20 – 50 ms** | In-memory string filtering across rows. | **Yes (down to 2–5 ms),** but human reaction time cannot perceive a 30 ms difference. |
| **Excel Read / Write (.xlsx)** | **300 – 800 ms** | Packaging and compressing XML files (`ZipArchive`). | **Yes (~3x faster, down to ~100–200 ms).** |

**The Bottom Line on Speed:**  
If a 46-sheet export takes **3.5 minutes**, C# will still take **3.5 minutes**. C# makes window opening and data fetching feel snappy (saving ~1.5 seconds at window launch), but it cannot accelerate Revit’s export or model regeneration by even a single millisecond.

---

### 2. Differences That Matter More Than Raw Speed

Beyond raw execution time, language choice fundamentally dictates how tools are built, deployed, and maintained:

* **Revit API Threading Limits:** The Revit API is strictly single-threaded. Neither Python nor C# can export sheets in parallel or modify documents on background threads. Live progress bars and responsive cancellation require a modeless window and an `ExternalEvent` loop in both languages.
* **Deployment & The .NET Runtime Split:** 
  * *pyRevit:* One script runs across Revit 2022 through 2026+. Deployment is a simple git pull or folder sync.
  * *C# Add-in:* Autodesk switched core engines. Revit 2022–2024 runs on **.NET Framework 4.8**, while Revit 2025+ runs on **.NET 8**. A C# add-in requires maintaining multi-targeted builds, separate `.addin` manifests, per-year DLLs, and an enterprise Windows installer (MSI).
* **Development Iteration (Reload vs. Restart):** With pyRevit, UI and logic tweaks take effect after clicking "Reload" or reopening the window. In C#, Revit permanently locks loaded DLLs in memory; every code change requires closing Revit, recompiling, and relaunching (a 30–60 second penalty per tweak).
* **Runtime Quirks vs. Compile-time Safety:** IronPython 2.7 has edge-case traps (e.g., `float(None)` throwing a .NET `NullReferenceException`/`SystemError` rather than a standard Python `TypeError`, or assembly shifts for `ListSortDirection`). C# catches these at compile time with strong typing and superior Visual Studio debugging.
* **AI Tooling & The Existing Fleet:** Bainona already has ~40 production tools in IronPython. Keeping a consistent language stack enables Codex and Claude to cross-reference shared libraries, review pull requests, and maintain tools without dual-stack maintenance overhead.

---

### 3. Strategic Options

| Option | Description | Pros | Cons | Effort / Risk |
| :--- | :--- | :--- | :--- | :--- |
| **A: Stay IronPython** *(Optimise Hot Paths)* | Keep Sheet Studio inside pyRevit. Use batch collectors, detached snapshots, and clean background-safe progress. | Zero deployment overhead; instant edits; seamless fit with existing 40 tools; zero installer maintenance. | ~1s window launch pause; IronPython 2.7 quirks require defensive code. | **Effort: S**<br>**Risk: Low** |
| **B: Hybrid Architecture** | Keep pyRevit ribbon buttons and UI, but offload heavy math/Excel routines to a compiled C# helper DLL (`clr.AddReference`). | Speeds up standalone heavy processing without altering ribbon or deployment infrastructure. | Must compile and package dual-runtime DLLs (.NET 4.8 vs .NET 8); two languages to maintain. | **Effort: M**<br>**Risk: Medium** |
| **C: C# for Sheet Studio Only** | Build Sheet Studio as an independent, compiled `.addin` with its own installer. | Instantaneous UI load (<200 ms); robust async background workers; strict compile-time checking. | Dual deployment (pyRevit extension + C# installer); multi-year Revit compilation; development cycle slows down. | **Effort: L**<br>**Risk: Med–High** |
| **D: Full C# Migration** | Rewrite all 40+ Bainona tools into a unified native C# plugin. | High performance across all tools; modern C#; eliminates IronPython 2.7 tech debt. | Months of development freeze; high regression risk on proven tools; heavy DevOps and installer overhead. | **Effort: XL**<br>**Risk: Very High** |

---

### 4. Recommendation & Next Steps

#### Recommendation: Choose Option A (Stay IronPython) for Sheet Studio v1

**Why:** Over 95% of the total user waiting time in Sheet Studio is spent waiting on Revit's internal export engine. Spending weeks rebuilding the tool in C# and dealing with the .NET 4.8 / .NET 8 split will not make exports any faster. The 1-second delay in loading the window is easily managed with good UX (lightweight opening dialogs and clear progress indicators).

#### Objective Measurements Before Reconsidering:
Before committing any time to C#, record these specific benchmarks on realistic production models (50-sheet and 200-sheet test projects):

1. **Snapshot Collection Time:** Target **< 1,500 ms** for 200 sheets (measures [sheet_data.py](file:///D:/Dev/repos/Bainona-EG/.claude/worktrees/sheet-creation-plugin-redesign-2f0505/Bainona-EG.extension/lib/bainona/sheet_data.py#L164-L177)).
2. **Window First-Render Time:** Target **< 1,200 ms** from button click to interactive UI.
3. **Excel File Generation:** Target **< 1,500 ms** to write an issue register.
4. **Revit Engine Ratio:** Verify that Revit's `doc.Export()` accounts for **> 90%** of total batch time.

**Decision Gate:** Only consider **Option B** (or C) if in-memory data processing exceeds **3 to 4 seconds** and cannot be optimized using Python-side batching.
