# -*- coding: utf-8 -*-
# ramp_standards.py -- Load/save ramp design standards from JSON files.

import os
import json
import shutil

STANDARDS_DIR = os.path.join(os.path.dirname(__file__), 'standards')

# Every length limit in a standard JSON is written in METRES; slopes are
# dimensionless ratios. Limits are converted into the document's display unit
# before anything is compared, so an imperial model is checked properly instead
# of comparing feet against a metre constant.
_UNIT_PER_M = {
    'mm': 1000.0,
    'cm': 100.0,
    'm':  1.0,
    'ft': 1.0 / 0.3048,
    'in': 1.0 / 0.0254,
}

# A segment shallower than this counts as a landing rather than a run.
_LANDING_SLOPE = 0.021


class CheckResult(object):
    """Result of a single compliance check."""
    def __init__(self, name, passed, detail):
        self.name   = name    # 'Slope' / 'Width' / 'Height Rise'
        self.passed = passed  # bool
        self.detail = detail  # human-readable sentence


class RampStandard(object):
    """Parsed ramp design standard. All dimensional limits in metres."""

    def __init__(self, data, file_path):
        self.Name      = data.get('name', 'Unknown')
        self.CodeName  = data.get('code_name', self.Name)
        self.max_slope = float(data.get('max_slope', 1.0 / 12.0))
        self.min_width = float(data.get('min_width', 0.9))
        self.max_rise  = float(data.get('max_rise', 0.75))

        # Optional. Absent means the check is skipped, so standards written
        # before these keys existed keep working unchanged.
        self.max_run_length       = self._opt_float(data, 'max_run_length')
        self.max_transition_slope = self._opt_float(data, 'max_transition_slope')

        self._file_path = file_path

    @staticmethod
    def _opt_float(data, key):
        v = data.get(key)
        if v is None:
            return None
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _in_display(metres, unit_label):
        """A limit written in metres, expressed in the document's unit."""
        return metres * _UNIT_PER_M.get(unit_label, 1.0)

    # =========================================================================
    # SINGLE-SLOPE CHECK  (centreline + width mode)
    # =========================================================================

    def check_ramp(self, total_length, height_diff, width, unit_label='m'):
        """
        total_length, height_diff and width must all be in the document's
        display units. Returns (overall_passed, [CheckResult, ...]).
        """
        results = []
        overall = True

        # Slope (dimensionless ratio)
        slope   = height_diff / total_length if total_length > 1e-6 else 0.0
        ok      = slope <= self.max_slope + 1e-6
        if not ok:
            overall = False
        s_pct   = slope * 100.0
        m_pct   = self.max_slope * 100.0
        s_ratio = '1:{0:.0f}'.format(1.0 / slope) if slope > 1e-6 else 'flat'
        m_ratio = '1:{0:.0f}'.format(1.0 / self.max_slope)
        if ok:
            detail = 'Slope {0:.1f}% ({1}) is within the {2:.1f}% ({3}) maximum.'.format(
                s_pct, s_ratio, m_pct, m_ratio)
        else:
            detail = 'Slope {0:.1f}% ({1}) exceeds the {2:.1f}% ({3}) maximum.'.format(
                s_pct, s_ratio, m_pct, m_ratio)
        results.append(CheckResult('Slope', ok, detail))

        # Width
        min_w = self._in_display(self.min_width, unit_label)
        ok = width >= min_w - 1e-6
        if not ok:
            overall = False
        if ok:
            detail = 'Width {0:.2f} {1} meets the {2:.2f} {1} minimum.'.format(
                width, unit_label, min_w)
        else:
            detail = 'Width {0:.2f} {1} is below the {2:.2f} {1} minimum required.'.format(
                width, unit_label, min_w)
        results.append(CheckResult('Width', ok, detail))

        # Height rise
        max_r = self._in_display(self.max_rise, unit_label)
        ok = height_diff <= max_r + 1e-6
        if not ok:
            overall = False
        if ok:
            detail = 'Height rise {0:.2f} {1} is within the {2:.2f} {1} maximum.'.format(
                height_diff, unit_label, max_r)
        else:
            detail = 'Height rise {0:.2f} {1} exceeds the {2:.2f} {1} maximum.'.format(
                height_diff, unit_label, max_r)
        results.append(CheckResult('Height Rise', ok, detail))

        return overall, results

    # =========================================================================
    # MULTI-SLOPE CHECK  (boundary + slope path mode)
    # =========================================================================

    def check_ramp_profile(self, segments, min_width, height_diff,
                           unit_label='m'):
        """Check a ramp built from several slopes, one segment at a time.

        segments   [(length, slope), ...], length in display units, slope
                   dimensionless.
        min_width  narrowest measured width in display units, or None when it
                   could not be measured.

        Averaging slope over the whole ramp -- which is what check_ramp does --
        hides a steep middle behind shallow transitions, so every segment is
        judged on its own here.
        """
        results = []
        overall = True

        # --- one slope check per segment ---
        m_pct = self.max_slope * 100.0
        m_ratio = ('1:{0:.0f}'.format(1.0 / self.max_slope)
                   if self.max_slope > 1e-6 else 'flat')

        for i, seg in enumerate(segments):
            length, slope = seg
            a = abs(slope)
            ok = a <= self.max_slope + 1e-6
            if not ok:
                overall = False
            s_ratio = '1:{0:.1f}'.format(1.0 / a) if a > 1e-6 else 'flat'
            detail = ('Segment {0} runs {1:.2f} {2} at {3:.1f}% ({4}). '
                      'The maximum is {5:.1f}% ({6}).'.format(
                          i + 1, length, unit_label, a * 100.0, s_ratio,
                          m_pct, m_ratio))
            results.append(CheckResult(
                'Slope - segment {0}'.format(i + 1), ok, detail))

        # --- transition slopes, where the standard sets one ---
        if self.max_transition_slope is not None and len(segments) >= 3:
            limit = self.max_transition_slope
            for label, idx in (('start', 0), ('end', len(segments) - 1)):
                a = abs(segments[idx][1])
                ok = a <= limit + 1e-6
                if not ok:
                    overall = False
                detail = ('The {0} transition is at {1:.1f}%. Transitions '
                          'should be no steeper than {2:.1f}% so a long '
                          'vehicle does not ground out.'.format(
                              label, a * 100.0, limit * 100.0))
                results.append(CheckResult(
                    'Transition - {0}'.format(label), ok, detail))

        # --- narrowest width ---
        if min_width is None:
            overall = False
            results.append(CheckResult(
                'Width', False,
                'Width was not checked because it could not be measured -- '
                'the slope axis does not cross the outline.'))
        else:
            min_w = self._in_display(self.min_width, unit_label)
            ok = min_width >= min_w - 1e-6
            if not ok:
                overall = False
            detail = ('Narrowest measured width is {0:.2f} {1}, against a '
                      '{2:.2f} {1} minimum. Width is sampled across the ramp '
                      'about every metre, so a very short pinch can be '
                      'missed.'.format(min_width, unit_label, min_w))
            results.append(CheckResult('Width (narrowest)', ok, detail))

        # --- total rise ---
        max_r = self._in_display(self.max_rise, unit_label)
        ok = height_diff <= max_r + 1e-6
        if not ok:
            overall = False
        results.append(CheckResult(
            'Height Rise', ok,
            'Total rise {0:.2f} {1} against a {2:.2f} {1} maximum.'.format(
                height_diff, unit_label, max_r)))

        # --- run length between landings, where the standard sets one ---
        if self.max_run_length is not None:
            max_run = self._in_display(self.max_run_length, unit_label)
            longest = 0.0
            current = 0.0
            for seg in segments:
                length, slope = seg
                if abs(slope) < _LANDING_SLOPE:
                    current = 0.0            # a level segment is a landing
                else:
                    current += length
                    if current > longest:
                        longest = current
            ok = longest <= max_run + 1e-6
            if not ok:
                overall = False
            results.append(CheckResult(
                'Run Between Landings', ok,
                'Longest continuous sloped run is {0:.2f} {1}, against a '
                '{2:.2f} {1} maximum before a level landing is needed.'.format(
                    longest, unit_label, max_run)))

        return overall, results

    def __str__(self):
        return self.CodeName


