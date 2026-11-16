# -*- coding: utf-8 -*-
"""CPython 3 worker script for Sheet Studio P10 IDS checking.

Runs in an external CPython 3 runtime with ifcopenshell and ifctester.
Never imported by Revit's IronPython.

JSON Shape:
-----------
{
  "ifc_sha256": "<hex sha256 of IFC file>",
  "ids_sha256": "<hex sha256 of IDS file>",
  "ifc_schema": "IFC4",
  "ifcopenshell_version": "0.8.0",
  "ifctester_version": "0.1.0",
  "specifications": [
    {
      "name": "Specification Name",
      "applicability": "Applicability summary string",
      "status": "pass" | "fail" | "not-applicable" | "unsupported",
      "unsupported_reason": null | "<explanation>",
      "failures": [
        {
          "facet": "Facet description",
          "expected": "Expected value or requirement",
          "actual": "Actual value or failure reason",
          "global_id": "2O2_b$label",
          "step_id": "#123",
          "entity_type": "IfcWall"
        }
      ]
    }
  ],
  "ids_invalid": null | "<error message if IDS schema invalid>",
  "unsupported": ["<list of unsupported features found>"],
  "error": null | "<traceback if crash>"
}
"""
import argparse
import hashlib
import io
import json
import os
import sys
import traceback
import xml.etree.ElementTree as ET

try:
    text_type = unicode
    string_types = (basestring,)
except NameError:
    text_type = str
    string_types = (str,)


# =============================================================================
# Helper accessors for ifctester and ifcopenshell objects
# Every line touching an ifctester or ifcopenshell attribute has # VERIFY-API
# =============================================================================

def _open_ids(ids_path):
    import ifctester  # VERIFY-API
    import ifctester.ids  # VERIFY-API
    open_fn = getattr(ifctester.ids, 'open', None)  # VERIFY-API
    if open_fn is None:
        open_fn = getattr(ifctester, 'open', None)  # VERIFY-API
    if open_fn is None:
        raise AttributeError("ifctester has no open() function")
    return open_fn(ids_path)  # VERIFY-API


def _open_ifc(ifc_path):
    import ifcopenshell  # VERIFY-API
    return ifcopenshell.open(ifc_path)  # VERIFY-API


def _validate_ids(ids_obj, ifc_file):
    validate_fn = getattr(ids_obj, 'validate', None)  # VERIFY-API
    if validate_fn is None:
        raise AttributeError("IDS object has no validate() method")
    return validate_fn(ifc_file)  # VERIFY-API


def _get_specifications(ids_obj):
    return getattr(ids_obj, 'specifications', [])  # VERIFY-API


def _get_spec_name(spec):
    return getattr(spec, 'name', '')  # VERIFY-API


def _get_spec_description(spec):
    return getattr(spec, 'description', '')  # VERIFY-API


def _get_spec_status(spec):
    return getattr(spec, 'status', None)  # VERIFY-API


def _get_spec_applicability(spec):
    return getattr(spec, 'applicability', None)  # VERIFY-API


def _get_spec_requirements(spec):
    return getattr(spec, 'requirements', [])  # VERIFY-API


def _get_facet_description(facet):
    # ifctester 0.9: Facet.to_string('requirement') renders the human sentence (facet.py:126).
    try:
        text = facet.to_string('requirement')
        if text:
            return text_type(text)
    except Exception:
        pass
    desc = getattr(facet, 'description', None)
    if desc:
        return text_type(desc)
    name = getattr(facet, 'name', None)  # VERIFY-API
    if name:
        return text_type(name)
    cls_name = type(facet).__name__
    return text_type(cls_name)


def _get_facet_status(facet):
    return getattr(facet, 'status', None)  # VERIFY-API


def _get_facet_failures(facet):
    return getattr(facet, 'failures', [])  # VERIFY-API


def _get_facet_expected(facet):
    return getattr(facet, 'expected', None)  # VERIFY-API


def _get_facet_actual(facet):
    return getattr(facet, 'actual', None)  # VERIFY-API


