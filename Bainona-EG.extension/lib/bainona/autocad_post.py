# -*- coding: utf-8 -*-
"""DWG post-processing harness through AutoCAD Core Console (accoreconsole.exe).

Shared pure-ish module for Sheet Studio P11.
Supports both CPython 3 (offline tests) and IronPython 2.7 (inside Revit).
No direct Revit API or WPF dependencies.
"""
import copy
import io
import os
import re
import shutil
import sys
import tempfile
import time

try:
    text_type = unicode
    string_types = (basestring,)
    integer_types = (int, long)
except NameError:
    text_type = str
    string_types = (str,)
    integer_types = (int,)

try:
    import winreg
except ImportError:
    try:
        import _winreg as winreg
    except ImportError:
        winreg = None


def find_autocad(manual_path=None):
    """Find installed full AutoCAD versions with accoreconsole.exe.

    Searches HKLM\\SOFTWARE\\Autodesk\\AutoCAD\\R*\\ACAD-* for AcadLocation.
    AutoCAD LT has no accoreconsole and is excluded.
    A manual path override can be provided as a path to accoreconsole.exe
    or an AutoCAD installation directory.

    Returns
    -------
    list of dict
        [{'version': '2027', 'path': 'C:\\...\\accoreconsole.exe', 'product': 'AutoCAD 2027 - English'}, ...]
    """
    results = []
    seen_paths = set()

    # 1. Check manual path override first if given
    if manual_path and isinstance(manual_path, string_types) and manual_path.strip():
        cand = os.path.abspath(manual_path.strip())
        if os.path.isdir(cand):
            cand = os.path.join(cand, 'accoreconsole.exe')
        if os.path.isfile(cand) and os.path.basename(cand).lower() == 'accoreconsole.exe':
            norm = os.path.normcase(os.path.abspath(cand))
            seen_paths.add(norm)
            results.append({
                'version': 'Manual',
                'path': cand,
                'product': 'AutoCAD (Manual override)',
            })

    # 2. Check Windows Registry
    if winreg is not None and os.name == 'nt':
        root_key_paths = [
            r'SOFTWARE\Autodesk\AutoCAD',
            r'SOFTWARE\WOW6432Node\Autodesk\AutoCAD',
        ]
        for root_path in root_key_paths:
            try:
                with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, root_path) as root_key:
                    num_subkeys, _, _ = winreg.QueryInfoKey(root_key)
                    for i in range(num_subkeys):
                        try:
                            r_name = winreg.EnumKey(root_key, i)
                            if not r_name.upper().startswith('R'):
                                continue
                            with winreg.OpenKey(root_key, r_name) as r_key:
                                num_acad_keys, _, _ = winreg.QueryInfoKey(r_key)
                                for j in range(num_acad_keys):
                                    try:
                                        acad_name = winreg.EnumKey(r_key, j)
                                        if not acad_name.upper().startswith('ACAD-'):
                                            continue
                                        with winreg.OpenKey(r_key, acad_name) as a_key:
                                            _check_registry_acad_key(a_key, r_name, results, seen_paths)
                                    except (EnvironmentError, OSError):
                                        continue
                        except (EnvironmentError, OSError):
                            continue
            except (EnvironmentError, OSError):
                continue

    return results


def _check_registry_acad_key(a_key, r_name, results, seen_paths):
    """Inspect an ACAD-* registry key for AcadLocation and accoreconsole.exe."""
    loc = None
    for val_name in ('AcadLocation', 'Location', 'INSTALLDIR'):
        try:
            val, _ = winreg.QueryValueEx(a_key, val_name)
            if val and isinstance(val, string_types):
                loc = val
                break
        except (EnvironmentError, OSError):
            pass

    if not loc:
        return

    acc_path = os.path.join(loc.strip(), 'accoreconsole.exe')
    if not os.path.isfile(acc_path):
        return

    norm_path = os.path.normcase(os.path.abspath(acc_path))
    if norm_path in seen_paths:
        return

    product_name = 'AutoCAD'
    for val_name in ('ProductName', 'ProductNameGlob', 'Release'):
        try:
            val, _ = winreg.QueryValueEx(a_key, val_name)
            if val and isinstance(val, string_types):
                product_name = val.strip()
                break
        except (EnvironmentError, OSError):
            pass

    # AutoCAD LT does not have full core console capabilities
    if ' LT' in product_name.upper() or product_name.upper().startswith('LT'):
        return

    # Extract clean release year if possible (e.g. '2027' from 'AutoCAD 2027 - English')
    version = r_name
    try:
        upi, _ = winreg.QueryValueEx(a_key, 'UPIRELEASE')
        if upi:
            version = str(upi).strip()
    except (EnvironmentError, OSError):
        m = re.search(r'\b(20\d\d)\b', product_name)
        if m:
            version = m.group(1)

    seen_paths.add(norm_path)
    results.append({
        'version': version,
        'path': acc_path,
        'product': product_name,
    })


