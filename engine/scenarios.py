"""
Interactive Scenario Catalog covering Sections 1-6.
Every scenario takes an editable payload string and returns:
  - input_bytes, output_bytes
  - steps: list of physical transformation steps (component, description, snapshot)
  - output: transformed payload string
  - headers / properties (for CPI simulation)
"""
from __future__ import annotations

import base64
import json
from typing import Any, Callable
import requests

from . import formats, structural, values, advanced

MOCK_SERVER_URL = "http://127.0.0.1:8843"


def _step(component: str, detail: str, payload: Any) -> dict[str, Any]:
    text = payload if isinstance(payload, str) else json.dumps(payload, indent=2)
    return {
        "component": component,
        "detail": detail,
        "bytes": len(text.encode("utf-8")),
        "preview": text[:1200],
    }


def _run_json_to_xml(payload: str) -> dict[str, Any]:
    out = formats.json_to_xml(payload, root_tag="employees")
    return {
        "output": out,
        "steps": [
            _step("Input Parser (JSON)", "Parsed UTF-8 JSON object into in-memory AST", payload),
            _step("JSON to XML Converter", "Mapped JSON keys to XML elements and @attributes", out),
        ],
    }


def _run_xml_to_json(payload: str) -> dict[str, Any]:
    out = formats.xml_to_json(payload)
    return {
        "output": out,
        "steps": [
            _step("Input Parser (XML)", "Parsed XML DOM via lxml", payload),
            _step("XML to JSON Converter", "Converted elements, @attributes, and repeating tags to JSON", out),
        ],
    }


def _run_csv_to_json(payload: str) -> dict[str, Any]:
    out = formats.csv_to_json(payload)
    return {
        "output": out,
        "steps": [
            _step("CSV Reader", "Tokenized header row and delimited records", payload),
            _step("CSV to JSON Converter", "Built JSON array of objects", out),
        ],
    }


def _run_json_to_csv(payload: str) -> dict[str, Any]:
    out = formats.json_to_csv(payload)
    return {
        "output": out,
        "steps": [
            _step("JSON Parser", "Extracted record list", payload),
            _step("JSON to CSV Converter", "Serialized header + comma-delimited rows", out),
        ],
    }


def _run_csv_to_xml(payload: str) -> dict[str, Any]:
    out = formats.csv_to_xml(payload, root_tag="Employees", row_tag="Employee")
    return {
        "output": out,
        "steps": [
            _step("CSV Reader", "Parsed CSV columns", payload),
            _step("CSV to XML Converter", "Generated <Employees>/<Employee> XML hierarchy", out),
        ],
    }


def _run_xml_to_csv(payload: str) -> dict[str, Any]:
    out = formats.xml_to_csv(payload)
    return {
        "output": out,
        "steps": [
            _step("XML Parser", "Extracted child record nodes", payload),
            _step("XML to CSV Converter", "Flattened XML elements into CSV columns", out),
        ],
    }


def _run_fixed_width_to_json_xml(payload: str) -> dict[str, Any]:
    spec = [("empId", 5), ("name", 15), ("dept", 4), ("salary", 8)]
    as_json = formats.flat_to_json(payload, spec=spec)
    as_xml = formats.flat_to_xml(payload, spec=spec)
    return {
        "output": f"--- JSON ---\n{as_json}\n\n--- XML ---\n{as_xml}",
        "steps": [
            _step("Fixed-Width Parser", f"Sliced fixed byte offsets {spec}", payload),
            _step("Flat-to-JSON", "Emitted structured JSON records", as_json),
            _step("Flat-to-XML", "Emitted <records>/<record> XML", as_xml),
        ],
    }


def _run_edi_to_idoc_and_json(payload: str) -> dict[str, Any]:
    as_json = formats.edi_to_json(payload)
    idoc = formats.edi_to_idoc_xml(payload)
    roundtrip_edi = formats.idoc_xml_to_edi(idoc)
    return {
        "output": idoc,
        "steps": [
            _step("EDI Parser", "Split segments (~) and elements (*)", payload),
            _step("EDI to JSON", "Normalized segments into JSON", as_json),
            _step("EDI to SAP IDoc XML (ORDERS05)", "Populated EDI_DC40, E1EDK01, E1EDP01", idoc),
            _step("IDoc XML back to EDI", "Verified round-trip EDI generation", roundtrip_edi),
        ],
    }


