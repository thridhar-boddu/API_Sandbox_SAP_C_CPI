"""
Section 1 & 5: Format-to-Format & Protocol Payload Transformations.
Supports JSON, XML, CSV, Flat-File (delimited & fixed-width), SOAP XML,
REST JSON/XML, EDI (X12/EDIFACT), SAP IDoc XML, OData JSON, and Excel (.xlsx).
"""
from __future__ import annotations

import base64
import csv
import io
import json
import zipfile
from typing import Any
from lxml import etree


# ---------------------------------------------------------------------------
# JSON <-> XML
# ---------------------------------------------------------------------------

def _dict_to_xml_elem(tag: str, val: Any) -> etree._Element:
    elem = etree.Element(tag)
    if isinstance(val, dict):
        for k, v in val.items():
            if k.startswith("@"):
                elem.set(k[1:], "" if v is None else str(v))
            elif k == "#text":
                elem.text = "" if v is None else str(v)
            elif isinstance(v, list):
                for item in v:
                    elem.append(_dict_to_xml_elem(k, item))
            else:
                elem.append(_dict_to_xml_elem(k, v))
    elif isinstance(val, list):
        for item in val:
            elem.append(_dict_to_xml_elem("item", item))
    else:
        elem.text = "" if val is None else str(val)
    return elem


def json_to_xml(json_text: str, root_tag: str = "root") -> str:
    data = json.loads(json_text)
    if isinstance(data, dict) and len(data) == 1 and not any(k.startswith("@") or k == "#text" for k in data):
        k, v = next(iter(data.items()))
        root = _dict_to_xml_elem(k, v)
    else:
        root = _dict_to_xml_elem(root_tag, data)
    return etree.tostring(root, pretty_print=True, xml_declaration=True, encoding="UTF-8").decode("utf-8")


def _xml_elem_to_obj(elem: etree._Element) -> Any:
    children = [c for c in elem if isinstance(c.tag, str)]
    attrs = {f"@{k.split('}')[-1]}": v for k, v in elem.attrib.items()}
    text = (elem.text or "").strip()

    if not children and not attrs:
        return text

    result: dict[str, Any] = dict(attrs)
    if text:
        result["#text"] = text
    for child in children:
        tag = child.tag.split("}")[-1]
        val = _xml_elem_to_obj(child)
        if tag in result:
            if not isinstance(result[tag], list):
                result[tag] = [result[tag]]
            result[tag].append(val)
        else:
            result[tag] = val
    return result


def xml_to_json(xml_text: str, include_root: bool = True) -> str:
    root = etree.fromstring(xml_text.encode("utf-8"))
    tag = root.tag.split("}")[-1]
    obj = {tag: _xml_elem_to_obj(root)} if include_root else _xml_elem_to_obj(root)
    return json.dumps(obj, indent=2)


# ---------------------------------------------------------------------------
# CSV <-> JSON / XML
# ---------------------------------------------------------------------------

def csv_to_json(csv_text: str, delimiter: str = ",") -> str:
    reader = csv.DictReader(io.StringIO(csv_text.strip()), delimiter=delimiter)
    return json.dumps(list(reader), indent=2)


def json_to_csv(json_text: str, delimiter: str = ",") -> str:
    data = json.loads(json_text)
    if isinstance(data, dict):
        # unwrap single array wrapper if present
        for v in data.values():
            if isinstance(v, list):
                data = v
                break
        else:
            data = [data]
    if not data:
        return ""
    fieldnames = list(data[0].keys())
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames, delimiter=delimiter, lineterminator="\n")
    writer.writeheader()
    for row in data:
        writer.writerow({k: row.get(k, "") for k in fieldnames})
    return buf.getvalue()


def csv_to_xml(csv_text: str, root_tag: str = "records", row_tag: str = "record", delimiter: str = ",") -> str:
    reader = csv.DictReader(io.StringIO(csv_text.strip()), delimiter=delimiter)
    root = etree.Element(root_tag)
    for row in reader:
        rec = etree.SubElement(root, row_tag)
        for k, v in row.items():
            c = etree.SubElement(rec, str(k).strip())
            c.text = "" if v is None else str(v)
    return etree.tostring(root, pretty_print=True, xml_declaration=True, encoding="UTF-8").decode("utf-8")


