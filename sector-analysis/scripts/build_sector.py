#!/usr/bin/env python3
"""Build the fixed sector analysis dashboard from reconciled staged pages."""
import argparse, collections as C, datetime as D, json, re, sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT=Path(__file__).resolve().parents[1]
CATS={'product':'Product','partnership':'Partnership','capital':'Capital / M&A','legal':'Legal / Risk','leadership':'Leadership','operations':'Operations','other':'Other'}
SENT=('Positive','Neutral','Negative','Unrated')
REASONS={'restricted','rate_limit','source_error','transfer_limit'}

def require(ok,msg):
    if not ok: raise ValueError(msg)
def read(p): return json.loads(p.read_text(encoding='utf-8'))
def dump(p,x):
    p.parent.mkdir(parents=True,exist_ok=True); tmp=p.with_suffix(p.suffix+'.tmp'); tmp.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf-8');tmp.replace(p)
def integer(x,lo=0):return type(x) is int and x>=lo
def day(x):return D.date.fromisoformat(x)
def slices(a,b):
    while a<=b:
        z=min(a+D.timedelta(days=29),b);yield str(a),str(z);a=z+D.timedelta(days=1)
def unavailable(p):
    require(p.get('reason') in REASONS and integer(p.get('attempts'),1) and (p['attempts']>=2 or p['reason']=='restricted'),'unavailable data requires real retry/access status')
    return p['reason']
def url(v):
    try:return v if urlsplit(v or '').scheme in ('http','https') and urlsplit(v).netloc else ''
    except ValueError:return ''
def review_text(x,english):
    if english: require(not re.search(r'[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\u0400-\u04ff\u0600-\u06ff]',str(x or '')),'possible untranslated display text; review before building')
def records(p,limit,offset,source,a,b,english):
    r=p.get('records'); require(p.get('status')=='ok' and isinstance(r,list),'invalid page')
    require(p.get('offset')==offset and integer(p.get('limit'),1) and p['limit']<=limit,'invalid page limit/offset')
    require(integer(p.get('returned_count')) and p['returned_count']==len(r)<=p['limit'],'returned count does not match persisted records (possible transfer truncation)')
    for x in r:
        require(isinstance(x,dict) and str(x.get('id') or '').strip() and (x.get('original_title') or x.get('original_text')),'source identity/evidence missing')
        require(type(x.get('relevant')) is bool,'review all returned records, including exclusions')
        if not x['relevant']:continue
        require(x.get('date') and a<=str(day(x['date']))<=b,'relevant record outside requested dates')
        require(all(isinstance(x.get(k),str) and x[k].strip() for k in ('title','summary','event_key','theme')) and x.get('language_reviewed') is True,'normalized signal fields or language review missing')
        require(x.get('category') in CATS and x.get('sentiment') in SENT,'invalid category or native sentiment')
        if source=='LinkedIn':require(str(x.get('platform','')).lower()=='linkedin' and x.get('company_authored') is True and x['sentiment']=='Unrated','invalid LinkedIn attribution/sentiment')
        for k in ('title','summary','theme'):review_text(x[k],english)
    return r

def collect_news(folder,a,b,cap,english):
    out=[];issues=[];capped=0
    for start,end in slices(a,b):
        offset=0
        while True:
            f=folder/f'news_{start}_{offset}.json'
            if not f.exists():raise FileNotFoundError(str(f))
            p=read(f);require(p.get('start')==start and p.get('end')==end and p.get('offset')==offset,'page bounds mismatch')
            if p.get('status')=='unavailable':issues.append(unavailable(p));break
            rows=records(p,cap-offset,offset,'News',start,end,english);out+=rows;offset+=len(rows)
            total=p.get('total_available');more=p.get('has_more')
            require(total is None or integer(total),'invalid total_available');require(more is None or type(more) is bool,'invalid has_more')
            if total is not None:
                require(total>=offset and (more is None or more==(offset<total)),'upstream pagination mismatch')
            exhausted=(total is not None and offset==total) or more is False or (total is None and more is None and len(rows)<p['limit'])
            if exhausted:break
            if offset>=cap:capped+=1;break
            require(len(rows)>0,'empty page claims further records')
    return out,issues,capped

def unique_rows(rows):
    ids=set();events=set();out=[]
    for x in sorted(rows,key=lambda y:(y.get('date') or '',str(y['id'])),reverse=True):
        if not x['relevant'] or x['id'] in ids or x['event_key'] in events:continue
        ids.add(x['id']);events.add(x['event_key']);out.append(x)
    return out

