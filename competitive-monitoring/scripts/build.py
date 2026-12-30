#!/usr/bin/env python3
"""Incremental page ledger, deterministic dashboard renderer, offline verifier."""
import argparse, datetime as dt, json, pathlib, re, sys, unicodedata
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode
from collections import Counter

CATEGORIES=['Product','Partnership','Capital/M&A','Legal/Risk','Leadership','Other']
SOURCE_TYPES={'linkedin_company','linkedin_post','news_article','company_announcement','press_release'}
ACCESS={'verified','unavailable','login_required','not_checked'}
ROOT=pathlib.Path(__file__).resolve().parents[1]
def fail(msg): raise ValueError(msg)
def load(p): return json.loads(p.read_text(encoding='utf-8'))
def date(s): return dt.date.fromisoformat(str(s)[:10])
def text(s): return str(s or '').strip()
def integer(x, name, lo=0):
    if type(x) is not int or x<lo: fail(f'{name}: expected integer >= {lo}')
    return x
def url(s):
    try:
        p=urlsplit(text(s)); return text(s) if p.scheme in ('http','https') and p.netloc else ''
    except ValueError: return ''
def is_linkedin(s):
    host=(urlsplit(text(s)).hostname or '').lower()
    return host=='linkedin.com' or host.endswith('.linkedin.com') or host=='lnkd.in' or host.endswith('.lnkd.in')
def validate_source(s):
    if not url(s.get('url')) or not text(s.get('publisher')) or s.get('source_type') not in SOURCE_TYPES or s.get('access_status') not in ACCESS: fail('invalid source URL, publisher, source_type or access_status')
    if is_linkedin(s['url']) != s['source_type'].startswith('linkedin'): fail('LinkedIn source URL/type mismatch')
def validate_analysis(r, primary, general=False):
    ident=r.get('id') or r.get('key') or r.get('headline')
    if r.get('impact') not in ('hi','md','lo') or not text(r.get('impact_reason')): fail(f'{ident}: required impact or rationale missing')
    if (general or not primary) and not text(r.get('lens')): fail(f'{ident}: required competitive lens missing')
    sb=r.get('sentiment_basis')
    if sb=='unavailable':
        if r.get('sentiment') or not text(r.get('sentiment_reason')): fail(f'{ident}: missing sentiment requires documented reason')
    elif sb not in ('akta','assessment') or r.get('sentiment') not in ('Positive','Neutral','Negative'): fail(f'{ident}: invalid sentiment/provenance')
    if r.get('source')=='news' and sb=='assessment': fail(f'{ident}: news sentiment must be API-derived or documented unavailable')
    if r.get('source')=='social' and sb=='akta': fail(f'{ident}: social sentiment cannot be represented as API news sentiment')
def urlkey(s):
    p=urlsplit(s); q=urlencode(sorted((k,v) for k,v in parse_qsl(p.query,keep_blank_values=True) if not k.lower().startswith('utm_') and k.lower() not in ('fbclid','gclid','ref')))
    return urlunsplit((p.scheme.lower(),p.netloc.lower(),p.path.rstrip('/'),q,''))
def titlekey(s): return re.sub(r'[^\w]+',' ',unicodedata.normalize('NFKC',s).casefold()).strip()
def slice_dates(a,b,n):
    while a<=b:
        e=min(b,a+dt.timedelta(days=n-1)); yield str(a),str(e); a=e+dt.timedelta(days=1)