def _run_excel_roundtrip(payload: str) -> dict[str, Any]:
    xlsx_bytes = formats.json_to_xlsx_bytes(payload)
    b64 = base64.b64encode(xlsx_bytes).decode("ascii")
    back_json = formats.xlsx_base64_to_json(b64)
    back_xml = formats.xlsx_base64_to_xml(b64)
    return {
        "output": f"XLSX Binary Size: {len(xlsx_bytes)} bytes\n\n--- XLSX -> JSON ---\n{back_json}\n\n--- XLSX -> XML ---\n{back_xml}",
        "steps": [
            _step("JSON Input", "Source tabular records", payload),
            _step("XLSX Packager (OOXML ZIP)", f"Built real .xlsx ZIP archive ({len(xlsx_bytes)} bytes)", f"Base64 preview: {b64[:120]}..."),
            _step("Excel to JSON", "Parsed xl/worksheets/sheet1.xml back to JSON", back_json),
            _step("Excel to XML", "Converted sheet rows to <workbook>/<row>", back_xml),
        ],
    }


def _run_json_structural(payload: str) -> dict[str, Any]:
    data = json.loads(payload)
    s1 = structural.json_rename_fields(data, {"firstName": "givenName"})
    s2 = structural.json_remove_fields(s1, ["middleName"])
    s3 = structural.json_add_fields(s2, {"country": "India"})
    s4 = structural.json_cast_types(s3, {"salary": "int"})
    s5 = structural.json_filter_array(s4, "salary", ">", 50000)
    s6 = structural.json_deduplicate(s5, "id")
    s7 = structural.json_sort_array(s6, "id")
    s8 = [structural.json_conditional_and_default(structural.json_flatten(r)) for r in s7]
    s9 = [structural.json_reorder_fields(r, ["id", "givenName", "country", "salary", "salaryBand"]) for r in s8]
    out = json.dumps(s9, indent=2)
    return {
        "output": out,
        "steps": [
            _step("Rename / Remove / Add", "firstName->givenName, drop middleName, add country=India", json.dumps(s3, indent=2)),
            _step("Type Cast + Filter + Dedup + Sort", "Cast salary->int, filter >50000, dedup by id, sort", json.dumps(s7, indent=2)),
            _step("Flatten + Conditional + Reorder", "Flattened nested address, added salaryBand=HIGH, reordered keys", out),
        ],
    }


def _run_xml_structural_and_xslt(payload: str) -> dict[str, Any]:
    pipe = structural.xml_transform_pipeline(
        payload,
        rename_elements={"FirstName": "GivenName"},
        rename_attrs={"empId": "employeeId"},
        remove_elements=["MiddleName"],
        add_elements={"Country": "India"},
        attrs_to_elements=["employeeId"],
        elements_to_attrs=["Status"],
        remove_empty=True,
        target_namespace="http://sandbox.local/hr/v2",
    )
    xslt = """<?xml version="1.0" encoding="UTF-8"?>
<xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform" xmlns:hr="http://sandbox.local/hr/v2">
  <xsl:output method="xml" indent="yes"/>
  <xsl:template match="/">
    <ActiveEmployees>
      <xsl:for-each select="//hr:Employee[@Status='ACTIVE']">
        <xsl:sort select="hr:employeeId" data-type="number"/>
        <Worker id="{hr:employeeId}">
          <FullName><xsl:value-of select="concat(hr:GivenName, ' ', hr:LastName)"/></FullName>
          <Country><xsl:value-of select="hr:Country"/></Country>
        </Worker>
      </xsl:for-each>
    </ActiveEmployees>
  </xsl:template>
</xsl:stylesheet>"""
    xslt_out = structural.xml_apply_xslt(pipe, xslt)
    return {
        "output": xslt_out,
        "steps": [
            _step("XML DOM Pipeline", "Renamed elements/attrs, attr<->elem, removed empty, added namespace", pipe),
            _step("XSLT 1.0 Mapping (lxml.etree.XSLT)", "Filtered @Status='ACTIVE', sorted by employeeId, merged FullName", xslt_out),
        ],
    }