def company_data(run,co,a,b,cap,social_cap,trigger,english):
    folder=run/'data'/co['id'];f=folder/'profile.json'
    if not f.exists():raise FileNotFoundError(str(f))
    p=read(f);issues=[]
    if p.get('status')=='unavailable':issues.append(unavailable(p));p={}
    else:require(p.get('status')=='ok','profile status missing')
    fields={k:str(p.get(k) or '').strip() for k in ('hq','founded','employees','segment','description','primary_model','value_chain','model_evidence','analysis')}
    if not fields['model_evidence']:fields['primary_model']=''
    mech=p.get('mechanisms',[]);require(isinstance(mech,list) and all(isinstance(x,str) for x in mech),'invalid revenue mechanisms')
    if not fields['model_evidence']:mech=[]
    for k in ('segment','description','primary_model','value_chain','model_evidence','analysis'):review_text(fields[k],english)
    for x in mech:review_text(x,english)
    raw,news_issues,capped=collect_news(folder,a,b,cap,english);issues+=news_issues
    news=unique_rows(raw);social=[];social_raw=[];triggered=len(news)<trigger
    if triggered:
        f=folder/'social.json'
        if not f.exists():raise FileNotFoundError(str(f))
        q=read(f)
        if q.get('status')=='unavailable':issues.append(unavailable(q))
        else:
            social_raw=records(q,social_cap,0,'LinkedIn',str(a),str(b),english)
            existing={x['event_key'] for x in news};social=[x for x in unique_rows(social_raw) if x['event_key'] not in existing]
    sigs=[]
    for kind,seq in [('News',news),('LinkedIn',social)]:
        for x in seq:
            sigs.append({'id':co['id']+':'+kind+':'+str(x['id']),'company_id':co['id'],'company_name':co['name'],'date':x['date'],'title':x['title'],'summary':x['summary'],'category':x['category'],'theme':x['theme'],'sentiment':x['sentiment'],'publisher':str(x.get('publisher') or ''),'source':kind,'url':url(x.get('url'))})
    sentiments=C.Counter(x['sentiment'] for x in news)
    return {'id':co['id'],'name':co['name'],'domain':co.get('domain',''),**fields,'mechanisms':mech,'news_count':len(news),'social_count':len(social),'signal_count':len(sigs),'sentiment':{k:sentiments[k] for k in SENT},'coverage':'partial' if issues else ('covered' if sigs else 'no relevant signals')},sigs,{'retrieved_news':len(raw),'retrieved_social':len(social_raw),'issues':issues,'capped_slices':capped,'social_triggered':int(triggered)}

