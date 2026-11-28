"""
Reconstructed Mock Server generator engine based on local mock server v1.1.0
(mock_server.generators.generator, mock_server.generators.generator_identifier,
and mock_server.services.data_generator).
"""
from __future__ import annotations

import csv
import datetime as _dt
import hashlib
import io
import json
import random
import string
import uuid
import xml.etree.ElementTree as ET
from enum import Enum


class Generators(str, Enum):
    BIOLOGY_GENERATOR = "BIOLOGY_GENERATOR"
    CAR_GENERATOR = "CAR_GENERATOR"
    COLOR_GENERATOR = "COLOR_GENERATOR"
    FILE_GENERATOR = "FILE_GENERATOR"
    GEO_GENERATOR = "GEO_GENERATOR"
    IT_GENERATOR = "IT_GENERATOR"
    MONEY_GENERATOR = "MONEY_GENERATOR"
    CINEMA_GENERATOR = "CINEMA_GENERATOR"
    YES_NO_GENERATOR = "YES_NO_GENERATOR"
    STRING_GENERATOR = "STRING_GENERATOR"
    PERSON_GENERATOR = "PERSON_GENERATOR"
    CALENDAR_GENERATOR = "CALENDAR_GENERATOR"
    SEQUENCE_GENERATOR = "SEQUENCE_GENERATOR"
    CUSTOM_LIST_GENERATOR = "CUSTOM_LIST_GENERATOR"
    FIELD_BUILDER_GENERATOR = "FIELD_BUILDER_GENERATOR"


class GeneratorFormats(str, Enum):
    JSON = "JSON"
    XML = "XML"
    CSV = "CSV"
    SQL = "SQL"
    HTML = "HTML"


class GeneratorActions(str, Enum):
    RANDOM_PERSON_FIRST_NAME = "RANDOM_PERSON_FIRST_NAME"
    RANDOM_PERSON_LAST_NAME = "RANDOM_PERSON_LAST_NAME"
    RANDOM_PERSON_FULL_NAME = "RANDOM_PERSON_FULL_NAME"
    RANDOM_PERSON_EMAIL_FROM_NAME = "RANDOM_PERSON_EMAIL_FROM_NAME"
    RANDOM_PERSON_AGE = "RANDOM_PERSON_AGE"
    RANDOM_PERSON_GENDER = "RANDOM_PERSON_GENDER"
    RANDOM_EMAIL = "RANDOM_EMAIL"
    RANDOM_PHONE_NUMBER = "RANDOM_PHONE_NUMBER"
    RANDOM_USERNAME = "RANDOM_USERNAME"
    RANDOM_STRING = "RANDOM_STRING"
    RANDOM_WORD = "RANDOM_WORD"
    RANDOM_SENTENCE = "RANDOM_SENTENCE"
    RANDOM_NUMBER = "RANDOM_NUMBER"
    RANDOM_DECIMAL_NUMBER = "RANDOM_DECIMAL_NUMBER"
    RANDOM_DATE = "RANDOM_DATE"
    RANDOM_TIME = "RANDOM_TIME"
    RANDOM_DATE_TIME = "RANDOM_DATE_TIME"
    RANDOM_UNIX_TIMESTAMP = "RANDOM_UNIX_TIMESTAMP"
    RANDOM_BOOLEAN = "RANDOM_BOOLEAN"
    RANDOM_Y_N = "RANDOM_Y_N"
    RANDOM_YES_NO = "RANDOM_YES_NO"
    RANDOM_BIT = "RANDOM_BIT"
    RANDOM_CURRENCY_CODE = "RANDOM_CURRENCY_CODE"
    RANDOM_CURRENCY_NAME = "RANDOM_CURRENCY_NAME"
    RANDOM_IBAN = "RANDOM_IBAN"
    RANDOM_UUID = "RANDOM_UUID"
    RANDOM_SHA256 = "RANDOM_SHA256"
    SEQUENTIAL_NUMBER = "SEQUENTIAL_NUMBER"
    RANDOM_CUSTOM_LIST_ITEM = "RANDOM_CUSTOM_LIST_ITEM"
    SEQUENTIAL_CUSTOM_LIST_ITEM = "SEQUENTIAL_CUSTOM_LIST_ITEM"


