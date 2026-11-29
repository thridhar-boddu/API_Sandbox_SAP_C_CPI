import json
import sys
import threading
import unittest
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine import advanced, formats, scenarios, structural, values
from mock_server.server import start_mock_server
from sandbox_app import SandboxHandler
from http.server import ThreadingHTTPServer


class TestAllTransformationsAndServers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mock_srv, _ = start_mock_server("127.0.0.1", 8843)
        cls.mock_thread = threading.Thread(target=cls.mock_srv.serve_forever, daemon=True)
        cls.mock_thread.start()

        cls.ui_srv = ThreadingHTTPServer(("127.0.0.1", 8850), SandboxHandler)
        cls.ui_thread = threading.Thread(target=cls.ui_srv.serve_forever, daemon=True)
        cls.ui_thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.ui_srv.shutdown()
        cls.ui_srv.server_close()
        cls.mock_srv.shutdown()
        cls.mock_srv.server_close()

    def test_all_17_scenarios_run_cleanly(self):
        all_sc = scenarios.list_scenarios()
        self.assertGreaterEqual(len(all_sc), 17)
        for sc in all_sc:
            res = scenarios.run_scenario(sc["id"])
            self.assertGreater(res["output_bytes"], 0, f"Empty output for {sc['id']}")
            self.assertGreaterEqual(len(res["steps"]), 2, f"Missing steps for {sc['id']}")

    def test_cpi_splitters_gather_and_cardinality(self):
        xml = "<Employees><Employee><Id>1</Id></Employee><Employee><Id>2</Id></Employee></Employees>"
        gen_chunks = advanced.general_splitter(xml, ".//Employee")
        self.assertEqual(len(gen_chunks), 2)
        self.assertIn("<Employees>", gen_chunks[0])

        iter_chunks = advanced.iterating_splitter(xml, ".//Employee")
        self.assertEqual(len(iter_chunks), 2)
        self.assertNotIn("<Employees>", iter_chunks[0])

        gathered = advanced.gather_xml(iter_chunks, "Employees")
        self.assertIn("<Id>1</Id>", gathered)
        self.assertIn("<Id>2</Id>", gathered)

        lines = advanced.one_to_many({"orderId": "O1", "customer": "C1", "items": [{"sku": "A"}, {"sku": "B"}]})
        self.assertEqual(len(lines), 2)
        merged = advanced.many_to_one(lines)
        self.assertEqual(len(merged["items"]), 2)

    def test_xsd_validation_catches_invalid_xml(self):
        xsd = """<?xml version="1.0" encoding="UTF-8"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:element name="Employee">
    <xs:complexType><xs:sequence>
      <xs:element name="Id" type="xs:integer"/>
    </xs:sequence></xs:complexType>
  </xs:element>
</xs:schema>"""
        ok, errs = advanced.validate_xml_xsd("<Employee><Id>NOT_AN_INT</Id></Employee>", xsd)
        self.assertFalse(ok)
        self.assertTrue(len(errs) > 0)

    def test_live_mock_server_and_sandbox_endpoints(self):
        # 1. Mock Server /generate
        r = requests.post("http://127.0.0.1:8843/generate", json={
            "format": "JSON", "rows": 2,
            "fields": [{"name": "id", "action": "SEQUENTIAL_NUMBER"}, {"name": "first", "action": "RANDOM_PERSON_FIRST_NAME"}]
        }, timeout=3)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()["data"]), 2)

        # 2. SAP IDoc receiver
        idoc_xml = formats.edi_to_idoc_xml("BEG*00*NE*PO123**20261128~PO1*10*3*EA*50.00**VP*SKU1~")
        r_idoc = requests.post("http://127.0.0.1:8843/sap/idoc/ORDERS05", data=idoc_xml.encode("utf-8"), timeout=3)
        self.assertEqual(r_idoc.status_code, 200)
        self.assertEqual(r_idoc.json()["status"], "53_APPLICATION_DOCUMENT_POSTED")

        # 3. Sandbox Web UI + API
        r_ui = requests.get("http://127.0.0.1:8850/", timeout=3)
        self.assertEqual(r_ui.status_code, 200)
        self.assertIn("API Transformation Sandbox", r_ui.text)

        r_run = requests.post("http://127.0.0.1:8850/api/run", json={"id": "5_rest_soap_live"}, timeout=3)
        self.assertEqual(r_run.status_code, 200)
        self.assertIn("CreateEmployeeResponse", r_run.json()["output"])

        # 4. Custom Composable Pipeline (/api/pipeline/run)
        r_pipe = requests.post("http://127.0.0.1:8850/api/pipeline/run", json={
            "payload": "id,firstName,deptCode,salary,email\n101,Aarav,IT,85000,aarav@example.com\n101,Aarav,IT,85000,aarav@example.com\n",
            "steps": [
                {"op": "csv_to_json", "params": {"delimiter": ","}},
                {"op": "json_dedup", "params": {"key": "id"}},
                {"op": "cpi_enrich_lookup", "params": {"key": "deptCode"}},
                {"op": "cpi_mask", "params": {}},
                {"op": "json_to_xml", "params": {"root_tag": "Employees"}},
            ],
        }, timeout=3)
        self.assertEqual(r_pipe.status_code, 200)
        pdata = r_pipe.json()
        self.assertEqual(len(pdata["trace"]), 5)
        self.assertIn("Information Technology", pdata["output"])
        self.assertIn("***REDACTED***", pdata["output"])

    def test_new_sap_cpi_components_end_to_end(self):
        # Test Base64, GZIP, MIME, Digest, XML Sign, XPath Filter, Script, Variables, Idempotent, JSON Schema
        from engine.pipeline import run_custom_pipeline

        res = run_custom_pipeline('[{"id":"101","deptCode":"IT"}]', [
            {"op": "cpi_validate_json_schema", "params": {"schema": {"type": "array", "items": {"type": "object", "required": ["id"]}}}},
        ])
        self.assertTrue(json.loads(res["output"])["valid"])

        res_enc = run_custom_pipeline("hello cpi", [
            {"op": "cpi_content_modifier", "params": {"headers": {"X-Test": "1"}, "body_template": "HDR=${header.X-Test}|${in.body}"}},
            {"op": "cpi_gzip_compress", "params": {}},
            {"op": "cpi_gzip_decompress", "params": {}},
            {"op": "cpi_base64_encode", "params": {}},
            {"op": "cpi_base64_decode", "params": {}},
            {"op": "cpi_mime_encode", "params": {"filename": "msg.txt"}},
            {"op": "cpi_mime_decode", "params": {}},
        ])
        self.assertIn("HDR=1|hello cpi", res_enc["output"])

        res_xml = run_custom_pipeline("<Employees><Employee><Status>ACTIVE</Status><Id>1</Id></Employee><Employee><Status>INACTIVE</Status><Id>2</Id></Employee></Employees>", [
            {"op": "cpi_xml_filter", "params": {"xpath": "//Employee[Status='ACTIVE']"}},
            {"op": "cpi_xml_sign", "params": {"key_id": "TEST-KEY"}},
        ])
        self.assertIn("<Id>1</Id>", res_xml["output"])
        self.assertNotIn("<Id>2</Id>", res_xml["output"])
        self.assertIn("DigestValue", res_xml["output"])

        res_state = run_custom_pipeline('{"a": 1}', [
            {"op": "cpi_script", "params": {"code": "d = json.loads(body); d['scripted'] = True; body = d"}},
            {"op": "cpi_write_var", "params": {"name": "testVar", "value": "ok"}},
            {"op": "cpi_get_vars", "params": {}},
        ])
        self.assertIn('"testVar": "ok"', res_state["output"])

    def test_comprehensive_suite_persistence_security_adapters(self):
        from engine.pipeline import run_custom_pipeline

        # 1. Groovy-style Script + Externalized Params + Parallel Multicast
        groovy_code = """
def data = new JsonSlurper().parseText(message.getBody())
data['env'] = '{{TARGET_ENV}}'
def log = messageLogFactory.getMessageLog(message)
log.addAttachmentAsString('DebugPayload', JsonOutput.toJson(data), 'application/json')
message.setBody(JsonOutput.toJson(data))
"""
        r1 = run_custom_pipeline('{"id": "101"}', [
            {"op": "cpi_script", "params": {"code": groovy_code}},
            {"op": "design_ext_params", "params": {"params": {"TARGET_ENV": "PROD_SIM"}}},
            {"op": "cpi_par_multicast", "params": {"branch1_op": "json_add", "branch2_op": "cpi_digest"}},
        ])
        self.assertIn("PROD_SIM", r1["output"])
        self.assertIn("PARALLEL", r1["output"])

        # 2. Real SQLite Data Store + JDBC + JMS/DLQ
        r_ds = run_custom_pipeline('{"order": "O-500"}', [
            {"op": "ds_write", "params": {"store": "test_ds", "entry_id": "E1"}},
            {"op": "ds_get", "params": {"store": "test_ds", "entry_id": "E1"}},
        ])
        self.assertIn("O-500", r_ds["output"])
        r_jdbc = run_custom_pipeline("", [{"op": "adapter_jdbc", "params": {"sql": "SELECT id, dept_code FROM employees_jdbc ORDER BY id"}}])
        self.assertIn("101", r_jdbc["output"])
        r_jms = run_custom_pipeline("failed-msg", [
            {"op": "jms_dlq_move", "params": {"queue": "TEST.Q", "reason": "bad"}},
            {"op": "jms_dlq_reprocess", "params": {"queue": "TEST.Q"}},
            {"op": "jms_dequeue", "params": {"queue": "TEST.Q"}},
        ])
        self.assertIn("failed-msg", r_jms["output"])

        # 3. OAuth2 -> Protected API, API Mgmt, Event Mesh, AS2 MDN, MPL
        r_sec = run_custom_pipeline("", [
            {"op": "sec_oauth2_fetch", "params": {"client_id": "cpi-client", "client_secret": "cpi-secret"}},
            {"op": "sec_secure_http_call", "params": {}},
        ])
        self.assertIn('"authenticated": true', r_sec["output"])

        r_ext = run_custom_pipeline('{"id": "101"}', [
            {"op": "ext_apimgmt_call", "params": {"api_key": "cpi-sandbox-key"}},
        ])
        self.assertIn("Employees-v1", r_ext["output"])

        r_as2 = run_custom_pipeline("EDI*DATA~", [{"op": "adapter_as2", "params": {}}])
        self.assertIn("AS2-MDN", r_as2["output"])

        r_mpl = requests.get("http://127.0.0.1:8850/api/ops/mpl", timeout=3)
        self.assertEqual(r_mpl.status_code, 200)
        self.assertGreater(len(r_mpl.json()["mpl"]), 0)

        r_cfg = requests.get("http://127.0.0.1:8850/api/config", timeout=3)
        self.assertEqual(r_cfg.status_code, 200)
        self.assertEqual(r_cfg.json()["ui_port"], 8850)
        self.assertEqual(r_cfg.json()["mock_port"], 8843)

    def test_live_port_switch_no_winerror_10038(self):
        import subprocess
        import time
        proc = subprocess.Popen(
            [sys.executable, str(ROOT / "sandbox_app.py"), "--ui-port", "18850", "--mock-port", "18843", "--no-browser"],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            for _ in range(30):
                try:
                    if requests.get("http://127.0.0.1:18850/api/config", timeout=0.5).status_code == 200:
                        break
                except Exception:
                    time.sleep(0.1)

            r_sw = requests.post(
                "http://127.0.0.1:18850/api/config/ports",
                json={"host": "127.0.0.1", "ui_port": 19850, "mock_port": 19843},
                timeout=3,
            )
            self.assertEqual(r_sw.status_code, 200)
            self.assertTrue(r_sw.json()["ui_redirect"])

            # Wait for new listeners to come up
            new_cfg = None
            for _ in range(30):
                try:
                    r = requests.get("http://127.0.0.1:19850/api/config", timeout=0.5)
                    if r.status_code == 200:
                        new_cfg = r.json()
                        break
                except Exception:
                    time.sleep(0.1)
            self.assertIsNotNone(new_cfg)
            self.assertEqual(new_cfg["ui_port"], 19850)
            self.assertEqual(new_cfg["mock_port"], 19843)
            self.assertEqual(requests.get("http://127.0.0.1:19843/health", timeout=2).status_code, 200)
        finally:
            proc.terminate()
            _, stderr = proc.communicate(timeout=5)
        self.assertNotIn("Traceback", stderr)
        self.assertNotIn("10038", stderr)

    def test_participants_events_mapping_router_security_simulators(self):
        from engine.pipeline import run_custom_pipeline

        # 1. Sender/Receiver + Start Timer + Message Mapping + End Message
        r_map = run_custom_pipeline('[{"id":"101","firstName":"Aarav","lastName":"Sharma","deptCode":"it"}]', [
            {"op": "evt_sender_receiver", "params": {"sender": "S4HANA", "receiver": "CPI", "adapter": "HTTP"}},
            {"op": "evt_start_timer", "params": {"cron": "0 * * * *"}},
            {"op": "map_schema_fields", "params": {"rules": {"workerId": "id", "fullName": "concat(firstName,' ',lastName)", "dept": "upper(deptCode)", "country": "default(country,'IN')"}}},
            {"op": "evt_end_message", "params": {"note": "Done"}},
        ])
        self.assertEqual(r_map["headers"]["SAP_Sender"], "S4HANA")
        self.assertIn("Aarav Sharma", r_map["output"])
        self.assertIn('"dept": "IT"', r_map["output"])

        # 2. XPath Router with Default + IDoc/EDI Splitter + Join
        r_rt = run_custom_pipeline("<Employees><Employee><deptCode>HR</deptCode></Employee></Employees>", [
            {"op": "cpi_xpath_router", "params": {"routes": [{"name": "IT_ROUTE", "xpath": "//Employee[deptCode='IT']"}], "default_route": "FALLBACK_DEFAULT"}},
        ])
        self.assertIn("FALLBACK_DEFAULT", r_rt["output"])

        r_edi = run_custom_pipeline("BEG*00*NE*PO1~PO1*10*5*EA*10~", [
            {"op": "cpi_idoc_edi_splitter", "params": {"mode": "EDI"}},
            {"op": "cpi_join", "params": {}},
        ])
        self.assertIn("BEG*00*NE*PO1~", r_edi["output"])

        # 3. PGP Encrypt -> Decrypt, XML Sign -> Verify
        r_pgp = run_custom_pipeline('{"secret":"cpi-data"}', [
            {"op": "sec_encrypt", "params": {"format": "PGP", "key_alias": "k1", "passphrase": "p1"}},
            {"op": "sec_decrypt", "params": {"key_alias": "k1", "passphrase": "p1"}},
        ])
        self.assertIn("cpi-data", r_pgp["output"])

        r_sig = run_custom_pipeline("<Order><Id>1</Id></Order>", [
            {"op": "cpi_xml_sign", "params": {"key_id": "K1"}},
            {"op": "cpi_xml_verify", "params": {"key_id": "K1"}},
        ])
        self.assertTrue(json.loads(r_sig["output"])["valid"])

        # 4. Async Send (JMS) & Error End caught by Exception Subprocess
        r_send = run_custom_pipeline("async-payload", [
            {"op": "cpi_send_async", "params": {"target": "JMS", "destination": "ASYNC.Q"}},
        ])
        self.assertIn("202_ACCEPTED", r_send["output"])

        r_err = run_custom_pipeline('{"id":"1"}', [
            {"op": "evt_error_end", "params": {"error_message": "Simulated Business Error"}},
            {"op": "cpi_exception_subprocess", "params": {}},
        ])
        self.assertIn("HANDLED_BY_EXCEPTION_SUBPROCESS", r_err["output"])
        self.assertIn("Simulated Business Error", r_err["output"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
