#!/usr/bin/env python3
import json,sys
from pathlib import Path
from graph_rules import derive
if len(sys.argv)!=3: raise SystemExit('usage: derive_investors.py company_enrichment.json investor_universe.json')
a=json.loads(Path(sys.argv[1]).read_text());cs=a['startups'];expected=a['selected_company_uuids'];
if not expected or len(set(expected))!=len(expected) or set(expected)!={c['uuid'] for c in cs} or len(cs)!=len(expected): raise SystemExit('Company enrichment is incomplete or duplicated')
if any(c.get('retrieval_status')!='complete' or not isinstance(c.get('funding_rounds'),list) or not isinstance(c.get('mna_and_investment'),list) for c in cs): raise SystemExit('Company funding or M&A data is not fully staged')
result=derive(cs);Path(sys.argv[2]).write_text(json.dumps(result,ensure_ascii=False,indent=2));print('Selected',len(result['selected']),'investors; threshold',result['threshold_used'])