def _run_csv_structural(payload: str) -> dict[str, Any]:
    pipe_csv = structural.csv_transform(
        payload,
        in_delimiter=",",
        out_delimiter="|",
        rename_headers={"join_date": "hireDate", "amount": "salary"},
        column_order=["emp_id", "name", "hireDate", "salary", "source"],
        add_columns={"source": "SFTP_INBOX"},
        remove_columns=["temp_flag"],
        date_column="join_date",
        decimal_column="amount",
        filter_blank_records=True,
        dedup_column="emp_id",
        sort_column="emp_id",
        strip_header_trailer=True,
    )
    fixed = structural.csv_to_fixed_width(pipe_csv, [("emp_id", 6), ("name", 16), ("hireDate", 12), ("salary", 10)], delimiter="|")
    return {
        "output": f"--- Delimited (Pipe) ---\n{pipe_csv}\n--- Fixed-Width ---\n{fixed}",
        "steps": [
            _step("CSV Cleaner", "Stripped HDR/TRL & blank lines, handled quoted/embedded commas", payload),
            _step("CSV-to-CSV Transform", "Changed delimiter , -> |, reformatted date & decimal, deduped & sorted", pipe_csv),
            _step("Delimited to Fixed-Width", "Padded columns to fixed byte widths", fixed),
        ],
    }


def _run_values_and_conditionals(payload: str) -> dict[str, Any]:
    rec = json.loads(payload)
    res = {
        "string_ops": values.transform_string(rec.get("rawName", "  Aarav Sharma  ")),
        "number_ops": values.transform_number(rec.get("rawAmount", "-1234.567"), precision=2),
        "date_ops": values.transform_dates(rec.get("dmyDate", "28-11-2026"), rec.get("utcIso", "2026-11-28T10:00:00Z")),
        "time_24h": values.transform_time_12_to_24(rec.get("time12", "02:45 PM")),
        "boolean_ops": values.transform_boolean(rec.get("active", True)),
        "null_ops": values.handle_nulls({"a": "ok", "b": None}, mode="default"),
        "unit_ops": values.convert_units(kg=2.5, km=12.0),
        "phone_norm": values.normalize_phone(rec.get("phone", "(987) 654-3210")),
        "name_split": values.split_and_combine_name(rec.get("rawName", "Aarav Sharma")),
        "conditional_result": values.apply_conditional_rules(rec),
    }
    out = json.dumps(res, indent=2)
    return {
        "output": out,
        "steps": [
            _step("Input Record", "Raw heterogeneous data types", payload),
            _step("Type & Value Converters", "Applied string, number, timezone, epoch, boolean, unit, phone, conditional rules", out),
        ],
    }


def _run_advanced_cpi_flow(payload: str) -> dict[str, Any]:
    records = json.loads(payload)
    msg = advanced.CPIMessage(body=records, headers={"X-CPI-Sender": "Mock ServerLab"}, properties={"env": "local"})
    msg = advanced.content_modifier(msg, set_headers={"X-CPI-CorrelationId": "CORR-2026-01"}, set_properties={"recordCount": len(records)})
    valid_res = advanced.validate_mandatory_json(records, ["id", "deptCode"])
    dedup_res = advanced.detect_duplicates(valid_res["valid"], key="id")
    lookup = {"IT": {"deptName": "Information Technology", "costCenter": "CC-1001"}, "FIN": {"deptName": "Finance", "costCenter": "CC-2004"}}
    enriched = advanced.enrich_records(dedup_res["unique"], lookup, key="deptCode")
    masked = advanced.mask_sensitive_data(enriched)
    routed = advanced.cpi_router(masked, key="deptCode")
    out = json.dumps({"headers": msg.headers, "properties": msg.properties, "validation": {"valid": valid_res["valid_count"], "invalid": valid_res["invalid_count"]}, "duplicates_found": len(dedup_res["duplicates"]), "routed_outputs": routed}, indent=2)
    return {
        "output": out,
        "steps": [
            _step("Content Modifier", f"Set Headers={msg.headers}, Properties={msg.properties}", records),
            _step("Mandatory Validation & Dedup", f"Valid={valid_res['valid_count']}, Invalid={valid_res['invalid_count']}, Dups={len(dedup_res['duplicates'])}", dedup_res),
            _step("Enricher + Data Masking + Router", "Enriched deptCode, masked email/salary, routed by deptCode", out),
        ],
    }


