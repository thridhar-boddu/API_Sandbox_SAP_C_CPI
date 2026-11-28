"""
Security, Connectivity, Keystore/Certs, BTP Destinations & API Management Helpers.
"""
from __future__ import annotations

import base64
import datetime as _dt
import hashlib
import json
import secrets
from pathlib import Path
from typing import Any
import requests

from . import get_sftp_root

KEYSTORE_FILE = get_sftp_root() / "_cpi_keystore.json"
DEST_FILE = get_sftp_root() / "_btp_destinations.json"
MOCK_SERVER_URL = "http://127.0.0.1:8843"


def encode_basic_auth(username: str, password: str) -> str:
    token = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
    return f"Basic {token}"


def fetch_oauth2_token(client_id: str = "cpi-client", client_secret: str = "cpi-secret", scope: str = "employees.read") -> dict[str, Any]:
    r = requests.post(
        f"{MOCK_SERVER_URL}/oauth/token",
        data={"grant_type": "client_credentials", "client_id": client_id, "client_secret": client_secret, "scope": scope},
        timeout=3,
    )
    return r.json()


def ensure_keystore() -> dict[str, Any]:
    KEYSTORE_FILE.parent.mkdir(parents=True, exist_ok=True)
    if KEYSTORE_FILE.exists():
        return json.loads(KEYSTORE_FILE.read_text(encoding="utf-8"))
    now = _dt.datetime.now(_dt.timezone.utc)
    ks = {
        "entries": [
            {
                "alias": "sap-cpi-client-cert",
                "type": "KeyPair (X.509)",
                "subject": "CN=sandbox-cpi.local, O=Sandbox",
                "sha256_fingerprint": hashlib.sha256(b"sap-cpi-client-cert").hexdigest(),
                "valid_from": now.strftime("%Y-%m-%d"),
                "valid_until": (now + _dt.timedelta(days=365)).strftime("%Y-%m-%d"),
                "status": "VALID",
            },
            {
                "alias": "sftp-rsa-key",
                "type": "SSH Key (RSA-2048)",
                "fingerprint": "SHA256:" + base64.b64encode(hashlib.sha256(b"sftp-rsa-key").digest()).decode("ascii").rstrip("="),
                "public_key": f"ssh-rsa AAAAB3NzaC1yc2EAAAADAQABAAABAQ{secrets.token_hex(16)} cpi@sandbox.local",
                "status": "VALID",
            },
            {
                "alias": "trusted-root-ca",
                "type": "Truststore Certificate",
                "subject": "CN=Mock Server Root CA",
                "sha256_fingerprint": hashlib.sha256(b"trusted-root-ca").hexdigest(),
                "valid_until": (now + _dt.timedelta(days=730)).strftime("%Y-%m-%d"),
                "status": "VALID",
            },
        ]
    }
    KEYSTORE_FILE.write_text(json.dumps(ks, indent=2), encoding="utf-8")
    return ks


def check_certificates() -> dict[str, Any]:
    ks = ensure_keystore()
    return {"checked_at": _dt.datetime.now(_dt.timezone.utc).isoformat(), "keystore_entries": ks["entries"]}


def resolve_btp_destination(dest_name: str = "S4HANA_REST") -> dict[str, Any]:
    DEST_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not DEST_FILE.exists():
        defaults = {
            "S4HANA_REST": {"url": f"{MOCK_SERVER_URL}/api/rest/employees", "auth": "OAuth2ClientCredentials", "proxyType": "Internet", "tls": "TLSv1.3"},
            "S4HANA_IDOC": {"url": f"{MOCK_SERVER_URL}/sap/idoc/ORDERS05", "auth": "ClientCertificateAuthentication", "proxyType": "OnPremise", "cloudConnectorLocationId": "SCC_PROD"},
            "ODATA_V4": {"url": f"{MOCK_SERVER_URL}/odata/v4/Employees", "auth": "BasicAuthentication", "proxyType": "Internet"},
        }
        DEST_FILE.write_text(json.dumps(defaults, indent=2), encoding="utf-8")
    all_dests = json.loads(DEST_FILE.read_text(encoding="utf-8"))
    return {"destination": dest_name, "config": all_dests.get(dest_name, {"error": "Destination not found"}), "available": list(all_dests.keys())}
