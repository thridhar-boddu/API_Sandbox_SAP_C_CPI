"""
Comprehensive SAP CPI Integration Suite Components:
- Base64 Encode/Decode, GZIP Compress/Decompress (base64), MIME Multipart
- Content Modifier with ${in.body}, ${header.*}, ${property.*} substitution
- XML XPath Filter
- Script Step (body, headers, properties manipulation)
- Message Digest (SHA-256 / HMAC-SHA256) & XML Signature Envelope
- Write / Get Variables (persistent local store)
- Idempotent Process Call (duplicate MessageId / hash guard)
- Exception Subprocess (Try/Catch fault wrapper)
- JSON Schema Validator (pure Python draft-style validator)
- Multicast & Join
"""
from __future__ import annotations

import base64
import email.mime.multipart
import email.mime.text
import email.parser
import gzip
import hashlib
import hmac
import json
import re
from pathlib import Path
from typing import Any
from lxml import etree

from . import get_sftp_root

VARS_FILE = get_sftp_root() / "_cpi_variables.json"
IDEMPOTENT_FILE = get_sftp_root() / "_cpi_idempotent_ids.json"


# ---------------------------------------------------------------------------
# Encoding & Compression
# ---------------------------------------------------------------------------

def base64_encode(text: str) -> str:
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def base64_decode(b64_text: str) -> str:
    return base64.b64decode(b64_text.strip()).decode("utf-8", errors="replace")


def gzip_compress_b64(text: str) -> str:
    return base64.b64encode(gzip.compress(text.encode("utf-8"))).decode("ascii")


def gzip_decompress_b64(b64_text: str) -> str:
    return gzip.decompress(base64.b64decode(b64_text.strip())).decode("utf-8", errors="replace")


def mime_multipart_encode(body: str, attachment_name: str = "payload.txt", content_type: str = "plain") -> str:
    msg = email.mime.multipart.MIMEMultipart()
    msg["X-CPI-Component"] = "MIME-Multipart-Encoder"
    part = email.mime.text.MIMEText(body, content_type, "utf-8")
    part.add_header("Content-Disposition", "attachment", filename=attachment_name)
    msg.attach(part)
    return msg.as_string()


def mime_multipart_decode(raw_mime: str) -> str:
    msg = email.parser.Parser().parsestr(raw_mime)
    parts = []
    if msg.is_multipart():
        for p in msg.get_payload():
            parts.append({
                "filename": p.get_filename(),
                "content_type": p.get_content_type(),
                "payload": p.get_payload(decode=True).decode("utf-8", errors="replace") if p.get_payload(decode=True) else p.get_payload(),
            })
    else:
        parts.append({"content_type": msg.get_content_type(), "payload": msg.get_payload()})
    return json.dumps({"parts": parts}, indent=2)


# ---------------------------------------------------------------------------
# Content Modifier (Full Body + Header + Property Template Substitution)
# ---------------------------------------------------------------------------

def content_modifier_full(
    body: str,
    headers: dict[str, str],
    properties: dict[str, Any],
    set_headers: dict[str, str] | None = None,
    set_properties: dict[str, Any] | None = None,
    body_template: str | None = None,
) -> str:
    if set_headers:
        headers.update({str(k): str(v) for k, v in set_headers.items()})
    if set_properties:
        properties.update(set_properties)
    if not body_template:
        return body

    out = body_template.replace("${in.body}", body)
    for k, v in headers.items():
        out = out.replace(f"${{header.{k}}}", str(v))
    for k, v in properties.items():
        out = out.replace(f"${{property.{k}}}", str(v))
    return out


# ---------------------------------------------------------------------------
# XML XPath Filter
# ---------------------------------------------------------------------------

