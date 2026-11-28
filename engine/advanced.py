"""
Section 4 & 6: Advanced Integration Transformations & SAP CPI Components.
Includes Content Modifier, Value Mapping, Router, General/Iterating Splitter,
Gather, Aggregator, Filter, Enricher, Data Masking, XSD & JSON Validation,
One-to-Many / Many-to-One, and Duplicate Detection.
"""
from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, field
from typing import Any
from lxml import etree


@dataclass
class CPIMessage:
    """Models an SAP CPI Exchange / Message with Headers, Properties, and Body."""
    body: Any
    headers: dict[str, str] = field(default_factory=dict)
    properties: dict[str, Any] = field(default_factory=dict)


def content_modifier(msg: CPIMessage, set_headers: dict[str, str] | None = None, set_properties: dict[str, Any] | None = None, body_template: str | None = None) -> CPIMessage:
    out = CPIMessage(body=copy.deepcopy(msg.body), headers=dict(msg.headers), properties=dict(msg.properties))
    if set_headers:
        out.headers.update(set_headers)
    if set_properties:
        out.properties.update(set_properties)
    if body_template is not None:
        out.body = body_template.replace("${in.body}", out.body if isinstance(out.body, str) else json.dumps(out.body))
    return out


def value_mapping(code: str, table: dict[str, str], default: str = "UNKNOWN") -> str:
    return table.get(code, default)


def cpi_router(records: list[dict[str, Any]], key: str = "department") -> dict[str, list[dict[str, Any]]]:
    routes: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        route_key = str(rec.get(key, "DEFAULT"))
        routes.setdefault(route_key, []).append(rec)
    return routes


def general_splitter(xml_text: str, xpath_expr: str = ".//Employee") -> list[str]:
    """Preserves outer envelope/root around each split element."""
    root = etree.fromstring(xml_text.encode("utf-8"))
    items = root.xpath(xpath_expr)
    chunks = []
    for item in items:
        wrapper = etree.Element(root.tag, nsmap=root.nsmap)
        wrapper.append(copy.deepcopy(item))
        chunks.append(etree.tostring(wrapper, pretty_print=True, encoding="unicode"))
    return chunks


def iterating_splitter(xml_text: str, xpath_expr: str = ".//Employee") -> list[str]:
    """Emits each individual matching element without outer wrapper."""
    root = etree.fromstring(xml_text.encode("utf-8"))
    return [etree.tostring(copy.deepcopy(item), pretty_print=True, encoding="unicode") for item in root.xpath(xpath_expr)]


def gather_xml(chunks: list[str], root_tag: str = "Employees") -> str:
    root = etree.Element(root_tag)
    for chunk in chunks:
        el = etree.fromstring(chunk.encode("utf-8"))
        root.append(el)
    return etree.tostring(root, pretty_print=True, xml_declaration=True, encoding="UTF-8").decode("utf-8")


def aggregate_by_key(records: list[dict[str, Any]], group_key: str) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        grouped.setdefault(str(rec.get(group_key, "OTHER")), []).append(rec)
    return grouped


def enrich_records(records: list[dict[str, Any]], lookup: dict[str, dict[str, Any]], key: str = "deptCode") -> list[dict[str, Any]]:
    enriched = []
    for rec in records:
        r = dict(rec)
        extra = lookup.get(str(r.get(key, "")), {})
        r.update(extra)
        enriched.append(r)
    return enriched


def mask_sensitive_data(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    masked = []
    for rec in records:
        r = dict(rec)
        if "email" in r and isinstance(r["email"], str) and "@" in r["email"]:
            user, dom = r["email"].split("@", 1)
            r["email"] = f"{user[:2]}***@{dom}"
        if "ssn" in r and isinstance(r["ssn"], str):
            r["ssn"] = re.sub(r"\d(?=\d{4})", "*", r["ssn"])
        if "salary" in r:
            r["salary"] = "***REDACTED***"
        masked.append(r)
    return masked


def one_to_many(order: dict[str, Any]) -> list[dict[str, Any]]:
    header_id = order.get("orderId")
    customer = order.get("customer")
    return [
        {"orderId": header_id, "customer": customer, **line}
        for line in order.get("items", [])
    ]


def many_to_one(lines: list[dict[str, Any]]) -> dict[str, Any]:
    if not lines:
        return {}
    return {
        "orderId": lines[0].get("orderId"),
        "customer": lines[0].get("customer"),
        "items": [{k: v for k, v in ln.items() if k not in ("orderId", "customer")} for ln in lines],
    }


def validate_xml_xsd(xml_text: str, xsd_text: str) -> tuple[bool, list[str]]:
    try:
        xsd_doc = etree.fromstring(xsd_text.encode("utf-8"))
        schema = etree.XMLSchema(xsd_doc)
        xml_doc = etree.fromstring(xml_text.encode("utf-8"))
        valid = schema.validate(xml_doc)
        errors = [str(e) for e in schema.error_log]
        return valid, errors
    except Exception as exc:
        return False, [str(exc)]


def validate_mandatory_json(records: list[dict[str, Any]], required_fields: list[str]) -> dict[str, Any]:
    valid_recs = []
    invalid_recs = []
    for idx, rec in enumerate(records):
        missing = [f for f in required_fields if rec.get(f) in (None, "")]
        if missing:
            invalid_recs.append({"index": idx, "missing": missing, "record": rec})
        else:
            valid_recs.append(rec)
    return {"valid_count": len(valid_recs), "invalid_count": len(invalid_recs), "valid": valid_recs, "invalid": invalid_recs}


def detect_duplicates(records: list[dict[str, Any]], key: str = "id") -> dict[str, Any]:
    seen = set()
    unique = []
    dups = []
    for r in records:
        k = r.get(key)
        if k in seen:
            dups.append(r)
        else:
            seen.add(k)
            unique.append(r)
    return {"unique": unique, "duplicates": dups}
