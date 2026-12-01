# -*- coding: utf-8 -*-
"""
bainona.ruler_logic -- Pure logic for 3D Ruler measurement and formatting.

Works in standard Python 2.7, IronPython 2.7, and Python 3.x.
Does not import Revit API or WPF.
"""

from __future__ import division, print_function

import json
import math
import os
import tempfile

try:
    unicode
except NameError:
    unicode = str

UNITS = ('mm', 'cm', 'm', 'ft', 'ft-in')
DEFAULT_DECIMALS = {'mm': 1, 'cm': 2, 'm': 3, 'ft': 2, 'ft-in': 0}
COORDINATE_SYSTEMS = ('internal', 'project', 'shared')

DEFAULT_SETTINGS = {
    'unit': 'mm',
    'decimals': 2,
    'coords': 'internal',
    'pick_mode': 'host',  # 'host' or 'linked'
}


def measure(p1, p2):
    """Compute 3D measurement deltas, distances, slope, and angle.

    Parameters
    ----------
    p1 : tuple of float
        (x, y, z) of the first point in internal feet.
    p2 : tuple of float
        (x, y, z) of the second point in internal feet.

    Returns
    -------
    dict
        Measurement dictionary containing:
        - p1, p2 : normalized 3-tuples
        - dx, dy, dz : deltas (p2 - p1)
        - horizontal : 2D horizontal distance sqrt(dx^2 + dy^2)
        - total : true 3D distance sqrt(dx^2 + dy^2 + dz^2)
        - slope : vertical rise over run percent (abs(dz)/horizontal * 100),
                  or None if horizontal == 0 (vertical line or zero-length pick)
        - slope_signed : signed percent ((dz / horizontal) * 100), or None
        - angle : angle to horizontal plane in degrees (0 to 90),
                  90.0 for vertical line, 0.0 for zero-length
        - is_vertical : bool
        - is_zero : bool
    """
    x1, y1, z1 = float(p1[0]), float(p1[1]), float(p1[2])
    x2, y2, z2 = float(p2[0]), float(p2[1]), float(p2[2])

    dx = x2 - x1
    dy = y2 - y1
    dz = z2 - z1

    horizontal = math.sqrt(dx * dx + dy * dy)
    total = math.sqrt(dx * dx + dy * dy + dz * dz)

    is_zero = (total < 1e-9)
    is_vertical = (not is_zero and horizontal < 1e-9)

    if horizontal < 1e-9:
        slope = None
        slope_signed = None
        angle = 90.0 if not is_zero else 0.0
    else:
        slope = (abs(dz) / horizontal) * 100.0
        slope_signed = (dz / horizontal) * 100.0
        angle = math.degrees(math.atan2(abs(dz), horizontal))

    return {
        'p1': (x1, y1, z1),
        'p2': (x2, y2, z2),
        'dx': dx,
        'dy': dy,
        'dz': dz,
        'horizontal': horizontal,
        'total': total,
        'slope': slope,
        'slope_signed': slope_signed,
        'angle': angle,
        'is_vertical': is_vertical,
        'is_zero': is_zero,
    }


def format_feet_inches(val):
    """Format decimal feet into fractional feet and inches to 1/16\".

    Rounds to nearest 1/16\". Edge cases such as 11 15/16\" rounding up to 12\"
    are carried into feet: e.g. 11.97\" -> 1'-0\".
    """
    if abs(val) < 1e-9:
        return u"0'-0\""

    sign = u"-" if val < -1e-9 else u""
    abs_inches = abs(val) * 12.0
    sixteenths = int(round(abs_inches * 16.0))

    total_inches = sixteenths // 16
    rem_16 = sixteenths % 16

    feet = total_inches // 12
    inches = total_inches % 12

    if rem_16 == 0:
        return u"{0}{1}'-{2}\"".format(sign, feet, inches)

    # Reduce fraction
    num = rem_16
    denom = 16
    while num % 2 == 0 and denom % 2 == 0:
        num //= 2
        denom //= 2

    return u"{0}{1}'-{2} {3}/{4}\"".format(sign, feet, inches, num, denom)