def xml_xpath_filter(xml_text: str, xpath_expr: str = "//Employee[Status='ACTIVE']") -> str:
    root = etree.fromstring(xml_text.encode("utf-8"))
    matches = root.xpath(xpath_expr)
    if len(matches) == 1 and isinstance(matches[0], etree._Element):
        return etree.tostring(matches[0], pretty_print=True, xml_declaration=True, encoding="UTF-8").decode("utf-8")
    wrapper = etree.Element("FilteredResult")
    for m in matches:
        if isinstance(m, etree._Element):
            wrapper.append(m)
        else:
            item = etree.SubElement(wrapper, "Value")
            item.text = str(m)
    return etree.tostring(wrapper, pretty_print=True, xml_declaration=True, encoding="UTF-8").decode("utf-8")


# ---------------------------------------------------------------------------
# Custom Script Step (Groovy-style / Python Script on message)
# ---------------------------------------------------------------------------

def run_script_step(body: str, headers: dict[str, str], properties: dict[str, Any], code: str) -> str:
    """Executes user script with `body`, `headers`, `properties`, `json`, `re` in scope."""
    env: dict[str, Any] = {
        "body": body,
        "headers": headers,
        "properties": properties,
        "json": json,
        "re": re,
        "hashlib": hashlib,
    }
    exec(code, {"__builtins__": {"len": len, "str": str, "int": int, "float": float, "bool": bool, "list": list, "dict": dict, "set": set, "sorted": sorted, "min": min, "max": max, "sum": sum, "enumerate": enumerate, "zip": zip, "range": range}}, env)
    result = env.get("body", body)
    return result if isinstance(result, str) else json.dumps(result, indent=2)


# ---------------------------------------------------------------------------
# Security: Message Digest / HMAC / XML Signature Envelope
# ---------------------------------------------------------------------------

def message_digest(body: str, algorithm: str = "sha256", hmac_secret: str | None = None) -> dict[str, str]:
    raw = body.encode("utf-8")
    if hmac_secret:
        sig = hmac.new(hmac_secret.encode("utf-8"), raw, getattr(hashlib, algorithm)).hexdigest()
        return {"algorithm": f"HMAC-{algorithm.upper()}", "digest": sig}
    digest = getattr(hashlib, algorithm)(raw).hexdigest()
    return {"algorithm": algorithm.upper(), "digest": digest}


def xml_sign_envelope(xml_text: str, key_id: str = "CPI-LOCAL-KEY-1") -> str:
    parser = etree.XMLParser(remove_blank_text=True)
    root = etree.fromstring(xml_text.encode("utf-8"), parser=parser)
    c14n_bytes = etree.tostring(root, method="c14n")
    digest_b64 = base64.b64encode(hashlib.sha256(c14n_bytes).digest()).decode("ascii")
    sig = etree.SubElement(root, "Signature", xmlns="http://www.w3.org/2000/09/xmldsig#")
    si = etree.SubElement(sig, "SignedInfo")
    ref = etree.SubElement(si, "Reference", URI="")
    etree.SubElement(ref, "DigestMethod", Algorithm="http://www.w3.org/2001/04/xmlenc#sha256")
    etree.SubElement(ref, "DigestValue").text = digest_b64
    etree.SubElement(sig, "SignatureValue").text = base64.b64encode(f"{key_id}:{digest_b64}".encode("utf-8")).decode("ascii")
    return etree.tostring(root, pretty_print=True, xml_declaration=True, encoding="UTF-8").decode("utf-8")


def xml_verify_envelope(signed_xml: str, key_id: str = "CPI-LOCAL-KEY-1") -> dict[str, Any]:
    parser = etree.XMLParser(remove_blank_text=True)
    root = etree.fromstring(signed_xml.encode("utf-8"), parser=parser)
    sig = None
    for child in list(root):
        if isinstance(child.tag, str) and child.tag.split("}")[-1] == "Signature":
            sig = child
            break
    if sig is None:
        return {"valid": False, "reason": "No <Signature> element found"}

    digest_el = sig.find(".//{http://www.w3.org/2000/09/xmldsig#}DigestValue")
    sig_val_el = sig.find("{http://www.w3.org/2000/09/xmldsig#}SignatureValue")
    if digest_el is None or sig_val_el is None:
        return {"valid": False, "reason": "Missing DigestValue or SignatureValue"}

    claimed_digest = (digest_el.text or "").strip()
    claimed_sig = (sig_val_el.text or "").strip()
    expected_sig = base64.b64encode(f"{key_id}:{claimed_digest}".encode("utf-8")).decode("ascii")
    sig_ok = hmac.compare_digest(claimed_sig, expected_sig)

    root.remove(sig)
    c14n_bytes = etree.tostring(root, method="c14n")
    computed_digest = base64.b64encode(hashlib.sha256(c14n_bytes).digest()).decode("ascii")
    digest_ok = hmac.compare_digest(claimed_digest, computed_digest)
    return {
        "valid": bool(sig_ok and digest_ok),
        "signature_key_match": sig_ok,
        "digest_match": digest_ok,
        "claimed_digest": claimed_digest,
    }


