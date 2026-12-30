#!/usr/bin/env python3
"""Inject data/dashboard_data.json and the vendored Chart.js into the fixed template."""
import argparse, html, json
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=".")
    ap.add_argument("--output", required=True)
    a = ap.parse_args()
    root = Path(a.dir).resolve()
    tpl = (Path(__file__).resolve().parent.parent / "assets" / "brief_template.html").read_text(encoding="utf-8")
    lib = (Path(__file__).resolve().parent.parent / "assets" / "vendor" / "chart.umd.js").read_text(encoding="utf-8")
    data = json.loads((root / "data" / "dashboard_data.json").read_text(encoding="utf-8"))
    for tok in ("__DATA__", "__CHARTJS__", "__TITLE__"):
        if tpl.count(tok) != 1:
            raise SystemExit(f"template must contain exactly one {tok}")
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/").replace("<!--", "<\\!--")
    out = (tpl.replace("__TITLE__", html.escape(data["meta"]["name"]))
              .replace("__CHARTJS__", lib.replace("</script", "<\\/script"))
              .replace("__DATA__", payload))
    p = Path(a.output)
    if not p.is_absolute():
        p = root / p
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(out, encoding="utf-8")
    print(p)


if __name__ == "__main__":
    main()
