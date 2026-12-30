# Top Companies Like &lt;X&gt; — Data Contract

## One input file, not four layers
Unlike the sector-analysis / company-intelligence-dashboard family, this
skill produces a single static SEO page (server-rendered markup, no
client-side JSON-driven charts), so it doesn't need the raw/canonical/
synthesis/output layering those skills use. Persist retrieval evidence in the run directory. The single normalized input to the renderer is `peer_set.json`, read by
`scripts/build_top_companies.py`, which owns every number, every piece of
rendered HTML, and the full schema.org payload. Claude's job is bounded to
supplying real facts and a small set of editorial strings; it never
computes a count, a percentage, a dollar figure, or a bar width.

See `references/example_peer_set.json` for a complete, valid worked
example (Vercel + 4 peers) — the same fixture used to smoke-test the build
script.

## Top-level shape
```json
{"anchor": {...}, "peers": [{...}, ...], "meta": {...}, "run": {...}}
```

## `anchor` and each entry in `peers` (company record)
```json
{
  "name": "Vercel", "slug": "vercel", "domain": "vercel.com",
  "website_url": "https://vercel.com", "logo_url": null,
  "category": "Cloud Infrastructure / Web Deployment Platform",
  "founded_year": "2015", "hq_city": "San Francisco", "hq_country": "USA",
  "company_type": "private",
  "products": ["Frontend Cloud", "Edge Functions", "AI Gateway"],
  "product_desc": "One sentence, akta.pro product_offering, not invented",
  "bm_motion_tags": ["PLG Self-Serve", "Enterprise Field Sales"],
  "bm_revenue_tags": ["Usage Based", "Subscription Recurring"],
  "bm_desc": "One sentence, akta.pro business_model, not invented",
  "funding_total_usd": 863000000,
  "funding_stage_label": "Series F",
  "funding_last_date": "2025-09",
  "funding_source_url": "https://vercel.com/blog/series-f",
  "customers": ["Nike", "Notion", "Under Armour"],
  "customer_segment_desc": null,
  "tier": "direct"
}
```
Field notes:
- `slug` optional — the script derives one from `name` if omitted.
- Prefer `domain` or `website_url`. If both are genuinely unavailable, retain an evidenced UUID and show the company name without a fabricated link. Prefer the website URL returned by akta.pro. `logo_url` is optional; when akta.pro returns one, pass it verbatim. If no logo URL is available, the renderer uses the company website favicon and then an initials fallback. Never invent a logo URL.
- `company_type`: `"private"` | `"public"` | `"acquired"`. Drives the
  funding-stage chip color (see akta-rules.md) — mandatory for peers,
  use null if genuinely unavailable; never assume the anchor is private.
- `products`: plain strings, max ~6 rendered as chips — this is a display
  cap in the script, not a retrieval limit; pass however many you
  extracted and it truncates safely.
- `bm_motion_tags` / `bm_revenue_tags`: short controlled-vocabulary phrases
  extracted from akta.pro's `business_model` markdown (see akta-rules.md
  "Business-model tag extraction"). These are the ONLY numbers-adjacent
  fields Claude can meaningfully influence indirectly — the script counts
  tag frequency across peers to pick the dominant motion, so tag
  vocabulary must be consistent (don't write "PLG" in one record and
  "Product-Led Growth / Self-Serve" in another for the same motion).
- `funding_total_usd`: number in USD, or `null` if undisclosed. Never
  guess a figure — `null` renders an explicit "Undisclosed" state.
- `funding_last_date`: `"YYYY-MM"`, or `null`.
- `funding_source_url`: optional — if the funding figure has a citable
  public source (a press release, a blog post), pass it and the dollar
  amount becomes a link. Omit rather than fabricate.
