#!/usr/bin/env python3
"""Offline regression tests for the existing template and completion gate."""
import copy
import json
from pathlib import Path
import unittest
from html.parser import HTMLParser
from build_top_companies import build

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = json.loads((ROOT / 'references/example_peer_set.json').read_text())
TEMPLATE = (ROOT / 'assets/top_companies_like.html').read_text()

class PageParser(HTMLParser):
    def __init__(self):
        super().__init__(); self.rows=[]; self.ld=[]; self.in_ld=False
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if tag=='tr' and 'data-company' in a: self.rows.append(a['data-company'])
        if tag=='script' and a.get('type')=='application/ld+json': self.in_ld=True
    def handle_endtag(self, tag):
        if tag=='script': self.in_ld=False
    def handle_data(self, data):
        if self.in_ld: self.ld.append(data)

def page(data, partial=False):
    out=build(data,TEMPLATE,partial=partial); p=PageParser(); p.feed(out); return out,p

class Tests(unittest.TestCase):
    def setUp(self): self.data=copy.deepcopy(FIXTURE)
    def test_original_example(self):
        out,p=page(self.data)
        self.assertEqual(p.rows,[self.data['anchor']['name']]+[c['name'] for c in sorted(self.data['peers'],key=lambda x:x['tier']!='direct')])
        graph=json.loads(''.join(p.ld))['@graph']
        item=next(x for x in graph if x['@type']=='ItemList')
        self.assertEqual(item['numberOfItems'],4); self.assertEqual(len(item['itemListElement']),4)
        self.assertIn('Top 4',out); self.assertIn('noindex,follow',out)
    def test_no_unattempted_sections(self):
        del self.data['peers'][0]['retrieval']['funding_detail']
        with self.assertRaisesRegex(ValueError,'not attempted or not saved'):page(self.data)
        out,_=page(self.data,partial=True); self.assertIn('Partial checkpoint',out)
    def test_denied_funding(self):
        c=self.data['peers'][0]; c['retrieval']['funding_detail']={'status':'unavailable','evidence':'test-error','reason':'403 in test'}
        c['funding_total_usd']=None
        out,_=page(self.data); self.assertIn('Some requested data sections were unavailable for 1 company',out)
        self.assertIn('Undisclosed',out)
    def test_transfer(self):
        self.data['run']['candidate_pages'][0]['saved']=1
        with self.assertRaisesRegex(ValueError,'transfer mismatch'):page(self.data)
    def test_pagination(self):
        self.data['run']['candidate_pages'].append({'query_id':'fixture','offset':6,'returned':2,'saved':2})
        with self.assertRaisesRegex(ValueError,'pagination gap'):page(self.data)
    def test_geography(self):
        r=self.data['run']; r.update(geography='United States',allowed_countries=['USA'])
        for c in self.data['peers']:c['hq_country_code']='USA'
        self.data['anchor']['hq_country_code']='GBR'
        out,_=page(self.data); self.assertIn('United States (HQ)',out)
        self.data['peers'][0]['hq_country_code']='GBR'
        with self.assertRaisesRegex(ValueError,'outside or unverified'):page(self.data)
    def test_ownership(self):
        self.data['run']['ownership_types']=['private']; self.data['peers'][0]['company_type']='public'
        with self.assertRaisesRegex(ValueError,'violates requested ownership'):page(self.data)
    def test_shortfall(self):
        self.data['run']['requested_count']=10
        with self.assertRaisesRegex(ValueError,'shortfall'):page(self.data)
        self.data['run']['shortfall_reason']='Fixture candidate pool exhausted.'
        out,p=page(self.data); self.assertEqual(len(p.rows),5);self.assertIn('4 of 10 requested peers qualified',out)
    def test_missing_site(self):
        c=self.data['peers'][0];c.update(domain=None,website_url=None,logo_url=None,employee_range='51-100')
        out,_=page(self.data);self.assertIn('51-100 employees',out);self.assertIn('style="display:grid"',out)
    def test_duplicate_uuid(self):
        self.data['peers'][0]['uuid']=self.data['anchor']['uuid']
        with self.assertRaisesRegex(ValueError,'duplicates UUID'):page(self.data)
    def test_large_fixture(self):
        base=self.data['peers'][0];self.data['peers']=[]
        for i in range(30):
            c=copy.deepcopy(base);c.update(uuid=f'fake-{i}',name=f'Example Peer {i}',slug=f'example-peer-{i}',domain=f'example-{i}.invalid',website_url=None,tier='direct' if i<20 else 'adjacent'); self.data['peers'].append(c)
        self.data['run']['requested_count']=30;self.data['run']['candidate_pages']=[{'query_id':'fixture','offset':0,'returned':25,'saved':25},{'query_id':'fixture','offset':25,'returned':5,'saved':5}]
        out,p=page(self.data); self.assertEqual(len(p.rows),31);self.assertIn('Top 30',out)
    def test_partial_indexing(self):
        self.data['meta']['canonical_url']='https://example.com/peer-page';self.data['run']['discovery_complete']=False
        with self.assertRaisesRegex(ValueError,'discovery_complete'):page(self.data)
        out,_=page(self.data,partial=True);self.assertIn('noindex,follow',out);self.assertIn('Partial checkpoint',out)

if __name__=='__main__': unittest.main(verbosity=2)