def build(run,checkpoint=False):
    cfg=read(run/'run.json');a,b=day(cfg['start']),day(cfg['end']);require(a<=b,'invalid date range');days=(b-a).days+1
    cap=cfg.get('news_cap',250);sc=cfg.get('social_cap',15);trigger=cfg.get('social_trigger',5)
    require(integer(cap,1) and integer(sc,1) and sc<=200 and integer(trigger,1),'invalid retrieval boundaries')
    universe=cfg['companies'];require(isinstance(universe,list) and universe,'empty selected universe')
    require(len({c['id'] for c in universe})==len(universe) and len({c['uuid'] for c in universe})==len(universe),'duplicate company ID or UUID')
    english=cfg.get('language','English').lower()=='english';cos=[];sig=[];audit=[];missing=[]
    for co in universe:
        require(re.fullmatch(r'[a-z0-9][a-z0-9-]*',co['id']) and co.get('name') and co.get('uuid'),'invalid company identity')
        try:c,s,r=company_data(run,co,a,b,cap,sc,trigger,english)
        except FileNotFoundError as e:
            if not checkpoint:raise ValueError(f'Incomplete retrieval for {co["name"]}: {Path(str(e)).name}') from e
            missing.append(co['name']);continue
        cos.append(c);sig+=s;audit.append(r)
    require(cos,'no fully staged companies available')
    sig.sort(key=lambda x:(x['date'],x['id']),reverse=True)
    news=[s for s in sig if s['source']=='News'];soc=[s for s in sig if s['source']=='LinkedIn'];sent=C.Counter(s['sentiment'] for s in news)
    category=C.Counter(s['category'] for s in sig);themes=C.Counter(s['theme'] for s in sig)
    models=C.Counter(c['primary_model'] or 'Unclassified' for c in cos)
    # Inclusive buckets: daily for <=14 days, weekly through 120 days, monthly thereafter.
    gran='Daily' if days<=14 else 'Weekly' if days<=120 else 'Monthly';bucket=lambda x: str(x if gran=='Daily' else x-D.timedelta(days=x.weekday()) if gran=='Weekly' else x.replace(day=1))
    labels=list(dict.fromkeys(bucket(a+D.timedelta(days=i)) for i in range(days)));counts=C.Counter(bucket(day(s['date'])) for s in news)
    volumes=sorted(cos,key=lambda c:(-c['news_count'],c['name']));rated=sum(sent[k] for k in SENT[:3]);issues=sum(bool(r['issues']) for r in audit);partial=bool(missing or issues or cfg.get('partial_discovery'))
    # Deterministic observations avoid speculation and use consistent denominators.
    if news:
        leader=volumes[0];v=f"{leader['name']} accounts for {leader['news_count']} of {len(news)} retained news articles ({leader['news_count']/len(news)*100:.0f}%). Coverage concentration is not market share."
        peak=max(labels,key=lambda l:counts[l]);tr=f"The highest observed {gran.lower()} bucket starts {peak}, with {counts[peak]} articles. Review source developments before inferring a cause."
    else:v='No relevant news articles were retained in this window.';tr='No news trend can be inferred from the retained records.'
    if sig:
        k,n=category.most_common(1)[0];cat=f"{CATS[k]} accounts for {n} of {len(sig)} retained developments ({n/len(sig)*100:.0f}%). This describes the observed signal mix, not sector performance."
        k,n=themes.most_common(1)[0];leaders=[t for t,v in themes.items() if v==n];th=(f"{k} is the most frequent retained theme ({n} developments). Review the linked events for context." if len(leaders)==1 else f"{len(leaders)} themes tie for the highest frequency ({n} developments each). Review the linked events rather than inferring a single dominant theme.")
    else:cat=th='No relevant developments were retained; a sector pattern cannot be established.'
    insights={'volume':v,'trend':tr,'categories':cat,'themes':th}
    if not checkpoint and (run/'insights.json').exists():
        ins=read(run/'insights.json')
        for k in insights:
            if isinstance(ins.get(k),str) and ins[k].strip():require(len(ins[k])<=450,'chart interpretation too long');review_text(ins[k],english);insights[k]=ins[k]
    m={'sector':cfg['sector'],'geography':cfg.get('geography','Global'),'start':str(a),'end':str(b),'days':days,'language':cfg.get('language','English'),'company_count':len(cos),'selected_count':len(universe),'target_count':cfg.get('target_count',len(universe)),'news_count':len(news),'social_count':len(soc),'rated_count':rated,'sentiment':{k:sent[k] for k in SENT},'news_cap':cap,'social_cap':sc,'social_trigger':trigger,'retrieved_news':sum(r['retrieved_news'] for r in audit),'retrieved_social':sum(r['retrieved_social'] for r in audit),'social_eligible':sum(r['social_triggered'] for r in audit),'capped_slices':sum(r['capped_slices'] for r in audit),'affected_companies':issues,'partial':partial,'checkpoint':checkpoint,'demo':bool(cfg.get('demo')),'discovery_note':cfg.get('discovery_note','')}
    data={'meta':m,'companies':cos,'signals':sig,'categories':[{ 'key':k,'label':l,'count':category[k]} for k,l in CATS.items()],'themes':[{'label':k,'count':n} for k,n in themes.most_common(8)],'time':{'granularity':gran,'labels':labels,'values':[counts[x] for x in labels]},'models':[{'name':k,'count':n} for k,n in models.most_common()],'insights':insights,'translations':read(run/'translations.json') if (run/'translations.json').exists() else {}}
    require(sum(c['news_count'] for c in cos)==len(news) and sum(c['social_count'] for c in cos)==len(soc) and sum(category.values())==len(sig) and sum(counts.values())==len(news) and sum(models.values())==len(cos),'rollup reconciliation failed')
    return data

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--dir',required=True,type=Path);ap.add_argument('--checkpoint',action='store_true');ap.add_argument('--localization-keys',action='store_true');args=ap.parse_args()
    data=build(args.dir,args.checkpoint);template=(ROOT/'assets/sector_dashboard.html').read_text(encoding='utf-8')
    if args.localization_keys:
        keys=sorted(set(re.findall(r'\bT\(["\']([^"\']+)["\']\)',template)+re.findall(r'data-i18n="([^"]+)"',template)+list(data['insights'].values())+[x['label'] for x in data['categories']]+['Daily','Weekly','Monthly','Unclassified']))
        dump(args.dir/'localization_keys.json',keys);print('Localization keys written.');return
    # Script-safe JSON prevents source text from escaping the data element.
    payload=json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026').replace('\u2028','\\u2028').replace('\u2029','\\u2029')
    require(template.count('__SECTOR_DATA__')==1,'template marker missing or duplicated')
    out=args.dir/('sector_analysis_partial.html' if args.checkpoint or data['meta']['partial'] else 'sector_analysis.html')
    if data['meta']['partial'] and not args.checkpoint:print('Some required data unavailable; output explicitly partial.',file=sys.stderr)
    tmp=out.with_suffix('.tmp');tmp.write_text(template.replace('__SECTOR_DATA__',payload),encoding='utf-8');tmp.replace(out)
    dump(args.dir/('dashboard_partial.json' if args.checkpoint or data['meta']['partial'] else 'dashboard_data.json'),data)
    print(out)
if __name__=='__main__':
    try:main()
    except (ValueError,KeyError,TypeError,FileNotFoundError) as e:sys.exit(f'Build rejected: {e}')