- `customers`: real, publicly-disclosed names only, extracted verbatim
  from akta.pro's `customer_profile` section — never inferred from a news
  mention or paraphrased. If a company doesn't disclose logos, leave this
  empty and use `customer_segment_desc` instead (e.g. "Primarily
  mid-market SaaS teams") — never invent a customer name.
- `tier`: peers only, required, `"direct"` or `"adjacent"` — see
  akta-rules.md for the qualification step that sets this.

## `meta` (page-level editorial + config)
```json
{
  "data_as_of": "2026-09-21",
  "date_published": null,
  "date_modified": null,
  "coverage_short": "cloud deployment, PaaS, backend infrastructure and developer tooling",
  "coverage_short_for_prompt": "cloud deployment and PaaS",
  "category_plural_for_prompt": "developer-platform",
  "eyebrow_text": "Cloud Deployment · PaaS · Developer Platforms · Vercel peer landscape",
  "subtitle_text": "One sentence describing the peer set and what the table shows.",
  "industry_prose_paragraphs": ["Paragraph 1...", "Paragraph 2..."],
  "exclusions_text": "One sentence on what's deliberately excluded and why.",
  "category_coverage_items": ["Cloud deployment & edge delivery", "PaaS", "..."],
  "direct_tier_desc": "deployment / PaaS workflows",
  "adjacent_tier_desc": "backend infra, DBaaS, cloud IDEs",
  "extra_keywords": ["cloud deployment", "PaaS", "developer platforms"],
  "canonical_url": null,
  "canonical_slug": null,
  "og_image_url": null
}
```
Field notes:
- `canonical_url`: optional, but consequential — pass this ONLY when the
  caller has a real, confirmed production URL for this page. When set,
  the page is marked `index,follow` and this exact URL is used as the
  canonical. **When omitted (the default for any preview/first-draft
  build), the script still synthesizes a URL** (from `canonical_slug` or
  a derived slug) so the schema.org `@id` fields and OG tags are
  well-formed — but marks the page `noindex,follow`, because a
  synthesized slug is never a confirmed production address. Don't set
  `canonical_url` to a guessed production URL just to make the page look
  "finished" — that's exactly the guess this field exists to prevent.
- `canonical_slug`: optional, only affects the synthesized fallback URL's
  path segment when `canonical_url` is not set. Has no effect on
  indexability.
- `data_as_of`: required, ISO date. Drives every display date on the page
  (published line, footer, schema temporalCoverage) unless overridden.
- `date_published` / `date_modified`: optional ISO dates for the
  schema.org `datePublished`/`dateModified` fields specifically. **On a
  first run, leave both `null`** — the script falls back to
  `data_as_of` for both. **On a re-render of an already-published page,
  pass the ORIGINAL `date_published` forward** (carried from the first
  run's `meta`) and let `date_modified` update to the new `data_as_of`.
  Getting this wrong silently rewrites a page's original-publish date on
  every refresh — the same class of bug already fixed once in the
  funding-ranked sibling skill.
- `coverage_short`: a few words naming the category, used in prose
  (takeaways, methodology, meta description). Should be the anchor's own
  product category, not the raw akta.pro industry code.
- `coverage_short_for_prompt` / `category_plural_for_prompt`: short,
  lower-case phrases used only to build the 3 dynamic CTA-modal prompts
  (see akta-rules.md "CTA prompts must be dynamic"). Keep these under ~6
  words each — they're substituted into a sentence template.
- `industry_prose_paragraphs`: 1–2 paragraphs, real editorial content
  about what this peer set covers and how direct/adjacent are defined for
  THIS anchor. Bounded by what the qualification step actually decided —
  don't write generic boilerplate that doesn't match the real tier
  definitions used below.
- `direct_tier_desc` / `adjacent_tier_desc`: a few words each, used in
  both the takeaways and the "Peer tiers" taxonomy card. Should describe
  the actual workflow distinction the qualification step used to tier
  companies (see akta-rules.md).
- **No field in `meta` may contain a literal `$` or `%` character** — the
  build script rejects the whole run if one does (see "Prose validation"
  below). Every number on the page must come from a company record field
  the script itself formats.

## Prose validation (mandatory, enforced by the script)
`build_top_companies.py` scans `eyebrow_text`, `subtitle_text`,
`industry_prose_paragraphs`, `exclusions_text`, `direct_tier_desc`, and
`adjacent_tier_desc` for `$` or `%` and raises before writing any output
if it finds one. This is the same "Claude never writes a number" rule
used across the akta.pro dashboard suite, enforced mechanically here
instead of via a separate merge-validator script, since this skill has no
separate synthesis phase to validate.


## Derived / computed-only (never pass these in — the script owns them)
Title, meta description, robots directive, canonical URL fallback slug
(unless `canonical_url`/`canonical_slug` is explicitly supplied),
schema.org `@graph` (publisher + anchor Organizations, Dataset, ItemList,
WebPage), keywords array, all 4 stat-strip values, all 3 takeaway
sentences, every table row's HTML, funding bar widths, the CTA-modal
prompt text, and the footer/methodology "max funding company" line. If
you find yourself wanting to pass one of these in, that's a sign the
fact belongs in a company record instead.

## Row ordering — grouped by tier, NOT sorted by funding
Anchor always renders first. Peers are grouped `direct` before
`adjacent`; **within each tier, the script preserves the exact order the
peers appear in `peer_set.json`** — it does not re-sort by funding or
anything else. That order is Claude's responsibility to get right when
writing the file: list each tier's peers most-similar-to-the-anchor
first, per akta-rules.md §5 "Relevance order, not funding order". If two
peers in the same tier come out funding-sorted in the output, the input
array was written that way — fix `peer_set.json`, not the script.

## schema.org ItemList covers peers only, not the anchor
The anchor is wired into the JSON-LD graph as its own `Organization` node
(`#anchor`) and referenced via `Dataset.about` / `WebPage.about` — it is
NOT `ItemList` position 1. `numberOfItems` and `itemListElement` cover
exactly the actual retained peers, so they match the H1's "Top N" text
and the stat strip's "Peers tracked" value without an off-by-one.


## Required completion record (all normal builds)
In addition to the original fields, include `uuid` for every company (actual resolved akta identifier), `employee_range`, `operating_status`, `legal_name`, `ownership_category`, and `hq_country_code` (resolved country value when country-scoped); use null for unavailable facts. `company_type` may be null. Include all original data fields even when unavailable, with null or empty arrays. For each company, add `retrieval` keyed by each of the seven required sections: `firmographic`, `business_model`, `location`, `product_offering`, `customer_profile`, `industry`, `funding_detail`. Each value is an object `{"status":"ok","evidence":"raw/<uuid>_firmographic.json"}`; valid terminal statuses are `ok`, `empty` (confirmed empty response), `unavailable` (actual restriction or persistent failure, include `reason`). Record pending or omit missing outcomes only in a `--partial` checkpoint. Evidence identifies a saved tool response or error; it is not a generated citation. Do not mark a section ok if its response was truncated or not saved.

Add `run`:
```json
{"requested_count":15,"geography":"Global","allowed_countries":[],"ownership_types":[],"sector":"Cloud deployment","language":"en","discovery_complete":true,"qualification_complete":true,"major_player_check":true,"candidate_pages":[{"query_id":"primary-relevance","offset":0,"returned":25,"saved":25}],"shortfall_reason":null}
```
- `allowed_countries` contains exact country values normalized for comparison (empty only for Global or a non-HQ geography with explicitly verified operating-region evidence, see next line). When non-global, prefer the resolved country codes; `hq_country_code` for every peer must match. If the request explicitly uses non-HQ geography, add `geography_basis: "operations"`, and each peer must carry `geography_evidence` with a concrete source-backed statement; never claim HQ scope in that mode. Anchor exempt. `ownership_types` contains allowed `private`/`public`/`acquired` values only when user specified ownership. `sector` describes the requested scope or anchor category. `language` defaults to `en`; user-requested alternative language applies to supplied text, while fixed table/CTA labels remain English.
- Keep a `candidate_pages` entry for every completed ListGen page with actual returned/saved counts and offset per query. Start each query at offset 0. No gaps, duplicate offsets or count mismatches; separately retain source data. Set `discovery_complete`, `qualification_complete` and `major_player_check` true only after their actual steps finish. `shortfall_reason` required when fewer than requested qualify after completing discovery; not a reason to pad. Final HTML counts reflect actual peers, not desired count. Normal build rejects incomplete execution; `--partial` explicitly marks the output and keeps it noindex. Access-denied/unavailable outcomes are surfaced in existing methodology. No extra dashboard section.
