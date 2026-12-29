# -*- coding: utf-8 -*-
"""Sheet Studio export runner: pure run loop, staging, manifest, and Revit adapter.

Two layers:
1. Pure run loop (offline-testable, no Revit imports at module top):
   - run_export(...)
   - longest_companion_path(...)
   - ExportFatalError
2. RevitExportAdapter (imports Autodesk.Revit.DB lazily inside methods):
   - export(job, staging_dir)
   - expected_companions(job)
   - list_dwg_setups(doc)
"""
import copy
import datetime
import os
import hashlib
import shutil
import re
import stat
import sys
import time
import uuid

from bainona.export_model import (
    ExportJob,
    OutputFileRecord,
    create_manifest,
    save_manifest,
    compute_manifest_states,
    STATE_PLANNED,
    STATE_EXPORTED,
    STATE_FAILED,
    STATE_SKIPPED,
)
from bainona.path_planner import (
    plan_export_files,
    format_extension,
    POLICY_OVERWRITE,
    POLICY_SKIP,
    POLICY_SUFFIX,
    VALID_POLICIES,
)

try:
    text_type = unicode
    string_types = (basestring,)
    integer_types = (int, long)
except NameError:
    text_type = str
    string_types = (str,)
    integer_types = (int,)


def _text(val):
    return u'' if val is None else text_type(val)


def _iso_now():
    """Return ISO 8601 UTC timestamp compatible with Python 2.7 and 3.12+."""
    try:
        from datetime import timezone
        return datetime.datetime.now(timezone.utc).isoformat()
    except (ImportError, AttributeError):
        return datetime.datetime.utcnow().isoformat()


def _safe_move(src, dst):
    """Move src to dst, restoring an existing deliverable if the move fails."""
    dst = os.path.abspath(dst)
    dst_dir = os.path.dirname(dst)
    if not os.path.exists(dst_dir):
        os.makedirs(dst_dir)
    backup = None
    if os.path.exists(dst):
        backup = dst + '.bak-' + uuid.uuid4().hex
        os.rename(dst, backup)
    try:
        shutil.move(src, dst)
    except Exception:
        if backup is not None:
            # A cross-volume copy may have left an incomplete destination.
            if os.path.exists(dst):
                os.remove(dst)
            os.rename(backup, dst)
        raise
    if backup is not None:
        try:
            os.remove(backup)
        except EnvironmentError:
            # The new file is in place; a viewer still holds the old copy.
            return backup
    return None


def _publish(src, dst):
    """Move one staged file into place. Returns (size, error, note); never raises.

    One file open in another program must cost that file only, never the batch.
    Kept out of run_export: more inline branches make IronPython miscompile it.
    """
    try:
        leftover = _safe_move(src, dst)
        note = (u"The old copy was in use and is kept as '{0}'".format(os.path.basename(leftover))
                if leftover else None)
        return os.path.getsize(dst), None, note
    except Exception as ex:
        try:
            os.remove(src)
        except Exception:
            pass  # The staging folder is removed at the end of the run anyway.
        return None, u"Could not write '{0}': the file may be open in another program ({1})".format(
            os.path.basename(dst), _text(ex)), None


def _drop_companion(path, primary_name, primary_state):
    """A companion whose own primary was not published is not published either."""
    try:
        os.remove(path)
    except Exception:
        pass  # Removed with the staging folder.
    return u"Not written: '{0}' was {1}".format(primary_name, primary_state)


def _same_file_content(first, second):
    """Size first, then streamed SHA-256; never load raster companions in memory."""
    if os.path.getsize(first) != os.path.getsize(second):
        return False
    def digest(path):
        result = hashlib.sha256()
        with open(path, 'rb') as stream:
            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break
                result.update(chunk)
        return result.digest()
    return digest(first) == digest(second)


def longest_companion_path(staging_dir, stem, labels):
    """Estimate the longest companion DWG path length in characters.

    Parameters
    ----------
    staging_dir : str
        Staging directory path.
    stem : str
        Primary file stem.
    labels : list of str
        List of view labels in format "<view-type label> - <view name>".

    Returns
    -------
    int
        Longest estimated path length in characters. Returns 0 if labels is empty.
    """
    if not labels:
        return 0
    clean_dir = _text(staging_dir).rstrip('\\/')
    max_label_len = max(len(_text(l)) for l in labels)
    return len(clean_dir) + 1 + len(_text(stem)) + 1 + max_label_len + 4


class ExportFatalError(Exception):
    """Raised when an unrecoverable condition occurs (e.g. document state / open transaction)."""
    pass


class ExportPendingError(ExportFatalError):
    """A temporary transaction is still Pending: no further Revit work may start."""
    pass


def _autocad_post_process(job, records, final_dir, should_cancel, progress):
    """Run the optional AutoCAD clean-up for one exported DWG job.

    `records` are this job's output record dicts (mutated in place: the primary
    gets 'post_process', size and a reason note). Returns the primary record, or
    None when nothing ran. A clean-up failure never fails the export.
    """
    clean_vps = bool(job.options.get('clean_viewport_frames', False))
    clean_tb = bool(job.options.get('clean_outside_titleblock', False))
    if not (clean_vps or clean_tb):
        return None
    primary = None
    companions = []
    for rec in records:
        if rec.get('is_primary') and primary is None:
            primary = rec
        elif not rec.get('is_primary'):
            companions.append(os.path.join(final_dir, rec.get('filename')))
    if primary is None:
        return None
    primary_dwg_path = os.path.join(final_dir, primary.get('filename'))
    progress(primary.get('filename'))

    operations = {
        'viewport_frames': clean_vps,
        'outside_titleblock': clean_tb,
        'title_block_rect': job.options.get('title_block_rect'),
        'expected_insunits': job.options.get('expected_insunits'),
    }
    acc_path = job.options.get('acc_path')
    if not acc_path:
        try:
            from bainona.autocad_post import find_autocad
            found = find_autocad()
            acc_path = found[0]['path'] if found else None
        except Exception:
            acc_path = None

    try:
        from bainona.autocad_post import process_group
        post_res = process_group(primary_dwg=primary_dwg_path, companions=companions,
                                 operations=operations, acc_path=acc_path,
                                 timeout_s=job.options.get('autocad_timeout_s', 120),
                                 should_cancel=should_cancel)
    except Exception as ex:
        # Never let the optional clean-up stop the export (an AttributeError here
        # once ended the whole batch -- seen live).
        post_res = {'ok': False, 'operations': {}, 'seconds': 0.0,
                    'reason': u'{0}: {1}'.format(type(ex).__name__, _text(ex))}
    primary['post_process'] = post_res
    if post_res.get('ok'):
        if os.path.isfile(primary_dwg_path):
            primary['size_bytes'] = os.path.getsize(primary_dwg_path)
        ops = post_res.get('operations') or {}
        parts = []
        if clean_vps:
            parts.append("{0} viewports moved".format(ops.get('viewports_moved', 0)))
        if clean_tb:
            if job.options.get('title_block_rect'):
                parts.append("{0} entities deleted".format(ops.get('entities_deleted', 0)))
            else:
                # Nothing was cleaned without the outline; "0 deleted" would read as if it ran.
                parts.append("outside-title-block step skipped: no title block found on this sheet")
            if ops.get('outside_skipped'):
                parts.append("outside-title-block step skipped: {0}".format(ops.get('outside_skipped')))
        rel = (ops.get('paths_relative', 0) or 0) + (ops.get('companion_paths_relative', 0) or 0)
        if rel:
            parts.append("{0} xref/image paths made relative".format(rel))
        note = "AutoCAD clean-up: " + (", ".join(parts) if parts else "ok")
    else:
        primary['state'] = STATE_EXPORTED
        note = "clean-up failed: {0}".format(post_res.get('reason') or 'unknown error')
    primary['reason'] = (primary['reason'] + u" \u00b7 " + note) if primary.get('reason') else note
    return primary


