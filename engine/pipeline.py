"""
Composable Step-by-Step Pipeline Engine.
Every single transformation from Sections 1-6 is individually selectable
and composable in any order, capturing exact before/after bytes, headers,
properties, and line-level diff at every step.
"""
from __future__ import annotations

import base64
import difflib
import json
from typing import Any
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from lxml import etree
import requests

from . import advanced, cpi_components, cpi_groovy_shim, cpi_persistence, cpi_security, formats, get_sftp_root, structural, values

MOCK_SERVER_URL = "http://127.0.0.1:8843"


AVAILABLE_STEPS: list[dict[str, Any]] = [
    # 1. Format-to-Format
    {"cat": "1. Format-to-Format", "op": "json_to_xml", "label": "JSON → XML", "default_params": {"root_tag": "root"}},
    {"cat": "1. Format-to-Format", "op": "xml_to_json", "label": "XML → JSON", "default_params": {"include_root": True}},
    {"cat": "1. Format-to-Format", "op": "csv_to_json", "label": "CSV → JSON", "default_params": {"delimiter": ","}},
    {"cat": "1. Format-to-Format", "op": "json_to_csv", "label": "JSON → CSV", "default_params": {"delimiter": ","}},
    {"cat": "1. Format-to-Format", "op": "csv_to_xml", "label": "CSV → XML", "default_params": {"root_tag": "records", "row_tag": "record", "delimiter": ","}},
    {"cat": "1. Format-to-Format", "op": "xml_to_csv", "label": "XML → CSV", "default_params": {"delimiter": ","}},
    {"cat": "1. Format-to-Format", "op": "fixed_to_json", "label": "Fixed-Width → JSON", "default_params": {"spec": [["empId", 5], ["name", 15], ["dept", 4], ["salary", 8]]}},
    {"cat": "1. Format-to-Format", "op": "fixed_to_xml", "label": "Fixed-Width → XML", "default_params": {"spec": [["empId", 5], ["name", 15], ["dept", 4], ["salary", 8]]}},
    {"cat": "1. Format-to-Format", "op": "json_to_fixed", "label": "JSON → Fixed-Width", "default_params": {"spec": [["empId", 5], ["name", 15], ["dept", 4], ["salary", 8]]}},
    {"cat": "1. Format-to-Format", "op": "edi_to_json", "label": "EDI → JSON", "default_params": {"seg_sep": "~", "elem_sep": "*"}},
    {"cat": "1. Format-to-Format", "op": "json_to_edi", "label": "JSON → EDI", "default_params": {"seg_sep": "~", "elem_sep": "*"}},
    {"cat": "1. Format-to-Format", "op": "edi_to_idoc", "label": "EDI → SAP IDoc XML (ORDERS05)", "default_params": {"seg_sep": "~", "elem_sep": "*"}},
    {"cat": "1. Format-to-Format", "op": "idoc_to_edi", "label": "SAP IDoc XML → EDI", "default_params": {"seg_sep": "~", "elem_sep": "*"}},
    {"cat": "1. Format-to-Format", "op": "json_to_xlsx", "label": "JSON → Excel (.xlsx base64)", "default_params": {}},
    {"cat": "1. Format-to-Format", "op": "xlsx_to_json", "label": "Excel (.xlsx base64) → JSON", "default_params": {}},
    {"cat": "1. Format-to-Format", "op": "rest_to_soap", "label": "REST JSON → SOAP XML", "default_params": {"operation": "CreateEmployee"}},
    {"cat": "1. Format-to-Format", "op": "soap_to_rest", "label": "SOAP XML → REST JSON", "default_params": {}},
    {"cat": "1. Format-to-Format", "op": "odata_to_rest", "label": "OData JSON → REST JSON", "default_params": {}},
    {"cat": "1. Format-to-Format", "op": "rest_to_odata", "label": "REST JSON → OData Entity", "default_params": {"entity_set": "Employees"}},

    # 2A. JSON-to-JSON (Individual)
    {"cat": "2A. JSON-to-JSON", "op": "json_rename", "label": "Rename Fields", "default_params": {"mapping": {"firstName": "givenName"}}},
    {"cat": "2A. JSON-to-JSON", "op": "json_remove", "label": "Remove Fields", "default_params": {"fields": ["middleName"]}},
    {"cat": "2A. JSON-to-JSON", "op": "json_add", "label": "Add Fields", "default_params": {"additions": {"country": "India"}}},
    {"cat": "2A. JSON-to-JSON", "op": "json_cast", "label": "Change Data Types", "default_params": {"casts": {"salary": "int"}}},
    {"cat": "2A. JSON-to-JSON", "op": "json_flatten", "label": "Flatten Nested JSON", "default_params": {"sep": "."}},
    {"cat": "2A. JSON-to-JSON", "op": "json_nest", "label": "Nest Flat JSON", "default_params": {"sep": "."}},
    {"cat": "2A. JSON-to-JSON", "op": "json_merge_objects", "label": "Merge Objects", "default_params": {"extra": {"department": "IT"}}},
    {"cat": "2A. JSON-to-JSON", "op": "json_split_object", "label": "Split Object into Groups", "default_params": {"groups": {"employee": ["id", "firstName"], "payroll": ["salary"]}}},
    {"cat": "2A. JSON-to-JSON", "op": "json_filter", "label": "Filter Array", "default_params": {"key": "salary", "op": ">", "val": 50000}},
    {"cat": "2A. JSON-to-JSON", "op": "json_sort", "label": "Sort Array", "default_params": {"key": "id", "reverse": False}},
    {"cat": "2A. JSON-to-JSON", "op": "json_dedup", "label": "Deduplicate Array", "default_params": {"key": "id"}},
    {"cat": "2A. JSON-to-JSON", "op": "json_reorder", "label": "Reorder Fields", "default_params": {"order": ["id", "firstName", "salary"]}},
    {"cat": "2A. JSON-to-JSON", "op": "json_default_values", "label": "Apply Default Values", "default_params": {"defaults": {"country": "IN"}}},

    # 2B. XML-to-XML (Individual)
    {"cat": "2B. XML-to-XML", "op": "xml_rename_elements", "label": "Rename Elements", "default_params": {"mapping": {"FirstName": "GivenName"}}},
    {"cat": "2B. XML-to-XML", "op": "xml_rename_attrs", "label": "Rename Attributes", "default_params": {"mapping": {"empId": "employeeId"}}},
    {"cat": "2B. XML-to-XML", "op": "xml_remove_elements", "label": "Remove Elements", "default_params": {"elements": ["MiddleName"]}},
    {"cat": "2B. XML-to-XML", "op": "xml_add_elements", "label": "Add Elements", "default_params": {"elements": {"Country": "India"}}},
    {"cat": "2B. XML-to-XML", "op": "xml_attrs_to_elements", "label": "Convert Attributes → Elements", "default_params": {"attrs": ["id", "empId"]}},
    {"cat": "2B. XML-to-XML", "op": "xml_elements_to_attrs", "label": "Convert Elements → Attributes", "default_params": {"elements": ["id", "Status"]}},
    {"cat": "2B. XML-to-XML", "op": "xml_remove_empty", "label": "Remove Empty Elements", "default_params": {}},
    {"cat": "2B. XML-to-XML", "op": "xml_set_namespace", "label": "Add / Change Namespace", "default_params": {"namespace": "http://sandbox.local/hr/v2"}},
    {"cat": "2B. XML-to-XML", "op": "xml_xslt", "label": "Apply XSLT 1.0 Stylesheet", "default_params": {"xslt": "<xsl:stylesheet version='1.0' xmlns:xsl='http://www.w3.org/1999/XSL/Transform'><xsl:output method='xml' indent='yes'/><xsl:template match='@*|node()'><xsl:copy><xsl:apply-templates select='@*|node()'/></xsl:copy></xsl:template></xsl:stylesheet>"}},

    # 2C. CSV & Flat-File (Individual)
    {"cat": "2C. CSV & Flat-File", "op": "csv_change_delimiter", "label": "Change Delimiter (, → |)", "default_params": {"in_delimiter": ",", "out_delimiter": "|"}},
    {"cat": "2C. CSV & Flat-File", "op": "csv_rename_headers", "label": "Rename Column Headers", "default_params": {"mapping": {"firstName": "givenName"}}},
    {"cat": "2C. CSV & Flat-File", "op": "csv_reorder_columns", "label": "Reorder Columns", "default_params": {"order": ["id", "salary", "firstName"]}},
    {"cat": "2C. CSV & Flat-File", "op": "csv_add_remove_columns", "label": "Add / Remove Columns", "default_params": {"add": {"source": "LOCAL"}, "remove": ["temp_flag"]}},
    {"cat": "2C. CSV & Flat-File", "op": "csv_date_format", "label": "Change Date Format (DD-MM-YYYY → YYYY-MM-DD)", "default_params": {"column": "join_date", "in_fmt": "%d-%m-%Y", "out_fmt": "%Y-%m-%d"}},
    {"cat": "2C. CSV & Flat-File", "op": "csv_decimal_sep", "label": "Change Decimal Separator (, → .)", "default_params": {"column": "amount", "from": ",", "to": "."}},
    {"cat": "2C. CSV & Flat-File", "op": "csv_strip_hdr_trl", "label": "Strip Header/Trailer & Blank Rows", "default_params": {"delimiter": ","}},
    {"cat": "2C. CSV & Flat-File", "op": "csv_sort_dedup", "label": "Sort & Deduplicate CSV", "default_params": {"delimiter": ",", "sort_column": "id", "dedup_column": "id"}},

    # 3. Data-Type & Value (Individual)
    {"cat": "3. Data-Type & Values", "op": "val_string", "label": "String Ops (Trim/Upper/Lower/Substr)", "default_params": {}},
    {"cat": "3. Data-Type & Values", "op": "val_number", "label": "Number Ops (Decimal/Round/Abs)", "default_params": {"precision": 2}},
    {"cat": "3. Data-Type & Values", "op": "val_date", "label": "Date & Timezone / Epoch Ops", "default_params": {"target_tz": "Asia/Kolkata", "add_days": 7}},
    {"cat": "3. Data-Type & Values", "op": "val_time_12_24", "label": "Time 12h → 24h", "default_params": {}},
    {"cat": "3. Data-Type & Values", "op": "val_boolean", "label": "Boolean (true/false → Y/N & 1/0)", "default_params": {}},
    {"cat": "3. Data-Type & Values", "op": "val_nulls", "label": "Null Handling (default/empty/remove)", "default_params": {"mode": "default", "default_val": "N/A"}},
    {"cat": "3. Data-Type & Values", "op": "val_units", "label": "Unit Conversion (KG→G, KM→M)", "default_params": {"kg": 2.5, "km": 12.0}},
    {"cat": "3. Data-Type & Values", "op": "val_phone", "label": "Normalize Phone Number", "default_params": {"default_cc": "+91"}},
    {"cat": "3. Data-Type & Values", "op": "val_name_split", "label": "Split & Combine Full Name", "default_params": {}},
    {"cat": "3. Data-Type & Values", "op": "value_conditionals", "label": "Conditional Rules (Salary/Country/Route)", "default_params": {}},

    # 4 & 6. Advanced & SAP CPI (Individual)
    {"cat": "4. Advanced & SAP CPI", "op": "cpi_content_modifier", "label": "Content Modifier (Headers/Props/Body)", "default_params": {"headers": {"X-CPI-CorrelationId": "CORR-01"}, "properties": {"env": "local"}, "body_template": ""}},
    {"cat": "4. Advanced & SAP CPI", "op": "cpi_value_mapping", "label": "Value Mapping (Code → Description)", "default_params": {"field": "deptCode", "table": {"IT": "Information Technology", "FIN": "Finance"}}},
    {"cat": "4. Advanced & SAP CPI", "op": "cpi_script", "label": "Script Step (Python/Groovy-style)", "default_params": {"code": "data = json.loads(body)\nheaders['X-Processed-Count'] = str(len(data) if isinstance(data, list) else 1)\nbody = data"}},
    {"cat": "4. Advanced & SAP CPI", "op": "cpi_xml_filter", "label": "XML Filter (XPath)", "default_params": {"xpath": "//Employee[Status='ACTIVE']"}},
    {"cat": "4. Advanced & SAP CPI", "op": "cpi_router", "label": "Router (Group by Field)", "default_params": {"key": "deptCode"}},
    {"cat": "4. Advanced & SAP CPI", "op": "cpi_general_splitter", "label": "General Splitter (XML)", "default_params": {"xpath": ".//Employee"}},
    {"cat": "4. Advanced & SAP CPI", "op": "cpi_iterating_splitter", "label": "Iterating Splitter (XML)", "default_params": {"xpath": ".//Employee"}},
    {"cat": "4. Advanced & SAP CPI", "op": "cpi_gather", "label": "Gather (Recombine Split XML)", "default_params": {"root_tag": "Employees"}},
    {"cat": "4. Advanced & SAP CPI", "op": "cpi_aggregator", "label": "Aggregator (Group by Key)", "default_params": {"group_key": "deptCode"}},
    {"cat": "4. Advanced & SAP CPI", "op": "cpi_multicast_join", "label": "Multicast + Join (Headers & Summary)", "default_params": {}},
    {"cat": "4. Advanced & SAP CPI", "op": "cpi_enrich_lookup", "label": "Enricher (Live Mock Server Dept Lookup)", "default_params": {"key": "deptCode"}},
    {"cat": "4. Advanced & SAP CPI", "op": "cpi_mask", "label": "Data Masking (Email/SSN/Salary)", "default_params": {}},
    {"cat": "4. Advanced & SAP CPI", "op": "cpi_one_to_many", "label": "One-to-Many Mapping (Order → Lines)", "default_params": {}},
    {"cat": "4. Advanced & SAP CPI", "op": "cpi_many_to_one", "label": "Many-to-One Mapping (Lines → Order)", "default_params": {}},

    # 4B. Encoding, Security, Validation & Reliability
    {"cat": "4B. Encoding & Security", "op": "cpi_base64_encode", "label": "Base64 Encoder", "default_params": {}},
    {"cat": "4B. Encoding & Security", "op": "cpi_base64_decode", "label": "Base64 Decoder", "default_params": {}},
    {"cat": "4B. Encoding & Security", "op": "cpi_gzip_compress", "label": "GZIP Compress (Base64)", "default_params": {}},
    {"cat": "4B. Encoding & Security", "op": "cpi_gzip_decompress", "label": "GZIP Decompress (Base64)", "default_params": {}},
    {"cat": "4B. Encoding & Security", "op": "cpi_mime_encode", "label": "MIME Multipart Encoder", "default_params": {"filename": "payload.txt"}},
    {"cat": "4B. Encoding & Security", "op": "cpi_mime_decode", "label": "MIME Multipart Decoder", "default_params": {}},
    {"cat": "4B. Encoding & Security", "op": "cpi_digest", "label": "Message Digest (SHA-256 / HMAC)", "default_params": {"algorithm": "sha256", "hmac_secret": ""}},
    {"cat": "4B. Encoding & Security", "op": "cpi_xml_sign", "label": "XML Digital Signature (Envelope)", "default_params": {"key_id": "CPI-LOCAL-KEY-1"}},
    {"cat": "4B. Encoding & Security", "op": "cpi_xml_verify", "label": "XML Digital Signature Verifier", "default_params": {"key_id": "CPI-LOCAL-KEY-1"}},
    {"cat": "4B. Encoding & Security", "op": "sec_encrypt", "label": "Encryptor (PGP / PKCS#7 Envelope)", "default_params": {"format": "PGP", "key_alias": "cpi-pgp-key", "passphrase": "sandbox-secret"}},
    {"cat": "4B. Encoding & Security", "op": "sec_decrypt", "label": "Decryptor (PGP / PKCS#7 Envelope)", "default_params": {"key_alias": "cpi-pgp-key", "passphrase": "sandbox-secret"}},
    {"cat": "4B. Encoding & Security", "op": "cpi_validate_json", "label": "JSON Mandatory-Field Validator", "default_params": {"required": ["id"]}},
    {"cat": "4B. Encoding & Security", "op": "cpi_validate_json_schema", "label": "JSON Schema Validator", "default_params": {"schema": {"type": "array", "items": {"type": "object", "required": ["id"]}}}},
    {"cat": "4B. Encoding & Security", "op": "cpi_validate_xsd", "label": "XML XSD Schema Validator", "default_params": {"xsd": "<xs:schema xmlns:xs='http://www.w3.org/2001/XMLSchema'><xs:element name='Employee'><xs:complexType><xs:sequence><xs:element name='Id' type='xs:integer'/></xs:sequence></xs:complexType></xs:element></xs:schema>"}},
    {"cat": "4B. Encoding & Security", "op": "cpi_write_var", "label": "Write Variable (Persist State)", "default_params": {"name": "lastRunId", "value": "RUN-001"}},
    {"cat": "4B. Encoding & Security", "op": "cpi_get_vars", "label": "Get Variables (Read State)", "default_params": {}},
    {"cat": "4B. Encoding & Security", "op": "cpi_idempotent", "label": "Idempotent Process Check", "default_params": {"message_id": ""}},
    {"cat": "4B. Encoding & Security", "op": "cpi_exception_subprocess", "label": "Exception Subprocess (Fault Handler)", "default_params": {"simulated_error": ""}},

    # 1B. Design-Time Artifacts (WSDL, OpenAPI, Externalized Params, MIG/MAG)
    {"cat": "1. Format & Design-Time", "op": "map_schema_fields", "label": "Message Mapping (Field-to-Field Rules)", "default_params": {"rules": {"workerId": "id", "fullName": "concat(firstName,' ',lastName)", "dept": "upper(deptCode)", "country": "default(country,'IN')"}}},
    {"cat": "1. Format & Design-Time", "op": "design_ext_params", "label": "Externalized Parameters ({{param}})", "default_params": {"params": {"TARGET_ENV": "SANDBOX", "COUNTRY_DEFAULT": "IN"}}},
    {"cat": "1. Format & Design-Time", "op": "design_openapi_inspect", "label": "OpenAPI Spec → Sample & Endpoints", "default_params": {}},
    {"cat": "1. Format & Design-Time", "op": "design_wsdl_inspect", "label": "WSDL → Operations & SOAP Skeleton", "default_params": {}},
    {"cat": "1. Format & Design-Time", "op": "design_mig_mag_map", "label": "MIG/MAG B2B Schema Map (EDI → Target)", "default_params": {"target_format": "IDOC"}},

    # 2. iFlow Components & Flow Control
    {"cat": "2. iFlow Components", "op": "evt_sender_receiver", "label": "Participants: Sender & Receiver Metadata", "default_params": {"sender": "ERP_S4", "receiver": "HR_CLOUD", "adapter": "HTTPS"}},
    {"cat": "2. iFlow Components", "op": "evt_start_timer", "label": "Event: Start Timer (Scheduled Trigger)", "default_params": {"interval_sec": 300, "cron": "0 */5 * * *"}},
    {"cat": "2. iFlow Components", "op": "evt_end_message", "label": "Event: End Message (Complete Flow)", "default_params": {"note": "Processed successfully"}},
    {"cat": "2. iFlow Components", "op": "evt_error_end", "label": "Event: Error End (Raise Runtime Fault)", "default_params": {"error_message": "Simulated Error End Event"}},
    {"cat": "2. iFlow Components", "op": "evt_escalation_end", "label": "Event: Escalation End (Non-Fatal Alert)", "default_params": {"reason": "Partial data warning"}},
    {"cat": "2. iFlow Components", "op": "cpi_xpath_router", "label": "Router: XPath / Header Condition + Default", "default_params": {"routes": [{"name": "IT_ROUTE", "xpath": "//Employee[deptCode='IT']"}, {"name": "FIN_ROUTE", "xpath": "//Employee[deptCode='FIN']"}], "default_route": "DEFAULT_ROUTE"}},
    {"cat": "2. iFlow Components", "op": "cpi_idoc_edi_splitter", "label": "Splitter: IDoc / EDI Document Splitter", "default_params": {"mode": "AUTO"}},
    {"cat": "2. iFlow Components", "op": "cpi_join", "label": "Join (Merge Split/Multicast Branches)", "default_params": {}},
    {"cat": "2. iFlow Components", "op": "cpi_send_async", "label": "Send (Async One-Way to Queue/SFTP/EventMesh)", "default_params": {"target": "JMS", "destination": "EMP.OUTBOUND.Q"}},
    {"cat": "2. iFlow Components", "op": "cpi_seq_multicast", "label": "Sequential Multicast (2 Branches + Join)", "default_params": {"branch1_op": "json_add", "branch2_op": "cpi_digest"}},
    {"cat": "2. iFlow Components", "op": "cpi_par_multicast", "label": "Parallel Multicast (ThreadPool + Join)", "default_params": {"branch1_op": "json_add", "branch2_op": "cpi_digest"}},
    {"cat": "2. iFlow Components", "op": "cpi_process_call", "label": "Process Call (Local Sub-Process)", "default_params": {"sub_op": "cpi_mask", "sub_params": {}}},
    {"cat": "2. iFlow Components", "op": "cpi_looping_call", "label": "Looping Process Call (OData Pagination)", "default_params": {"pages": 2, "page_size": 2}},
    {"cat": "2. iFlow Components", "op": "cpi_process_direct", "label": "ProcessDirect (iFlow-to-iFlow Handoff)", "default_params": {"address": "/iflow/downstream/validate", "op": "cpi_validate_json"}},

    # 3. Real Local Adapters
    {"cat": "3. Adapters (Real Local)", "op": "adapter_jdbc", "label": "JDBC Adapter (SQLite employees_jdbc)", "default_params": {"sql": "SELECT id, first_name, dept_code, salary FROM employees_jdbc ORDER BY id"}},
    {"cat": "3. Adapters (Real Local)", "op": "adapter_mail", "label": "Mail / SMTP Adapter (Write .eml Outbox)", "default_params": {"to": "alerts@sandbox.local", "subject": "CPI Notification"}},
    {"cat": "3. Adapters (Real Local)", "op": "adapter_as2", "label": "AS2 Adapter (POST + Signed MDN)", "default_params": {}},
    {"cat": "3. Adapters (Real Local)", "op": "adapter_odata_v2_batch", "label": "OData v2 $batch Adapter", "default_params": {}},
    {"cat": "3. Adapters (Real Local)", "op": "adapter_rfc_xi", "label": "RFC / XI 3.0 Envelope Wrapper", "default_params": {"function_name": "BAPI_EMPLOYEE_GETDATA"}},

    # 5. Security & Connectivity
    {"cat": "5. Security & Connectivity", "op": "sec_basic_auth", "label": "Basic Auth Header (Encode)", "default_params": {"username": "cpi_user", "password": "cpi_pass"}},
    {"cat": "5. Security & Connectivity", "op": "sec_oauth2_fetch", "label": "OAuth 2.0 Token Fetch (/oauth/token)", "default_params": {"client_id": "cpi-client", "client_secret": "cpi-secret", "scope": "employees.read"}},
    {"cat": "5. Security & Connectivity", "op": "sec_secure_http_call", "label": "Call Protected API (/api/secure/employees)", "default_params": {}},
    {"cat": "5. Security & Connectivity", "op": "sec_btp_destination", "label": "Resolve BTP Destination & Proxy/SCC", "default_params": {"name": "S4HANA_IDOC"}},
    {"cat": "5. Security & Connectivity", "op": "sec_cert_check", "label": "Keystore / Truststore / SSH Cert Check", "default_params": {}},

    # 6. Persistence & Recovery (Real SQLite)
    {"cat": "6. Persistence & Recovery", "op": "ds_write", "label": "Data Store: Write (SQLite)", "default_params": {"store": "orders_ds", "entry_id": "MSG-101"}},
    {"cat": "6. Persistence & Recovery", "op": "ds_get", "label": "Data Store: Get by Entry ID (SQLite)", "default_params": {"store": "orders_ds", "entry_id": "MSG-101"}},
    {"cat": "6. Persistence & Recovery", "op": "ds_select", "label": "Data Store: Select Entries (SQLite)", "default_params": {"store": "orders_ds", "limit": 10}},
    {"cat": "6. Persistence & Recovery", "op": "ds_delete", "label": "Data Store: Delete Entry (SQLite)", "default_params": {"store": "orders_ds", "entry_id": "MSG-101"}},
    {"cat": "6. Persistence & Recovery", "op": "jms_enqueue", "label": "JMS / AMQP / Kafka: Enqueue Message", "default_params": {"queue": "EMP.INBOUND.Q"}},
    {"cat": "6. Persistence & Recovery", "op": "jms_dequeue", "label": "JMS / AMQP / Kafka: Dequeue Message", "default_params": {"queue": "EMP.INBOUND.Q"}},
    {"cat": "6. Persistence & Recovery", "op": "jms_dlq_move", "label": "Dead-Letter Queue: Move Failed Msg", "default_params": {"queue": "EMP.INBOUND.Q", "reason": "Schema validation failed"}},
    {"cat": "6. Persistence & Recovery", "op": "jms_dlq_reprocess", "label": "Dead-Letter Queue: Reprocess to Main Q", "default_params": {"queue": "EMP.INBOUND.Q"}},

    # 7. Operations & Monitoring
    {"cat": "7. Operations & Monitoring", "op": "ops_deploy", "label": "Deploy / Undeploy iFlow State", "default_params": {"iflow": "Employee_Sync_iFlow", "state": "STARTED"}},

    # 8. Extended Integration Suite
    {"cat": "8. Extended Integration Suite", "op": "ext_apimgmt_call", "label": "API Mgmt Proxy (API Key + Rate Limit)", "default_params": {"api_key": "cpi-sandbox-key"}},
    {"cat": "8. Extended Integration Suite", "op": "ext_eventmesh_pub", "label": "Event Mesh: Publish Topic Event", "default_params": {"topic": "sap/s4/employee/updated"}},
    {"cat": "8. Extended Integration Suite", "op": "ext_tpm_lookup", "label": "Trading Partner Mgmt (B2B Agreement)", "default_params": {"partner": "ACME_CORP"}},

    # 5. Live Mock Server Servers
    {"cat": "5. Mock Server Servers", "op": "send_mock_rest", "label": "POST → Mock Server REST (:8843)", "default_params": {"endpoint": "/api/rest/employees"}},
    {"cat": "5. Mock Server Servers", "op": "send_mock_soap", "label": "POST → Mock Server SOAP (:8843)", "default_params": {"endpoint": "/soap/EmployeeService"}},
    {"cat": "5. Mock Server Servers", "op": "send_mock_odata", "label": "POST → Mock Server OData v4 (:8843)", "default_params": {"endpoint": "/odata/v4/Employees"}},
    {"cat": "5. Mock Server Servers", "op": "send_mock_idoc", "label": "POST → Mock Server SAP IDoc (:8843)", "default_params": {"endpoint": "/sap/idoc/ORDERS05"}},
    {"cat": "5. Mock Server Servers", "op": "send_mock_sftp", "label": "Write → Mock Server SFTP Drop", "default_params": {"filename": "output.txt"}},
]


