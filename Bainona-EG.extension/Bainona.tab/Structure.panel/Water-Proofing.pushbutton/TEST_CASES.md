# TEST_CASES — Water-Proofing

Tool version under test: 1.0.0.0 (pending test)

This tool has no window, so there is no theme section.

## Happy path

1. Open the test model that holds slab F33 and run Water-Proofing with nothing selected.
   Expected: every foundation slab is processed. The report shows F33 with an Area of about 39.845 m² in the Waterproofing column.
2. Check the F33 row in the report.
   Expected: Check value = Area + Perimeter × Thickness. The row is not flagged, because it is within 5% of the check value.
3. Open F33's properties and read the "Water-Proofing" instance parameter.
   Expected: the value is about 39.845 m².

## First run creates the parameter

4. In a model that has no "Water-Proofing" project parameter, run the tool.
   Expected: the parameter is created as shared, Area, Instance, on Structural Foundations, under the Structural group, and it varies by group instance. The user's own shared parameter file setting is restored afterwards.
5. Check Manage > Project Parameters.
   Expected: exactly one "Water-Proofing" entry for the foundation slabs.

## Re-run writes nothing

6. Run the tool a second time on the same unchanged model.
   Expected: no values change. The transaction "Update Water-Proofing" is not written, and the report shows no changes.

## Pre-selection

7. Select two foundation slabs and run the tool.
   Expected: only those two slabs are processed. Other slabs keep their values.

## Skips

8. Use a workshared model where another user owns one slab (or its workset).
   Expected: that slab is skipped with "Owned by <name>". Other slabs are still processed.
9. Put a foundation slab inside a group whose parameter cannot vary, then run the tool.
   Expected: the slab is listed as skipped with the reason. Its value is not written.
10. Check the footing family instances (FamilyInstance footings) after a run.
    Expected: they are never touched. Their "Water-Proofing" value is unchanged.
11. Link a model that has a foundation slab, then run the tool in the host model.
    Expected: the linked slab is ignored.

## Empty and failure paths

12. Run the tool on a model that has no foundation slabs.
    Expected: the report says no slabs were found. Nothing is written.
13. In a model whose "Water-Proofing" parameter is incompatible (for example, a Text parameter), run the tool.
    Expected: the run stops with a message. Nothing is written.
