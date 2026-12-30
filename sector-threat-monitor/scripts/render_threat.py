#!/usr/bin/env python3
"""Render the sector-threat dashboard deterministically from the fixed template."""
import argparse
import html
import json
import os
import re
from pathlib import Path


def safe_sector_title(value):
    value = re.sub(r"\s+", " ", str(value or "Sector")).strip()
    return value or "Sector"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=".", help="skill/run working directory")
    ap.add_argument("--output", required=True, help="output HTML path")
    args = ap.parse_args()

    root = Path(args.dir).resolve()
    template_path = Path(__file__).resolve().parent.parent / "assets" / "sector_threat.html"
    data_path = root / "data" / "dashboard_data.json"
    out_path = Path(args.output)
    if not out_path.is_absolute():
        out_path = root / out_path

    if not template_path.exists():
        raise SystemExit(f"missing template: {template_path}")
    if not data_path.exists():
        raise SystemExit(f"missing dashboard data: {data_path}")

    data = json.loads(data_path.read_text(encoding="utf-8"))
    template = template_path.read_text(encoding="utf-8")
    if str(data.get("meta", {}).get("language", "English")).lower() != "english":
        localized = root / "localized_template.html"
        if not localized.exists():
            raise SystemExit("explicit non-English output requires localized_template.html (text-only copy of bundled template)")
        template_local = localized.read_text(encoding="utf-8")
        if re.findall(r'<style[^>]*>[\s\S]*?</style>', template_local) != re.findall(r'<style[^>]*>[\s\S]*?</style>', template):
            raise SystemExit("localized template must preserve original CSS")
        template = template_local
        translations_file = root / "translations.json"
        if not translations_file.exists():
            raise SystemExit("explicit non-English output requires translations.json for generated prose")
        translations = json.loads(translations_file.read_text(encoding="utf-8"))
        # Only deterministic display strings, never IDs, keys, URLs or counts.
        locations = [(data["meta"], "breakdown_insight"), (data["meta"], "window_label")]
        locations += [(s, "date_display") for s in data["signals"]]
        locations += [(c, "label") for c in data["categories"]]
        for t in data["top_companies"]:
            locations += [(t, "badge"), (t, "foot")] + [(b, "text") for b in t["bullets"]]
        for w in data["escalation_watchlist"]:
            locations += [(w, "badge"), (w, "reason"), (w, "date_range")]
        for obj,key in locations:
            value = obj.get(key, "")
            if value:
                translated = translations.get(value)
                if not isinstance(translated, str) or not translated.strip():
                    raise SystemExit("missing generated-string translation: " + value[:150])
                obj[key] = translated
    sector = safe_sector_title((data.get("meta") or {}).get("sector"))

    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    payload = payload.replace("</", "<\\/")

    if template.count("[SECTOR]") != 1:
        raise SystemExit("template must contain exactly one [SECTOR] placeholder")
    if template.count("__DASHBOARD_DATA__") != 1:
        raise SystemExit("template must contain exactly one __DASHBOARD_DATA__ placeholder")

    rendered = template.replace("[SECTOR]", html.escape(sector)).replace("__DASHBOARD_DATA__", payload)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered, encoding="utf-8")
    print(str(out_path))


if __name__ == "__main__":
    main()
