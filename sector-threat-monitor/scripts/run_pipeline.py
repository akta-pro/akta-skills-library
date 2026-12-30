#!/usr/bin/env python3
"""Build, render, verify and atomically publish an HTML checkpoint or final output."""
import argparse, datetime, json, re, shutil, subprocess, sys
from pathlib import Path

def run(cmd):
    subprocess.run(cmd, check=True)

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--dir',default='.');ap.add_argument('--checkpoint',action='store_true');ap.add_argument('--deliver',default=None);a=ap.parse_args()
    root=Path(a.dir).resolve();here=Path(__file__).resolve().parent
    cfg=json.loads((root/'threat.json').read_text());slug=re.sub(r'[^a-z0-9]+','_',cfg['sector'].lower()).strip('_') or 'sector'
    cmd=[sys.executable,str(here/'build_threat.py'),'--dir',str(root)]
    if a.checkpoint: cmd.append('--checkpoint')
    run(cmd)
    meta=json.loads((root/'data/dashboard_data.json').read_text())['meta']
    suffix='_partial' if meta['partial'] or a.checkpoint else ''
    out=root/'outputs'/f'sector_threat_{slug}_{datetime.date.today():%Y%m%d}{suffix}.html'
    temp=out.with_suffix('.tmp.html')
    try:
        run([sys.executable,str(here/'render_threat.py'),'--dir',str(root),'--output',str(temp)])
        run(['node',str(here/'verify.js'),str(temp)])
        temp.replace(out)
    finally:
        if temp.exists():temp.unlink()
    if a.deliver:
        dest=Path(a.deliver);dest.mkdir(parents=True,exist_ok=True);shutil.copy2(out,dest/out.name);print('DELIVERED',dest/out.name)
    else: print('DELIVERED',out)

if __name__=='__main__':main()
