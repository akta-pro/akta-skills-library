# Required retrieval checklist

Assume enterprise access and unlimited credits. Make all required calls even if an account appears to have a lower plan; actual access responses control visibility. Do not check balances or estimate spend before running. Use the installed akta tool schemas, never invent parameters or identifiers. Use compact payloads and incremental writes, not one massive response.

| Call | Required scope / staging |
|---|---|
| `company_search` | Resolve exact entity; save identity to `company.json`. |
| `company_data` | Attempt all 16 sections: firmographic, business_model, company_assessment, trust_signal, company_hierarchy, digital_presence, financial_estimate, location, management_profile, product_offering, strategic_signal, customer_profile, industry, technology, funding_detail, mna_and_investment. Use batches of 2–4 sections or one section for large responses. Merge into `company.json`, `extra.json`, and `additional.json`. |
| `headcount_trends` | All available employee counts, histories, growth and functions. `headcount.json`. |
| `website_traffic` | All available visit, traffic-source, engagement and history fields. `traffic.json`. |
| `employee_reviews` | Paginate 50 by default; keep all fetched records and rating observations. `reviews.json`. |
| `product_reviews` | Fetch product catalog without product IDs, then retrieve each product's reviews using its returned ID; default 50 per product, configurable. `product_reviews.json`. |
| `job_posts` | All current available posts unless user caps; paginate until exhausted. `jobs.json`. |
| `social_posts` | 20 posts default, adjustable. Preserve available text, publication date, link, reaction/comment/repost fields and platform metadata. `social.json`. |
| `news_signals` (company) | Exact company UUID as `primary_company`; default previous 12 months through today, or requested dates. Group syndicated articles, retrieve enriched records in manageable pages when tone/type needed. Retain all in scope unless user caps. `news.json`. |
| `industry_search` | Resolve main industry to matching taxonomy codes using returned company industry; if no match record empty. |
| `news_signals` (industry) | Use resolved `industry` code(s) for separate industry context, same date window by default; omit only if no code can be resolved, with reason. `industry_news.json`. |
| `news_detail` | Retrieve only if article body is needed to resolve an important fact, not a blanket re-fetch of every news record. |
| `news_types` | Retrieve taxonomy when returned tags require interpretation; do not guess unknown types. |

Use actual API pagination (offset/limit, total/count, and terminal/has-more if exposed). News: start with 20–25 items per response, reduce batch or split the requested date interval when necessary. Jobs and reviews: use small enough batches to retain every returned record. Persist records and the ledger after each successful call, before issuing more calls. Do not confuse provider total with returned or retained count. For date slices, assign each page a stable window label and restart offset at zero for that slice. Avoid overlapping windows; check actual response sizes against staged sizes. If the provider reports more matching records, keep retrieving until exhausted or configured cap. Do not silently stop when an agent budget is low. A true hard execution limit can only be mitigated, not overridden.

An empty successful response is `empty`; explicit access denial is `restricted` with evidence; retry transient errors and mark unresolved `failed`/`partial`. Do not transform a timeout or empty result into a subscription message. Use the normal build only after every required item is complete, empty, genuinely restricted, or industry-news inapplicable after failed taxonomy resolution; otherwise use `--partial`. Never overwrite a good raw batch during retries.

If public financial filings, investor presentations or official disclosures are available through reliable research, add dated and sourced metrics/insights using `research.json` and `insights.json`. Use company-specific metrics appropriate to its sector; never reuse Transocean fleet, backlog, revenue, customer or acquisition information for another entity. Label reported financial numbers and provider estimates separately.
