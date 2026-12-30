# Raw file shapes (write exactly these; `examples/saronic/raw/` has a full set)

All files are compact JSON. Copy tool values verbatim. Omit a key (or leave it empty) when the tool returned nothing; the section then disappears.

## company.json (from company_search + company_data)
`uuid, name, legal, website, industry` (the company_search `product_category`), `type, founded, status, ownership, headcount_range, desc_short, revenue_estimate, valuation_estimate, hq{city,country,region}, social_profiles[{platform,url}]`
- `business_model{gtm_motion[], gtm_type, offering_type, revenue_model[{type,title,description}], distribution_channels[{type,scope,title}], marketing_channels[{type,title}], pricing[{model,description,billing_cadence}], cost_components[]}`
- `customer_segments[{title,type,primary,use_case}]`, `select_customers[]`, `scale_indicators[{type,value}]`
- `products[{name,category,description,url}]` (from `Product And Service`; fall back to `Brand`)
- `partnerships[{name,tier,type,date,description}]` (strategic_signal `Partnership`)
- `rounds[{date,round,amount,pre,investors,lead[]}]` (`pre` = Pre Money Valuation, null if absent), `investors[[name, rounds]]`, `total_funding, funding_stage, last_funding_date`
- `management[[name, designation, designation_category, overview, education, previous_companies, linkedin]]`
- `recent_moves[{date,type,text}]`, `offices[[city,type,country]]`
Long descriptions may be cut at a sentence boundary with an ellipsis. Never paraphrase.

## headcount.json
`total_employees, date, growth[[months, pct]], monthly[[date, count]], by_function[[name, count]], linkedin_username`

## traffic.json
`month "YYYY-MM", visits, bounce (0-1), ppv, time (seconds), monthly{date: visits}, sources{name: fraction}`

## reviews.json
`overall, provider, other{business_outlook, ceo, recommend (0-1), compensation_and_benefits, culture_and_values, diversity_and_inclusion, senior_management, work_life_balance (1-5)}`, `ratings[[date, rating]]` for every returned review, `reviews[{id,rating,date,title,role,loc,status,current,years,pros,cons,helpful}]` for the newest 20 (pros/cons may be cut with an ellipsis; the page links to the full review).

## social.json (social_posts is LinkedIn-only)
`total_available, posts[{id,date,reactions,comments,reposts,reshared,category,text,url}]`
`reactions` = `total_reaction_count`, or when null the sum of like, empathy, praise, appreciation, interest and funny counts. Drop a repost that has the same text as another post.

## jobs.json
`total_open` (the response `count`), `jobs[{title,location,type,level,posted,url,skills[]}]` (first 4 skills; skip descriptions).

## news.json
`total_in_window` (response `total`), `window_start`, `articles[{date,title,publisher,sentiment,code,score,url,summary}]`; `code` = the primary tag code, `score` = `newsworthiness_score`, `summary` = `ai_summary` (whole sentences, verbatim).

## extra.json (company_data: technology, company_assessment, trust_signal, mna_and_investment, plus fields from product_offering, customer_profile, strategic_signal)
Copy the returned text exactly (whole sentences; a long paragraph may be cut at a sentence boundary). Omit any block the tool did not return.
- `technology{focused, has_api, api_note, has_app, core, ai_scale, ai_label, ai_description, capabilities[{type,text}], features[{title,differentiator,text}], integrations[{title,type,text}]}`
- `why{problem_solved, differentiator, functional_benefit, outcomes[], segments[{profile,buyer,persona,trigger,cycle,motion,pain_points[],proof_points[]}]}`
- `signals{expansion[{type,text}], leadership_changes[{title,text}]}`
- `assessment{market_position, strengths[[headline,details]], weaknesses[], moats[[type,details]], risks[], highlights[], concentration{classification,text}, peers[[name,type,description]]}`
- `trust{compliance[{name,text}], regulatory[{type,title,text}], awards[{body,type,title,text}], ip[{type,title,status,text}]}`
- `mna[{date,type,target,status,website}]` (the same deal can be listed twice under different ids; the builder keeps one)

## What the builder computes
The at-a-glance strip (valuation step-up, headcount growth, website visit change, largest news category share, share of reviews rated 4-5, largest job function share, average LinkedIn reactions; values only, no sentences), post-money valuation, funding KPIs, job function (title keywords), seniority/type/location labels, skill counts, function-by-location heat map, news category from tag code, high/medium/low impact (score at least 0.85 / 0.6), review distribution and monthly averages, LinkedIn engagement per post and category, and de-duplication.

