# Run contract — data and akta calls

## Configuration and retrieval

`portfolio.json` example (dates inclusive UTC; replace sample values):
```json
{"title":"Portfolio","window_days":30,"window_start":"2026-11-01","window_end":"2026-11-30","news_limit":200,"social_limit":15,"social_threshold":5,"requested_company_count":1,"unresolved":[],"companies":[{"name":"Example","slug":"example","uuid":"ACTUAL_UUID","domain":"","industry":"","stage":""}]}
```
Use actual values only. `requested_company_count` counts distinct requested companies after alias deduplication, and equals resolved companies plus unresolved entries (`{"name":"…","reason":"…"}`). Slugs are unique lowercase alphanumeric/hyphen identifiers. The builder requires a matching inclusive day count. No company-count cap. Explicit limits must be positive integers. Defaults are 200 raw news records, 15 raw social records, and fewer than 5 overview-eligible news items; normally choose social caps of 10–20. Override when requested.

Use actual connector signatures (namespace may vary). `company_search(query=...)` resolves identity. `company_data_concise(company=uuid)` yields the company profile. Follow [the logo workflow](logo-workflow.md), including the Firmographic call when concise has no valid logo, and run `normalize_firmographics.py` to write `data/firmographics_<slug>.json`. It contains `status`, available `hq_city`, `hq_region`, `hq_country`, `employee_count`, `founded_year`, `industry`, and `logo_url`, plus `logo_status`, `logo_source`, and `logo_detail`. Missing values stay empty; preserve headcount bands as bands. `status` is `ok`, `partial`, `restricted` or `error`; record actual failure in `detail`. A successful call with missing fields is still `ok`, and a missing logo does not exclude the company.

`news_signals` takes `primary_company=uuid` if offered by the connector, otherwise `company=uuid`. Never pass both. Use `start_date`, `end_date`, `full_enrichment=true`, `group_articles=true`, `limit=min(25, remaining_cap, endpoint_max)`, `offset=0` initially. Advance by actual verified page length and retain stable bounds and scope. Save each compact page immediately, including its offset and returned count; use smaller pages to recover a truncated transfer. Continue until `min(configured_cap, provider_total)` records are saved or exhaustion is confirmed if total is unknown. Do not chase the source total beyond the configured raw cap. Reconcile IDs and counts before declaring success. Retry recoverable failures once. A true residual access restriction or failed retry must be recorded as partial, restricted, or error; never represent a truncated response as complete.

Write `data/raw_news_<slug>.json`:
```json
{"status":"ok","scope":"primary","total":null,"data":[],"pages":[]}
```
`scope` is the actual filter used (`primary` or `mentions`); `total` is the API's reported count or null if unknown. `pages` is an ordered list of `{"offset":0,"count":25}` objects (empty for zero records); the builder checks continuity and total saved count. Preserve raw article fields (e.g. `id`, `title`, `published_at`/`published_date`, `source_name`/`publisher`, `url`, `ai_summary`, `tags`, `company_mentions`, `group_id`, `sentiment`, `sentiment_score`, `newsworthiness_score`). Unwrap actual API envelope; don't invent fields. If primary filtering is server-side, trust it only when mention metadata is absent; otherwise require this UUID as primary. For mention-scoped queries require matching `is_primary`. Filter dates, dedup group/headline and retain all sentiment classes. Generic `Product & Category` is kept in full log but not curated overview or social-trigger count.

## LinkedIn fallback

Run the builder plan phase first. `socialRequired=true` requires a social call even if news failed. `social_posts(company=uuid,limit=15,offset=0)`; use the live tool's parameter schema. Current tool max 200 per request. Use one call by default, paginate only to satisfy a larger explicit cap. If the tool lacks platform/date filters, filter locally; the cap applies to raw social results, not only retained LinkedIn posts. Do not broaden the time window or fetch unrelated endpoints to fill quotas.

