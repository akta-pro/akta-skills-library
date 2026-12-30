#!/usr/bin/env python3
import json,sys,html,math
from pathlib import Path

def js(value):return json.dumps(value,ensure_ascii=False,allow_nan=False).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026').replace('\u2028','\\u2028').replace('\u2029','\\u2029')
def fmt(value):
    try:
        n=float(value)
        if not math.isfinite(n) or n<=0:return '—'
        return ('$'+f'{n/1000:.2f}'.rstrip('0').rstrip('.')+'B') if n>=1000 else ('$'+f'{n:.2f}'.rstrip('0').rstrip('.')+'M')
    except (TypeError,ValueError):return '—'
if len(sys.argv)!=4:raise SystemExit('usage: render_graph.py graph_data.json template.html output.html')
a,t,o=map(Path,sys.argv[1:]);data=json.loads(a.read_text());template=t.read_text();meta=data['meta'];r={'[[INDUSTRY_NAME]]':html.escape(meta['industry']),'[[N_STARTUPS]]':str(len(data['startups'])),'[[N_INVESTORS]]':str(len(data['investors'])),'[[LARGEST_ROUND]]':fmt(data.get('largest_disclosed_round_m')),'[[GRAPH_META_JSON]]':js(meta),'[[INVESTORS_JSON]]':js(data['investors']),'[[STARTUPS_JSON]]':js(data['startups']),'[[INVESTMENTS_JSON]]':js(data['investments'])}
for k,v in r.items():
    if k not in template:raise SystemExit('Missing template token: '+k)
    template=template.replace(k,v)
if '[[' in template:raise SystemExit('Unresolved template tokens')
o.parent.mkdir(parents=True,exist_ok=True);o.write_text(template);print(o)