## V4 completeness and additional data contract (overrides older sample limits)

All normalized raw files preserve all returned rows before deduplication. Do not select a subset for display. The old fixture shapes are supported but a new run must include `coverage.json`. The historical Saronic files are examples of data shape, not a fresh full retrieval.

`coverage.json`: object with `limits` (`news_start`, `news_end`, `news_cap`, `industry_news_cap`, `jobs_cap`, `social_cap`, `review_cap`, `product_review_cap`; use null for no configured cap) and `endpoints`, keyed exactly as `scripts/coverage.py` REQUIRED. For company data record each section separately, not only one grouped outcome. Example:
```json
{"limits":{"news_start":"2025-12-01","news_end":"2026-12-01","news_cap":null,"industry_news_cap":null,"jobs_cap":null,"social_cap":20,"review_cap":50,"product_review_cap":50},"endpoints":{"company_search":{"status":"complete"},"company_data.firmographic":{"status":"complete"},"social_posts":{"status":"complete","pages":[{"offset":0,"received":20,"staged":20}],"terminal":"cap_reached","cap":20},"headcount_trends":{"status":"restricted","reason":"Access denied by provider","evidence":"HTTP 403: plan entitlement required"},"product_reviews.catalog":{"status":"complete","product_ids":["p1"]},"product_reviews.p1":{"status":"complete","pages":[{"offset":0,"received":8,"staged":8}],"terminal":"exhausted","total":8}}}
```
This example is intentionally incomplete; actual run must cover every required key. `pages` records pre-dedup counts, with optional `window` for nonoverlapping time slices. A completed paginated feed requires terminal `exhausted` or `cap_reached` plus actual total or cap where known. Each returned product ID must have its own endpoint status. Record actual provider error in `evidence` for `restricted`. Never create fictitious ledger outcomes to pass validation. The builder rejects unstaged/truncated rows and missing required endpoints. Partial checkpoints explicitly disclose unfinished coverage.

- `additional.json`: `{ "groups": [{"title":"Company hierarchy", "fields":[{"label":"Parent company","value":"...","url":"https://..."}]}] }`. Capture hierarchy/subsidiaries, industry taxonomy, financial estimates, and any useful firmographic or other fields not already mapped. Values are strings, numbers, booleans or simple arrays; flatten nested facts into labeled fields without losing units or dates. Skip duplicates and unavailable values.
- `industry_news.json`: same schema as `news.json`, separately sourced industry articles; do not mix with company news.
- `product_reviews.json`: `{"products":[{"id":"...","name":"...","rating":4.2,"rating_scale":5,"provider":"G2","review_count":100,"reviews":[{"id":"...","title":"...","date":"YYYY-MM-DD","rating":4,"pros":"...","cons":"...","text":"...","url":"https://..."}]}]}`. Keep every retrieved review per product; do not assume rating scale. If no product reviews, omit section.
- `research.json`: `{ "series":[{"title":"Reported quarterly revenue","unit":"USD millions","labels":["Q1 2025","Q2 2025"],"values":[10,12],"url":"https://...","source":"Official filings"}],"facts":[{"label":"Reported revenue","value":"USD 12 million","asof":"Q2 2025","url":"https://..."}] }`. Every fact/series requires evidence, date/period, units and a valid source URL. Adapt metrics to the company. Missing research is omitted.
- `insights.json`: `{"items":[{"tag":"Growth","title":"...","text":"Short evidence-based implication","url":"https://..."}],"charts":[{"title":"...","unit":"...","type":"line|bar|doughnut","labels":["..."],"values":[1],"url":"https://..."}]}`. Only source-supported concise interpretations; no unsupported extrapolation. The chart data must have equal label/value lengths. Omit empty insights.
- Add source-attributed `company.history` (`text`, `url`) only if known; add `jobs.description`, `jobs.compensation`, `jobs.provider`, and all returned skills; add `social.posts.comments` when actually provided. Preserve null engagement counts instead of substituting zero. Each news row may include `id`, `original_title`, `source_type` and a grounded category. Titles and summaries are English by default; never change underlying facts.
- Review `ratings` must include one observation per returned review with valid date/rating, and `reviews` must retain all returned review bodies; if missing a rating, use null in the corresponding positional record, not a fabricated score. Preserve provider-wide aggregate ratings separately from sample distributions.
- Missing fields are null/omitted, not "N/A", invented zeros or placeholder strings. Keep positional list slots null rather than shifting values. Normalize number strings to numbers and monetary fields to their original currency or explicit USD amounts, not an unlabeled conversion.
