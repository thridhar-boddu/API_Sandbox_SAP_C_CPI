"""
Section 2: Structural Transformations Within the Same Format.
- JSON-to-JSON (15 operations)
- XML-to-XML (19 operations + real XSLT 1.0 via lxml.etree.XSLT)
- CSV-to-CSV and Flat-File (16 operations)
"""
from __future__ import annotations

import csv
import datetime as _dt
import io
import json
from typing import Any
from lxml import etree

from .formats import fixed_width_to_records, records_to_fixed_width


# ---------------------------------------------------------------------------
# JSON-to-JSON Structural Transformations
# ---------------------------------------------------------------------------

def json_rename_fields(obj: Any, mapping: dict[str, str]) -> Any:
    if isinstance(obj, list):
        return [json_rename_fields(i, mapping) for i in obj]
    if isinstance(obj, dict):
        return {mapping.get(k, k): json_rename_fields(v, mapping) for k, v in obj.items()}
    return obj


def json_remove_fields(obj: Any, fields: list[str]) -> Any:
    if isinstance(obj, list):
        return [json_remove_fields(i, fields) for i in obj]
    if isinstance(obj, dict):
        return {k: json_remove_fields(v, fields) for k, v in obj.items() if k not in fields}
    return obj


def json_add_fields(obj: Any, additions: dict[str, Any]) -> Any:
    if isinstance(obj, list):
        return [json_add_fields(i, additions) for i in obj]
    if isinstance(obj, dict):
        res = dict(obj)
        res.update(additions)
        return res
    return obj


def json_cast_types(obj: Any, casts: dict[str, str]) -> Any:
    if isinstance(obj, list):
        return [json_cast_types(i, casts) for i in obj]
    if isinstance(obj, dict):
        res = {}
        for k, v in obj.items():
            t = casts.get(k)
            if t == "int" and v is not None:
                res[k] = int(float(v))
            elif t == "float" and v is not None:
                res[k] = float(v)
            elif t == "str" and v is not None:
                res[k] = str(v)
            elif t == "bool" and v is not None:
                res[k] = str(v).lower() in ("true", "1", "yes", "y")
            else:
                res[k] = json_cast_types(v, casts)
        return res
    return obj


def json_flatten(obj: dict[str, Any], parent_key: str = "", sep: str = ".") -> dict[str, Any]:
    items: dict[str, Any] = {}
    for k, v in obj.items():
        new_key = f"{parent_key}{sep}{k}" if parent_key else k
        if isinstance(v, dict):
            items.update(json_flatten(v, new_key, sep=sep))
        else:
            items[new_key] = v
    return items


def json_nest(flat_obj: dict[str, Any], sep: str = ".") -> dict[str, Any]:
    root: dict[str, Any] = {}
    for k, v in flat_obj.items():
        parts = k.split(sep)
        cur = root
        for p in parts[:-1]:
            cur = cur.setdefault(p, {})
        cur[parts[-1]] = v
    return root


