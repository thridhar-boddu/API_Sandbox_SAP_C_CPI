"""
Local Multi-Protocol Server Simulator (based on local mock server CompleteMockDataAPI).
Runs locally on 127.0.0.1:8843 (configurable) and logs every physical HTTP/SFTP interaction.
"""
from __future__ import annotations

import datetime as _dt
import base64
import hashlib
import json
import os
import secrets
import sys
import threading
import time
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .generators import MockDataGenerator

_BASE_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
SFTP_ROOT = _BASE_DIR / "sftp_drop"
SFTP_ROOT.mkdir(parents=True, exist_ok=True)


class ServerState:
    def __init__(self) -> None:
        self.generator = MockDataGenerator()
        self.logs: list[dict] = []
        self.lock = threading.Lock()
        self.employees = [
            {"id": "101", "firstName": "Aarav", "lastName": "Sharma", "deptCode": "IT", "country": "India", "salary": 85000, "status": "ACTIVE"},
            {"id": "102", "firstName": "Priya", "lastName": "Patel", "deptCode": "FIN", "country": "India", "salary": 48000, "status": "ACTIVE"},
            {"id": "103", "firstName": "Liam", "lastName": "Smith", "deptCode": "HR", "country": "United States", "salary": 62000, "status": "INACTIVE"},
        ]
        self.departments = {
            "IT": {"deptName": "Information Technology", "costCenter": "CC-1001", "manager": "R. Iyer"},
            "FIN": {"deptName": "Finance & Accounting", "costCenter": "CC-2004", "manager": "M. Kapoor"},
            "HR": {"deptName": "Human Resources", "costCenter": "CC-3002", "manager": "S. Nair"},
        }
        self.currencies = {
            "India": {"currency": "INR", "symbol": "₹", "rateToUSD": 83.5},
            "United States": {"currency": "USD", "symbol": "$", "rateToUSD": 1.0},
            "Germany": {"currency": "EUR", "symbol": "€", "rateToUSD": 0.92},
        }
        self.tokens: dict[str, dict] = {}
        self.rate_window: list[float] = []
        self.events: list[dict] = []

    def record(self, method: str, path: str, req_headers: dict, req_body: str, status: int, resp_body: str) -> None:
        with self.lock:
            self.logs.append({
                "timestamp": _dt.datetime.now(_dt.timezone.utc).isoformat(),
                "method": method,
                "path": path,
                "status": status,
                "request_bytes": len(req_body.encode("utf-8")),
                "response_bytes": len(resp_body.encode("utf-8")),
                "request_headers": {k: v for k, v in req_headers.items() if k.lower() not in ("host", "connection", "content-length", "user-agent", "accept-encoding")},
                "request_preview": req_body[:1500],
                "response_preview": resp_body[:1500],
            })
            if len(self.logs) > 100:
                self.logs = self.logs[-100:]