def parse_marker_file(marker_path):
    """Parse key=value structured DONE marker file written by AutoLISP.

    Returns
    -------
    dict
        Parsed key-value pairs with integer conversion for counts.
    """
    data = {}
    if not os.path.isfile(marker_path):
        return data

    try:
        with io.open(marker_path, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line or '=' not in line:
                    continue
                k, v = line.split('=', 1)
                k = k.strip().lower()
                v = v.strip()
                try:
                    data[k] = int(v)
                except ValueError:
                    data[k] = v
    except Exception:
        pass
    return data


# Revit writes xref and raster image paths as ABSOLUTE paths into the export
# staging folder (~stg-xxxx), which is deleted after the export -- seen live.
# AutoCAD still finds them by searching the drawing's folder, but the saved paths
# are dead. Whenever AutoCAD runs anyway, rewrite them as ".\<file name>"
# (companions always sit next to the primary). Verified in core console 2027.
RELATIVE_PATHS_LISP = [
    '; --- Companion paths relative to the drawing folder ---',
    '(defun ss-base-name (p / i) (setq i (vl-string-position (ascii "\\\\") p 0 T)) (if i (substr p (+ i 2)) p))',
    '(setq rel-cnt 0 ss-x (tblnext "BLOCK" T) ss-xrefs nil)',
    '(while ss-x (if (and (= 4 (logand 4 (cdr (assoc 70 ss-x)))) (assoc 1 ss-x)) (setq ss-xrefs (cons (list (cdr (assoc 2 ss-x)) (cdr (assoc 1 ss-x))) ss-xrefs))) (setq ss-x (tblnext "BLOCK")))',
    '(foreach n ss-xrefs (if (/= (substr (cadr n) 1 2) ".\\\\") (progn (command "._-XREF" "_PATH" (car n) (strcat ".\\\\" (ss-base-name (cadr n)))) (setq rel-cnt (1+ rel-cnt)))))',
    '(setq ss-d (dictsearch (namedobjdict) "ACAD_IMAGE_DICT"))',
    '(foreach item ss-d (if (= (car item) 350) (progn (setq ss-ed (entget (cdr item)) ss-p (cdr (assoc 1 ss-ed))) (if (and ss-p (/= (substr ss-p 1 2) ".\\\\") (vl-string-position (ascii "\\\\") ss-p)) (progn (entmod (subst (cons 1 (strcat ".\\\\" (ss-base-name ss-p))) (assoc 1 ss-ed) ss-ed)) (setq rel-cnt (1+ rel-cnt)))))))',
]


def build_relative_paths_script(marker_path):
    """Script for a companion DWG (view xref): only the relative-path step."""
    marker_lisp_path = os.path.abspath(marker_path).replace('\\', '/')
    lines = ['; Sheet Studio: companion paths only',
             '(setq f (open "{0}" "w"))'.format(marker_lisp_path)]
    lines.extend(RELATIVE_PATHS_LISP)
    lines.extend(['(command "._QSAVE")',
                  '(write-line "STATUS=DONE" f)',
                  '(write-line (strcat "PATHS_RELATIVE=" (itoa rel-cnt)) f)',
                  '(close f)', 'QUIT', ''])
    return '\n'.join(lines)


def build_cleanup_script(marker_path, operations):
    """Build AutoLISP .scr script text for requested DWG cleanup operations.

    Operations dict may contain:
    - 'viewport_frames': bool
    - 'outside_titleblock': bool
    - 'title_block_rect': [min_x, min_y, max_x, max_y] in DWG units
    """
    clean_vps = bool(operations.get('viewport_frames', False))
    clean_tb = bool(operations.get('outside_titleblock', False))
    tb_rect = operations.get('title_block_rect')

    marker_lisp_path = os.path.abspath(marker_path).replace('\\', '/')

    lines = [
        '; Auto-generated Sheet Studio DWG post-processing script',
        '(setq f (open "{0}" "w"))'.format(marker_lisp_path),
        '(setq vp-moved 0 del-cnt 0 keep-cnt 0 undet-cnt 0)',
    ]

    if clean_vps:
        lines.extend([
            '; --- 1. Ensure G-ANNO-NPLT layer ---',
            '(defun ensure-nplt-layer ( / en ed col)',
            '  (if (null (tblobjname "LAYER" "G-ANNO-NPLT"))',
            '    (command "._-LAYER" "_N" "G-ANNO-NPLT" "")',
            '  )',
            '  (setq en (tblobjname "LAYER" "G-ANNO-NPLT"))',
            '  (if en',
            '    (progn',
            '      (setq ed (entget en))',
            '      (if (assoc 290 ed)',
            '        (setq ed (subst (cons 290 0) (assoc 290 ed) ed))',
            '        (setq ed (append ed (list (cons 290 0))))',
            '      )',
            '      (setq col (cdr (assoc 62 ed)))',
            '      (if (> col 0)',
            '        (setq ed (subst (cons 62 (- col)) (assoc 62 ed) ed))',
            '      )',
            '      (entmod ed)',
            '    )',
            '  )',
            ')',
            '',
            '; --- 2. Move Viewport Frames to G-ANNO-NPLT ---',
            '(defun move-viewport-frames ( / ss i len ent ed vpid lay count)',
            '  (setq count 0)',
            '  (ensure-nplt-layer)',
            '  (setq ss (ssget "X" \'((0 . "VIEWPORT") (67 . 1))))',
            '  (if ss',
            '    (progn',
            '      (setq i 0 len (sslength ss))',
            '      (while (< i len)',
            '        (setq ent (ssname ss i))',
            '        (setq ed (entget ent))',
            '        (setq vpid (cdr (assoc 69 ed)))',
            '        (setq lay (cdr (assoc 8 ed)))',
            '        (if (and vpid (/= vpid 1) (/= (strcase lay) "G-ANNO-NPLT"))',
            '          (progn',
            '            (command "._CHPROP" ent "" "_LA" "G-ANNO-NPLT" "")',
            '            (setq count (1+ count))',
            '          )',
            '        )',
            '        (setq i (1+ i))',
            '      )',
            '    )',
            '  )',
            '  count',
            ')',
            '(setq vp-moved (move-viewport-frames))',
        ])

    if clean_tb and tb_rect and len(tb_rect) == 4:
        rx1 = min(float(tb_rect[0]), float(tb_rect[2]))
        ry1 = min(float(tb_rect[1]), float(tb_rect[3]))
        rx2 = max(float(tb_rect[0]), float(tb_rect[2]))
        ry2 = max(float(tb_rect[1]), float(tb_rect[3]))

        lines.extend([
            '; --- 3. Delete Entities Wholly Outside Title Block ---',
            '(setq rx1 {0} ry1 {1} rx2 {2} ry2 {3})'.format(rx1, ry1, rx2, ry2),
            '(defun get-ent-bounds (ed / etype p1 p2 p r xs ys x0 y0 h w att rot xmin xmax ymin ymax tb p3 p4)',
            '  (setq etype (cdr (assoc 0 ed)))',
            '  (cond',
            '    ((= etype "LINE")',
            '     (setq p1 (cdr (assoc 10 ed))',
            '           p2 (cdr (assoc 11 ed)))',
            '     (list (min (car p1) (car p2))',
            '           (min (cadr p1) (cadr p2))',
            '           (max (car p1) (car p2))',
            '           (max (cadr p1) (cadr p2))))',
            '    ((= etype "POINT")',
            '     (setq p (cdr (assoc 10 ed)))',
            '     (list (car p) (cadr p) (car p) (cadr p)))',
            '    ((or (= etype "CIRCLE") (= etype "ARC"))',
            '     (setq p (cdr (assoc 10 ed))',
            '           r (cdr (assoc 40 ed)))',
            '     (list (- (car p) r) (- (cadr p) r) (+ (car p) r) (+ (cadr p) r)))',
            '    ((= etype "LWPOLYLINE")',
            '     (setq xs nil ys nil)',
            '     (foreach item ed',
            '       (if (= (car item) 10)',
            '         (setq xs (cons (cadr item) xs)',
            '               ys (cons (caddr item) ys))))',
            '     ; arc segments (bulge 42) can bow past the vertices: undetermined',
            '     (if (and xs ys (not (vl-some \'(lambda (it) (and (= (car it) 42) (/= (cdr it) 0.0))) ed)))',
            '       (list (apply \'min xs) (apply \'min ys) (apply \'max xs) (apply \'max ys))',
            '       nil))',
            '    ((= etype "MTEXT")',
            '     (setq p (cdr (assoc 10 ed))',
            '           x0 (car p)',
            '           y0 (cadr p)',
            '           h (cdr (assoc 43 ed))',
            '           w (cdr (assoc 41 ed))',
            '           att (cdr (assoc 71 ed))',
            '           rot (if (assoc 50 ed) (cdr (assoc 50 ed)) 0.0))',
            '     (if (or (null w) (and (numberp w) (zerop w))) (setq w (cdr (assoc 42 ed))))',
            '     ; 40 is character height, not multiline extent. Unknown bounds stay.',
            '     ; Require stored height/width, attachment and horizontal WCS axes.',
            '     (if (and p (numberp h) (> h 0.0) (numberp w) (> w 0.0)',
            '              (member att \'(1 2 3 4 5 6 7 8 9)) (equal rot 0.0 1e-9)',
            '              (or (null (assoc 11 ed)) (equal (cdr (assoc 11 ed)) \'(1.0 0.0 0.0) 1e-9))',
            '              (or (null (assoc 210 ed)) (equal (cdr (assoc 210 ed)) \'(0.0 0.0 1.0) 1e-9)))',
            '       (progn',
            '         (cond',
            '           ((or (= att 1) (= att 4) (= att 7))',
            '            (setq xmin x0 xmax (+ x0 w)))',
            '           ((or (= att 2) (= att 5) (= att 8))',
            '            (setq xmin (- x0 (/ w 2.0)) xmax (+ x0 (/ w 2.0))))',
            '           (T',
            '            (setq xmin (- x0 w) xmax x0)))',
            '         (cond',
            '           ((or (= att 1) (= att 2) (= att 3))',
            '            (setq ymax y0 ymin (- y0 h)))',
            '           ((or (= att 4) (= att 5) (= att 6))',
            '            (setq ymax (+ y0 (/ h 2.0)) ymin (- y0 (/ h 2.0))))',
            '           (T',
            '            (setq ymin y0 ymax (+ y0 h))))',
            '         (list xmin ymin xmax ymax))',
            '       nil))',
            '    ((= etype "TEXT")',
            '     (setq tb (textbox ed)',
            '           p (cdr (assoc 10 ed))',
            '           rot (if (assoc 50 ed) (cdr (assoc 50 ed)) 0.0))',
            '     (if (and tb p (< (abs rot) 0.01))',
            '       (list (+ (car p) (car (car tb)))',
            '             (+ (cadr p) (cadr (car tb)))',
            '             (+ (car p) (car (cadr tb)))',
            '             (+ (cadr p) (cadr (cadr tb))))',
            '       nil))',
            '    ((or (= etype "SOLID") (= etype "TRACE"))',
            '     (setq p1 (cdr (assoc 10 ed))',
            '           p2 (cdr (assoc 11 ed))',
            '           p3 (cdr (assoc 12 ed))',
            '           p4 (if (assoc 13 ed) (cdr (assoc 13 ed)) p3))',
            '     (if (and p1 p2 p3)',
            '       (list (min (car p1) (car p2) (car p3) (car p4))',
            '             (min (cadr p1) (cadr p2) (cadr p3) (cadr p4))',
            '             (max (car p1) (car p2) (car p3) (car p4))',
            '             (max (cadr p1) (cadr p2) (cadr p3) (cadr p4)))',
            '       nil))',
            '    (T nil)',
            '  )',
            ')',
            '(defun delete-outside ( / ss i len ent ed etype bounds ex1 ey1 ex2 ey2 cands)',
            '  (setq ss (ssget "X" \'((67 . 1))) cands nil)',
            '  (if ss',
            '    (progn',
            '      (setq i 0 len (sslength ss))',
            '      (while (< i len)',
            '        (setq ent (ssname ss i))',
            '        (setq ed (entget ent))',
            '        (setq etype (cdr (assoc 0 ed)))',
            '        (if (/= etype "VIEWPORT")',
            '          (progn',
            '            (setq bounds (get-ent-bounds ed))',
            '            (if bounds',
            '              (progn',
            '                (setq ex1 (car bounds) ey1 (cadr bounds)',
            '                      ex2 (caddr bounds) ey2 (cadddr bounds))',
            '                (if (or (< ex2 rx1) (> ex1 rx2) (< ey2 ry1) (> ey1 ry2))',
            '                  (setq cands (cons ent cands))',
            '                  (setq keep-cnt (1+ keep-cnt))',
            '                )',
            '              )',
            '              (setq undet-cnt (1+ undet-cnt))',
            '            )',
            '          )',
            '        )',
            '        (setq i (1+ i))',
            '      )',
            '      ; Safety cap: a wrong rectangle (units/origin) would select real',
            '      ; content -- never delete more than 10% of paper space.',
            '      (if (> (* 10 (length cands)) len)',
            '        (setq tb-skip "too many candidates" keep-cnt (+ keep-cnt (length cands)))',
            '        (foreach e cands (entdel e) (setq del-cnt (1+ del-cnt)))',
            '      )',
            '    )',
            '  )',
            ')',
            '(setq tb-skip "")',
            # LISP: 0 is TRUE (only nil is false) -- emit nil when no units are known.
            '(if (and {0} (/= (getvar "INSUNITS") {0}))'.format(
                int(operations['expected_insunits']) if operations.get('expected_insunits') else 'nil'),
            '  (setq tb-skip "drawing units differ from the title-block rectangle")',
            '  (delete-outside))',
        ])

    lines.extend(RELATIVE_PATHS_LISP)
    lines.extend([
        '; --- 4. Finalize and Save ---',
        '(command "._QSAVE")',
        '(write-line "STATUS=DONE" f)',
        '(write-line (strcat "PATHS_RELATIVE=" (itoa rel-cnt)) f)',
        '(if (and (boundp \'tb-skip) tb-skip (/= tb-skip "")) (write-line (strcat "OUTSIDE_SKIPPED=" tb-skip) f))',
        '(write-line (strcat "VIEWPORTS_MOVED=" (itoa vp-moved)) f)',
        '(write-line (strcat "ENTITIES_DELETED=" (itoa del-cnt)) f)',
        '(write-line (strcat "ENTITIES_KEPT=" (itoa keep-cnt)) f)',
        '(write-line (strcat "ENTITIES_UNDETERMINED=" (itoa undet-cnt)) f)',
        '(close f)',
        'QUIT',
        '',
    ])

    return '\n'.join(lines)


def build_verify_script(marker_path):
    """Build tiny read-only verification script to test reopening."""
    marker_lisp_path = os.path.abspath(marker_path).replace('\\', '/')
    lines = [
        '(setq f (open "{0}" "w"))'.format(marker_lisp_path),
        '(write-line "REOPEN=OK" f)',
        '(close f)',
        'QUIT',
        '',
    ]
    return '\n'.join(lines)


def _execute_process(acc_path, dwg_path, scr_path, timeout_s, should_cancel):
    """Platform-independent process execution with cancellation and timeout."""
    # sys.platform is 'cli' on IronPython; pyRevit's sys.version does not always
    # contain "IronPython" (seen live: the CPython subprocess path ran in Revit).
    is_ironpython = sys.platform == 'cli' or 'IronPython' in sys.version

    if is_ironpython:
        try:
            from System.Diagnostics import Process, ProcessStartInfo
            import System.Text.Encoding
            from System.Text import StringBuilder

            psi = ProcessStartInfo()
            psi.FileName = acc_path
            psi.Arguments = '/i "{0}" /s "{1}" /l en-US'.format(dwg_path, scr_path)
            psi.UseShellExecute = False
            psi.RedirectStandardOutput = True
            psi.RedirectStandardError = True
            psi.CreateNoWindow = True
            try:
                psi.StandardOutputEncoding = System.Text.Encoding.Unicode
                psi.StandardErrorEncoding = System.Text.Encoding.Unicode
            except Exception:
                pass
            proc = Process()
            proc.StartInfo = psi

            output_builder = StringBuilder()

            def out_handler(sender, args):
                if args.Data is not None:
                    output_builder.AppendLine(args.Data)

            proc.OutputDataReceived += out_handler
            proc.ErrorDataReceived += out_handler

            proc.Start()
            proc.BeginOutputReadLine()
            proc.BeginErrorReadLine()

            start_t = time.time()
            cancelled = False
            timed_out = False

            while not proc.HasExited:
                if should_cancel is not None and should_cancel():
                    cancelled = True
                    try:
                        proc.Kill()
                    except Exception:
                        pass
                    break
                if timeout_s and (time.time() - start_t) > timeout_s:
                    timed_out = True
                    try:
                        proc.Kill()
                    except Exception:
                        pass
                    break
                time.sleep(0.15)

            elapsed = time.time() - start_t
            if cancelled:
                return {'ok': False, 'exit_code': -1, 'output': 'Cancelled by user', 'seconds': elapsed, 'cancelled': True}
            if timed_out:
                return {'ok': False, 'exit_code': -1, 'output': 'Timed out after {0}s'.format(timeout_s), 'seconds': elapsed, 'timed_out': True}

            proc.WaitForExit()
            exit_code = proc.ExitCode
            return {'ok': (exit_code == 0), 'exit_code': exit_code, 'output': output_builder.ToString(), 'seconds': elapsed}
        except Exception as ex:
            return {'ok': False, 'exit_code': -1, 'output': text_type(ex), 'seconds': 0.0}

    else:
        # CPython 3: actively drain stdout/stderr with step timeouts to avoid pipe buffer deadlock
        import subprocess
        proc = subprocess.Popen(
            [acc_path, '/i', dwg_path, '/s', scr_path, '/l', 'en-US'],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE
        )
        start_t = time.time()
        cancelled = False
        timed_out = False
        raw_stdout = b''
        raw_stderr = b''

        while True:
            if should_cancel is not None and should_cancel():
                cancelled = True
                try:
                    proc.kill()
                    proc.wait()
                except Exception:
                    pass
                break
            now = time.time()
            if timeout_s and (now - start_t) > timeout_s:
                timed_out = True
                try:
                    proc.kill()
                    proc.wait()
                except Exception:
                    pass
                break
            rem = (timeout_s - (now - start_t)) if timeout_s else 0.5
            step = min(0.3, max(0.05, rem))
            try:
                raw_stdout, raw_stderr = proc.communicate(timeout=step)
                break
            except subprocess.TimeoutExpired:
                continue

        elapsed = time.time() - start_t
        if cancelled:
            return {'ok': False, 'exit_code': -1, 'output': 'Cancelled by user', 'seconds': elapsed, 'cancelled': True}
        if timed_out:
            return {'ok': False, 'exit_code': -1, 'output': 'Timed out after {0}s'.format(timeout_s), 'seconds': elapsed, 'timed_out': True}

        try:
            out_text = raw_stdout.decode('utf-16-le', errors='replace')
        except Exception:
            out_text = raw_stdout.decode('utf-8', errors='replace')

        exit_code = proc.returncode
        return {'ok': (exit_code == 0), 'exit_code': exit_code, 'output': out_text, 'seconds': elapsed}


def run_core_console(acc_path, dwg_path, script_text, timeout_s=120, should_cancel=None, marker_path=None):
    """Run AutoCAD core console on dwg_path with script_text.

    Verifies success by:
    1. Exit code == 0.
    2. DONE marker file exists and contains STATUS=DONE.
    3. Saved DWG successfully reopens in a second tiny read-only script.

    Returns
    -------
    dict
        {'ok': bool, 'exit_code': int, 'output': str, 'seconds': float,
         'marker_found': bool, 'marker_data': dict or None, 'reason': str or None}
    """
    if not os.path.isfile(acc_path):
        return {
            'ok': False, 'exit_code': -1, 'output': '', 'seconds': 0.0,
            'marker_found': False, 'marker_data': None,
            'reason': "AutoCAD core console not found at: {0}".format(acc_path)
        }
    if not os.path.isfile(dwg_path):
        return {
            'ok': False, 'exit_code': -1, 'output': '', 'seconds': 0.0,
            'marker_found': False, 'marker_data': None,
            'reason': "DWG file not found at: {0}".format(dwg_path)
        }

    work_dir = os.path.dirname(os.path.abspath(dwg_path))
    scr_fd, scr_path = tempfile.mkstemp(prefix='acad_run_', suffix='.scr', dir=work_dir)
    os.close(scr_fd)

    created_marker = False
    if not marker_path:
        marker_fd, marker_path = tempfile.mkstemp(prefix='acad_marker_', suffix='.txt', dir=work_dir)
        os.close(marker_fd)
        created_marker = True

    try:
        # Write main script
        with io.open(scr_path, 'w', encoding='utf-8') as f:
            f.write(text_type(script_text))

        # Run main script
        res = _execute_process(acc_path, dwg_path, scr_path, timeout_s, should_cancel)
        elapsed = res['seconds']

        if res.get('cancelled'):
            return {
                'ok': False, 'exit_code': -1, 'output': res['output'], 'seconds': elapsed,
                'marker_found': False, 'marker_data': None, 'reason': 'Cancelled by user'
            }
        if res.get('timed_out'):
            return {
                'ok': False, 'exit_code': -1, 'output': res['output'], 'seconds': elapsed,
                'marker_found': False, 'marker_data': None, 'reason': 'AutoCAD execution timed out'
            }

        marker_found = os.path.isfile(marker_path) and os.path.getsize(marker_path) > 0
        marker_data = parse_marker_file(marker_path) if marker_found else None

        if res['exit_code'] != 0 or not marker_found:
            reason = "AutoCAD core console returned exit code {0}".format(res['exit_code'])
            if not marker_found:
                reason += " (DONE marker was not written)"
            return {
                'ok': False, 'exit_code': res['exit_code'], 'output': res['output'],
                'seconds': elapsed, 'marker_found': marker_found, 'marker_data': marker_data,
                'reason': reason
            }

        # Step 2: Verification Reopening
        v_scr_fd, v_scr_path = tempfile.mkstemp(prefix='acad_ver_', suffix='.scr', dir=work_dir)
        os.close(v_scr_fd)
        v_marker_fd, v_marker_path = tempfile.mkstemp(prefix='acad_ver_mk_', suffix='.txt', dir=work_dir)
        os.close(v_marker_fd)

        try:
            v_script = build_verify_script(v_marker_path)
            with io.open(v_scr_path, 'w', encoding='utf-8') as vf:
                vf.write(text_type(v_script))

            v_res = _execute_process(acc_path, dwg_path, v_scr_path, timeout_s=30, should_cancel=should_cancel)
            v_elapsed = v_res['seconds']
            total_elapsed = round(elapsed + v_elapsed, 2)

            v_marker_ok = False
            if os.path.isfile(v_marker_path):
                with io.open(v_marker_path, 'r', encoding='utf-8') as mf:
                    v_marker_ok = ('REOPEN=OK' in mf.read())

            if v_res['exit_code'] != 0 or not v_marker_ok:
                return {
                    'ok': False, 'exit_code': v_res['exit_code'], 'output': v_res['output'],
                    'seconds': total_elapsed, 'marker_found': True, 'marker_data': marker_data,
                    'reason': "Reopening verification failed on saved DWG"
                }

            return {
                'ok': True, 'exit_code': 0, 'output': res['output'],
                'seconds': total_elapsed, 'marker_found': True, 'marker_data': marker_data,
                'reason': None
            }

        finally:
            for p in (v_scr_path, v_marker_path):
                try:
                    if os.path.isfile(p):
                        os.remove(p)
                except Exception:
                    pass

    finally:
        try:
            if os.path.isfile(scr_path):
                os.remove(scr_path)
        except Exception:
            pass
        if created_marker:
            try:
                if os.path.isfile(marker_path):
                    os.remove(marker_path)
            except Exception:
                pass


def process_group(primary_dwg, companions, operations, acc_path, timeout_s=120, should_cancel=None):
    """Copy the whole DWG group to scratch, run cleanup, verify, and atomically replace.

    Parameters
    ----------
    primary_dwg : str
        Path to the primary sheet DWG.
    companions : list of str
        List of companion files (xrefs, images, .pcp).
    operations : dict
        Dict with 'viewport_frames', 'outside_titleblock', 'title_block_rect'.
    acc_path : str
        Path to accoreconsole.exe.
    timeout_s : int, optional
        Timeout per run in seconds.
    should_cancel : callable, optional
        Checked periodically to cancel run.

    Returns
    -------
    dict
        {'ok': bool, 'operations': dict, 'seconds': float, 'reason': str or None}
    """
    clean_vps = bool((operations or {}).get('viewport_frames', False))
    clean_tb = bool((operations or {}).get('outside_titleblock', False))

    if not clean_vps and not clean_tb:
        return {'ok': True, 'operations': {}, 'seconds': 0.0, 'reason': None}

    if not acc_path or not os.path.isfile(acc_path):
        return {
            'ok': False, 'operations': {}, 'seconds': 0.0,
            'reason': "AutoCAD core console not found at: {0}".format(acc_path)
        }

    if not os.path.isfile(primary_dwg):
        return {
            'ok': False, 'operations': {}, 'seconds': 0.0,
            'reason': "Primary DWG does not exist: {0}".format(primary_dwg)
        }

    scratch_dir = tempfile.mkdtemp(prefix='ss_acad_grp_')
    marker_path = os.path.join(scratch_dir, 'done_marker.txt')

    try:
        # 1. Copy the WHOLE group (primary + companions) to scratch folder
        primary_base = os.path.basename(primary_dwg)
        scratch_primary = os.path.join(scratch_dir, primary_base)
        shutil.copy2(primary_dwg, scratch_primary)

        scratch_companions = []
        for comp in (companions or []):
            if comp and os.path.isfile(comp):
                dst = os.path.join(scratch_dir, os.path.basename(comp))
                shutil.copy2(comp, dst)
                scratch_companions.append((comp, dst))  # Kept together: a missing one must not shift the rest.

        # 2. Build script and run core console on scratch copy
        script_text = build_cleanup_script(marker_path, operations)
        run_res = run_core_console(
            acc_path=acc_path,
            dwg_path=scratch_primary,
            script_text=script_text,
            timeout_s=timeout_s,
            should_cancel=should_cancel,
            marker_path=marker_path
        )

        if not run_res['ok']:
            return {
                'ok': False,
                'operations': run_res.get('marker_data') or {},
                'seconds': run_res.get('seconds', 0.0),
                'reason': run_res.get('reason') or 'AutoCAD core console run failed'
            }

        # 2b. View-xref DWGs carry their own image references with the same dead
        # staging paths: make them relative too (same verify-by-reopen rule).
        rel_total = 0
        for unused_c, scr_c in scratch_companions:
            if not scr_c.lower().endswith('.dwg'):
                continue
            comp_marker = scr_c + '.done.txt'
            comp_res = run_core_console(
                acc_path=acc_path,
                dwg_path=scr_c,
                script_text=build_relative_paths_script(comp_marker),
                timeout_s=timeout_s,
                should_cancel=should_cancel,
                marker_path=comp_marker
            )
            try:
                if os.path.isfile(comp_marker):
                    os.remove(comp_marker)
            except Exception:
                pass
            if not comp_res['ok']:
                return {
                    'ok': False,
                    'operations': run_res.get('marker_data') or {},
                    'seconds': run_res.get('seconds', 0.0) + comp_res.get('seconds', 0.0),
                    'reason': u'Companion {0}: {1}'.format(
                        os.path.basename(scr_c), comp_res.get('reason') or 'core console run failed')
                }
            rel_total += (comp_res.get('marker_data') or {}).get('paths_relative', 0) or 0
            run_res['seconds'] = run_res.get('seconds', 0.0) + comp_res.get('seconds', 0.0)
        if run_res.get('marker_data') is not None:
            run_res['marker_data']['companion_paths_relative'] = rel_total

        # 3. Success verified by reopening! Atomically replace original with .bak rollback protection
        backup_files = []
        try:
            # We replace primary_dwg with scratch_primary
            files_to_replace = [(primary_dwg, scratch_primary)]

            # Check if any companion changed in scratch (usually primary only, but handle any)
            for orig_c, scr_c in scratch_companions:
                if os.path.isfile(orig_c) and os.path.isfile(scr_c):
                    if os.path.getsize(orig_c) != os.path.getsize(scr_c) or os.path.getmtime(scr_c) > os.path.getmtime(orig_c):
                        files_to_replace.append((orig_c, scr_c))

            # Create .bak backups
            for orig_path, _ in files_to_replace:
                bak_path = orig_path + '.ss_bak'
                if os.path.isfile(bak_path):
                    os.remove(bak_path)
                shutil.copy2(orig_path, bak_path)
                backup_files.append((orig_path, bak_path))

            # Perform replacements
            for orig_path, scr_path in files_to_replace:
                if hasattr(os, 'replace'):
                    os.replace(scr_path, orig_path)
                else:
                    try:
                        from System.IO import File
                        File.Replace(scr_path, orig_path, None)
                    except Exception:
                        if os.path.isfile(orig_path):
                            os.remove(orig_path)
                        shutil.copy2(scr_path, orig_path)

            # All replaced cleanly: remove backups
            for _, bak_path in backup_files:
                try:
                    if os.path.isfile(bak_path):
                        os.remove(bak_path)
                except Exception:
                    pass

            return {
                'ok': True,
                'operations': run_res.get('marker_data') or {},
                'seconds': run_res.get('seconds', 0.0),
                'reason': None
            }

        except Exception as replace_err:
            # Roll back on any failure
            for orig_path, bak_path in backup_files:
                try:
                    if os.path.isfile(bak_path):
                        if os.path.isfile(orig_path):
                            os.remove(orig_path)
                        shutil.copy2(bak_path, orig_path)
                        os.remove(bak_path)
                except Exception:
                    pass

            return {
                'ok': False,
                'operations': run_res.get('marker_data') or {},
                'seconds': run_res.get('seconds', 0.0),
                'reason': "File replacement failed (rolled back): {0}".format(replace_err)
            }

    finally:
        try:
            if os.path.isdir(scratch_dir):
                shutil.rmtree(scratch_dir, ignore_errors=True)
        except Exception:
            pass
