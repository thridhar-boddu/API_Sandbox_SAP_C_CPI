"""
Clean, Intuitive API Transformation Practice Sandbox + Mock Server Simulator.
Starts:
  - Mock Server Multi-Protocol Simulator on http://127.0.0.1:8843
  - Interactive Sandbox Web UI on http://127.0.0.1:8850
"""
from __future__ import annotations

import argparse
import json
import os
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
import requests

from engine import cpi_persistence, cpi_security, pipeline, scenarios
from engine.pipeline import AVAILABLE_STEPS, run_custom_pipeline
from engine.scenarios import list_scenarios, run_scenario
from mock_server.server import start_mock_server

MOCK_SERVER_BASE = os.environ.get("CPI_SANDBOX_MOCK_URL", "http://127.0.0.1:8843")
BIND_HOST = os.environ.get("CPI_SANDBOX_HOST", "127.0.0.1")
UI_PORT = int(os.environ.get("CPI_SANDBOX_UI_PORT", "8850"))
MOCK_PORT = int(os.environ.get("CPI_SANDBOX_MOCK_PORT", "8843"))
_mock_srv: ThreadingHTTPServer | None = None
_ui_srv: ThreadingHTTPServer | None = None
_mock_thread: threading.Thread | None = None
_ui_thread: threading.Thread | None = None
_port_lock = threading.Lock()

