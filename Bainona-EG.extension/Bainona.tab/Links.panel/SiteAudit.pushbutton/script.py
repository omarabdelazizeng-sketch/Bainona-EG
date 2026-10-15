# -*- coding: utf-8 -*-
# Shared Coordinate Site Audit
# Author: Omar Abdelaziz

__title__  = 'Site Audit'
__author__ = 'Omar Abdelaziz'
__doc__ = """Version = 1.0.0.0
Date    = 14.10.2026

_____________________________________________________________________
Description:

Lists every shared coordinate site (ProjectLocation) in this model and
in any loaded Revit link, with its exact position and angle.

Read-only. Nothing is modified.

_____________________________________________________________________
How-To:

1. Click the button.
2. Tick this model and/or the links you want to audit.
3. Read the table in the output panel, and optionally save it as CSV.

_____________________________________________________________________
Why this exists:

Shared sites live INSIDE the file they belong to, so a tool that writes
them corrupts that file for every project linking it -- and Revit's undo
stack does not cover another document. When that has happened, the only
way to see what changed is to compare the sites before and after.

Workflow:
  1. Open a restored backup of the file. Run this tool. Save CSV.
  2. Open the current file. Run this tool. Save CSV.
  3. Diff the two CSVs -- each changed row is a site that moved.

_____________________________________________________________________
Last Updates:
Versions are x.c.v.b -- x main (very major redesigns only), c a new feature
tested and working in Revit, v a fix confirmed working, b a failed attempt.
Only a Revit-confirmed outcome moves the number. Failed attempts are counted
until the next confirmed version resets them.
On 14.10.2026 the whole history below was REPLAYED under that rule, replacing
the old two-part numbers. "(was vN.N)" is the old label, which the commits,
PRs, CHANGELOG and TEST_CASES.md still use for that release.

- [11.09.2026] 1.0.0.0 -- Initial release (was v1.0). Read-only report of every ProjectLocation in
                          the active document and loaded links, to the output panel plus CSV export.

_____________________________________________________________________
"""


# =============================================================================
# STEP 1 -- IMPORTS
# =============================================================================

import codecs
import traceback

from Autodesk.Revit.DB import (
    Element,
    FilteredElementCollector,
    LinkedFileStatus,
    RevitLinkType,
)
from pyrevit import forms
from pyrevit import script as pyscript
from bainona.links import link_doc_for_type, project_location_transform, transform_angle_degrees

output = pyscript.get_output()

uidoc = __revit__.ActiveUIDocument  # noqa: F821
doc   = uidoc.Document

COLUMNS = [
    'Document',
    'Site Name',
    'East/West (ft)',
    'North/South (ft)',
    'Elevation (ft)',
    'Angle (deg)',
    'Status',
]


# =============================================================================
# STEP 2 -- TARGET SELECTION
# =============================================================================

class _AuditTarget(object):
    """One auditable document. `name` is what pyRevit shows in the picker."""

    def __init__(self, name, source_doc=None, link_type_id=None):
        self.name          = name
        self._source_doc   = source_doc
        self._link_type_id = link_type_id

    def resolve(self):
        """The Document to audit, or None when it cannot be reached."""
        if self._source_doc is not None:
            return self._source_doc
        return link_doc_for_type(doc, self._link_type_id)


def collect_targets():
    """This model first, then every loaded non-nested link."""
    targets = [_AuditTarget('This model  --  {0}'.format(doc.Title), source_doc=doc)]

    link_types = FilteredElementCollector(doc).OfClass(RevitLinkType).ToElements()
    loaded = [
        lt for lt in link_types
        if not lt.IsNestedLink and lt.GetLinkedFileStatus() == LinkedFileStatus.Loaded
    ]
    loaded.sort(key=lambda x: Element.Name.GetValue(x) or '')

    for lt in loaded:
        targets.append(_AuditTarget(
            'Link  --  {0}'.format(Element.Name.GetValue(lt) or '(unnamed)'),
            link_type_id=lt.Id,
        ))
    return targets


# =============================================================================
# STEP 3 -- AUDIT
# =============================================================================

def audit_document(label, target_doc):
    """
    One row per ProjectLocation. Pure reads -- GetProjectPosition only.

    Positions come from project_location_transform, which derives the basis by
    probing four points rather than trusting ProjectPosition.Angle, so the
    numbers here are the same ones the placement tools act on.
    """
    rows = []
    try:
        locations = list(target_doc.ProjectLocations)
    except Exception as ex:
        return [[label, '(could not read sites)', '', '', '', '', str(ex)]]

    for loc in locations:
        try:
            name = loc.Name or '(unnamed)'
        except Exception:
            name = '(unnamed)'
        try:
            t = project_location_transform(loc)
        except Exception as ex:
            rows.append([label, name, '', '', '', '', str(ex)])
            continue
        rows.append([
            label,
            name,
            '{0:.6f}'.format(t.Origin.X),
            '{0:.6f}'.format(t.Origin.Y),
            '{0:.6f}'.format(t.Origin.Z),
            '{0:.6f}'.format(transform_angle_degrees(t)),
            'OK',
        ])
    return rows


# =============================================================================
# STEP 4 -- CSV
# =============================================================================

def _csv_field(value):
    """Quote a CSV field, doubling any embedded quotes."""
    text = u'' if value is None else unicode(value)  # noqa: F821
    if any(ch in text for ch in u',"\n\r'):
        return u'"' + text.replace(u'"', u'""') + u'"'
    return text


def save_csv(rows):
    """Offers a CSV save. Returns the path written, or None."""
    path = forms.save_file(file_ext='csv', default_name='shared_sites')
    if not path:
        return None
    handle = codecs.open(path, 'w', 'utf-8')
    try:
        handle.write(u','.join(_csv_field(c) for c in COLUMNS) + u'\n')
        for row in rows:
            handle.write(u','.join(_csv_field(v) for v in row) + u'\n')
    finally:
        handle.close()
    return path


# =============================================================================
# STEP 5 -- MAIN
# =============================================================================

def main():
    output.print_md('## Shared Coordinate Site Audit')
    output.print_md('_Read-only. Nothing in any document is modified._')

    targets = collect_targets()
    picked = forms.SelectFromList.show(
        targets,
        title='Site Audit -- pick what to audit',
        multiselect=True,
        button_name='Audit',
    )
    if not picked:
        output.print_md('**[SKIP] User cancelled.**')
        return

    rows = []
    for target in picked:
        target_doc = target.resolve()
        if target_doc is None:
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[WARN] Could not reach the document for "{0}". '
                'Reload it via Manage → Manage Links.'.format(target.name)
            )
            rows.append([target.name, '(document unavailable)', '', '', '', '', 'Unreachable'])
            continue
        rows.extend(audit_document(target.name, target_doc))

    if not rows:
        output.print_md('**No shared coordinate sites found.**')
        return

    output.print_table(table_data=rows, columns=COLUMNS)

    failures = [r for r in rows if r[-1] != 'OK']
    output.print_md('---')
    output.print_md('**{0} site row(s), {1} unreadable.**'.format(len(rows), len(failures)))

    if forms.alert('Save this table as CSV?', yes=True, no=True):
        try:
            path = save_csv(rows)
            if path:
                output.print_md('**Saved:** `{0}`'.format(path))
        except Exception:
            output.print_md('**[ERROR] CSV export failed:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))


if __name__ == '__main__':
    from bainona.errors import run_tool
    run_tool(main, __title__)
