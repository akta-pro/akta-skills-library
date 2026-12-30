# Saved retrieval evidence

Keep the input JSON and a `raw/` folder together. Save every unaltered MCP return to a separate JSON file immediately after the call. Preserve failed attempts too. Record the exact request beside its relative response filename in each company's `retrieval.news_slices`. Never manufacture page counts, totals, successful empty responses or completion flags.

```json
{
  "retrieval": {
    "news_slices": [{
      "start": "2026-11-01",
      "end": "2026-11-30",
      "pages": [{
        "offset": 0,
        "limit": 25,
        "request": {
          "primary_company": "0000031",
          "start_date": "2026-11-01",
          "end_date": "2026-11-30",
          "offset": 0,
          "limit": 25,
          "full_enrichment": true,
          "group_articles": false
        },
        "response_file": "raw/0000031/news_20261101_offset0.json"
      }]
    }]
  }
}
```

This is a schema illustration, not retrieved evidence. Use actual resolved IDs and requested dates.

## Resume the run

1. Plan consecutive, non-overlapping slices of at most 30 days across the whole requested window. There is no default company or news-count cap. Smaller slices and page sizes change transfer size only.
2. Save each completed response and update the input JSON immediately. Keep pages in request order. Advance the offset by the actual returned record count, not the requested page size. A saved failed response followed by a successful retry at the same offset is allowed; the successful retry supersedes that failure. Retain one successful response for each offset in the active manifest, and keep older raw files outside that active page list.
3. Run `python3 <skill_dir>/scripts/retrieval_ledger.py next --input <input.json> --report <retrieval-check.json>`. Continue the reported work without asking the user to approve routine pagination. Re-run after each company or batch. The first 20 queued tasks are printed for readability; the report contains every unfinished task.
4. Reconcile saved records against the provider's total. A short page does not prove exhaustion. If no total is returned, request the next page until an explicit empty response. If counts change, records repeat across pages, a response is truncated or a page is missing, refresh or repair that slice. Never mark it complete based only on the agent's claimed count.
5. Retry transient failures, observing the provider's actual rate limits. Preserve the actual error response if access remains blocked. Continue other companies. A genuine error can support an accurate partial/restricted/unavailable result; a missing page is unfinished work, not evidence of no news.
6. Run `check` with the same arguments before the final build. It exits unsuccessfully when work is pending or evidence is inconsistent. Terminal provider failures can pass this execution check while retaining incomplete data status. Only reconciled, successful retrieval receives `complete` coverage.

The helper recognizes JSON provider records under `data`, `articles`, `results` or `items`, including MCP `structuredContent` and JSON text envelopes. It prefers `structuredContent` when the text repeats the same result. It recognizes `total`, `total_count` and `total_results`. Unknown shapes are errors to resolve, never empty results. Bind each page to its exact company, dates, offset and limit; omit restrictive news filters. Keep raw files inside the run directory. Do not pass credentials.

`audit(raw, base_dir)` is the builder integration API. It returns per-company `status`, `news_retrieved`, provider `record_ids`, slice counts, `issues` and `pending` actions. Use these evidence-derived statuses and counts. Treat `pending` as unfinished; a clearly labeled intermediate snapshot can preserve progress, but must not claim verified completion. The helper does not make network calls or independently authenticate stored responses; the agent is responsible for saving the tool output unchanged and binding the recorded request correctly.

An explicitly requested `news_per_30_days` limit can produce `capped`, never `complete` solely because that limit was reached. The default is null. Preserve every fetched candidate in raw evidence, then retain every distinct relevant development in the dashboard. Display pagination and the five-item preview do not limit retrieval.
