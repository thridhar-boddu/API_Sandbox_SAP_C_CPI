# API Transformation Sandbox & Mock Server Server Lab

A local **SAP CPI / API Transformation Practice Sandbox** with an integrated **Local Multi-Protocol Server Simulator**.

---

## 1. Prerequisites
- **Python 3.11+** (verified on Python 3.14) with `lxml` and `requests` installed.
- No external database or cloud connection required—everything runs locally on `127.0.0.1`.

---

## 2. How to Start

Open PowerShell and run:

```powershell
cd c:\Users\Thridhar\Desktop\reverseproject\HTTP client\cpi-transformation-lab
python sandbox_app.py
```

This starts two local HTTP servers (defaults):
- **Sandbox Web UI**: `http://127.0.0.1:8850`
- **Mock Server Multi-Protocol Server**: `http://127.0.0.1:8843`

### Custom Ports (Python or `.exe`)
Choose any port numbers with `--ui-port` and `--mock-port` (or env vars `CPI_SANDBOX_UI_PORT`, `CPI_SANDBOX_MOCK_PORT`):

```powershell
python sandbox_app.py --ui-port 9000 --mock-port 9001
# or with the Windows binary:
.\CPI-Transformation-Sandbox.exe --ui-port 9000 --mock-port 9001
```

Open **`http://127.0.0.1:8850`** in your browser. Press `Ctrl+C` in the terminal to stop both servers.

---

## 3. Using the Sandbox UI (`http://127.0.0.1:8850`)

### A. Pick a Starting Payload
- **Protocol / Format Starters (Top-Right Dropdown)**: Choose an individual starting payload with an empty pipeline (`Protocol: REST JSON`, `REST XML`, `SOAP 1.1 XML`, `OData v4 JSON`, `SAP IDoc XML (ORDERS05)`, `EDI (X12)`, `SFTP CSV`, or `Fixed-Width Flat File`), or pick an example chain.
- **Custom Columns & Schema (`🛠 Mock Domain`)**:
  1. Click **🛠 Mock Domain**.
  2. Choose **Format** (`JSON`, `CSV`, or `XML`) and **Rows** (`1`–`100`).
  3. Click **+ Add Column** to define your own column names, pick any Mock Server generator (`SEQUENTIAL_NUMBER`, `RANDOM_PERSON_FULL_NAME`, `RANDOM_DECIMAL_NUMBER`, `RANDOM_DATE`, `RANDOM_CURRENCY_CODE`, `RANDOM_CUSTOM_LIST_ITEM`, etc.), and optionally enter a list (e.g. `IT,FIN,HR`) or sequence start (e.g. `101`).
  4. Click **⚡ Generate & Load** to populate **Input Payload**.
- **`⚡ Mock Data`**: Regenerates fresh randomized rows using your current Mock Domain schema.

### B. Build Any Transformation Pipeline
1. Type a keyword in **Filter steps...** (e.g., `base64`, `xpath`, `xslt`, `soap`, `idoc`, `gather`, `script`, `mask`) or browse the grouped **+ Add Step** dropdown.
2. Click **+ Add Step** to append the transformation to your pipeline.
3. Click any step chip to edit its JSON options in the inline options bar, use **◀ / ▶** to reorder steps, **✕** to remove a step, or **Clear** to reset the pipeline.
4. Click **▶ Run Transformation**.

### C. Inspect Physical Output & Server Logs
- **Final Output (Right Pane)**: Displays the transformed result with exact byte count and a **Copy** button.
- **Step-by-Step Changes Tab**: Shows a horizontal timeline of every step (`before_bytes → after_bytes`, delta, summary, and intermediate payload).
- **Quick Presets (17) Tab**: One-click preset scenarios covering Sections 1–6 (including `.xlsx` round-trips, XSLT 1.0, and live SOAP/OData/SFTP flows).
- **Live Mock Server Server Logs Tab**: Shows every HTTP/SOAP/OData/IDoc/SFTP call received by `127.0.0.1:8843`.

---

## 4. Using the Mock Server Server Directly (HTTP client / curl)

Point HTTP client or `curl` at `http://127.0.0.1:8843`:

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/health` | Server health check |
| `GET` | `/generators` | List Mock Server formats, generators, and actions |
| `POST` | `/generate` | Generate mock JSON/XML/CSV/SQL data |
| `GET` / `POST` | `/api/rest/employees` | REST JSON or REST XML (`Accept: application/xml`) |
| `POST` | `/soap/EmployeeService` | SOAP 1.1/1.2 XML endpoint (returns SOAP Response or Fault) |
| `GET` / `POST` | `/odata/v4/Employees` | OData v4 JSON endpoint |
| `POST` | `/sap/idoc/ORDERS05` | SAP IDoc XML receiver (`EDI_DC40` / `E1EDP01`) |
| `GET` | `/api/lookup/departments` | Department enrichment lookup (`?code=IT`) |
| `GET` | `/api/lookup/currencies` | Currency enrichment lookup |
| `GET` / `POST` | `/sftp/files` | List or write files into `sftp_drop/` |
| `GET` | `/api/inspector/logs` | View live wire traffic logs |

---

## 5. Running the Automated Test Suite

```powershell
python c:\Users\Thridhar\Desktop\reverseproject\HTTP client\cpi-transformation-lab\tests\test_all_transformations.py
```
