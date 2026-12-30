#!/usr/bin/env python3
"""Deterministic sector-threat build from reconciled, reviewed evidence pages."""
import argparse, collections, datetime, hashlib, json, os, re
from pathlib import Path
CATEGORY_ORDER = ["legal", "financial", "regulatory", "clinical", "workforce", "leadership", "operational"]
CATEGORY_LABELS = {
    "legal": "Legal & Litigation",
    "financial": "Financial / Earnings",
    "regulatory": "Regulatory / Reimbursement",
    "clinical": "Clinical / Trial Failures",
    "workforce": "Workforce / Restructuring",
    "leadership": "Leadership Exits",
    "operational": "Operational / Partnerships",
}
CATEGORY_COLORS = {
    "legal": "#c0392b",
    "financial": "#2dd4a6",
    "regulatory": "#2a5f8f",
    "clinical": "#d97706",
    "workforce": "#7a3c8a",
    "leadership": "#b45309",
    "operational": "#6b6b6b",
}
DEFAULT_CATEGORY = "operational"

MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]


def slugify(name):
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    return s or "company"


def date_display(iso):
    """'2026-05-30' -> 'MAY 30'. Falls back to the raw string on parse failure."""
    try:
        d = datetime.date.fromisoformat(iso[:10])
        return f"{MONTHS[d.month - 1]} {d.day}"
    except (ValueError, TypeError, IndexError):
        return iso or ""


def heatmap_score(neg_count, critical_count, max_neg_in_universe):
    """Deterministic 1-10 blend of critical share and relative volume across
    the tracked universe. A tuning knob for the Signal Heatmap's visual
    ranking, not a claim of statistical rigor. Score 1 = no confirmed
    signals; floor of 2 once a company has at least one."""
    if neg_count <= 0:
        return 1
    crit_share = critical_count / neg_count
    vol_norm = min(1.0, neg_count / max(1, max_neg_in_universe))
    raw = 0.6 * crit_share + 0.4 * vol_norm
    return max(2, min(10, round(2 + 8 * raw)))


def pluralize(n, word):
    return f"{n} {word}{'s' if n != 1 else ''}"


def dominant_category(signals):
    """Most common category among a set of signals, or None if empty."""
    if not signals:
        return None
    counts = collections.Counter(s["category"] for s in signals)
    return counts.most_common(1)[0][0]


BADGE_MAP = {
    ("legal", True): "LEGAL CRISIS", ("legal", False): "LEGAL PRESSURE",
    ("financial", True): "FINANCIAL CRISIS", ("financial", False): "FINANCIAL PRESSURE",
    ("regulatory", True): "REGULATORY CRISIS", ("regulatory", False): "REGULATORY PRESSURE",
    ("clinical", True): "CLINICAL CRISIS", ("clinical", False): "CLINICAL SETBACK",
    ("workforce", True): "WORKFORCE CRISIS", ("workforce", False): "WORKFORCE DISRUPTION",
    ("leadership", True): "LEADERSHIP CRISIS", ("leadership", False): "LEADERSHIP TRANSITION",
    ("operational", True): "OPERATIONAL CRISIS", ("operational", False): "OPERATIONAL DISRUPTION",
}


def build_signal_note(signal):
    """Keep signal cards source-neutral. The visible card already shows
    category and severity, so no process/source explanation is needed."""
    return ""


def build_top_company_badge(company, own_signals):
    critical = [s for s in own_signals if s["severity"] == "critical"]
    dom_cat = dominant_category(critical or own_signals) or DEFAULT_CATEGORY
    return BADGE_MAP[(dom_cat, bool(critical))]


def build_top_company_foot(company, own_signals):
    dom_cat = dominant_category(own_signals)
    dom_label = CATEGORY_LABELS[dom_cat] if dom_cat else "—"
    return (f"{pluralize(company['neg_count'], 'confirmed signal')} · "
            f"{pluralize(company['critical_count'], 'critical event')} · "
            f"dominant category: {dom_label}")