# =============================================================================
# STANDARD FILES
# =============================================================================

_DEFAULTS = [
    {
        'name': 'ECP 201',
        'code_name': 'ECP 201 - Accessibility (Egypt)',
        'max_slope': 0.0833,
        'min_width': 1.5,
        'max_rise':  0.75,
    },
    {
        'name': 'ADA',
        'code_name': 'ADA / ISO 21542 - Accessibility',
        'max_slope': 0.0833,
        'min_width': 0.9,
        'max_rise':  0.76,
    },
    {
        'name': 'BS 8300',
        'code_name': 'BS 8300 - UK Accessibility',
        'max_slope': 0.0667,
        'min_width': 1.5,
        'max_rise':  0.5,
    },
    {
        # Not a code citation -- accessibility limits (1:12) are meaningless for
        # a car ramp, so this is a sane starting point to edit to whatever the
        # project's code or client standard actually says.
        'name': 'Vehicular Generic',
        'code_name': 'Vehicular - generic starting point (edit to suit your code)',
        'max_slope': 0.15,
        'max_transition_slope': 0.075,
        'min_width': 3.0,
        'max_rise':  100.0,
    },
]


def _ensure_standards_dir():
    if not os.path.isdir(STANDARDS_DIR):
        os.makedirs(STANDARDS_DIR)
    _write_default_standards()


def _default_path(std):
    return os.path.join(STANDARDS_DIR, std['name'].replace(' ', '_') + '.json')


def _write_default_standards():
    """Write any default that is not on disk yet.

    Per-file rather than all-or-nothing, so a standard added in a later version
    shows up for people who already have a standards folder.
    """
    for std in _DEFAULTS:
        path = _default_path(std)
        if os.path.exists(path):
            continue
        try:
            f = open(path, 'w')
            try:
                json.dump(std, f, indent=2)
            finally:
                f.close()
        except Exception:
            pass


def get_all_standards():
    _ensure_standards_dir()
    standards = []
    for fname in sorted(os.listdir(STANDARDS_DIR)):
        if not fname.lower().endswith('.json'):
            continue
        fpath = os.path.join(STANDARDS_DIR, fname)
        try:
            with open(fpath, 'r') as f:
                data = json.load(f)
            standards.append(RampStandard(data, fpath))
        except Exception:
            pass
    return standards


def upload_standard(src_file_path):
    _ensure_standards_dir()
    fname = os.path.basename(src_file_path)
    dest  = os.path.join(STANDARDS_DIR, fname)
    shutil.copy2(src_file_path, dest)
