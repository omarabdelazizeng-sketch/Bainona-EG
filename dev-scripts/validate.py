#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
validate.py -- Pre-commit syntax and structure checker for Bainona-EG.
Run with standard CPython 3 (no Revit needed):
    python dev-scripts/validate.py

Checks production .py files for IronPython 2.7 compatibility issues and
every production pushbutton folder for required files.
"""

import ast
import os
import sys
import re
import xml.etree.ElementTree as ET

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
EXT  = os.path.join(ROOT, 'Bainona-EG.extension')

errors   = []
warnings = []


# =============================================================================
# HELPERS
# =============================================================================

def rel(path):
    return os.path.relpath(path, ROOT)


# Non-production directories — exempt from all production checks.
THIRD_PARTY_DIRS = set()  # none bundled since lib/pychilizer and lib/Samples were removed

def is_third_party(path):
    parts = path.replace('\\', '/').split('/')
    return any(p in THIRD_PARTY_DIRS for p in parts)


def collect_py_files(base):
    for dirpath, _, filenames in os.walk(base):
        # skip backup folders, __pycache__, third-party libs, and _template
        # scaffolds (placeholder syntax used by /new-tool — not real tools)
        parts = dirpath.split(os.sep)
        if any(part.startswith('_clash_backups') or part == '__pycache__'
               or part == '_template'
               or part in THIRD_PARTY_DIRS
               for part in parts):
            continue
        for fname in filenames:
            if fname.endswith('.py'):
                yield os.path.join(dirpath, fname)


def collect_pushbutton_dirs(base):
    for dirpath, dirnames, _ in os.walk(base):
        # skip _template scaffolds (see collect_py_files)
        if '_template' in dirpath.split(os.sep):
            continue
        for d in dirnames:
            if d.endswith(('.pushbutton', '.smartbutton')):
                yield os.path.join(dirpath, d)


# =============================================================================
# CHECK 1 — Python 2.7 syntax (via compile())
# =============================================================================

def check_syntax(path):
    with open(path, 'rb') as fh:
        source = fh.read()
    try:
        compile(source, path, 'exec')
    except SyntaxError as ex:
        # Encoding mismatch (e.g. ascii cookie but UTF-8 bytes) is a warning:
        # IronPython 2.7 is more lenient than CPython 3's compile().
        if ex.lineno == 0 and 'codec' in str(ex):
            warnings.append('{0} encoding mismatch — file declares ascii but contains non-ASCII bytes '
                            '(verify IronPython accepts it): {1}'.format(rel(path), ex.msg))
        else:
            errors.append('{0}:{1} SyntaxError: {2}'.format(rel(path), ex.lineno, ex.msg))


# =============================================================================
# CHECK 2 — f-string detection (IronPython 2.7 does not support them)
# =============================================================================

FSTRING_RE = re.compile(r'\bf["\']')

def check_fstrings(path):
    with open(path, 'r', encoding='utf-8', errors='replace') as fh:
        for lineno, line in enumerate(fh, 1):
            if FSTRING_RE.search(line):
                errors.append('{0}:{1} f-string detected (IronPython 2.7 unsupported): {2}'.format(
                    rel(path), lineno, line.strip()))


# =============================================================================
# CHECK 3 — Bare except (anti-pattern that silently swallows crashes)
# =============================================================================

BARE_EXCEPT_RE = re.compile(r'^\s*except\s*:\s*$')

def check_bare_except(path):
    with open(path, 'r', encoding='utf-8', errors='replace') as fh:
        for lineno, line in enumerate(fh, 1):
            if BARE_EXCEPT_RE.match(line):
                warnings.append('{0}:{1} Bare except: — add logging or re-raise'.format(
                    rel(path), lineno))


# =============================================================================
# CHECK 4 — Missing icon.png per pushbutton
# =============================================================================

def check_icons(pb_dir):
    if not os.path.exists(os.path.join(pb_dir, 'icon.png')):
        warnings.append('{0} missing icon.png'.format(rel(pb_dir)))


# =============================================================================
# CHECK 5 — rpw import (not available in this extension)
# =============================================================================

RPW_RE = re.compile(r'^\s*(import rpw|from rpw)')

def check_rpw(path):
    with open(path, 'r', encoding='utf-8', errors='replace') as fh:
        for lineno, line in enumerate(fh, 1):
            if RPW_RE.match(line):
                errors.append('{0}:{1} rpw import detected — rpw is not available in Bainona-EG'.format(
                    rel(path), lineno))


# =============================================================================
# CHECK 6 — Wildcard imports (obscure names and are hard to review)
# =============================================================================

def check_wildcard_imports(path):
    with open(path, 'r', encoding='utf-8', errors='replace') as fh:
        source = fh.read()
    try:
        tree = ast.parse(source, filename=path)
    except (SyntaxError, ValueError, TypeError):
        # Syntax errors are already reported by check_syntax().
        return

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if any(alias.name == '*' for alias in node.names):
                errors.append('{0}:{1} wildcard import detected — import required names explicitly'.format(
                    rel(path), node.lineno))


# =============================================================================
# CHECK 7 — Unquoted \\n in a pushbutton title (renders verbatim on the ribbon)
# =============================================================================
#
# YAML expands escape sequences in exactly ONE scalar style: double-quoted.
# So these are NOT equivalent:
#
#     title: "View\\nManager"   -> real newline, a proper two-line button label
#     title: 'View\\nManager'   -> literal backslash-n, single quotes do not expand
#     title: View\\nManager     -> literal backslash-n, plain scalar does not expand
#
# Only the last two are bugs. Four shipped buttons use the double-quoted form
# on purpose (RampBuilder, Family Reloader, Views From Levels, View Manager),
# so flagging every \\n would be a false positive on working code.

TITLE_VALUE_RE = re.compile(r'^\s*title\s*:\s*(\S.*?)\s*$')

def check_pushbutton_title(pb_dir):
    bundle_path = os.path.join(pb_dir, 'bundle.yaml')
    if not os.path.isfile(bundle_path):
        return

    with open(bundle_path, 'r', encoding='utf-8', errors='replace') as fh:
        for lineno, line in enumerate(fh, 1):
            match = TITLE_VALUE_RE.match(line)
            if not match:
                continue
            value = match.group(1)
            if '\\n' not in value:
                continue
            # A value opening with " is a double-quoted scalar; YAML expands the
            # escape and the label really does break onto a second line.
            if value.startswith('"'):
                continue
            errors.append(
                '{0}:{1} title has an unquoted \\n — YAML only expands escapes '
                'inside double quotes, so this renders verbatim. Use a plain '
                'space, or double-quote it for a real two-line label.'.format(
                    rel(bundle_path), lineno))


# =============================================================================
# CHECK 8 — Tooltip version vs script version (the one the user actually reads)
# =============================================================================
#
# A tool carries its version twice: in script.py's __doc__ header and in the
# bundle.yaml tooltip. Only the tooltip is ever shown on the ribbon, and it is
# the one forgotten on release -- an audit on 2026-09-21 found six stale ones.
# Panel Load Bridge's was the worst: it still documented the hand-built
# template workflow that v2.0 had removed.
#
# Versioning is OPT-IN. 15 of 40 pushbuttons carry no version in either file
# (the Renamer family), and requiring one everywhere would be
# a policy change, not a check. So:
#
#     both present, differ  -> ERROR    (the actual bug)
#     both present, agree   -> pass
#     only one present      -> WARNING  (nothing to cross-check against)
#     neither present       -> skipped
#
# Comparison is exact. "1.0" and "1.0.0" are reported as a mismatch on purpose:
# these are two strings a human reads in two places, and they should be the
# same string.

# Matches "Version = 1.2", "Version 1.2", "version: 1.2", "Version = v1.2".
# Deliberately requires the WORD "version", so changelog lines of the form
#   - [15.09.2026] v3.3 -- ...
# are not picked up. The FIRST match in each file wins: in both file types the
# version header sits above any Last Updates block.
VERSION_RE = re.compile(r'[Vv]ersion\s*[=:]?\s*v?([0-9]+(?:\.[0-9]+)*)')


def _first_version(path):
    """Return (version, lineno) of the first version string, or (None, None)."""
    if not os.path.isfile(path):
        return None, None
    with open(path, 'r', encoding='utf-8', errors='replace') as fh:
        for lineno, line in enumerate(fh, 1):
            match = VERSION_RE.search(line)
            if match:
                return match.group(1), lineno
    return None, None


def check_version_sync(pb_dir):
    bundle_path = os.path.join(pb_dir, 'bundle.yaml')
    script_path = os.path.join(pb_dir, 'script.py')

    bundle_ver, bundle_line = _first_version(bundle_path)
    script_ver, script_line = _first_version(script_path)

    if bundle_ver is None and script_ver is None:
        return  # unversioned tool -- opt-in, nothing to check

    if bundle_ver is None:
        warnings.append(
            '{0} script.py is version {1} but bundle.yaml carries no version — '
            'the ribbon tooltip cannot be cross-checked'.format(
                rel(script_path), script_ver))
        return

    if script_ver is None:
        warnings.append(
            '{0}:{1} bundle.yaml is version {2} but script.py carries no '
            'version — the tooltip cannot be cross-checked'.format(
                rel(bundle_path), bundle_line, bundle_ver))
        return

    if bundle_ver != script_ver:
        errors.append(
            '{0}:{1} tooltip says version {2} but {3}:{4} says {5} — the '
            'tooltip is what the user reads on the ribbon. Bump both, and if '
            'the release changed the workflow, rewrite the How-To too.'.format(
                rel(bundle_path), bundle_line, bundle_ver,
                rel(script_path), script_line, script_ver))


# =============================================================================
# CHECK 9 - Local Button templates bypass the shared chamfer styles
# =============================================================================

WPF_NS = '{http://schemas.microsoft.com/winfx/2006/xaml/presentation}'
XAML_KEY = '{http://schemas.microsoft.com/winfx/2006/xaml}Key'
BUTTON_TYPE_RE = re.compile(r'(?:^|[:\s])Button(?:Base)?\}?$')


def check_button_templates(path):
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError:
        # The WPF render suite reports XAML parse/load failures.
        return
    for style in root.iter(WPF_NS + 'Style'):
        for template in style.iter(WPF_NS + 'ControlTemplate'):
            target = template.get('TargetType', style.get('TargetType', ''))
            if BUTTON_TYPE_RE.search(target):
                # Text-only hyperlinks do not draw an action-button surface.
                visual_root = next((child for child in template
                                    if '.' not in child.tag.rsplit('}', 1)[-1]), None)
                if visual_root is not None and visual_root.tag == WPF_NS + 'TextBlock':
                    continue
                warnings.append(
                    '{0} defines a local Button ControlTemplate inside Style '
                    '"{1}"; use shared Brand*Button styles for action buttons'.format(
                        rel(path), style.get(XAML_KEY, '(implicit)')))
                return  # One warning per file; text-only links are exempt.


# =============================================================================
# MAIN
# =============================================================================

def main():
    print('Bainona-EG Validator')
    print('Root: {0}'.format(ROOT))
    print('')

    py_files = list(collect_py_files(EXT))
    pb_dirs  = list(collect_pushbutton_dirs(EXT))

    print('Scanning {0} Python files across {1} pushbutton folders...'.format(
        len(py_files), len(pb_dirs)))
    print('')

    for path in py_files:
        check_syntax(path)
        check_fstrings(path)
        check_bare_except(path)
        check_rpw(path)
        check_wildcard_imports(path)

    for pb in pb_dirs:
        check_icons(pb)
        check_pushbutton_title(pb)
        check_version_sync(pb)

    shared_styles = os.path.join(EXT, 'lib', 'OAStyles.xaml')
    for dirpath, _, filenames in os.walk(EXT):
        if is_third_party(dirpath):
            continue
        for filename in sorted(filenames):
            path = os.path.join(dirpath, filename)
            if filename.endswith('.xaml') and path != shared_styles:
                check_button_templates(path)

    # ---- Report
    if errors:
        print('ERRORS ({0}):'.format(len(errors)))
        for e in errors:
            print('  [ERROR] ' + e)
        print('')

    if warnings:
        print('WARNINGS ({0}):'.format(len(warnings)))
        for w in warnings:
            print('  [WARN]  ' + w)
        print('')

    if not errors and not warnings:
        print('All checks passed. Safe to commit.')
    elif not errors:
        print('{0} warning(s). No blocking errors. Review before committing.'.format(len(warnings)))
    else:
        print('{0} error(s) found. Fix before committing.'.format(len(errors)))
        sys.exit(1)


if __name__ == '__main__':
    main()