def _ids_post_process(job, records, final_dir, should_cancel, progress, runtime=None):
    """Run the optional IDS validation check for one exported IFC job.

    `records` are this job's output record dicts (mutated in place: the primary
    gets 'ids_check' and a reason note). Returns the companion OutputFileRecord dict
    for the generated Excel report, or None when nothing ran.
    A check failure or crash never fails the export.
    """
    if not bool(job.options.get('ids_check', False)):
        return None
    primary = None
    for rec in records:
        if rec.get('is_primary') and primary is None:
            primary = rec
            break
    if primary is None:
        return None

    primary_ifc_path = os.path.join(final_dir, primary.get('filename'))
    ids_path = job.options.get('ids_path', '')
    stem = primary.get('stem') or job.primary_stem
    report_filename = u'{0} IDS report.xlsx'.format(stem)
    report_path = os.path.join(final_dir, report_filename)
    rel_path = (job.target_folder + '/' + report_filename) if job.target_folder else report_filename
    rel_path = rel_path.replace('\\', '/')

    progress(primary.get('filename'))

    try:
        from bainona.ids_check import run_check, summarize
        check_res = run_check(
            ifc_path=primary_ifc_path,
            ids_path=ids_path,
            runtime=runtime or job.options.get('ids_runtime'),
            timeout_s=job.options.get('ids_timeout_s', 120),
            should_cancel=should_cancel
        )
    except Exception as ex:
        from bainona.ids_check import summarize
        check_res = {
            'ok': False,
            'status': 'error',
            'reason': u'{0}: {1}'.format(type(ex).__name__, _text(ex)),
            'seconds': 0.0,
            'specifications': [],
            'ifc_path': primary_ifc_path,
            'ids_path': ids_path,
        }

    report_written, report_error = False, u''
    try:
        from bainona.ids_check import write_ids_report
        write_ids_report(check_res, report_path)
        report_written = os.path.isfile(report_path)
    except Exception as ex:
        # The IFC and its check are fine; only the workbook could not be saved.
        report_error = u"IDS report not saved, '{0}' may be open in another program ({1})".format(
            report_filename, _text(ex))

    summary_note = summarize(check_res)
    # specifications ride along in memory for "Failing elements…"; save_manifest
    # strips them, so the saved manifest keeps a summary only (Excel report = every failure).
    primary['ids_check'] = dict((k, check_res.get(k)) for k in
                                ('ok', 'status', 'reason', 'seconds', 'ids_path', 'ids_invalid', 'ids_sha256', 'ifc_sha256', 'specifications'))
    primary['reason'] = (primary['reason'] + u" \u00b7 " + summary_note) if primary.get('reason') else summary_note

    from bainona.export_model import OutputFileRecord
    companion_rec = OutputFileRecord(
        job_id=job.job_id,
        is_primary=False,
        stem=u'{0} IDS report'.format(stem),
        filename=report_filename,
        relative_path=rel_path,
        fmt='xlsx',
        state=STATE_EXPORTED if report_written else STATE_FAILED,
        reason=summary_note if report_written else (report_error or u'IDS report not saved'),
        attempt_id=primary.get('attempt_id', ''),
        size_bytes=os.path.getsize(report_path) if report_written else None,
    )
    rec_dict = companion_rec.to_dict()
    rec_dict['duration_s'] = round(check_res.get('seconds', 0.0), 2)
    return rec_dict


def _remove_staging(path):
    """Delete a staging folder; True when it is gone. Never raises.

    Read-only files are made writable and retried; if the folder is still there
    (locked file, antivirus) it is retried up to 3 times with a short pause.
    """
    def _clear_readonly(func, target, exc_info):
        try:
            os.chmod(target, stat.S_IWRITE)
            func(target)
        except Exception:
            pass

    for attempt in range(3):
        try:
            if not os.path.exists(path):
                return True
            shutil.rmtree(path, onerror=_clear_readonly)
        except Exception:
            pass
        try:
            if not os.path.exists(path):
                return True
        except Exception:
            return False
        if attempt < 2:
            time.sleep(0.2)
    try:
        return not os.path.exists(path)
    except Exception:
        return False


