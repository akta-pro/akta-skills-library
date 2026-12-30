#!/usr/bin/env node
// Unit tests against the actual template functions; no browser or live image fetches.
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('node:assert/strict');
const html = fs.readFileSync(path.join(__dirname, '../assets/portfolio_dashboard.html'), 'utf8');
function source(name) {
  const start = html.indexOf(`function ${name}(`);
  assert(start >= 0, `Missing ${name}`);
  const next = html.indexOf('\nfunction ', start + 1);
  return html.slice(start, next < 0 ? undefined : next);
}
const context = {
  URL,
  document: { createElement: tag => ({tagName:tag, className:'', textContent:''}) },
  uniqueNews: x => x,
  newsRecords: () => [
    {sourceKind:'news', sentimentClass:'Positive'},
    {sourceKind:'news', sentimentClass:'Unscored'},
    {sourceKind:'linkedin', sentimentClass:'Unscored'}
  ],
  signalRecords: () => [
    {date:'2026-11-20', sourceKind:'news', sentimentClass:'Positive', avgSentiment:1, count:1},
    {date:'2026-11-20', sourceKind:'news', sentimentClass:'Unscored', avgSentiment:null, count:10}
  ]
};
vm.createContext(context);
for (const name of ['escapeHtml','safeLogoUrl','companyLogo','handleLogoError','sentimentStats','weightedSentimentPoints']) {
  vm.runInContext(source(name), context);
}
const company = { name:'Example "Company"', logoText:'EC', logoColor:'#0B7868',
  logoUrl:'https://logos.example.test/mark.png?a=1&b=2', faviconUrl:'https://example.test/favicon.ico' };
const withLogo = context.companyLogo(company);
assert(withLogo.includes('src="https://logos.example.test/mark.png?a=1&amp;b=2"'));
assert(withLogo.includes('data-fallback="https://example.test/favicon.ico"'));
assert(withLogo.includes('Example &quot;Company&quot; logo'));
assert(context.companyLogo({...company,logoUrl:''}).includes('src="https://example.test/favicon.ico"'));
assert(!context.companyLogo({...company,logoUrl:'',faviconUrl:''}).includes('<img'));
assert(!context.companyLogo({...company,logoUrl:'javascript:alert(1)',faviconUrl:''}).includes('<img'));
assert(!context.companyLogo({...company,faviconUrl:company.logoUrl}).includes('data-fallback='));
let replacement;
const img={dataset:{fallback:'https://example.test/favicon.ico',fallbackText:'EC'},src:company.logoUrl,replaceWith:node=>{replacement=node;}};
context.handleLogoError(img);
assert.equal(img.src,'https://example.test/favicon.ico');
assert.equal(img.dataset.fallback,undefined);
assert.equal(replacement,undefined);
context.handleLogoError(img);
assert.equal(replacement.textContent,'EC');
assert.equal(replacement.className,'logo-fallback-text');
assert(/\.logo-box img\s*\{[^}]*object-fit:\s*contain/.test(html));
assert.equal((html.match(/\$\{companyLogo\(company/g)||[]).length,2);
const stats=context.sentimentStats('example');
assert.equal(stats.total,1);
assert.equal(stats.Unscored,1);
assert.equal(stats.Neutral,0);
const points=context.weightedSentimentPoints('example');
assert.equal(points[0].score,1);
assert.equal(points[0].mentions,1);
console.log('PASS: source logo priority, escaping, unsafe URLs, favicon/initials fallbacks, contain sizing, two logo placements, unscored metrics');
