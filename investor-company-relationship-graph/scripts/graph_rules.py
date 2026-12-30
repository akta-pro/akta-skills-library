import math, re, unicodedata
from urllib.parse import urlsplit

def norm(value):
    return ''.join(c for c in unicodedata.normalize('NFKC',str(value or '')).casefold() if c.isalnum())

def amount(value):
    try:
        n=float(value)
        return n if math.isfinite(n) and n>0 else None
    except (TypeError,ValueError): return None

def domain(value):
    try:
        text=str(value or '').strip()
        h=urlsplit(text if '://' in text else 'https://'+text).hostname or ''
        h=h.lower().removeprefix('www.')
        return h if re.fullmatch(r'[a-z0-9.-]+\.[a-z]{2,}',h) else None
    except ValueError: return None

def source_url(value):
    try:
        u=urlsplit(str(value or ''))
        return str(value) if u.scheme in ('https','http') and u.hostname and not u.username and not u.password else None
    except ValueError: return None

def logo_url(record):
    firmographic=record.get('firmographic')
    return (record.get('logo_url') or record.get('logoUrl') or
            (firmographic.get('logo_url') if isinstance(firmographic,dict) else None))

def eligible(record, *, funding=False):
    label=' '.join(str(record.get(k) or '') for k in ('round','deal_type','relationship_type')).casefold()
    if re.search(r'\b(grants?|subsid(?:y|ies)|award|partnership|customer|contract|memorandum|licen[cs]e|donation|sponsorship)\b',label): return False
    if funding: return True # record comes from the actual funding-round array
    return bool(re.search(r'\b(invest(?:ments?|ors?|ed|ing)?|equity|acqui(?:sition|red|rer)|merger|buyout|stake|funding|financing|debt|venture|series|capital|loan)\b',label))

def investor_identity(value):
    if isinstance(value,dict): return str(value.get('name') or value.get('investor_name') or '').strip(),value.get('uuid') or value.get('investor_uuid')
    return str(value or '').strip(),None

def company_events(company):
    for record in company.get('funding_rounds',[]) or []:
        if eligible(record,funding=True):
            for investor in record.get('investors',[]) or []:
                name,uid=investor_identity(investor)
                if name: yield name,uid,{**record,"event_kind":"funding_round"}
    for record in company.get('mna_and_investment',[]) or []:
        if not eligible(record) or record.get('direction')!='incoming': continue
        name=record.get('investor_name') or record.get('acquirer_name')
        if name: yield str(name),record.get('investor_uuid') or record.get('acquirer_uuid'),{**record,'event_kind':'investment_or_acquisition'}

def derive(companies):
    # Consolidate exact-name aliases to known UUID only when unambiguous.
    events=[(c['uuid'],name,uid,r) for c in companies for name,uid,r in company_events(c)]
    by_name={}
    for _,name,uid,_ in events:
        if uid: by_name.setdefault(norm(name),set()).add(uid)
    groups={}
    for cid,name,uid,_ in events:
        if not uid and len(by_name.get(norm(name),set()))==1: uid=next(iter(by_name[norm(name)]))
        key='uuid:'+uid if uid else 'name:'+norm(name)
        if not norm(name): continue
        g=groups.setdefault(key,{'key':key,'name':name,'uuid':uid,'aliases':set(),'company_uuids':set()})
        g['aliases'].add(name);g['company_uuids'].add(cid)
    ranked=[]
    for g in groups.values():
        g['aliases']=sorted(g['aliases']);g['company_uuids']=sorted(g['company_uuids']);g['investmentCount']=len(g['company_uuids']);ranked.append(g)
    ranked.sort(key=lambda x:(-x['investmentCount'],x['name'].casefold(),x['key']))
    threshold=2 if sum(x['investmentCount']>=2 for x in ranked)>=20 else 1
    return {'threshold_used':threshold,'derived_investor_count':len(ranked),'selected':[x for x in ranked if x['investmentCount']>=threshold][:40]}