def cfg(path):
    d=load(path/'run.json'); d={**dict(news_page_size=25,slice_days=30,news_cap_per_slice=None,social_limit=15,social_threshold=5,social_mode='fallback',category_codes=[]),**d}
    if d.get('mode') not in ('focal','general'): fail('mode must be focal or general')
    if d.get('perspective_confirmed') is not True or d.get('perspective_basis') not in ('explicit_prompt','user_confirmation','existing_dashboard_revision'): fail('confirm primary company or explicit general landscape before retrieval')
    if date(d['start'])>date(d['end']): fail('start after end')
    for field in ('start','end'):
        if str(date(d[field]))!=d[field]: fail(f'{field} must be ISO date')
    for field in ('news_page_size','slice_days','social_limit','social_threshold'): integer(d[field],field,1)
    if d['news_page_size']>1000: fail('news page size > API maximum')
    if d['news_cap_per_slice'] is not None: integer(d['news_cap_per_slice'],'news cap',1)
    if d['social_mode'] not in ('fallback','all','off'): fail('invalid social mode')
    keys=set(); uuids=set()
    if not d.get('companies'): fail('provide requested companies')
    for c in d['companies']:
        k=c['key'];
        if not re.fullmatch(r'[a-z0-9-]+',k) or k in keys: fail(f'invalid/duplicate company key: {k}')
        keys.add(k)
        if not text(c.get('name')) or not text(c.get('query')): fail(f'{k}: missing company name/query')
        if c.get('status') not in ('resolved','unresolved'): fail(f'{k}: missing identity status')
        if c['status']=='resolved':
            if not text(c.get('uuid')) or c['uuid'] in uuids: fail(f'{k}: missing/duplicate resolved UUID')
            uuids.add(c['uuid'])
            if c.get('profile_status') not in ('complete','unavailable','error'): fail(f'{k}: record profile retrieval status')
            if c['profile_status']!='complete' and not text(c.get('reason')): fail(f'{k}: record profile failure reason')
        elif not text(c.get('reason')): fail(f'{k}: unresolved reason required')
    if d['mode']=='focal' and d.get('primary_key') not in keys: fail('primary company must be included')
    if d['mode']=='general' and d.get('primary_key'): fail('general mode cannot have primary company')
    return d

def ledger(path,d):
    pages={}; companies={c['key']:c for c in d['companies']}; slices=set(slice_dates(date(d['start']),date(d['end']),d['slice_days']))
    for f in sorted((path/'pages').glob('*.json')):
        p=load(f); k=p['company_key']; s=p['source']; o=integer(p['offset'],'offset'); lim=integer(p['limit'],'limit',1)
        if k not in companies or companies[k]['status']!='resolved' or s not in ('news','social'): fail(f'{f.name}: bad company/source')
        a,b=(p.get('start'),p.get('end')) if s=='news' else (None,None)
        if s=='news' and ((a,b) not in slices or lim>d['news_page_size']): fail(f'{f.name}: unexpected slice/limit')
        if s=='social' and lim>min(200,d['social_limit']): fail(f'{f.name}: social limit too large')
        key=(k,s,a,b,o)
        if key in pages: fail(f'duplicate page {key}')
        if p.get('status')=='ok':
            rows=p.get('records'); n=integer(p['returned_count'],'returned_count')
            if not isinstance(rows,list) or len(rows)!=n or n>lim: fail(f'{f.name}: incomplete transfer: returned_count differs from records or exceeds limit')
            if 'total_count' in p:
                total=integer(p['total_count'],'total_count')
                if total<o+n or (n==0 and total>o): fail(f'{f.name}: inconsistent total_count')
            for r in rows:
                if not isinstance(r,dict) or type(r.get('relevant')) is not bool: fail(f'{f.name}: each record needs relevance decision')
                if not r['relevant'] and not text(r.get('exclude_reason')): fail(f'{f.name}: excluded row needs reason')
                if r['relevant'] and (not text(r.get('id')) or not text(r.get('headline')) or not text(r.get('summary')) or r.get('category') not in CATEGORIES): fail(f'{f.name}: retained row missing required normalized fields')
        elif p.get('status')=='error':
            if not text(p.get('reason')) or p.get('records') or p.get('returned_count'): fail(f'{f.name}: invalid error page')
        else: fail(f'{f.name}: bad page status')
        pages[key]=p
    return pages