def _get_facet_value(facet):
    val = getattr(facet, 'value', None)  # VERIFY-API
    if val is not None:
        return text_type(val)
    val = getattr(facet, 'property_value', None)  # VERIFY-API
    if val is not None:
        return text_type(val)
    return None


def _get_failure_element(failure):
    # ifctester 0.9: facet.failures is a list of FacetFailure TypedDicts {'element', 'reason'} (facet.py:79).
    if isinstance(failure, dict):
        return failure.get('element')
    elem = getattr(failure, 'element', None)
    if elem is None:
        elem = getattr(failure, 'failed_element', None)  # VERIFY-API
    if elem is None and isinstance(failure, (tuple, list)) and len(failure) > 0:
        elem = failure[0]
    return elem


def _get_failure_reason(failure):
    if isinstance(failure, dict):
        reason = failure.get('reason')
        return text_type(reason) if reason is not None else u''
    reason = getattr(failure, 'reason', None)
    if reason is None:
        reason = getattr(failure, 'message', None)  # VERIFY-API
    if reason is None and isinstance(failure, (tuple, list)) and len(failure) > 1:
        reason = failure[1]
    return text_type(reason) if reason is not None else u''


def _get_failure_expected(failure):
    return getattr(failure, 'expected', None)  # VERIFY-API


def _get_failure_actual(failure):
    return getattr(failure, 'actual', None)  # VERIFY-API


def _get_element_global_id(elem):
    gid = getattr(elem, 'GlobalId', None)  # VERIFY-API
    if gid is not None:
        if callable(gid):
            try:
                gid = gid()  # VERIFY-API
            except Exception:
                gid = u''
        return text_type(gid)
    return u''


def _get_element_step_id(elem):
    id_val = getattr(elem, 'id', None)  # VERIFY-API
    if id_val is not None:
        if callable(id_val):
            try:
                id_val = id_val()  # VERIFY-API
            except Exception:
                id_val = None
        if id_val is not None:
            return u'#{0}'.format(id_val)
    return u''


def _get_element_type(elem):
    is_a = getattr(elem, 'is_a', None)  # VERIFY-API
    if is_a is not None:
        if callable(is_a):
            try:
                return text_type(is_a())  # VERIFY-API
            except Exception:
                pass
        else:
            return text_type(is_a)
    cls_name = type(elem).__name__ if elem is not None else ''
    return text_type(cls_name)


def _get_ifcopenshell_version():
    try:
        import ifcopenshell  # VERIFY-API
        return text_type(getattr(ifcopenshell, '__version__', 'unknown'))  # VERIFY-API
    except Exception:
        return u'unknown'


def _get_ifctester_version():
    try:
        import ifctester  # VERIFY-API
        return text_type(getattr(ifctester, '__version__', 'unknown'))  # VERIFY-API
    except Exception:
        return u'unknown'


def _get_ifc_schema(ifc_file):
    schema = getattr(ifc_file, 'schema', None)  # VERIFY-API
    if schema is not None:
        return text_type(schema)
    return u'unknown'


# =============================================================================
# Hash and file utilities
# =============================================================================

def _hash_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _write_json(path, data):
    with io.open(path, 'w', encoding='utf-8') as f:
        f.write(text_type(json.dumps(data, ensure_ascii=False, indent=2)))


# =============================================================================
# Claimed v1 Subset Inspection
# =============================================================================

