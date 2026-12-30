#!/usr/bin/env node
// Static validation of a rendered company brief. Reports every problem at once.
const fs = require('fs');
const file = process.argv[2];
if (!file) { console.error('Usage: node verify_brief.js <html>'); process.exit(2); }
const html = fs.readFileSync(file, 'utf8');
const errors = [];
const m = html.match(/const D = (\{[\s\S]*?\});\nconst esc/);
let D;
if (!m) errors.push('Embedded data object not found');
else { try { D = JSON.parse(m[1]); } catch (e) { errors.push('Embedded data is not valid JSON: ' + e.message); } }
const staticHtml = m ? html.replace(m[1], '{}') : html;
const norm = t => String(t || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();

for (const t of ['__DATA__', '__CHARTJS__', '__TITLE__']) if (html.includes(t)) errors.push('Leftover placeholder ' + t);
if (/<script[^>]+\ssrc=/i.test(staticHtml)) errors.push('External <script src> found; the page must be self-contained');
if (/<link[^>]+href=["']https?:/i.test(staticHtml)) errors.push('External stylesheet found');
const navHtml = (staticHtml.match(/<nav[\s\S]*?<\/nav>/) || [''])[0];
if (/open web|\bllm\b|akta\.pro/i.test(navHtml)) errors.push('Source badge text found in the sidebar');
if (/\bAKTA\b|\bAkta\b/.test(staticHtml.replace(/<script>[\s\S]*?<\/script>/g, ''))) errors.push('akta must be lowercase in UI text');
if (/max-width:\s*8\d\dpx/.test((staticHtml.match(/\.hero p\{[^}]*\}/) || [''])[0])) errors.push('Hero paragraph is width-capped; it will wrap early and leave the right side empty');

// Syntax-check every inline script (catches a stray or missing brace before the user sees it)
const vm = require('vm');
for (const [, code] of html.matchAll(/<script>([\s\S]*?)<\/script>/g)) {
  try { new vm.Script(code); } catch (e) { errors.push('Inline script has a syntax error: ' + e.message); }
}
if (D) {
  if (!D.meta || !D.meta.name) errors.push('meta.name missing');
  const present = ['overview','products','technology','partnerships','funding','leadership','why','signals','assessment','trust','headcount','traffic','reviews','jobs','news','linkedin','research','product_reviews','industry_news','additional','mna','insights'].filter(k => D[k] && (!Array.isArray(D[k]) || D[k].length));
  if (!present.length) errors.push('No section has data');

  if (D.funding) for (const r of D.funding.rounds) {
    if (r.post != null && r.pre != null && r.amount != null && Math.abs(r.post-(r.pre+r.amount))>0.00001) errors.push(`Funding ${r.round}: post-money != pre-money + amount`);
  }
  if (D.reviews) {
    const s = Object.values(D.reviews.dist).reduce((a, b) => a + b, 0);
    if (s !== D.reviews.n_sample) errors.push(`Review distribution sums to ${s}, sample is ${D.reviews.n_sample}`);
    if (D.reviews.overall != null && (D.reviews.overall < 1 || D.reviews.overall > 5)) errors.push('Review rating out of range');
  }
  if (D.jobs) {
    const urls = D.jobs.rows.map(r => r.url).filter(Boolean);
    if (new Set(urls).size !== urls.length) errors.push('Duplicate job URLs');
    for (const r of D.jobs.rows) if (!D.jobs.fn_colors[r.fn] && r.fn !== 'Other') errors.push('Unknown function: ' + r.fn);
  }
  if (D.news) {
    const keys = new Set();
    for (const r of D.news.rows) {
      const k = norm(r.title);
      if (keys.has(k)) errors.push('Duplicate news headline: ' + r.title);
      keys.add(k);
      if (!D.news.colors[r.category]) errors.push('News category without a colour: ' + r.category);
    }
  }
  if (D.linkedin) {
    const keys = new Set();
    for (const p of D.linkedin.posts) {
      const k = norm(p.text);
      if (keys.has(k)) errors.push('Duplicate LinkedIn post: ' + p.text.slice(0, 60));
      keys.add(k);
    }
  }
  if (D.mna) {
    const k = new Set();
    for (const m of D.mna) { const key = norm(m.target) + '|' + m.date; if (k.has(key)) errors.push('Duplicate acquisition: ' + m.target); k.add(key); }
  }
  if (!D.methodology || !D.methodology.coverage || !D.methodology.selection || !D.methodology.limits) errors.push("Methodology cards missing");
  if (D.glance) for (const x of D.glance.tiles) if (!x.v || !x.l) errors.push('At-a-glance tile missing value or label');
  if (D.headcount && D.headcount.values.length !== D.headcount.dates.length) errors.push('Headcount dates/values length mismatch');
  if (D.traffic && D.traffic.labels.length !== D.traffic.values.length) errors.push('Traffic labels/values length mismatch');
}
if (errors.length) { console.error('VERIFY FAILED'); errors.forEach(e => console.error('- ' + e)); process.exit(1); }
console.log('VERIFY PASSED');
