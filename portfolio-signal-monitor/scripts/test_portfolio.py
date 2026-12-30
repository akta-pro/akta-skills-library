#!/usr/bin/env python3
"""Offline regression test: fixture retrieval, plan, social fallback, build and HTML.
Run `python3 scripts/test_portfolio.py`; use --browser for optional Playwright QA.
Fixtures are synthetic and are never shipped as research output.
"""
import argparse, json, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def put(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')

def get(path):
    return json.loads(path.read_text(encoding='utf-8'))

def run(root, *args, expect=True):
    result = subprocess.run(args, cwd=root, text=True, capture_output=True)
    if (result.returncode == 0) != expect:
        raise AssertionError(f"Unexpected command outcome: {args}\n{result.stdout}\n{result.stderr}")
    return result.stdout

def art(i, uuid, date='2026-11-01', sentiment='positive', primary=True, title=None):
    return {'id': i, 'title': title or f'Fixture development {i}', 'published_at': date+'T01:00:00Z', 'source_name':'Fixture Wire', 'url':f'https://example.com/news/{i}', 'ai_summary':'Synthetic evidence for test only.', 'tags':[{'label':'Partnerships & Alliances','is_primary':True}], 'company_mentions':[{'uuid':uuid,'is_primary':primary}], 'group_id':str(i), 'sentiment':sentiment, 'sentiment_score':0.93, 'newsworthiness_score':0.95}

def setup(root, empty=False):
    shutil.copytree(ROOT/'scripts',root/'scripts',ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copytree(ROOT/'assets',root/'assets'); d=root/'data';d.mkdir()
    names=['rich','mixed','social-only','restricted','quiet'] if not empty else ['quiet']
    specs=[{'name':n.replace('-',' ').title(),'slug':n,'uuid':n,'domain':'','industry':'Fixture sector','stage':''} for n in names]
    put(root/'portfolio.json',{'title':'Synthetic QA only','window_days':30,'window_start':'2026-11-01','window_end':'2026-11-30','news_limit':6,'social_limit':4,'social_threshold':5,'requested_company_count':len(names)+1,'companies':specs,'unresolved':[{'name':'Unresolved Example','reason':'No matching company'}]})
    for n in names:
        put(d/f'firmographics_{n}.json',{'status':'ok','hq_city':'London','hq_country':'UK','founded_year':2019,'logo_url':'','logo_status':'missing','logo_source':'','logo_detail':'Synthetic missing-logo fixture.'})
        records=[]
        if n=='rich': records=[art(i,n,'2026-11-01' if i==1 else '2026-11-20','negative' if i==1 else 'positive' if i%2 else 'neutral') for i in range(1,7)]
        if n=='mixed': records=[art(11,n,title='日本語のニュース'),art(12,n,'2026-11-29','negative'),art(13,n,'2026-10-31'),art(14,n,primary=False),art(15,n,title='日本語のニュース')]
        if n=='restricted': records=[art(21,n,'2026-11-29','neutral')]
        put(d/f'raw_news_{n}.json',{'status':'ok','scope':'primary','total':10 if n=='rich' else len(records),'data':records,'pages':[{'offset':0,'count':len(records)}] if records else []})
    if not empty:
        f=d/'raw_news_rich.json'; original=get(f); incomplete=dict(original,data=original['data'][:-1]);put(f,incomplete)
        run(root,sys.executable,'scripts/build_portfolio.py','--phase','plan',expect=False);put(f,original)
        no_manifest=dict(original);no_manifest.pop('pages');put(f,no_manifest)
        run(root,sys.executable,'scripts/build_portfolio.py','--phase','plan',expect=False);put(f,original)
    run(root,sys.executable,'scripts/build_portfolio.py','--phase','plan')
    plan=get(d/'retrieval_plan.json')
    if not empty:
        assert {p['slug']:p['socialRequired'] for p in plan}=={'rich':False,'mixed':True,'social-only':True,'restricted':True,'quiet':True}
        # Fail rather than silently skip a mandatory social call.
        run(root,sys.executable,'scripts/build_portfolio.py',expect=False)
    for p in plan:
        if not p['socialRequired']: continue
        n=p['slug']; posts=[]
        if n in ['mixed','social-only']:
            posts=[{'id':n+'1','platform':'LinkedIn','published_at':'2026-11-01','text':'Synthetic launch announcement','url':'https://www.linkedin.com/posts/example-activity-1'}, {'id':n+'2','platform':'LinkedIn','published_at':'2026-11-30','text':'Synthetic partnership announcement','url':'https://www.linkedin.com/posts/example-activity-2'}, {'id':n+'3','platform':'LinkedIn','published_at':'2026-10-31','text':'Old announcement','url':'https://www.linkedin.com/posts/example-activity-3'}, {'id':n+'4','platform':'X','published_at':'2026-11-29','text':'Other platform','url':'https://x.com/example/status/4'}]
        put(d/f'raw_social_{n}.json',{'status':'restricted' if n=='restricted' else 'ok','data':posts})
    run(root,sys.executable,'scripts/build_portfolio.py','--phase','social')
    for pack in d.glob('social_pack_*.json'):
        p=get(pack); selections=[{'source_id':post['id'],'headline':f"Fixture LinkedIn development {i+1}",'summary':'The company announced a synthetic development; this is a test only.','news_type':'Product Launches & Enhancements'} for i,post in enumerate(p['posts'])]
        put(d/f"social_signals_{p['companyId']}.json",selections)
    run(root,sys.executable,'scripts/build_portfolio.py')
    data=get(d/'dashboard_data.json')
    if not empty:
        assert data['meta']['loadedNews']==9, data['meta']
        assert data['meta']['loadedSocial']==4, data['meta']
        assert len(data['companies'])==4 and len(data['meta']['excludedCompanies'])==2
        assert any(n['publishedAt'].startswith('2026-11-01') for n in data['news'])
        assert all(n['sentimentClass']=='Unscored' for n in data['news'] if n['sourceKind']=='linkedin')
        # Invalid polarity must be ignored, valid source remains linked.
        p=get(d/'candidate_pack_mixed.json'); positive=p['positive'][0]; neg=p['negative'][0]
        put(d/'impact_assessment_mixed.json',{'main_development':{'source_id':positive['id'],'title':'Fixture main','assessment':'Evidence-backed fixture.'},'risks':[{'source_id':positive['id'],'title':'Wrong polarity'},{'source_id':neg['id'],'title':'Valid risk','risk':'Fixture risk.'}], 'opportunities':[], 'watch_items':[]})
    else:
        assert not data['news'] and not data['companies'] and len(data['meta']['excludedCompanies'])==2
    run(root,sys.executable,'scripts/render_portfolio.py','--output','outputs/qa.html')
    run(root,'node','scripts/verify.js','outputs/qa.html')
    return root/'outputs/qa.html'

def browser_check(html, empty=False, screenshot_dir=None):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=shutil.which('chromium') or None,headless=True,args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':1440,'height':1000}); errors=[]
        page.on('pageerror',lambda e: errors.append(str(e)))
        page.route('https://**/*', lambda route: route.abort())
        page.set_content(html.read_text(encoding='utf-8'));page.wait_for_selector('.page-heading')
        assert 'Dashboard data could not be loaded' not in page.locator('body').inner_text()
        if empty:
            assert page.locator('#coverageLimits').count()==0
            page.evaluate('navigate("methodology")')
            assert 'Companies not included (2)' in page.locator('body').inner_text()
            assert page.locator('.coverage-detail-card').count()==3
            assert '0 of 2 requested companies represented' in page.locator('#coverageLimits').inner_text()
            assert '0 news + 0 LinkedIn' in page.locator('#coverageLimits').inner_text()
            page.evaluate('navigate("deep-dive")'); assert 'No PortCo available' in page.locator('body').inner_text(); assert page.locator('#coverageLimits').count()==0
            page.evaluate('navigate("signals")'); assert page.locator('#coverageLimits').count()==0
        else:
            assert page.locator('.portfolio-table tbody tr').count()==4
            assert page.locator('.linkedin-source').count()==4
            assert page.evaluate('newsRecords({companyId:"rich",windowDays:30}).length')==6
            assert page.evaluate('signalRecords({companyId:"rich",windowDays:30}).reduce((a,s)=>a+s.count,0)')==6
            assert page.locator('#coverageLimits').count()==0
            page.select_option('#monitorCompanySelect','rich')
            page.evaluate('navigate("methodology")')
            coverage=page.locator('#coverageLimits'); assert coverage.count()==1
            assert page.locator('.coverage-detail-card').count()==3
            coverage_text=coverage.inner_text()
            for expected in ['4 of 6 requested companies represented','9 news + 4 LinkedIn','Signal selection','Interpretation','Available records for Restricted are incomplete']:
                assert expected in coverage_text, (expected,coverage_text)
            assert 'News cap' not in coverage_text and 'Social trigger' not in coverage_text
            assert '10–15 recent LinkedIn posts are reviewed' in coverage_text and 'limited or unavailable' in coverage_text
            page.evaluate('navigate("monitor")');page.select_option('#monitorCompanySelect','all');assert page.locator('#coverageLimits').count()==0
            if screenshot_dir: page.screenshot(path=str(screenshot_dir/'monitor.png'),full_page=True)
            page.evaluate('navigate("methodology")');assert coverage.inner_text()==coverage_text
            if screenshot_dir: coverage.screenshot(path=str(screenshot_dir/'coverage.png'))
            page.evaluate('navigate("deep-dive", "mixed")');page.wait_for_selector('.signal-table')
            assert page.locator('.signal-table thead th').count()==6
            assert page.locator('.signal-company-head').count()==0
            assert page.locator('.signal-table tbody tr').count()==4
            assert page.locator('#coverageLimits').count()==0
            assert 'Valid risk' in page.locator('body').inner_text() and 'Wrong polarity' not in page.locator('body').inner_text()
            assert 'https://www.linkedin.com/posts/example-activity-1' in page.locator('.signal-table').inner_html()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            if screenshot_dir: page.screenshot(path=str(screenshot_dir/'deep.png'),full_page=True)
            page.select_option('#deepCompanySelect','social-only');assert '0 news articles' in page.locator('.sentiment-mix-card').inner_text();assert 'No negative news' in page.locator('.impact-analysis-card').inner_text();assert page.locator('.signal-table tbody tr').count()==2
            page.select_option('#deepCompanySelect','restricted'); assert page.locator('#coverageLimits').count()==0
            page.evaluate('navigate("signals")');assert page.locator('#coverageLimits').count()==0;assert page.locator('.signal-table thead th').count()==7;assert page.locator('.signal-table tbody tr').count()==13;assert page.locator('.signal-table .logo-box').count()==0
            page.select_option('#signalSentimentFilter','Unscored');assert page.locator('.signal-table tbody tr').count()==4
            page.select_option('#signalSentimentFilter','all');page.select_option('#signalCompanyFilter','rich'); assert page.locator('.signal-table tbody tr').count()==6
            if screenshot_dir: page.screenshot(path=str(screenshot_dir/'signals.png'),full_page=True)
            page.evaluate('navigate("monitor")');assert page.locator('.portfolio-table tbody tr').count()==4
            for w in [1024,768,390]:
                page.set_viewport_size({'width':w,'height':900});page.evaluate('navigate("methodology")');assert page.locator('#coverageLimits').count()==1;assert page.evaluate('document.querySelector("#coverageLimits").scrollWidth <= document.querySelector("#coverageLimits").clientWidth+1'), f'Coverage overflow at {w}';page.evaluate('navigate("deep-dive", "mixed")');assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), f'Overflow at {w}'
        assert not errors,errors
        browser.close()

def main():
    import build_portfolio as build
    unscored=build.build_news_records([art(99,'test',sentiment=None)],'test','test','primary')[0]
    assert unscored['sentimentClass']=='Unscored' and unscored['sentiment'] is None
    generic=[]
    for label in ('positive','negative','neutral'):
        row=art(label,'test',sentiment=label);row['tags']=[{'label':'Product & Category','is_primary':True}]
        generic.extend(build.build_news_records([row],'test','test','primary'))
    pack=build.build_candidate_pack(generic,'test')
    assert not any(pack[k] for k in ('negative','positive','developments'))
    ap=argparse.ArgumentParser();ap.add_argument('--browser',action='store_true');ap.add_argument('--screenshots',type=Path);a=ap.parse_args()
    if a.screenshots: a.screenshots.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as t:
        for empty in (False,True):
            root=Path(t)/('empty' if empty else 'normal');root.mkdir();html=setup(root,empty)
            if a.browser: browser_check(html,empty,a.screenshots)
    print('PASS: fixture retrieval, conditional calls, coverage, dates, polarity, renderer, verifier' + (', browser navigation and responsive checks' if a.browser else ''))
if __name__=='__main__': main()
