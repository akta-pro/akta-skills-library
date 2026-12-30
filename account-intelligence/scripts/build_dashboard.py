#!/usr/bin/env python3
"""Validate an agent-produced akta data file and build a standalone dashboard."""
import argparse
import datetime as dt
import json
import re
from collections import Counter
from pathlib import Path
from normalize_logo import normalize_logo, safe_logo
from retrieval_ledger import audit

BASE = Path(__file__).resolve().parent.parent
ORDER = ['product', 'partnership', 'fundraise', 'leadership', 'expansion', 'risk']
LABELS = {'product': 'Go-to-market acceleration', 'partnership': 'Ecosystem and alliances', 'fundraise': 'Capital event advisory', 'leadership': 'Leadership transition support', 'expansion': 'Geographic expansion support', 'risk': 'Compliance and risk advisory'}
NAMES = {'product': 'Product / launch', 'partnership': 'Partnership', 'fundraise': 'Fundraise / capital', 'leadership': 'Leadership', 'expansion': 'Expansion', 'risk': 'Risk / regulatory', 'other': 'Other'}
MAP = {'SD01':'product', 'SD02':'partnership', 'SD03':'expansion', **{x:'fundraise' for x in ['CM01','CM02','CM05','CM06','CM07','CM09']}, **{'LG%02d'%x:'leadership' for x in range(1,5)}, **{'RK%02d'%x:'risk' for x in range(1,9)}, **{'RC%02d'%x:'risk' for x in range(2,9)}}
PROFILE_SECTIONS = ['firmographic','location','industry','business_model','management_profile','product_offering','customer_profile','technology']

def date_only(value):
    return dt.date.fromisoformat(str(value)[:10])

def safe_url(value):
    return safe_logo(value)[0]

def category(tags):
    if not isinstance(tags, list):
        raise ValueError('signal tags must be an array')
    matches = [t for t in tags if isinstance(t,dict) and str(t.get('code','')).upper() in MAP]
    matches.sort(key=lambda t: (not bool(t.get('primary', t.get('is_primary', False))), str(t['code']).upper()))
    return MAP[str(matches[0]['code']).upper()] if matches else 'other'

def strings(value):
    if value is None: return []
    if not isinstance(value, list): raise ValueError('detail fields and flags must be arrays')
    return [str(x) for x in value if isinstance(x,(str,int,float)) and str(x).strip()]

NEWS_STATUS = ('complete','capped','partial','restricted','unavailable')
SOCIAL_STATUS = NEWS_STATUS + ('not_required',)
PROFILE_STATUS = ('complete','partial','restricted','unavailable')

def integer(value, field, minimum=0):
    if type(value) is not int or value < minimum: raise ValueError(f'{field} must be an integer >= {minimum}')
    return value

def status(value, allowed, field):
    if value not in allowed: raise ValueError(f'invalid {field}: {value}')
    return value

def line(value):
    return ' '.join(str(value or '').split())

