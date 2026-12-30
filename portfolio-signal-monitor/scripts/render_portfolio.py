#!/usr/bin/env python3
"""Render the fixed Portfolio Signal Monitor template from validated data.

Inputs (in --dir):
  data/dashboard_data.json           written by build_portfolio.py
  data/impact_assessment_<slug>.json  Claude's Phase 5 synthesis output per
                                       company (optional per company — falls
                                       back deterministically if absent or
                                       invalid)
  assets/portfolio_dashboard.html

Output:
  outputs/portfolio_monitor_<date>.html unless --output is supplied.
"""
from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from pathlib import Path

MARKER = "/* POPULATE_DATA_HERE */"


def load_json(path: Path):
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def validate_dashboard(data: dict) -> None:
    if not isinstance(data, dict):
        raise ValueError("dashboard_data.json must be an object")
    for key in ("meta", "companies", "signals", "news"):
        if key not in data:
            raise ValueError(f"dashboard_data.json missing {key}")
    company_ids = {c.get("id") for c in data["companies"]}
    if None in company_ids:
        raise ValueError("A company is missing id")
    for c in data["companies"]:
        if int(c.get("loadedCount") or 0) <= 0:
            raise ValueError(f"Company {c.get('id')} has zero loaded signals and must not be rendered")
    if len(company_ids) != len(data["companies"]):
        raise ValueError("Duplicate company IDs")
    if sum(s["count"] for s in data["signals"]) != len(data["news"]):
        raise ValueError("Daily rollups do not match signal count")
    for n in data["news"]:
        if n.get("sourceKind") not in {"news", "linkedin"}:
            raise ValueError("Invalid signal source")
        if n["sourceKind"] == "linkedin" and (n.get("sentimentClass") != "Unscored" or n.get("impact") != "Unscored" or n.get("newsworthiness") is not None):
            raise ValueError("Social signals must remain unscored")
        if n.get("companyId") not in company_ids:
            raise ValueError(f"News item {n.get('id')} points to unknown companyId")
    news_ids = [n.get("id") for n in data["news"]]
    if len(news_ids) != len(set(news_ids)):
        raise ValueError("Duplicate news IDs")
    if data["meta"].get("loadedArticles") != len(data["news"]):
        raise ValueError("meta.loadedArticles does not match news.length")
    expected_source_total = sum(c.get("sourceTotal", 0) for c in data["companies"])
    if data["meta"].get("sourceTotalArticles") != expected_source_total:
        raise ValueError("meta.sourceTotalArticles does not match sum(companies[].sourceTotal)")

    meta = data["meta"]
    try:
        window_days = int(meta.get("defaultWindowDays"))
    except (TypeError, ValueError):
        raise ValueError("meta.defaultWindowDays must be a positive integer")
    if window_days <= 0:
        raise ValueError("meta.defaultWindowDays must be a positive integer")
    try:
        window_start = datetime.strptime(str(meta.get("windowStart")), "%Y-%m-%d").date()
        window_end = datetime.strptime(str(meta.get("windowEnd")), "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError("meta.windowStart/windowEnd must be YYYY-MM-DD") from exc
    if window_start > window_end:
        raise ValueError("meta.windowStart must be on or before meta.windowEnd")
    inclusive_days = (window_end - window_start).days + 1
    if inclusive_days != window_days:
        raise ValueError("meta.defaultWindowDays does not match inclusive windowStart/windowEnd")
    if int(meta.get("retainedCompanyCount", -1)) != len(data["companies"]):
        raise ValueError("meta.retainedCompanyCount does not match companies.length")
    requested = int(meta.get("requestedCompanyCount", -1))
    if requested < len(data["companies"]):
        raise ValueError("meta.requestedCompanyCount cannot be smaller than retained companies")
    for n in data["news"]:
        try:
            published = datetime.strptime(str(n.get("publishedAt", ""))[:10], "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValueError(f"News item {n.get('id')} has invalid publishedAt") from exc
        if not (window_start <= published <= window_end):
            raise ValueError(f"News item {n.get('id')} falls outside canonical analysis window")
    for sig in data["signals"]:
        try:
            signal_date = datetime.strptime(str(sig.get("date", ""))[:10], "%Y-%m-%d").date()
        except ValueError as exc:
            raise ValueError("Signal has invalid date") from exc
        if not (window_start <= signal_date <= window_end):
            raise ValueError(f"Signal {sig.get('date')} falls outside canonical analysis window")


def resolve_assessment_item(item: dict, by_id: dict, by_source_id: dict) -> dict | None:
    if not isinstance(item, dict):
        return None
    source_id = str(item.get("source_id") or "")
    source = by_id.get(source_id) or by_source_id.get(source_id)
    if not source:
        return None
    merged = {k: str(item.get(k) or "") for k in ("source_id", "title", "assessment", "risk", "opportunity", "watch", "why_it_matters")}
    merged.update({
        "headline": source.get("headline") or item.get("title") or "",
        "displayTitle": item.get("title") or source.get("headline") or "",
        "url": source.get("url") or "",
        "publisher": source.get("publisher") or "",
        "publishedAt": source.get("publishedAt") or "",
        "summary": source.get("summary") or "",
        "newsType": source.get("newsType") or "",
        "sentimentClass": source.get("sentimentClass"),
        "sourceKind": source.get("sourceKind"),
    })
    return merged


def load_impact_assessment(data_dir: Path, slug: str, news_for_company: list[dict]) -> dict:
    """Load Claude's Phase 5 synthesis output and resolve every source_id
    back to its news evidence. Never fabricates — an unresolvable source_id
    is dropped, not filled in. Missing/invalid file -> deterministic
    fallback so a rendering never blanks a company's risk panel."""
    path = data_dir / f"impact_assessment_{slug}.json"
    by_id = {str(n.get("id")): n for n in news_for_company}
    by_source_id = {str(n.get("sourceRecordId")): n for n in news_for_company if n.get("sourceRecordId")}

    def fallback():
        negatives = sorted(
            [n for n in news_for_company if n.get("sentimentClass") == "Negative" and n.get("newsType") != "Product & Category"],
            key=lambda n: ((n.get("newsworthiness") or 0), n.get("publishedAt", "")), reverse=True,
        )[:3]
        positives = sorted(
            [n for n in news_for_company if n.get("sentimentClass") == "Positive" and n.get("newsType") != "Product & Category"],
            key=lambda n: ((n.get("newsworthiness") or 0), n.get("publishedAt", "")), reverse=True,
        )[:3]
        def mk(n, key):
            label = "Risk" if key == "risk" else "Opportunity"
            topic = n.get("newsType") or "Company development"
            publisher = n.get("publisher") or "source"
            return {
                "source_id": n["id"],
                # Fallback UI labels must stay clean English even when the
                # source headline is in another language. The original
                # headline remains available separately as evidence.
                "title": f"{label}: {topic} ({publisher})",
                key: n.get("summary", ""),
                "why_it_matters": "",
                "headline": n["headline"],
                "url": n["url"],
                "publisher": n["publisher"],
                "publishedAt": n["publishedAt"],
                "summary": n.get("summary", ""),
                "newsType": n.get("newsType") or "",
                "sentimentClass": n["sentimentClass"],
                "sourceKind": n["sourceKind"],
            }
        return {
            "status": "fallback",
            "mainDevelopment": None,
            "risks": [mk(n, "risk") for n in negatives],
            "opportunities": [mk(n, "opportunity") for n in positives],
            "watchItems": [],
        }

    if not path.exists():
        return fallback()
    try:
        raw = load_json(path)
    except Exception:
        return fallback()

    if not isinstance(raw, dict):
        return fallback()
    # Restrict the model to actual evidence included in the bounded candidate pack.
    try:
        pack = load_json(data_dir / f"candidate_pack_{slug}.json")
        allowed = {n["id"] for key in ("negative", "positive", "developments") for n in pack.get(key, [])}
    except Exception:
        return fallback()
    by_id = {k: v for k, v in by_id.items() if k in allowed}
    def resolve(item):
        return resolve_assessment_item(item, by_id, {})
    def bucket(key, sentiment=None):
        values = raw.get(key)
        if not isinstance(values, list):
            return []
        out, seen = [], set()
        for item in values:
            x = resolve(item)
            if not x or (sentiment and x["sentimentClass"] != sentiment) or x["source_id"] in seen:
                continue
            out.append(x); seen.add(x["source_id"])
        return out[:3]
    default = fallback()
    return {"status": "synthesized", "mainDevelopment": resolve(raw.get("main_development")),
            "risks": bucket("risks", "Negative") or default["risks"],
            "opportunities": bucket("opportunities", "Positive") or default["opportunities"],
            "watchItems": bucket("watch_items")}


def escape_close_tags(obj):
    """Recursively replace '</' with '<\\/' in every string, so a headline
    or summary containing '</script>' can't prematurely terminate the
    injected <script> block."""
    if isinstance(obj, str):
        return obj.replace("</", "<\\/")
    if isinstance(obj, list):
        return [escape_close_tags(x) for x in obj]
    if isinstance(obj, dict):
        return {k: escape_close_tags(v) for k, v in obj.items()}
    return obj


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=".")
    ap.add_argument("--output", default="")
    args = ap.parse_args()

    root = Path(args.dir).resolve()
    template_path = root / "assets" / "portfolio_dashboard.html"
    data_path = root / "data" / "dashboard_data.json"
    data_dir = root / "data"

    template = template_path.read_text(encoding="utf-8")
    dashboard = load_json(data_path)
    validate_dashboard(dashboard)

    news_by_company: dict[str, list[dict]] = {}
    for n in dashboard["news"]:
        news_by_company.setdefault(n["companyId"], []).append(n)

    for company in dashboard["companies"]:
        company["impactAnalysis"] = load_impact_assessment(
            data_dir, company["id"], news_by_company.get(company["id"], [])
        )

    if MARKER not in template:
        raise ValueError(f"template.html is missing the {MARKER} marker")

    payload_json = json.dumps(
        dashboard, ensure_ascii=False, allow_nan=False,
        separators=(",", ":") if len(dashboard["news"]) > 3000 else (", ", ": "),
    )
    output_html = template.replace(MARKER, payload_json.replace("<", "\\u003c"))

    if template.count(MARKER) != 1 or "POPULATE_DATA_HERE" in template.replace(MARKER, ""):
        raise ValueError("Leftover placeholder in rendered output")

    output = Path(args.output) if args.output else root / "outputs" / f"portfolio_monitor_{date.today():%Y%m%d}.html"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(output_html, encoding="utf-8")
    print(f"Rendered: {output}")


if __name__ == "__main__":
    main()
