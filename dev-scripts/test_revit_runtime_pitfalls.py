# -*- coding: utf-8 -*-
"""Static checks for crashes that only show up inside Revit (found live 2026-11-22).

Every check here caught a real launch crash that the offline suites missed:
- a name imported from a bainona module that the module does not define
- ListSortDirection imported without the .NET 8 TypeConverter assembly reference
- DB.Element.Name.GetValue in a module that never imports clr (IronPython hides
  CLR-only members there; use Element.Name.__get__)
- a code-built DataGrid column Width set to a bare number (needs DataGridLength)
- DataTable.Rows.Add(values) with a Python list (one cell gets the whole list)
- get_Parameter(make_id(-n)): an ElementId where a BuiltInParameter is required
"""
from __future__ import print_function

import ast
import io
import os
import re
import sys
import warnings

warnings.simplefilter('ignore', SyntaxWarning)  # py2 sources parsed by py3 ast

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'Bainona-EG.extension')
LIB = os.path.join(ROOT, 'lib')

# Older tools that run as pyRevit __main__ scripts (clr is in that scope) or whose
# GetValue fallback has never been hit in years of use. Not changed here; new code
# must use Element.Name.__get__.
LEGACY_GETVALUE = set(os.path.normpath(p) for p in (
    'Bainona.tab/Links.panel/col1.stack/Place Link All Coords.pushbutton/script.py',
    'Bainona.tab/Links.panel/col1.stack/Sync Link Coords.pushbutton/script.py',
    'Bainona.tab/model.panel/col1.stack/Tread Numbers.pushbutton/script.py',
    'Bainona.tab/Sheets.panel/col1.stack/Sheet Studio.pushbutton/script.py',
    'Bainona.tab/Template.panel/col1.stack/Legends.pulldown/Model Type Legend.pushbutton/script.py',
    'lib/bec_rename_engine.py',
    'lib/bainona/links.py',
    'lib/bainona/sheet_data.py',
    'lib/bainona/site_snapshots.py',
    'lib/Samples/ViewsSheets.py',
))


def _py_files():
    for base, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in ('__pycache__', '_template')]
        for f in files:
            if f.endswith('.py'):
                yield os.path.join(base, f)


def _read(path):
    return io.open(path, encoding='utf-8', errors='replace').read()


def _module_names(path):
    """Top-level names a module defines (defs, classes, assignments, imports)."""
    tree = ast.parse(_read(path))
    names = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                for n in ast.walk(t):
                    if isinstance(n, ast.Name):
                        names.add(n.id)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for a in node.names:
                names.add((a.asname or a.name).split('.')[0])
        elif isinstance(node, (ast.If, ast.Try)):
            for sub in ast.walk(node):
                if isinstance(sub, (ast.FunctionDef, ast.ClassDef)):
                    names.add(sub.name)
                elif isinstance(sub, ast.Assign):
                    for t in sub.targets:
                        if isinstance(t, ast.Name):
                            names.add(t.id)
                elif isinstance(sub, (ast.Import, ast.ImportFrom)):
                    for a in sub.names:
                        names.add((a.asname or a.name).split('.')[0])
    return names


def check_bainona_imports():
    problems = []
    cache = {}
    for path in _py_files():
        try:
            tree = ast.parse(_read(path))
        except SyntaxError:
            continue  # validate.py reports syntax errors
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith('bainona.'):
                mod_path = os.path.join(LIB, *node.module.split('.')) + '.py'
                if not os.path.isfile(mod_path):
                    continue
                if mod_path not in cache:
                    cache[mod_path] = _module_names(mod_path)
                for a in node.names:
                    if a.name != '*' and a.name not in cache[mod_path]:
                        problems.append('{0}:{1}: {2} is not defined in {3}'.format(
                            os.path.relpath(path, ROOT), node.lineno, a.name, node.module))
    return problems


def check_text_rules():
    problems = []
    width_re = re.compile(r'^\s*(tick|col|column|c)\w*\.Width\s*=\s*\(?\s*\d')
    for path in _py_files():
        src = _read(path)
        rel = os.path.relpath(path, ROOT)
        if 'from System.ComponentModel import ListSortDirection' in src \
                and 'System.ComponentModel.TypeConverter' not in src:
            problems.append(rel + ': ListSortDirection needs the System.ComponentModel.TypeConverter reference (.NET 8)')
        if rel not in LEGACY_GETVALUE and re.search(r'Element\.Name\.GetValue\(', src) and not re.search(r'^\s*import clr\b|^\s*from clr\b', src, re.M):
            problems.append(rel + ': Element.Name.GetValue in a module without import clr; use Element.Name.__get__')
        if re.search(r'DataGrid(Text|Template|CheckBox)Column\(\)', src):
            for i, line in enumerate(src.splitlines(), 1):
                if width_re.match(line):
                    problems.append('{0}:{1}: DataGrid column Width needs DataGridLength(...)'.format(rel, i))
        if re.search(r'get_Parameter\(\s*make_id\(', src):
            problems.append(rel + ': get_Parameter(make_id(...)) passes an ElementId; use DB.BuiltInParameter.X')
        for m in re.finditer(r'\.Rows\.Add\((values|row_values|vals|cells)\)', src):
            problems.append('{0}: DataTable.Rows.Add({1}) passes a list as ONE cell; unpack with *'.format(rel, m.group(1)))
    return problems


def main():
    problems = check_bainona_imports() + check_text_rules()
    for p in problems:
        print('FAIL ' + p)
    print('{0} runtime pitfall(s)'.format(len(problems)))
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
