#!/usr/bin/env python3
"""Regression checks for retention, evidence validation and large saved runs."""
import copy
import datetime as dt
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from build_dashboard import build, deduplicate, PROFILE_SECTIONS
from retrieval_ledger import periods

ROOT = Path(__file__).resolve().parent.parent


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding='utf-8')


def make_run(folder, count=1, per_company=6, start='2026-11-01', end='2026-11-30'):
    raw = {'start':start,'as_of':end,'companies':[],'requested_count':count,
           'limits':{'news_per_30_days':None,'social_posts':15,'fallback_threshold':5},'unresolved':[]}
    for i in range(count):
        cid=f'fixture-{i}'
        c={'id':cid,'name':f'Example {i}','domain':'example.com','social_status':'not_required' if per_company>=5 else 'complete',
           'social_retrieved':0,'profile_status':'complete','retrieval':{'news_slices':[]},'signals':[]}
        profile=f'raw/{cid}/profile.json'
        save(folder/profile,{'structuredContent':{'data':{'uuid':cid,'firmographic':{'name':c['name'],'logo_url':'https://example.com/logo.png'}}}})
        c['retrieval']['profile']={'request':{'company':cid,'sections':PROFILE_SECTIONS},'response_file':profile}
        slices=list(periods(dt.date.fromisoformat(start),dt.date.fromisoformat(end)))
        for k,(a,b) in enumerate(slices):
            records=[{'id':f'{cid}-{j}','published_date':end,'title':f'Synthetic event {j}'} for j in range(per_company)] if k==len(slices)-1 else []
            entry={'start':str(a),'end':str(b),'pages':[]}
            for offset in range(0,max(1,len(records)),25):
                filename=f'raw/{cid}/news_{k}_{offset}.json'
                rows=records[offset:offset+25]
                save(folder/filename,{'structuredContent':{'data':rows,'count':len(rows),'total':len(records)}})
                request={'primary_company':cid,'start_date':str(a),'end_date':str(b),'offset':offset,'limit':25,'full_enrichment':True,'group_articles':False}
                entry['pages'].append({'offset':offset,'limit':25,'request':request,'response_file':filename})
            c['retrieval']['news_slices'].append(entry)
        c['signals']=[{'id':f'{cid}-{j}','event_key':f'event-{cid}-{j}','source_type':'news','date':end,
                       'title':f'Example {i} announces commercial milestone {j}', 'original_title':f'Synthetic event {j}',
                       'url':f'https://example.com/{i}/{j}','publisher':'Synthetic QA',
                       'summary':'Synthetic fixture only. No real company claims.', 'tags':[{'code':'SD01','primary':True}]} for j in range(per_company)]
        raw['companies'].append(c)
    save(folder/'input.json',raw)
    return raw


class BuilderTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.folder=Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_separate_events_keep_same_headline_and_url(self):
        raw=make_run(self.folder)
        signals=raw['companies'][0]['signals']
        signals[1]['title']=signals[0]['title']
        signals[1]['url']=signals[0]['url']
        signals[1]['date']='2026-11-10'
        result=build(raw,self.folder)
        self.assertEqual(len(result['companies'][0]['signals']),6)

    def test_duplicate_events_merge_and_preserve_sources(self):
        raw=make_run(self.folder)
        signals=raw['companies'][0]['signals']
        signals[1]['event_key']=signals[0]['event_key']
        result=build(raw,self.folder)['companies'][0]
        self.assertEqual(result['news_retained'],5)
        merged=next(s for s in result['signals'] if len(s['source_ids'])==2)
        self.assertEqual(len(merged['supporting_urls']),1)

    def test_transitive_provider_aliases_merge(self):
        raw=make_run(self.folder)
        signals=raw['companies'][0]['signals'][:3]
        for s in signals:s['supporting_urls']=[]
        signals[1]['id']=signals[0]['id']
        signals[2]['event_key']=signals[1]['event_key']
        self.assertEqual(len(deduplicate(signals)),1)

    def test_incomplete_pages_block_final_but_preserve_checkpoint(self):
        raw=make_run(self.folder,per_company=30)
        raw['companies'][0]['retrieval']['news_slices'][0]['pages'].pop()
        raw['companies'][0]['signals']=raw['companies'][0]['signals'][:25]
        with self.assertRaisesRegex(ValueError,'unfinished'):build(raw,self.folder)
        result=build(raw,self.folder,allow_partial=True)['companies'][0]
        self.assertEqual(result['coverage'],'partial')
        self.assertFalse(result['retrieval_verified'])
        self.assertEqual(result['news_retained'],25)

    def test_false_counts_or_news_ids_rejected(self):
        raw=make_run(self.folder)
        raw['companies'][0]['news_retrieved']=20
        with self.assertRaisesRegex(ValueError,'news_retrieved'):build(raw,self.folder)
        del raw['companies'][0]['news_retrieved']
        raw['companies'][0]['signals'][0]['id']='invented-id'
        with self.assertRaisesRegex(ValueError,'not present'):build(raw,self.folder)

    def test_profile_logo_is_extracted_and_wrong_entity_rejected(self):
        raw=make_run(self.folder)
        self.assertEqual(build(raw,self.folder)['companies'][0]['logo_url'],'https://example.com/logo.png')
        path=self.folder/raw['companies'][0]['retrieval']['profile']['response_file']
        save(path,{'structuredContent':{'data':{'uuid':'another-company','firmographic':{'logo_url':'https://example.com/logo.png'}}}})
        with self.assertRaises(ValueError):build(raw,self.folder)

    def test_missing_logo_keeps_company(self):
        raw=make_run(self.folder)
        path=self.folder/raw['companies'][0]['retrieval']['profile']['response_file']
        save(path,{'structuredContent':{'data':{'uuid':'fixture-0','firmographic':{'name':'Example 0'}}}})
        company=build(raw,self.folder)['companies'][0]
        self.assertEqual(company['logo_url'],'')
        self.assertEqual(company['logo_status'],'missing')
        self.assertEqual(company['news_retained'],6)

    def test_missing_profile_or_sections_are_not_complete(self):
        raw=make_run(self.folder)
        raw['companies'][0]['retrieval']['profile']['request']['sections']=['firmographic']
        with self.assertRaisesRegex(ValueError,'every requested section'):build(raw,self.folder)
        del raw['companies'][0]['retrieval']['profile']
        with self.assertRaisesRegex(ValueError,'company_data'):build(raw,self.folder)
        self.assertEqual(build(raw,self.folder,allow_partial=True)['companies'][0]['profile_status'],'partial')

    def test_actual_failure_preserves_company_and_builds(self):
        raw=make_run(self.folder,per_company=0)
        page=raw['companies'][0]['retrieval']['news_slices'][0]['pages'][0]
        save(self.folder/page['response_file'],{'isError':True,'content':[{'type':'text','text':'Service temporarily unavailable'}]})
        company=build(raw,self.folder)['companies'][0]
        self.assertEqual(company['coverage'],'unavailable')
        self.assertFalse(company['retrieval_verified'])

    def test_empty_company_list(self):
        raw=make_run(self.folder,count=0)
        raw.update(requested_count=1,unresolved=['Unresolved example'])
        self.assertEqual(build(raw,self.folder)['companies'],[])

    def test_40_companies_20000_signals_long_history_and_cli(self):
        raw=make_run(self.folder,count=40,per_company=500,start='2026-02-02',end='2026-12-01')
        result=build(raw,self.folder)
        self.assertEqual(len(result['companies']),40)
        self.assertEqual(sum(len(c['signals']) for c in result['companies']),20000)
        self.assertTrue(all(c['retrieval_verified'] for c in result['companies']))
        self.assertEqual(result['window_days'],303)
        html=self.folder/'dashboard.html'
        subprocess.run(['python3','-B',str(ROOT/'scripts/build_dashboard.py'),'--input',str(self.folder/'input.json'),'--output',str(html)],check=True,capture_output=True,text=True)
        verified=subprocess.run(['python3','-B',str(ROOT/'scripts/verify_dashboard.py'),str(html)],check=True,capture_output=True,text=True)
        self.assertIn('40 companies, 20000 signals',verified.stdout)


if __name__=='__main__':unittest.main()
