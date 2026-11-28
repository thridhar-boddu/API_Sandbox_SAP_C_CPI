# WORKING.md — Architecture & Internals

This document explains how the **CPI Transformation Sandbox** and **Mock Server Server Simulator** work internally.

---

## 1. Origin: Reverse-Engineering Summary
- **`local mock server`** (in the parent `workspace/` directory) was analyzed via its PE headers and PyInstaller CArchive (`MEI` cookie, Python 3.11 `PYZ.pyz`, 1,040 modules). Its generator enums (`Generators`, `GeneratorActions`, `GeneratorFormats`), `DataGenerator` contract, and `CompleteMockDataAPI` routes (`/`, `/health`, `/generators`, `/generate`) were extracted and reconstructed in `mock_server/` to run natively on Python 3.14.
- **`HTTP client` Desktop v12.38.6** (`app-12.38.6/resources/app.asar`) was inspected for its Electron/runtime structure and local mock/execution architecture.

---

## 2. Directory Layout

```text
cpi-transformation-lab/
├── sandbox_app.py                  # Dual-server entrypoint + Web UI (:8850)
├── mock_server/
│   ├── generators.py               # MockDataGenerator & action/format enums
│   └── server.py                   # Multi-protocol HTTP/SFTP simulator (:8843)
├── engine/
│   ├── formats.py                  # Format-to-format & protocol converters
│   ├── structural.py               # Same-format JSON/XML/CSV + XSLT 1.0
│   ├── values.py                   # Data-type, date/tz/epoch, unit & conditional rules
│   ├── advanced.py                 # Splitters, Gather, Aggregator, Enricher, Masking, XSD
│   ├── cpi_components.py           # Base64, GZIP, MIME, Script, Digest, XML Sign, Variables, JSON Schema
│   ├── pipeline.py                 # Composable step-by-step runner + unified diff tracer
│   └── scenarios.py                # 17 preset scenarios with step traces
├── sftp_drop/                      # Physical SFTP drop folder & persisted CPI state files
└── tests/
    └── test_all_transformations.py # End-to-end unit & live-server integration tests
```

---

## 3. Request & Execution Flow

### A. Startup (`sandbox_app.py`)
1. `main()` calls `start_mock_server("127.0.0.1", 8843)` and runs the Mock Server `ThreadingHTTPServer` in a daemon thread.
2. `main()` starts `SandboxHandler` on `127.0.0.1:8850` to serve the single-page HTML/JS UI (`GET /`) and JSON APIs:
   - `GET /api/pipeline/ops` → returns `AVAILABLE_STEPS` from `engine/pipeline.py`.
   - `POST /api/pipeline/run` → runs `run_custom_pipeline(payload, steps)`.
   - `GET /api/scenarios` & `POST /api/run` → lists and executes preset scenarios in `engine/scenarios.py`.
   - `POST /api/mock/custom` → proxies custom schema generation to `POST http://127.0.0.1:8843/generate`.
   - `GET /api/mock/logs` → proxies wire logs from `GET http://127.0.0.1:8843/api/inspector/logs`.

### B. Composable Pipeline Execution (`engine/pipeline.py`)
`run_custom_pipeline(initial_payload, steps_spec)` maintains a mutable message context:
- `current` (string payload)
- `headers` (`dict[str, str]` — CPI Message Headers)
- `properties` (`dict[str, Any]` — CPI Exchange Properties)

For each step in `steps_spec`, `_exec_op(op, before, params, headers, properties)` executes the transformation and records:
- `before_bytes`, `after_bytes`, `delta_bytes`
- `headers` and `properties` snapshots after that step
- `before`, `after`, and `diff` (computed via `difflib.unified_diff`)

### C. Transformation Modules
- **`engine/formats.py`**:
  - Uses `lxml.etree` for XML DOM parsing/serialization, `@attr` / `#text` mapping, and SOAP 1.1 Envelope wrapping/unwrapping.
  - Uses Python's `csv` module for delimited I/O and fixed-width byte slicing (`[(field, width)]`).
  - Uses `zipfile` + `lxml.etree` to build and parse real OOXML `.xlsx` archives (`[Content_Types].xml`, `xl/workbook.xml`, `xl/worksheets/sheet1.xml`) with no external Excel dependency.
  - Parses/serializes EDI segments (`~` / `*`) and maps to/from SAP IDoc `ORDERS05` (`EDI_DC40`, `E1EDK01`, `E1EDP01`, `E1EDP19`).
- **`engine/structural.py`**:
  - Recursively transforms JSON dicts/lists (rename, remove, add, type-cast, flatten/nest, merge/split, filter/sort/dedup, reorder, defaults).
  - Applies XML DOM transforms and real **XSLT 1.0** stylesheets via `lxml.etree.XSLT`.
  - Cleans and reshapes CSV/flat files (header/trailer stripping, blank-line filtering, quoted/embedded commas, date/decimal reformatting, fixed-width conversion).
- **`engine/values.py`**:
  - Uses `decimal.Decimal` for precision/rounding, `zoneinfo.ZoneInfo` (with fixed-offset fallback if `tzdata` is absent on Windows) for timezone conversion, `datetime` for epoch/diff/add-days, and `apply_conditional_rules` for salary/country/department/status routing and rejection.
- **`engine/advanced.py` & `engine/cpi_components.py`**:
  - Implements `CPIMessage`, `content_modifier_full` (`${in.body}`, `${header.*}`, `${property.*}`), `general_splitter` vs. `iterating_splitter`, `gather_xml`, `aggregate_by_key`, `cpi_router`, `enrich_records` (fetching live from `:8843/api/lookup/departments`), `mask_sensitive_data`, `one_to_many` / `many_to_one`, `xml_xpath_filter`, `run_script_step`, `base64_*`, `gzip_*`, `mime_multipart_*`, `message_digest` (SHA-256 / HMAC), `xml_sign_envelope`, `validate_xml_xsd` (`lxml.etree.XMLSchema`), `validate_json_schema`, `write_variable` / `get_variables` (`sftp_drop/_cpi_variables.json`), and `idempotent_check` (`sftp_drop/_cpi_idempotent_ids.json`).

### D. Mock Server Multi-Protocol Simulator (`mock_server/server.py`)
- `ServerState` holds in-memory sample datasets (`employees`, `departments`, `currencies`), `MockDataGenerator`, and a thread-safe `logs` ring buffer (last 100 calls).
- Every non-inspector request is recorded with method, path, HTTP status, request/response byte sizes, selected headers, and payload previews.
- `POST /sftp/files` writes physical files directly into `sftp_drop/`.
