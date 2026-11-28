"""
Section 3: Data-Type, Value, Date/Time, and Conditional Transformations.
"""
from __future__ import annotations

import datetime as _dt
import re
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


_TZ_OFFSETS = {
    "Asia/Kolkata": _dt.timezone(_dt.timedelta(hours=5, minutes=30), "IST"),
    "UTC": _dt.timezone.utc,
    "Europe/Berlin": _dt.timezone(_dt.timedelta(hours=1), "CET"),
    "America/New_York": _dt.timezone(_dt.timedelta(hours=-5), "EST"),
}


def _resolve_tz(tz_name: str) -> _dt.tzinfo:
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return _TZ_OFFSETS.get(tz_name) or _dt.datetime.now().astimezone().tzinfo or _dt.timezone.utc


def transform_string(text: str) -> dict[str, str]:
    s = text.strip()
    return {
        "trimmed": s,
        "upper": s.upper(),
        "lower": s.lower(),
        "concat_prefix": f"EMP-{s}",
        "substring_0_4": s[:4],
        "replaced": s.replace(" ", "_"),
    }


def transform_number(value: str | int | float, precision: int = 2) -> dict[str, Any]:
    d = Decimal(str(value))
    q = Decimal(10) ** -precision
    return {
        "decimal": str(d.quantize(q, rounding=ROUND_HALF_UP)),
        "abs": str(abs(d)),
        "rounded_int": int(d.quantize(Decimal("1"), rounding=ROUND_HALF_UP)),
    }


def transform_dates(
    dmy_date: str = "28-11-2026",
    utc_iso: str = "2026-11-28T10:00:00Z",
    epoch_sec: int = 1795860000,
    target_tz: str = "Asia/Kolkata",
    add_days: int = 7,
) -> dict[str, Any]:
    dt_dmy = _dt.datetime.strptime(dmy_date, "%d-%m-%Y")
    dt_utc = _dt.datetime.fromisoformat(utc_iso.replace("Z", "+00:00"))
    dt_local = dt_utc.astimezone(_resolve_tz(target_tz))
    dt_epoch = _dt.datetime.fromtimestamp(epoch_sec, tz=_dt.timezone.utc)
    dt_plus = dt_dmy + _dt.timedelta(days=add_days)
    diff_days = (dt_plus - dt_dmy).days

    return {
        "dmy_to_iso": dt_dmy.strftime("%Y-%m-%d"),
        "date_only_to_timestamp": dt_dmy.strftime("%Y-%m-%dT00:00:00Z"),
        "utc_to_local": dt_local.isoformat(),
        "epoch_to_iso": dt_epoch.isoformat(),
        "add_days": dt_plus.strftime("%Y-%m-%d"),
        "date_diff_days": diff_days,
    }


def transform_time_12_to_24(time_12h: str = "02:45 PM") -> str:
    return _dt.datetime.strptime(time_12h.strip(), "%I:%M %p").strftime("%H:%M:%S")


def transform_boolean(val: bool | str) -> dict[str, Any]:
    b = val if isinstance(val, bool) else str(val).strip().lower() in ("true", "1", "yes", "y")
    return {"bool": b, "yn": "Y" if b else "N", "bit": 1 if b else 0}


def handle_nulls(obj: dict[str, Any], mode: str = "default", default_val: str = "N/A") -> dict[str, Any]:
    if mode == "empty":
        return {k: ("" if v is None else v) for k, v in obj.items()}
    if mode == "remove":
        return {k: v for k, v in obj.items() if v is not None}
    return {k: (default_val if v is None else v) for k, v in obj.items()}


def convert_units(kg: float = 2.5, km: float = 12.0) -> dict[str, float]:
    return {"grams": kg * 1000.0, "meters": km * 1000.0}


def normalize_phone(phone: str, default_cc: str = "+91") -> str:
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 10:
        return f"{default_cc}-{digits}"
    if len(digits) > 10:
        cc = digits[:-10]
        num = digits[-10:]
        return f"+{cc}-{num}"
    return digits


def split_and_combine_name(full_name: str) -> dict[str, str]:
    parts = full_name.strip().split()
    first = parts[0] if parts else ""
    last = " ".join(parts[1:]) if len(parts) > 1 else ""
    return {"firstName": first, "lastName": last, "recombined": f"{first} {last}".strip()}


def apply_conditional_rules(record: dict[str, Any]) -> dict[str, Any]:
    """Implements all 7 conditional transformation rules from Section 3."""
    status = str(record.get("status", "ACTIVE")).upper()
    if status == "INACTIVE":
        return {"_action": "EXCLUDED", "reason": "Employee status is INACTIVE"}

    salary = record.get("salary")
    if salary is None or (isinstance(salary, (int, float)) and salary < 0):
        return {"_action": "REJECTED", "reason": "Invalid negative or missing salary"}

    out = dict(record)
    out["salaryTier"] = "HIGH" if float(salary) > 50000 else "STANDARD"

    country = out.get("country") or "India"
    out["country"] = country
    out["currency"] = "INR" if country.lower() == "india" else ("USD" if country.lower() in ("us", "usa", "united states") else "EUR")

    dept = str(out.get("department", "")).upper()
    out["_routeTarget"] = "TARGET_IT_SYSTEM" if dept == "IT" else "TARGET_GENERAL_ERP"

    if "vip" in str(out.get("notes", "")).lower():
        out["priority"] = "P1"
    else:
        out.setdefault("priority", "P3")

    out["_action"] = "ACCEPTED"
    return out