def xml_to_csv(xml_text: str, row_xpath: str | None = None, delimiter: str = ",") -> str:
    root = etree.fromstring(xml_text.encode("utf-8"))
    rows_el = root.xpath(row_xpath) if row_xpath else [c for c in root if isinstance(c.tag, str)]
    records: list[dict[str, str]] = []
    headers: list[str] = []
    for el in rows_el:
        rec: dict[str, str] = {}
        for c in el:
            if isinstance(c.tag, str):
                tag = c.tag.split("}")[-1]
                rec[tag] = (c.text or "").strip()
                if tag not in headers:
                    headers.append(tag)
        records.append(rec)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=headers, delimiter=delimiter, lineterminator="\n")
    writer.writeheader()
    for r in records:
        writer.writerow({h: r.get(h, "") for h in headers})
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Fixed-Width Flat File <-> JSON / XML / Delimited
# ---------------------------------------------------------------------------

def fixed_width_to_records(text: str, spec: list[tuple[str, int]]) -> list[dict[str, str]]:
    records: list[dict[str, str]] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        pos = 0
        rec: dict[str, str] = {}
        for name, width in spec:
            rec[name] = line[pos:pos + width].strip()
            pos += width
        records.append(rec)
    return records


def records_to_fixed_width(records: list[dict[str, Any]], spec: list[tuple[str, int]]) -> str:
    lines: list[str] = []
    for rec in records:
        parts = []
        for name, width in spec:
            val = str(rec.get(name, ""))[:width]
            parts.append(val.ljust(width))
        lines.append("".join(parts))
    return "\n".join(lines) + ("\n" if lines else "")


def flat_to_json(text: str, spec: list[tuple[str, int]] | None = None, delimiter: str = "|") -> str:
    if spec:
        return json.dumps(fixed_width_to_records(text, spec), indent=2)
    return csv_to_json(text, delimiter=delimiter)


def flat_to_xml(text: str, spec: list[tuple[str, int]] | None = None, delimiter: str = "|") -> str:
    if spec:
        recs = fixed_width_to_records(text, spec)
        root = etree.Element("records")
        for r in recs:
            rec = etree.SubElement(root, "record")
            for k, v in r.items():
                etree.SubElement(rec, k).text = v
        return etree.tostring(root, pretty_print=True, xml_declaration=True, encoding="UTF-8").decode("utf-8")
    return csv_to_xml(text, delimiter=delimiter)


# ---------------------------------------------------------------------------
# SOAP XML <-> REST JSON / REST XML
# ---------------------------------------------------------------------------

SOAP_NS = "http://schemas.xmlsoap.org/soap/envelope/"


def rest_json_to_soap_xml(json_text: str, operation: str = "CreateEmployee", target_ns: str = "http://sandbox.local/employee") -> str:
    data = json.loads(json_text)
    env = etree.Element(f"{{{SOAP_NS}}}Envelope", nsmap={"soapenv": SOAP_NS, "ns": target_ns})
    etree.SubElement(env, f"{{{SOAP_NS}}}Header")
    body = etree.SubElement(env, f"{{{SOAP_NS}}}Body")
    op_el = etree.SubElement(body, f"{{{target_ns}}}{operation}")
    if isinstance(data, dict):
        for k, v in data.items():
            op_el.append(_dict_to_xml_elem(k, v))
    else:
        op_el.append(_dict_to_xml_elem("payload", data))
    return etree.tostring(env, pretty_print=True, xml_declaration=True, encoding="UTF-8").decode("utf-8")


def soap_xml_to_rest_json(soap_xml: str) -> str:
    root = etree.fromstring(soap_xml.encode("utf-8"))
    body = None
    for el in root.iter():
        if isinstance(el.tag, str) and el.tag.split("}")[-1] == "Body":
            body = el
            break
    if body is None or len(body) == 0:
        return json.dumps({}, indent=2)
    op_el = body[0]
    op_name = op_el.tag.split("}")[-1]
    return json.dumps({"operation": op_name, "payload": _xml_elem_to_obj(op_el)}, indent=2)