Write `data/raw_social_<slug>.json` with `status` and `data` (up to configured raw cap). Normalize the actual returned social records to:
```json
{"status":"ok","data":[{"id":"actual source ID","platform":"LinkedIn","published_at":"2026-11-20T09:00:00Z","text":"actual post text","url":"actual post URL or empty","classification":"actual classification or empty","is_repost":false,"is_paid":false}]}
```
Map actual post date/time to ISO 8601 UTC; if date only, use date only. Do not assume a platform if not identified by source metadata or URL. Only retain LinkedIn; if platform cannot be verified, skip. Never construct a fake post link from an ID or substitute a company homepage. Missing link stays empty. Preserve actual source ID if present. If error/restricted, write `data:[]`; if usable partial records, use `partial`.

The `--phase social` script generates `data/social_pack_<slug>.json` with in-window posts and existing relevant news. Select distinct material developments (launches, customer wins, partnerships, funding, expansion, hiring announcements, meaningful operations changes); exclude duplicates across posts and news. A post's claims are company-reported, not independent confirmation. Save a JSON array in `data/social_signals_<slug>.json` (write `[]` if no qualifying posts):
```json
[{"source_id":"s-actual-pack-id","headline":"Company announces a new integration","summary":"The company announced the integration, expanding its supported workflows.","news_type":"Product Launches & Enhancements"}]
```
Choose one supported type: Product Launches & Enhancements; Partnerships & Alliances; Geographic Expansion; Research, Development & Innovation; Technology Adoption & Disruption; Equity Fund-Raising; C-Suite Appointments & Departures; Mergers & Acquisitions; Customer Wins & Contracts; Operations; Policy & Legislative Changes; Other Company Development. Headline ≤180 characters, summary ≤500 characters; prefer one sentence. Use actual pack IDs; the script takes dates, URLs and publisher from the source, not generated content. LinkedIn has `sourceKind=linkedin`, `sentimentClass=Unscored`, `impact=Unscored`, `newsworthiness=null`. Include it in signal volume/log/overview; not in news sentiment or high-impact KPIs. No invented scores.

## Build and synthesis outputs

`dashboard_data.json` uses the original keys `meta`, `companies`, `signals`, `news` (the legacy `news` array now contains all distinct source signals). `sourceKind` distinguishes `news` vs `linkedin`. `meta.loadedArticles` is legacy total signal count; `loadedNews`/`loadedSocial` are explicit source counts. `signals` is daily rollup; `sum(count) == news.length`. `meta` includes exact window, retrieval limits, exclusions, and requested/retained counts. `companies[].coverage` records real fetch status, raw and retained counts, source total if available, cap flags, news eligibility, missing LinkedIn links and `logoStatus`; `logoSource` identifies the exact enrichment source separately from `faviconUrl`. News sentiment uses explicit source labels; missing or unknown sentiment is Unscored with null direction, excluded from the sentiment mix and timeline. The directional chart uses +1/0/−1 for classified news only. News impact: High ≥0.90, Medium ≥0.65, otherwise Low; missing score Unscored. Assume enterprise access and unlimited credits; restricted only when confirmed by retrieval.

`candidate_pack_<slug>.json` includes negative (max 8), positive (max 5), and neutral/unscored developments (max 5); read only these packs for impact synthesis. Write `data/impact_assessment_<slug>.json`:
```json
{"main_development":{"source_id":"","title":"","assessment":""},"risks":[{"source_id":"","title":"","risk":"","why_it_matters":""}],"opportunities":[{"source_id":"","title":"","opportunity":"","why_it_matters":""}],"watch_items":[{"source_id":"","title":"","watch":"","why_it_matters":""}]}
```
Use real candidate IDs and concise English; up to 3 items per bucket. Empty arrays and null main development are valid. Unscored social can only support a factual main/watch item. Source URLs remain from original data; do not fabricate a link. Rendering resolves source IDs and filters invalid/cross-company or wrong-polarity entries.