def check_ids_v1_subset(ids_path):
    """Inspect IDS XML and identify specifications outside claimed v1 subset.

    Claimed v1 subset:
    - Applicability: entity facet only
    - Requirements: entity, attribute, property, classification facets
    - Value restrictions: literal (simpleValue) or enumeration (xs:enumeration)

    Returns
    -------
    tuple of (is_valid_xml, error_msg, unsupported_specs)
        unsupported_specs is dict {spec_name: reason}
    """
    try:
        tree = ET.parse(ids_path)
        root = tree.getroot()
    except Exception as ex:
        return False, u'XML parse error: {0}'.format(ex), {}

    tag_clean = root.tag.split('}')[-1].lower()
    if tag_clean != 'ids':
        return False, u'Invalid IDS root element <{0}>; expected <ids>'.format(root.tag), {}

    unsupported_specs = {}

    for spec in root.iter():
        if spec.tag.split('}')[-1] != 'specification':
            continue
        spec_name = spec.get('name') or u'Unnamed specification'

        # 1. Check applicability
        applicability = None
        for child in spec:
            if child.tag.split('}')[-1] == 'applicability':
                applicability = child
                break

        if applicability is not None:
            for facet in applicability:
                ftag = facet.tag.split('}')[-1]
                if ftag != 'entity':
                    reason = u"Applicability facet <{0}> is outside claimed v1 subset (entity only)".format(ftag)
                    unsupported_specs[spec_name] = reason
                    break

        # 2. Check requirements
        if spec_name in unsupported_specs:
            continue

        requirements = None
        for child in spec:
            if child.tag.split('}')[-1] == 'requirements':
                requirements = child
                break

        if requirements is not None:
            for facet in requirements:
                ftag = facet.tag.split('}')[-1]
                if ftag not in ('entity', 'attribute', 'property', 'classification'):
                    reason = u"Requirement facet <{0}> is outside claimed v1 subset".format(ftag)
                    unsupported_specs[spec_name] = reason
                    break

                # 3. Check value restrictions within requirement
                for sub in facet.iter():
                    sub_tag = sub.tag.split('}')[-1]
                    if sub_tag == 'restriction':
                        # Check children of restriction: only enumeration allowed
                        for rchild in sub:
                            rtag = rchild.tag.split('}')[-1]
                            if rtag != 'enumeration':
                                reason = u"Value restriction <{0}> is outside claimed v1 subset (literal or enumeration only)".format(rtag)
                                unsupported_specs[spec_name] = reason
                                break
                    if spec_name in unsupported_specs:
                        break

    return True, None, unsupported_specs


def _summarize_applicability(spec, tree_root=None):
    # Try ifctester spec applicability first
    app = _get_spec_applicability(spec)
    if app:
        if isinstance(app, (list, tuple)):
            parts = []
            for item in app:
                name = getattr(item, 'name', None)  # VERIFY-API
                if not name:
                    name = getattr(item, 'value', None)  # VERIFY-API
                parts.append(text_type(name or item))
            if parts:
                return u', '.join(parts)
        name = getattr(app, 'name', None)  # VERIFY-API
        if name:
            return text_type(name)
        return text_type(app)

    # Fallback to XML inspection if available
    spec_name = _get_spec_name(spec)
    if tree_root is not None:
        for s in tree_root.iter():
            if s.tag.split('}')[-1] == 'specification' and s.get('name') == spec_name:
                for app_elem in s:
                    if app_elem.tag.split('}')[-1] == 'applicability':
                        for ent in app_elem:
                            if ent.tag.split('}')[-1] == 'entity':
                                for child in ent.iter():
                                    if child.tag.split('}')[-1] == 'simpleValue' and child.text:
                                        return text_type(child.text.strip())
                                val = ent.get('name') or ent.get('value')
                                if val:
                                    return text_type(val)

    return u'All matching elements'


# =============================================================================
# Main checking pipeline
# =============================================================================