def run_export(jobs, root, adapter, on_progress=None, should_cancel=None,
               existing_policy=POLICY_OVERWRITE, manifest_path=None, user='',
               document_info=None, profile_name=''):
    """Execute planned export jobs through adapter with staging and manifest tracking.

    Parameters
    ----------
    jobs : list of ExportJob
        Sequence of jobs to export.
    root : str
        Base output directory.
    adapter : object
        Export adapter implementing export(job, staging_dir) -> list of file paths.
    on_progress : callable, optional
        Callback receiving a dict:
        {'index', 'total', 'job_id', 'stem', 'format', 'state', 'elapsed_s', 'eta_s', 'message'}.
    should_cancel : callable, optional
        Checked between jobs; when True, remaining jobs are marked skipped.
    existing_policy : str
        'overwrite', 'skip', or 'suffix' (default 'overwrite').
    manifest_path : str, optional
        Path to write manifest JSON; defaults to <root>/_bainona/export-<timestamp>.json.
    user : str, optional
        User identifier for the manifest.
    document_info : dict, optional
        Document metadata dict for the manifest.
    profile_name : str, optional
        Name of the export profile.

    Returns
    -------
    dict
        Completed run manifest dictionary.
    """
    if existing_policy not in VALID_POLICIES:
        raise ValueError("Invalid existing_policy {0!r}. Must be one of {1}".format(
            existing_policy, VALID_POLICIES))

    root = os.path.abspath(root)
    run_id = uuid.uuid4().hex
    attempt_id = uuid.uuid4().hex
    started_at = _iso_now()
    run_start_time = time.time()

    # Determine manifest target path
    if manifest_path is None:
        ts_str = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
        manifest_dir = os.path.join(root, '_bainona')
        manifest_path = os.path.join(manifest_dir, 'export-{0}.json'.format(ts_str))
    else:
        manifest_path = os.path.abspath(manifest_path)

    # Pre-flight plan: validate paths, check collisions, and check path length budget
    items = []
    for idx, job in enumerate(jobs):
        mid = job.member_ids[0] if job.member_ids else idx
        items.append({
            'row': {
                'id': mid,
                'Sheet Number': job.primary_stem,
                'token_values': {
                    'Sheet Number': job.primary_stem,
                    # The stem is already rendered; pass it as a VALUE so braces in a view
                    # name ("{3D}") are never read as tokens again (seen live: IFC failed).
                    '__stem__': job.primary_stem,
                },
            },
            'format': job.format,
            'name_template': '{__stem__}',
            'folder': job.target_folder,
            'is_primary': True,
            'options': job.options,
        })

    plan = plan_export_files(items, existing_policy=POLICY_OVERWRITE, root=root)

    # Export under the planned (Windows-sanitised) stem, so a name the plan
    # accepted is exactly the name Revit is asked to write.
    for pf, job in zip(plan.planned_files, jobs):
        job.primary_stem = pf.stem

    # Refuse to start if plan has blocking problems or collisions
    if not plan.is_valid:
        errors = list(plan.problems)
        for pf in plan.planned_files:
            for prob in pf.problems:
                if prob not in errors:
                    errors.append(prob)
        for norm_path, colliding_ids in plan.collisions.items():
            col_msg = "Full path collision: multiple jobs target '{0}'.".format(norm_path)
            if col_msg not in errors:
                errors.append(col_msg)

        planned_records = []
        for pf, job in zip(plan.planned_files, jobs):
            rec = OutputFileRecord(
                job_id=job.job_id,
                is_primary=True,
                stem=pf.stem,
                filename=pf.filename,
                relative_path=pf.full_path,
                fmt=job.format,
                state=STATE_PLANNED,
                attempt_id=attempt_id,
            )
            rec_dict = rec.to_dict()
            rec_dict['duration_s'] = 0.0
            planned_records.append(rec_dict)

        manifest = create_manifest(
            run_id=run_id,
            attempt_id=attempt_id,
            user=user,
            document=document_info,
            profile_name=profile_name,
            jobs=jobs,
            files=planned_records,
            errors=errors,
            started_at=started_at,
            finished_at=_iso_now(),
        )
        save_manifest(manifest, manifest_path)
        return manifest

    # Staging directory for this attempt: short staging folder ~stg-<first 6 hex>
    staging_dir = os.path.join(root, '~stg-{0}'.format(attempt_id[:6]))

    output_file_dicts = []
    manifest_errors = []
    produced_paths_in_run = {}
    job_durations = []
    total_jobs = len(jobs)
    batch_fatal_stopped = False
    fatal_reason = None

    manifest = create_manifest(
        run_id=run_id,
        attempt_id=attempt_id,
        user=user,
        document=document_info,
        profile_name=profile_name,
        jobs=jobs,
        files=[],
        errors=manifest_errors,
        started_at=started_at,
        finished_at=None,
    )

    # Last step before the try: nothing can fail between creating and removing it.
    if not os.path.exists(staging_dir):
        os.makedirs(staging_dir)
    try:
        for job_idx, job in enumerate(jobs):
            index_1based = job_idx + 1

            # Check user cancellation between jobs
            if should_cancel is not None and should_cancel():
                for rem_idx in range(job_idx, total_jobs):
                    rem_job = jobs[rem_idx]
                    ext = format_extension(rem_job.format, options=rem_job.options)
                    filename = rem_job.primary_stem + ext
                    rel_p = (rem_job.target_folder + '/' + filename) if rem_job.target_folder else filename
                    rec = OutputFileRecord(
                        job_id=rem_job.job_id,
                        is_primary=True,
                        stem=rem_job.primary_stem,
                        filename=filename,
                        relative_path=rel_p,
                        fmt=rem_job.format,
                        state=STATE_SKIPPED,
                        reason='Cancelled by user',
                        attempt_id=attempt_id,
                    )
                    rec_dict = rec.to_dict()
                    rec_dict['duration_s'] = 0.0
                    output_file_dicts.append(rec_dict)

                    if on_progress:
                        elapsed = time.time() - run_start_time
                        on_progress({
                            'index': rem_idx + 1,
                            'total': total_jobs,
                            'job_id': rem_job.job_id,
                            'stem': rem_job.primary_stem,
                            'format': rem_job.format,
                            'state': STATE_SKIPPED,
                            'elapsed_s': elapsed,
                            'eta_s': 0.0,
                            'message': 'Cancelled by user',
                        })
                break

            # If earlier job suffered a fatal error, mark remaining jobs skipped
            if batch_fatal_stopped:
                ext = format_extension(job.format, options=job.options)
                filename = job.primary_stem + ext
                rel_p = (job.target_folder + '/' + filename) if job.target_folder else filename
                rec = OutputFileRecord(
                    job_id=job.job_id,
                    is_primary=True,
                    stem=job.primary_stem,
                    filename=filename,
                    relative_path=rel_p,
                    fmt=job.format,
                    state=STATE_SKIPPED,
                    reason=fatal_reason or 'Fatal error aborted batch',
                    attempt_id=attempt_id,
                )
                rec_dict = rec.to_dict()
                rec_dict['duration_s'] = 0.0
                output_file_dicts.append(rec_dict)

                if on_progress:
                    elapsed = time.time() - run_start_time
                    on_progress({
                        'index': index_1based,
                        'total': total_jobs,
                        'job_id': job.job_id,
                        'stem': job.primary_stem,
                        'format': job.format,
                        'state': STATE_SKIPPED,
                        'elapsed_s': elapsed,
                        'eta_s': 0.0,
                        'message': fatal_reason or 'Fatal error aborted batch',
                    })
                continue

            # Emit progress event BEFORE exporting this job
            elapsed_before = time.time() - run_start_time
            if job_durations:
                avg_duration = sum(job_durations) / float(len(job_durations))
                remaining_count = total_jobs - job_idx
                eta_s = round(avg_duration * remaining_count, 2)
            else:
                eta_s = None

            if on_progress:
                on_progress({
                    'index': index_1based,
                    'total': total_jobs,
                    'job_id': job.job_id,
                    'stem': job.primary_stem,
                    'format': job.format,
                    'state': STATE_PLANNED,
                    'elapsed_s': elapsed_before,
                    'eta_s': eta_s,
                    'message': "Exporting {0} of {1}: {2}".format(
                        index_1based, total_jobs, job.primary_stem),
                })

            job_start_time = time.time()
            job_record_start = len(output_file_dicts)
            job_state = STATE_EXPORTED
            job_error_msg = None
            staged_paths = []

            final_dir = os.path.join(root, job.target_folder) if job.target_folder else root
            try:
                adapter.final_dir = final_dir  # The path-length check covers the real folder too.
            except Exception:
                pass  # A test adapter may refuse new attributes.

            # Call adapter inside try/except
            try:
                staged_paths = adapter.export(job, staging_dir)
                if not staged_paths:
                    raise RuntimeError("Export wrote no files for job '{0}' (format: {1}).".format(
                        job.primary_stem, job.format))
            except ExportFatalError as f_ex:
                batch_fatal_stopped = True
                fatal_reason = _text(f_ex)
                job_state = STATE_FAILED
                job_error_msg = fatal_reason
                if fatal_reason not in manifest_errors:
                    manifest_errors.append(fatal_reason)
            except Exception as ex:
                job_state = STATE_FAILED
                job_error_msg = _text(ex)

            job_duration = time.time() - job_start_time
            job_durations.append(job_duration)

            if job_state == STATE_FAILED:
                ext = format_extension(job.format, options=job.options)
                filename = job.primary_stem + ext
                rel_p = (job.target_folder + '/' + filename) if job.target_folder else filename
                rec = OutputFileRecord(
                    job_id=job.job_id,
                    is_primary=True,
                    stem=job.primary_stem,
                    filename=filename,
                    relative_path=rel_p,
                    fmt=job.format,
                    state=STATE_FAILED,
                    reason=job_error_msg,
                    attempt_id=attempt_id,
                )
                rec_dict = rec.to_dict()
                rec_dict['duration_s'] = round(job_duration, 2)
                output_file_dicts.append(rec_dict)

            else:
                # Succeeded export call: check expected xref companions for DWG
                expected_xref_count = 0
                exp_hook = getattr(adapter, 'expected_companions', None)
                if exp_hook is not None:
                    try:
                        if callable(exp_hook):
                            exp_res = exp_hook(job)
                        else:
                            exp_res = exp_hook
                        if isinstance(exp_res, integer_types):
                            expected_xref_count = exp_res
                        elif isinstance(exp_res, (list, tuple, set)):
                            expected_xref_count = len(exp_res)
                    except Exception:
                        expected_xref_count = 0

                written_xrefs = 0
                for sp in staged_paths:
                    b = os.path.basename(sp)
                    s, e = os.path.splitext(b)
                    if e.lower() in ('.dwg', '.dgn') and s.lower() != job.primary_stem.lower():
                        written_xrefs += 1

                missing_xref_error = None
                if job.format.lower() in ('dwg', 'dgn') and expected_xref_count > 0:
                    if written_xrefs < expected_xref_count:
                        missing_count = expected_xref_count - written_xrefs
                        missing_xref_error = "{0} of {1} xref files were not written (path too long or file in use)".format(
                            missing_count, expected_xref_count)

                # Move files from staging_dir to final directory
                # (_safe_move creates the folder, so a refused folder fails one job only).

                expected_ext = format_extension(job.format, options=job.options).lower()

                # Sort staged paths so primary file is evaluated first
                def _primary_first_key(p):
                    b = os.path.basename(p)
                    s, e = os.path.splitext(b)
                    is_p = (s.lower() == job.primary_stem.lower() and e.lower() == expected_ext)
                    return (0 if is_p else 1, b)

                sorted_staged = list(staged_paths)
                sorted_staged.sort(key=_primary_first_key)
                primary_state = None
                companion_targets = set()
                for p in sorted_staged:
                    if _primary_first_key(p)[0] != 0:
                        companion_targets.add(os.path.normpath(os.path.join(final_dir, os.path.basename(p))).lower())

                for staged_p in sorted_staged:
                    if not os.path.isabs(staged_p):
                        staged_p = os.path.join(staging_dir, staged_p)

                    orig_filename = os.path.basename(staged_p)
                    orig_stem, ext = os.path.splitext(orig_filename)
                    is_primary = (orig_stem.lower() == job.primary_stem.lower() and ext.lower() == expected_ext)

                    target_stem = orig_stem
                    target_filename = orig_filename
                    target_path = os.path.join(final_dir, target_filename)
                    target_norm = os.path.normpath(target_path).lower()

                    file_state = STATE_EXPORTED
                    file_reason = None
                    file_size = None
                    move_error = None
                    move_note = None

                    dest_exists = os.path.exists(target_path)
                    already_produced = (target_norm in produced_paths_in_run)

                    if not is_primary and primary_state in (STATE_SKIPPED, STATE_FAILED):
                        file_state = STATE_SKIPPED
                        file_reason = _drop_companion(staged_p, job.primary_stem + expected_ext, primary_state)
                    elif not is_primary:
                        # Revit's primary DWG embeds these exact names. Suffixing
                        # a raster, PCP or xref silently breaks its references.
                        if already_produced:
                            owner = produced_paths_in_run[target_norm]
                            if (not owner['is_primary'] and dest_exists
                                    and _same_file_content(staged_p, target_path)):
                                os.remove(staged_p)
                                file_reason = 'shared with {0}'.format(owner['stem'])
                                file_size = os.path.getsize(target_path)
                            else:
                                file_state = STATE_FAILED
                                file_reason = 'name collides with {0} from this run (job {1})'.format(
                                    owner['filename'], owner['job_id'])
                                os.remove(staged_p)
                        elif dest_exists and existing_policy != POLICY_OVERWRITE:
                            # Suffix policy protects older companions by skipping;
                            # only primary files may receive an automatic suffix.
                            file_state = STATE_SKIPPED
                            file_reason = "Companion already exists on disk (kept by policy): '{0}'".format(orig_filename)
                            os.remove(staged_p)
                        else:
                            file_size, move_error, move_note = _publish(staged_p, target_path)
                    elif already_produced or (dest_exists and existing_policy != POLICY_OVERWRITE):
                        if already_produced or existing_policy == POLICY_SUFFIX:
                            # Suffix policy (or never overwrite a file produced in this same run)
                            counter = 2
                            while True:
                                cand_stem = "{0} ({1})".format(orig_stem, counter)
                                cand_filename = "{0}{1}".format(cand_stem, ext)
                                cand_path = os.path.join(final_dir, cand_filename)
                                cand_norm = os.path.normpath(cand_path).lower()
                                if (not os.path.exists(cand_path) and cand_norm not in produced_paths_in_run
                                        and cand_norm not in companion_targets):
                                    target_stem = cand_stem
                                    target_filename = cand_filename
                                    target_path = cand_path
                                    target_norm = cand_norm
                                    break
                                counter += 1
                            file_size, move_error, move_note = _publish(staged_p, target_path)
                        elif existing_policy == POLICY_SKIP:
                            file_state = STATE_SKIPPED
                            file_reason = "File already exists on disk (skipped by policy): '{0}'".format(orig_filename)
                            try:
                                os.remove(staged_p)
                            except Exception:
                                pass
                    else:
                        # Overwrite or fresh file
                        file_size, move_error, move_note = _publish(staged_p, target_path)

                    if move_error:
                        file_state = STATE_FAILED
                        file_reason = move_error
                        job_error_msg = job_error_msg or move_error
                    elif move_note:
                        file_reason = move_note
                    if is_primary:
                        primary_state = file_state

                    if file_state == STATE_EXPORTED and target_norm not in produced_paths_in_run:
                        produced_paths_in_run[target_norm] = {
                            'job_id': job.job_id, 'stem': job.primary_stem,
                            'filename': target_filename, 'is_primary': is_primary}

                    rel_path = (job.target_folder + '/' + target_filename) if job.target_folder else target_filename
                    rel_path = rel_path.replace('\\', '/')

                    # Attach adapter note (e.g. DWG setup fallback) to primary record only
                    if is_primary and not move_error:
                        if missing_xref_error:
                            file_state = STATE_FAILED
                            file_reason = missing_xref_error
                        else:
                            adapter_note = job.options.get('file_note')
                            if adapter_note and not file_reason:
                                file_reason = adapter_note

                    rec = OutputFileRecord(
                        job_id=job.job_id,
                        is_primary=is_primary,
                        stem=target_stem,
                        filename=target_filename,
                        relative_path=rel_path,
                        fmt=job.format,
                        state=file_state,
                        reason=file_reason,
                        attempt_id=attempt_id,
                        size_bytes=file_size,
                    )
                    rec_dict = rec.to_dict()
                    rec_dict['duration_s'] = round(job_duration, 2)
                    output_file_dicts.append(rec_dict)

                    if is_primary or file_state == STATE_FAILED:
                        job_state = file_state

            # AutoCAD Core Console clean-up (P11). Kept in its own function: inline,
            # it made IronPython 2.7 miscompile run_export ("SystemError: Sequence
            # contains no elements" on an unrelated generator expression -- seen live).
            primary_rec_dict = None
            if job_state == STATE_EXPORTED and job.format.lower() == 'dwg':
                def _cleanup_progress(file_name):
                    if on_progress:
                        on_progress({'index': index_1based, 'total': total_jobs, 'job_id': job.job_id,
                                     'stem': job.primary_stem, 'format': job.format,
                                     'state': STATE_EXPORTED, 'elapsed_s': time.time() - run_start_time,
                                     'eta_s': eta_s, 'message': 'AutoCAD clean-up: ' + file_name})
                primary_rec_dict = _autocad_post_process(
                    job, output_file_dicts[job_record_start:], final_dir, should_cancel, _cleanup_progress)

            # IDS Check (P10). Kept in its own function.
            companion_ids_rec = None
            if job_state == STATE_EXPORTED and job.format.lower() == 'ifc':
                def _ids_progress(file_name):
                    if on_progress:
                        on_progress({'index': index_1based, 'total': total_jobs, 'job_id': job.job_id,
                                     'stem': job.primary_stem, 'format': job.format,
                                     'state': STATE_EXPORTED, 'elapsed_s': time.time() - run_start_time,
                                     'eta_s': eta_s, 'message': 'Checking ' + file_name + ' against IDS…'})
                try:
                    companion_ids_rec = _ids_post_process(
                        job, output_file_dicts[job_record_start:], final_dir, should_cancel, _ids_progress)
                    if companion_ids_rec:
                        output_file_dicts.append(companion_ids_rec)
                except Exception:
                    pass

            # Emit progress event AFTER exporting this job
            elapsed_after = time.time() - run_start_time
            avg_duration = sum(job_durations) / float(len(job_durations))
            remaining_count = total_jobs - (job_idx + 1)
            eta_after = round(avg_duration * remaining_count, 2)

            msg = job_error_msg or ("Exported {0}".format(job.primary_stem))
            if job_state == STATE_FAILED:
                msg = job_error_msg or missing_xref_error or ("Failed {0}".format(job.primary_stem))
            elif job_state == STATE_SKIPPED:
                msg = "Skipped {0}".format(job.primary_stem)
            elif primary_rec_dict and primary_rec_dict.get('post_process') and not primary_rec_dict['post_process'].get('ok'):
                msg = "Exported {0} (clean-up failed: {1})".format(job.primary_stem, primary_rec_dict['post_process'].get('reason', ''))
            elif companion_ids_rec and companion_ids_rec.get('reason'):
                msg = "Exported {0} ({1})".format(job.primary_stem, companion_ids_rec['reason'])

            if on_progress:
                on_progress({
                    'index': index_1based,
                    'total': total_jobs,
                    'job_id': job.job_id,
                    'stem': job.primary_stem,
                    'format': job.format,
                    'state': job_state,
                    'elapsed_s': elapsed_after,
                    'eta_s': eta_after,
                    'duration_s': job_duration,
                    'size_bytes': next((r.get('size_bytes') for r in output_file_dicts[job_record_start:]
                                        if r.get('is_primary')), None),
                    'message': msg,
                })

            # Save manifest after each job for crash recovery
            manifest['files'] = list(output_file_dicts)
            manifest['errors'] = list(manifest_errors)
            compute_manifest_states(manifest)
            save_manifest(manifest, manifest_path)

    finally:
        # Staging must never be left behind; say so in the manifest if it is.
        if not _remove_staging(staging_dir):
            manifest_errors.append(
                u'Could not remove the temporary staging folder: ' + _text(staging_dir))

    # Final manifest save
    manifest['finished_at'] = _iso_now()
    manifest['files'] = list(output_file_dicts)
    manifest['errors'] = list(manifest_errors)
    compute_manifest_states(manifest)
    save_manifest(manifest, manifest_path)

    return manifest


