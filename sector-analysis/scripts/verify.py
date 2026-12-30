#!/usr/bin/env python3
"""Offline structural and data reconciliation checks for a built dashboard."""
import argparse,collections,json,re,sys
from pathlib import Path
from html.parser import HTMLParser
class Document(HTMLParser):
    def __init__(self):super().__init__();self.ids=[];self.payload='';self.inside=False;self.sections=[]
    def handle_starttag(self,t,a):
        a=dict(a)
        if a.get('id'):self.ids.append(a['id'])
        if t=='section' and 'sec' in a.get('class','').split():self.sections.append(a.get('id'))
        if t=='script' and a.get('id')=='dashboardData':self.inside=True
    def handle_endtag(self,t):
        if t=='script':self.inside=False
    def handle_data(self,s):
        if self.inside:self.payload+=s

def verify(path):
    h=path.read_text(encoding='utf-8');doc=Document();doc.feed(h);d=json.loads(doc.payload);m=d['meta'];c=d['companies'];s=d['signals'];news=[x for x in s if x['source']=='News'];social=[x for x in s if x['source']=='LinkedIn']
    assert len(doc.ids)==len(set(doc.ids)), 'Duplicate DOM IDs'
    assert doc.sections==['s1','s2','s3','s4','s5'],'Incorrect sections/order'
    assert all(x in doc.ids for x in ['cardView','listView','coGrid','newsChart','trendChart','sectorChart','tagChart','newsBody','bmBody','methodGrid']), 'Missing component'
    assert not any(x in doc.ids for x in ['signalChart','sentimentChart','thesisGrid','scoreChart']), 'Removed component present'
    assert 'id="cardView" aria-pressed="true"' in h and 'view:\'card\'' in h,'Card View not default'
    assert len(c)==m['company_count'] and len(news)==m['news_count'] and len(social)==m['social_count'],'KPI mismatch'
    assert len(s)==len(news)+len(social) and len(set(x['id'] for x in s))==len(s),'Duplicate/invalid signals'
    assert all(m['start']<=x['date']<=m['end'] for x in s),'Date bounds mismatch'
    assert all(x['sentiment']=='Unrated' for x in social),'Social sentiment invalid'
    assert sum(m['sentiment'].values())==len(news) and m['rated_count']==len(news)-m['sentiment']['Unrated'],'Sentiment mismatch'
    assert sum(x['count'] for x in d['categories'])==len(s) and sum(d['time']['values'])==len(news) and sum(x['count'] for x in d['models'])==len(c),'Chart reconciliation failed'
    for co in c:
        own=[x for x in s if x['company_id']==co['id']];assert len(own)==co['signal_count'];assert sum(x['source']=='News' for x in own)==co['news_count'];assert sum(x['source']=='LinkedIn' for x in own)==co['social_count']
    assert set(x['company_id'] for x in s)<=set(x['id'] for x in c),'Unresolved signal company'
    assert ('_partial.html' in path.name)==bool(m['partial'] or m['checkpoint']),'Partial status/file mismatch'
    assert '__SECTOR_DATA__' not in h,'Unfilled template'
    print(f"PASS: {len(c)} companies, {len(news)} news, {len(social)} LinkedIn developments; sections and rollups verified.")
if __name__=='__main__':
    try:verify(Path(sys.argv[1]))
    except (AssertionError,KeyError,ValueError,IndexError) as e:sys.exit('Verification failed: '+str(e))