def build_escalation_watchlist(companies_out, all_signals):
    """Flag companies for follow-up:
      - ESCALATION: has a critical signal OR 4+ confirmed signals in window
      - MONITOR: 2-3 confirmed signals with no critical event
      - Skip: companies with 0-1 signals
    Reason text is auto-composed from dominant category + top signal titles.
    Date range is first→last signal date in short month format."""
    watchlist = []
    for c in companies_out:
        if c["neg_count"] < 2 and c["critical_count"] == 0:
            continue
        own = [s for s in all_signals if s["company_id"] == c["id"]]
        if not own:
            continue
        # Classify severity
        is_escalation = c["critical_count"] > 0 or c["neg_count"] >= 4
        severity = "escalation" if is_escalation else "monitor"
        badge = "ESCALATION" if is_escalation else "MONITOR"
        # Date range
        dates = sorted(s.get("date") for s in own if s.get("date"))
        date_range = ""
        if dates:
            try:
                sd = datetime.date.fromisoformat(dates[0])
                ed = datetime.date.fromisoformat(dates[-1])
                if sd.month == ed.month and sd.year == ed.year:
                    date_range = f"{MONTHS[ed.month-1]} {ed.day}"
                else:
                    date_range = f"{MONTHS[sd.month-1]}-{MONTHS[ed.month-1]}".upper()
            except (ValueError, TypeError):
                date_range = ""
        # Reason: dominant category context + top 2-3 signal titles, trimmed
        dom_cat = dominant_category(own)
        dom_label = CATEGORY_LABELS.get(dom_cat, "Negative") if dom_cat else "Negative"
        top = own[:3]
        title_fragment = "; ".join(s.get("title", "").rstrip(".") for s in top if s.get("title"))
        if is_escalation:
            reason = (f"{c['neg_count']} confirmed signals over the window"
                      f" — {dom_label.lower()} dominates. "
                      f"Key events: {title_fragment}.")
        else:
            reason = (f"{c['neg_count']} negative signals flagged for follow-up"
                      f" — {dom_label.lower()} category. "
                      f"Top signals: {title_fragment}.")
        watchlist.append({
            "company_id": c["id"],
            "name": c["name"].upper(),
            "severity": severity,
            "badge": badge,
            "reason": reason,
            "date_range": date_range,
        })
    # Sort: escalations first (by neg_count desc), then monitors (by neg_count desc)
    watchlist.sort(key=lambda w: (w["severity"] != "escalation", -next(
        (c["neg_count"] for c in companies_out if c["id"] == w["company_id"]), 0)))
    return watchlist



def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def integer(x, minimum=0):
    return type(x) is int and x >= minimum


def day(s):
    return datetime.date.fromisoformat(str(s)[:10])


def slices(start, end):
    while start <= end:
        stop = min(end, start + datetime.timedelta(days=89))
        yield str(start), str(stop)
        start = stop + datetime.timedelta(days=1)


def page_records(page, limit, offset):
    records = page.get('records')
    require(isinstance(records, list), 'page records missing')
    require(page.get('offset') == offset and integer(page.get('limit'), 1) and page['limit'] <= limit, 'invalid page offset/limit')
    require(integer(page.get('returned_count')) and page['returned_count'] == len(records) <= page['limit'], 'returned count does not match saved records (possible truncation)')
    for r in records:
        require(isinstance(r, dict) and str(r.get('id') or '').strip(), 'source record id missing')
        require(str(r.get('original_title') or r.get('original_text') or '').strip(), 'original evidence missing')
        require(type(r.get('relevant')) is bool and type(r.get('adverse')) is bool, 'every source row requires a relevance/adversity decision')
        require(not r['adverse'] or r['relevant'], 'irrelevant row cannot be adverse')
        require(not r['adverse'] or str(r.get('evidence') or '').strip(), 'adverse row needs source-supported event evidence')
        if r.get('date'):
            day(r['date'])
        else:
            require(not r['relevant'] and not r['adverse'], 'undated record must be excluded')
    return records