HTML_UI = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>API Transformation Sandbox</title>
<style>
  :root {
    --bg: #0b1020; --surface: #131a2e; --surface2: #1b2440; --border: #283558;
    --text: #e2e8f0; --muted: #94a3b8; --accent: #38bdf8; --green: #22c55e; --red: #ef4444;
    --code-size: 13px;
  }
  * { box-sizing: border-box; }
  body { margin:0; font-family: Inter, system-ui, -apple-system, Segoe UI, Roboto, sans-serif; background:var(--bg); color:var(--text); height:100vh; display:flex; flex-direction:column; overflow:hidden; }

  /* Top Header */
  header { padding:12px 20px; background:var(--surface); border-bottom:1px solid var(--border); display:flex; align-items:center; justify-content:space-between; gap:16px; }
  .brand { display:flex; align-items:center; gap:10px; }
  .brand h1 { margin:0; font-size:16px; font-weight:700; color:#fff; }
  .brand span { font-size:12px; color:var(--accent); background:#0c2d48; padding:3px 8px; border-radius:99px; }
  .top-actions { display:flex; gap:10px; align-items:center; }

  /* Buttons & Selects */
  button { font-family:inherit; cursor:pointer; border:none; border-radius:8px; font-weight:600; font-size:13px; padding:8px 14px; transition:opacity .15s; }
  button:hover { opacity:.9; }
  .btn-primary { background:var(--green); color:#052e16; }
  .btn-accent { background:var(--accent); color:#082f49; }
  .btn-ghost { background:var(--surface2); color:var(--text); border:1px solid var(--border); }
  .btn-sm { padding:5px 10px; font-size:12px; border-radius:6px; }
  select { background:var(--surface2); color:var(--text); border:1px solid var(--border); border-radius:8px; padding:7px 10px; font-size:13px; }

  /* Pipeline Flow Bar */
  .flow-bar { padding:12px 20px; background:var(--surface); border-bottom:1px solid var(--border); display:flex; align-items:center; gap:10px; flex-wrap:wrap; }
  .flow-label { font-size:12px; font-weight:700; color:var(--muted); text-transform:uppercase; letter-spacing:.05em; }
  .chips { display:flex; align-items:center; gap:6px; flex-wrap:wrap; flex:1; }
  .chip { display:inline-flex; align-items:center; gap:6px; background:var(--surface2); border:1px solid var(--border); padding:6px 10px; border-radius:8px; font-size:12.5px; cursor:pointer; }
  .chip.active { border-color:var(--accent); background:#172e4f; }
  .chip .rm { color:var(--muted); font-size:12px; margin-left:4px; }
  .chip .rm:hover { color:var(--red); }
  .arrow { color:var(--muted); font-size:13px; }

  /* Workspace Layout with Collapsible Component Palette */
  .app-body { flex:1; display:flex; min-height:0; overflow:hidden; }
  .palette { width:290px; background:#090d1a; border-right:1px solid var(--border); display:flex; flex-direction:column; overflow:hidden; flex-shrink:0; }
  .palette.collapsed { display:none; }
  .palette-hdr { padding:10px 12px; border-bottom:1px solid var(--border); display:flex; flex-direction:column; gap:8px; background:var(--surface); }
  .palette-hdr input { width:100%; background:var(--surface2); color:var(--text); border:1px solid var(--border); border-radius:6px; padding:7px 10px; font-size:12.5px; outline:none; }
  .palette-hdr input:focus { border-color:var(--accent); }
  .palette-list { flex:1; overflow-y:auto; padding:8px; }
  .cat-grp { margin-bottom:6px; border:1px solid var(--border); border-radius:8px; overflow:hidden; background:var(--surface); }
  .cat-btn { width:100%; text-align:left; background:var(--surface2); color:#fff; padding:8px 10px; font-size:12px; font-weight:700; display:flex; justify-content:space-between; align-items:center; border-radius:0; }
  .cat-items { display:flex; flex-direction:column; padding:4px; gap:3px; }
  .cat-items.hidden { display:none; }
  .pal-item { width:100%; text-align:left; background:transparent; color:var(--text); padding:6px 8px; border-radius:6px; font-size:12px; font-weight:500; border:1px solid transparent; display:flex; justify-content:space-between; align-items:center; }
  .pal-item:hover { background:var(--surface2); border-color:var(--accent); color:#fff; }
  .pal-plus { color:var(--accent); font-weight:700; font-size:13px; }
  .main-col { flex:1; display:flex; flex-direction:column; min-width:0; overflow:hidden; }

  /* Main 2-Pane Editor */
  .panes { flex:1; display:flex; padding:12px 16px; min-height:110px; gap:0; overflow:hidden; }
  .pane { flex:1; min-width:180px; background:var(--surface); border:1px solid var(--border); border-radius:10px; display:flex; flex-direction:column; overflow:hidden; }
  .pane-hdr { padding:10px 14px; border-bottom:1px solid var(--border); display:flex; justify-content:space-between; align-items:center; font-size:12.5px; font-weight:600; color:var(--muted); }
  textarea, pre.code { flex:1; margin:0; padding:14px; background:#090d1a; color:#e2e8f0; border:none; font-family:Consolas, Monaco, monospace; font-size:var(--code-size); line-height:1.5; resize:none; overflow:auto; outline:none; }

  /* Draggable Splitters */
  .resizer-v { width:8px; cursor:col-resize; background:transparent; flex-shrink:0; display:flex; align-items:center; justify-content:center; }
  .resizer-v::after { content:''; width:2px; height:36px; border-radius:2px; background:var(--border); }
  .resizer-v:hover::after { background:var(--accent); }
  .resizer-h { height:8px; cursor:row-resize; background:var(--bg); border-top:1px solid var(--border); flex-shrink:0; display:flex; align-items:center; justify-content:center; }
  .resizer-h::after { content:''; width:48px; height:3px; border-radius:2px; background:var(--border); }
  .resizer-h:hover::after { background:var(--accent); }

  /* Bottom Tabs (Resizable) */
  .bottom { height:260px; min-height:120px; background:var(--surface); display:flex; flex-direction:column; flex-shrink:0; }
  .tabs { display:flex; align-items:center; gap:4px; padding:6px 20px 0; border-bottom:1px solid var(--border); background:var(--bg); }
  .tab { background:transparent; color:var(--muted); border-radius:8px 8px 0 0; padding:8px 14px; font-size:12.5px; border:1px solid transparent; border-bottom:none; }
  .tab.active { background:var(--surface); color:#fff; border-color:var(--border); }
  .tab-body { flex:1; overflow:auto; padding:12px 20px; display:flex; flex-direction:column; }
  .hidden { display:none !important; }

  /* Step Cards (Both-axis resizable + Stacked mode) */
  .timeline { display:flex; gap:12px; overflow:auto; padding-bottom:6px; flex:1; align-items:stretch; }
  .timeline.stacked { flex-direction:column; overflow-x:hidden; overflow-y:auto; }
  .step-card { width:400px; min-width:260px; min-height:170px; max-width:95vw; background:var(--bg); border:1px solid var(--border); border-radius:8px; padding:10px 12px; flex-shrink:0; display:flex; flex-direction:column; gap:6px; resize:both; overflow:auto; }
  .timeline.stacked .step-card { width:100%; min-height:190px; resize:vertical; }
  .step-card-hdr { display:flex; justify-content:space-between; align-items:center; gap:8px; font-size:12.5px; font-weight:700; color:var(--accent); }
  .step-card-sub { font-size:11.5px; color:var(--muted); }
  .step-card pre { margin:0; padding:10px; background:var(--surface); border-radius:6px; font-size:var(--code-size); line-height:1.5; flex:1; min-height:90px; overflow:auto; color:#cbd5e1; white-space:pre-wrap; word-break:break-word; }

  /* Preset Grid */
  .preset-grid { display:grid; grid-template-columns:repeat(auto-fill, minmax(240px, 1fr)); gap:8px; }
  .preset-item { text-align:left; background:var(--bg); border:1px solid var(--border); padding:9px 12px; border-radius:8px; color:var(--text); font-size:12.5px; font-weight:500; }
  .preset-item:hover { border-color:var(--accent); }
  .preset-sec { font-size:10.5px; color:var(--accent); display:block; margin-bottom:2px; }

  /* Multi-line Step Options Editor */
  .param-bar { padding:10px 20px; background:#0f172a; border-bottom:1px solid var(--border); display:flex; flex-direction:column; gap:8px; font-size:12.5px; }
  .param-bar-hdr { display:flex; justify-content:space-between; align-items:center; gap:10px; }
  .param-bar textarea { width:100%; min-height:95px; max-height:360px; background:#090d1a; color:var(--text); border:1px solid var(--border); border-radius:6px; padding:10px; font-family:Consolas, Monaco, monospace; font-size:var(--code-size); line-height:1.45; resize:vertical; outline:none; }
  .param-bar textarea:focus { border-color:var(--accent); }

  /* Mock Domain Creator Modal */
  .modal-backdrop { position:fixed; inset:0; background:rgba(2,6,23,.75); display:flex; align-items:center; justify-content:center; z-index:50; }
  .modal { width:min(760px, 94vw); max-height:85vh; background:var(--surface); border:1px solid var(--border); border-radius:12px; display:flex; flex-direction:column; overflow:hidden; }
  .modal-hdr { padding:12px 16px; border-bottom:1px solid var(--border); display:flex; justify-content:space-between; align-items:center; font-weight:700; }
  .modal-body { padding:14px 16px; overflow-y:auto; display:flex; flex-direction:column; gap:10px; }
  .col-row { display:grid; grid-template-columns:1.2fr 1.6fr 1.2fr auto; gap:8px; align-items:center; }
  .col-row input, .modal-meta input { background:var(--surface2); color:var(--text); border:1px solid var(--border); border-radius:6px; padding:7px 10px; font-size:12.5px; }
  .modal-meta { display:flex; gap:12px; align-items:center; flex-wrap:wrap; padding-bottom:8px; border-bottom:1px solid var(--border); font-size:12.5px; }
  .modal-ftr { padding:12px 16px; border-top:1px solid var(--border); display:flex; justify-content:space-between; align-items:center; }
</style>
</head>
<body>
  <header>
    <div class="brand">
      <button class="btn-ghost btn-sm" onclick="togglePalette()" title="Show/Hide Component Palette">☰ Palette</button>
      <h1>API Transformation Sandbox</h1>
      <span id="mock-port-badge" style="cursor:pointer;" onclick="openPortsModal()" title="Click to change ports">UI :8850 | Mock :8843</span>
    </div>
    <div class="top-actions">
      <button class="btn-ghost btn-sm" onclick="adjustFont(-1)" title="Decrease code font size">A-</button>
      <button class="btn-ghost btn-sm" onclick="adjustFont(1)" title="Increase code font size">A+</button>
      <button class="btn-ghost" onclick="openPortsModal()">⚙ Ports</button>
      <select id="starter-select" onchange="loadStarter(this.value)">
        <optgroup label="Individual Protocol / Format Starters (Empty Pipeline)">
          <option value="proto_rest_json">Protocol: REST JSON</option>
          <option value="proto_rest_xml">Protocol: REST XML</option>
          <option value="proto_soap">Protocol: SOAP 1.1 XML</option>
          <option value="proto_odata">Protocol: OData v4 JSON</option>
          <option value="proto_idoc">Protocol: SAP IDoc XML (ORDERS05)</option>
          <option value="proto_edi">Protocol: EDI (X12)</option>
          <option value="proto_csv">Protocol: SFTP CSV</option>
          <option value="proto_fixed">Protocol: Fixed-Width Flat File</option>
        </optgroup>
        <optgroup label="Example Multi-Step Chains">
          <option value="csv_soap">Example: CSV → JSON → Enrich → SOAP XML</option>
          <option value="json_xml">Example: JSON → Filter/Rename → XML</option>
        </optgroup>
      </select>
      <button class="btn-ghost" onclick="openDomainModal()">🛠 Mock Domain</button>
      <button class="btn-ghost" onclick="fetchMockData()">⚡ Mock Data</button>
      <button class="btn-primary" onclick="runPipeline()">▶ Run Transformation</button>
    </div>
  </header>

  <div class="app-body">
    <aside id="palette" class="palette">
      <div class="palette-hdr">
        <div style="display:flex; justify-content:space-between; align-items:center; font-size:12px; font-weight:700; color:var(--accent);">
          <span>COMPONENT PALETTE</span>
          <span style="color:var(--muted); font-weight:400;">Click to add</span>
        </div>
        <input id="pal-search" type="text" placeholder="Search components (e.g. xslt, oauth, soap)..." oninput="renderPalette(this.value)"/>
      </div>
      <div id="palette-list" class="palette-list"></div>
    </aside>
    <div id="pal-resizer" class="resizer-v" title="Drag to resize palette"></div>
    <div class="main-col">
      <div class="flow-bar">
        <span class="flow-label">Pipeline:</span>
        <div id="chips" class="chips"></div>
        <button class="btn-ghost btn-sm" onclick="clearPipeline()">Clear</button>
      </div>

      <div id="param-bar" class="param-bar hidden">
        <div class="param-bar-hdr">
          <div style="display:flex; align-items:center; gap:10px;">
            <span id="param-label" style="color:var(--accent); font-weight:600;"></span>
            <span id="param-valid" class="badge" style="color:var(--green);">Valid JSON</span>
          </div>
          <div style="display:flex; gap:8px;">
            <button class="btn-ghost btn-sm" onclick="formatParamJson()">Format JSON</button>
            <button class="btn-ghost btn-sm" onclick="closeParamBar()">Done</button>
          </div>
        </div>
        <textarea id="param-input" rows="5" spellcheck="false" placeholder='{\n  "key": "value"\n}' oninput="updateSelectedParam(this.value)"></textarea>
      </div>

      <div class="panes" id="panes-wrap">
        <div class="pane" id="pane-in">
          <div class="pane-hdr">
            <span>1. INPUT PAYLOAD</span>
            <div style="display:flex; gap:8px; align-items:center;">
              <span id="in-meta">0 bytes</span>
              <button class="btn-ghost btn-sm" onclick="togglePaneMaximize('in')" title="Maximize/Restore Input">⤢</button>
            </div>
          </div>
          <textarea id="input-box" spellcheck="false"></textarea>
        </div>
        <div id="pane-resizer" class="resizer-v" title="Drag to resize Input / Output"></div>
        <div class="pane" id="pane-out">
          <div class="pane-hdr">
            <span>2. FINAL OUTPUT</span>
            <div style="display:flex; gap:8px; align-items:center;">
              <span id="out-meta">0 bytes</span>
              <button class="btn-ghost btn-sm" onclick="copyOutput()">Copy</button>
              <button class="btn-ghost btn-sm" onclick="togglePaneMaximize('out')" title="Maximize/Restore Output">⤢</button>
            </div>
          </div>
          <pre id="output-box" class="code"></pre>
        </div>
      </div>

      <div id="bottom-resizer" class="resizer-h" title="Drag up/down to resize tabs"></div>
      <div id="bottom-panel" class="bottom">
        <div class="tabs">
          <button id="tab-trace" class="tab active" onclick="showTab('trace')">Step-by-Step Changes (<span id="trace-cnt">0</span>)</button>
          <button id="tab-logs" class="tab" onclick="showTab('logs')">Live Mock Server Logs (<span id="log-cnt">0</span>)</button>
          <div style="flex:1;"></div>
          <button id="btn-stack-toggle" class="btn-ghost btn-sm" style="margin-bottom:4px;" onclick="toggleCardLayout()" title="Switch between Row and Full-Width Stacked cards">☰ Row View</button>
          <button id="btn-expand-bottom" class="btn-ghost btn-sm" style="margin-bottom:4px;" onclick="toggleBottomExpand()">⤢ Expand</button>
        </div>
        <div id="body-trace" class="tab-body"><div id="timeline" class="timeline stacked"></div></div>
        <div id="body-logs" class="tab-body hidden"><div id="logs-list" class="timeline stacked"></div></div>
      </div>
    </div>
  </div>

  <div id="domain-modal" class="modal-backdrop hidden">
    <div class="modal">
      <div class="modal-hdr">
        <span>Mock Domain Creator (Custom Columns &amp; Schema)</span>
        <button class="btn-ghost btn-sm" onclick="closeDomainModal()">✕</button>
      </div>
      <div class="modal-body">
        <div class="modal-meta">
          <label>Format:
            <select id="dom-format">
              <option value="JSON">JSON</option>
              <option value="CSV">CSV</option>
              <option value="XML">XML</option>
            </select>
          </label>
          <label>Rows:
            <input id="dom-rows" type="number" min="1" max="100" value="3" style="width:72px;"/>
          </label>
          <button class="btn-accent btn-sm" onclick="addDomainColumn()">+ Add Column</button>
        </div>
        <div class="col-row" style="font-size:11px; color:var(--muted); font-weight:700;">
          <span>COLUMN NAME</span><span>DATA GENERATOR</span><span>LIST / START PARAM (Optional)</span><span></span>
        </div>
        <div id="dom-cols" style="display:flex; flex-direction:column; gap:8px;"></div>
      </div>
      <div class="modal-ftr">
        <span style="font-size:12px; color:var(--muted);">Uses Mock Server /generate on :8843</span>
        <div style="display:flex; gap:8px;">
          <button class="btn-ghost" onclick="closeDomainModal()">Cancel</button>
          <button class="btn-primary" onclick="generateCustomDomain()">⚡ Generate &amp; Load</button>
        </div>
      </div>
    </div>
  </div>

  <div id="ports-modal" class="modal-backdrop hidden">
    <div class="modal" style="width:min(480px, 92vw);">
      <div class="modal-hdr">
        <span>Server &amp; Port Configuration</span>
        <button class="btn-ghost btn-sm" onclick="closePortsModal()">✕</button>
      </div>
      <div class="modal-body">
        <div class="modal-meta" style="flex-direction:column; align-items:stretch; border:none; padding-bottom:0;">
          <label style="display:flex; justify-content:space-between; align-items:center;">
            <span>Bind Host (<code>--host</code>):</span>
            <input id="cfg-host" type="text" value="127.0.0.1" style="width:180px;"/>
          </label>
          <label style="display:flex; justify-content:space-between; align-items:center;">
            <span>Sandbox UI Port (<code>--ui-port</code>):</span>
            <input id="cfg-ui-port" type="number" min="1024" max="65535" value="8850" style="width:180px;"/>
          </label>
          <label style="display:flex; justify-content:space-between; align-items:center;">
            <span>Mock Server Port (<code>--mock-port</code>):</span>
            <input id="cfg-mock-port" type="number" min="1024" max="65535" value="8843" style="width:180px;"/>
          </label>
        </div>
        <div id="ports-status" style="font-size:12px; color:var(--muted);"></div>
      </div>
      <div class="modal-ftr">
        <span style="font-size:11.5px; color:var(--muted);">Restarts listeners live</span>
        <div style="display:flex; gap:8px;">
          <button class="btn-ghost" onclick="closePortsModal()">Cancel</button>
          <button class="btn-primary" onclick="applyPorts()">Apply &amp; Switch</button>
        </div>
      </div>
    </div>
  </div>

  <div id="inspect-modal" class="modal-backdrop hidden">
    <div class="modal" style="width:min(1100px, 95vw); height:88vh;">
      <div class="modal-hdr">
        <span id="inspect-title">Step Inspector</span>
        <button class="btn-ghost btn-sm" onclick="closeInspectModal()">✕</button>
      </div>
      <div class="modal-body" style="flex:1; display:grid; grid-template-columns:1fr 1fr; gap:12px; min-height:0;">
        <div class="pane">
          <div class="pane-hdr"><span>BEFORE / REQUEST</span></div>
          <pre id="inspect-before" class="code"></pre>
        </div>
        <div class="pane">
          <div class="pane-hdr"><span>AFTER / RESPONSE</span></div>
          <pre id="inspect-after" class="code"></pre>
        </div>
      </div>
      <div class="modal-ftr">
        <span id="inspect-meta" style="font-size:12px; color:var(--muted);"></span>
        <button class="btn-primary btn-sm" onclick="closeInspectModal()">Close</button>
      </div>
    </div>
  </div>

<script>
let ops = [];
let steps = [];
let selectedIdx = null;
let presets = [];

const STARTERS = {
  proto_rest_json: {
    input: JSON.stringify([
      {id: "101", firstName: "Aarav", lastName: "Sharma", deptCode: "IT", salary: "85000", email: "aarav@example.com"},
      {id: "102", firstName: "Priya", lastName: "Patel", deptCode: "FIN", salary: "48000", email: "priya@example.com"}
    ], null, 2),
    steps: []
  },
  proto_rest_xml: {
    input: '<?xml version="1.0" encoding="UTF-8"?>\n<Employees>\n  <Employee empId="101">\n    <FirstName>Aarav</FirstName>\n    <LastName>Sharma</LastName>\n    <MiddleName/>\n    <Status>ACTIVE</Status>\n  </Employee>\n</Employees>',
    steps: []
  },
  proto_soap: {
    input: '<?xml version="1.0" encoding="UTF-8"?>\n<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:emp="http://sandbox.local/employee">\n  <soapenv:Header/>\n  <soapenv:Body>\n    <emp:CreateEmployee>\n      <id>101</id>\n      <firstName>Aarav</firstName>\n      <department>IT</department>\n    </emp:CreateEmployee>\n  </soapenv:Body>\n</soapenv:Envelope>',
    steps: []
  },
  proto_odata: {
    input: JSON.stringify({
      "@odata.context": "http://127.0.0.1:8843/odata/v4/$metadata#Employees",
      value: [
        {EmployeeID: "101", FullName: "Aarav Sharma", DepartmentCode: "IT", Salary: 85000},
        {EmployeeID: "102", FullName: "Priya Patel", DepartmentCode: "FIN", Salary: 48000}
      ]
    }, null, 2),
    steps: []
  },
  proto_idoc: {
    input: '<?xml version="1.0" encoding="UTF-8"?>\n<ORDERS05>\n  <IDOC BEGIN="1">\n    <EDI_DC40 SEGMENT="1"><IDOCTYP>ORDERS05</IDOCTYP><MESTYP>ORDERS</MESTYP></EDI_DC40>\n    <E1EDK01 SEGMENT="1"><BELNR>PO4500123</BELNR><DATUM>20261128</DATUM></E1EDK01>\n    <E1EDP01 SEGMENT="1"><POSEX>10</POSEX><MENGE>5</MENGE><MEINS>EA</MEINS><VPREI>199.50</VPREI><E1EDP19 SEGMENT="1"><QUALF>001</QUALF><IDTNR>MAT-9001</IDTNR></E1EDP19></E1EDP01>\n  </IDOC>\n</ORDERS05>',
    steps: []
  },
  proto_edi: {
    input: "BEG*00*NE*PO4500123**20261128~\nPO1*10*5*EA*199.50**VP*MAT-9001~\nPO1*20*2*EA*450.00**VP*MAT-9002~",
    steps: []
  },
  proto_csv: {
    input: "id,firstName,deptCode,salary,email\n101,Aarav,IT,85000,aarav@example.com\n102,Priya,FIN,48000,priya@example.com\n",
    steps: []
  },
  proto_fixed: {
    input: "00101Aarav Sharma   IT  00085000\n00102Priya Patel    FIN 00048000\n",
    steps: []
  },
  csv_soap: {
    input: "id,firstName,deptCode,salary,email\n101,Aarav,IT,85000,aarav@example.com\n102,Priya,FIN,48000,priya@example.com\n",
    steps: [
      {op: "csv_to_json", params: {delimiter: ","}},
      {op: "cpi_enrich_lookup", params: {key: "deptCode"}},
      {op: "rest_to_soap", params: {operation: "SyncEmployees"}}
    ]
  },
  json_xml: {
    input: JSON.stringify([
      {id: "101", firstName: "Aarav", middleName: "R", salary: "85000"},
      {id: "102", firstName: "Priya", middleName: "K", salary: "42000"}
    ], null, 2),
    steps: [
      {op: "json_cast", params: {casts: {salary: "int"}}},
      {op: "json_filter", params: {key: "salary", op: ">", val: 50000}},
      {op: "json_to_xml", params: {root_tag: "Employees"}}
    ]
  }
};

let openCats = new Set(['1. Format-to-Format', '1. Format & Design-Time', '2. iFlow Components']);

function togglePalette() {
  document.getElementById('palette').classList.toggle('collapsed');
}

function renderPalette(filterText) {
  const wrap = document.getElementById('palette-list');
  wrap.innerHTML = '';
  const q = (filterText || '').trim().toLowerCase();
  const grouped = {};
  ops.forEach(o => {
    if (q && !o.label.toLowerCase().includes(q) && !o.cat.toLowerCase().includes(q) && !o.op.toLowerCase().includes(q)) return;
    const cat = o.cat || 'Other';
    (grouped[cat] = grouped[cat] || []).push(o);
  });

  Object.entries(grouped).forEach(([cat, items]) => {
    const grp = document.createElement('div');
    grp.className = 'cat-grp';
    const isOpen = q.length > 0 || openCats.has(cat);
    const btn = document.createElement('button');
    btn.className = 'cat-btn';
    btn.innerHTML = `<span>${cat} (${items.length})</span><span>${isOpen ? '▾' : '▸'}</span>`;
    btn.onclick = () => {
      if (openCats.has(cat)) openCats.delete(cat);
      else openCats.add(cat);
      renderPalette(document.getElementById('pal-search').value);
    };
    const list = document.createElement('div');
    list.className = 'cat-items' + (isOpen ? '' : ' hidden');
    items.forEach(o => {
      const item = document.createElement('button');
      item.className = 'pal-item';
      item.innerHTML = `<span>${o.label}</span><span class="pal-plus">+</span>`;
      item.onclick = () => addStepByOp(o.op);
      list.appendChild(item);
    });
    grp.appendChild(btn);
    grp.appendChild(list);
    wrap.appendChild(grp);
  });
}

function populateOps(filterText) {
  renderPalette(filterText);
}

async function init() {
  const [opRes, cfgRes] = await Promise.all([fetch('/api/pipeline/ops'), fetch('/api/config')]);
  ops = await opRes.json();
  const cfg = await cfgRes.json();
  if (cfg.mock_port) {
    document.getElementById('mock-port-badge').textContent = `UI :${cfg.ui_port} | Mock :${cfg.mock_port}`;
    document.getElementById('cfg-host').value = cfg.host || '127.0.0.1';
    document.getElementById('cfg-ui-port').value = cfg.ui_port;
    document.getElementById('cfg-mock-port').value = cfg.mock_port;
  }

  populateOps('');
  loadStarter('proto_rest_json');
}

function loadStarter(key) {
  const st = STARTERS[key];
  document.getElementById('input-box').value = st.input;
  steps = st.steps.map(s => ({op: s.op, params: JSON.parse(JSON.stringify(s.params))}));
  selectedIdx = null;
  document.getElementById('param-bar').classList.add('hidden');
  renderChips();
  runPipeline();
}

function renderChips() {
  const wrap = document.getElementById('chips');
  wrap.innerHTML = '';
  if (!steps.length) {
    wrap.innerHTML = '<span style="color:var(--muted); font-size:12.5px;">No steps yet — click any component in the left Component Palette</span>';
    return;
  }
  steps.forEach((st, i) => {
    if (i > 0) {
      const arr = document.createElement('span');
      arr.className = 'arrow';
      arr.textContent = '→';
      wrap.appendChild(arr);
    }
    const meta = ops.find(o => o.op === st.op);
    const chip = document.createElement('div');
    chip.className = 'chip' + (selectedIdx === i ? ' active' : '');
    chip.innerHTML = `<span>${i+1}. ${meta ? meta.label : st.op}</span>`
      + (i > 0 ? `<span class="rm mv-left" title="Move left">◀</span>` : '')
      + (i < steps.length - 1 ? `<span class="rm mv-right" title="Move right">▶</span>` : '')
      + `<span class="rm del" title="Remove">✕</span>`;
    chip.onclick = (e) => {
      if (e.target.classList.contains('del')) {
        steps.splice(i, 1);
        if (selectedIdx === i) closeParamBar();
        renderChips();
      } else if (e.target.classList.contains('mv-left')) {
        [steps[i-1], steps[i]] = [steps[i], steps[i-1]];
        selectedIdx = i - 1;
        renderChips();
      } else if (e.target.classList.contains('mv-right')) {
        [steps[i+1], steps[i]] = [steps[i], steps[i+1]];
        selectedIdx = i + 1;
        renderChips();
      } else {
        selectChip(i);
      }
    };
    wrap.appendChild(chip);
  });
}

function selectChip(i) {
  selectedIdx = i;
  renderChips();
  const meta = ops.find(o => o.op === steps[i].op);
  document.getElementById('param-label').textContent = `Step ${i+1} Options (${meta ? meta.label : steps[i].op}):`;
  document.getElementById('param-input').value = JSON.stringify(steps[i].params, null, 2);
  document.getElementById('param-valid').textContent = 'Valid JSON';
  document.getElementById('param-valid').style.color = 'var(--green)';
  document.getElementById('param-bar').classList.remove('hidden');
}

function updateSelectedParam(val) {
  if (selectedIdx === null) return;
  const badge = document.getElementById('param-valid');
  try {
    steps[selectedIdx].params = JSON.parse(val);
    badge.textContent = 'Valid JSON';
    badge.style.color = 'var(--green)';
  } catch(e) {
    badge.textContent = 'Invalid JSON';
    badge.style.color = 'var(--red)';
  }
}

function formatParamJson() {
  if (selectedIdx === null) return;
  const ta = document.getElementById('param-input');
  try {
    const obj = JSON.parse(ta.value);
    steps[selectedIdx].params = obj;
    ta.value = JSON.stringify(obj, null, 2);
    document.getElementById('param-valid').textContent = 'Valid JSON';
    document.getElementById('param-valid').style.color = 'var(--green)';
  } catch(e) {}
}

function closeParamBar() {
  selectedIdx = null;
  document.getElementById('param-bar').classList.add('hidden');
  renderChips();
}

function addStepByOp(op) {
  const meta = ops.find(o => o.op === op);
  steps.push({op, params: JSON.parse(JSON.stringify(meta ? meta.default_params : {}))});
  renderChips();
  selectChip(steps.length - 1);
}

function addStep() {
  const sel = document.getElementById('add-op-select');
  if (sel) addStepByOp(sel.value);
}

function clearPipeline() {
  steps = [];
  closeParamBar();
  renderChips();
  document.getElementById('timeline').innerHTML = '';
  document.getElementById('trace-cnt').textContent = '0';
}

async function runPipeline() {
  const payload = document.getElementById('input-box').value;
  if (!steps.length) {
    document.getElementById('in-meta').textContent = new Blob([payload]).size + ' bytes';
    document.getElementById('out-meta').textContent = '0 steps';
    document.getElementById('output-box').textContent = '(No transformation steps added yet)\n\n1. Pick a transformation in the dropdown above.\n2. Click "+ Add Step".\n3. Click "▶ Run Transformation".';
    document.getElementById('timeline').innerHTML = '';
    document.getElementById('trace-cnt').textContent = '0';
    return;
  }
  const res = await fetch('/api/pipeline/run', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({payload, steps})
  });
  const data = await res.json();
  if (data.error) {
    document.getElementById('output-box').textContent = 'Error: ' + data.error;
    return;
  }
  document.getElementById('in-meta').textContent = data.input_bytes + ' bytes';
  document.getElementById('out-meta').textContent = data.output_bytes + ' bytes';
  document.getElementById('output-box').textContent = data.output;
  document.getElementById('trace-cnt').textContent = data.trace.length;

  const tl = document.getElementById('timeline');
  tl.innerHTML = '';
  data.trace.forEach(t => {
    const sign = t.delta_bytes >= 0 ? '+' : '';
    const card = document.createElement('div');
    card.className = 'step-card';
    card.innerHTML = `<div class="step-card-hdr"><span>Step ${t.step_num}: ${t.op}</span><div style="display:flex;gap:6px;align-items:center;"><span>${t.before_bytes}B → ${t.after_bytes}B (${sign}${t.delta_bytes}B)</span><button class="btn-ghost btn-sm">⤢ Focus</button></div></div>`
      + `<div class="step-card-sub">${t.summary} | Headers: ${JSON.stringify(t.headers)} | Props: ${JSON.stringify(t.properties)}</div><pre></pre>`;
    card.querySelector('pre').textContent = t.after;
    card.querySelector('button').onclick = () => openInspectModal(`Step ${t.step_num}: ${t.op}`, t.before, t.after, `${t.summary} (${t.before_bytes}B → ${t.after_bytes}B)`);
    tl.appendChild(card);
  });
  refreshLogs();
}

async function runPreset(p) {
  document.getElementById('input-box').value = p.default_input;
  const res = await fetch('/api/run', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({id: p.id, payload: p.default_input})
  });
  const data = await res.json();
  document.getElementById('in-meta').textContent = data.input_bytes + ' bytes';
  document.getElementById('out-meta').textContent = data.output_bytes + ' bytes';
  document.getElementById('output-box').textContent = data.output;
  document.getElementById('trace-cnt').textContent = data.steps.length;
  const tl = document.getElementById('timeline');
  tl.innerHTML = '';
  data.steps.forEach((s, i) => {
    const card = document.createElement('div');
    card.className = 'step-card';
    card.innerHTML = `<div class="step-card-hdr"><span>${i+1}. ${s.component}</span><span>${s.bytes}B</span></div>`
      + `<div class="step-card-sub">${s.detail}</div><pre></pre>`;
    card.querySelector('pre').textContent = s.preview;
    tl.appendChild(card);
  });
  showTab('trace');
  refreshLogs();
}

const MOCK_ACTIONS = [
  "SEQUENTIAL_NUMBER", "RANDOM_PERSON_FIRST_NAME", "RANDOM_PERSON_LAST_NAME",
  "RANDOM_PERSON_FULL_NAME", "RANDOM_PERSON_EMAIL_FROM_NAME", "RANDOM_PHONE_NUMBER",
  "RANDOM_NUMBER", "RANDOM_DECIMAL_NUMBER", "RANDOM_DATE", "RANDOM_DATE_TIME",
  "RANDOM_UNIX_TIMESTAMP", "RANDOM_BOOLEAN", "RANDOM_Y_N", "RANDOM_CURRENCY_CODE",
  "RANDOM_IBAN", "RANDOM_UUID", "RANDOM_WORD", "RANDOM_STRING", "RANDOM_CUSTOM_LIST_ITEM"
];

let customDomain = {
  format: "JSON",
  rows: 3,
  columns: [
    {name: "id", action: "SEQUENTIAL_NUMBER", param: "101"},
    {name: "firstName", action: "RANDOM_PERSON_FIRST_NAME", param: ""},
    {name: "lastName", action: "RANDOM_PERSON_LAST_NAME", param: ""},
    {name: "deptCode", action: "RANDOM_CUSTOM_LIST_ITEM", param: "IT,FIN,HR"},
    {name: "salary", action: "RANDOM_NUMBER", param: ""},
    {name: "email", action: "RANDOM_PERSON_EMAIL_FROM_NAME", param: ""}
  ]
};

function openPortsModal() {
  document.getElementById('ports-status').textContent = '';
  document.getElementById('ports-modal').classList.remove('hidden');
}

function closePortsModal() {
  document.getElementById('ports-modal').classList.add('hidden');
}

async function applyPorts() {
  const host = document.getElementById('cfg-host').value.trim() || '127.0.0.1';
  const ui_port = parseInt(document.getElementById('cfg-ui-port').value, 10);
  const mock_port = parseInt(document.getElementById('cfg-mock-port').value, 10);
  document.getElementById('ports-status').textContent = 'Switching ports...';
  const res = await fetch('/api/config/ports', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({host, ui_port, mock_port})
  });
  const data = await res.json();
  if (data.error) {
    document.getElementById('ports-status').textContent = 'Error: ' + data.error;
    return;
  }
  document.getElementById('mock-port-badge').textContent = `UI :${data.ui_port} | Mock :${data.mock_port}`;
  closePortsModal();
  if (data.ui_redirect) {
    window.location.href = data.ui_url;
  }
}

function openDomainModal() {
  document.getElementById('dom-format').value = customDomain.format;
  document.getElementById('dom-rows').value = customDomain.rows;
  renderDomainColumns();
  document.getElementById('domain-modal').classList.remove('hidden');
}

function closeDomainModal() {
  document.getElementById('domain-modal').classList.add('hidden');
}

function addDomainColumn() {
  customDomain.columns.push({name: "newField" + (customDomain.columns.length + 1), action: "RANDOM_WORD", param: ""});
  renderDomainColumns();
}

function renderDomainColumns() {
  const wrap = document.getElementById('dom-cols');
  wrap.innerHTML = '';
  customDomain.columns.forEach((col, i) => {
    const row = document.createElement('div');
    row.className = 'col-row';
    const optsHtml = MOCK_ACTIONS.map(a => `<option value="${a}" ${a === col.action ? 'selected' : ''}>${a}</option>`).join('');
    row.innerHTML = `<input type="text" value="${col.name}" placeholder="columnName"/>`
      + `<select>${optsHtml}</select>`
      + `<input type="text" value="${col.param || ''}" placeholder="e.g. IT,FIN or 1001"/>`
      + `<button class="btn-ghost btn-sm" title="Remove">✕</button>`;
    const inputs = row.querySelectorAll('input');
    const sel = row.querySelector('select');
    const btn = row.querySelector('button');
    inputs[0].oninput = (e) => { customDomain.columns[i].name = e.target.value; };
    sel.onchange = (e) => { customDomain.columns[i].action = e.target.value; };
    inputs[1].oninput = (e) => { customDomain.columns[i].param = e.target.value; };
    btn.onclick = () => { customDomain.columns.splice(i, 1); renderDomainColumns(); };
    wrap.appendChild(row);
  });
}

async function generateCustomDomain() {
  customDomain.format = document.getElementById('dom-format').value;
  customDomain.rows = parseInt(document.getElementById('dom-rows').value || '3', 10);
  closeDomainModal();
  await fetchMockData();
}

async function fetchMockData() {
  const fields = customDomain.columns.filter(c => c.name.trim()).map(c => {
    const params = {};
    if (c.action === 'RANDOM_CUSTOM_LIST_ITEM' && c.param) params.CUSTOM_LIST = c.param;
    if (c.action === 'SEQUENTIAL_NUMBER' && c.param) params.START_SEQUENCE = parseInt(c.param, 10) || 101;
    return {name: c.name.trim(), action: c.action, parameters: params};
  });
  const res = await fetch('/api/mock/custom', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({format: customDomain.format, rows: customDomain.rows, fields})
  });
  const data = await res.json();
  document.getElementById('input-box').value = data.formatted || JSON.stringify(data.data, null, 2);
  refreshLogs();
}

async function refreshLogs() {
  try {
    const res = await fetch('/api/mock/logs');
    const data = await res.json();
    document.getElementById('log-cnt').textContent = data.count || 0;

    const list = document.getElementById('logs-list');
    list.innerHTML = '';
    const logs = data.logs || [];
    if (!logs.length) {
      list.innerHTML = '<span style="color:var(--muted); font-size:12.5px;">No Mock Server calls recorded yet. Run a step that calls :8843 (e.g., POST → Mock Server REST/SOAP/IDoc, Enricher, OAuth2).</span>';
      return;
    }
    logs.slice(0, 20).forEach(l => {
      const card = document.createElement('div');
      card.className = 'step-card';
      card.innerHTML = `<div class="step-card-hdr"><span>${l.method} ${l.path}</span><div style="display:flex;gap:6px;align-items:center;"><span>HTTP ${l.status}</span><button class="btn-ghost btn-sm">⤢ Focus</button></div></div>`
        + `<div class="step-card-sub">${l.request_bytes}B → ${l.response_bytes}B | ${l.timestamp}</div><pre></pre>`;
      const reqInfo = JSON.stringify({headers: l.request_headers || {}, body: l.request_preview || ''}, null, 2);
      const respInfo = l.response_preview || '';
      card.querySelector('pre').textContent = JSON.stringify({request_headers: l.request_headers || {}, request_preview: l.request_preview || '', response_preview: respInfo}, null, 2);
      card.querySelector('button').onclick = () => openInspectModal(`${l.method} ${l.path} (HTTP ${l.status})`, reqInfo, respInfo, l.timestamp);
      list.appendChild(card);
    });
  } catch (e) {
    document.getElementById('logs-list').textContent = 'Error loading logs: ' + e;
  }
}

function showTab(name) {
  ['trace', 'logs'].forEach(t => {
    document.getElementById('tab-' + t).classList.toggle('active', t === name);
    document.getElementById('body-' + t).classList.toggle('hidden', t !== name);
  });
  if (name === 'logs') refreshLogs();
}

function copyOutput() {
  navigator.clipboard.writeText(document.getElementById('output-box').textContent);
}

let codeFontSize = 13;
function adjustFont(delta) {
  codeFontSize = Math.max(10, Math.min(20, codeFontSize + delta));
  document.documentElement.style.setProperty('--code-size', codeFontSize + 'px');
}

let maxPane = null;
function togglePaneMaximize(which) {
  const pIn = document.getElementById('pane-in');
  const pOut = document.getElementById('pane-out');
  const res = document.getElementById('pane-resizer');
  if (maxPane === which) {
    maxPane = null;
    pIn.classList.remove('hidden');
    pOut.classList.remove('hidden');
    res.classList.remove('hidden');
    pIn.style.flex = '1'; pIn.style.width = '';
    pOut.style.flex = '1';
  } else {
    maxPane = which;
    pIn.classList.toggle('hidden', which !== 'in');
    pOut.classList.toggle('hidden', which !== 'out');
    res.classList.add('hidden');
  }
}

let isStacked = true;
function toggleCardLayout() {
  isStacked = !isStacked;
  document.getElementById('timeline').classList.toggle('stacked', isStacked);
  document.getElementById('logs-list').classList.toggle('stacked', isStacked);
  document.getElementById('btn-stack-toggle').textContent = isStacked ? '☰ Row View' : '☰ Stack View';
}

function openInspectModal(title, beforeTxt, afterTxt, metaTxt) {
  document.getElementById('inspect-title').textContent = title;
  document.getElementById('inspect-before').textContent = beforeTxt;
  document.getElementById('inspect-after').textContent = afterTxt;
  document.getElementById('inspect-meta').textContent = metaTxt || '';
  document.getElementById('inspect-modal').classList.remove('hidden');
}

function closeInspectModal() {
  document.getElementById('inspect-modal').classList.add('hidden');
}

let bottomExpanded = false;
function toggleBottomExpand() {
  const bp = document.getElementById('bottom-panel');
  const btn = document.getElementById('btn-expand-bottom');
  bottomExpanded = !bottomExpanded;
  if (bottomExpanded) {
    bp.style.height = Math.max(420, Math.floor(window.innerHeight * 0.68)) + 'px';
    btn.textContent = '⤡ Restore';
  } else {
    bp.style.height = '260px';
    btn.textContent = '⤢ Expand';
  }
}

function initResizers() {
  const pal = document.getElementById('palette');
  const palRes = document.getElementById('pal-resizer');
  const paneIn = document.getElementById('pane-in');
  const paneOut = document.getElementById('pane-out');
  const paneRes = document.getElementById('pane-resizer');
  const panesWrap = document.getElementById('panes-wrap');
  const bot = document.getElementById('bottom-panel');
  const botRes = document.getElementById('bottom-resizer');

  function drag(handle, onMove) {
    handle.addEventListener('mousedown', (e) => {
      e.preventDefault();
      document.body.style.userSelect = 'none';
      const move = (ev) => onMove(ev);
      const up = () => {
        document.body.style.userSelect = '';
        window.removeEventListener('mousemove', move);
        window.removeEventListener('mouseup', up);
      };
      window.addEventListener('mousemove', move);
      window.addEventListener('mouseup', up);
    });
  }

  drag(palRes, (e) => {
    const w = Math.max(180, Math.min(520, e.clientX));
    pal.style.width = w + 'px';
  });

  drag(paneRes, (e) => {
    const rect = panesWrap.getBoundingClientRect();
    const leftW = Math.max(180, Math.min(rect.width - 200, e.clientX - rect.left - 16));
    paneIn.style.flex = 'none';
    paneIn.style.width = leftW + 'px';
    paneOut.style.flex = '1';
  });

  drag(botRes, (e) => {
    const h = Math.max(120, Math.min(window.innerHeight - 180, window.innerHeight - e.clientY));
    bot.style.height = h + 'px';
    bottomExpanded = false;
    document.getElementById('btn-expand-bottom').textContent = '⤢ Expand';
  });
}

initResizers();
init();
</script>
</body>
</html>
"""


class SandboxHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def handle(self):
        try:
            super().handle()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            pass

    def log_message(self, format, *args):
        return

    def _send(self, status: int, body: str, ctype: str = "application/json; charset=utf-8"):
        raw = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        p = urlparse(self.path).path
        if p == "/":
            self._send(200, HTML_UI, "text/html; charset=utf-8")
            return
        if p == "/api/scenarios":
            self._send(200, json.dumps(list_scenarios()))
            return
        if p == "/api/pipeline/ops":
            self._send(200, json.dumps(AVAILABLE_STEPS))
            return
        if p == "/api/config":
            self._send(200, json.dumps({"host": BIND_HOST, "ui_port": UI_PORT, "mock_port": MOCK_PORT, "mock_base": MOCK_SERVER_BASE}))
            return
        if p == "/api/ops/mpl":
            self._send(200, json.dumps({"mpl": cpi_persistence.list_mpl(15), "queues": cpi_persistence.queue_snapshot()}))
            return
        if p == "/api/mock/logs":
            try:
                r = requests.get(f"{MOCK_SERVER_BASE}/api/inspector/logs", timeout=2)
                self._send(200, r.text)
            except Exception as exc:
                self._send(200, json.dumps({"count": 0, "logs": [], "error": str(exc)}))
            return
        self._send(404, json.dumps({"error": "Not found"}))

    def do_POST(self):
        p = urlparse(self.path).path
        length = int(self.headers.get("Content-Length", "0") or "0")
        body = self.rfile.read(length).decode("utf-8", errors="replace") if length > 0 else "{}"
        if p == "/api/config/ports":
            try:
                req = json.loads(body)
                new_host = str(req.get("host", BIND_HOST)).strip() or "127.0.0.1"
                new_ui = int(req.get("ui_port", UI_PORT))
                new_mock = int(req.get("mock_port", MOCK_PORT))
                if not (1024 <= new_ui <= 65535 and 1024 <= new_mock <= 65535) or new_ui == new_mock:
                    raise ValueError("Ports must be between 1024 and 65535 and must not be equal.")
                ui_changed = (new_ui != UI_PORT or new_host != BIND_HOST)
                mock_changed = (new_mock != MOCK_PORT or new_host != BIND_HOST)

                # Pre-bind new listeners before tearing down old ones so port errors fail cleanly
                new_mock_srv = None
                new_ui_srv = None
                if mock_changed:
                    new_mock_srv, _ = start_mock_server(new_host, new_mock)
                if ui_changed:
                    new_ui_srv = ThreadingHTTPServer((new_host, new_ui), SandboxHandler)

                configure_ports(new_host, new_ui, new_mock)
                self._send(200, json.dumps({
                    "host": new_host, "ui_port": new_ui, "mock_port": new_mock,
                    "ui_redirect": ui_changed, "ui_url": f"http://{new_host}:{new_ui}",
                }))

                def _swap():
                    with _port_lock:
                        global _mock_srv, _ui_srv, _mock_thread, _ui_thread
                        if new_mock_srv is not None:
                            old_m, old_mt = _mock_srv, _mock_thread
                            _mock_srv = new_mock_srv
                            _mock_thread = threading.Thread(target=_mock_srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
                            _mock_thread.start()
                            if old_m is not None:
                                old_m.shutdown()
                                if old_mt is not None and old_mt.is_alive():
                                    old_mt.join(timeout=2.0)
                                old_m.server_close()
                        if new_ui_srv is not None:
                            old_u, old_ut = _ui_srv, _ui_thread
                            _ui_srv = new_ui_srv
                            _ui_thread = threading.Thread(target=_ui_srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
                            _ui_thread.start()
                            if old_u is not None:
                                old_u.shutdown()
                                if old_ut is not None and old_ut.is_alive():
                                    old_ut.join(timeout=2.0)
                                old_u.server_close()

                if new_mock_srv is not None or new_ui_srv is not None:
                    threading.Thread(target=_swap, daemon=True).start()
            except Exception as exc:
                self._send(400, json.dumps({"error": str(exc)}))
            return
        if p == "/api/run":
            try:
                req = json.loads(body)
                res = run_scenario(req["id"], req.get("payload"))
                self._send(200, json.dumps(res))
            except Exception as exc:
                self._send(400, json.dumps({"error": str(exc)}))
            return
        if p == "/api/pipeline/run":
            try:
                req = json.loads(body)
                res = run_custom_pipeline(req.get("payload", ""), req.get("steps", []))
                self._send(200, json.dumps(res))
            except Exception as exc:
                self._send(400, json.dumps({"error": str(exc)}))
            return
        if p == "/api/mock/custom":
            try:
                r = requests.post(f"{MOCK_SERVER_BASE}/generate", data=body.encode("utf-8"), headers={"Content-Type": "application/json"}, timeout=3)
                self._send(r.status_code, r.text)
            except Exception as exc:
                self._send(400, json.dumps({"error": str(exc)}))
            return
        if p == "/api/mock/sample":
            r = requests.post(f"{MOCK_SERVER_BASE}/generate", json={
                "format": "JSON",
                "rows": 3,
                "fields": [
                    {"name": "id", "action": "SEQUENTIAL_NUMBER", "parameters": {"START_SEQUENCE": 101}},
                    {"name": "firstName", "action": "RANDOM_PERSON_FIRST_NAME"},
                    {"name": "lastName", "action": "RANDOM_PERSON_LAST_NAME"},
                    {"name": "deptCode", "action": "RANDOM_CUSTOM_LIST_ITEM", "parameters": {"CUSTOM_LIST": "IT,FIN,HR"}},
                    {"name": "salary", "action": "RANDOM_NUMBER", "parameters": {"START_RANGE": 35000, "END_RANGE": 120000}},
                    {"name": "email", "action": "RANDOM_PERSON_EMAIL_FROM_NAME"},
                ],
            }, timeout=3)
            self._send(200, r.text)
            return
        self._send(404, json.dumps({"error": "Not found"}))


def configure_ports(host: str = "127.0.0.1", ui_port: int = 8850, mock_port: int = 8843) -> None:
    global MOCK_SERVER_BASE, BIND_HOST, UI_PORT, MOCK_PORT
    BIND_HOST = host
    UI_PORT = ui_port
    MOCK_PORT = mock_port
    MOCK_SERVER_BASE = f"http://{host}:{mock_port}"
    pipeline.MOCK_SERVER_URL = MOCK_SERVER_BASE
    scenarios.MOCK_SERVER_URL = MOCK_SERVER_BASE
    cpi_security.MOCK_SERVER_URL = MOCK_SERVER_BASE


def main():
    global _mock_srv, _ui_srv, _mock_thread, _ui_thread
    parser = argparse.ArgumentParser(description="SAP CPI Transformation Sandbox & Mock Server")
    parser.add_argument("--host", default=BIND_HOST, help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--ui-port", type=int, default=UI_PORT, help="Sandbox Web UI port (default: 8850)")
    parser.add_argument("--mock-port", type=int, default=MOCK_PORT, help="Mock Server port (default: 8843)")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open the browser on startup")
    args = parser.parse_args()

    configure_ports(args.host, args.ui_port, args.mock_port)
    _mock_srv, _ = start_mock_server(args.host, args.mock_port)
    _mock_thread = threading.Thread(target=_mock_srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
    _mock_thread.start()

    _ui_srv = ThreadingHTTPServer((args.host, args.ui_port), SandboxHandler)
    _ui_thread = threading.Thread(target=_ui_srv.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
    _ui_thread.start()

    ui_url = f"http://{args.host}:{args.ui_port}"
    print(f"Mock Server Simulator running at {MOCK_SERVER_BASE}")
    print(f"CPI Sandbox Web UI running at {ui_url}")
    if not args.no_browser and not os.environ.get("CPI_SANDBOX_NO_BROWSER"):
        threading.Timer(1.0, lambda: webbrowser.open(ui_url)).start()
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        if _ui_srv is not None:
            _ui_srv.shutdown()
            _ui_srv.server_close()
        if _mock_srv is not None:
            _mock_srv.shutdown()
            _mock_srv.server_close()


if __name__ == "__main__":
    main()