def scan(path,d):
    pages=ledger(path,d); used=set(); pending=[]; gaps=[]; caps=[]; allrows=[]; totals=Counter(); exclusions=Counter(); kept=[]; aliases={}; groups={}
    def walk(c,s,a=None,b=None):
        k=c['key']; offset=0; cap=d['news_cap_per_slice'] if s=='news' else d['social_limit']; size=d['news_page_size'] if s=='news' else min(200,d['social_limit']); rows=[]
        while True:
            if cap is not None and offset>=cap:
                if s=='news': caps.append(f'{c["name"]}: {a} to {b}')
                return rows,True
            lim=min(size,cap-offset) if cap is not None else size
            key=(k,s,a,b,offset); p=pages.get(key)
            if p is None:
                args={'primary_company':c['uuid'],'start_date':a,'end_date':b,'limit':lim,'offset':offset,'full_enrichment':False,'group_articles':False} if s=='news' else {'company':c['uuid'],'limit':lim,'offset':offset}
                if s=='news' and d['category_codes']: args['type_codes']=d['category_codes']
                pending.append({'tool':'news_signals' if s=='news' else 'social_posts','company_key':k,'source':s,'start':a,'end':b,'offset':offset,'arguments':args}); return rows,False
            used.add(key)
            if p['limit']>lim: fail(f'{key}: requested limit exceeds configured boundary')
            if p['status']=='error': gaps.append(f'{c["name"]} {s}: {text(p["reason"])}'+(f' ({a} to {b})' if a else '')); return rows,True
            n=p['returned_count']; totals[s]+=n; rows.extend((c,s,r,a,b) for r in p['records']); offset+=n
            total=p.get('total_count')
            if total is not None and offset>=total: return rows,True
            if n==0 or (n<p['limit'] and total is None): return rows,True
    def normalize(rows):
        out=[]
        for c,s,r,a,b in rows:
            if not r['relevant']: exclusions['irrelevant']+=1; continue
            try: day=str(date(r.get('date')))
            except (ValueError,TypeError): exclusions['missing_date']+=1; continue
            if not d['start']<=day<=d['end'] or (s=='news' and not a<=day<=b): exclusions['outside_window']+=1; continue
            if s=='social' and text(r.get('platform')).lower()!='linkedin': exclusions['unverified_platform']+=1; continue
            headline=text(r['headline']); summary=text(r['summary']); rid=text(r['id']); sourceurl=url(r.get('url')); original=text(r.get('title')); event=text(r.get('event_key')).casefold(); k=c['key']
            if len(headline)>240: fail(f'{k}:{rid} headline too long; use concise English headline')
            if '\n' in headline or not headline: fail(f'{k}:{rid} headline must be one line')
            source={'url':sourceurl,'publisher': 'LinkedIn - company post' if s=='social' else text(r.get('publisher')),'title':original,'date':day,'source':s,'source_type':r.get('source_type'),'access_status':r.get('access_status')}
            validate_source(source)
            if s=='social' and source['source_type']!='linkedin_company': fail(f'{k}:{rid}: social fallback must be a verified company LinkedIn post')
            for extra in r.get('supporting_sources',[]): validate_source(extra)
            validate_analysis({**r,'source':s},k==d.get('primary_key'),d['mode']=='general')
            if r.get('sentiment_basis')=='unavailable': gaps.append(f'{k}:{rid}: sentiment unavailable: {r["sentiment_reason"]}')
            rec={'key':f'{k}:{s}:{rid}','company_key':k,'company':c['name'],'date':day,'headline':headline,'summary':summary,'category':r['category'],'source':s,'sources':[source]+r.get('supporting_sources',[]),'source_type':source['source_type'],'sentiment':text(r.get('sentiment')).title(),'sentiment_basis':r.get('sentiment_basis'),'sentiment_reason':text(r.get('sentiment_reason')),'impact':r['impact'],'impact_reason':text(r.get('impact_reason')),'lens':text(r.get('lens'))}
            dedup=[(k,'id',s+':'+rid)]
            if event: dedup.append((k,'event',event))
            if sourceurl: dedup.append((k,'url',urlkey(sourceurl)))
            if original and len(titlekey(original))>12: dedup.append((k,'title',titlekey(original)))
            matches={groups[t]['key']:groups[t] for t in dedup if t in groups}
            if matches:
                # If an exact record bridges two clusters, consolidate both.
                base=next(iter(matches.values())); oldkeys=set(matches)-{base['key']}
                for m in list(matches.values()):
                    if m is base: continue
                    for src in m['sources']:
                        if src not in base['sources']: base['sources'].append(src)
                    for t,v in list(groups.items()):
                        if v is m: groups[t]=base
                    for old, target in list(aliases.items()):
                        if target==m['key']: aliases[old]=base['key']
                    if m in kept: kept.remove(m); exclusions['duplicate']+=1
                for supporting in rec['sources']:
                    if supporting not in base['sources']: base['sources'].append(supporting)
                for t in dedup: groups[t]=base
                aliases[rec['key']]=base['key']; exclusions['duplicate']+=1
            else:
                for t in dedup: groups[t]=rec
                kept.append(rec); out.append(rec); aliases[rec['key']]=rec['key']
        return out
    for c in d['companies']:
        if c['status']!='resolved': gaps.append(f'{c["name"]}: {c["reason"]}'); continue
        if c['profile_status']!='complete': gaps.append(f'{c["name"]} profile: {c["reason"]}')
        news=[]; done=True
        for a,b in slice_dates(date(d['start']),date(d['end']),d['slice_days']):
            r,ok=walk(c,'news',a,b); news.extend(r); done &=ok
        normalize(news)
        count=sum(r['company_key']==c['key'] and r['source']=='news' for r in kept)
        if done and (d['social_mode']=='all' or (d['social_mode']=='fallback' and count<d['social_threshold'])):
            social,_=walk(c,'social'); normalize(social)
    orphan=set(pages)-used
    if orphan: fail(f'unexpected/unreachable pages: {sorted(orphan,key=str)[:3]}')
    if sum(totals.values())!=len(kept)+sum(exclusions.values()): fail('record reconciliation failed')
    kept.sort(key=lambda r:(r['date'],r['key']),reverse=True)
    return dict(pending=pending,gaps=gaps,caps=caps,signals=kept,totals=dict(totals),exclusions=dict(exclusions),aliases=aliases)