def collect_news(folder, start, end, cap):
    result, issues, capped = [], [], 0
    for a,b in slices(start,end):
        offset = 0
        while True:
            path = folder / f'news_{a}_{offset}.json'
            require(path.exists(), f'missing required news page {path.name}')
            page=read(path)
            require(page.get('start')==a and page.get('end')==b,'news page date bounds mismatch')
            if page.get('status')=='unavailable':
                require(page.get('attempts',0)>=2 and page.get('reason') in ('restricted','rate_limit','source_error','transfer_limit'), 'unavailable news requires retry and known reason')
                issues.append(page['reason']); break
            require(page.get('status')=='ok','news page status missing')
            rows=page_records(page, cap-offset, offset)
            require(all(not r['relevant'] or a<=str(r.get('date',''))[:10]<=b for r in rows),'relevant news outside requested slice')
            result.extend(rows); offset+=len(rows)
            total=page.get('total_available'); more=page.get('has_more')
            require(total is None or integer(total),'invalid upstream total')
            require(more is None or type(more) is bool,'invalid has_more')
            if total is not None:
                require(total>=offset,'upstream total smaller than persisted rows')
                require(more is None or more==(offset<total),'pagination metadata inconsistent')
            exhausted = (total is not None and offset==total) or more is False or (total is None and more is None and len(rows)<page['limit'])
            if exhausted: break
            if offset>=cap:
                capped+=1; break
            require(len(rows)>0,'empty page claims additional results')
    return result,issues,capped


def unique(rows, source):
    seen=set(); out=[]
    for r in rows:
        key=(source,str(r['id']))
        if key in seen: continue
        seen.add(key); out.append(r)
    return out


def checked_signal(row, source, spec, slug, language):
    require(row.get('language_reviewed') is True, 'adverse title/body must be language-reviewed')
    title=' '.join(str(row.get('title') or '').split()); body=' '.join(str(row.get('body') or '').split())
    require(title and body,'missing normalized headline or summary')
    if language.lower()=='english':
        # Catch common untranslated scripts. Latin-script translation needs explicit human/model review.
        require(not re.search(r'[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\u0400-\u04ff\u0600-\u06ff\u0900-\u097f]',title+' '+body),'untranslated non-English text')
    cat,sev=row.get('category'),row.get('severity')
    require(cat in CATEGORY_ORDER and sev in ('critical','high','medium'),'missing/invalid event classification')
    require(str(row.get('event_key') or '').strip(),'missing event_key for event deduplication')
    url=str(row.get('url') or '')
    require(url.startswith(('http://','https://')),'adverse event needs original source URL')
    require(bool(re.match(r'^https?://[^\s/]+',url)),'invalid source URL')
    return dict(id='t-'+hashlib.sha1(f'{slug}|{source}|{row["id"]}'.encode()).hexdigest()[:16],company_id=slug,company_name=spec['name'],date=str(row['date'])[:10],date_display=date_display(row['date']),severity=sev,category=cat,title=title,body=body,note='',url=url,publisher='LinkedIn' if source=='linkedin' else str(row.get('publisher') or ''),source_type=source)