def format_length(val, unit='mm', decimals=2):
    """Format length from internal feet to a chosen unit with specified decimals.

    Parameters
    ----------
    val : float
        Length in internal feet.
    unit : str
        'mm', 'cm', 'm', 'ft', or 'ft-in'.
    decimals : int
        Number of decimal places (ignored for 'ft-in').

    Returns
    -------
    unicode
    """
    u = unicode(unit).lower().strip()
    d = max(0, int(decimals))

    if u == 'mm':
        val_mm = val * 304.8
        return u"{0:.{1}f} mm".format(val_mm, d)
    elif u == 'cm':
        val_cm = val * 30.48
        return u"{0:.{1}f} cm".format(val_cm, d)
    elif u == 'm':
        val_m = val * 0.3048
        return u"{0:.{1}f} m".format(val_m, d)
    elif u == 'ft':
        return u"{0:.{1}f} ft".format(val, d)
    elif u == 'ft-in':
        return format_feet_inches(val)
    else:
        # Default fallback
        return u"{0:.{1}f} mm".format(val * 304.8, d)


def format_slope(slope, decimals=2):
    """Format slope percentage, returning 'N/A' if None."""
    if slope is None:
        return u"N/A"
    d = max(0, int(decimals))
    return u"{0:.{1}f} %".format(slope, d)


def format_angle(angle, decimals=2):
    """Format slope angle in degrees with degree symbol."""
    if angle is None:
        return u"N/A"
    d = max(0, int(decimals))
    return u"{0:.{1}f}\xb0".format(angle, d)


def transform_point(pt, system='internal', base_point=None, transform_fn=None):
    """Translate or transform a point into the requested coordinate system.

    Parameters
    ----------
    pt : tuple of float
        (x, y, z) in internal feet.
    system : str
        'internal', 'project', or 'shared'.
    base_point : tuple of float or None
        Project Base Point location (bx, by, bz) in internal feet for 'project'.
    transform_fn : callable or None
        Transform function (x, y, z) -> (sx, sy, sz) for 'shared'.

    Returns
    -------
    tuple of float
        (tx, ty, tz) in the chosen coordinate system.
    """
    sys_name = unicode(system).lower().strip()
    px, py, pz = float(pt[0]), float(pt[1]), float(pt[2])

    if sys_name == 'internal':
        return (px, py, pz)
    elif sys_name == 'project':
        bx = float(base_point[0]) if base_point else 0.0
        by = float(base_point[1]) if base_point else 0.0
        bz = float(base_point[2]) if base_point else 0.0
        return (px - bx, py - by, pz - bz)
    elif sys_name == 'shared':
        if callable(transform_fn):
            res = transform_fn((px, py, pz))
            return (float(res[0]), float(res[1]), float(res[2]))
        return (px, py, pz)
    else:
        return (px, py, pz)


def format_point(pt, system='internal', base_point=None, transform_fn=None, unit='mm', decimals=2):
    """Return formatted string 'X: ...  Y: ...  Z: ...' for a point."""
    coords = transform_point(pt, system=system, base_point=base_point, transform_fn=transform_fn)
    sx = format_length(coords[0], unit=unit, decimals=decimals)
    sy = format_length(coords[1], unit=unit, decimals=decimals)
    sz = format_length(coords[2], unit=unit, decimals=decimals)
    return u"X: {0}  Y: {1}  Z: {2}".format(sx, sy, sz)


class MeasurementItem(object):
    """Single measurement entry in the session history."""

    def __init__(self, index, data, p1=None, p2=None):
        self.index = index
        self.data = data
        self.p1 = p1 or data.get('p1', (0.0, 0.0, 0.0))
        self.p2 = p2 or data.get('p2', (0.0, 0.0, 0.0))
        self.total = float(data.get('total', 0.0))
        self.horizontal = float(data.get('horizontal', 0.0))
        self.dx = float(data.get('dx', 0.0))
        self.dy = float(data.get('dy', 0.0))
        self.dz = float(data.get('dz', 0.0))
        self.slope = data.get('slope')
        self.angle = float(data.get('angle', 0.0))

    def format_row(self, unit='mm', decimals=2):
        """Return formatted values for a history display row."""
        return {
            'Index': self.index,
            'Total': format_length(self.total, unit, decimals),
            'Horizontal': format_length(self.horizontal, unit, decimals),
            'dZ': format_length(self.dz, unit, decimals),
            'Slope': format_slope(self.slope, decimals),
            'Angle': format_angle(self.angle, decimals),
        }


class SessionHistory(object):
    """Session history model tracking measurements and running totals."""

    def __init__(self):
        self._items = []

    def add(self, data, p1=None, p2=None):
        idx = len(self._items) + 1
        item = MeasurementItem(idx, data, p1=p1, p2=p2)
        self._items.append(item)
        return item

    @property
    def items(self):
        return list(self._items)

    @property
    def total_distance(self):
        return sum(item.total for item in self._items)

    @property
    def count(self):
        return len(self._items)

    def clear(self):
        del self._items[:]