def _run_xsd_validation(payload: str) -> dict[str, Any]:
    xsd = """<?xml version="1.0" encoding="UTF-8"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:element name="Employee">
    <xs:complexType>
      <xs:sequence>
        <xs:element name="Id" type="xs:integer"/>
        <xs:element name="Name" type="xs:string"/>
        <xs:element name="Salary" type="xs:decimal"/>
      </xs:sequence>
    </xs:complexType>
  </xs:element>
</xs:schema>"""
    ok, errors = advanced.validate_xml_xsd(payload, xsd)
    res = json.dumps({"valid": ok, "errors": errors}, indent=2)
    return {
        "output": res,
        "steps": [
            _step("XML Validator (XSD)", "Compiled XSD schema via lxml.etree.XMLSchema", xsd),
            _step("Validation Result", f"valid={ok}", res),
        ],
    }


def _run_protocol_rest_to_soap_live(payload: str) -> dict[str, Any]:
    soap_req = formats.rest_json_to_soap_xml(payload, operation="CreateEmployee")
    steps = [
        _step("REST JSON Input", "Source REST payload", payload),
        _step("REST-to-SOAP Mapper", "Wrapped JSON into SOAP 1.1 Envelope", soap_req),
    ]
    try:
        resp = requests.post(
            f"{MOCK_SERVER_URL}/soap/EmployeeService",
            data=soap_req.encode("utf-8"),
            headers={"Content-Type": "text/xml; charset=utf-8", "SOAPAction": "CreateEmployee", "X-CPI-CorrelationId": "CPI-LIVE-001"},
            timeout=3,
        )
        rest_resp = formats.soap_xml_to_rest_json(resp.text)
        steps.append(_step("HTTP POST -> Mock Server SOAP Server", f"Status {resp.status_code} from {MOCK_SERVER_URL}/soap/EmployeeService", resp.text))
        steps.append(_step("SOAP-to-REST Mapper", "Extracted SOAP Body back to REST JSON", rest_resp))
        out = rest_resp
    except Exception as exc:
        out = f"SOAP Request Built (Mock Server server offline: {exc})\n\n{soap_req}"
    return {"output": out, "steps": steps}


def _run_protocol_sftp_and_odata_live(payload: str) -> dict[str, Any]:
    as_json = formats.csv_to_json(payload)
    steps = [
        _step("SFTP CSV Input", "Source CSV file content", payload),
        _step("CSV to REST JSON", "Converted CSV rows to JSON", as_json),
    ]
    try:
        r_sftp = requests.post(f"{MOCK_SERVER_URL}/sftp/files", json={"filename": "employees_inbound.csv", "content": payload}, timeout=3)
        steps.append(_step("SFTP Write -> sftp_drop/", f"Status {r_sftp.status_code}", r_sftp.text))
        r_odata = requests.get(f"{MOCK_SERVER_URL}/odata/v4/Employees", timeout=3)
        odata_obj = r_odata.json()
        rest_restructured = json.dumps({"employees": odata_obj.get("value", [])}, indent=2)
        steps.append(_step("OData v4 GET -> Mock Server", f"Fetched {len(odata_obj.get('value', []))} OData entities", r_odata.text))
        steps.append(_step("OData JSON -> REST JSON", "Stripped @odata.context and normalized array", rest_restructured))
        out = rest_restructured
    except Exception as exc:
        out = f"Offline mode ({exc})\n\n{as_json}"
    return {"output": out, "steps": steps}


