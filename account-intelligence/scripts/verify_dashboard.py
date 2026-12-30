#!/usr/bin/env python3
"""Validate generated snapshot and essential fixed-template invariants."""
import datetime as dt
import json
import re
import sys
from collections import Counter
from pathlib import Path
from build_dashboard import ORDER, LABELS, NEWS_STATUS, SOCIAL_STATUS, PROFILE_STATUS, safe_url

text=Path(sys.argv[1]).read_text(encoding='utf-8')
m=re.search(r'<script id="account-data" type="application/json">(.*?)</script>', text, re.S)
assert m, 'embedded data missing'
d=json.loads(m.group(1)); start=dt.date.fromisoformat(d['start']); end=dt.date.fromisoformat(d['as_of'])
assert (end-start).days+1==d['window_days'] and d['slices']==(d['window_days']+29)//30
assert d['requested_count']==len(d['companies'])+len(d['unresolved'])
ids=set(); L=d['limits']
for c in d['companies']:
    assert c['id'] not in ids; ids.add(c['id'])
    assert c['coverage'] in NEWS_STATUS and c['social_status'] in SOCIAL_STATUS and c['profile_status'] in PROFILE_STATUS
    assert 0 <= c['news_retained'] <= c['news_retrieved']
    if L['news_per_30_days'] is not None: assert c['news_retrieved'] <= d['slices']*L['news_per_30_days']
    assert 0 <= c['social_retained'] <= c['social_retrieved'] <= L['social_posts']
    assert c['news_retained']==sum(s['source_type']=='news' for s in c['signals'])
    assert c['social_retained']==sum(s['source_type']=='linkedin' for s in c['signals'])
    if L['social_for_all'] or c['news_retained']<L['fallback_threshold'] or c['coverage'] in ('restricted','unavailable'): assert c['social_status']!='not_required'
    assert isinstance(c['retrieval_verified'], bool)
    assert c['retrieval_verified'] == (c['coverage']=='complete')
    assert c['retrieval_summary']['status'] in ('complete','capped','partial','restricted','unavailable','pending')
    if c['logo_url']:
        assert c['logo_url']==safe_url(c['logo_url'])
        assert c['logo_source']=='company_data.firmographic.logo_url' and c['logo_status']=='available'
    else:
        assert c['logo_status'] in ('missing','invalid','restricted','error') and not c['logo_source']
    events=set(); seen=set(); aliases=set()
    for s in c['signals']:
        sid=(s['source_type'],s['id']); assert sid not in seen; seen.add(sid)
        event=s['event_key'].casefold(); assert event not in events; events.add(event)
        for alias in s['source_ids']:
            assert alias not in aliases; aliases.add(alias)
        if s['url']: assert s['url']==safe_url(s['url'])
        assert all(u==safe_url(u) for u in s['supporting_urls'])
        assert start <= dt.date.fromisoformat(s['date']) <= end
        assert s['category'] in d['categories'] and s['source_type'] in ('news','linkedin')
        assert s['original_title'] and 0<len(s['title'])<=120 and '\n' not in s['title']
        if s['source_type']=='linkedin': assert s['publisher']=='LinkedIn - Company post'
    mix=Counter(s['category'] for s in c['signals'] if s['category']!='other')
    dominant=max(ORDER,key=lambda x:mix[x]) if mix else ''
    assert c['dominant']==dominant and c['pitch']==LABELS.get(dominant,'') and c['dominant_count']==mix[dominant]
assert '__ACCOUNT_DATA__' not in text
assert all(f'id="tab-{t}"' in text for t in ('dashboard','log','methodology'))
assert 'id="sectors"' not in text and '<th>Flags</th>' not in text
assert 's.persons' not in text and 's.products' not in text
assert 'id="signalPreview"' in text and 'text-overflow:ellipsis' in text
assert 'id="coverageCards"' in text and 'coverageRows' not in text and 'Account-level coverage' not in text
assert 'Coverage Limits' not in text and 'coverage limits' not in text
assert 'D.unresolved.join' not in text
assert 'id="logPrev"' in text and 'id="logNext"' in text
print('Verified %d companies, %d signals, %d days' % (len(ids),sum(len(c['signals']) for c in d['companies']),d['window_days']))