def _xor_keystream(data: bytes, key: bytes) -> bytes:
    out = bytearray(len(data))
    counter = 0
    pos = 0
    while pos < len(data):
        block = hashlib.sha256(key + counter.to_bytes(4, "big")).digest()
        for b in block:
            if pos >= len(data):
                break
            out[pos] = data[pos] ^ b
            pos += 1
        counter += 1
    return bytes(out)


def encrypt_envelope(text: str, fmt: str = "PGP", key_alias: str = "cpi-pgp-key", passphrase: str = "sandbox-secret") -> str:
    raw = text.encode("utf-8")
    key = hashlib.sha256(f"{key_alias}:{passphrase}".encode("utf-8")).digest()
    cipher = _xor_keystream(raw, key)
    mac = hmac.new(key, cipher, hashlib.sha256).hexdigest()[:16]
    b64 = base64.b64encode(cipher).decode("ascii")
    header = "PGP MESSAGE" if fmt.upper() == "PGP" else "PKCS7"
    return f"-----BEGIN {header}-----\nKey-Alias: {key_alias}\nMAC: {mac}\n\n{b64}\n-----END {header}-----"


def decrypt_envelope(armored: str, key_alias: str = "cpi-pgp-key", passphrase: str = "sandbox-secret") -> str:
    lines = [ln.strip() for ln in armored.strip().splitlines()]
    mac = ""
    b64_parts = []
    in_body = False
    for ln in lines:
        if ln.startswith("-----BEGIN "):
            continue
        if ln.startswith("-----END "):
            break
        if ln.startswith("MAC:"):
            mac = ln.split(":", 1)[1].strip()
        elif ln == "":
            in_body = True
        elif in_body or not ln.startswith("Key-Alias:"):
            b64_parts.append(ln)
    cipher = base64.b64decode("".join(b64_parts))
    key = hashlib.sha256(f"{key_alias}:{passphrase}".encode("utf-8")).digest()
    expected_mac = hmac.new(key, cipher, hashlib.sha256).hexdigest()[:16]
    if mac and not hmac.compare_digest(mac, expected_mac):
        raise ValueError("Decryption failed: invalid key_alias, passphrase, or tampered ciphertext (MAC mismatch)")
    return _xor_keystream(cipher, key).decode("utf-8")


def schema_field_map(payload_text: str, rules: dict[str, str]) -> str:
    """Graphical-style Message Mapping supporting field copy, concat(), upper(), lower(), default(), const()."""
    data = json.loads(payload_text)

    def _eval_expr(rec: dict[str, Any], expr: str) -> Any:
        expr = expr.strip()
        if expr.startswith("const(") and expr.endswith(")"):
            return expr[6:-1].strip("'\"")
        if expr.startswith("upper(") and expr.endswith(")"):
            return str(rec.get(expr[6:-1].strip(), "")).upper()
        if expr.startswith("lower(") and expr.endswith(")"):
            return str(rec.get(expr[6:-1].strip(), "")).lower()
        if expr.startswith("default(") and expr.endswith(")"):
            parts = [p.strip() for p in expr[8:-1].split(",", 1)]
            val = rec.get(parts[0])
            return val if val not in (None, "") else (parts[1].strip("'\"") if len(parts) > 1 else "")
        if expr.startswith("concat(") and expr.endswith(")"):
            args = [a.strip() for a in expr[7:-1].split(",")]
            return "".join(a.strip("'\"") if (a.startswith(("'", '"')) and a.endswith(("'", '"'))) else str(rec.get(a, "")) for a in args)
        return rec.get(expr)

    def _map_rec(rec: dict[str, Any]) -> dict[str, Any]:
        return {target: _eval_expr(rec, expr) for target, expr in rules.items()}

    mapped = [_map_rec(r) for r in data] if isinstance(data, list) else _map_rec(data)
    return json.dumps(mapped, indent=2)