def collect_company(folder, spec, slug, start,end,cap,social_cap,trigger,language):
    require((folder/'firm.json').exists(),'firmographics not staged')
    firm=read(folder/'firm.json')
    news,issues,capped=collect_news(folder,start,end,cap)
    news=unique(news,'news')
    # The primary-company endpoint is the retrieval anchor. Review actual entity/event relevance too.
    relevant_news=sum(r['relevant'] for r in news)
    posts=[]; linkedin=[]; social_attempted=False
    if relevant_news<trigger:
        social_attempted=True
        require((folder/'social.json').exists(),'missing required social fallback')
        page=read(folder/'social.json')
        if page.get('status')=='unavailable':
            require(page.get('attempts',0)>=2 and page.get('reason') in ('restricted','rate_limit','source_error','transfer_limit'),'unavailable social requires retry and known reason')
            issues.append(page['reason'])
        else:
            require(page.get('status')=='ok' and page.get('limit')==social_cap,'social request status or cap mismatch')
            posts=unique(page_records(page,social_cap,0),'social')
            linkedin=[r for r in posts if str(r.get('platform') or '').lower()=='linkedin' and r.get('company_authored') is True and str(start)<=str(r.get('date',''))[:10]<=str(end)]
    chosen=[]; events=set(); urls=set(); headlines=set()
    for source, rows in [('news',news),('linkedin',linkedin)]:
        for r in sorted(rows,key=lambda r:str(r.get('date','')),reverse=True):
            if not r['adverse']: continue
            s=checked_signal(r,source,spec,slug,language)
            key=str(r['event_key']).strip().casefold(); url=s['url'].split('?')[0].rstrip('/'); title=s['title'].casefold()
            if key in events or url in urls or title in headlines: continue
            events.add(key); urls.add(url); headlines.add(title); chosen.append(s)
    relevant_social=sum(r['relevant'] for r in linkedin)
    # Incomplete coverage is never scored as clean, even if a few articles are present.
    sufficient=(relevant_news>=trigger or relevant_news+relevant_social>0) and not issues
    c=dict(id=slug,name=spec['name'],uuid=spec['uuid'],domain=firm.get('domain') or spec.get('domain') or '',sub_sector=firm.get('sub_sector') or '—',hq=firm.get('hq') or '—',status='active' if chosen else ('clean' if sufficient else 'insufficient'),neg_count=len(chosen),critical_count=sum(s['severity']=='critical' for s in chosen),article_count=len(news),social_count=len(linkedin),social_attempted=social_attempted,coverage_incomplete=bool(issues),capped_slices=capped)
    return c,chosen,issues


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--dir',default='.');ap.add_argument('--checkpoint',action='store_true');args=ap.parse_args()
    root=Path(args.dir).resolve(); data_dir=root/'data'; data_dir.mkdir(exist_ok=True,parents=True)
    cfg=read(root/'threat.json'); end=day(cfg.get('end') or str(datetime.date.today()))
    requested_days=cfg.get('window_days',90); require(integer(requested_days,1),'invalid requested window')
    start=day(cfg['start']) if cfg.get('start') else end-datetime.timedelta(days=requested_days-1)
    window_days=(end-start).days+1; require(window_days>0,'invalid date range')
    if cfg.get('start') and 'window_days' in cfg: require(window_days==requested_days,'window_days inconsistent with inclusive dates')
    cap=cfg.get('news_cap',300);social_cap=cfg.get('social_cap',15);trigger=cfg.get('social_trigger',5);target=cfg.get('target_count',20);language=cfg.get('language','English')
    require(integer(cap,1) and integer(social_cap,1) and social_cap<=200 and integer(trigger,1) and integer(target,1),'invalid retrieval settings')
    require(isinstance(language,str) and language.strip(),'invalid language')
    audit=cfg.get('selection_audit') or {}; require(audit.get('structured_list_ran') is True and audit.get('web_search_ran') is True and audit.get('web_search_queries'),'both discovery tracks required')
    specs=cfg.get('companies',[]);require(isinstance(specs,list),'invalid company list')
    require(len(specs)<=target,'selected universe exceeds requested target')
    require(len(specs)>=1,'no qualified companies')
    ids=set();uuids=set();companies=[];signals=[];missing=[];issues=[]
    for spec in specs:
        slug=spec.get('slug') or slugify(spec['name']); require(re.fullmatch(r'[a-z0-9][a-z0-9-]*',slug) and slug not in ids and spec.get('uuid') and spec['uuid'] not in uuids,'duplicate/invalid company identity')
        ids.add(slug);uuids.add(spec['uuid'])
        try:
            c,own,err=collect_company(data_dir/slug,spec,slug,start,end,cap,social_cap,trigger,language)
        except (ValueError,KeyError,TypeError,OSError) as exc:
            if not args.checkpoint: raise SystemExit(f'{spec["name"]}: {exc}')
            missing.append(spec['name']);print(f'Pending {spec["name"]}: {exc}');continue
        companies.append(c);signals.extend(own);issues.extend(err)
    require(companies,'no completely staged company for dashboard')
    max_neg=max((c['neg_count'] for c in companies),default=0)
    for c in companies:
        c['heatmap_score']=None if c['status']=='insufficient' else heatmap_score(c['neg_count'],c['critical_count'],max_neg)
    signals.sort(key=lambda s:({'critical':3,'high':2,'medium':1}[s['severity']],s['date'],s['id']),reverse=True)
    counts=collections.Counter(s['category'] for s in signals);total=len(signals)
    cats=[dict(key=k,label=CATEGORY_LABELS[k],count=counts[k],pct=round(100*counts[k]/total) if total else 0,color=CATEGORY_COLORS[k]) for k in CATEGORY_ORDER]
    lead=max(cats,key=lambda c:c['count'])
    tops=[]
    for c in sorted((c for c in companies if c['neg_count']),key=lambda c:(c['neg_count'],c['critical_count']),reverse=True)[:10]:
        own=[s for s in signals if s['company_id']==c['id']]
        tops.append(dict(company_id=c['id'],name=c['name'],sub=f'{c["sub_sector"]} · {c["hq"]}' if c['hq']!='—' else c['sub_sector'],severity='crit' if c['critical_count'] else 'high',badge=build_top_company_badge(c,own),bullets=[dict(dot={'critical':'red','high':'orange','medium':'yellow'}[s['severity']],text=f'{s["title"]} ({s["date_display"]})') for s in own[:4]],foot=build_top_company_foot(c,own)))
    flagged=sum(c['neg_count']>0 for c in companies);partial=bool(args.checkpoint or missing or issues or cfg.get('discovery_partial'))
    limited=[]
    if missing: limited.append(f'{len(missing)} selected companies not yet fully staged')
    if cfg.get('discovery_partial'): limited.append('Company discovery incomplete')
    if issues: limited.append(f'{sum(c["coverage_incomplete"] for c in companies)} companies have unresolved source access or retrieval gaps')
    if len(specs)<cfg.get('minimum_target',15 if target>=15 else target): limited.append(f'{len(specs)} qualified companies available after screening')
    insufficient=sum(c['status']=='insufficient' for c in companies)
    if insufficient: limited.append(f'{insufficient} companies have insufficient coverage for a risk score')
    if any(c['capped_slices'] for c in companies): limited.append('Configured news cap reached for some company/date slices')
    meta=dict(sector=cfg['sector'],geography=cfg.get('geography') or 'Global',window_days=window_days,start=str(start),end=str(end),window_label=f'{start:%b %d, %Y} – {end:%b %d, %Y}'.upper(),company_count=len(companies),articles_tracked=sum(c['article_count'] for c in companies),confirmed_signals=total,legal_signal_count=counts['legal'],flagged_companies=flagged,breakdown_insight=f'{lead["label"]} leads — {lead["pct"]}% of confirmed signals across the tracked universe.' if total else 'No confirmed adverse signals were found in reviewed evidence.',language=language,partial=partial,demo=bool(cfg.get('demo')),coverage=dict(news_cap=cap,social_cap=social_cap,social_trigger=trigger,social_retrieved=sum(c['social_count'] for c in companies),target_count=target,limitations='; '.join(limited)))
    out=dict(meta=meta,companies=companies,signals=signals,categories=cats,top_companies=tops,escalation_watchlist=build_escalation_watchlist(companies,signals))
    (data_dir/'dashboard_data.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
    print(f'companies={len(companies)} signals={total} news={meta["articles_tracked"]} social={meta["coverage"]["social_retrieved"]} partial={partial}')

if __name__=='__main__':
    main()
