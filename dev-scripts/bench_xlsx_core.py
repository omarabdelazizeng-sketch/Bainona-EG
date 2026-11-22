#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Benchmark legacy or streaming xlsx_core on CPython 3 or IronPython 2.7.

    python -B dev-scripts/bench_xlsx_core.py --rows 50000 --cols 20 --orig
    python -B dev-scripts/bench_xlsx_core.py --rows 50000 --cols 20 --orig --streaming
    python -B dev-scripts/bench_xlsx_core.py --orig --profile --no-tracemalloc

Default output is a new OS-temp directory. --out reuses a chosen directory.
CPython runs an untraced timing pass, then a separate tracemalloc memory pass
(unless --no-tracemalloc). Tracing/profiling overhead is never silently included
in baseline timings. Memory values use MiB (1024**2); file size uses decimal MB.
Specs are released before reading, as export and import are separate operations.
Every returned data cell is verified outside the measured stages.
Streaming builds single-use row generators and consumes the reader without
retaining matrices. Its independent verification pass reopens the workbook and
compares every cell; verification time is reported separately from read time.

IronPython samples managed memory at 50 ms intervals using GetTotalMemory(False)
and reports Process.PeakWorkingSet64. In an existing Revit process the latter is
the WHOLE PROCESS lifetime high-water mark, not an isolated benchmark allocation.
"""
from __future__ import print_function

import argparse
import gc
import io
import json
import os
import platform
import sys
import tempfile
import threading
from timeit import default_timer as timer

# Keep this development script from creating bytecode in shared lib/ folders.
sys.dont_write_bytecode = True
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(ROOT, 'Bainona-EG.extension', 'lib'))

from bainona.xlsx_core import (WorksheetSpec, iter_sheet_rows, read_meta,
                               read_sheet_names, read_workbook, write_workbook,
                               write_workbook_streaming)

try:
    import tracemalloc
except ImportError:
    tracemalloc = None
try:
    import resource
except ImportError:
    resource = None
try:
    import psutil
except ImportError:
    psutil = None
try:
    import cProfile
except ImportError:
    cProfile = None

DOTNET_GC = None
DOTNET_PROCESS = None
if platform.python_implementation() == 'IronPython':
    try:
        import clr
        clr.AddReference('System')
        from System import GC as DOTNET_GC
        from System.Diagnostics import Process
        DOTNET_PROCESS = Process.GetCurrentProcess()
    except (ImportError, AttributeError, RuntimeError) as exc:
        print('NOTE: .NET memory counters unavailable: {0}'.format(exc))

WIN_COUNTERS = None
if os.name == 'nt' and DOTNET_PROCESS is None:
    try:
        import ctypes
        from ctypes import wintypes

        class ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD)] + [
                (name, ctypes.c_size_t) for name in (
                    'PeakWorkingSetSize', 'WorkingSetSize', 'QuotaPeakPagedPoolUsage',
                    'QuotaPagedPoolUsage', 'QuotaPeakNonPagedPoolUsage',
                    'QuotaNonPagedPoolUsage', 'PagefileUsage', 'PeakPagefileUsage')]

        _kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
        _psapi = ctypes.WinDLL('psapi', use_last_error=True)
        _kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        _psapi.GetProcessMemoryInfo.argtypes = (
            wintypes.HANDLE, ctypes.POINTER(ProcessMemoryCounters), wintypes.DWORD)
        _psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        WIN_COUNTERS = (_kernel32.GetCurrentProcess(), _psapi.GetProcessMemoryInfo)
    except (ImportError, AttributeError, OSError) as exc:
        print('NOTE: Windows memory counters unavailable: {0}'.format(exc))

try:
    row_range = xrange
except NameError:
    row_range = range

MIB = 1024.0 * 1024.0
TYPE_OPTIONS = [u'Single-Flush 0915 x 2134mm', u'Double-Flush 1800 x 2134mm',
                u'Single-Flush 0762 x 2032mm']
ARABIC_NAMES = [u'غرفة الاجتماعات', u'مكتب الإدارة', u'مخطط الدور الأرضي']
HEADERS = [u'Element ID', u'Mark', u'Name', u'Type', u'Height', u'Width',
           u'Level', u'Department', u'Fire Rating', u'Comments', u'Finish',
           u'Phase', u'Workset', u'Room Number', u'Code', u'Approved',
           u'Material', u'Offset', u'Area', u'Owner']


def data_row(index, cols):
    """Deterministic mixed-language BIM strings, including distinct text ids."""
    values = [u'{0}'.format(1234567 + index), u'D-{0:06d}'.format(index + 1),
              ARABIC_NAMES[index % len(ARABIC_NAMES)], TYPE_OPTIONS[index % 3],
              u'2100 mm', u'915 mm', u'Level {0:02d}'.format(index % 12),
              u'Architecture', u'60 min', u'Lobby & circulation', u'Paint <white>',
              u'New Construction', u'A-Interior', u'{0:04d}'.format(index % 500),
              u'001', u'Yes', u'Timber', u'0 mm', u'12.50 m2', u'فريق التصميم']
    if cols > len(values):
        values.extend(values[i % len(HEADERS)] for i in row_range(cols - len(values)))
    return values[:cols]


def streaming_data_rows(rows, cols, validation_col):
    for index in row_range(rows):
        values = data_row(index, cols)
        values[validation_col] = TYPE_OPTIONS[index % len(TYPE_OPTIONS)]
        yield values


def build_specs(rows, cols, include_orig, streaming=False):
    headers = [HEADERS[i] if i < len(HEADERS) else u'Parameter {0}'.format(i + 1)
               for i in row_range(cols)]
    validation_col = 3 if cols >= 4 else cols - 1
    if streaming:
        sheets = [dict(name=u'Elements', headers=headers,
                       rows=streaming_data_rows(rows, cols, validation_col),
                       column_widths=dict((i, 32 if i == validation_col else 20)
                                          for i in row_range(cols)),
                       read_only_cols=[0], validations={validation_col: TYPE_OPTIONS},
                       freeze_header=True)]
        if include_orig:
            sheets.append(dict(name=u'_orig', headers=headers,
                               rows=streaming_data_rows(rows, cols, validation_col),
                               freeze_header=True, hidden=True))
        return sheets
    data = []
    original = []
    for index in row_range(rows):
        values = data_row(index, cols)
        values[validation_col] = TYPE_OPTIONS[index % len(TYPE_OPTIONS)]
        data.append(values)
        if include_orig:
            # Independent rows, sharing only immutable strings with the export.
            original.append(list(values))
    sheets = [WorksheetSpec(
        name=u'Elements', headers=headers, rows=data,
        column_widths=dict((i, 32 if i == validation_col else 20) for i in row_range(cols)),
        read_only_cols=set([0]), validations={validation_col: TYPE_OPTIONS},
        freeze_header=True)]
    if include_orig:
        sheets.append(WorksheetSpec(name=u'_orig', headers=headers, rows=original,
                                    freeze_header=True, hidden=True))
    return sheets


class MemoryMeter(object):
    """Native lifetime high-water marks plus optional traced/managed peaks."""

    def __init__(self, trace):
        self.trace = trace
        self.process = psutil.Process(os.getpid()) if psutil is not None else None
        self.managed_peak = 0
        self.stop_event = threading.Event()
        self.thread = None

    def start(self):
        if self.trace:
            tracemalloc.start(1)
        if DOTNET_GC is not None:
            self.managed_peak = int(DOTNET_GC.GetTotalMemory(False))
            self.thread = threading.Thread(target=self._sample_managed)
            self.thread.daemon = True
            self.thread.start()

    def _sample_managed(self):
        while not self.stop_event.is_set():
            self.managed_peak = max(self.managed_peak, int(DOTNET_GC.GetTotalMemory(False)))
            self.stop_event.wait(0.05)

    def stage_start(self):
        if self.trace and hasattr(tracemalloc, 'reset_peak'):
            tracemalloc.reset_peak()

    def snapshot(self):
        counters = {}
        if self.trace:
            current, peak = tracemalloc.get_traced_memory()
            counters.update(traced_current_bytes=current, traced_peak_bytes=peak)
        if resource is not None:
            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            counters['resource_peak_bytes'] = int(peak if sys.platform == 'darwin' else peak * 1024)
        if self.process is not None:
            info = self.process.memory_info()
            counters['rss_bytes'] = int(info.rss)
            if hasattr(info, 'peak_wset'):
                counters['process_peak_bytes'] = int(info.peak_wset)
        if WIN_COUNTERS is not None:
            info = ProcessMemoryCounters()
            info.cb = ctypes.sizeof(info)
            handle, get_info = WIN_COUNTERS
            if not get_info(handle, ctypes.byref(info), info.cb):
                raise OSError('GetProcessMemoryInfo failed: {0}'.format(ctypes.get_last_error()))
            counters.update(rss_bytes=int(info.WorkingSetSize),
                            process_peak_bytes=int(info.PeakWorkingSetSize))
        if DOTNET_PROCESS is not None:
            DOTNET_PROCESS.Refresh()
            counters.update(rss_bytes=int(DOTNET_PROCESS.WorkingSet64),
                            process_peak_bytes=int(DOTNET_PROCESS.PeakWorkingSet64))
        if DOTNET_GC is not None:
            current = int(DOTNET_GC.GetTotalMemory(False))
            self.managed_peak = max(self.managed_peak, current)
            counters.update(managed_current_bytes=current, managed_sampled_peak_bytes=self.managed_peak)
        return counters

    def stop(self):
        self.stop_event.set()
        if self.thread is not None:
            self.thread.join()
        if self.trace:
            tracemalloc.stop()


def verify(data, rows, cols, include_orig):
    """Check every value; no second dense expected workbook is allocated."""
    names = [u'Elements', u'_orig'] if include_orig else [u'Elements']
    expected_names = set(names + [u'_lookups', u'_meta'])
    if set(data) != expected_names:
        raise AssertionError('Unexpected sheet names: {0}'.format(sorted(data)))
    validation_col = 3 if cols >= 4 else cols - 1
    for name in names:
        matrix = data[name]
        if len(matrix) != rows + 1 or len(matrix[0]) != cols:
            raise AssertionError('Wrong dimensions on {0}'.format(name))
        for index in row_range(rows):
            expected = data_row(index, cols)
            expected[validation_col] = TYPE_OPTIONS[index % len(TYPE_OPTIONS)]
            if matrix[index + 1] != expected:
                raise AssertionError('Round-trip mismatch: {0}, row {1}'.format(name, index + 2))
    if data[u'_lookups'] != [[value] for value in TYPE_OPTIONS]:
        raise AssertionError('Lookup values changed')


def consume_streaming(path):
    """Read every cell without retaining rows or mixing validation into timing."""
    dimensions = {}
    for name in read_sheet_names(path):
        count, cells = 0, 0
        for row in iter_sheet_rows(path, name):
            count += 1
            cells += len(row)
        dimensions[name] = (count, cells)
    return dimensions


def verify_streaming(path, dimensions, rows, cols, include_orig):
    names = [u'Elements', u'_orig'] if include_orig else [u'Elements']
    if set(dimensions) != set(names + [u'_lookups', u'_meta']):
        raise AssertionError('Unexpected sheet names')
    validation_col = 3 if cols >= 4 else cols - 1
    headers = [HEADERS[i] if i < len(HEADERS) else u'Parameter {0}'.format(i + 1)
               for i in row_range(cols)]
    for name in names:
        if dimensions[name] != (rows + 1, (rows + 1) * cols):
            raise AssertionError('Wrong dimensions on {0}'.format(name))
        iterator = iter_sheet_rows(path, name)
        try:
            if next(iterator) != headers:
                raise AssertionError('Headers changed on {0}'.format(name))
            count = 0
            for index, actual in enumerate(iterator):
                expected = data_row(index, cols)
                expected[validation_col] = TYPE_OPTIONS[index % len(TYPE_OPTIONS)]
                if actual != expected:
                    raise AssertionError('Round-trip mismatch: {0}, row {1}'.format(name, index + 2))
                count += 1
            if count != rows:
                raise AssertionError('Wrong row count on {0}'.format(name))
        finally:
            iterator.close()
    if list(iter_sheet_rows(path, u'_lookups')) != [[value] for value in TYPE_OPTIONS]:
        raise AssertionError('Lookup values changed')
    meta = read_meta(path)
    if meta.get('model_id') != 'xlsx-core-benchmark' or meta.get('schema_version') != '1':
        raise AssertionError('Metadata changed')


def run_pass(args, path, trace=False, profiler=None):
    gc.collect()
    meter = MemoryMeter(trace)
    meter.start()
    result = {'stages': {}, 'baseline_memory': meter.snapshot()}
    try:
        meter.stage_start()
        if profiler is not None:
            profiler.enable()
        started = timer()
        specs = build_specs(args.rows, args.cols, args.orig, args.streaming)
        result['build_s'] = timer() - started
        if profiler is not None:
            profiler.disable()
        result['stages']['build'] = meter.snapshot()

        meter.stage_start()
        if profiler is not None:
            profiler.enable()
        started = timer()
        writer = write_workbook_streaming if args.streaming else write_workbook
        writer(path, specs, meta={'schema_version': 1, 'model_id': 'xlsx-core-benchmark'})
        result['write_s'] = timer() - started
        if profiler is not None:
            profiler.disable()
        result['stages']['write'] = meter.snapshot()

        started = timer()
        result['size_bytes'] = os.path.getsize(path)
        result['file_size_s'] = timer() - started
        # Import starts without retaining the export's input matrix.
        del specs
        gc.collect()
        meter.stage_start()
        if profiler is not None:
            profiler.enable()
        started = timer()
        data = consume_streaming(path) if args.streaming else read_workbook(path)
        result['read_s'] = timer() - started
        if profiler is not None:
            profiler.disable()
        result['stages']['read'] = meter.snapshot()
    finally:
        if profiler is not None:
            profiler.disable()
        meter.stop()
    started = timer()
    if args.streaming:
        verify_streaming(path, data, args.rows, args.cols, args.orig)
    else:
        verify(data, args.rows, args.cols, args.orig)
    result['verify_s'] = timer() - started
    result['verified'] = True
    print('{0}: build={1:.3f}s write={2:.3f}s size={3:.3f}MB read={4:.3f}s; verified'.format(
        'tracemalloc' if trace else ('cProfile' if profiler is not None else 'timing'),
        result['build_s'], result['write_s'], result['size_bytes'] / 1000000.0, result['read_s']))
    sys.stdout.flush()
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--rows', type=int, default=50000, help='data rows per large sheet (excludes header)')
    parser.add_argument('--cols', type=int, default=20)
    parser.add_argument('--orig', action='store_true', help='include a hidden equally sized _orig sheet')
    parser.add_argument('--streaming', action='store_true', help='use generated rows and the streaming writer/reader')
    parser.add_argument('--out', help='output directory; default: a new OS-temp folder')
    parser.add_argument('--no-tracemalloc', action='store_true', help='skip the separate CPython allocation pass')
    parser.add_argument('--profile', action='store_true', help='profile measured stages; save a .prof under --out')
    args = parser.parse_args(argv)
    if not 1 <= args.rows <= 1048575 or not 2 <= args.cols <= 16384:
        parser.error('rows must be 1..1048575 and cols 2..16384 (id plus an editable dropdown)')
    if args.profile and cProfile is None:
        parser.error('cProfile is unavailable on this interpreter')
    if tracemalloc is not None and tracemalloc.is_tracing() and not args.no_tracemalloc:
        parser.error('tracemalloc is already active; use a fresh process or --no-tracemalloc')
    out_dir = os.path.abspath(args.out) if args.out else tempfile.mkdtemp(prefix='bainona-xlsx-bench-')
    if not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    stem = 'bench_{0}x{1}{2}{3}{4}'.format(args.rows, args.cols, '_orig' if args.orig else '',
                                         '_streaming' if args.streaming else '',
                                         '_profile' if args.profile else '')
    path = os.path.join(out_dir, stem + '.xlsx')
    profiler = cProfile.Profile() if args.profile else None
    print('Runtime: {0} {1}; output: {2}'.format(platform.python_implementation(), platform.python_version(), path))
    result = {'rows': args.rows, 'cols': args.cols, 'orig': args.orig, 'workbook': path,
              'streaming': args.streaming,
              'runtime': sys.version, 'platform': platform.platform(),
              'processor': platform.processor(), 'profiled': bool(args.profile),
              'memory_units': 'MiB; absolute process lifetime peak, not delta',
              'psutil_available': psutil is not None, 'resource_available': resource is not None}
    result['timing'] = run_pass(args, path, profiler=profiler)
    if profiler is not None:
        profile_path = os.path.join(out_dir, stem + '.prof')
        profiler.dump_stats(profile_path)
        result['profile'] = profile_path
    if tracemalloc is not None and not args.no_tracemalloc:
        result['allocation_pass'] = run_pass(args, path, trace=True)
        peaks = result['allocation_pass']['stages'].values()
        result['tracemalloc_peak_mib'] = max(p.get('traced_peak_bytes', 0) for p in peaks) / MIB
    peaks = result['timing']['stages'].values()
    native = [max(p.get('resource_peak_bytes', 0), p.get('process_peak_bytes', 0)) for p in peaks]
    result['native_peak_mib'] = max(native) / MIB if any(native) else None
    print('Peaks: native={0} MiB; tracemalloc={1} MiB'.format(
        result['native_peak_mib'], result.get('tracemalloc_peak_mib', 'unavailable/skipped')))
    result_path = os.path.join(out_dir, stem + '.json')
    with io.open(result_path, 'w', encoding='utf-8') as handle:
        handle.write(json.dumps(result, ensure_ascii=True, indent=2).decode('ascii')
                     if sys.version_info[0] < 3 else json.dumps(result, ensure_ascii=True, indent=2))
    print('Results: {0}'.format(result_path))
    return 0


if __name__ == '__main__':
    sys.exit(main())