def data(path,d,s):
    focal=next((c['name'] for c in d['companies'] if c['key']==d.get('primary_key')),None)
    days=(date(d['end'])-date(d['start'])).days+1
    cats=dict(zip(CATEGORIES,['product','partnership','capital','legal','leadership','other']))
    companies=[]; profiles=[]; news=[]
    names={c['key']:c['name'] for c in d['companies']}
    order=sorted(d['companies'],key=lambda c:c['key']!=d.get('primary_key'))
    for c in order:
        p=c.get('profile',{}); p=p if isinstance(p,dict) else {}
        def val(*keys):
            return next((text(p[k]) for k in keys if isinstance(p.get(k),(str,int,float)) and text(p[k])), '')
        def tags(*keys):
            return next(([text(v) for v in p[k] if isinstance(v,(str,int,float)) and text(v)] for k in keys if isinstance(p.get(k),list)),[])
        domain=val('domain') or text(c.get('query'))
        if '://' in domain: domain=urlsplit(domain).netloc
        if '.' not in domain or ' ' in domain: domain=''
        logo=url(val('logo','logo_url')); description=val('description','description_short','overview'); primary=c['key']==d.get('primary_key')
        n=sum(r['company_key']==c['key'] for r in s['signals']); company=dict(name=c['name'],domain=domain,industry=val('industry'),founded_year=val('founded_year','founded'),headcount_range=val('headcount_range','headcount'),hq=val('hq','headquarters'),description_short=description,description=description,ownership_category=val('ownership_category'),logo=logo,logoFallback='',primary=primary,news_count=n,status=val('status') or ('Unresolved' if c['status']=='unresolved' else ''))
        companies.append(company); profiles.append({**company,'type':val('type','company_type'),'founded':company['founded_year'],'headcount':company['headcount_range'],'offering':val('offering'),'gtm':tags('gtm','go_to_market'),'revenue':tags('revenue','revenue_model')})
    for r in s['signals']:
        src=r['sources'][0];news.append(dict(id=r['key'],co=r['company'],date=r['date'],title=r['headline'],original_title=src['title'],summary=r['summary'],url=src['url'],publisher=src['publisher'],category=cats[r['category']],sentiment=r.get('sentiment',''),sentiment_basis=r.get('sentiment_basis'),sentiment_reason=r.get('sentiment_reason',''),impact=r.get('impact',''),impact_reason=r.get('impact_reason',''),source_type=src.get('source_type'),lens=r.get('lens','') if r['company']!=focal else '',themes=[],source=r['source'],sources=r['sources']))
    known={r['id']:r for r in news}
    def evidence(ids):
        if not isinstance(ids,list): fail('evidence must be an array')
        out=list(dict.fromkeys(s['aliases'].get(x,x) for x in ids))
        if not out or not set(out)<=set(known): fail('insight must reference retained evidence')
        return out
    synthesis={};f=path/'insights.json'
    if f.exists():
        synthesis=load(f)
        if not isinstance(synthesis,dict): fail('insights.json must be an object matching the template sections')
    themes=[]; vulnerabilities=[]; actions=[]; watchlist=[]
    for i,t in enumerate(synthesis.get('themes',[])):
        ids=evidence(t['evidence']); tid='theme-'+str(i+1)
        if not text(t.get('title')) or not text(t.get('desc')): fail('theme text missing')
        counts=Counter(known[x]['co'] for x in ids)
        themes.append(dict(id=tid,title=text(t['title']),desc=text(t['desc']),count=len(ids),article_ids=ids,src_ids=ids,leaders=[{'n':k,'v':v} for k,v in counts.most_common()]))
        for x in ids: known[x]['themes'].append(tid)
    for v in synthesis.get('vulnerabilities',[]):
        ids=evidence(v['evidence']); co=text(v.get('co'))
        if co not in names.values() or co==focal or not all(text(v.get(k)) for k in ('vulnerability','signal','opening')): fail('invalid vulnerability')
        vulnerabilities.append({k:text(v[k]) for k in ('co','vulnerability','signal','opening')}|{'evidence':ids})
    for a in synthesis.get('actions',[]):
        ids=evidence(a['evidence'])
        if not text(a.get('title')) or not text(a.get('rationale')): fail('action text missing')
        actions.append(dict(title=text(a['title']),rationale=text(a['rationale']),triggers=[known[x]['co']+': '+known[x]['title'] for x in ids],evidence=ids))
    for w in synthesis.get('watchlist',[]):
        ids=evidence(w['evidence']);co=text(w.get('co'))
        if co not in names.values() or not text(w.get('q')) or not text(w.get('desc')) or w.get('imp') not in ('hi','md'): fail('invalid watch item')
        watchlist.append({k:text(w.get(k)) for k in ('q','desc','co','imp','theme')}|{'evidence':ids})
    activity={c['name']:[0]*((days+6)//7) for c in companies}
    heatmap={c['name']:dict(co=c['name'],**{k:0 for k in cats.values()}) for c in companies}
    for r in news:
        activity[r['co']][(date(r['date'])-date(d['start'])).days//7]+=1
        heatmap[r['co']][r['category']]+=1
    coverage=dict(news_page_size=d['news_page_size'],slice_days=d['slice_days'],news_cap_per_slice=d['news_cap_per_slice'],social_limit=d['social_limit'],social_threshold=d['social_threshold'],social_mode=d['social_mode'],retrieved=s['totals'],excluded=s['exclusions'],gaps=s['gaps']+([f'{len(s["pending"])} outstanding retrieval requests'] if s['pending'] else []),cap_slices=len(s['caps']))
    return dict(meta=dict(primary=focal,start=d['start'],end=d['end'],window_days=days,window=f'{days}-day window',competitors=[c['name'] for c in companies if not c['primary']],source='akta.pro',loaded_news=len(news),coverage=coverage),companies=companies,news=news,activity=activity,heatmap=list(heatmap.values()),themes=themes,vulnerabilities=vulnerabilities,actions=actions,watchlist=watchlist,profiles=profiles)

def render(d):
    payload=json.dumps(d,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    template=(ROOT/'assets/dashboard.html').read_text(encoding='utf-8'); token='__DASHBOARD_JSON__'
    if template.count(token)!=1 or template.count('__CHART_FALLBACK__')!=1: fail('template placeholder invalid')
    fallback=(ROOT/'assets/chart-fallback.js').read_text(encoding='utf-8')
    return template.replace('__CHART_FALLBACK__',fallback).replace(token,payload)

def verify(out):
    h=out.read_text(encoding='utf-8'); m=re.search(r'^const DATA=(.*);$',h,re.M)
    if not m: fail('embedded JSON missing')
    d=json.loads(m.group(1));keys=[r['id'] for r in d['news']]; names={c['name'] for c in d['companies']}; m=d['meta']; cov=m['coverage']
    if len(keys)!=len(set(keys)) or any(r['co'] not in names or r['category'] not in ('product','partnership','capital','legal','leadership','other') or not m['start']<=r['date']<=m['end'] for r in d['news']): fail('embedded signals invalid')
    for r in d['news']:
        validate_analysis(r,r['co']==m.get('primary'),not m.get('primary'))
        if not r.get('sources'): fail(f'{r["id"]}: missing evidence sources')
        for source in r['sources']: validate_source(source)
        if r.get('source_type')!=r['sources'][0]['source_type']: fail(f'{r["id"]}: primary source type mismatch')
        if r.get('sentiment_basis')=='unavailable' and not cov.get('gaps'): fail('missing sentiment gap disclosure')
    if not cov.get('historical_snapshot') and sum(cov['retrieved'].values())!=len(keys)+sum(cov['excluded'].values()): fail('embedded counts fail reconciliation')
    if sum(map(sum,d['activity'].values()))!=len(keys) or sum(sum(v for k,v in r.items() if k!='co') for r in d['heatmap'])!=len(keys): fail('chart totals mismatch')
    tabs=re.findall(r'<button class="tab(?: active)?" data-page="([^"]+)"',h)
    if tabs!=['moves','insights','signals','methodology']: fail('original navigation contract violated')
    if not all(x in h for x in ('id="range"','id="tickrow"','id="movesGrid"','id="themeGrid"','id="vulnTable"','id="actionTable"','id="watchCards"','id="watchlist"','id="activityChart"','id="heatmap"','id="signalGrid"','id="profiles"','id="modal"','id="coverageCards"',"type:'line'")) or 'id="sentimentChart"' in h: fail('original layout/chart contract violated')
    if 'Not rated' in h: fail('unrated placeholder not permitted')
    if '__DASHBOARD_JSON__' in h or '__CHART_FALLBACK__' in h: fail('unresolved template placeholder')
    print(f'PASS: {len(keys)} signals, {len(names)} companies, {m["window_days"]} days; {len(cov.get("gaps",[]))} coverage gaps; original four-tab layout')

def main():
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest='command',required=True); n=sub.add_parser('next'); n.add_argument('run',type=pathlib.Path); b=sub.add_parser('build'); b.add_argument('run',type=pathlib.Path); b.add_argument('output',type=pathlib.Path); b.add_argument('--allow-partial',action='store_true'); v=sub.add_parser('verify'); v.add_argument('output',type=pathlib.Path); a=p.parse_args()
    if a.command=='verify': verify(a.output); return
    d=cfg(a.run); s=scan(a.run,d)
    if a.command=='next': print(json.dumps({k:s[k] for k in ('pending','gaps','caps','totals','exclusions')},ensure_ascii=False,indent=2)); return
    if (s['pending'] or s['gaps']) and not a.allow_partial: fail(f'coverage incomplete: {len(s["pending"])} pending, {len(s["gaps"])} recorded gaps; resolve or explicitly allow partial')
    a.output.parent.mkdir(parents=True,exist_ok=True); a.output.write_text(render(data(a.run,d,s)),encoding='utf-8'); verify(a.output)
if __name__=='__main__':
    try: main()
    except (ValueError,KeyError,TypeError,OSError) as e: print(f'ERROR: {e}',file=sys.stderr); sys.exit(1)