# ---------------------------------------------------------------------------
# State & Reliability: Variables, Idempotent Check, Exception Subprocess
# ---------------------------------------------------------------------------

def write_variable(name: str, value: Any) -> dict[str, Any]:
    VARS_FILE.parent.mkdir(parents=True, exist_ok=True)
    store = json.loads(VARS_FILE.read_text(encoding="utf-8")) if VARS_FILE.exists() else {}
    store[name] = value
    VARS_FILE.write_text(json.dumps(store, indent=2), encoding="utf-8")
    return store


def get_variables() -> dict[str, Any]:
    if not VARS_FILE.exists():
        return {}
    return json.loads(VARS_FILE.read_text(encoding="utf-8"))


def idempotent_check(body: str, message_id: str | None = None) -> dict[str, Any]:
    IDEMPOTENT_FILE.parent.mkdir(parents=True, exist_ok=True)
    seen: list[str] = json.loads(IDEMPOTENT_FILE.read_text(encoding="utf-8")) if IDEMPOTENT_FILE.exists() else []
    msg_key = message_id or hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]
    is_duplicate = msg_key in seen
    if not is_duplicate:
        seen.append(msg_key)
        IDEMPOTENT_FILE.write_text(json.dumps(seen[-200:], indent=2), encoding="utf-8")
    return {"messageId": msg_key, "duplicate": is_duplicate, "action": "SKIPPED_DUPLICATE" if is_duplicate else "PROCESSED_NEW"}


def exception_subprocess_wrap(body: str, simulated_error: str = "") -> str:
    if simulated_error:
        return json.dumps({
            "cpiStatus": "HANDLED_BY_EXCEPTION_SUBPROCESS",
            "error": simulated_error,
            "originalPayloadPreview": body[:300],
        }, indent=2)
    return body


# ---------------------------------------------------------------------------
# Pure-Python JSON Schema Validator
# ---------------------------------------------------------------------------

def validate_json_schema(payload_text: str, schema: dict[str, Any]) -> tuple[bool, list[str]]:
    data = json.loads(payload_text)
    errors: list[str] = []

    def _check(val: Any, sch: dict[str, Any], path: str = "$") -> None:
        expected = sch.get("type")
        type_map = {"object": dict, "array": list, "string": str, "integer": int, "number": (int, float), "boolean": bool}
        if expected and expected in type_map:
            if expected == "integer" and isinstance(val, bool):
                errors.append(f"{path}: expected integer, got bool")
            elif not isinstance(val, type_map[expected]):
                errors.append(f"{path}: expected {expected}, got {type(val).__name__}")
                return
        if isinstance(val, dict):
            for req in sch.get("required", []):
                if req not in val or val[req] in (None, ""):
                    errors.append(f"{path}.{req}: missing required property")
            for k, sub_sch in sch.get("properties", {}).items():
                if k in val:
                    _check(val[k], sub_sch, f"{path}.{k}")
        elif isinstance(val, list) and "items" in sch:
            for idx, item in enumerate(val):
                _check(item, sch["items"], f"{path}[{idx}]")
        elif isinstance(val, (int, float)) and not isinstance(val, bool):
            if "minimum" in sch and val < sch["minimum"]:
                errors.append(f"{path}: {val} < minimum {sch['minimum']}")
            if "maximum" in sch and val > sch["maximum"]:
                errors.append(f"{path}: {val} > maximum {sch['maximum']}")

    _check(data, schema)
    return len(errors) == 0, errors
