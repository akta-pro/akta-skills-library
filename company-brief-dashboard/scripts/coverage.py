"""Validate a persisted endpoint ledger against staged, pre-deduplication records."""
import json
from pathlib import Path
SECTIONS=['firmographic','business_model','company_assessment','trust_signal','company_hierarchy','digital_presence','financial_estimate','location','management_profile','product_offering','strategic_signal','customer_profile','industry','technology','funding_detail','mna_and_investment']
REQUIRED=['company_search']+['company_data.'+s for s in SECTIONS]+['headcount_trends','website_traffic','employee_reviews','product_reviews.catalog','job_posts','social_posts','news_signals.company','industry_search','news_signals.industry']
FEEDS={'employee_reviews':('reviews.json','ratings'),'job_posts':('jobs.json','jobs'),'social_posts':('social.json','posts'),'news_signals.company':('news.json','articles'),'news_signals.industry':('industry_news.json','articles')}
LABELS={'headcount_trends':'Headcount','website_traffic':'Website traffic','employee_reviews':'Employee reviews','product_reviews.catalog':'Product reviews','job_posts':'Job postings','social_posts':'LinkedIn / social posts','news_signals.company':'Company news','news_signals.industry':'Industry news','industry_search':'Industry taxonomy'}
VALID={'complete','empty','restricted','failed','partial','not_applicable'}

def read(p):return json.loads(p.read_text()) if p.exists() else {}

def validate_coverage(raw,partial=False):
    led=read(raw/'coverage.json');entries=led.get('endpoints',{}); missing=[]; bad=[]; limits=led.get('limits',{})
    if not isinstance(entries,dict):raise ValueError('coverage endpoints must be an object')
    required=list(REQUIRED)
    cat=entries.get('product_reviews.catalog',{})
    for x in cat.get('product_ids',[]):required.append('product_reviews.'+str(x))
    for key in required:
        e=entries.get(key,{})
        if e.get('status') not in VALID:missing.append(key);continue
        if e['status']=='not_applicable' and key not in ('news_signals.industry',):bad.append(key+': not_applicable not allowed');continue
        if e['status'] in ('restricted','failed','partial','not_applicable') and not e.get('reason'):bad.append(key+': reason required')
        if e['status'] in ('failed','partial') and not partial:bad.append(key+': incomplete; use --partial only for an explicit checkpoint')
        if e['status']=='restricted' and not e.get('evidence'):bad.append(key+': actual access error required')
        if key in FEEDS or (key.startswith('product_reviews.') and key!='product_reviews.catalog'):
            pages=e.get('pages',[]); staged=0; next_offset=0
            # Multiple windows each have their own pagination sequence.
            offsets={}
            for p in pages:
                window=p.get('window','all'); expected=offsets.get(window,0)
                try:o=int(p['offset']);r=int(p['received']);n=int(p['staged'])
                except (KeyError,ValueError,TypeError):bad.append(key+': invalid page');continue
                if o!=expected or r!=n or r<0 or n<0:bad.append(key+': gap or truncated page at '+str(o))
                offsets[window]=o+r;staged+=n
            if key in FEEDS:
                filename,field=FEEDS[key];actual=len(read(raw/filename).get(field,[]) or [])
                if staged!=actual:bad.append(f'{key}: staged {staged}, file contains {actual}')
            else:
                id=key.split('.',1)[1];products=read(raw/'product_reviews.json').get('products',[])
                actual=sum(len(p.get('reviews',[])) for p in products if str(p.get('id'))==id)
                if staged!=actual:bad.append(f'{key}: staged {staged}, file contains {actual}')
            if e['status']=='complete':
                if not pages:bad.append(key+': complete requires recorded pages')
                if e.get('terminal') not in ('exhausted','cap_reached'):bad.append(key+': no terminal page/cap')
                if e.get('terminal')=='exhausted' and isinstance(e.get('total'),int) and staged<e['total']:bad.append(key+': fewer rows than reported total')
                if e.get('terminal')=='cap_reached' and (not isinstance(e.get('cap'),int) or staged<e['cap']):bad.append(key+': claimed cap not reached')
    if bad or (missing and not partial):raise ValueError('Coverage validation failed: '+'; '.join(bad+['Not attempted: '+k for k in missing]))
    return {'endpoints':entries,'missing':missing,'limits':limits,'partial':partial or bool(missing)}

def methodology(coverage,data):
    limits=coverage['limits']; entries=coverage['endpoints']
    window=limits.get('news_start');end=limits.get('news_end')
    cov=['Company profile, financial, commercial and alternative data from akta.pro and linked primary sources.']
    if window and end:cov.append('News period: '+window+' to '+end+'.')
    counts=[]
    for k,n,f in [('news','Company news','rows'),('industry_news','Industry news','rows'),('linkedin','LinkedIn posts','posts'),('jobs','Job postings','rows'),('reviews','Employee reviews','reviews')]:
        if data.get(k):counts.append(n+': '+str(len(data[k].get(f,[]))))
    if counts:cov.append('Retained records: '+ '; '.join(counts)+'.')
    selection=['All required company data and applicable feeds attempted; duplicate records consolidated.','Financial estimates, disclosed financing, provider metrics and reported financial figures are distinguished.','News titles and summaries normalized to English by default; source links retained. Empty fields and sections omitted.']
    lim=[]
    for key,label in [('news_cap','Company news'),('industry_news_cap','Industry news'),('social_cap','LinkedIn posts'),('review_cap','Employee reviews'),('jobs_cap','Job postings'),('product_review_cap','Reviews per product')]:
        if key in limits:lim.append(label+': '+('all available within scope' if limits[key] is None else str(limits[key])+' maximum')+'.')
    lim.append('Date range and retrieval limits can be expanded in subsequent runs.')
    restricted=[]
    for k,e in entries.items():
        if e.get('status')=='restricted':restricted.append(LABELS.get(k,k.replace('company_data.','').replace('_',' ').capitalize()))
        elif e.get('status') in ('failed','partial'):lim.append(LABELS.get(k,k)+': '+str(e.get('reason','Incomplete retrieval'))+'.')
    if restricted:lim.append('Access restricted: '+', '.join(restricted)+'. Check plan entitlements; upgrade if a higher plan is required to access these datasets.')
    if coverage['partial']:lim.append('Partial checkpoint: some required retrieval is incomplete. Missing data is not evidence of absence.')
    if coverage['missing']:lim.append('Not yet attempted: '+', '.join(coverage['missing'])+'.')
    return {'coverage':cov,'selection':selection,'limits':lim}
