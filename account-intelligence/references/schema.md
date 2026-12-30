# Input and output contract

## Run

Save UTF-8 `input.json` and all raw responses in a working run folder outside the skill. Use paths relative to that file for saved evidence. Keep the original JSON response intact; do not replace it with manually summarized counts.

Required: `as_of` (ISO date), `companies` (array; empty if all unresolved). Set `start` (ISO date) and/or `window_days` (positive integer; default 30); if both are present, they must agree. `requested_count` must equal resolved companies plus `unresolved` names. Keep unresolved names/reasons in input for traceability; the HTML does not list them in Methodology.

`limits`:
- `news_per_30_days`: null by default. A positive integer is allowed only for a user-requested per-slice cap. This is never inferred from balance or plan.
- `social_posts`: 15 raw recent posts per eligible company for the full requested period; positive integer, user adjustable.
- `fallback_threshold`: 5 distinct retained news developments by default.
- `social_for_all`: false by default; true for explicit social augmentation across all accounts.

There is no company-count maximum. An optional `profile_sections` array may narrow the default eight sections only when the user explicitly requests that narrower scope.

## Company

Set `id` (resolved opaque akta UUID), `name` and verified bare `domain`. Omit absent optional `industry`, `founded`, `hq`, `stage`, `headcount`, `funding`, `overview`; detail arrays are `leadership`, `products`, `business_model`, `customers`, `technology`. All companies remain in the dashboard, including zero-signal companies.

Set `profile_status`: complete, partial, restricted or unavailable. Set `social_status`: complete, capped, partial, restricted, unavailable or not_required, and `social_retrieved`: actual raw posts returned before screening. A `not_required` social status is rejected when fallback is required. Record actual limitations in internal `notes`.

Set `signals` to every relevant distinct development. `coverage` and `news_retrieved` are optional input assertions: the builder derives them from saved pages, and rejects assertions that disagree. News status is complete, capped, partial, restricted or unavailable. Pending pages block an ordinary final build. `--allow-partial` can create a checkpoint with status partial and `retrieval_verified: false`; it does not mark pending work complete.

### Saved profile response and logo

Each company needs `retrieval.profile`:

```json
{
  "request": {
    "company": "RESOLVED_UUID",
    "sections": ["firmographic", "location", "industry", "business_model", "management_profile", "product_offering", "customer_profile", "technology"]
  },
  "response_file": "raw/RESOLVED_UUID/profile.json"
}
```

Save the unaltered tool response in that file. Alternatively use an envelope `{ "status": "ok|partial|restricted|error", "response": <unaltered tool result>, "detail": "actual short reason" }`. Use error/restricted only for an actual failed/restricted response, not an unmade call. Missing evidence is pending. The requested company and every requested section must match.

The builder reads only the subject company's explicit `firmographic.logo_url` from structured JSON or the Firmographic section of Markdown. It validates returned identity when available and emits `logo_url`, `logo_source`, `logo_status`, `logo_detail`. Do not fabricate these fields. An input `logo_url`, if supplied, must match saved evidence. Missing or invalid logos produce an empty URL and a proper fallback, not a build failure. A company-identity mismatch is an error that must be resolved.

For inspection, `python3 scripts/normalize_logo.py --company <uuid> --input <saved-envelope.json> --output <logo.json>` extracts the same fields. The builder performs extraction automatically; no extra API call is needed.

### Saved news pages

Add `retrieval.news_slices` with every planned contiguous date slice, even before fetching. Each slice has inclusive `start`, `end`, and `pages`. Each page stores the exact request, offset, limit, and response file. See [saved-page checklist](retrieval-ledger.md) for schema, error outcomes and resume commands. Empty `pages` means unfinished, not zero news.

Retained news IDs must occur in these saved responses. Preserve all raw candidates, including excluded or duplicate articles, in the run folder. Counts are reconciled against provider totals or an explicit empty terminal page; a short page alone is insufficient.

## Signal

- `id`: actual provider article/post ID, converted to a string if numeric. If a social ID is absent, use a deterministic hash of verified source URL/date/text, never a fake provider ID.
- `event_key`: stable identity for the same evidence-backed development within the account. Reuse across publishers or social only when it is the same event; give distinct milestones distinct keys.
- `source_type`: news or linkedin. Verify LinkedIn company authorship before assigning linkedin.
- `date`: original ISO date/timestamp, preserving its source calendar date.
- `title`: concise one-line English headline naming the account, at most 120 characters. Translate when needed; preserve uncertainty.
- `original_title`: source headline or original post excerpt.
- `url`: verified original source URL when available; `publisher`: original publisher. LinkedIn is displayed as LinkedIn - Company post.
- Optional `summary`: short factual English what/so-what; `sentiment`: only source-provided positive, neutral or negative; `supporting_urls`: alternative verified source links.
- News `tags`: array of objects such as `{ "code": "SD01", "primary": true }`. Social `category`: an existing category derived from the evidence.

Do not pass credentials or inaccessible article bodies. Unsafe URLs are omitted. Do not infer sentiment or purchase intent.

## Categories and deterministic output

Mapping: SD01 product; SD02 partnership; SD03 expansion; CM01, CM02, CM05, CM06, CM07, CM09 fundraise/capital; LG01–LG04 leadership; RK01–RK08 and RC02–RC08 risk/regulatory. Prefer supported primary tags, then alphabetical code among equal primacy. Other codes stay Other. Social uses product, partnership, fundraise, leadership, expansion, risk or other. Keep this version's mapping; verify the live taxonomy only when needed.

The builder checks date bounds and merges shared event keys or identical provider IDs transitively, preferring news. Matching rewritten headlines or URLs alone do not merge records. It retains supporting links, emits `source_ids` for merged records, and computes counts and pitch themes. The agent still screens relevance and assigns semantic event keys from evidence; code does not infer facts from headlines.

Pitch uses the dominant mapped category, excluding Other. Tie order: product, partnership, fundraise, leadership, expansion, risk. It is an advisory theme, not buying intent.

The five-item account preview and 50-row Full Signal Log pages are display choices only. Every retained record remains reachable. Run-wide Methodology stays at three cards and never changes with search.