def make_handler(state: ServerState):
    class MockServerHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format, *args):
            return  # silence default stderr logging

        def _read_body(self) -> str:
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length <= 0:
                return ""
            return self.rfile.read(length).decode("utf-8", errors="replace")

        def _send(self, status: int, body: str, content_type: str = "application/json; charset=utf-8", req_body: str = "") -> None:
            raw = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, SOAPAction, X-CPI-CorrelationId")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.end_headers()
            self.wfile.write(raw)
            if not self.path.startswith("/api/inspector"):
                state.record(self.command, self.path, dict(self.headers), req_body, status, body)

        def do_OPTIONS(self):
            self._send(204, "", "text/plain")

        def do_GET(self):
            parsed = urlparse(self.path)
            p = parsed.path
            qs = parse_qs(parsed.query)

            if p == "/":
                self._send(200, json.dumps({
                    "service": "Local CPI Simulator",
                    "version": "1.1.0-extracted",
                    "endpoints": [
                        "GET /health", "GET /generators", "POST /generate",
                        "GET|POST /api/rest/employees", "POST /soap/EmployeeService",
                        "GET|POST /odata/v4/Employees", "POST /sap/idoc/ORDERS05",
                        "GET /api/lookup/departments", "GET /api/lookup/currencies",
                        "GET|POST /sftp/files", "GET /api/inspector/logs",
                    ],
                }, indent=2))
                return

            if p == "/health":
                self._send(200, json.dumps({"status": "UP", "engine": "MockDataGenerator", "sftp_root": str(SFTP_ROOT)}))
                return

            if p == "/generators":
                self._send(200, json.dumps(state.generator.catalog(), indent=2))
                return

            if p == "/api/inspector/logs":
                with state.lock:
                    self._send(200, json.dumps({"count": len(state.logs), "logs": list(reversed(state.logs))}, indent=2))
                return

            if p == "/api/rest/employees":
                accept = self.headers.get("Accept", "")
                if "xml" in accept.lower() or qs.get("format", [""])[0].lower() == "xml":
                    root = ET.Element("Employees")
                    for emp in state.employees:
                        el = ET.SubElement(root, "Employee")
                        for k, v in emp.items():
                            c = ET.SubElement(el, k)
                            c.text = str(v)
                    ET.indent(root, space="  ")
                    self._send(200, ET.tostring(root, encoding="unicode"), "application/xml; charset=utf-8")
                else:
                    self._send(200, json.dumps({"employees": state.employees}, indent=2))
                return

            if p == "/odata/v4/Employees":
                self._send(200, json.dumps({
                    "@odata.context": "http://127.0.0.1:8843/odata/v4/$metadata#Employees",
                    "value": [
                        {
                            "EmployeeID": e["id"],
                            "FullName": f"{e['firstName']} {e['lastName']}",
                            "DepartmentCode": e["deptCode"],
                            "Country": e["country"],
                            "Salary": e["salary"],
                            "Status": e["status"],
                        }
                        for e in state.employees
                    ],
                }, indent=2))
                return

            if p == "/api/lookup/departments":
                code = qs.get("code", [None])[0]
                if code:
                    res = state.departments.get(code.upper(), {"deptName": "Unknown", "costCenter": "CC-9999", "manager": "Unassigned"})
                    self._send(200, json.dumps({"code": code.upper(), **res}, indent=2))
                else:
                    self._send(200, json.dumps(state.departments, indent=2))
                return

            if p == "/api/lookup/currencies":
                self._send(200, json.dumps(state.currencies, indent=2))
                return

            if p == "/sftp/files":
                files = []
                for fpath in sorted(SFTP_ROOT.glob("*")):
                    if fpath.is_file():
                        files.append({"name": fpath.name, "size_bytes": fpath.stat().st_size, "path": str(fpath)})
                self._send(200, json.dumps({"sftp_directory": str(SFTP_ROOT), "files": files}, indent=2))
                return

            if p == "/eventmesh/events":
                topic = qs.get("topic", [None])[0]
                evts = [e for e in state.events if not topic or e["topic"] == topic]
                self._send(200, json.dumps({"count": len(evts), "events": evts}, indent=2))
                return

            if p == "/api/secure/employees":
                auth = self.headers.get("Authorization", "")
                ok = False
                if auth.startswith("Bearer ") and auth[7:] in state.tokens:
                    ok = True
                elif auth.startswith("Basic "):
                    try:
                        decoded = base64.b64decode(auth[6:]).decode("utf-8")
                        ok = decoded == "cpi_user:cpi_pass"
                    except Exception:
                        ok = False
                if not ok:
                    self._send(401, json.dumps({"error": "Unauthorized: provide valid Bearer token from /oauth/token or Basic cpi_user:cpi_pass"}))
                    return
                self._send(200, json.dumps({"authenticated": True, "employees": state.employees}, indent=2))
                return

            if p == "/apimgmt/v1/employees":
                api_key = self.headers.get("x-api-key", "")
                if api_key != "cpi-sandbox-key":
                    self._send(403, json.dumps({"fault": {"code": "POL-APIKEY-403", "message": "Invalid or missing x-api-key (use cpi-sandbox-key)"}}))
                    return
                now = time.time()
                state.rate_window = [t for t in state.rate_window if now - t < 60.0]
                if len(state.rate_window) >= 10:
                    self._send(429, json.dumps({"fault": {"code": "POL-RATELIMIT-429", "message": "Rate limit exceeded (10 req/min)"}}))
                    return
                state.rate_window.append(now)
                self._send(200, json.dumps({"apiProxy": "Employees-v1", "rateRemaining": 10 - len(state.rate_window), "employees": state.employees}, indent=2))
                return

            self._send(404, json.dumps({"error": f"Unknown GET endpoint: {p}"}))

        def do_POST(self):
            parsed = urlparse(self.path)
            p = parsed.path
            body = self._read_body()

            if p == "/api/inspector/clear":
                with state.lock:
                    state.logs.clear()
                self._send(200, json.dumps({"cleared": True}), req_body=body)
                return

            if p == "/generate":
                try:
                    req = json.loads(body) if body else {}
                except json.JSONDecodeError as exc:
                    self._send(400, json.dumps({"error": f"Invalid JSON: {exc}"}), req_body=body)
                    return
                result = state.generator.generate(req)
                self._send(200, json.dumps(result, indent=2), req_body=body)
                return

            if p == "/api/rest/employees":
                try:
                    payload = json.loads(body) if body else {}
                except json.JSONDecodeError as exc:
                    self._send(400, json.dumps({"error": f"Invalid JSON: {exc}"}), req_body=body)
                    return
                self._send(201, json.dumps({
                    "status": "CREATED",
                    "adapter": "REST_JSON",
                    "received": payload,
                    "timestamp": _dt.datetime.now(_dt.timezone.utc).isoformat(),
                }, indent=2), req_body=body)
                return

            if p == "/soap/EmployeeService":
                try:
                    root = ET.fromstring(body)
                except ET.ParseError as exc:
                    fault = (
                        '<?xml version="1.0" encoding="UTF-8"?>'
                        '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/">'
                        '<soapenv:Body><soapenv:Fault><faultcode>soapenv:Client</faultcode>'
                        f'<faultstring>Malformed SOAP XML: {exc}</faultstring></soapenv:Fault></soapenv:Body></soapenv:Envelope>'
                    )
                    self._send(400, fault, "text/xml; charset=utf-8", req_body=body)
                    return

                # Extract first child of Body
                body_el = None
                for el in root.iter():
                    if el.tag.endswith("Body"):
                        body_el = el
                        break
                op_name = body_el[0].tag.split("}")[-1] if (body_el is not None and len(body_el) > 0) else "UnknownOperation"
                resp_xml = (
                    '<?xml version="1.0" encoding="UTF-8"?>\n'
                    '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:emp="http://sandbox.local/employee">\n'
                    '  <soapenv:Body>\n'
                    f'    <emp:{op_name}Response>\n'
                    '      <emp:Status>SUCCESS</emp:Status>\n'
                    f'      <emp:CorrelationId>{self.headers.get("X-CPI-CorrelationId", "SIM-1001")}</emp:CorrelationId>\n'
                    f'      <emp:ProcessedAt>{_dt.datetime.now(_dt.timezone.utc).isoformat()}</emp:ProcessedAt>\n'
                    f'    </emp:{op_name}Response>\n'
                    '  </soapenv:Body>\n'
                    '</soapenv:Envelope>'
                )
                self._send(200, resp_xml, "text/xml; charset=utf-8", req_body=body)
                return

            if p == "/odata/v4/Employees":
                try:
                    payload = json.loads(body) if body else {}
                except json.JSONDecodeError as exc:
                    self._send(400, json.dumps({"error": f"Invalid OData JSON: {exc}"}), req_body=body)
                    return
                self._send(201, json.dumps({
                    "@odata.context": "http://127.0.0.1:8843/odata/v4/$metadata#Employees/$entity",
                    "status": "UPSERTED",
                    "entity": payload,
                }, indent=2), req_body=body)
                return

            if p == "/sap/idoc/ORDERS05":
                try:
                    root = ET.fromstring(body)
                except ET.ParseError as exc:
                    self._send(400, json.dumps({"error": f"Invalid IDoc XML: {exc}"}), req_body=body)
                    return
                has_dc40 = any(el.tag.endswith("EDI_DC40") for el in root.iter())
                items = sum(1 for el in root.iter() if el.tag.endswith("E1EDP01"))
                self._send(200, json.dumps({
                    "idocType": "ORDERS05",
                    "status": "53_APPLICATION_DOCUMENT_POSTED" if has_dc40 else "51_MISSING_EDI_DC40",
                    "hasControlRecord": has_dc40,
                    "lineItemCount": items,
                }, indent=2), req_body=body)
                return

            if p == "/sftp/files":
                try:
                    req = json.loads(body) if body else {}
                except json.JSONDecodeError as exc:
                    self._send(400, json.dumps({"error": f"Invalid JSON: {exc}"}), req_body=body)
                    return
                fname = os.path.basename(req.get("filename", "output.txt"))
                content = req.get("content", "")
                target = SFTP_ROOT / fname
                target.write_text(content, encoding="utf-8")
                self._send(201, json.dumps({
                    "status": "WRITTEN_TO_SFTP",
                    "filename": fname,
                    "physical_path": str(target),
                    "bytes": len(content.encode("utf-8")),
                }, indent=2), req_body=body)
                return

            if p == "/oauth/token":
                qs_form = parse_qs(body)
                cid = qs_form.get("client_id", [""])[0]
                csec = qs_form.get("client_secret", [""])[0]
                if cid != "cpi-client" or csec != "cpi-secret":
                    self._send(401, json.dumps({"error": "invalid_client", "hint": "Use client_id=cpi-client, client_secret=cpi-secret"}), req_body=body)
                    return
                tok = "eyJ." + secrets.token_urlsafe(24)
                state.tokens[tok] = {"client_id": cid, "scope": qs_form.get("scope", ["read"])[0], "issued_at": _dt.datetime.now(_dt.timezone.utc).isoformat()}
                self._send(200, json.dumps({"access_token": tok, "token_type": "Bearer", "expires_in": 3600}, indent=2), req_body=body)
                return

            if p == "/eventmesh/publish":
                req = json.loads(body) if body else {}
                evt = {"topic": req.get("topic", "sap/emp/created"), "payload": req.get("payload", {}), "published_at": _dt.datetime.now(_dt.timezone.utc).isoformat()}
                state.events.append(evt)
                self._send(202, json.dumps({"status": "PUBLISHED", "event": evt}, indent=2), req_body=body)
                return

            if p == "/as2/receive":
                mic = base64.b64encode(hashlib.sha256(body.encode("utf-8")).digest()).decode("ascii")
                mdn = f"AS2-MDN: Disposition: automatic-action/MDN-sent-automatically; processed\nReceived-Content-MIC: {mic}, sha256\nMessage-ID: <mdn-{secrets.token_hex(6)}@sandbox.local>"
                self._send(200, mdn, "message/disposition-notification", req_body=body)
                return

            if p == "/odata/v2/$batch":
                self._send(200, json.dumps({"batchStatus": "202 Accepted", "responses": [{"status": 200, "d": {"results": state.employees}}]}, indent=2), req_body=body)
                return

            self._send(404, json.dumps({"error": f"Unknown POST endpoint: {p}"}), req_body=body)

    return MockServerHandler


def start_mock_server(host: str = "127.0.0.1", port: int = 8843) -> tuple[ThreadingHTTPServer, ServerState]:
    state = ServerState()
    httpd = ThreadingHTTPServer((host, port), make_handler(state))
    return httpd, state


if __name__ == "__main__":
    server, _ = start_mock_server("127.0.0.1", 8843)
    print("Local CPI Simulator listening on http://127.0.0.1:8843")
    server.serve_forever()
