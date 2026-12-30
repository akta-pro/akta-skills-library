#!/usr/bin/env node
const fs = require('fs');

const file = process.argv[2];
if (!file) {
  console.error('Usage: node scripts/verify.js <portfolio_monitor.html>');
  process.exit(2);
}

const html = fs.readFileSync(file, 'utf8');
const errors = [];
const safeImageUrl = value => {
  if (typeof value !== 'string' || /[\u0000-\u0020\u007f\\]/.test(value)) return false;
  try { const u = new URL(value); return ['http:','https:'].includes(u.protocol) && !!u.hostname && !u.username && !u.password; } catch (_) { return false; }
};

if (html.includes('/* POPULATE_DATA_HERE */')) errors.push('Leftover data marker');

if (/chart\.js|chart\.umd|cdn\.jsdelivr/i.test(html)) {
  errors.push('Chart.js / cdn.jsdelivr reference found — this template must be self-contained');
}
if (/clearChartLegendFilters\s*\(/.test(html)) {
  errors.push('Legacy clearChartLegendFilters call found — page filters must not depend on missing shared state');
}
if (/portfolio-table[\s\S]{0,200}min-width:\s*1[1-9]\d{2}px/i.test(html)) {
  errors.push('Portfolio table still has a forced desktop min-width that can cause horizontal scrolling');
}
if (/Math\.max\(30,\s*state\.monitor\.windowDays\)/.test(html)) {
  errors.push('Legacy forced 30-day minimum found in portfolio sentiment timeline');
}
if (/const\s+insightWindows\s*=\s*\[/.test(html)) {
  errors.push('Hardcoded Deep Dive insight window presets found; insights must use the exact active window');
}
if (/windowDays:\s*90/.test(html)) {
  errors.push('Hardcoded 90-day page state found; active window must initialize from dashboard metadata');
}

if (/DATA\.(?:news|signals)\s*=\s*DATA\.(?:news|signals)\.filter\([^\n]*(?:Positive|Negative)/.test(html)) {
  errors.push('Sentiment pre-filter found in rendered dashboard — Neutral signals must remain surfaced');
}
for (const callout of ['Methodology &amp; coverage', 'Coverage', 'Signal selection', 'Interpretation']) {
  if (!html.includes(callout)) errors.push(`Missing portfolio monitoring callout: ${callout}`);
}

const scriptMatch = html.match(/<script id="dashboardData" type="application\/json">([\s\S]*?)<\/script>/);

// "fund" check is scoped to the template shell only (everything outside the
// injected data island) -- a news headline legitimately mentioning "fund"
// or "funding" is real content, not a template regression, and should not
// fail verification.
const shellOnly = scriptMatch ? html.replace(scriptMatch[0], '') : html;
if (/\bfund\b/i.test(shellOnly)) {
  errors.push('Occurrence of "fund" found in template shell — this dashboard has no fund tab/column/logic');
}

const monitorBody = shellOnly.slice(shellOnly.indexOf('function renderMonitor()'), shellOnly.indexOf('function kpiCard('));
if (/\$\{renderCoverage\(/.test(monitorBody)) errors.push('Coverage must not appear on Portfolio Monitor');
if ((shellOnly.match(/\$\{renderCoverage\(/g) || []).length !== 1 || !/function renderMethodology\(\)[\s\S]*?\$\{renderCoverage\(\)\}/.test(shellOnly)) errors.push('Coverage must render once, on Methodology only');
const navRoutes = [...shellOnly.matchAll(/<button class="nav-tab[^"]*" data-route="([^"]+)"/g)].map(m=>m[1]);
if (navRoutes.join(',') !== 'monitor,deep-dive,methodology,signals') errors.push('Incorrect navigation order');
for (const label of ['News cap','Social cap','Social trigger','News fetched','Social fetched','cap reached']) {
  if (shellOnly.includes(label)) errors.push(`Internal retrieval detail in visible template: ${label}`);
}
if (!/showCompany:\s*false, limit: state\.deep\.tableLimit/.test(shellOnly)) errors.push('Deep Dive must not show company column');
if (!/showCompany:\s*true, limit: cfg\.tableLimit/.test(shellOnly)) errors.push('All Signals must show company column');
if (!scriptMatch) {
  errors.push('No <script id="dashboardData" type="application/json"> block found');
} else {
  let data;
  try {
    data = JSON.parse(scriptMatch[1]);
  } catch (e) {
    errors.push(`dashboardData block is not valid JSON: ${e.message}`);
  }
  if (data) {
    for (const key of ['meta', 'companies', 'signals', 'news']) {
      if (!(key in data)) errors.push(`DATA missing top-level key: ${key}`);
    }
    const companies = data.companies || [];
    const news = data.news || [];
    const signals = data.signals || [];

    const companyIds = new Set(companies.map(c => c.id));
    if (companyIds.size !== companies.length) errors.push('Duplicate company IDs');
    for (const c of companies) {
      if (!Number(c.loadedCount || 0)) {
        errors.push(`Company ${c.id} has zero loaded signals and should have been excluded from the dashboard`);
      }
      if (!['available','missing','invalid','restricted','error'].includes(c.coverage?.logoStatus)) errors.push(`Missing logo retrieval outcome ${c.id}`);
      if (c.logoUrl && !safeImageUrl(c.logoUrl)) errors.push(`Invalid logo URL ${c.id}`);
      if (c.faviconUrl && !safeImageUrl(c.faviconUrl)) errors.push(`Invalid favicon URL ${c.id}`);
      if ((c.coverage?.logoStatus === 'available') !== Boolean(c.logoUrl)) errors.push(`Logo outcome mismatch ${c.id}`);
      if (c.logoUrl && !['company_data_concise.firmographic.logo_url','company_data.firmographic.logo_url'].includes(c.logoSource)) errors.push(`Missing logo provenance ${c.id}`);
    }

    const newsIds = new Set();
    for (const n of news) {
      if (newsIds.has(n.id)) errors.push(`Duplicate news ID: ${n.id}`);
      newsIds.add(n.id);
      if (!companyIds.has(n.companyId)) errors.push(`News item ${n.id} points to unknown companyId ${n.companyId}`);
      for (const k of ['headline', 'publishedAt', 'publisher']) {
        if (!n[k]) errors.push(`News item ${n.id} missing ${k}`);
      }
    }

    for (const n of news) {
      if (!['news','linkedin'].includes(n.sourceKind)) errors.push(`Invalid source kind ${n.id}`);
      if (n.sentimentClass === 'Unscored' && n.sentiment !== null) errors.push(`Unscored direction must be null ${n.id}`);
      if (n.url && !/^https?:\/\//i.test(n.url)) errors.push(`Invalid source URL ${n.id}`);
      if (n.sourceKind === 'linkedin' && (n.sentimentClass !== 'Unscored' || n.impact !== 'Unscored' || n.newsworthiness !== null || !n.publisher.toLowerCase().includes('linkedin'))) errors.push(`Invalid LinkedIn attribution/scoring ${n.id}`);
    }
    if (signals.reduce((sum,s)=>sum+s.count,0) !== news.length) errors.push('Rollup count mismatch');
    for (const c of companies) {
      const cn = news.filter(n=>n.companyId===c.id);
      const cov = c.coverage;
      if (!cov || c.loadedCount !== cn.length || cov.newsRetained !== cn.filter(n=>n.sourceKind==='news').length || cov.socialRetained !== cn.filter(n=>n.sourceKind==='linkedin').length) errors.push(`Coverage mismatch ${c.id}`);
      else {
        if(cov.newsFetched > data.meta.newsLimit || cov.socialFetched > data.meta.socialLimit) errors.push(`Cap exceeded ${c.id}`);
        if(cov.overviewEligibleNews < data.meta.socialThreshold && cov.socialStatus === 'not_required') errors.push(`Skipped applicable social call ${c.id}`);
        if(cov.overviewEligibleNews >= data.meta.socialThreshold && cov.socialStatus !== 'not_required') errors.push(`Unexpected social call ${c.id}`);
      }
    }
    if (data.meta.loadedNews !== news.filter(n=>n.sourceKind==='news').length || data.meta.loadedSocial !== news.filter(n=>n.sourceKind==='linkedin').length) errors.push('Source count mismatch');
    if (data.meta.requestedCompanyCount !== companies.length + (data.meta.excludedCompanies || []).length) errors.push('Requested company reconciliation failed');
    for (const s of signals) {
      if (!companyIds.has(s.companyId)) errors.push(`Signal on ${s.date} points to unknown companyId ${s.companyId}`);
    }

    if (data.meta) {
      if (data.meta.loadedArticles !== news.length) {
        errors.push(`meta.loadedArticles (${data.meta.loadedArticles}) !== news.length (${news.length})`);
      }
      const expectedSourceTotal = companies.reduce((sum, c) => sum + (c.sourceTotal || 0), 0);
      if (data.meta.sourceTotalArticles !== expectedSourceTotal) {
        errors.push(`meta.sourceTotalArticles (${data.meta.sourceTotalArticles}) !== sum(companies[].sourceTotal) (${expectedSourceTotal})`);
      }

      const windowDays = Number(data.meta.defaultWindowDays);
      if (!Number.isInteger(windowDays) || windowDays <= 0) {
        errors.push(`meta.defaultWindowDays must be a positive integer; got ${data.meta.defaultWindowDays}`);
      }
      const parseDateOnly = (value) => {
        if (!/^\d{4}-\d{2}-\d{2}$/.test(String(value || ''))) return null;
        const d = new Date(`${value}T00:00:00Z`);
        return Number.isNaN(d.getTime()) ? null : d;
      };
      const windowStart = parseDateOnly(data.meta.windowStart);
      const windowEnd = parseDateOnly(data.meta.windowEnd);
      if (!windowStart) errors.push(`Invalid or missing meta.windowStart: ${data.meta.windowStart}`);
      if (!windowEnd) errors.push(`Invalid or missing meta.windowEnd: ${data.meta.windowEnd}`);
      if (windowStart && windowEnd) {
        if (windowStart > windowEnd) errors.push('meta.windowStart is after meta.windowEnd');
        const expectedDays = Math.floor((windowEnd - windowStart) / 86400000) + 1;
        if (Number.isInteger(windowDays) && windowDays > 0 && expectedDays !== windowDays) {
          errors.push(`meta.defaultWindowDays (${windowDays}) !== inclusive meta window (${expectedDays} days)`);
        }
        for (const n of news) {
          const day = parseDateOnly(String(n.publishedAt || '').slice(0, 10));
          if (!day || day < windowStart || day > windowEnd) {
            errors.push(`News item ${n.id} falls outside canonical window ${data.meta.windowStart}..${data.meta.windowEnd}`);
          }
        }
        for (const sig of signals) {
          const day = parseDateOnly(String(sig.date || '').slice(0, 10));
          if (!day || day < windowStart || day > windowEnd) {
            errors.push(`Signal on ${sig.date} falls outside canonical window ${data.meta.windowStart}..${data.meta.windowEnd}`);
          }
        }
      }

      if (Number(data.meta.retainedCompanyCount) !== companies.length) {
        errors.push(`meta.retainedCompanyCount (${data.meta.retainedCompanyCount}) !== companies.length (${companies.length})`);
      }
      const requested = Number(data.meta.requestedCompanyCount);
      if (!Number.isInteger(requested) || requested < companies.length) {
        errors.push(`meta.requestedCompanyCount must be an integer >= retained companies; got ${data.meta.requestedCompanyCount}`);
      }
    }

    // Regression check: a company with negative news should have either a
    // Claude-assessed risk or a deterministic fallback risk item — never a
    // silently empty risk panel next to a nonzero Negative count.
    const negCountByCompany = {};
    for (const n of news) {
      if (n.sentimentClass === 'Negative' && n.newsType !== 'Product & Category') {
        negCountByCompany[n.companyId] = (negCountByCompany[n.companyId] || 0) + 1;
      }
    }
    for (const c of companies) {
      const negCount = negCountByCompany[c.id] || 0;
      const riskCount = (c.impactAnalysis && c.impactAnalysis.risks || []).length;
      if (negCount > 0 && riskCount === 0) {
        errors.push(`Company ${c.id} has ${negCount} negative articles but zero risk items (Claude or fallback)`);
      }
    }

    for (const c of companies) {
      for (const bucket of ['risks', 'opportunities', 'watchItems']) {
        const items = (c.impactAnalysis && c.impactAnalysis[bucket]) || [];
        for (const item of items) {
          if (!news.some(n => n.companyId === c.id && n.id === item.source_id)) errors.push(`Company ${c.id}: assessment has unresolved evidence`);
          if (item.url && !/^https?:\/\//i.test(item.url)) errors.push(`Invalid source URL in ${c.id}`);
        }
      }
    }
  }
}

if (errors.length) {
  console.error('VERIFY FAILED');
  for (const e of errors) console.error(`- ${e}`);
  process.exit(1);
}
console.log('VERIFY PASSED');