def _make_diff(before: str, after: str, max_lines: int = 40) -> str:
    lines = list(difflib.unified_diff(
        before.splitlines(),
        after.splitlines(),
        fromfile="before",
        tofile="after",
        lineterm="",
        n=2,
    ))
    if not lines:
        return "(no textual line changes)"
    if len(lines) > max_lines:
        lines = lines[:max_lines] + [f"... ({len(lines) - max_lines} more diff lines)"]
    return "\n".join(lines)


def _exec_op(op: str, payload: str, params: dict[str, Any], headers: dict[str, str], properties: dict[str, Any]) -> tuple[str, str]:
    # 1. Format-to-Format
    if op == "json_to_xml":
        return formats.json_to_xml(payload, root_tag=params.get("root_tag", "root")), "Converted JSON to XML"
    if op == "xml_to_json":
        return formats.xml_to_json(payload, include_root=bool(params.get("include_root", True))), "Converted XML to JSON"
    if op == "csv_to_json":
        return formats.csv_to_json(payload, delimiter=params.get("delimiter", ",")), "Converted CSV to JSON"
    if op == "json_to_csv":
        return formats.json_to_csv(payload, delimiter=params.get("delimiter", ",")), "Converted JSON to CSV"
    if op == "csv_to_xml":
        return formats.csv_to_xml(payload, root_tag=params.get("root_tag", "records"), row_tag=params.get("row_tag", "record"), delimiter=params.get("delimiter", ",")), "Converted CSV to XML"
    if op == "xml_to_csv":
        return formats.xml_to_csv(payload, delimiter=params.get("delimiter", ",")), "Converted XML to CSV"
    if op == "fixed_to_json":
        spec = [(s[0], int(s[1])) for s in params.get("spec", [])]
        return formats.flat_to_json(payload, spec=spec), f"Parsed fixed-width spec {spec} to JSON"
    if op == "fixed_to_xml":
        spec = [(s[0], int(s[1])) for s in params.get("spec", [])]
        return formats.flat_to_xml(payload, spec=spec), f"Parsed fixed-width spec {spec} to XML"
    if op == "json_to_fixed":
        spec = [(s[0], int(s[1])) for s in params.get("spec", [])]
        recs = json.loads(payload)
        if not isinstance(recs, list):
            recs = [recs]
        return formats.records_to_fixed_width(recs, spec), f"Formatted JSON to fixed-width {spec}"
    if op == "edi_to_json":
        return formats.edi_to_json(payload, seg_sep=params.get("seg_sep", "~"), elem_sep=params.get("elem_sep", "*")), "Parsed EDI segments to JSON"
    if op == "json_to_edi":
        return formats.json_to_edi(payload, seg_sep=params.get("seg_sep", "~"), elem_sep=params.get("elem_sep", "*")), "Generated EDI from JSON"
    if op == "edi_to_idoc":
        return formats.edi_to_idoc_xml(payload, seg_sep=params.get("seg_sep", "~"), elem_sep=params.get("elem_sep", "*")), "Mapped EDI to SAP IDoc ORDERS05 XML"
    if op == "idoc_to_edi":
        return formats.idoc_xml_to_edi(payload, seg_sep=params.get("seg_sep", "~"), elem_sep=params.get("elem_sep", "*")), "Mapped SAP IDoc XML to EDI"
    if op == "json_to_xlsx":
        b64 = base64.b64encode(formats.json_to_xlsx_bytes(payload)).decode("ascii")
        return b64, "Packaged JSON into .xlsx OOXML (base64)"
    if op == "xlsx_to_json":
        return formats.xlsx_base64_to_json(payload.strip()), "Extracted .xlsx (base64) to JSON"
    if op == "rest_to_soap":
        return formats.rest_json_to_soap_xml(payload, operation=params.get("operation", "CreateEmployee")), "Wrapped REST JSON in SOAP Envelope"
    if op == "soap_to_rest":
        return formats.soap_xml_to_rest_json(payload), "Extracted SOAP Body to REST JSON"
    if op == "odata_to_rest":
        obj = json.loads(payload)
        items = obj.get("value", obj.get("d", {}).get("results", obj))
        return json.dumps(items, indent=2), "Extracted OData value/results to REST JSON"
    if op == "rest_to_odata":
        obj = json.loads(payload)
        es = params.get("entity_set", "Employees")
        return json.dumps({"@odata.context": f"$metadata#{es}", "value": obj if isinstance(obj, list) else [obj]}, indent=2), f"Wrapped REST JSON in OData {es} envelope"

    # 2A. JSON-to-JSON
    if op == "json_rename":
        return json.dumps(structural.json_rename_fields(json.loads(payload), params.get("mapping", {})), indent=2), f"Renamed fields {params.get('mapping')}"
    if op == "json_remove":
        return json.dumps(structural.json_remove_fields(json.loads(payload), params.get("fields", [])), indent=2), f"Removed fields {params.get('fields')}"
    if op == "json_add":
        return json.dumps(structural.json_add_fields(json.loads(payload), params.get("additions", {})), indent=2), f"Added fields {params.get('additions')}"
    if op == "json_cast":
        return json.dumps(structural.json_cast_types(json.loads(payload), params.get("casts", {})), indent=2), f"Cast types {params.get('casts')}"
    if op == "json_flatten":
        data = json.loads(payload)
        sep = params.get("sep", ".")
        out = [structural.json_flatten(x, sep=sep) if isinstance(x, dict) else x for x in data] if isinstance(data, list) else structural.json_flatten(data, sep=sep)
        return json.dumps(out, indent=2), "Flattened nested JSON objects"
    if op == "json_nest":
        data = json.loads(payload)
        sep = params.get("sep", ".")
        out = [structural.json_nest(x, sep=sep) if isinstance(x, dict) else x for x in data] if isinstance(data, list) else structural.json_nest(data, sep=sep)
        return json.dumps(out, indent=2), "Nested flat JSON keys"
    if op == "json_merge_objects":
        data = json.loads(payload)
        extra = params.get("extra", {})
        out = [structural.json_merge_objects(x, extra) for x in data] if isinstance(data, list) else structural.json_merge_objects(data, extra)
        return json.dumps(out, indent=2), f"Merged object {extra}"
    if op == "json_split_object":
        data = json.loads(payload)
        groups = params.get("groups", {})
        out = [structural.json_split_object(x, groups) for x in data] if isinstance(data, list) else structural.json_split_object(data, groups)
        return json.dumps(out, indent=2), f"Split object into {list(groups.keys())}"
    if op == "json_filter":
        out = structural.json_filter_array(json.loads(payload), params.get("key", "salary"), params.get("op", ">"), params.get("val", 50000))
        return json.dumps(out, indent=2), f"Filtered array where {params.get('key')} {params.get('op')} {params.get('val')}"
    if op == "json_sort":
        out = structural.json_sort_array(json.loads(payload), params.get("key", "id"), bool(params.get("reverse", False)))
        return json.dumps(out, indent=2), f"Sorted array by {params.get('key')}"
    if op == "json_dedup":
        out = structural.json_deduplicate(json.loads(payload), params.get("key", "id"))
        return json.dumps(out, indent=2), f"Deduplicated array by {params.get('key')}"
    if op == "json_reorder":
        data = json.loads(payload)
        order = params.get("order", [])
        out = [structural.json_reorder_fields(x, order) for x in data] if isinstance(data, list) else structural.json_reorder_fields(data, order)
        return json.dumps(out, indent=2), f"Reordered fields {order}"
    if op == "json_default_values":
        data = json.loads(payload)
        defs = params.get("defaults", {})
        def _apply(d):
            r = dict(d)
            for k, v in defs.items():
                if not r.get(k):
                    r[k] = v
            return r
        out = [_apply(x) for x in data] if isinstance(data, list) else _apply(data)
        return json.dumps(out, indent=2), f"Applied defaults {defs}"

    # 2B. XML-to-XML
    if op == "xml_rename_elements":
        return structural.xml_transform_pipeline(payload, rename_elements=params.get("mapping")), f"Renamed XML elements {params.get('mapping')}"
    if op == "xml_rename_attrs":
        return structural.xml_transform_pipeline(payload, rename_attrs=params.get("mapping")), f"Renamed XML attributes {params.get('mapping')}"
    if op == "xml_remove_elements":
        return structural.xml_transform_pipeline(payload, remove_elements=params.get("elements")), f"Removed XML elements {params.get('elements')}"
    if op == "xml_add_elements":
        return structural.xml_transform_pipeline(payload, add_elements=params.get("elements")), f"Added XML elements {params.get('elements')}"
    if op == "xml_attrs_to_elements":
        return structural.xml_transform_pipeline(payload, attrs_to_elements=params.get("attrs")), f"Converted attributes to elements {params.get('attrs')}"
    if op == "xml_elements_to_attrs":
        return structural.xml_transform_pipeline(payload, elements_to_attrs=params.get("elements")), f"Converted elements to attributes {params.get('elements')}"
    if op == "xml_remove_empty":
        return structural.xml_transform_pipeline(payload, remove_empty=True), "Removed empty XML elements"
    if op == "xml_set_namespace":
        return structural.xml_transform_pipeline(payload, target_namespace=params.get("namespace", "")), f"Applied XML namespace {params.get('namespace')}"
    if op == "xml_xslt":
        return structural.xml_apply_xslt(payload, params["xslt"]), "Applied XSLT 1.0 stylesheet"

    # 2C. CSV & Flat-File
    if op == "csv_change_delimiter":
        return structural.csv_transform(payload, in_delimiter=params.get("in_delimiter", ","), out_delimiter=params.get("out_delimiter", "|")), f"Changed delimiter {params.get('in_delimiter', ',')} -> {params.get('out_delimiter', '|')}"
    if op == "csv_rename_headers":
        d = params.get("delimiter", ",")
        return structural.csv_transform(payload, in_delimiter=d, out_delimiter=d, rename_headers=params.get("mapping")), f"Renamed CSV headers {params.get('mapping')}"
    if op == "csv_reorder_columns":
        d = params.get("delimiter", ",")
        return structural.csv_transform(payload, in_delimiter=d, out_delimiter=d, column_order=params.get("order")), f"Reordered CSV columns {params.get('order')}"
    if op == "csv_add_remove_columns":
        d = params.get("delimiter", ",")
        return structural.csv_transform(payload, in_delimiter=d, out_delimiter=d, add_columns=params.get("add"), remove_columns=params.get("remove")), "Added/removed CSV columns"
    if op == "csv_date_format":
        d = params.get("delimiter", ",")
        return structural.csv_transform(payload, in_delimiter=d, out_delimiter=d, date_column=params.get("column"), in_date_fmt=params.get("in_fmt", "%d-%m-%Y"), out_date_fmt=params.get("out_fmt", "%Y-%m-%d")), f"Reformatted date column {params.get('column')}"
    if op == "csv_decimal_sep":
        d = params.get("delimiter", ",")
        return structural.csv_transform(payload, in_delimiter=d, out_delimiter=d, decimal_column=params.get("column"), decimal_from=params.get("from", ","), decimal_to=params.get("to", ".")), f"Changed decimal separator in {params.get('column')}"
    if op == "csv_strip_hdr_trl":
        d = params.get("delimiter", ",")
        return structural.csv_transform(payload, in_delimiter=d, out_delimiter=d, strip_header_trailer=True, filter_blank_records=True), "Stripped HDR/TRL and blank rows"
    if op == "csv_sort_dedup":
        d = params.get("delimiter", ",")
        return structural.csv_transform(payload, in_delimiter=d, out_delimiter=d, sort_column=params.get("sort_column"), dedup_column=params.get("dedup_column")), "Sorted and deduplicated CSV"

    # 3. Data-Type & Values
    if op == "val_string":
        return json.dumps(values.transform_string(payload), indent=2), "Applied string transformations"
    if op == "val_number":
        return json.dumps(values.transform_number(payload.strip(), precision=int(params.get("precision", 2))), indent=2), "Applied number transformations"
    if op == "val_date":
        return json.dumps(values.transform_dates(target_tz=params.get("target_tz", "Asia/Kolkata"), add_days=int(params.get("add_days", 7))), indent=2), "Applied date/timezone/epoch transformations"
    if op == "val_time_12_24":
        return values.transform_time_12_to_24(payload.strip()), "Converted 12h time to 24h"
    if op == "val_boolean":
        return json.dumps(values.transform_boolean(payload.strip()), indent=2), "Converted boolean to Y/N and 1/0"
    if op == "val_nulls":
        data = json.loads(payload)
        mode = params.get("mode", "default")
        dv = params.get("default_val", "N/A")
        out = [values.handle_nulls(x, mode=mode, default_val=dv) for x in data] if isinstance(data, list) else values.handle_nulls(data, mode=mode, default_val=dv)
        return json.dumps(out, indent=2), f"Handled nulls (mode={mode})"
    if op == "val_units":
        return json.dumps(values.convert_units(kg=float(params.get("kg", 2.5)), km=float(params.get("km", 12.0))), indent=2), "Converted units (KG->G, KM->M)"
    if op == "val_phone":
        return values.normalize_phone(payload.strip(), default_cc=params.get("default_cc", "+91")), "Normalized phone number"
    if op == "val_name_split":
        return json.dumps(values.split_and_combine_name(payload), indent=2), "Split & combined full name"
    if op == "value_conditionals":
        data = json.loads(payload)
        out = [values.apply_conditional_rules(r) for r in data] if isinstance(data, list) else values.apply_conditional_rules(data)
        return json.dumps(out, indent=2), "Applied conditional business rules"

    # 4 & 6. Advanced & SAP CPI
    if op == "cpi_content_modifier":
        out = cpi_components.content_modifier_full(
            payload, headers, properties,
            set_headers=params.get("headers"),
            set_properties=params.get("properties"),
            body_template=params.get("body_template") or None,
        )
        return out, "Updated CPI Headers, Properties & Body Template"
    if op == "cpi_script":
        out, atts, clogs = cpi_groovy_shim.execute_cpi_script(payload, headers, properties, params.get("code", ""))
        if atts:
            properties["_mpl_attachments"] = properties.get("_mpl_attachments", []) + atts
        if clogs:
            properties["_mpl_custom_headers"] = {**properties.get("_mpl_custom_headers", {}), **clogs}
        return out, f"Executed CPI Script (Groovy/Python shim, {len(atts)} MPL attachments)"
    if op == "cpi_xml_filter":
        return cpi_components.xml_xpath_filter(payload, params.get("xpath", "//Employee[Status='ACTIVE']")), f"Filtered XML via XPath {params.get('xpath')}"
    if op == "cpi_gather":
        data = json.loads(payload)
        chunks = data.get("chunks", data if isinstance(data, list) else [])
        return advanced.gather_xml(chunks, root_tag=params.get("root_tag", "Employees")), f"Gathered {len(chunks)} XML chunks"
    if op == "cpi_aggregator":
        return json.dumps(advanced.aggregate_by_key(json.loads(payload), params.get("group_key", "deptCode")), indent=2), f"Aggregated records by {params.get('group_key', 'deptCode')}"
    if op == "cpi_multicast_join":
        digest = cpi_components.message_digest(payload)
        return json.dumps({"branch_original": json.loads(payload) if payload.strip().startswith(("[", "{")) else payload, "branch_audit": {"bytes": len(payload.encode("utf-8")), **digest}}, indent=2), "Executed Multicast branches and Joined output"
    if op == "cpi_base64_encode":
        return cpi_components.base64_encode(payload), "Encoded payload to Base64"
    if op == "cpi_base64_decode":
        return cpi_components.base64_decode(payload), "Decoded Base64 payload"
    if op == "cpi_gzip_compress":
        return cpi_components.gzip_compress_b64(payload), "Compressed payload with GZIP (Base64)"
    if op == "cpi_gzip_decompress":
        return cpi_components.gzip_decompress_b64(payload), "Decompressed GZIP (Base64) payload"
    if op == "cpi_mime_encode":
        return cpi_components.mime_multipart_encode(payload, attachment_name=params.get("filename", "payload.txt")), "Encoded MIME Multipart message"
    if op == "cpi_mime_decode":
        return cpi_components.mime_multipart_decode(payload), "Decoded MIME Multipart message"
    if op == "cpi_digest":
        res = cpi_components.message_digest(payload, algorithm=params.get("algorithm", "sha256"), hmac_secret=params.get("hmac_secret") or None)
        headers["X-CPI-Digest"] = res["digest"]
        return json.dumps(res, indent=2), f"Computed {res['algorithm']} digest"
    if op == "cpi_xml_sign":
        return cpi_components.xml_sign_envelope(payload, key_id=params.get("key_id", "CPI-LOCAL-KEY-1")), "Signed XML with SHA-256 Digest & SignatureValue"
    if op == "cpi_xml_verify":
        res = cpi_components.xml_verify_envelope(payload, key_id=params.get("key_id", "CPI-LOCAL-KEY-1"))
        return json.dumps(res, indent=2), f"Verified XML Signature: valid={res['valid']}"
    if op == "sec_encrypt":
        return cpi_components.encrypt_envelope(payload, fmt=params.get("format", "PGP"), key_alias=params.get("key_alias", "cpi-pgp-key"), passphrase=params.get("passphrase", "sandbox-secret")), f"Encrypted payload ({params.get('format', 'PGP')})"
    if op == "sec_decrypt":
        return cpi_components.decrypt_envelope(payload, key_alias=params.get("key_alias", "cpi-pgp-key"), passphrase=params.get("passphrase", "sandbox-secret")), "Decrypted armored payload"
    if op == "cpi_validate_json_schema":
        ok, errs = cpi_components.validate_json_schema(payload, params.get("schema", {}))
        return json.dumps({"valid": ok, "errors": errs}, indent=2), f"JSON Schema validation: valid={ok}"
    if op == "cpi_write_var":
        store = cpi_components.write_variable(params.get("name", "lastRunId"), params.get("value", "RUN-001"))
        return json.dumps({"variables": store}, indent=2), f"Persisted CPI variable '{params.get('name')}'"
    if op == "cpi_get_vars":
        return json.dumps({"variables": cpi_components.get_variables()}, indent=2), "Read persisted CPI variables"
    if op == "cpi_idempotent":
        res = cpi_components.idempotent_check(payload, message_id=params.get("message_id") or None)
        return json.dumps(res, indent=2), f"Idempotent check: {res['action']}"
    if op == "cpi_exception_subprocess":
        return cpi_components.exception_subprocess_wrap(payload, simulated_error=params.get("simulated_error", "")), "Evaluated Exception Subprocess"
    if op == "cpi_value_mapping":
        data = json.loads(payload)
        fld = params.get("field", "deptCode")
        tbl = params.get("table", {})
        def _vm(r):
            c = dict(r)
            if fld in c:
                c[fld + "_desc"] = advanced.value_mapping(str(c[fld]), tbl)
            return c
        out = [_vm(x) for x in data] if isinstance(data, list) else _vm(data)
        return json.dumps(out, indent=2), f"Applied value mapping on {fld}"
    if op == "cpi_router":
        return json.dumps(advanced.cpi_router(json.loads(payload), key=params.get("key", "deptCode")), indent=2), f"Routed records by {params.get('key', 'deptCode')}"
    if op == "cpi_general_splitter":
        chunks = advanced.general_splitter(payload, params.get("xpath", ".//Employee"))
        return json.dumps({"count": len(chunks), "chunks": chunks}, indent=2), f"General Splitter produced {len(chunks)} chunks"
    if op == "cpi_iterating_splitter":
        chunks = advanced.iterating_splitter(payload, params.get("xpath", ".//Employee"))
        return json.dumps({"count": len(chunks), "chunks": chunks}, indent=2), f"Iterating Splitter produced {len(chunks)} chunks"
    if op == "cpi_enrich_lookup":
        data = json.loads(payload)
        recs = data if isinstance(data, list) else [data]
        lookup = requests.get(f"{MOCK_SERVER_URL}/api/lookup/departments", timeout=3).json()
        enriched = advanced.enrich_records(recs, lookup, key=params.get("key", "deptCode"))
        return json.dumps(enriched if isinstance(data, list) else enriched[0], indent=2), "Enriched from Mock Server /api/lookup/departments"
    if op == "cpi_mask":
        data = json.loads(payload)
        recs = data if isinstance(data, list) else [data]
        masked = advanced.mask_sensitive_data(recs)
        return json.dumps(masked if isinstance(data, list) else masked[0], indent=2), "Masked sensitive fields (email, ssn, salary)"
    if op == "cpi_one_to_many":
        return json.dumps(advanced.one_to_many(json.loads(payload)), indent=2), "Expanded 1 order into N line items"
    if op == "cpi_many_to_one":
        return json.dumps(advanced.many_to_one(json.loads(payload)), indent=2), "Aggregated N line items into 1 order"
    if op == "cpi_validate_json":
        data = json.loads(payload)
        recs = data if isinstance(data, list) else [data]
        return json.dumps(advanced.validate_mandatory_json(recs, params.get("required", ["id"])), indent=2), f"Validated mandatory fields {params.get('required', ['id'])}"
    if op == "cpi_validate_xsd":
        ok, errs = advanced.validate_xml_xsd(payload, params.get("xsd", ""))
        return json.dumps({"valid": ok, "errors": errs}, indent=2), f"XSD validation result: valid={ok}"

    # 1B. Design-Time Artifacts (WSDL, OpenAPI, Externalized Params, MIG/MAG)
    {"cat": "1. Format & Design-Time", "op": "map_schema_fields", "label": "Message Mapping (Field-to-Field Rules)", "default_params": {"rules": {"workerId": "id", "fullName": "concat(firstName,' ',lastName)", "dept": "upper(deptCode)", "country": "default(country,'IN')"}}},
    {"cat": "1. Format & Design-Time", "op": "design_ext_params", "label": "Externalized Parameters ({{param}})", "default_params": {"params": {"TARGET_ENV": "SANDBOX", "COUNTRY_DEFAULT": "IN"}}},
    {"cat": "1. Format & Design-Time", "op": "design_openapi_inspect", "label": "OpenAPI Spec → Sample & Endpoints", "default_params": {}},
    {"cat": "1. Format & Design-Time", "op": "design_wsdl_inspect", "label": "WSDL → Operations & SOAP Skeleton", "default_params": {}},
    {"cat": "1. Format & Design-Time", "op": "design_mig_mag_map", "label": "MIG/MAG B2B Schema Map (EDI → Target)", "default_params": {"target_format": "IDOC"}},

    # 2. iFlow Components & Flow Control
    {"cat": "2. iFlow Components", "op": "evt_sender_receiver", "label": "Participants: Sender & Receiver Metadata", "default_params": {"sender": "ERP_S4", "receiver": "HR_CLOUD", "adapter": "HTTPS"}},
    {"cat": "2. iFlow Components", "op": "evt_start_timer", "label": "Event: Start Timer (Scheduled Trigger)", "default_params": {"interval_sec": 300, "cron": "0 */5 * * *"}},
    {"cat": "2. iFlow Components", "op": "evt_end_message", "label": "Event: End Message (Complete Flow)", "default_params": {"note": "Processed successfully"}},
    {"cat": "2. iFlow Components", "op": "evt_error_end", "label": "Event: Error End (Raise Runtime Fault)", "default_params": {"error_message": "Simulated Error End Event"}},
    {"cat": "2. iFlow Components", "op": "evt_escalation_end", "label": "Event: Escalation End (Non-Fatal Alert)", "default_params": {"reason": "Partial data warning"}},
    {"cat": "2. iFlow Components", "op": "cpi_xpath_router", "label": "Router: XPath / Header Condition + Default", "default_params": {"routes": [{"name": "IT_ROUTE", "xpath": "//Employee[deptCode='IT']"}, {"name": "FIN_ROUTE", "xpath": "//Employee[deptCode='FIN']"}], "default_route": "DEFAULT_ROUTE"}},
    {"cat": "2. iFlow Components", "op": "cpi_idoc_edi_splitter", "label": "Splitter: IDoc / EDI Document Splitter", "default_params": {"mode": "AUTO"}},
    {"cat": "2. iFlow Components", "op": "cpi_join", "label": "Join (Merge Split/Multicast Branches)", "default_params": {}},
    {"cat": "2. iFlow Components", "op": "cpi_send_async", "label": "Send (Async One-Way to Queue/SFTP/EventMesh)", "default_params": {"target": "JMS", "destination": "EMP.OUTBOUND.Q"}},
    {"cat": "2. iFlow Components", "op": "cpi_seq_multicast", "label": "Sequential Multicast (2 Branches + Join)", "default_params": {"branch1_op": "json_add", "branch2_op": "cpi_digest"}},
    {"cat": "2. iFlow Components", "op": "cpi_par_multicast", "label": "Parallel Multicast (ThreadPool + Join)", "default_params": {"branch1_op": "json_add", "branch2_op": "cpi_digest"}},
    {"cat": "2. iFlow Components", "op": "cpi_process_call", "label": "Process Call (Local Sub-Process)", "default_params": {"sub_op": "cpi_mask", "sub_params": {}}},
    {"cat": "2. iFlow Components", "op": "cpi_looping_call", "label": "Looping Process Call (OData Pagination)", "default_params": {"pages": 2, "page_size": 2}},
    {"cat": "2. iFlow Components", "op": "cpi_process_direct", "label": "ProcessDirect (iFlow-to-iFlow Handoff)", "default_params": {"address": "/iflow/downstream/validate", "op": "cpi_validate_json"}},

    # 3. Real Local Adapters
    {"cat": "3. Adapters (Real Local)", "op": "adapter_jdbc", "label": "JDBC Adapter (SQLite employees_jdbc)", "default_params": {"sql": "SELECT id, first_name, dept_code, salary FROM employees_jdbc ORDER BY id"}},
    {"cat": "3. Adapters (Real Local)", "op": "adapter_mail", "label": "Mail / SMTP Adapter (Write .eml Outbox)", "default_params": {"to": "alerts@sandbox.local", "subject": "CPI Notification"}},
    {"cat": "3. Adapters (Real Local)", "op": "adapter_as2", "label": "AS2 Adapter (POST + Signed MDN)", "default_params": {}},
    {"cat": "3. Adapters (Real Local)", "op": "adapter_odata_v2_batch", "label": "OData v2 $batch Adapter", "default_params": {}},
    {"cat": "3. Adapters (Real Local)", "op": "adapter_rfc_xi", "label": "RFC / XI 3.0 Envelope Wrapper", "default_params": {"function_name": "BAPI_EMPLOYEE_GETDATA"}},

    # 5. Security & Connectivity
    {"cat": "5. Security & Connectivity", "op": "sec_basic_auth", "label": "Basic Auth Header (Encode)", "default_params": {"username": "cpi_user", "password": "cpi_pass"}},
    {"cat": "5. Security & Connectivity", "op": "sec_oauth2_fetch", "label": "OAuth 2.0 Token Fetch (/oauth/token)", "default_params": {"client_id": "cpi-client", "client_secret": "cpi-secret", "scope": "employees.read"}},
    {"cat": "5. Security & Connectivity", "op": "sec_secure_http_call", "label": "Call Protected API (/api/secure/employees)", "default_params": {}},
    {"cat": "5. Security & Connectivity", "op": "sec_btp_destination", "label": "Resolve BTP Destination & Proxy/SCC", "default_params": {"name": "S4HANA_IDOC"}},
    {"cat": "5. Security & Connectivity", "op": "sec_cert_check", "label": "Keystore / Truststore / SSH Cert Check", "default_params": {}},

    # 6. Persistence & Recovery (Real SQLite)
    {"cat": "6. Persistence & Recovery", "op": "ds_write", "label": "Data Store: Write (SQLite)", "default_params": {"store": "orders_ds", "entry_id": "MSG-101"}},
    {"cat": "6. Persistence & Recovery", "op": "ds_get", "label": "Data Store: Get by Entry ID (SQLite)", "default_params": {"store": "orders_ds", "entry_id": "MSG-101"}},
    {"cat": "6. Persistence & Recovery", "op": "ds_select", "label": "Data Store: Select Entries (SQLite)", "default_params": {"store": "orders_ds", "limit": 10}},
    {"cat": "6. Persistence & Recovery", "op": "ds_delete", "label": "Data Store: Delete Entry (SQLite)", "default_params": {"store": "orders_ds", "entry_id": "MSG-101"}},
    {"cat": "6. Persistence & Recovery", "op": "jms_enqueue", "label": "JMS / AMQP / Kafka: Enqueue Message", "default_params": {"queue": "EMP.INBOUND.Q"}},
    {"cat": "6. Persistence & Recovery", "op": "jms_dequeue", "label": "JMS / AMQP / Kafka: Dequeue Message", "default_params": {"queue": "EMP.INBOUND.Q"}},
    {"cat": "6. Persistence & Recovery", "op": "jms_dlq_move", "label": "Dead-Letter Queue: Move Failed Msg", "default_params": {"queue": "EMP.INBOUND.Q", "reason": "Schema validation failed"}},
    {"cat": "6. Persistence & Recovery", "op": "jms_dlq_reprocess", "label": "Dead-Letter Queue: Reprocess to Main Q", "default_params": {"queue": "EMP.INBOUND.Q"}},

    # 7. Operations & Monitoring
    {"cat": "7. Operations & Monitoring", "op": "ops_deploy", "label": "Deploy / Undeploy iFlow State", "default_params": {"iflow": "Employee_Sync_iFlow", "state": "STARTED"}},

    # 8. Extended Integration Suite
    {"cat": "8. Extended Integration Suite", "op": "ext_apimgmt_call", "label": "API Mgmt Proxy (API Key + Rate Limit)", "default_params": {"api_key": "cpi-sandbox-key"}},
    {"cat": "8. Extended Integration Suite", "op": "ext_eventmesh_pub", "label": "Event Mesh: Publish Topic Event", "default_params": {"topic": "sap/s4/employee/updated"}},
    {"cat": "8. Extended Integration Suite", "op": "ext_tpm_lookup", "label": "Trading Partner Mgmt (B2B Agreement)", "default_params": {"partner": "ACME_CORP"}},

    # 1B. Design-Time
    if op == "map_schema_fields":
        return cpi_components.schema_field_map(payload, params.get("rules", {})), "Applied Message Mapping field rules"
    if op == "design_ext_params":
        return cpi_persistence.apply_ext_params(payload, params.get("params", {})), "Substituted {{externalized}} parameters"
    if op == "design_openapi_inspect":
        spec = json.loads(payload)
        paths = {p: list(methods.keys()) for p, methods in spec.get("paths", {}).items()}
        return json.dumps({"title": spec.get("info", {}).get("title"), "version": spec.get("info", {}).get("version"), "endpoints": paths}, indent=2), f"Parsed OpenAPI spec ({len(paths)} paths)"
    if op == "design_wsdl_inspect":
        root = etree.fromstring(payload.encode("utf-8"))
        ops_found = [el.get("name") for el in root.iter() if isinstance(el.tag, str) and el.tag.split("}")[-1] == "operation" and el.get("name")]
        return json.dumps({"operations": sorted(set(ops_found))}, indent=2), f"Parsed WSDL ({len(set(ops_found))} operations)"
    if op == "design_mig_mag_map":
        edi_obj = json.loads(formats.edi_to_json(payload))
        return json.dumps({"mig_source": "ASC_X12_850", "mag_target": params.get("target_format", "IDOC"), "mapped_segments": len(edi_obj.get("segments", [])), "data": edi_obj}, indent=2), "Executed MIG/MAG B2B mapping"

    # 2. Flow Control, Participants & Events
    if op == "evt_sender_receiver":
        headers["SAP_Sender"] = str(params.get("sender", "ERP_S4"))
        headers["SAP_Receiver"] = str(params.get("receiver", "HR_CLOUD"))
        properties["Adapter_Type"] = str(params.get("adapter", "HTTPS"))
        return payload, f"Set Sender={headers['SAP_Sender']} -> Receiver={headers['SAP_Receiver']} ({properties['Adapter_Type']})"
    if op == "evt_start_timer":
        import datetime as _dt
        properties["SAP_TimerFiredAt"] = _dt.datetime.now(_dt.timezone.utc).isoformat()
        properties["SAP_TimerCron"] = str(params.get("cron", "0 */5 * * *"))
        return payload, f"Timer triggered (cron={properties['SAP_TimerCron']})"
    if op == "evt_end_message":
        properties["SAP_FlowEndState"] = "COMPLETED"
        return payload, f"End Message: {params.get('note', 'Completed')}"
    if op == "evt_error_end":
        raise RuntimeError(params.get("error_message", "Simulated Error End Event"))
    if op == "evt_escalation_end":
        properties["SAP_FlowEndState"] = "ESCALATED"
        properties["SAP_EscalationReason"] = str(params.get("reason", "Escalated"))
        return json.dumps({"status": "ESCALATED", "reason": properties["SAP_EscalationReason"], "payload_preview": payload[:300]}, indent=2), f"Escalation End: {properties['SAP_EscalationReason']}"
    if op == "cpi_xpath_router":
        root = etree.fromstring(payload.encode("utf-8"))
        matched = params.get("default_route", "DEFAULT_ROUTE")
        for rt in params.get("routes", []):
            if root.xpath(rt.get("xpath", "")):
                matched = rt.get("name", "MATCHED")
                break
        properties["SAP_SelectedRoute"] = matched
        return json.dumps({"selected_route": matched, "payload": payload}, indent=2), f"XPath Router selected '{matched}'"
    if op == "cpi_idoc_edi_splitter":
        mode = str(params.get("mode", "AUTO")).upper()
        if mode == "IDOC" or (mode == "AUTO" and payload.lstrip().startswith("<")):
            root = etree.fromstring(payload.encode("utf-8"))
            idocs = root.xpath(".//IDOC") or root.xpath(".//E1EDP01")
            chunks = [etree.tostring(el, pretty_print=True, encoding="unicode") for el in idocs]
            return json.dumps({"splitter": "IDOC", "count": len(chunks), "chunks": chunks}, indent=2), f"Split XML into {len(chunks)} IDoc chunks"
        segs = [s.strip() for s in payload.strip().split("~") if s.strip()]
        chunks = [s + "~" for s in segs]
        return json.dumps({"splitter": "EDI", "count": len(chunks), "chunks": chunks}, indent=2), f"Split EDI into {len(chunks)} segments"
    if op == "cpi_join":
        obj = json.loads(payload)
        if isinstance(obj, dict) and ("branch_1" in obj or "branch_2" in obj):
            merged = [obj.get("branch_1"), obj.get("branch_2")]
            return json.dumps({"joined": merged}, indent=2), "Joined multicast branches into unified payload"
        if isinstance(obj, dict) and "chunks" in obj:
            return json.dumps(obj["chunks"], indent=2), f"Joined {len(obj['chunks'])} chunks"
        return payload, "Join pass-through"
    if op == "cpi_send_async":
        tgt = str(params.get("target", "JMS")).upper()
        dest = str(params.get("destination", "EMP.OUTBOUND.Q"))
        if tgt == "SFTP":
            r = requests.post(f"{MOCK_SERVER_URL}/sftp/files", json={"filename": dest, "content": payload}, timeout=3)
            return json.dumps({"asyncStatus": "202_ACCEPTED", "target": "SFTP", "response": r.json()}, indent=2), f"Async Send -> SFTP ({dest})"
        if tgt == "EVENTMESH":
            r = requests.post(f"{MOCK_SERVER_URL}/eventmesh/publish", json={"topic": dest, "payload": payload}, timeout=3)
            return json.dumps({"asyncStatus": "202_ACCEPTED", "target": "EVENTMESH", "response": r.json()}, indent=2), f"Async Send -> EventMesh ({dest})"
        qres = cpi_persistence.queue_enqueue(dest, payload, headers.get("X-CPI-CorrelationId", ""))
        return json.dumps({"asyncStatus": "202_ACCEPTED", "target": "JMS", "queueResult": qres}, indent=2), f"Async Send -> JMS ({dest})"
    if op in ("cpi_seq_multicast", "cpi_par_multicast"):
        b1 = params.get("branch1_op", "json_add")
        b2 = params.get("branch2_op", "cpi_digest")
        if op == "cpi_par_multicast":
            with ThreadPoolExecutor(max_workers=2) as ex:
                f1 = ex.submit(_exec_op, b1, payload, {"additions": {"branch": "1"}}, dict(headers), dict(properties))
                f2 = ex.submit(_exec_op, b2, payload, {}, dict(headers), dict(properties))
                r1, _ = f1.result()
                r2, _ = f2.result()
        else:
            r1, _ = _exec_op(b1, payload, {"additions": {"branch": "1"}}, dict(headers), dict(properties))
            r2, _ = _exec_op(b2, payload, {}, dict(headers), dict(properties))
        return json.dumps({"multicast": "PARALLEL" if op == "cpi_par_multicast" else "SEQUENTIAL", "branch_1": json.loads(r1) if r1.strip().startswith(("[", "{")) else r1, "branch_2": json.loads(r2) if r2.strip().startswith(("[", "{")) else r2}, indent=2), f"Executed {op} and Joined 2 branches"
    if op == "cpi_process_call":
        sub_op = params.get("sub_op", "cpi_mask")
        out, sum_txt = _exec_op(sub_op, payload, params.get("sub_params", {}), headers, properties)
        return out, f"Process Call -> {sub_op}: {sum_txt}"
    if op == "cpi_looping_call":
        pages = int(params.get("pages", 2))
        collected = []
        for pg in range(1, pages + 1):
            r = requests.get(f"{MOCK_SERVER_URL}/odata/v4/Employees", timeout=3)
            collected.append({"page": pg, "count": len(r.json().get("value", [])), "records": r.json().get("value", [])})
        return json.dumps({"total_pages": pages, "pages": collected}, indent=2), f"Looping Process Call fetched {pages} OData pages"
    if op == "cpi_process_direct":
        addr = params.get("address", "/iflow/downstream")
        sub_op = params.get("op", "cpi_validate_json")
        out, _ = _exec_op(sub_op, payload, {}, headers, properties)
        headers["X-ProcessDirect-Target"] = addr
        return out, f"ProcessDirect handoff to {addr}"

    # 3. Real Local Adapters
    if op == "adapter_jdbc":
        return json.dumps(cpi_persistence.jdbc_execute(params.get("sql", "SELECT * FROM employees_jdbc")), indent=2), "Executed SQL against SQLite JDBC"
    if op == "adapter_mail":
        outbox = get_sftp_root() / "mail_outbox"
        outbox.mkdir(parents=True, exist_ok=True)
        eml_path = outbox / "cpi_mail.eml"
        eml_content = f"To: {params.get('to', 'alerts@sandbox.local')}\nSubject: {params.get('subject', 'CPI Notification')}\n\n{payload}"
        eml_path.write_text(eml_content, encoding="utf-8")
        return json.dumps({"status": "SENT_TO_OUTBOX", "file": str(eml_path)}, indent=2), f"Wrote email to {eml_path.name}"
    if op == "adapter_as2":
        r = requests.post(f"{MOCK_SERVER_URL}/as2/receive", data=payload.encode("utf-8"), timeout=3)
        return r.text, f"AS2 POST -> HTTP {r.status_code} (MDN Receipt)"
    if op == "adapter_odata_v2_batch":
        r = requests.post(f"{MOCK_SERVER_URL}/odata/v2/$batch", data=payload.encode("utf-8"), timeout=3)
        return r.text, f"OData v2 $batch -> HTTP {r.status_code}"
    if op == "adapter_rfc_xi":
        fn = params.get("function_name", "BAPI_EMPLOYEE_GETDATA")
        return f'<?xml version="1.0" encoding="UTF-8"?>\n<rfc:{fn} xmlns:rfc="urn:sap-com:document:sap:rfc:functions"><INPUT>{payload[:200]}</INPUT></rfc:{fn}>', f"Wrapped payload in RFC/XI {fn} envelope"

    # 5. Security & Connectivity
    if op == "sec_basic_auth":
        hdr = cpi_security.encode_basic_auth(params.get("username", "cpi_user"), params.get("password", "cpi_pass"))
        headers["Authorization"] = hdr
        return payload, "Set Authorization: Basic header"
    if op == "sec_oauth2_fetch":
        tok = cpi_security.fetch_oauth2_token(params.get("client_id", "cpi-client"), params.get("client_secret", "cpi-secret"), params.get("scope", "employees.read"))
        if "access_token" in tok:
            headers["Authorization"] = f"Bearer {tok['access_token']}"
        return json.dumps(tok, indent=2), "Fetched OAuth 2.0 Bearer token and set Authorization header"
    if op == "sec_secure_http_call":
        r = requests.get(f"{MOCK_SERVER_URL}/api/secure/employees", headers={k: v for k, v in headers.items() if k == "Authorization"}, timeout=3)
        return r.text, f"Protected API call -> HTTP {r.status_code}"
    if op == "sec_btp_destination":
        return json.dumps(cpi_security.resolve_btp_destination(params.get("name", "S4HANA_IDOC")), indent=2), f"Resolved BTP Destination {params.get('name')}"
    if op == "sec_cert_check":
        return json.dumps(cpi_security.check_certificates(), indent=2), "Checked Keystore/Truststore/SSH certificates"

    # 6. Persistence & Recovery
    if op == "ds_write":
        return json.dumps(cpi_persistence.datastore_write(params.get("store", "orders_ds"), params.get("entry_id", "MSG-101"), payload), indent=2), "Wrote entry to SQLite Data Store"
    if op == "ds_get":
        return json.dumps(cpi_persistence.datastore_get(params.get("store", "orders_ds"), params.get("entry_id", "MSG-101")), indent=2), "Read entry from SQLite Data Store"
    if op == "ds_select":
        return json.dumps(cpi_persistence.datastore_select(params.get("store", "orders_ds"), int(params.get("limit", 10))), indent=2), "Selected entries from SQLite Data Store"
    if op == "ds_delete":
        return json.dumps(cpi_persistence.datastore_delete(params.get("store", "orders_ds"), params.get("entry_id", "MSG-101")), indent=2), "Deleted entry from SQLite Data Store"
    if op == "jms_enqueue":
        return json.dumps(cpi_persistence.queue_enqueue(params.get("queue", "EMP.INBOUND.Q"), payload, headers.get("X-CPI-CorrelationId", "")), indent=2), "Enqueued message to SQLite JMS queue"
    if op == "jms_dequeue":
        return json.dumps(cpi_persistence.queue_dequeue(params.get("queue", "EMP.INBOUND.Q")), indent=2), "Dequeued message from SQLite JMS queue"
    if op == "jms_dlq_move":
        return json.dumps(cpi_persistence.queue_move_to_dlq(params.get("queue", "EMP.INBOUND.Q"), payload, params.get("reason", "Failed")), indent=2), "Moved failed message to Dead-Letter Queue"
    if op == "jms_dlq_reprocess":
        return json.dumps(cpi_persistence.queue_reprocess_dlq(params.get("queue", "EMP.INBOUND.Q")), indent=2), "Reprocessed DLQ messages back to main queue"

    # 7. Operations & Monitoring
    if op == "ops_deploy":
        return json.dumps(cpi_persistence.set_deploy_state(params.get("iflow", "Employee_Sync_iFlow"), params.get("state", "STARTED")), indent=2), f"Set iFlow state to {params.get('state')}"

    # 8. Extended Integration Suite
    if op == "ext_apimgmt_call":
        r = requests.get(f"{MOCK_SERVER_URL}/apimgmt/v1/employees", headers={"x-api-key": params.get("api_key", "cpi-sandbox-key")}, timeout=3)
        return r.text, f"API Mgmt Proxy -> HTTP {r.status_code}"
    if op == "ext_eventmesh_pub":
        body_obj = json.loads(payload) if payload.strip().startswith(("{", "[")) else {"raw": payload}
        r = requests.post(f"{MOCK_SERVER_URL}/eventmesh/publish", json={"topic": params.get("topic", "sap/s4/employee/updated"), "payload": body_obj}, timeout=3)
        return r.text, f"Event Mesh Publish -> HTTP {r.status_code}"
    if op == "ext_tpm_lookup":
        partners = {"ACME_CORP": {"standard": "ASC_X12", "version": "004010", "as2Id": "ACME-AS2", "idoc": "ORDERS05"}}
        p = params.get("partner", "ACME_CORP")
        return json.dumps({"partner": p, "agreement": partners.get(p, {"error": "Unknown partner"})}, indent=2), f"Looked up TPM B2B Agreement for {p}"

    # 5. Live Mock Server Servers
    # 1B. Design-Time
    if op == "map_schema_fields":
        return cpi_components.schema_field_map(payload, params.get("rules", {})), "Applied Message Mapping field rules"
    if op == "design_ext_params":
        return cpi_persistence.apply_ext_params(payload, params.get("params", {})), "Substituted {{externalized}} parameters"
    if op == "design_openapi_inspect":
        spec = json.loads(payload)
        paths = {p: list(methods.keys()) for p, methods in spec.get("paths", {}).items()}
        return json.dumps({"title": spec.get("info", {}).get("title"), "version": spec.get("info", {}).get("version"), "endpoints": paths}, indent=2), f"Parsed OpenAPI spec ({len(paths)} paths)"
    if op == "design_wsdl_inspect":
        root = etree.fromstring(payload.encode("utf-8"))
        ops_found = [el.get("name") for el in root.iter() if isinstance(el.tag, str) and el.tag.split("}")[-1] == "operation" and el.get("name")]
        return json.dumps({"operations": sorted(set(ops_found))}, indent=2), f"Parsed WSDL ({len(set(ops_found))} operations)"
    if op == "design_mig_mag_map":
        edi_obj = json.loads(formats.edi_to_json(payload))
        return json.dumps({"mig_source": "ASC_X12_850", "mag_target": params.get("target_format", "IDOC"), "mapped_segments": len(edi_obj.get("segments", [])), "data": edi_obj}, indent=2), "Executed MIG/MAG B2B mapping"

    # 2. Flow Control, Participants & Events
    if op == "evt_sender_receiver":
        headers["SAP_Sender"] = str(params.get("sender", "ERP_S4"))
        headers["SAP_Receiver"] = str(params.get("receiver", "HR_CLOUD"))
        properties["Adapter_Type"] = str(params.get("adapter", "HTTPS"))
        return payload, f"Set Sender={headers['SAP_Sender']} -> Receiver={headers['SAP_Receiver']} ({properties['Adapter_Type']})"
    if op == "evt_start_timer":
        import datetime as _dt
        properties["SAP_TimerFiredAt"] = _dt.datetime.now(_dt.timezone.utc).isoformat()
        properties["SAP_TimerCron"] = str(params.get("cron", "0 */5 * * *"))
        return payload, f"Timer triggered (cron={properties['SAP_TimerCron']})"
    if op == "evt_end_message":
        properties["SAP_FlowEndState"] = "COMPLETED"
        return payload, f"End Message: {params.get('note', 'Completed')}"
    if op == "evt_error_end":
        raise RuntimeError(params.get("error_message", "Simulated Error End Event"))
    if op == "evt_escalation_end":
        properties["SAP_FlowEndState"] = "ESCALATED"
        properties["SAP_EscalationReason"] = str(params.get("reason", "Escalated"))
        return json.dumps({"status": "ESCALATED", "reason": properties["SAP_EscalationReason"], "payload_preview": payload[:300]}, indent=2), f"Escalation End: {properties['SAP_EscalationReason']}"
    if op == "cpi_xpath_router":
        root = etree.fromstring(payload.encode("utf-8"))
        matched = params.get("default_route", "DEFAULT_ROUTE")
        for rt in params.get("routes", []):
            if root.xpath(rt.get("xpath", "")):
                matched = rt.get("name", "MATCHED")
                break
        properties["SAP_SelectedRoute"] = matched
        return json.dumps({"selected_route": matched, "payload": payload}, indent=2), f"XPath Router selected '{matched}'"
    if op == "cpi_idoc_edi_splitter":
        mode = str(params.get("mode", "AUTO")).upper()
        if mode == "IDOC" or (mode == "AUTO" and payload.lstrip().startswith("<")):
            root = etree.fromstring(payload.encode("utf-8"))
            idocs = root.xpath(".//IDOC") or root.xpath(".//E1EDP01")
            chunks = [etree.tostring(el, pretty_print=True, encoding="unicode") for el in idocs]
            return json.dumps({"splitter": "IDOC", "count": len(chunks), "chunks": chunks}, indent=2), f"Split XML into {len(chunks)} IDoc chunks"
        segs = [s.strip() for s in payload.strip().split("~") if s.strip()]
        chunks = [s + "~" for s in segs]
        return json.dumps({"splitter": "EDI", "count": len(chunks), "chunks": chunks}, indent=2), f"Split EDI into {len(chunks)} segments"
    if op == "cpi_join":
        obj = json.loads(payload)
        if isinstance(obj, dict) and ("branch_1" in obj or "branch_2" in obj):
            merged = [obj.get("branch_1"), obj.get("branch_2")]
            return json.dumps({"joined": merged}, indent=2), "Joined multicast branches into unified payload"
        if isinstance(obj, dict) and "chunks" in obj:
            return json.dumps(obj["chunks"], indent=2), f"Joined {len(obj['chunks'])} chunks"
        return payload, "Join pass-through"
    if op == "cpi_send_async":
        tgt = str(params.get("target", "JMS")).upper()
        dest = str(params.get("destination", "EMP.OUTBOUND.Q"))
        if tgt == "SFTP":
            r = requests.post(f"{MOCK_SERVER_URL}/sftp/files", json={"filename": dest, "content": payload}, timeout=3)
            return json.dumps({"asyncStatus": "202_ACCEPTED", "target": "SFTP", "response": r.json()}, indent=2), f"Async Send -> SFTP ({dest})"
        if tgt == "EVENTMESH":
            r = requests.post(f"{MOCK_SERVER_URL}/eventmesh/publish", json={"topic": dest, "payload": payload}, timeout=3)
            return json.dumps({"asyncStatus": "202_ACCEPTED", "target": "EVENTMESH", "response": r.json()}, indent=2), f"Async Send -> EventMesh ({dest})"
        qres = cpi_persistence.queue_enqueue(dest, payload, headers.get("X-CPI-CorrelationId", ""))
        return json.dumps({"asyncStatus": "202_ACCEPTED", "target": "JMS", "queueResult": qres}, indent=2), f"Async Send -> JMS ({dest})"
    if op in ("cpi_seq_multicast", "cpi_par_multicast"):
        b1 = params.get("branch1_op", "json_add")
        b2 = params.get("branch2_op", "cpi_digest")
        if op == "cpi_par_multicast":
            with ThreadPoolExecutor(max_workers=2) as ex:
                f1 = ex.submit(_exec_op, b1, payload, {"additions": {"branch": "1"}}, dict(headers), dict(properties))
                f2 = ex.submit(_exec_op, b2, payload, {}, dict(headers), dict(properties))
                r1, _ = f1.result()
                r2, _ = f2.result()
        else:
            r1, _ = _exec_op(b1, payload, {"additions": {"branch": "1"}}, dict(headers), dict(properties))
            r2, _ = _exec_op(b2, payload, {}, dict(headers), dict(properties))
        return json.dumps({"multicast": "PARALLEL" if op == "cpi_par_multicast" else "SEQUENTIAL", "branch_1": json.loads(r1) if r1.strip().startswith(("[", "{")) else r1, "branch_2": json.loads(r2) if r2.strip().startswith(("[", "{")) else r2}, indent=2), f"Executed {op} and Joined 2 branches"
    if op == "cpi_process_call":
        sub_op = params.get("sub_op", "cpi_mask")
        out, sum_txt = _exec_op(sub_op, payload, params.get("sub_params", {}), headers, properties)
        return out, f"Process Call -> {sub_op}: {sum_txt}"
    if op == "cpi_looping_call":
        pages = int(params.get("pages", 2))
        collected = []
        for pg in range(1, pages + 1):
            r = requests.get(f"{MOCK_SERVER_URL}/odata/v4/Employees", timeout=3)
            collected.append({"page": pg, "count": len(r.json().get("value", [])), "records": r.json().get("value", [])})
        return json.dumps({"total_pages": pages, "pages": collected}, indent=2), f"Looping Process Call fetched {pages} OData pages"
    if op == "cpi_process_direct":
        addr = params.get("address", "/iflow/downstream")
        sub_op = params.get("op", "cpi_validate_json")
        out, _ = _exec_op(sub_op, payload, {}, headers, properties)
        headers["X-ProcessDirect-Target"] = addr
        return out, f"ProcessDirect handoff to {addr}"

    # 3. Real Local Adapters
    if op == "adapter_jdbc":
        return json.dumps(cpi_persistence.jdbc_execute(params.get("sql", "SELECT * FROM employees_jdbc")), indent=2), "Executed SQL against SQLite JDBC"
    if op == "adapter_mail":
        outbox = get_sftp_root() / "mail_outbox"
        outbox.mkdir(parents=True, exist_ok=True)
        eml_path = outbox / "cpi_mail.eml"
        eml_content = f"To: {params.get('to', 'alerts@sandbox.local')}\nSubject: {params.get('subject', 'CPI Notification')}\n\n{payload}"
        eml_path.write_text(eml_content, encoding="utf-8")
        return json.dumps({"status": "SENT_TO_OUTBOX", "file": str(eml_path)}, indent=2), f"Wrote email to {eml_path.name}"
    if op == "adapter_as2":
        r = requests.post(f"{MOCK_SERVER_URL}/as2/receive", data=payload.encode("utf-8"), timeout=3)
        return r.text, f"AS2 POST -> HTTP {r.status_code} (MDN Receipt)"
    if op == "adapter_odata_v2_batch":
        r = requests.post(f"{MOCK_SERVER_URL}/odata/v2/$batch", data=payload.encode("utf-8"), timeout=3)
        return r.text, f"OData v2 $batch -> HTTP {r.status_code}"
    if op == "adapter_rfc_xi":
        fn = params.get("function_name", "BAPI_EMPLOYEE_GETDATA")
        return f'<?xml version="1.0" encoding="UTF-8"?>\n<rfc:{fn} xmlns:rfc="urn:sap-com:document:sap:rfc:functions"><INPUT>{payload[:200]}</INPUT></rfc:{fn}>', f"Wrapped payload in RFC/XI {fn} envelope"

    # 5. Security & Connectivity
    if op == "sec_basic_auth":
        hdr = cpi_security.encode_basic_auth(params.get("username", "cpi_user"), params.get("password", "cpi_pass"))
        headers["Authorization"] = hdr
        return payload, "Set Authorization: Basic header"
    if op == "sec_oauth2_fetch":
        tok = cpi_security.fetch_oauth2_token(params.get("client_id", "cpi-client"), params.get("client_secret", "cpi-secret"), params.get("scope", "employees.read"))
        if "access_token" in tok:
            headers["Authorization"] = f"Bearer {tok['access_token']}"
        return json.dumps(tok, indent=2), "Fetched OAuth 2.0 Bearer token and set Authorization header"
    if op == "sec_secure_http_call":
        r = requests.get(f"{MOCK_SERVER_URL}/api/secure/employees", headers={k: v for k, v in headers.items() if k == "Authorization"}, timeout=3)
        return r.text, f"Protected API call -> HTTP {r.status_code}"
    if op == "sec_btp_destination":
        return json.dumps(cpi_security.resolve_btp_destination(params.get("name", "S4HANA_IDOC")), indent=2), f"Resolved BTP Destination {params.get('name')}"
    if op == "sec_cert_check":
        return json.dumps(cpi_security.check_certificates(), indent=2), "Checked Keystore/Truststore/SSH certificates"

    # 6. Persistence & Recovery
    if op == "ds_write":
        return json.dumps(cpi_persistence.datastore_write(params.get("store", "orders_ds"), params.get("entry_id", "MSG-101"), payload), indent=2), "Wrote entry to SQLite Data Store"
    if op == "ds_get":
        return json.dumps(cpi_persistence.datastore_get(params.get("store", "orders_ds"), params.get("entry_id", "MSG-101")), indent=2), "Read entry from SQLite Data Store"
    if op == "ds_select":
        return json.dumps(cpi_persistence.datastore_select(params.get("store", "orders_ds"), int(params.get("limit", 10))), indent=2), "Selected entries from SQLite Data Store"
    if op == "ds_delete":
        return json.dumps(cpi_persistence.datastore_delete(params.get("store", "orders_ds"), params.get("entry_id", "MSG-101")), indent=2), "Deleted entry from SQLite Data Store"
    if op == "jms_enqueue":
        return json.dumps(cpi_persistence.queue_enqueue(params.get("queue", "EMP.INBOUND.Q"), payload, headers.get("X-CPI-CorrelationId", "")), indent=2), "Enqueued message to SQLite JMS queue"
    if op == "jms_dequeue":
        return json.dumps(cpi_persistence.queue_dequeue(params.get("queue", "EMP.INBOUND.Q")), indent=2), "Dequeued message from SQLite JMS queue"
    if op == "jms_dlq_move":
        return json.dumps(cpi_persistence.queue_move_to_dlq(params.get("queue", "EMP.INBOUND.Q"), payload, params.get("reason", "Failed")), indent=2), "Moved failed message to Dead-Letter Queue"
    if op == "jms_dlq_reprocess":
        return json.dumps(cpi_persistence.queue_reprocess_dlq(params.get("queue", "EMP.INBOUND.Q")), indent=2), "Reprocessed DLQ messages back to main queue"

    # 7. Operations & Monitoring
    if op == "ops_deploy":
        return json.dumps(cpi_persistence.set_deploy_state(params.get("iflow", "Employee_Sync_iFlow"), params.get("state", "STARTED")), indent=2), f"Set iFlow state to {params.get('state')}"

    # 8. Extended Integration Suite
    if op == "ext_apimgmt_call":
        r = requests.get(f"{MOCK_SERVER_URL}/apimgmt/v1/employees", headers={"x-api-key": params.get("api_key", "cpi-sandbox-key")}, timeout=3)
        return r.text, f"API Mgmt Proxy -> HTTP {r.status_code}"
    if op == "ext_eventmesh_pub":
        body_obj = json.loads(payload) if payload.strip().startswith(("{", "[")) else {"raw": payload}
        r = requests.post(f"{MOCK_SERVER_URL}/eventmesh/publish", json={"topic": params.get("topic", "sap/s4/employee/updated"), "payload": body_obj}, timeout=3)
        return r.text, f"Event Mesh Publish -> HTTP {r.status_code}"
    if op == "ext_tpm_lookup":
        partners = {"ACME_CORP": {"standard": "ASC_X12", "version": "004010", "as2Id": "ACME-AS2", "idoc": "ORDERS05"}}
        p = params.get("partner", "ACME_CORP")
        return json.dumps({"partner": p, "agreement": partners.get(p, {"error": "Unknown partner"})}, indent=2), f"Looked up TPM B2B Agreement for {p}"

    if op == "send_mock_rest":
        ep = params.get("endpoint", "/api/rest/employees")
        r = requests.post(f"{MOCK_SERVER_URL}{ep}", data=payload.encode("utf-8"), headers={"Content-Type": "application/json", **headers}, timeout=3)
        return r.text, f"HTTP {r.status_code} from {MOCK_SERVER_URL}{ep}"
    if op == "send_mock_soap":
        ep = params.get("endpoint", "/soap/EmployeeService")
        r = requests.post(f"{MOCK_SERVER_URL}{ep}", data=payload.encode("utf-8"), headers={"Content-Type": "text/xml; charset=utf-8", **headers}, timeout=3)
        return r.text, f"HTTP {r.status_code} from {MOCK_SERVER_URL}{ep}"
    if op == "send_mock_odata":
        ep = params.get("endpoint", "/odata/v4/Employees")
        r = requests.post(f"{MOCK_SERVER_URL}{ep}", data=payload.encode("utf-8"), headers={"Content-Type": "application/json", **headers}, timeout=3)
        return r.text, f"HTTP {r.status_code} from {MOCK_SERVER_URL}{ep}"
    if op == "send_mock_idoc":
        ep = params.get("endpoint", "/sap/idoc/ORDERS05")
        r = requests.post(f"{MOCK_SERVER_URL}{ep}", data=payload.encode("utf-8"), headers={"Content-Type": "application/xml", **headers}, timeout=3)
        return r.text, f"HTTP {r.status_code} from {MOCK_SERVER_URL}{ep}"
    if op == "send_mock_sftp":
        fname = params.get("filename", "output.txt")
        r = requests.post(f"{MOCK_SERVER_URL}/sftp/files", json={"filename": fname, "content": payload}, timeout=3)
        return r.text, f"Wrote {fname} to Mock Server SFTP drop (HTTP {r.status_code})"

    raise ValueError(f"Unknown pipeline op: {op}")


