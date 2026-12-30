#!/usr/bin/env node
'use strict';
// Exercise the actual template JavaScript without a browser or network access.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const template=fs.readFileSync(path.join(__dirname,'../assets/dashboard.html'),'utf8');
const source=template.match(/<script>\s*([\s\S]*?)<\/script>/)[1];
function fixture(count=40, perCompany=501){
  return {start:'2026-02-02',as_of:'2026-12-01',window_days:303,unresolved:['PRIVATE_UNRESOLVED_COMPANY_NAME'],limits:{news_per_30_days:null,social_posts:15,fallback_threshold:5,social_for_all:false},categories:{product:'Product / launch',partnership:'Partnership',fundraise:'Fundraise / capital',leadership:'Leadership',expansion:'Expansion',risk:'Risk / regulatory',other:'Other'},companies:Array.from({length:count},(_,i)=>({id:`company-${i}`,name:`Example ${i}`,domain:'example.com',logo_url:i===0?'https://images.example.com/logo.png?version=1&size=64':'',industry:'Synthetic testing',coverage:'complete',profile_status:'complete',social_status:'not_required',leadership:[],products:[],business_model:[],customers:[],technology:[],pitch:'',signals:Array.from({length:perCompany},(_,j)=>({id:`signal-${i}-${j}`,event_key:`event-${i}-${j}`,source_type:'news',date:'2026-11-25',title:`Example ${i} announces development ${j}`,original_title:`Synthetic source ${i} ${j}`,url:`https://example.com/news/company-${i}/signal-${j}`,publisher:'Synthetic QA',summary:i===count-1&&j===perCompany-1?'needle_last_record':'Synthetic software test record.',category:j%2?'partnership':'product',sentiment:j%3?'positive':'',supporting_urls:i===0&&j===0?['https://sources.example.com/a','https://sources.example.com/a','javascript:alert(1)']:[]}))}))};
}
function boot(data){
  const nodes=new Map(),docEvents={},timers=new Map(),logos=[];let timerId=0;
  function node(id){if(!nodes.has(id))nodes.set(id,{id,innerHTML:'',textContent:'',value:'',hidden:false,disabled:false,dataset:{},style:{},attributes:{},events:{},addEventListener(event,fn){this.events[event]=fn},setAttribute(k,v){this.attributes[k]=v},removeAttribute(k){delete this.attributes[k]},replaceChildren(child){this.child=child}});return nodes.get(id)}
  node('account-data').textContent=JSON.stringify(data);
  const context=vm.createContext({URL,document:{getElementById:node,querySelectorAll(){return logos},createElement(tag){assert.equal(tag,'img');return{remove(){this.removed=true}}},addEventListener(event,fn){docEvents[event]=fn}},window:{addEventListener(){}},setTimeout(fn,delay){assert.equal(delay,180);timers.set(++timerId,fn);return timerId},clearTimeout(id){timers.delete(id)},innerWidth:1440,innerHeight:900});
  vm.runInContext(source,context,{timeout:30000});
  return {node,logos,context,run:(code)=>vm.runInContext(code,context,{timeout:30000}),event:(id,event)=>node(id).events[event](),clickSort:key=>docEvents.click({target:{closest(){return{dataset:{sort:key}}}}}),flush(){const all=[...timers.values()];timers.clear();all.forEach(fn=>fn())},pending:()=>timers.size};
}
const occurrences=(text,pattern)=>(text.match(new RegExp(pattern,'g'))||[]).length;
const data=fixture(),app=boot(data),{node,run}=app;
assert.equal(node('logRows').innerHTML,'','Full log must not render on initial load');
assert.equal(run('logData'),null,'Full log index must also be lazy');
assert.equal(occurrences(node('accounts').innerHTML,'class="company-name"'),40);
assert.equal(occurrences(node('accounts').innerHTML,'data-preview='),200,'Only five previews per company');
assert.equal(occurrences(node('coverageCards').innerHTML,'<article class="coverage-card">'),3);
assert(!node('coverageCards').innerHTML.includes('PRIVATE_UNRESOLVED_COMPANY_NAME'));
assert(!node('coverageCards').innerHTML.includes('<table'));
assert(template.includes('>Methodology</button>')&&template.includes('>Methodology</h2>'));
assert(!/Coverage [Ll]imits/.test(template));
assert(template.includes('object-fit:contain'));
node('tab-log').onclick();
assert.equal(occurrences(node('logRows').innerHTML,'<tr>'),50);
assert(node('logCount').textContent.includes('20,040'));
assert.equal(node('logPrev').disabled,true);
assert.equal(node('logNext').disabled,false);
const seen=new Set();
while(true){for(const match of node('logRows').innerHTML.matchAll(/href="https:\/\/example\.com\/news\/([^\"]+)"/g))seen.add(match[1]);if(node('logNext').disabled)break;node('logNext').onclick()}
assert.equal(seen.size,20040,'Every stored record must be reachable across pages');
assert.equal(occurrences(node('logRows').innerHTML,'<tr>'),40,'Last page must preserve the remainder');
assert(node('logCount').textContent.includes('20,001–20,040'));
node('logCompany').value='company-39';app.event('logCompany','change');
assert.equal(run('logPage'),0);assert(node('logCount').textContent.includes('of 501 matching signals'));
node('logNext').onclick();assert.equal(run('logPage'),1);
app.clickSort('title');assert.equal(run('logPage'),0,'Sort must reset to page one');
node('search').value='needle_last_record';app.event('search','input');
assert.equal(app.pending(),1);assert.equal(occurrences(node('logRows').innerHTML,'<tr>'),50,'Search must be debounced');app.flush();
assert.equal(occurrences(node('logRows').innerHTML,'<tr>'),1);assert(node('logRows').innerHTML.includes('signal-500'));
assert.equal(node('logNext').disabled,true);
node('tab-dashboard').onclick();node('search').value='notpresentanywhere';app.event('search','input');
node('tab-log').onclick();assert.equal(app.pending(),0,'Changing tabs must flush pending search');assert(node('logRows').innerHTML.includes('No signals match'));assert.equal(node('logPager').hidden,true);
node('reset').onclick();assert.equal(occurrences(node('logRows').innerHTML,'<tr>'),50);assert.equal(run('logPage'),0);
node('logSentiment').value='unknown';app.event('logSentiment','change');assert(node('logCount').textContent.includes('6,680 matching signals'));
node('logCategory').value='partnership';app.event('logCategory','change');assert.equal(run('logPage'),0);
node('reset').onclick();
node('search').value='Example';app.event('search','input');node('logNext').onclick();assert.equal(run('logPage'),0,'Pending search must show its first page before advancing');assert.equal(app.pending(),0);
assert(node('logRows').innerHTML.includes('https://sources.example.com/a'),'Supporting sources must be accessible');
assert(!node('logRows').innerHTML.includes('javascript:'));
assert.equal(occurrences(node('logRows').innerHTML,'https://sources.example.com/a'),1,'Repeated support URLs must be consolidated');
const method=node('coverageCards').innerHTML;node('search').value='Example';app.event('search','input');app.flush();assert.equal(node('coverageCards').innerHTML,method,'Methodology is run-wide');
for(const url of ['javascript:alert(1)','data:image/png;base64,AA','https://user:pass@example.com/a','https://example.com/a b','https://example.com/\\evil','https://example.com/a\n','file:///logo.png'])assert.equal(run(`safeHttpUrl(${JSON.stringify(url)})`),'');
assert.equal(run("safeHttpUrl('https://example.com/a?x=1&y=2')"),'https://example.com/a?x=1&y=2');
const logo=node('fakeLogo');logo.dataset={logo:'https://images.example.com/verified.png',domain:'example.com',name:'Example & Co',initials:'EC'};app.logos.push(logo);run('installLogos()');assert.equal(logo.child.src,'https://images.example.com/verified.png');assert.equal(logo.child.loading,'lazy');assert.equal(logo.child.alt,'Example & Co logo');logo.child.onerror();assert(logo.child.src.startsWith('https://www.google.com/s2/favicons?'));logo.child.onerror();assert.equal(logo.textContent,'EC');assert.equal(logo.child.removed,true);
const noLogo=node('noLogo');noLogo.dataset={logo:'',domain:'',name:'No Logo',initials:'NL'};app.logos.push(noLogo);run('installLogos()');assert.equal(noLogo.child,undefined);
const empty=boot(fixture(0,0));assert.equal(empty.node('logRows').innerHTML,'');empty.node('tab-log').onclick();assert(empty.node('logRows').innerHTML.includes('No signals match'));assert.equal(empty.node('logPager').hidden,true);assert.equal(occurrences(empty.node('coverageCards').innerHTML,'<article class="coverage-card">'),3);
console.log('Passed: 40 companies / 20,040 records; lazy 50-row pages, complete navigation, search/filter/sort reset, debounce and tab freshness, empty state, three Methodology cards, supporting links, safe logos and fallback.');
console.log('Scope: actual template JavaScript with document stubs; no browser layout or live network claim.');
