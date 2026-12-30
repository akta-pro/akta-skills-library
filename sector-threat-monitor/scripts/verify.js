#!/usr/bin/env node
const fs=require('fs');
const file=process.argv[2];
if(!file){console.error('Usage: node scripts/verify.js <output.html>');process.exit(2);}
const html=fs.readFileSync(file,'utf8');const errors=[];
const assert=(ok,msg)=>{if(!ok)errors.push(msg);};
const m=html.match(/<script id="dashboardData" type="application\/json">([\s\S]*?)<\/script>/);
const staticHtml=html.replace(/<script id="dashboardData"[\s\S]*?<\/script>/,'');
const markup=staticHtml.replace(/<script[\s\S]*?<\/script>/gi,'');
assert(!/\[SECTOR\]|__DASHBOARD_DATA__/.test(html),'unresolved template placeholder');
assert(!/<script\s+[^>]*src=|<link\s+[^>]*href=["']https?:/i.test(markup),'external JS/font dependency');
assert(!/"(?:selection_audit|candidate_source|web_search_queries|original_title|original_text|event_key|evidence)"\s*:/.test(m?.[1]||''),'internal staging data leaked');
assert(!/id=["']insightRow["']|\bhighlights\b/.test(staticHtml),'deprecated highlight layer');
const sections=[...markup.matchAll(/<section\s+class=["']sec["']\s+id=["'](s\d\d)["']/g)].map(x=>x[1]);
assert(JSON.stringify(sections)===JSON.stringify(['s01','s02','s03','s04','s05','s06']),'original five sections and methodology must be preserved in order');
for(const id of sections)assert(markup.includes(`href="#${id}"`),`missing navigation ${id}`);
for(const token of ['data-view="cards"','data-view="list"','id="news-grid"','id="method-grid"','id="companyFilterRow"','id="categoryFilterRow"','id="hm-grid"','id="donut-chart"','id="wl-list"'])assert(markup.includes(token),`missing original or approved control ${token}`);
for(const f of new Set([...staticHtml.matchAll(/\b(render[A-Z][A-Za-z0-9_]*)\s*\(\s*\)\s*;/g)].map(x=>x[1])))assert(new RegExp(`function\\s+${f}\\s*\\(`).test(staticHtml),`undefined renderer ${f}`);
let d;
try{d=JSON.parse(m[1]);}catch(e){errors.push('invalid embedded JSON: '+e.message);}
if(d){
 const keys=['meta','companies','signals','categories','top_companies','escalation_watchlist'];
 assert(Object.keys(d).length===keys.length&&keys.every(k=>k in d),'unexpected/missing data keys');
 const M=d.meta||{},C=d.companies||[],S=d.signals||[],K=d.categories||[],V=M.coverage||{};
 const int=(x)=>Number.isInteger(x)&&x>=0;
 const range=(Date.parse(M.end)-Date.parse(M.start))/86400000+1;
 assert(int(M.window_days)&&M.window_days>0&&range===M.window_days,'inclusive date range does not reconcile');
 assert(C.length>0&&M.company_count===C.length,'company count mismatch');
 assert(int(V.target_count)&&V.target_count>=C.length,'invalid company target');
 assert(int(V.news_cap)&&V.news_cap>0&&int(V.social_cap)&&V.social_cap>0&&V.social_cap<=200&&int(V.social_trigger)&&V.social_trigger>0,'missing/invalid boundaries');
 assert(typeof M.partial==='boolean'&&typeof M.language==='string','missing run status or language');
 if(M.language.toLowerCase()==='english'){
   assert(/href="#s06">06 Methodology<\/a>/.test(markup)&&/<h2 class="sec-title">Methodology<\/h2>/.test(markup),'section 06 must be titled Methodology only');
   assert(!/Methodology\s*(?:&amp;|&)\s*Coverage|Coverage Limits/i.test(markup),'obsolete methodology heading');
 }
 const ids=new Set(),uuids=new Set(),sigIds=new Set(),events=new Set();
 for(const c of C){
   assert(c.id&&c.uuid&&c.name&&!ids.has(c.id)&&!uuids.has(c.uuid),'duplicate or missing company identity');ids.add(c.id);uuids.add(c.uuid);
   assert(int(c.article_count)&&c.article_count<=V.news_cap*Math.ceil(M.window_days/90),`invalid news count ${c.id}`);
   assert(int(c.social_count)&&c.social_count<=V.social_cap,`invalid social count ${c.id}`);
   const own=S.filter(s=>s.company_id===c.id),crit=own.filter(s=>s.severity==='critical').length;
   assert(c.neg_count===own.length&&c.critical_count===crit,`signal count mismatch ${c.id}`);
   assert(own.length?c.status==='active':['clean','insufficient'].includes(c.status),`status mismatch ${c.id}`);
   assert(c.status==='insufficient'?c.heatmap_score===null:(Number.isInteger(c.heatmap_score)&&c.heatmap_score>=1&&c.heatmap_score<=10),`heatmap score invalid ${c.id}`);
 }
 const cats=['legal','financial','regulatory','clinical','workforce','leadership','operational'];
 assert(K.length===7&&cats.every(k=>K.some(c=>c.key===k)),'category taxonomy changed');
 for(const k of K)assert(k.count===S.filter(s=>s.category===k.key).length,`category count mismatch ${k.key}`);
 for(const s of S){
   assert(s.id&&!sigIds.has(s.id)&&ids.has(s.company_id),'duplicate signal ID or unknown company');sigIds.add(s.id);
   assert(s.title&&s.body&&s.date&&s.date>=M.start&&s.date<=M.end,'missing title/summary or date outside window');
   assert(cats.includes(s.category)&&['critical','high','medium'].includes(s.severity),'invalid category/severity');
   assert(['news','linkedin'].includes(s.source_type)&&/^https?:\/\/[^\s/]+/.test(s.url),'source attribution or URL missing');
   const key=s.company_id+'|'+s.title.toLowerCase().trim();assert(!events.has(key),'duplicate company headline');events.add(key);
   if(M.language.toLowerCase()==='english')assert(!/[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af\u0400-\u04ff\u0600-\u06ff\u0900-\u097f]/.test(s.title+' '+s.body),'untranslated non-Latin text');
 }
 assert(M.articles_tracked===C.reduce((n,c)=>n+c.article_count,0),'article totals mismatch');
 assert(V.social_retrieved===C.reduce((n,c)=>n+c.social_count,0),'LinkedIn totals mismatch');
 assert(M.confirmed_signals===S.length&&M.legal_signal_count===S.filter(s=>s.category==='legal').length&&M.flagged_companies===C.filter(c=>c.neg_count>0).length,'headline metrics mismatch');
 assert(d.top_companies.length<=10,'top company limit exceeded');
 for(const t of d.top_companies)assert(ids.has(t.company_id)&&t.bullets.length<=4,'invalid top company');
 for(const w of d.escalation_watchlist)assert(ids.has(w.company_id)&&['escalation','monitor'].includes(w.severity),'invalid escalation row');
}
if(errors.length){console.error('VERIFY FAILED\n'+errors.map(e=>'- '+e).join('\n'));process.exit(1);}
console.log('VERIFY PASSED');
