#!/usr/bin/env python3
"""One command: build -> render -> verify -> deliver. Exit 0 only if verification passed.
Usage: python3 scripts/run_pipeline.py --dir . [--deliver /mnt/user-data/outputs]"""
import argparse, datetime, json, re, shutil, subprocess, sys
from pathlib import Path


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    sys.stdout.write(r.stdout)
    if r.returncode:
        sys.stderr.write(r.stderr)
        sys.exit(r.returncode)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=".")
    ap.add_argument("--deliver", default="/mnt/user-data/outputs")
    ap.add_argument("--partial", action="store_true")
    a = ap.parse_args()
    root, here = Path(a.dir).resolve(), Path(__file__).resolve().parent
    c = json.loads((root / "raw" / "company.json").read_text())
    slug = re.sub(r"[^a-z0-9]+", "_", (c.get("name") or "company").lower()).strip("_") or "company"
    out = root / "outputs" / f"{slug}_company_brief_{datetime.date.today():%Y%m%d}{'_partial' if a.partial else ''}.html"
    run([sys.executable, str(here / "build_brief.py"), "--dir", str(root)]+(["--partial"] if a.partial else []))
    run([sys.executable, str(here / "render_brief.py"), "--dir", str(root), "--output", str(out)])
    run(["node", str(here / "verify_brief.js"), str(out)])
    if a.deliver:
        Path(a.deliver).mkdir(parents=True, exist_ok=True)
        shutil.copy(out, Path(a.deliver) / out.name)
        print("DELIVERED", Path(a.deliver) / out.name)


if __name__ == "__main__":
    main()
