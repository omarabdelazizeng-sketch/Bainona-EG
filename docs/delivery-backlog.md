# Delivery Backlog

This committed document is the human-readable source of truth for delivery
status and priority. `docs/plugin-ideas.html` remains a useful idea board, but
browser-local state is not a delivery record.

## Delivery policy

Unattended implementation means an agent may prepare the scoped change and
offline evidence. Unattended release acceptance means it may be declared ready
without a human reviewing the required Revit evidence. The latter is not
allowed for model-writing behavior; the automated health gate is necessary but
does not run Revit.

| Priority / status | Work item | Value | Risk | Dependency | Concrete acceptance criteria | Unattended implementation | Unattended release acceptance |
|---|---|---|---|---|---|---|---|
| Completed — maintain | Repository health workflow | Gives a repeatable baseline for syntax, repository conventions, and the two pure Ramp Builder suites; makes the limit of offline assurance explicit. | Medium if treated as proof of Revit behavior. | CPython 3 and `dev-scripts/run_checks.py`; write tools also need manual Revit evidence. | The full health command passes, `git diff --check` passes, and a write-tool handoff includes the required manual Revit evidence. | N/A — workflow is complete; routine maintenance is allowed. | No — the health gate alone cannot accept a Revit-writing release. |
| Release blocker | Panel Load Bridge manual evidence pack | Validates that linked DP loads become host stand-ins and native board-schedule load without silently corrupting a federated electrical model. | High: copy/circuit/parameter/workset operations write model elements, and electrical-family behavior varies by Revit version and family. | Disposable linked electrical scratch model; the matrix in `Bainona-EG.extension/Bainona.tab/Electrical.panel/col1.stack/Panel Load Bridge.pushbutton/TEST_CASES.md`; a Revit 2024.0/2024.1 fixture for the version-specific guard where that version is claimed. | Execute and attach PLB-01 through PLB-08, PLB-10, and PLB-12; execute PLB-09 and PLB-11 when their required version/model fixtures are in scope. Resolve or explicitly accept every failure, warning, and fixture limitation. | Yes — documentation, fixture preparation, and code/test preparation only. | No — human Revit evidence review is mandatory. |
| Next safe feature | Pre-Issue Drawing Validator | Supplies a low-risk, read-only pre-issue report for sheets, views, title blocks, revisions, and other stated rules. | Low-to-medium: false positives or unclear rule definitions can erode trust, though the feature must not write the model. | A written rule catalogue, pure rule tests, and a representative Revit smoke model. | No Revit writes in normal operation; each rule has deterministic pure tests; the report identifies the checked element/view/sheet and condition; manual smoke evidence confirms results against the fixture. | Yes — once the rule catalogue is approved. | No — human review of the first fixture smoke evidence is required. |
| Gated | Batch Parameter Editor | High-volume correction of project/family parameter values, with meaningful time savings for coordinated edits. | High: bulk parameter writes can affect many elements and must prove cancel and rollback behavior. | A dedicated scratch model plus a rollback/cancel suite defined before implementation begins. | Do not begin production implementation until the scratch model and suite exist. The suite proves preview/selection boundaries, invalid input handling, Cancel with no writes, rollback on a write failure, Undo, and Save/Sync evidence. | No — blocked until its scratch model and rollback/cancel suite are approved. | No — manual model evidence required after the gate is cleared. |
| Later candidate | Room/Space Data Manager | Can improve coordination of architectural rooms and MEP spaces, their data completeness, and handoff consistency. | Medium-to-high: room/space ownership, phases, links, and parameter writes can make scope ambiguous. | A prioritized use case, data ownership rules, and a scratch model spanning relevant phases/links. | A scoped design names the authoritative elements and parameters, declares read/write behavior, and has representative fixture evidence before implementation is scheduled. | No — not yet scoped or prioritized for autonomous build. | No. |
| Later candidate | View Filter Manager | Can centralize filter visibility, overrides, and template consistency beyond the existing filter-renaming capability. | Medium-to-high: a broad change can alter many views/templates and obscure intentional exceptions. | A precise operation scope, exception policy, and fixture views/templates. | The design separates discovery/reporting from writes, preserves documented exceptions, and demonstrates cancel/rollback/Undo for any write path before scheduling implementation. | No — not yet scoped or prioritized for autonomous build. | No. |

## Priority order

1. Keep the completed health workflow green and use it as a precondition, not
   as a substitute for Revit acceptance.
2. Close the Panel Load Bridge manual evidence pack; it is the release-
   acceptance blocker.
3. Scope and implement the read-only Pre-Issue Drawing Validator.
4. Only then unblock Batch Parameter Editor by creating and approving its
   scratch model and rollback/cancel suite.
5. Reassess Room/Space Data Manager and View Filter Manager against actual
   delivery demand and their fixture readiness.
