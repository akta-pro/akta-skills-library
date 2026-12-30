#!/usr/bin/env python3
"""Normalize saved akta response envelopes without fetching or inventing logos."""
import argparse
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

STATES = {"ok", "partial", "restricted", "error"}
FIELDS = ("hq_city", "hq_region", "hq_country", "employee_count", "founded_year", "industry")


def check_uuid(value, company):
    # Akta UUIDs are opaque identifiers (for example, "0000031"), not RFC UUIDs.
    if not isinstance(value, str) or not value.strip() or value != company:
        raise ValueError(f"Provider UUID {value!r} does not match requested company {company!r}")


def documents(value, company, depth=0):
    """Unwrap only known provider/MCP containers; validate each supplied identity."""
    if depth > 12:
        raise ValueError("Response contains too many nested envelopes")
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
        except json.JSONDecodeError:
            for identity in re.findall(r"(?im)^\s*[*_]{0,2}(?:Akta )?UUID:[*_]{0,2}\s*`?([^`\s*]+)", value):
                check_uuid(identity, company)
            return [value]
        return documents(decoded, company, depth + 1)
    if not isinstance(value, dict):
        raise ValueError("Successful response must contain a provider object or Markdown text")
    if value.get("isError") is True:
        raise ValueError("MCP isError:true contradicts a successful envelope; record the actual error status")
    for key in ("uuid", "company_uuid"):
        if key in value:
            check_uuid(value[key], company)
    result, wrapped = [], False
    for key in ("structuredContent", "data", "result"):
        if isinstance(value.get(key), (dict, str)):
            wrapped = True
            result.extend(documents(value[key], company, depth + 1))
    if isinstance(value.get("content"), list):
        blocks = [b["text"] for b in value["content"]
                  if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str)]
        if blocks:
            wrapped = True
            for block in blocks:
                result.extend(documents(block, company, depth + 1))
    return result if wrapped else [value]


def envelope(raw, company, label):
    if not isinstance(raw, dict) or raw.get("status") not in STATES:
        raise ValueError(f"{label} must be an envelope with status ok, partial, restricted, or error")
    status, detail = raw["status"], str(raw.get("detail") or "")
    if status in {"restricted", "error"}:
        return status, detail, []
    if "response" not in raw:
        raise ValueError(f"{label} is missing response; save the unaltered MCP/provider return")
    return status, detail, documents(raw["response"], company)


def logo_value(docs):
    for doc in docs:
        if isinstance(doc, dict):
            firmographic = doc.get("firmographic")
            if isinstance(firmographic, dict) and "logo_url" in firmographic:
                return firmographic["logo_url"]
            continue
        section = None
        for line in doc.splitlines():
            heading = re.match(r"^\s*(#{1,6})\s+(.+?)\s*#*\s*$", line)
            if heading:
                level, name = len(heading[1]), heading[2].strip().casefold()
                if name == "firmographic":
                    section = level
                elif section is not None and level <= section:
                    section = None
            if section is not None:
                match = re.match(r"^\s*(?:[-*+]\s+)?(?:\*\*)?Logo URL(?:\*\*)?\s*:\s*(?:\*\*)?\s*(.*?)\s*$", line, re.I)
                if match:
                    return match[1]
    return None


def safe_logo(value):
    if value is None or value == "":
        return "", "missing", "No firmographic.logo_url was supplied"
    if not isinstance(value, str):
        return "", "invalid", "firmographic.logo_url must be a string"
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        return "", "invalid", "Invalid firmographic.logo_url: control characters"
    value = value.strip()
    wrapper = re.fullmatch(r"\[[^\]\r\n]*\]\((.*)\)", value)
    if wrapper:
        value = wrapper[1].strip()
    if value.startswith("<") and value.endswith(">"):
        value = value[1:-1].strip()
    if not value:
        return "", "missing", "No firmographic.logo_url was supplied"
    try:
        if any(ord(c) < 32 or ord(c) == 127 or c.isspace() for c in value) or "\\" in value:
            raise ValueError("whitespace or control characters")
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("expected an HTTP(S) URL with a hostname")
        if parsed.username is not None or parsed.password is not None:
            raise ValueError("credentials are not permitted")
        parsed.port  # Validate malformed or out-of-range ports without changing the URL.
    except ValueError as exc:
        return "", "invalid", f"Invalid firmographic.logo_url: {exc}"
    return value, "available", ""


