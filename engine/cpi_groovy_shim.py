"""
Groovy-compatible SAP CPI Script Runner Shim.
Supports both Python syntax and SAP CPI Groovy patterns:
  - message.getBody(), message.setBody(x)
  - message.getHeaders(), message.setHeader(k, v)
  - message.getProperties(), message.setProperty(k, v)
  - JsonSlurper().parseText(body), JsonOutput.toJson(obj)
  - XmlSlurper().parseText(body)
  - messageLogFactory.getMessageLog(message).addAttachmentAsString(name, text, type)
"""
from __future__ import annotations

import json
import re
import hashlib
from typing import Any
from lxml import etree


class CPIGroovyMessage:
    def __init__(self, body: str, headers: dict[str, str], properties: dict[str, Any]) -> None:
        self._body: Any = body
        self._headers = headers
        self._properties = properties
        self.attachments: list[dict[str, str]] = []
        self.custom_logs: dict[str, str] = {}

    def getBody(self, _type: Any = None) -> Any:
        return self._body

    def setBody(self, val: Any) -> None:
        self._body = val

    def getHeaders(self) -> dict[str, str]:
        return self._headers

    def setHeader(self, k: str, v: Any) -> None:
        self._headers[str(k)] = str(v)

    def getProperties(self) -> dict[str, Any]:
        return self._properties

    def setProperty(self, k: str, v: Any) -> None:
        self._properties[str(k)] = v


class JsonSlurper:
    def parseText(self, text: str) -> Any:
        return json.loads(text)


class JsonOutput:
    @staticmethod
    def toJson(obj: Any) -> str:
        return json.dumps(obj)

    @staticmethod
    def prettyPrint(json_str: str) -> str:
        return json.dumps(json.loads(json_str), indent=2)


class XmlSlurper:
    def parseText(self, text: str) -> etree._Element:
        return etree.fromstring(text.encode("utf-8"))


class _MessageLog:
    def __init__(self, msg: CPIGroovyMessage) -> None:
        self._msg = msg

    def addAttachmentAsString(self, name: str, content: str, media_type: str = "text/plain") -> None:
        self._msg.attachments.append({"name": name, "mediaType": media_type, "content": content[:500]})

    def addCustomHeaderProperty(self, name: str, value: str) -> None:
        self._msg.custom_logs[str(name)] = str(value)


class _MessageLogFactory:
    def getMessageLog(self, msg: CPIGroovyMessage) -> _MessageLog:
        return _MessageLog(msg)


def _translate_basic_groovy(code: str) -> str:
    """Allows simple Groovy `def x = ...` and `//` comments to run cleanly in Python."""
    lines = []
    for ln in code.splitlines():
        s = ln.lstrip()
        if s.startswith("import "):
            continue
        if s.startswith("//"):
            lines.append(ln.replace("//", "#", 1))
            continue
        ln = re.sub(r"\bdef\s+", "", ln)
        ln = re.sub(r"\bnew\s+", "", ln)
        ln = re.sub(r"\breturn\s+message\b", "", ln)
        lines.append(ln)
    return "\n".join(lines)


def execute_cpi_script(body: str, headers: dict[str, str], properties: dict[str, Any], code: str) -> tuple[str, list[dict[str, str]], dict[str, str]]:
    msg = CPIGroovyMessage(body, headers, properties)
    py_code = _translate_basic_groovy(code)
    env: dict[str, Any] = {
        "message": msg,
        "body": body,
        "headers": headers,
        "properties": properties,
        "JsonSlurper": JsonSlurper,
        "JsonOutput": JsonOutput,
        "XmlSlurper": XmlSlurper,
        "XmlParser": XmlSlurper,
        "messageLogFactory": _MessageLogFactory(),
        "json": json,
        "re": re,
        "hashlib": hashlib,
    }
    safe_builtins = {
        "len": len, "str": str, "int": int, "float": float, "bool": bool,
        "list": list, "dict": dict, "set": set, "sorted": sorted,
        "min": min, "max": max, "sum": sum, "round": round, "abs": abs,
        "any": any, "all": all, "enumerate": enumerate, "zip": zip,
        "range": range, "isinstance": isinstance,
    }
    exec(py_code, {"__builtins__": safe_builtins}, env)
    final_body = msg.getBody()
    if final_body == body and env.get("body") != body:
        final_body = env["body"]
    out_str = final_body if isinstance(final_body, str) else json.dumps(final_body, indent=2)
    return out_str, msg.attachments, msg.custom_logs