def evidence_file(base_dir, value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError('saved evidence response_file is required')
    if Path(value).is_absolute():
        raise ValueError('saved evidence response_file must be relative to the input JSON folder')
    base = Path(base_dir).resolve()
    path = (base / value).resolve()
    if not path.is_relative_to(base):
        raise ValueError('evidence must be saved inside the run folder')
    return json.loads(path.read_text(encoding='utf-8'))


def profile_evidence(c, raw, base_dir, allow_partial):
    """Use the saved enrichment response as logo evidence; never guess a logo."""
    entry = c.get('retrieval', {}).get('profile')
    if not entry:
        if not allow_partial:
            raise ValueError(f"{c['name']}: save the requested company_data response and profile request before final build")
        return {'logo_url':'','logo_source':'','logo_status':'error','logo_detail':'Profile retrieval is pending'}, 'partial'
    request = entry.get('request', {})
    required = raw.get('profile_sections', PROFILE_SECTIONS)
    if not isinstance(required, list) or not required or any(x not in PROFILE_SECTIONS for x in required):
        raise ValueError('profile_sections must be a nonempty subset of the eight supported sections')
    if request.get('company') != c['id'] or not isinstance(request.get('sections'), list) or not set(required).issubset(request['sections']):
        raise ValueError(f"{c['name']}: profile request must match this company and every requested section")
    try:
        saved = evidence_file(base_dir, entry.get('response_file'))
    except FileNotFoundError:
        if not allow_partial: raise
        return {'logo_url':'','logo_source':'','logo_status':'error','logo_detail':'Saved profile response is missing'}, 'partial'
    if isinstance(saved, dict) and saved.get('status') in ('ok','partial','restricted','error') and 'response' in saved:
        envelope = saved
    else:
        envelope = {'status':'error' if isinstance(saved, dict) and saved.get('isError') else 'ok','response':saved}
    logo = normalize_logo(c['id'], envelope)
    actual = envelope['status']
    expected = 'restricted' if actual == 'restricted' else 'unavailable' if actual == 'error' else 'partial' if actual == 'partial' else None
    profile = status(c.get('profile_status', expected or 'complete'), PROFILE_STATUS, 'profile_status')
    if expected and profile != expected:
        raise ValueError(f"{c['name']}: profile_status must reflect saved {actual} response")
    if c.get('logo_url') and safe_url(c['logo_url']) != logo['logo_url']:
        raise ValueError(f"{c['name']}: logo_url does not match saved firmographic evidence")
    return logo, profile


def deduplicate(candidates):
    """Merge only shared event keys or provider IDs, including transitive aliases."""
    parents = list(range(len(candidates)))
    def find(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i
    keys = {}
    for i, s in enumerate(candidates):
        for key in [('event', s['event_key'].casefold()), ('id', s['source_type'], s['id'])]:
            if key in keys:
                a, b = find(i), find(keys[key])
                if a != b: parents[b] = a
            else:
                keys[key] = i
    groups = {}
    for i, s in enumerate(candidates): groups.setdefault(find(i), []).append(s)
    result = []
    for group in groups.values():
        group.sort(key=lambda s:(s['source_type']=='news', bool(s['url']), s['date'], s['id']), reverse=True)
        target = dict(group[0])
        target['supporting_urls'] = list(dict.fromkeys(u for s in group for u in [s['url'], *s['supporting_urls']] if u and u != target['url']))
        target['source_ids'] = list(dict.fromkeys(s['source_type']+':'+s['id'] for s in group))
        result.append(target)
    return sorted(result, key=lambda s:(s['date'], s['id']), reverse=True)


def build(raw, base_dir=None, allow_partial=False):
    if not isinstance(raw, dict): raise ValueError('input must be an object')
    asof = date_only(raw['as_of'])
    if raw.get('start'):
        start = date_only(raw['start']); days = (asof-start).days+1
        if 'window_days' in raw and raw['window_days'] != days: raise ValueError('start and window_days disagree')
        integer(days,'window_days',1)
    else:
        days = integer(raw.get('window_days',30),'window_days',1)
        start = asof - dt.timedelta(days=days-1)
    cfg = raw.get('limits',{})
    news_cap = cfg.get('news_per_30_days')
    limits = {'news_per_30_days':None if news_cap is None else integer(news_cap,'news_per_30_days',1), 'social_posts':integer(cfg.get('social_posts',15),'social_posts',1), 'fallback_threshold':integer(cfg.get('fallback_threshold',5),'fallback_threshold',1), 'social_for_all':cfg.get('social_for_all',False)}
    if type(limits['social_for_all']) is not bool: raise ValueError('social_for_all must be boolean')
    slices = (days+29)//30
    if not isinstance(raw.get('companies'),list): raise ValueError('companies must be an array')
    unresolved = strings(raw.get('unresolved'))
    requested = integer(raw.get('requested_count',len(raw['companies'])+len(unresolved)),'requested_count')
    if requested != len(raw['companies'])+len(unresolved): raise ValueError('requested_count must reconcile with unique resolved and unresolved accounts')
    if raw['companies'] and base_dir is None:
        raise ValueError('base_dir is required to verify saved retrieval evidence')
    evidence = audit({**raw, 'start':start.isoformat(), 'as_of':asof.isoformat()}, base_dir or Path.cwd())
    reports = {r['id']:r for r in evidence['companies']}
    if (evidence['pending'] or evidence['issues'] or any(r['status']=='pending' for r in evidence['companies'])) and not allow_partial:
        raise ValueError('News retrieval is unfinished. Run retrieval_ledger.py next --input <input.json>, complete the saved-page checklist, then rebuild; use --allow-partial only for a clearly marked checkpoint or an actual interruption.')
    companies=[]; company_ids=set()
    for c in raw['companies']:
        cid=line(c.get('id')); name=line(c.get('name'))
        if not cid or not name or cid in company_ids: raise ValueError('every company needs a unique id and name')
        company_ids.add(cid)
        report = reports[cid]
        coverage = 'partial' if report['status']=='pending' else status(report['status'], NEWS_STATUS, 'verified news coverage')
        if c.get('coverage') is not None and c['coverage'] != coverage and not (allow_partial and report['status']=='pending'):
            raise ValueError(f'{name}: declared news coverage must match saved-page result {coverage}')
        logo, profile = profile_evidence(c, raw, base_dir, allow_partial)
        social=status(c.get('social_status','partial' if allow_partial else None),SOCIAL_STATUS,'social_status')
        nr=integer(report['news_retrieved'],'verified news_retrieved'); sr=integer(c.get('social_retrieved',0 if allow_partial else None),'social_retrieved')
        if c.get('news_retrieved') is not None and c['news_retrieved'] != nr:
            raise ValueError(f'{name}: news_retrieved must equal {nr} records in saved pages')
        if (limits['news_per_30_days'] is not None and nr > slices*limits['news_per_30_days']) or sr > limits['social_posts']: raise ValueError(f'{name}: raw retrieval exceeds configured caps')
        if coverage in ('restricted','unavailable') and nr: raise ValueError(f'{name}: use partial coverage when some news was retrieved')
        if social in ('not_required','restricted','unavailable') and sr: raise ValueError(f'{name}: incompatible social count/status')
        domain=str(c.get('domain') or '').lower().strip()
        if not re.fullmatch(r'[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\.[a-z]{2,}',domain): domain=''
        if not isinstance(c.get('signals',[]), list): raise ValueError('signals must be an array')
        candidates=[]
        fetched_ids = set(report['record_ids'])
        for s in c.get('signals',[]):
            sid=line(s.get('id')); title=line(s.get('title')); event=line(s.get('event_key')); original=line(s.get('original_title')); source=s.get('source_type')
            if not sid or not title or not event or not original or source not in ('news','linkedin'): raise ValueError(f'{name}: signal requires id, event_key, title, original_title, source_type')
            if source=='news' and sid not in fetched_ids:
                raise ValueError(f'{name}: retained news ID {sid} is not present in saved news pages')
            if len(title)>120 or '\n' in str(s.get('title')) or re.search(r'[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]',title): raise ValueError(f'{name}: rewrite title into concise English (max 120 chars)')
            try: date=date_only(s['date'])
            except (KeyError,ValueError,TypeError): raise ValueError('signal needs a valid ISO date')
            if not start <= date <= asof: continue
            sentiment=str(s.get('sentiment') or '').lower()
            cat=category(s.get('tags',[])) if source=='news' else s.get('category','other')
            if cat not in NAMES: raise ValueError('unknown signal category')
            urls=list(dict.fromkeys(u for u in (safe_url(x) for x in strings(s.get('supporting_urls'))) if u))
            candidates.append({'id':sid,'event_key':event,'source_type':source,'date':date.isoformat(),'title':title,'original_title':original,'url':safe_url(s.get('url')),'publisher':'LinkedIn - Company post' if source=='linkedin' else line(s.get('publisher')),'summary':line(s.get('summary')),'category':cat,'tags':s.get('tags',[]) if source=='news' else [],'sentiment':sentiment if sentiment in ('positive','negative','neutral') else '', 'supporting_urls':urls})
        signals = deduplicate(candidates)
        nn=sum(s['source_type']=='news' for s in signals); ns=len(signals)-nn
        if nn>nr or ns>sr: raise ValueError(f'{name}: retained signal count exceeds raw retrieval')
        required=limits['social_for_all'] or nn<limits['fallback_threshold'] or coverage in ('restricted','unavailable')
        if required and social=='not_required':
            if allow_partial: social='partial'
            else: raise ValueError(f'{name}: mandatory LinkedIn fallback missing')
        mix=Counter(s['category'] for s in signals if s['category']!='other')
        dominant=max(ORDER,key=lambda x:mix[x]) if mix else ''
        out={key:line(c.get(key)) for key in ['industry','founded','hq','stage','headcount','funding','overview']}
        out.update({'id':cid,'name':name,'domain':domain,'coverage':coverage,'profile_status':profile,'social_status':social,'news_retrieved':nr,'social_retrieved':sr,'news_retained':nn,'social_retained':ns,'notes':strings(c.get('notes')),'signals':signals,'dominant':dominant,'pitch':LABELS.get(dominant,''),'dominant_count':mix[dominant] if dominant else 0})
        out.update(logo)
        out['retrieval_verified'] = report['status']=='complete'
        out['retrieval_summary'] = {'status':report['status'],'slices_complete':report['slices_complete'],'slices_total':report['slices_total']}
        for key in ['leadership','products','business_model','customers','technology']: out[key]=strings(c.get(key))
        companies.append(out)
    return {'as_of':asof.isoformat(),'start':start.isoformat(),'window_days':days,'slices':slices,'limits':limits,'requested_count':requested,'unresolved':unresolved,'companies':companies,'categories':NAMES}

def main():
    p=argparse.ArgumentParser(); p.add_argument('--input',required=True); p.add_argument('--output',required=True)
    p.add_argument('--allow-partial', action='store_true', help='Build a clearly marked checkpoint from saved progress; never claim pending retrieval is complete')
    args=p.parse_args(); input_path=Path(args.input).resolve()
    data=build(json.loads(input_path.read_text(encoding='utf-8')),input_path.parent,args.allow_partial)
    encoded=json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    template=(BASE/'assets'/'dashboard.html').read_text(encoding='utf-8')
    if template.count('__ACCOUNT_DATA__')!=1: raise ValueError('invalid template data marker')
    out=Path(args.output); out.parent.mkdir(parents=True,exist_ok=True); out.write_text(template.replace('__ACCOUNT_DATA__',encoded),encoding='utf-8')
    print('Built %s: %d companies, %d signals, %s to %s' % (out,len(data['companies']),sum(len(c['signals']) for c in data['companies']),data['start'],data['as_of']))

if __name__=='__main__': main()