SCENARIOS: dict[str, dict[str, Any]] = {
    "1_json_to_xml": {
        "section": "1. Format-to-Format",
        "title": "JSON to XML",
        "default_input": json.dumps({"employee": {"@id": "101", "firstName": "Aarav", "lastName": "Sharma", "skills": ["CPI", "XSLT"]}}, indent=2),
        "runner": _run_json_to_xml,
    },
    "1_xml_to_json": {
        "section": "1. Format-to-Format",
        "title": "XML to JSON",
        "default_input": '<?xml version="1.0" encoding="UTF-8"?>\n<employee id="101"><firstName>Aarav</firstName><skills>CPI</skills><skills>XSLT</skills></employee>',
        "runner": _run_xml_to_json,
    },
    "1_csv_to_json": {
        "section": "1. Format-to-Format",
        "title": "CSV to JSON",
        "default_input": "id,firstName,department,salary\n101,Aarav,IT,85000\n102,Priya,FIN,48000\n",
        "runner": _run_csv_to_json,
    },
    "1_json_to_csv": {
        "section": "1. Format-to-Format",
        "title": "JSON to CSV",
        "default_input": json.dumps([{"id": 101, "firstName": "Aarav", "salary": 85000}, {"id": 102, "firstName": "Priya", "salary": 48000}], indent=2),
        "runner": _run_json_to_csv,
    },
    "1_csv_to_xml": {
        "section": "1. Format-to-Format",
        "title": "CSV to XML",
        "default_input": "id,firstName,department\n101,Aarav,IT\n102,Priya,FIN\n",
        "runner": _run_csv_to_xml,
    },
    "1_xml_to_csv": {
        "section": "1. Format-to-Format",
        "title": "XML to CSV",
        "default_input": "<Employees><Employee><id>101</id><name>Aarav</name></Employee><Employee><id>102</id><name>Priya</name></Employee></Employees>",
        "runner": _run_xml_to_csv,
    },
    "1_fixed_width": {
        "section": "1. Format-to-Format",
        "title": "Fixed-Width Text to JSON & XML",
        "default_input": "00101Aarav Sharma   IT  00085000\n00102Priya Patel    FIN 00048000\n",
        "runner": _run_fixed_width_to_json_xml,
    },
    "1_edi_idoc": {
        "section": "1. Format-to-Format & 5. EDI/IDoc",
        "title": "EDI <-> JSON <-> SAP IDoc XML (ORDERS05)",
        "default_input": "BEG*00*NE*PO4500123**20261128~\nPO1*10*5*EA*199.50**VP*MAT-9001~\nPO1*20*2*EA*450.00**VP*MAT-9002~",
        "runner": _run_edi_to_idoc_and_json,
    },
    "1_excel_xlsx": {
        "section": "1. Format-to-Format",
        "title": "Excel (.xlsx) <-> JSON & XML",
        "default_input": json.dumps([{"id": "101", "name": "Aarav", "dept": "IT"}, {"id": "102", "name": "Priya", "dept": "FIN"}], indent=2),
        "runner": _run_excel_roundtrip,
    },
    "2_json_structural": {
        "section": "2. Structural (Same-Format)",
        "title": "JSON-to-JSON (Rename, Cast, Flatten, Filter, Sort, Dedup)",
        "default_input": json.dumps([
            {"id": "102", "firstName": "Priya", "middleName": "K", "salary": "48000", "address": {"city": "Mumbai"}},
            {"id": "101", "firstName": "Aarav", "middleName": "R", "salary": "85000", "address": {"city": "Bengaluru"}},
            {"id": "101", "firstName": "Aarav", "middleName": "R", "salary": "85000", "address": {"city": "Bengaluru"}},
        ], indent=2),
        "runner": _run_json_structural,
    },
    "2_xml_xslt": {
        "section": "2. Structural (Same-Format)",
        "title": "XML-to-XML + Real XSLT 1.0 (Namespaces, Attr<->Elem, Sort)",
        "default_input": '<Employees><Employee empId="102"><FirstName>Priya</FirstName><LastName>Patel</LastName><MiddleName/><Status>INACTIVE</Status></Employee><Employee empId="101"><FirstName>Aarav</FirstName><LastName>Sharma</LastName><Status>ACTIVE</Status></Employee></Employees>',
        "runner": _run_xml_structural_and_xslt,
    },
    "2_csv_structural": {
        "section": "2. Structural (Same-Format)",
        "title": "CSV-to-CSV & Flat-File (Delimiter, Header/Trailer, Fixed-Width)",
        "default_input": 'HDR|20261128\nemp_id,name,join_date,amount,temp_flag\n102,"Patel, Priya",28-11-2026,"48000,50",X\n\n101,Aarav Sharma,28-11-2026,"85000,00",Y\n101,Aarav Sharma,28-11-2026,"85000,00",Y\nTRL|2',
        "runner": _run_csv_structural,
    },
    "3_values_conditionals": {
        "section": "3. Data-Type & Conditionals",
        "title": "String, Number, Date/TZ/Epoch, Units, Phone & Conditionals",
        "default_input": json.dumps({"rawName": "  Aarav Sharma  ", "rawAmount": "-1234.567", "dmyDate": "28-11-2026", "utcIso": "2026-11-28T10:00:00Z", "time12": "02:45 PM", "active": True, "phone": "(987) 654-3210", "salary": 85000, "country": "India", "department": "IT", "status": "ACTIVE", "notes": "VIP onboarding"}, indent=2),
        "runner": _run_values_and_conditionals,
    },
    "4_advanced_cpi": {
        "section": "4. Advanced & 6. SAP CPI",
        "title": "Content Modifier, Validation, Dedup, Enricher, Masking, Router",
        "default_input": json.dumps([
            {"id": "101", "deptCode": "IT", "email": "aarav.sharma@example.com", "salary": 85000},
            {"id": "101", "deptCode": "IT", "email": "aarav.sharma@example.com", "salary": 85000},
            {"id": "", "deptCode": "FIN", "email": "missing@example.com", "salary": 40000},
            {"id": "102", "deptCode": "FIN", "email": "priya.patel@example.com", "salary": 48000},
        ], indent=2),
        "runner": _run_advanced_cpi_flow,
    },
    "6_xsd_validator": {
        "section": "4. Advanced & 6. SAP CPI",
        "title": "XML Validator (XSD Schema Check)",
        "default_input": "<Employee><Id>101</Id><Name>Aarav</Name><Salary>85000.00</Salary></Employee>",
        "runner": _run_xsd_validation,
    },
    "5_rest_soap_live": {
        "section": "5. Protocol & Live Mock Server",
        "title": "REST JSON -> SOAP XML -> Mock Server Server -> REST JSON",
        "default_input": json.dumps({"id": "101", "firstName": "Aarav", "lastName": "Sharma", "department": "IT"}, indent=2),
        "runner": _run_protocol_rest_to_soap_live,
    },
    "5_sftp_odata_live": {
        "section": "5. Protocol & Live Mock Server",
        "title": "SFTP CSV Drop + OData v4 -> REST JSON (Live Mock Server)",
        "default_input": "id,firstName,department\n101,Aarav,IT\n102,Priya,FIN\n",
        "runner": _run_protocol_sftp_and_odata_live,
    },
}


def list_scenarios() -> list[dict[str, str]]:
    return [
        {"id": sid, "section": s["section"], "title": s["title"], "default_input": s["default_input"]}
        for sid, s in SCENARIOS.items()
    ]


def run_scenario(scenario_id: str, payload: str | None = None) -> dict[str, Any]:
    if scenario_id not in SCENARIOS:
        raise KeyError(f"Unknown scenario: {scenario_id}")
    sc = SCENARIOS[scenario_id]
    inp = payload if payload is not None else sc["default_input"]
    res = sc["runner"](inp)
    return {
        "id": scenario_id,
        "section": sc["section"],
        "title": sc["title"],
        "input_bytes": len(inp.encode("utf-8")),
        "output_bytes": len(res["output"].encode("utf-8")),
        "output": res["output"],
        "steps": res["steps"],
    }