def run_custom_pipeline(initial_payload: str, steps_spec: list[dict[str, Any]]) -> dict[str, Any]:
    current = initial_payload
    headers: dict[str, str] = {}
    properties: dict[str, Any] = {}
    trace: list[dict[str, Any]] = []

    has_exc_handler = any(s.get("op") == "cpi_exception_subprocess" for s in steps_spec)
    mpl_status = "COMPLETED"
    mpl_err = ""
    try:
        for idx, step in enumerate(steps_spec, start=1):
            op = step["op"]
            params = step.get("params", {}) or {}
            before = current
            before_bytes = len(before.encode("utf-8"))
            try:
                after, summary = _exec_op(op, before, params, headers, properties)
            except Exception as step_exc:
                if not has_exc_handler:
                    raise
                mpl_status = "ESCALATED"
                mpl_err = str(step_exc)
                after = cpi_components.exception_subprocess_wrap(before, simulated_error=str(step_exc))
                summary = f"CAUGHT BY EXCEPTION SUBPROCESS: {step_exc}"
                after_bytes = len(after.encode("utf-8"))
                trace.append({
                    "step_num": idx,
                    "op": op,
                    "summary": summary,
                    "before_bytes": before_bytes,
                    "after_bytes": after_bytes,
                    "delta_bytes": after_bytes - before_bytes,
                    "headers": dict(headers),
                    "properties": dict(properties),
                    "before": before,
                    "after": after,
                    "diff": _make_diff(before, after),
                })
                current = after
                break
            after_bytes = len(after.encode("utf-8"))
            trace.append({
                "step_num": idx,
                "op": op,
                "summary": summary,
                "before_bytes": before_bytes,
                "after_bytes": after_bytes,
                "delta_bytes": after_bytes - before_bytes,
                "headers": dict(headers),
                "properties": dict(properties),
                "before": before,
                "after": after,
                "diff": _make_diff(before, after),
            })
            current = after
            if op in ("evt_end_message", "evt_escalation_end"):
                if properties.get("SAP_FlowEndState") == "ESCALATED":
                    mpl_status = "ESCALATED"
                break
    except Exception as exc:
        mpl_status = "FAILED"
        mpl_err = str(exc)
        raise
    finally:
        cpi_persistence.record_mpl(
            iflow_name="Sandbox_Custom_Pipeline",
            status=mpl_status,
            correlation_id=headers.get("X-CPI-CorrelationId", ""),
            custom_headers=properties.get("_mpl_custom_headers", {}),
            attachments=properties.get("_mpl_attachments", []),
            error_text=mpl_err,
        )

    return {
        "input_bytes": len(initial_payload.encode("utf-8")),
        "output_bytes": len(current.encode("utf-8")),
        "output": current,
        "headers": headers,
        "properties": properties,
        "trace": trace,
    }
