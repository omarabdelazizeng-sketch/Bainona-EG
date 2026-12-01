# -*- coding: utf-8 -*-
# lm_audit.py -- Site Audit, reached from Link Manager's toolbar.
#
# READ-ONLY. Lists the shared sites (ProjectLocations) of this model and its
# loaded links, or compares them with a table saved earlier. Nothing here
# writes to any Revit document; the only thing it can write is a CSV file the
# user chooses. run_site_audit is called from script.py AFTER the Link Manager
# window has closed, like every other action, so it never runs inside a WPF
# ShowDialog() handler.

import traceback

from pyrevit import forms

from bainona import site_snapshots

MODE_AUDIT   = 'Audit sites'
MODE_COMPARE = 'Compare with a saved table'


def _read_rows(output, targets, keep_unreachable):
    """
    Site rows for every reachable target. An unreachable one is reported and,
    when keep_unreachable is True, gets a placeholder row so it shows up in a
    table. Compare mode passes False: a placeholder would read as a site that
    appeared, when the truth is the document was simply not read.
    """
    rows = []
    for target in targets:
        target_doc = target.resolve()
        if target_doc is None:
            output.print_md(
                '&nbsp;&nbsp;&nbsp;[WARN] Could not reach the document for "{0}". '
                'Reload it with Link Manager first.'.format(target.name)
            )
            if keep_unreachable:
                rows.append([target.name, '(document unavailable)', '', '', '', '',
                             'Unreachable'])
            continue
        rows.extend(site_snapshots.read_site_rows(target.name, target_doc))
    return rows


def _audit(doc, output, targets):
    picked = forms.SelectFromList.show(
        targets,
        title='Site Audit -- pick what to audit',
        multiselect=True,
        button_name='Audit',
    )
    if not picked:
        output.print_md('**[SKIP] User cancelled.**')
        return

    rows = _read_rows(output, picked, keep_unreachable=True)
    if not rows:
        output.print_md('**No shared coordinate sites found.**')
        return

    output.print_table(table_data=rows, columns=site_snapshots.COLUMNS)

    failures = [r for r in rows if r[-1] != site_snapshots.STATUS_OK]
    output.print_md('---')
    output.print_md('**{0} site row(s), {1} unreadable.**'.format(len(rows), len(failures)))

    if forms.alert('Save this table as CSV?', yes=True, no=True):
        try:
            path = forms.save_file(file_ext='csv', default_name='shared_sites')
            if path:
                site_snapshots.write_csv(path, rows)
                output.print_md('**Saved:** `{0}`'.format(path))
        except Exception:
            output.print_md('**[ERROR] CSV export failed:**')
            output.print_md('```\n{0}\n```'.format(traceback.format_exc()))


def _compare(doc, output, targets):
    try:
        start_dir = site_snapshots.snapshot_dir()
    except Exception:
        start_dir = ''

    path = forms.pick_file(file_ext='csv', init_dir=start_dir)
    if not path:
        output.print_md('**[SKIP] User cancelled.**')
        return

    try:
        old_rows = site_snapshots.read_csv(path)
    except ValueError as ex:
        output.print_md('**[ERROR] That file cannot be compared:** {0}'.format(ex))
        forms.alert(str(ex), title='Site Audit -- Compare')
        return
    except Exception:
        output.print_md('**[ERROR] Could not read that file:**')
        output.print_md('```\n{0}\n```'.format(traceback.format_exc()))
        return

    if not old_rows:
        output.print_md('**[SKIP] That table has no site rows.**')
        return

    # The table names its documents; compare against the open ones of the
    # same name. No second picker -- what was saved decides what is read.
    saved_labels = []
    for row in old_rows:
        if row[0] not in saved_labels:
            saved_labels.append(row[0])

    by_name = dict((t.name, t) for t in targets)
    matched = [by_name[label] for label in saved_labels if label in by_name]
    if not matched:
        output.print_md(
            '**[STOP] None of the documents in that table are open or loaded here.**'
        )
        output.print_md('The table covers:')
        for label in saved_labels:
            output.print_md('- {0}'.format(label))
        output.print_md('This session offers:')
        for target in targets:
            output.print_md('- {0}'.format(target.name))
        forms.alert(
            'None of the documents in that table match this model or its '
            'loaded links. See the output panel for both lists.',
            title='Site Audit -- Compare')
        return

    output.print_md('**Comparing `{0}` with the current state...**'.format(path))
    current_rows = _read_rows(output, matched, keep_unreachable=False)
    if not current_rows:
        output.print_md('**[STOP] None of the matching documents could be read.**')
        return

    diff = site_snapshots.diff_rows(old_rows, current_rows)
    site_snapshots.print_diff(output, diff, path, 'the models as they are now')


def run_site_audit(doc, output):
    output.print_md('## Shared Coordinate Site Audit')
    output.print_md('_Read-only. Nothing in any document is modified._')

    mode = forms.CommandSwitchWindow.show(
        [MODE_AUDIT, MODE_COMPARE],
        message='Site Audit -- what do you want to do?',
    )
    if not mode:
        output.print_md('**[SKIP] User cancelled.**')
        return

    targets = site_snapshots.collect_targets(doc)
    if mode == MODE_COMPARE:
        _compare(doc, output, targets)
    else:
        _audit(doc, output, targets)