def list_dwg_setups(doc):
    """Return list of predefined export setup names from the Revit document.

    Wrap in try/except; return [] on failure.
    """
    try:
        import clr
        clr.AddReference('RevitAPI')
        from Autodesk.Revit.DB import BaseExportOptions
        names = BaseExportOptions.GetPredefinedSetupNames(doc)
        return list(names) if names else []
    except Exception:
        return []


def _element_name(elem, DB):
    """Element name that also works for ElementTypes, whose `.Name` raises in
    IronPython for some classes (the label then fell back to the shorter enum
    and the xref path pre-check under-counted -- seen live with an Area Plan)."""
    try:
        return _text(elem.Name)
    except Exception:
        pass
    try:
        return _text(DB.Element.Name.GetValue(elem))
    except Exception:
        return u""


def get_placed_view_labels(doc, job, DB=None):
    """Return list of "<view-type label> - <view name>" strings for placed views on the sheet(s)."""
    if DB is None:
        try:
            import clr
            clr.AddReference('RevitAPI')
            import Autodesk.Revit.DB as DB
        except Exception:
            DB = sys.modules.get('Autodesk.Revit.DB')
            if DB is None:
                return []
    from bainona.ids import make_id

    skip_types = set()
    if hasattr(DB, 'ViewType'):
        for t_name in ('Schedule', 'Legend', 'PanelSchedule', 'DrawingSheet'):
            if hasattr(DB.ViewType, t_name):
                skip_types.add(getattr(DB.ViewType, t_name))

    labels = []
    for mid in job.member_ids:
        try:
            sheet = doc.GetElement(make_id(mid, DB.ElementId))
            if sheet is None or not hasattr(sheet, 'GetAllPlacedViews'):
                continue
            placed_ids = sheet.GetAllPlacedViews()
            if not placed_ids:
                continue
            for vid in placed_ids:
                view = doc.GetElement(vid)
                if view is None:
                    continue
                vtype = getattr(view, 'ViewType', None)
                if vtype is not None and vtype in skip_types:
                    continue
                if hasattr(sheet, 'Id') and view.Id == sheet.Id:
                    continue

                # View-type label. Revit names xrefs "<stem>-<type label> - <view>",
                # where the label is e.g. "Floor Plan" or "Area Plan (<scheme>)";
                # take the LONGEST plausible label so the path check never
                # under-counts.
                candidates = []
                v_enum = getattr(view, 'ViewType', None)
                if v_enum is not None:
                    spaced = re.sub(r'([a-z])([A-Z])', r'\1 \2', _text(v_enum))
                    candidates.append(spaced)
                    scheme = getattr(view, 'AreaScheme', None)
                    if scheme is not None:
                        candidates.append(u"{0} ({1})".format(spaced, _element_name(scheme, DB)))
                try:
                    type_id = view.GetTypeId()
                    if type_id and (not hasattr(DB.ElementId, 'InvalidElementId') or type_id != DB.ElementId.InvalidElementId):
                        type_elem = doc.GetElement(type_id)
                        if type_elem is not None:
                            candidates.append(_element_name(type_elem, DB))
                except Exception:
                    pass
                type_label = max(candidates, key=len) if candidates else u""

                v_name = _text(getattr(view, 'Name', ''))
                if type_label and v_name:
                    label = u"{0} - {1}".format(type_label, v_name)
                elif v_name:
                    label = v_name
                else:
                    label = type_label
                labels.append(label)
        except Exception:
            continue
    return labels