def json_merge_objects(*objs: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for o in objs:
        merged.update(o)
    return merged


def json_split_object(obj: dict[str, Any], groups: dict[str, list[str]]) -> dict[str, dict[str, Any]]:
    return {grp: {k: obj[k] for k in keys if k in obj} for grp, keys in groups.items()}


def json_merge_arrays(arr1: list[Any], arr2: list[Any]) -> list[Any]:
    return list(arr1) + list(arr2)


def json_filter_array(arr: list[dict[str, Any]], key: str, op: str, val: Any) -> list[dict[str, Any]]:
    ops = {
        ">": lambda a, b: a > b,
        ">=": lambda a, b: a >= b,
        "<": lambda a, b: a < b,
        "==": lambda a, b: a == b,
        "!=": lambda a, b: a != b,
    }
    fn = ops[op]
    return [item for item in arr if key in item and fn(item[key], val)]


def json_sort_array(arr: list[dict[str, Any]], key: str, reverse: bool = False) -> list[dict[str, Any]]:
    return sorted(arr, key=lambda x: x.get(key, ""), reverse=reverse)


def json_deduplicate(arr: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    seen = set()
    out = []
    for item in arr:
        kval = item.get(key)
        if kval not in seen:
            seen.add(kval)
            out.append(item)
    return out


def json_reorder_fields(obj: dict[str, Any], order: list[str]) -> dict[str, Any]:
    res = {k: obj[k] for k in order if k in obj}
    for k, v in obj.items():
        if k not in res:
            res[k] = v
    return res


def json_conditional_and_default(obj: dict[str, Any]) -> dict[str, Any]:
    res = dict(obj)
    if not res.get("country"):
        res["country"] = "IN"
    sal = float(res.get("salary", 0) or 0)
    res["salaryBand"] = "HIGH" if sal > 50000 else "STANDARD"
    return res


# ---------------------------------------------------------------------------
# XML-to-XML Structural Transformations (+ real XSLT)
# ---------------------------------------------------------------------------

def xml_apply_xslt(xml_text: str, xslt_text: str) -> str:
    xml_doc = etree.fromstring(xml_text.encode("utf-8"))
    xslt_doc = etree.fromstring(xslt_text.encode("utf-8"))
    transform = etree.XSLT(xslt_doc)
    result = transform(xml_doc)
    return etree.tostring(result, pretty_print=True, xml_declaration=True, encoding="UTF-8").decode("utf-8")


def xml_transform_pipeline(
    xml_text: str,
    rename_elements: dict[str, str] | None = None,
    rename_attrs: dict[str, str] | None = None,
    remove_elements: list[str] | None = None,
    add_elements: dict[str, str] | None = None,
    attrs_to_elements: list[str] | None = None,
    elements_to_attrs: list[str] | None = None,
    remove_empty: bool = False,
    target_namespace: str | None = None,
) -> str:
    root = etree.fromstring(xml_text.encode("utf-8"))
    rename_elements = rename_elements or {}
    rename_attrs = rename_attrs or {}
    remove_elements = set(remove_elements or [])
    attrs_to_elements = set(attrs_to_elements or [])
    elements_to_attrs = set(elements_to_attrs or [])

    # 1. Remove elements
    for el in list(root.iter()):
        if isinstance(el.tag, str) and el.tag.split("}")[-1] in remove_elements and el.getparent() is not None:
            el.getparent().remove(el)

    # 2. Rename elements & attributes, convert attr<->elem
    for el in list(root.iter()):
        if not isinstance(el.tag, str):
            continue
        local = el.tag.split("}")[-1]
        if local in rename_elements:
            ns = el.tag.split("}")[0][1:] if "}" in el.tag else None
            el.tag = f"{{{ns}}}{rename_elements[local]}" if ns else rename_elements[local]

        for old_a, new_a in rename_attrs.items():
            if old_a in el.attrib:
                val = el.attrib.pop(old_a)
                el.set(new_a, val)

        for a_name in list(el.attrib.keys()):
            if a_name in attrs_to_elements:
                val = el.attrib.pop(a_name)
                sub = etree.Element(a_name)
                sub.text = val
                el.insert(0, sub)

        for child in list(el):
            if isinstance(child.tag, str) and child.tag.split("}")[-1] in elements_to_attrs:
                el.set(child.tag.split("}")[-1], (child.text or "").strip())
                el.remove(child)

    # 3. Add elements to each record or root
    if add_elements:
        targets = [c for c in root if isinstance(c.tag, str)] or [root]
        for t in targets:
            for k, v in add_elements.items():
                if v is not None and v != "":
                    etree.SubElement(t, k).text = str(v)

    # 4. Remove empty elements
    if remove_empty:
        for el in list(root.iter()):
            if el is not root and len(el) == 0 and not (el.text or "").strip() and not el.attrib:
                if el.getparent() is not None:
                    el.getparent().remove(el)

    # 5. Apply/change namespace
    if target_namespace is not None:
        for el in root.iter():
            if isinstance(el.tag, str):
                local = el.tag.split("}")[-1]
                el.tag = f"{{{target_namespace}}}{local}"
        etree.cleanup_namespaces(root)

    return etree.tostring(root, pretty_print=True, xml_declaration=True, encoding="UTF-8").decode("utf-8")


# ---------------------------------------------------------------------------
# CSV-to-CSV and Flat-File Structural Transformations
# ---------------------------------------------------------------------------

def csv_transform(
    csv_text: str,
    in_delimiter: str = ",",
    out_delimiter: str = "|",
    rename_headers: dict[str, str] | None = None,
    column_order: list[str] | None = None,
    add_columns: dict[str, str] | None = None,
    remove_columns: list[str] | None = None,
    date_column: str | None = None,
    in_date_fmt: str = "%d-%m-%Y",
    out_date_fmt: str = "%Y-%m-%d",
    decimal_column: str | None = None,
    decimal_from: str = ",",
    decimal_to: str = ".",
    filter_blank_records: bool = True,
    dedup_column: str | None = None,
    sort_column: str | None = None,
    strip_header_trailer: bool = False,
) -> str:
    lines = csv_text.splitlines()
    if strip_header_trailer and len(lines) >= 2:
        # Remove H|... and T|... control lines if present
        if lines[0].startswith(("HDR", "H|", "HEADER")):
            lines = lines[1:]
        if lines and lines[-1].startswith(("TRL", "T|", "TRAILER")):
            lines = lines[:-1]

    if filter_blank_records:
        lines = [ln for ln in lines if ln.strip()]

    reader = csv.DictReader(io.StringIO("\n".join(lines)), delimiter=in_delimiter)
    rows = []
    seen = set()
    remove_set = set(remove_columns or [])
    rename_headers = rename_headers or {}

    for row in reader:
        # Handle missing columns (None key or None values)
        clean_row = {}
        for k, v in row.items():
            if k is None:
                continue
            nk = rename_headers.get(k, k)
            if nk in remove_set or k in remove_set:
                continue
            val = "" if v is None else v
            if date_column and k == date_column and val:
                try:
                    val = _dt.datetime.strptime(val, in_date_fmt).strftime(out_date_fmt)
                except ValueError:
                    pass
            if decimal_column and k == decimal_column and val:
                val = val.replace(decimal_from, decimal_to)
            clean_row[nk] = val

        if add_columns:
            for ak, av in add_columns.items():
                clean_row.setdefault(ak, av)

        if dedup_column:
            dk = clean_row.get(dedup_column)
            if dk in seen:
                continue
            seen.add(dk)

        rows.append(clean_row)

    if sort_column:
        rows.sort(key=lambda r: r.get(sort_column, ""))

    if not rows:
        return ""

    if column_order:
        headers = [c for c in column_order if c in rows[0]] + [c for c in rows[0].keys() if c not in column_order]
    else:
        headers = list(rows[0].keys())

    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=headers, delimiter=out_delimiter, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    writer.writeheader()
    for r in rows:
        writer.writerow({h: r.get(h, "") for h in headers})
    return buf.getvalue()


def csv_to_fixed_width(csv_text: str, spec: list[tuple[str, int]], delimiter: str = ",") -> str:
    reader = csv.DictReader(io.StringIO(csv_text.strip()), delimiter=delimiter)
    return records_to_fixed_width(list(reader), spec)


def fixed_width_to_csv(flat_text: str, spec: list[tuple[str, int]], delimiter: str = ",") -> str:
    recs = fixed_width_to_records(flat_text, spec)
    if not recs:
        return ""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=[s[0] for s in spec], delimiter=delimiter, lineterminator="\n")
    writer.writeheader()
    writer.writerows(recs)
    return buf.getvalue()