def run_worker(ifc_path, ids_path, out_path):
    if not os.path.isfile(ifc_path):
        raise IOError(u"IFC file not found: {0}".format(ifc_path))
    if not os.path.isfile(ids_path):
        raise IOError(u"IDS file not found: {0}".format(ids_path))

    ifc_sha256 = _hash_file(ifc_path)
    ids_sha256 = _hash_file(ids_path)

    # Inspect XML and claimed v1 subset
    is_valid_xml, xml_err, unsupported_specs = check_ids_v1_subset(ids_path)
    if not is_valid_xml:
        _write_json(out_path, {
            'ifc_sha256': ifc_sha256,
            'ids_sha256': ids_sha256,
            'ifc_schema': u'unknown',
            'ifcopenshell_version': _get_ifcopenshell_version(),
            'ifctester_version': _get_ifctester_version(),
            'specifications': [],
            'ids_invalid': xml_err,
            'unsupported': [],
            'error': None,
        })
        return 0

    # Load IDS via ifctester
    try:
        ids_obj = _open_ids(ids_path)
    except Exception as ex:
        _write_json(out_path, {
            'ifc_sha256': ifc_sha256,
            'ids_sha256': ids_sha256,
            'ifc_schema': u'unknown',
            'ifcopenshell_version': _get_ifcopenshell_version(),
            'ifctester_version': _get_ifctester_version(),
            'specifications': [],
            'ids_invalid': u'IDS schema validation error: {0}'.format(ex),
            'unsupported': [],
            'error': None,
        })
        return 0

    # Load IFC via ifcopenshell
    ifc_file = _open_ifc(ifc_path)
    ifc_schema = _get_ifc_schema(ifc_file)

    # Validate
    _validate_ids(ids_obj, ifc_file)

    # Parse XML tree for fallback metadata
    tree_root = None
    try:
        tree_root = ET.parse(ids_path).getroot()
    except Exception:
        pass

    specs_data = []
    unsupported_list = []
    if unsupported_specs:
        for sname, sreason in unsupported_specs.items():
            unsupported_list.append(u"{0}: {1}".format(sname, sreason))

    for spec in _get_specifications(ids_obj):
        name = _get_spec_name(spec)
        app_summary = _summarize_applicability(spec, tree_root)

        if name in unsupported_specs:
            specs_data.append({
                'name': name,
                'applicability': app_summary,
                'status': 'unsupported',
                'unsupported_reason': unsupported_specs[name],
                'failures': [],
            })
            continue

        raw_status = _get_spec_status(spec)
        if raw_status is True and not getattr(spec, 'applicable_entities', [None]):
            # ifctester 0.9 passes an optional spec that matched nothing (ids.py:321); report that honestly.
            status = 'not-applicable'
        elif raw_status is True:
            status = 'pass'
        elif raw_status is False:
            status = 'fail'
        else:
            status = 'not-applicable'

        failures = []
        for facet in _get_spec_requirements(spec):
            facet_desc = _get_facet_description(facet)
            facet_exp = _get_facet_expected(facet) or _get_facet_value(facet) or u''
            facet_act = _get_facet_actual(facet)

            for failure in _get_facet_failures(facet):
                elem = _get_failure_element(failure)
                reason = _get_failure_reason(failure)
                actual_val = _get_failure_actual(failure) or facet_act or reason or u'Requirement not met'
                expected_val = _get_failure_expected(failure) or facet_exp or u''

                failures.append({
                    'facet': facet_desc,
                    'expected': text_type(expected_val),
                    'actual': text_type(actual_val),
                    'global_id': _get_element_global_id(elem),
                    'step_id': _get_element_step_id(elem),
                    'entity_type': _get_element_type(elem),
                })

        if status == 'fail' and not failures:
            failures.append({
                'facet': u'Specification failure',
                'expected': u'',
                'actual': u'One or more requirements failed',
                'global_id': u'',
                'step_id': u'',
                'entity_type': u'',
            })

        specs_data.append({
            'name': name,
            'applicability': app_summary,
            'status': status,
            'unsupported_reason': None,
            'failures': failures,
        })

    result = {
        'ifc_sha256': ifc_sha256,
        'ids_sha256': ids_sha256,
        'ifc_schema': ifc_schema,
        'ifcopenshell_version': _get_ifcopenshell_version(),
        'ifctester_version': _get_ifctester_version(),
        'specifications': specs_data,
        'ids_invalid': None,
        'unsupported': unsupported_list,
        'error': None,
    }

    _write_json(out_path, result)
    return 0


def main():
    parser = argparse.ArgumentParser(description="Sheet Studio IDS Worker")
    parser.add_argument('--ifc', required=True, help="Path to IFC file")
    parser.add_argument('--ids', required=True, help="Path to IDS file")
    parser.add_argument('--out', required=True, help="Path to output JSON")
    args = parser.parse_args()

    try:
        code = run_worker(args.ifc, args.ids, args.out)
        sys.exit(code)
    except Exception as ex:
        tb = traceback.format_exc()
        try:
            _write_json(args.out, {
                'error': text_type(tb),
                'ids_invalid': None,
                'specifications': [],
                'unsupported': [],
            })
        except Exception:
            pass
        sys.stderr.write(tb)
        sys.exit(2)


if __name__ == '__main__':
    main()