# ---------------------------------------------------------------------------
# EDI <-> JSON / XML / SAP IDoc XML (ORDERS05)
# ---------------------------------------------------------------------------

def edi_to_json(edi_text: str, seg_sep: str = "~", elem_sep: str = "*") -> str:
    segments = []
    for raw_seg in edi_text.strip().split(seg_sep):
        raw_seg = raw_seg.strip()
        if not raw_seg:
            continue
        parts = raw_seg.split(elem_sep)
        segments.append({"segment": parts[0], "elements": parts[1:]})
    return json.dumps({"segments": segments}, indent=2)


def json_to_edi(json_text: str, seg_sep: str = "~", elem_sep: str = "*") -> str:
    obj = json.loads(json_text)
    segments = obj.get("segments", obj if isinstance(obj, list) else [])
    lines = []
    for seg in segments:
        lines.append(elem_sep.join([seg["segment"]] + [str(e) for e in seg.get("elements", [])]))
    return (seg_sep + "\n").join(lines) + seg_sep


def edi_to_idoc_xml(edi_text: str, seg_sep: str = "~", elem_sep: str = "*") -> str:
    parsed = json.loads(edi_to_json(edi_text, seg_sep, elem_sep))["segments"]
    root = etree.Element("ORDERS05")
    idoc = etree.SubElement(root, "IDOC", BEGIN="1")
    dc40 = etree.SubElement(idoc, "EDI_DC40", SEGMENT="1")
    etree.SubElement(dc40, "IDOCTYP").text = "ORDERS05"
    etree.SubElement(dc40, "MESTYP").text = "ORDERS"

    e1edk01 = etree.SubElement(idoc, "E1EDK01", SEGMENT="1")
    for seg in parsed:
        if seg["segment"] == "BEG" and len(seg["elements"]) >= 4:
            etree.SubElement(e1edk01, "BELNR").text = seg["elements"][2]
            etree.SubElement(e1edk01, "DATUM").text = seg["elements"][4] if len(seg["elements"]) > 4 else ""
        elif seg["segment"] == "PO1" and len(seg["elements"]) >= 4:
            e1edp01 = etree.SubElement(idoc, "E1EDP01", SEGMENT="1")
            etree.SubElement(e1edp01, "POSEX").text = seg["elements"][0]
            etree.SubElement(e1edp01, "MENGE").text = seg["elements"][1]
            etree.SubElement(e1edp01, "MEINS").text = seg["elements"][2]
            etree.SubElement(e1edp01, "VPREI").text = seg["elements"][3]
            if len(seg["elements"]) >= 7:
                e1edp19 = etree.SubElement(e1edp01, "E1EDP19", SEGMENT="1")
                etree.SubElement(e1edp19, "QUALF").text = "001"
                etree.SubElement(e1edp19, "IDTNR").text = seg["elements"][6]
    return etree.tostring(root, pretty_print=True, xml_declaration=True, encoding="UTF-8").decode("utf-8")


def idoc_xml_to_edi(idoc_xml: str, seg_sep: str = "~", elem_sep: str = "*") -> str:
    root = etree.fromstring(idoc_xml.encode("utf-8"))
    segs = []
    belnr = root.findtext(".//E1EDK01/BELNR") or "PO0001"
    datum = root.findtext(".//E1EDK01/DATUM") or "20261128"
    segs.append(f"BEG{elem_sep}00{elem_sep}NE{elem_sep}{belnr}{elem_sep}{elem_sep}{datum}")
    for item in root.findall(".//E1EDP01"):
        posex = item.findtext("POSEX") or "1"
        menge = item.findtext("MENGE") or "1"
        meins = item.findtext("MEINS") or "EA"
        vprei = item.findtext("VPREI") or "0.00"
        idtnr = item.findtext(".//E1EDP19/IDTNR") or "ITEM"
        segs.append(f"PO1{elem_sep}{posex}{elem_sep}{menge}{elem_sep}{meins}{elem_sep}{vprei}{elem_sep}{elem_sep}VP{elem_sep}{idtnr}")
    segs.append(f"CTT{elem_sep}{len(root.findall('.//E1EDP01'))}")
    return (seg_sep + "\n").join(segs) + seg_sep


