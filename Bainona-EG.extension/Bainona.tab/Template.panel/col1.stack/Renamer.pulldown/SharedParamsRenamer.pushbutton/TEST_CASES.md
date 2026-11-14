# TEST_CASES — Shared Parameters Renamer

## Approved audit fixes (pending test, 14.11.2026)

- [ ] SP-1 (Encoding handling):
  - Setup: Prepare a shared parameter text file exported from Revit (UTF-16 LE with BOM) and another saved in UTF-8.
  - Steps: Run Shared Parameters Renamer, select the UTF-16 LE file, and apply a rename.
  - Verify: Rename executes without an IronPython `open()` encoding crash; verify with a hex editor that the output file retains its UTF-16 LE BOM (`FF FE`) and can be reloaded in Revit. Repeat with UTF-8 file and verify UTF-8 encoding is preserved.
  - Reproduction of old bug: In IronPython 2.7, `open(..., encoding='utf-8')` threw `TypeError: 'encoding' is an invalid keyword argument for this function`.

- [ ] SP-2 (Exact GUID matching):
  - Setup: In the SP file, create two definitions: `OA_A` (GUID `11111111-1111-1111-1111-111111111111`) and `OA_AX` (GUID `22222222-2222-2222-2222-222222222222`).
  - Steps: In the tool dialog, select only `OA_A` to rename to `OA_B`. Leave `OA_AX` unselected.
  - Verify: After running, check the SP text file. `OA_A` is renamed to `OA_B`, and `OA_AX` remains untouched as `OA_AX`.
  - Reproduction of old bug: Old name-based regex replaced `OA_A` inside `OA_AX`, turning `OA_AX` into `OA_BX`.

- [ ] SP-3 (Reconstruction metadata preservation):
  - Setup: Create shared parameters with various datatypes (Length, Area, Integer, Yes/No, FamilyType), custom group, visibility set, and tooltips/descriptions.
  - Steps: Run the tool in Reconstruction mode.
  - Verify: Reconstructed `.txt` file preserves the exact datatype, group, visibility, description, and user-modifiable flags. If any parameter has corrupted/unreadable metadata, the definition is refused as an error row rather than defaulting to `TEXT`.
  - Reproduction of old bug: Old reconstruction fell back to `TEXT`, wiped descriptions, and hardcoded visibility/modifiability.

- [ ] SP-4 (Safe backup and rollback restoration):
  - Setup: Select an existing shared parameter `.txt` file for rename.
  - Steps: Run the rename where the Revit transaction fails (or simulate a commit failure/cancel).
  - Verify: A timestamped backup `.txt.<timestamp>.bak` is created prior to file modification; existing `.bak` files are never overwritten blindly. When the model step rolls back, the original `.txt` file is restored from the timestamped backup and reported in the log.
  - Reproduction of old bug: Old implementation blindly overwrote `.txt.bak` and left the modified file in place upon model rollback without restoring.