def generate_copy_text(data, unit='mm', decimals=2, system='internal', base_point=None, transform_fn=None):
    """Generate tab-separated copy text block (one line per value)."""
    p1 = data.get('p1', (0.0, 0.0, 0.0))
    p2 = data.get('p2', (0.0, 0.0, 0.0))

    p1_fmt = format_point(p1, system=system, base_point=base_point, transform_fn=transform_fn, unit=unit, decimals=decimals)
    p2_fmt = format_point(p2, system=system, base_point=base_point, transform_fn=transform_fn, unit=unit, decimals=decimals)

    lines = [
        u"Property\tValue",
        u"Total Distance\t{0}".format(format_length(data.get('total', 0.0), unit, decimals)),
        u"dX\t{0}".format(format_length(data.get('dx', 0.0), unit, decimals)),
        u"dY\t{0}".format(format_length(data.get('dy', 0.0), unit, decimals)),
        u"dZ\t{0}".format(format_length(data.get('dz', 0.0), unit, decimals)),
        u"Horizontal Distance\t{0}".format(format_length(data.get('horizontal', 0.0), unit, decimals)),
        u"Slope\t{0}".format(format_slope(data.get('slope'), decimals)),
        u"Slope Angle\t{0}".format(format_angle(data.get('angle'), decimals)),
        u"Coordinate System\t{0}".format(unicode(system).capitalize()),
        u"Point 1\t{0}".format(p1_fmt),
        u"Point 2\t{0}".format(p2_fmt),
    ]
    return u"\n".join(lines)


# =============================================================================
# SETTINGS PERSISTENCE (ATOMIC SAVE / LOAD)
# =============================================================================

def get_settings_path():
    appdata = os.environ.get('APPDATA') or os.path.expanduser('~')
    return os.path.join(appdata, 'Bainona', 'ruler.json')


def _atomic_replace(source, target):
    """Atomically replace target with source, cross-compatible."""
    if hasattr(os, 'replace'):
        os.replace(source, target)
    elif os.name == 'nt':
        try:
            from System.IO import File
            if File.Exists(target):
                File.Replace(source, target, None)
            else:
                os.rename(source, target)
        except Exception:
            if os.path.exists(target):
                os.remove(target)
            os.rename(source, target)
    else:
        if os.path.exists(target):
            os.remove(target)
        os.rename(source, target)


def load_settings():
    """Load settings from %APPDATA%\\Bainona\\ruler.json, falling back to defaults."""
    path = get_settings_path()
    settings = dict(DEFAULT_SETTINGS)
    if not os.path.isfile(path):
        return settings

    try:
        with open(path, 'r') as f:
            data = json.load(f)
            if isinstance(data, dict):
                if data.get('unit') in UNITS:
                    settings['unit'] = data['unit']
                if isinstance(data.get('decimals'), (int, float)):
                    settings['decimals'] = max(0, min(6, int(data['decimals'])))
                if data.get('coords') in COORDINATE_SYSTEMS:
                    settings['coords'] = data['coords']
                if data.get('pick_mode') in ('host', 'linked'):
                    settings['pick_mode'] = data['pick_mode']
    except Exception:
        # Fall back to defaults on any read/parse error
        return dict(DEFAULT_SETTINGS)

    return settings


def save_settings(settings):
    """Save settings atomically to %APPDATA%\\Bainona\\ruler.json."""
    path = get_settings_path()
    folder = os.path.dirname(path)
    if not os.path.isdir(folder):
        try:
            os.makedirs(folder)
        except Exception:
            pass

    clean = dict(DEFAULT_SETTINGS)
    if isinstance(settings, dict):
        if settings.get('unit') in UNITS:
            clean['unit'] = settings['unit']
        if isinstance(settings.get('decimals'), (int, float)):
            clean['decimals'] = max(0, min(6, int(settings['decimals'])))
        if settings.get('coords') in COORDINATE_SYSTEMS:
            clean['coords'] = settings['coords']
        if settings.get('pick_mode') in ('host', 'linked'):
            clean['pick_mode'] = settings['pick_mode']

    tmp_handle, tmp_path = tempfile.mkstemp(prefix='.ruler-', suffix='.tmp', dir=folder)
    try:
        with os.fdopen(tmp_handle, 'w') as f:
            json.dump(clean, f, indent=2)
        _atomic_replace(tmp_path, path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass
