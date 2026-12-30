# Staging contract (one fresh run directory)

All files are UTF-8 JSON. Save pages immediately after receipt/review, not as a giant combined payload. The deterministic pipeline checks the ledger and never invents missing content.

## threat.json

```json
{"sector":"Electric vehicles","geography":"United States","start":"2026-09-02","end":"2026-11-30","window_days":90,"target_count":20,"minimum_target":15,"news_cap":300,"social_cap":15,"social_trigger":5,"language":"English","selection_audit":{"structured_list_ran":true,"web_search_ran":true,"web_search_queries":["actual executed query"]},"companies":[{"slug":"example-co","name":"Example Co","uuid":"actual akta UUID","domain":"example.com"}]}
```

Use actual dates and counts; default inclusive 90 days ends today. If custom dates supplied, `window_days` must equal inclusive span. If using explicit target, set `minimum_target` to the requested count; otherwise 15. `discovery_partial:true` only when discovery was genuinely interrupted. Save no fabricated audit. The builder accepts a qualified shortfall but requires at least one company fully staged for a checkpoint.

## data/<slug>/firm.json

`{"domain":"...","sub_sector":"...","hq":"..."}` — use sourced concise facts, omit missing values; no guessed fields. Name/UUID come from config. Normalize descriptive strings to requested language, preserve names/brands.

## data/<slug>/news_<slice_start>_<offset>.json

One page per file. Example: `news_2026-09-02_0.json`. The exact `start` and `end` are the inclusive 90-day slice dates. `returned_count` must be the number actually returned by the API before deduplication, and must match all persisted rows. Include `total_available` and `has_more` only if reported, using the matching paginated result scope (otherwise null). `limit` is the actual requested page size, never greater than remaining cap.

```json
{"status":"ok","start":"2026-09-02","end":"2026-11-30","offset":0,"limit":25,"returned_count":1,"total_available":1,"records":[{"id":"source-record-id","date":"2026-11-20","original_title":"Original source headline","original_text":"Compact source summary","url":"https://example.com/article","publisher":"Publisher","relevant":true,"adverse":true,"evidence":"Specific company adverse event stated in source","title":"Concise English company-centric headline","body":"One or two factual English sentences with material context.","language_reviewed":true,"event_key":"stable-key-for-this-company-and-distinct-event","category":"legal","severity":"high"}]}
```

Every returned record must be saved with `id,date,original_title` or `original_text`, `url,publisher` where available, `relevant` and `adverse` booleans. For non-adverse rows omit the normalized signal fields. For adverse rows add all the fields shown, with genuine evidence and source URL; do not fabricate missing URLs. Mark `adverse:false` for unsupported events. Use the same `event_key` for syndicated or translated coverage of the same event (including across pages and LinkedIn), different keys for material new milestones. Review duplicates against saved keys. Unavailable page after retry: `{"status":"unavailable","start":"...","end":"...","attempts":2,"reason":"restricted|rate_limit|source_error|transfer_limit"}` (choose the real reason, not the pipe-separated literal).

## data/<slug>/social.json

Required if relevant unique news count < configured threshold. Same page format but omit start/end, `offset:0`, `limit` equal to configured social cap. Add each returned post's actual `platform` and `company_authored` boolean, and preserve post text in `original_text`. Retain all returned rows for count reconciliation; only company-authored LinkedIn within the window is eligible. Use the actual post link and event key; exclude unsupported negative claims, reposts and promotions. Unavailable response follows same retry/status contract (no date fields).

## Output
`data/dashboard_data.json` is produced by the builder only: `meta`, `companies`, `signals`, `categories`, `top_companies`, `escalation_watchlist`. Source records and internal audit never enter visible HTML. News and LinkedIn counts stay separate. A confirmed signal carries normalized title/body, date, company, severity, category, publisher, original URL and source type. No account-level coverage table. Final counts reconcile to retained evidence; no-data companies use N/A, not score 1. Checkpoint outputs use `_partial.html` and visibly identify partial coverage.

Explicit non-English request only: generate a `localized_template.html` text-only copy of the bundled template in the run directory (translate static and dynamic labels; keep IDs, DOM structure, CSS and behavior). Run `build_threat.py` to obtain deterministic generated display strings, then provide `translations.json` mapping each original `meta.breakdown_insight`, `meta.window_label`, signal `date_display`, category `label`, top-company `badge`, `foot`, bullet `text`, and watchlist `badge`, `reason`, `date_range` to the requested language. The renderer applies these exact display-string translations; never translate IDs or source URLs. Re-run after refreshing data. English runs require neither file.