_FIRST_NAMES = ["Aarav", "Priya", "Liam", "Sophia", "Noah", "Ananya", "Ethan", "Maya", "Lucas", "Zara"]
_LAST_NAMES = ["Sharma", "Patel", "Smith", "Johnson", "Verma", "Brown", "Garcia", "Nair", "Kim", "Lee"]
_CITIES = ["Bengaluru", "Mumbai", "Hyderabad", "Pune", "London", "New York", "Berlin", "Tokyo"]
_COUNTRIES = ["India", "United States", "United Kingdom", "Germany", "Japan"]
_CURRENCIES = [("INR", "Indian Rupee"), ("USD", "US Dollar"), ("EUR", "Euro"), ("GBP", "British Pound"), ("JPY", "Japanese Yen")]
_WORDS = ["invoice", "order", "shipment", "payment", "employee", "department", "gateway", "adapter", "payload", "schema"]


class MockDataGenerator:
    """Reconstructed Mock Server DataGenerator supporting JSON/XML/CSV/SQL/HTML output."""

    def __init__(self) -> None:
        self._seq_counters: dict[str, int] = {}
        self._list_counters: dict[str, int] = {}

    def reset_generators(self) -> None:
        self._seq_counters.clear()
        self._list_counters.clear()

    def generate(self, request_data: dict) -> dict:
        fields = request_data.get("fields", [])
        rows = max(1, min(int(request_data.get("rows", 5)), 500))
        fmt = str(request_data.get("format", "JSON")).upper()
        self.reset_generators()

        records: list[dict] = []
        for _ in range(rows):
            row: dict = {}
            ctx = {
                "first": random.choice(_FIRST_NAMES),
                "last": random.choice(_LAST_NAMES),
            }
            for field in fields:
                name = field.get("name", "field")
                row[name] = self._generate_field(name, field, ctx)
            records.append(row)

        return {
            "format": fmt,
            "rows": len(records),
            "data": records,
            "formatted": self._format_records(records, fmt),
        }

    def _generate_field(self, name: str, field: dict, ctx: dict):
        action = str(field.get("action", "RANDOM_WORD")).upper()
        params = field.get("parameters", {}) or {}
        nullable_pct = int(field.get("nullable_percentage", 0) or 0)
        if nullable_pct > 0 and random.randint(1, 100) <= nullable_pct:
            return None

        if action == "RANDOM_PERSON_FIRST_NAME":
            return ctx["first"]
        if action == "RANDOM_PERSON_LAST_NAME":
            return ctx["last"]
        if action == "RANDOM_PERSON_FULL_NAME":
            return f"{ctx['first']} {ctx['last']}"
        if action in ("RANDOM_PERSON_EMAIL_FROM_NAME", "RANDOM_EMAIL"):
            return f"{ctx['first'].lower()}.{ctx['last'].lower()}@example.com"
        if action == "RANDOM_PERSON_AGE":
            return random.randint(21, 62)
        if action == "RANDOM_PERSON_GENDER":
            return random.choice(["Male", "Female", "Non-binary"])
        if action == "RANDOM_PHONE_NUMBER":
            return f"+91-98{random.randint(10000000, 99999999)}"
        if action == "RANDOM_USERNAME":
            return f"{ctx['first'].lower()}_{random.randint(10, 99)}"
        if action == "RANDOM_STRING":
            length = int(params.get("LENGTH", 8))
            return "".join(random.choices(string.ascii_letters + string.digits, k=length))
        if action == "RANDOM_WORD":
            return random.choice(_WORDS)
        if action == "RANDOM_SENTENCE":
            return " ".join(random.choices(_WORDS, k=6)).capitalize() + "."
        if action == "RANDOM_NUMBER":
            lo = int(params.get("START_RANGE", 100))
            hi = int(params.get("END_RANGE", 100000))
            return random.randint(lo, hi)
        if action == "RANDOM_DECIMAL_NUMBER":
            lo = float(params.get("START_RANGE", 100.0))
            hi = float(params.get("END_RANGE", 9999.99))
            prec = int(params.get("PRECISION", 2))
            return round(random.uniform(lo, hi), prec)
        if action == "RANDOM_DATE":
            fmt = params.get("DATE_FORMAT", "%d-%m-%Y")
            d = _dt.date(2026, 1, 1) + _dt.timedelta(days=random.randint(0, 364))
            return d.strftime(fmt)
        if action == "RANDOM_TIME":
            return f"{random.randint(0, 23):02d}:{random.randint(0, 59):02d}:00"
        if action == "RANDOM_DATE_TIME":
            d = _dt.datetime(2026, 1, 1, tzinfo=_dt.timezone.utc) + _dt.timedelta(
                days=random.randint(0, 364), hours=random.randint(0, 23)
            )
            return d.strftime("%Y-%m-%dT%H:%M:%SZ")
        if action == "RANDOM_UNIX_TIMESTAMP":
            return int(_dt.datetime(2026, 11, 28, 10, 0, 0, tzinfo=_dt.timezone.utc).timestamp()) + random.randint(-86400, 86400)
        if action == "RANDOM_BOOLEAN":
            return random.choice([True, False])
        if action == "RANDOM_Y_N":
            return random.choice(["Y", "N"])
        if action == "RANDOM_YES_NO":
            return random.choice(["Yes", "No"])
        if action == "RANDOM_BIT":
            return random.choice([0, 1])
        if action == "RANDOM_CURRENCY_CODE":
            return random.choice(_CURRENCIES)[0]
        if action == "RANDOM_CURRENCY_NAME":
            return random.choice(_CURRENCIES)[1]
        if action == "RANDOM_IBAN":
            return f"DE{random.randint(10,99)}50010517{random.randint(1000000000,9999999999)}"
        if action == "RANDOM_UUID":
            return str(uuid.uuid4())
        if action == "RANDOM_SHA256":
            return hashlib.sha256(str(random.random()).encode()).hexdigest()
        if action == "SEQUENTIAL_NUMBER":
            start = int(params.get("START_SEQUENCE", 101))
            step = int(params.get("INTERVAL_SEQUENCE", 1))
            cur = self._seq_counters.get(name, start)
            self._seq_counters[name] = cur + step
            return cur
        if action in ("RANDOM_CUSTOM_LIST_ITEM", "SEQUENTIAL_CUSTOM_LIST_ITEM"):
            raw_list = params.get("CUSTOM_LIST", ["IT", "HR", "Finance"])
            items = [x.strip() for x in raw_list.split(",")] if isinstance(raw_list, str) else list(raw_list)
            if not items:
                items = ["IT"]
            if action == "RANDOM_CUSTOM_LIST_ITEM":
                return random.choice(items)
            idx = self._list_counters.get(name, 0)
            self._list_counters[name] = idx + 1
            return items[idx % len(items)]
        return random.choice(_WORDS)

    def _format_records(self, records: list[dict], fmt: str) -> str:
        if fmt == "JSON":
            return json.dumps(records, indent=2)
        if fmt == "CSV":
            if not records:
                return ""
            buf = io.StringIO()
            writer = csv.DictWriter(buf, fieldnames=list(records[0].keys()))
            writer.writeheader()
            writer.writerows(records)
            return buf.getvalue()
        if fmt == "XML":
            root = ET.Element("records")
            for rec in records:
                item = ET.SubElement(root, "record")
                for k, v in rec.items():
                    child = ET.SubElement(item, str(k))
                    child.text = "" if v is None else str(v)
            ET.indent(root, space="  ")
            return ET.tostring(root, encoding="unicode")
        if fmt == "SQL":
            if not records:
                return ""
            cols = ", ".join(records[0].keys())
            lines = []
            for r in records:
                vals = ", ".join("NULL" if v is None else (str(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else f"'{v}'") for v in r.values())
                lines.append(f"INSERT INTO mock_data ({cols}) VALUES ({vals});")
            return "\n".join(lines)
        return json.dumps(records, indent=2)

    @staticmethod
    def catalog() -> dict:
        return {
            "formats": [f.value for f in GeneratorFormats],
            "generators": [g.value for g in Generators],
            "actions": [a.value for a in GeneratorActions],
        }