def expected_insunits(target_unit, DB=None):
    """AutoCAD INSUNITS matching the scale compute_sheet_title_block_rect used
    (Default is treated as millimetres there). The clean-up script refuses to
    delete anything when the DWG says otherwise."""
    names = {'Meter': 6, 'Centimeter': 5, 'Inch': 1, 'Foot': 2, 'Millimeter': 4}
    export_unit = getattr(DB, 'ExportUnit', None) if DB is not None else None
    for name, code in names.items():
        if export_unit is not None and target_unit == getattr(export_unit, name, object()):
            return code
    return 4


def compute_sheet_title_block_rect(doc, sheet, target_unit=None, DB=None):
    """Compute sheet title block boundary [min_x, min_y, max_x, max_y] in DWG units."""
    if doc is None or sheet is None:
        return None
    if DB is None:
        try:
            import Autodesk.Revit.DB as DB
        except Exception:
            DB = sys.modules.get('Autodesk.Revit.DB')
            if DB is None:
                return None

    try:
        scale = 304.8
        if target_unit is not None and hasattr(DB, 'ExportUnit'):
            if target_unit == getattr(DB.ExportUnit, 'Meter', None):
                scale = 0.3048
            elif target_unit == getattr(DB.ExportUnit, 'Centimeter', None):
                scale = 30.48
            elif target_unit == getattr(DB.ExportUnit, 'Inch', None):
                scale = 12.0
            elif target_unit == getattr(DB.ExportUnit, 'Foot', None):
                scale = 1.0

        tb_cat = getattr(getattr(DB, 'BuiltInCategory', None), 'OST_TitleBlocks', None)
        if tb_cat is None:
            return None

        collector = DB.FilteredElementCollector(doc, sheet.Id).OfCategory(tb_cat).WhereElementIsNotElementType()
        points = []
        for inst in collector:
            bbox = None
            try:
                bbox = inst.get_BoundingBox(sheet)
            except Exception:
                pass
            if bbox is None:
                try:
                    bbox = inst.get_BoundingBox(None)
                except Exception:
                    pass
            if bbox is None:
                return None  # One unknown outline: cleaning by the others could delete its content.
            points.extend((bbox.Min, bbox.Max))
        if points:
            # Every title block on the sheet: content inside a second one is not "outside".
            xs = [p.X * scale for p in points]
            ys = [p.Y * scale for p in points]
            return [round(min(xs), 4), round(min(ys), 4), round(max(xs), 4), round(max(ys), 4)]
    except Exception:
        pass
    return None


