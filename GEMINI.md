# Gemini Project Context: OA-tools

## 🛠 Project Rules & Style Guide
# Important: Follow all coding standards, imports, and UI patterns defined in CLAUDE.md.
@CLAUDE.md

## 📁 Key Reference Files
# Pointing Gemini to your specific extension structure and shared libraries.
- Extension Root: `@Bainona-EG.extension/`
- Shared Logic: `@lib/oa_utils.py`
- UI Styles: `@lib/OAStyles.xaml`

## 🌐 External Documentation Links
# Gemini can use these as "Grounding" sources.
- Revit API Docs: https://www.revitapidocs.com/
- pyRevit Documentation: https://www.notion.so/pyRevit-bd621235940049e0a6d5940866504a7a
- IronPython 2.7 Reference: https://ironpython.net/documentation/

## 💡 Custom Instructions
- **Strict Logic:** Always use the "numbered STEP sections" pattern defined in CLAUDE.md.
- **No Hallucinations:** In `/plan` mode, if a Revit API method is not in your training data, check the Revit API Docs link above before suggesting code.
- **Environment:** Remember this is IronPython 2.7 inside Revit; avoid f-strings or CPython-only libraries.