def flat_fields(docs):
    out = dict.fromkeys(FIELDS, "")
    for doc in docs:
        if isinstance(doc, str):
            # The section-specific MCP returns Markdown. Recover only explicit
            # fields within its Firmographic section, never numbers in prose.
            firm, section = {}, None
            for line in doc.splitlines():
                heading = re.match(r"^\s*(#{1,6})\s+(.+?)\s*#*\s*$", line)
                if heading:
                    level, name = len(heading[1]), heading[2].strip().casefold()
                    if name == "firmographic": section = level
                    elif section is not None and level <= section: section = None
                if section is not None:
                    match = re.match(r"^\s*[-*+]\s+\*\*(Founded Year|Headcount Range):\*\*\s*(.*?)\s*$", line, re.I)
                    if match:
                        key = match[1].lower().replace(" ", "_")
                        firm[key] = int(match[2]) if key == "founded_year" and match[2].isdigit() else match[2]
            doc = {"firmographic": firm}
        if not isinstance(doc, dict):
            continue
        firm = doc.get("firmographic") or {}
        location, industry = doc.get("location") or {}, doc.get("industry") or {}
        firm = firm if isinstance(firm, dict) else {}
        hq = location.get("hq") if isinstance(location, dict) else {}
        hq = hq if isinstance(hq, dict) else {}
        values = {f"hq_{key}": hq.get(key, doc.get(f"hq_{key}", "")) for key in ("city", "region", "country")}
        values.update(employee_count=firm.get("headcount_range", doc.get("employee_count", "")),
                      founded_year=firm.get("founded_year", firm.get("founded", doc.get("founded_year", ""))),
                      industry=industry.get("product_category", "") if isinstance(industry, dict) else industry)
        for key, value in values.items():
            if out[key] == "" and isinstance(value, (str, int, float)) and not isinstance(value, bool):
                out[key] = value.strip() if isinstance(value, str) else value
    return out


def normalize(company, concise, firmographic=None):
    """Return legacy flat fields plus explicit logo provenance and fetch outcome."""
    check_uuid(company, company)
    status, detail, docs = envelope(concise, company, "concise")
    out = flat_fields(docs)
    out.update(status=status, detail=detail, logo_url="", logo_source="")
    logo, logo_status, logo_detail = safe_logo(logo_value(docs))
    source = "company_data_concise.firmographic.logo_url"
    if not logo:
        if firmographic is None:
            raise ValueError("--firmographic is required because concise has no valid logo. Call company_data for this UUID's firmographic data, save its actual response envelope (including error/restricted outcomes), and pass that file.")
        fallback_status, fallback_detail, fallback_docs = envelope(firmographic, company, "firmographic")
        if fallback_status in {"restricted", "error"}:
            logo_status = fallback_status
            logo_detail = fallback_detail or f"company_data firmographic request reported {fallback_status}"
        else:
            for key, value in flat_fields(fallback_docs).items():
                if out.get(key) in ("", None) and value not in ("", None):
                    out[key] = value
            logo, fallback_logo_status, fallback_logo_detail = safe_logo(logo_value(fallback_docs))
            if fallback_logo_status != "missing" or logo_status != "invalid":
                logo_status, logo_detail = fallback_logo_status, fallback_logo_detail
            else:
                logo_detail += "; company_data supplied no logo"
        source = "company_data.firmographic.logo_url"
    out.update(logo_url=logo, logo_source=source if logo else "", logo_status=logo_status, logo_detail=logo_detail)
    if status in {"error", "restricted"} and (logo or any(out[k] not in ("", None) for k in FIELDS)):
        out["status"] = "partial"
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--company", required=True, help="Resolved akta company UUID")
    parser.add_argument("--concise", required=True, type=Path, help="Saved company_data_concise response envelope")
    parser.add_argument("--firmographic", type=Path, help="Saved company_data firmographic response envelope")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        concise = json.loads(args.concise.read_text(encoding="utf-8"))
        fallback = json.loads(args.firmographic.read_text(encoding="utf-8")) if args.firmographic else None
        result = normalize(args.company, concise, fallback)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