# Revit's own save reminders say nothing about the file being exported: they are
# dismissed without failing it. Every other dialog still fails the file.
REMINDER_DIALOGS = ('not_saved_recently', 'changes_not_saved', 'not_synchronized', 'save_reminder')


# Questions with one sensible answer when the user has asked for the file: (button, note on the file).
ANSWERED_DIALOGS = {
    'TaskDialog_DGN_Export_Unsupported_Elements': (1001, u'Revit left out elements that a DGN cannot hold'),
}


def decimal_symbol(doc, DB):
    """'.' or ',' as the project's units show numbers; '.' when it cannot be read."""
    try:
        return ',' if doc.GetUnits().DecimalSymbol == DB.DecimalSymbol.Comma else '.'
    except Exception:
        return '.'


def is_reminder_dialog(dialog_id):
    text = _text(dialog_id).lower().replace(' ', '_')
    return any(word in text for word in REMINDER_DIALOGS)


class RevitExportAdapter(object):
    """Adapter bridging Sheet Studio jobs to Revit Document.Export calls."""

    def __init__(self, doc, options=None, uiapp=None):
        self.doc = doc
        if options is not None and (hasattr(options, 'DialogBoxShowing') or hasattr(options, 'Application')):
            self.uiapp = options
            self.options = {}
        else:
            self.options = dict(options or {})
            self.uiapp = uiapp

    def _get_placed_view_labels(self, job):
        """Return list of "<view-type label> - <view name>" strings for placed views on the sheet(s)."""
        return get_placed_view_labels(self.doc, job)

    def expected_companions(self, job):
        """Return expected number of xref companion DWGs/DGNs for this job."""
        if str(job.format).lower() not in ('dwg', 'dgn'):
            return 0
        export_xrefs = bool(job.options.get('export_xrefs', self.options.get('export_xrefs', True)))
        if not export_xrefs:
            return 0
        return len(self._get_placed_view_labels(job))

    def export(self, job, staging_dir):
        """Export a job into staging_dir and return list of created file paths.

        Raises ExportFatalError if doc.IsModifiable or doc.IsReadOnly.
        Raises RuntimeError if export returns False, writes no files, or dialog was auto-cancelled.
        """
        # Document state checks
        if getattr(self.doc, 'IsModifiable', False):
            raise ExportFatalError("Cannot export: document has an open transaction (doc.IsModifiable is True).")
        if getattr(self.doc, 'IsReadOnly', False):
            raise ExportFatalError("Cannot export: document is read-only (doc.IsReadOnly is True).")

        try:
            import clr
            clr.AddReference('RevitAPI')
            clr.AddReference('RevitAPIUI')
            import Autodesk.Revit.DB as DB
        except Exception:
            DB = sys.modules.get('Autodesk.Revit.DB')
            if DB is None:
                raise
        try:
            from System.Collections.Generic import List
        except Exception:
            class List(list):
                def __class_getitem__(cls, item):
                    return cls

                def Add(self, item):
                    self.append(item)
        from bainona.ids import make_id

        if not os.path.exists(staging_dir):
            os.makedirs(staging_dir)

        before_files = set(os.listdir(staging_dir))

        # Convert member IDs to List[ElementId]
        element_ids = List[DB.ElementId]()
        for mid in job.member_ids:
            element_ids.Add(make_id(mid, DB.ElementId))

        fmt = job.format.lower()
        res = False

        if fmt == 'pdf':
            opts = DB.PDFExportOptions()
            opts.Combine = True
            opts.FileName = job.primary_stem
            opts.PaperFormat = DB.ExportPaperFormat.Default

            # ColorDepth
            cd_val = str(job.options.get('color_depth', self.options.get('color_depth', 'Color'))).strip().lower()
            if cd_val == 'grayscale':
                opts.ColorDepth = DB.ColorDepthType.GrayScale
            elif cd_val == 'blackline':
                opts.ColorDepth = DB.ColorDepthType.BlackLine
            else:
                opts.ColorDepth = DB.ColorDepthType.Color

            # RasterQuality
            rq_val = str(job.options.get('raster_quality', self.options.get('raster_quality', 'High'))).strip().lower()
            if rq_val == 'low':
                opts.RasterQuality = DB.RasterQualityType.Low
            elif rq_val == 'medium':
                opts.RasterQuality = DB.RasterQualityType.Medium
            elif rq_val == 'presentation':
                opts.RasterQuality = DB.RasterQualityType.Presentation
            else:
                opts.RasterQuality = DB.RasterQualityType.High

            # Vector keeps lines and text sharp (Revit still rasters what it must);
            # Raster prints every view as an image.
            pr_val = str(job.options.get('processing', self.options.get('processing', 'Vector'))).strip().lower()
            opts.AlwaysUseRaster = pr_val == 'raster'

            opts.HideCropBoundaries = bool(job.options.get(
                'hide_crop_boundaries', self.options.get('hide_crop_boundaries', True)))
            opts.HideScopeBoxes = bool(job.options.get(
                'hide_scope_boxes', self.options.get('hide_scope_boxes', True)))
            opts.HideReferencePlane = bool(job.options.get(
                'hide_reference_plane', self.options.get('hide_reference_plane', True)))
            opts.HideUnreferencedViewTags = bool(job.options.get(
                'hide_unreferenced_view_tags', self.options.get('hide_unreferenced_view_tags', True)))

        elif fmt == 'dwg':
            setup_name = job.options.get(
                'dwg_setup_name', job.options.get(
                    'setup_name', self.options.get(
                        'dwg_setup_name', self.options.get('setup_name', ''))))

            opts = None
            note = None
            if setup_name:
                try:
                    opts = DB.DWGExportOptions.GetPredefinedOptions(self.doc, setup_name)
                except Exception:
                    opts = None
                if opts is None:
                    opts = DB.DWGExportOptions()
                    note = "Predefined DWG setup '{0}' not found; fell back to default DWGExportOptions.".format(setup_name)
            else:
                opts = DB.DWGExportOptions()  # No setup chosen: Revit's default, nothing to report.

            if note:
                job.options['file_note'] = note

            if job.member_ids and DB is not None:
                try:
                    sheet_elem = self.doc.GetElement(make_id(job.member_ids[0], DB.ElementId))
                    t_unit = getattr(opts, 'TargetUnit', None)
                    tb_rect = compute_sheet_title_block_rect(self.doc, sheet_elem, target_unit=t_unit, DB=DB)
                    if tb_rect:
                        job.options['title_block_rect'] = tb_rect
                        job.options['expected_insunits'] = expected_insunits(t_unit, DB)
                except Exception:
                    pass

            export_xrefs = bool(job.options.get('export_xrefs', self.options.get('export_xrefs', True)))
            opts.MergedViews = not export_xrefs

            if export_xrefs:
                labels = self._get_placed_view_labels(job)
                if labels:
                    final_dir = getattr(self, 'final_dir', None) or staging_dir
                    longest = max(longest_companion_path(staging_dir, job.primary_stem, labels),
                                  longest_companion_path(final_dir, job.primary_stem, labels))
                    if longest > 259:
                        raise RuntimeError(
                            "Xref file names would exceed the Windows 260-character path limit "
                            "(longest {0} chars). Use a shorter output folder or turn off "
                            "'Export views on sheets as xrefs'.".format(longest)
                        )

        elif fmt in ('dgn', 'dwf', 'image', 'nwc', 'ifc', 'xlsx', 'schedules'):
            opts = None
        else:
            raise ValueError("Unsupported export format {0!r} in RevitExportAdapter.".format(fmt))

        # Dialog interception: never hang on Revit dialogs
        captured_dialogs, answered_notes = [], []
        dialog_handler = None
        if self.uiapp is not None and hasattr(self.uiapp, 'DialogBoxShowing'):
            def _handle_dialog(sender, args):
                answer = ANSWERED_DIALOGS.get(_text(getattr(args, 'DialogId', '') or ''))
                if answer is not None:
                    try:
                        args.OverrideResult(answer[0])
                        if answer[1] not in answered_notes:
                            answered_notes.append(answer[1])
                        return
                    except Exception:
                        pass  # Not answered: treat it like any other dialog below.
                reminder = False
                try:
                    msg = u""
                    reminder = is_reminder_dialog(getattr(args, 'DialogId', ''))
                    if hasattr(args, 'Message') and args.Message:
                        msg = _text(args.Message)
                    elif hasattr(args, 'DialogId') and args.DialogId:
                        msg = _text(args.DialogId)
                    else:
                        msg = u"Dialog"
                    if not reminder:
                        captured_dialogs.append(msg)
                except Exception:
                    pass
                try:
                    # 2 = IDCANCEL for Win32 MessageBox, TaskDialogResult.Cancel for TaskDialog
                    args.OverrideResult(2)
                except Exception:
                    pass

            dialog_handler = _handle_dialog
            try:
                self.uiapp.DialogBoxShowing += dialog_handler
            except Exception:
                dialog_handler = None

        try:
            try:
                if fmt == 'pdf':
                    res = self.doc.Export(staging_dir, element_ids, opts)
                elif fmt == 'dwg':
                    res = self.doc.Export(staging_dir, job.primary_stem, element_ids, opts)
                elif fmt == 'dgn':
                    from bainona.export_adapters import export_dgn
                    res = export_dgn(self.doc, job, staging_dir, DB, getattr(self, 'final_dir', None))
                elif fmt == 'dwf':
                    from bainona.export_adapters import export_dwf
                    res = export_dwf(self.doc, job, staging_dir, DB)
                elif fmt == 'image':
                    from bainona.export_adapters import export_image
                    res = export_image(self.doc, job, staging_dir, DB)
                elif fmt == 'nwc':
                    from bainona.export_adapters import export_nwc
                    res = export_nwc(self.doc, job, staging_dir, DB)
                elif fmt == 'ifc':
                    from bainona.export_adapters import export_ifc
                    res = export_ifc(self.doc, job, staging_dir, DB)
                elif fmt in ('xlsx', 'schedules'):
                    from bainona.schedule_xlsx import read_schedule, write_schedules_workbook
                    grids = []
                    for mid in job.member_ids:
                        elem = self.doc.GetElement(make_id(mid, DB.ElementId))
                        if elem is not None:
                            grids.append(read_schedule(self.doc, elem))
                    if not grids:
                        raise RuntimeError("No schedules found or readable for job '{0}'.".format(job.primary_stem))
                    target_path = os.path.join(staging_dir, job.primary_stem + '.xlsx')
                    write_schedules_workbook(grids, target_path, decimal_symbol=decimal_symbol(self.doc, DB))
                    res = True
                else:
                    raise ValueError("Unsupported export format {0!r} in RevitExportAdapter.".format(fmt))
            finally:
                if dialog_handler is not None:
                    try:
                        self.uiapp.DialogBoxShowing -= dialog_handler
                    except Exception:
                        pass
        except ExportFatalError as ex:
            self.pending = isinstance(ex, ExportPendingError)  # The caller must not touch Revit again.
            raise  # Ends the whole run; a dialog text must not hide it.
        except Exception:
            if captured_dialogs:
                first_msg = _text(captured_dialogs[0]).strip()[:200]
                raise RuntimeError(u"Revit asked: {0}".format(first_msg))
            raise

        if captured_dialogs:
            first_msg = _text(captured_dialogs[0]).strip()[:200]
            raise RuntimeError(u"Revit asked: {0}".format(first_msg))

        if answered_notes:
            job.options['file_note'] = u'; '.join([_text(note) for note in [job.options.get('file_note')] if note] + answered_notes)

        after_files = set(os.listdir(staging_dir))
        new_files = [os.path.join(staging_dir, f) for f in after_files if f not in before_files]

        if res is False or not new_files:
            raise RuntimeError(
                "Export failed or wrote no files for job '{0}' (format: {1}).".format(
                    job.primary_stem, job.format))

        return new_files

    @staticmethod
    def list_dwg_setups(doc):
        """Return list of predefined DWG export setup names."""
        return list_dwg_setups(doc)

    @staticmethod
    def list_setups(doc, fmt):
        """Return list of predefined export setup names for the given format."""
        from bainona.export_adapters import list_setups
        return list_setups(doc, fmt)
