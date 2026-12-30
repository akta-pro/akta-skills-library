#!/usr/bin/env python3
import json,sys
from pathlib import Path
from graph_rules import norm, amount, domain, source_url, logo_url, eligible, company_events, derive

def read(path): return json.loads(Path(path).read_text())
def fail(msg): raise SystemExit(msg)
def main():
    if len(sys.argv)!=4: fail('usage: synthesize_edges.py company_enrichment.json investor_enrichment.json graph_data.json')
    cdoc=read(sys.argv[1]); idoc=read(sys.argv[2]); cs=cdoc['startups']; selected=cdoc['selected_company_uuids']
    if not selected or len(selected)>20 or len(set(selected))!=len(selected) or set(selected)!={c['uuid'] for c in cs} or len(cs)!=len(selected): fail('All selected companies must be staged exactly once (max 20)')
    if any(c.get('retrieval_status')!='complete' or not isinstance(c.get('funding_rounds'),list) or not isinstance(c.get('mna_and_investment'),list) for c in cs): fail('Incomplete company enrichment; resume retrieval before rendering')
    if any(str(c.get('company_type','')).casefold()!='private' for c in cs): fail('Company is not confirmed private')
    for c in cs:
        if not c.get('name') or not c.get('uuid'): fail('Missing company identity')
    universe=derive(cs); expected={x['key']:x for x in universe['selected']}; raw=idoc['investors']; received={i['key']:i for i in raw}
    if set(received)!=set(expected) or len(received)!=len(raw): fail('Investor enrichment coverage mismatch; enrich every selected investor')
    for key,i in received.items():
        status=i.get('retrieval_status')
        if status not in ('complete','unresolved','unavailable'): fail('Unfinished investor enrichment: '+key)
        if status=='complete' and (not i.get('uuid') or not isinstance(i.get('portfolio_investments'),list) or not isinstance(i.get('mna_and_investment'),list)): fail('Missing investor enrichment fields: '+key)
        if status=='unresolved' and i.get('uuid'): fail('Resolved UUID cannot be marked unresolved: '+key)
        if status!='complete' and not i.get('error'): fail('Missing explanation for unavailable investor: '+key)
    inv_nodes=[]; by_key={}; by_uuid={}; by_name={}; profile_by_id={}
    for key,g in expected.items():
        i=received[key];uid=i.get('uuid'); name=i.get('name') or g['name']; k=uid or key
        if k in by_uuid:
            node=by_uuid[k]
        else:
            node={'id':f'inv-{len(inv_nodes)+1}','name':name,'uuid':uid,'domain':domain(i.get('domain') or i.get('website')),'website':i.get('website') or i.get('domain'),'logo_url':logo_url(i),**{f:i.get(f) for f in ('type','hq','founded','focus','stage','aum')},'dataAvailable':i['retrieval_status']=='complete','investmentCount':0}
            inv_nodes.append(node);by_uuid[k]=node;profile_by_id[node['id']]=[]
        by_key[key]=node;profile_by_id[node['id']].append(i)
        for alias in [g['name'],name,*g['aliases']]: by_name.setdefault(norm(alias),set()).add(node['id'])
    startup_nodes=[]; company_by_uuid={}; company_by_name={}
    for c in cs:
        eligible_amounts=[amount(r.get('amount_m')) for r in c['funding_rounds'] if eligible(r,funding=True)];largest=max((x for x in eligible_amounts if x is not None),default=None)
        total=amount(c.get('total_funding_m'));typ=c.get('type') if c.get('type') in ('hardware','software','other') else 'other'
        node={'id':f'st-{len(startup_nodes)+1}','name':c['name'],'uuid':c['uuid'],'domain':domain(c.get('domain') or c.get('website')),'website':c.get('website') or c.get('domain'),'logo_url':logo_url(c),'type':typ,'funding':total if total is not None else largest,'fundingBasis':'total' if total is not None else 'largest_round','stage':c.get('latest_stage'),**{f:c.get(f) for f in ('hq','founded','employees','productCategory','status','model','description')}}
        startup_nodes.append(node);company_by_uuid[c['uuid']]=node;company_by_name.setdefault(norm(c['name']),[]).append(node)
    edges={}
    def record(iid,sid,r,side):
        k=(iid,sid);e=edges.setdefault(k,{'investor_id':iid,'startup_id':sid,'confidence':'MEDIUM','events':[],'sides':set()});e['sides'].add(side)
        event={'round':r.get('round') or r.get('deal_type'),'amount':amount(r.get('amount_m')),'date':r.get('date'),'source_url':source_url(r.get('source_url') or r.get('url')),'evidence_id':r.get('evidence_id'),'side':side,'event_kind':r.get('event_kind')}
        if event not in e['events']:e['events'].append(event)
    for c in cs:
        for name,uid,r in company_events(c):
            node=by_key.get('uuid:'+uid) if uid else None
            if not node and uid: node=by_uuid.get(uid)
            if not node and not uid:
                ids=by_name.get(norm(name),set());node=next((n for n in inv_nodes if len(ids)==1 and n['id'] in ids),None)
            if node:record(node['id'],company_by_uuid[c['uuid']]['id'],r,'company')
    # Explicit investor-side transactions may corroborate or add a link between
    # already selected entities. They never create extra unqualified nodes.
    for iid,profiles in profile_by_id.items():
        for i in profiles:
            if i.get('retrieval_status')!='complete':continue
            records=[(r,'portfolio') for r in (i.get('portfolio_investments') or [])]+[(r,'transaction') for r in (i.get('mna_and_investment') or [])]
            for r,kind in records:
                if not eligible(r) or r.get('direction')=='incoming' or (kind=='transaction' and r.get('direction')!='outgoing'):continue
                target=company_by_uuid.get(r.get('company_uuid'))
                if not target and not r.get('company_uuid'):
                    matches=company_by_name.get(norm(r.get('company_name')),[]);target=matches[0] if len(matches)==1 else None
                if target:record(iid,target['id'],{**r,'event_kind':'investor_transaction'},'investor')
    final=[]; amounts=[]
    for e in edges.values():
        events=e['events']; representative=max(events,key=lambda r:(r.get('date') or '',r['side']=='company',r.get('amount') or 0));amounts.extend(r['amount'] for r in events if r['amount'] is not None and r['side']=='company' and r['event_kind']=='funding_round')
        final.append({'investor_id':e['investor_id'],'startup_id':e['startup_id'],'confidence':'HIGH' if len(e['sides'])==2 else 'MEDIUM',**{f:representative[f] for f in ('round','amount','date','source_url')},'events':events})
    linked_i={e['investor_id'] for e in final};linked_c={e['startup_id'] for e in final};dropped_c=[n['name'] for n in startup_nodes if n['id'] not in linked_c];inv_nodes=[i for i in inv_nodes if i['id'] in linked_i];startup_nodes=[c for c in startup_nodes if c['id'] in linked_c]
    for i in inv_nodes:i['investmentCount']=sum(e['investor_id']==i['id'] for e in final)
    inv_nodes.sort(key=lambda x:(-x['investmentCount'],x['name'].casefold()));reason=[]
    if len(startup_nodes)<15:reason.append(f'{len(startup_nodes)} companies have eligible links')
    if len(inv_nodes)<20:reason.append(f'{len(inv_nodes)} investors have eligible links')
    gaps=[i.get('name') or expected[k]['name'] for k,i in received.items() if i['retrieval_status']!='complete']
    data={'meta':{'industry':cdoc['industry'],'count_exception_reason':'; '.join(reason) or None,'companies_staged':len(cs),'investors_selected':len(expected),'investors_staged':len(raw),'threshold_used':universe['threshold_used'],'dropped_zero_edge_companies':dropped_c,'unavailable_investor_profiles':gaps},'investors':inv_nodes,'startups':startup_nodes,'investments':final,'largest_disclosed_round_m':max(amounts,default=None)}
    Path(sys.argv[3]).write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False));print(f'Built {len(inv_nodes)} investors / {len(startup_nodes)} companies / {len(final)} relationships; profile gaps: {gaps}')
if __name__=='__main__':main()