# ---------------------------------------------------------------------------
# Excel (.xlsx) <-> JSON / XML (pure stdlib zipfile + lxml, zero extra deps)
# ---------------------------------------------------------------------------

_XLSX_MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def json_to_xlsx_bytes(json_text: str) -> bytes:
    records = json.loads(json_text)
    if not isinstance(records, list):
        records = [records]
    headers = list(records[0].keys()) if records else []

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '</Types>'
        ))
        zf.writestr("_rels/.rels", (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            '</Relationships>'
        ))
        zf.writestr("xl/_rels/workbook.xml.rels", (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '</Relationships>'
        ))
        zf.writestr("xl/workbook.xml", (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>'
        ))

        ws = etree.Element(f"{{{_XLSX_MAIN_NS}}}worksheet", nsmap={None: _XLSX_MAIN_NS})
        sd = etree.SubElement(ws, f"{{{_XLSX_MAIN_NS}}}sheetData")
        all_rows = [headers] + [[r.get(h, "") for h in headers] for r in records]
        for r_idx, row_vals in enumerate(all_rows, start=1):
            row_el = etree.SubElement(sd, f"{{{_XLSX_MAIN_NS}}}row", r=str(r_idx))
            for c_idx, val in enumerate(row_vals, start=1):
                col_letter = chr(64 + c_idx)
                cell = etree.SubElement(row_el, f"{{{_XLSX_MAIN_NS}}}c", r=f"{col_letter}{r_idx}", t="inlineStr")
                isel = etree.SubElement(cell, f"{{{_XLSX_MAIN_NS}}}is")
                t = etree.SubElement(isel, f"{{{_XLSX_MAIN_NS}}}t")
                t.text = "" if val is None else str(val)
        zf.writestr("xl/worksheets/sheet1.xml", etree.tostring(ws, xml_declaration=True, encoding="UTF-8"))
    return buf.getvalue()


def xlsx_bytes_to_records(xlsx_bytes: bytes) -> list[dict[str, str]]:
    with zipfile.ZipFile(io.BytesIO(xlsx_bytes), "r") as zf:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            ss_root = etree.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root.findall(f"{{{_XLSX_MAIN_NS}}}si"):
                shared_strings.append("".join(si.itertext()))

        ws_root = etree.fromstring(zf.read("xl/worksheets/sheet1.xml"))
        rows: list[list[str]] = []
        for row_el in ws_root.findall(f".//{{{_XLSX_MAIN_NS}}}row"):
            row_vals: list[str] = []
            for c_el in row_el.findall(f"{{{_XLSX_MAIN_NS}}}c"):
                ctype = c_el.get("t", "")
                if ctype == "inlineStr":
                    row_vals.append("".join(c_el.itertext()))
                elif ctype == "s":
                    v_el = c_el.find(f"{{{_XLSX_MAIN_NS}}}v")
                    idx = int(v_el.text) if v_el is not None and v_el.text else 0
                    row_vals.append(shared_strings[idx] if idx < len(shared_strings) else "")
                else:
                    v_el = c_el.find(f"{{{_XLSX_MAIN_NS}}}v")
                    row_vals.append(v_el.text if v_el is not None and v_el.text else "")
            if row_vals:
                rows.append(row_vals)

    if len(rows) < 2:
        return []
    headers = rows[0]
    return [{headers[i]: (r[i] if i < len(r) else "") for i in range(len(headers))} for r in rows[1:]]


def xlsx_base64_to_json(b64_text: str) -> str:
    return json.dumps(xlsx_bytes_to_records(base64.b64decode(b64_text)), indent=2)


def xlsx_base64_to_xml(b64_text: str) -> str:
    recs = xlsx_bytes_to_records(base64.b64decode(b64_text))
    root = etree.Element("workbook")
    for r in recs:
        row_el = etree.SubElement(root, "row")
        for k, v in r.items():
            etree.SubElement(row_el, k).text = v
    return etree.tostring(root, pretty_print=True, xml_declaration=True, encoding="UTF-8").decode("utf-8")
