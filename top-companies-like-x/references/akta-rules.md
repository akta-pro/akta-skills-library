# Top Companies Like &lt;X&gt; — akta.pro rules

This skill has a known seed (the anchor company, resolved before anything
else runs) and produces a peer LIST, not a deep single-company profile —
architecturally it's closest to `company-intelligence-dashboard`'s Phase
1–4 (anchor + peer generation), crossed with `sector-analysis`'s
"retrieve a wide pool, then narrow" qualification pattern (Phase 2), but
tiered into direct/adjacent instead of a binary include/exclude.

## 1. Anchor resolution
`company_search(query: "<company name or domain>")` — never
`generate_company_list`. Never filtered by `company_type`; resolve
whatever the user named, public or private. If genuinely ambiguous, ask once rather than selecting the wrong entity.

## 2. Don't filter candidates by company type — ownership is a table field, not a retrieval gate
Earlier drafts of this skill borrowed `company-intelligence-dashboard`'s
`company_type` pre-check (filter candidates to `"private"` unless the
anchor itself is public). That default doesn't fit an "alternatives &
competitors" page: an anchor's real competitive set routinely includes
public companies, PE-owned companies, and companies that were later
acquired (the reference Vercel page itself lists Heroku, acquired by
Salesforce, as a peer) — ownership status says nothing about whether a
company is a relevant alternative. Filtering candidates by the anchor's
own `company_type` would silently exclude genuine competitors regardless
of which way it defaulted.

**Default: retrieve without any `firmographic.company_type` filter** —
candidates can be public, private, or acquired-but-still-operating.
Ownership is instead recorded per company as `company_type` in
`peer_set.json` (see `references/data-schema.md`) and surfaces in the
table as the funding-stage chip color (public/acquired → `chip-acq`).

**Exception:** if the user explicitly scopes the request by ownership
("private companies like Vercel", "public alternatives to X"), apply
`firmographic.company_type` accordingly and state the applied scope back
in one line. Absent that kind of explicit instruction, don't add the
filter on the anchor's behalf.

## 3. Industry-code selection — don't trust the anchor's own primary tag blindly
`company_data`'s `industry` section returns a `primary` code for the
anchor; feeding that straight into retrieval can be a poor fit (confirmed
live: Ramp's own primary tag was a noticeably weaker match than what
`industry_search(query: "<anchor's product_category/offering text>")`
returned). Before retrieval, run `industry_search` on the anchor's own
`product_category`/`offering` text and compare its top hit against the
anchor's own primary code. Use whichever more precisely names the
anchor's actual core business. This is a free call — always run it.

## 4. Candidate retrieval — 2× the requested peer count
Let `N` = the user's requested peer count (default 15 if unstated; the
user may ask for 10, 20, or any other reasonable number — this is a
runtime parameter, not a fixed skill variant).
```text
akta.pro:generate_company_list(
  filters: {
    "industry.industry": ["<selected code from step 3>"],
    "firmographic.operating_status": ["<resolved eligible operating status values>"]
    // NO firmographic.company_type filter by default — see §2. Add one
    // only if the user explicitly scoped the request by ownership.
  },
  limit: 25, offset: 0, sort_by: "relevance"
)
```
Include acquired/IPO statuses when the corresponding entity remains a relevant operating business and meets the explicit ownership scope; verify the actual current status. Use relevance-first discovery and, where useful, a funding-ranked secondary search to catch prominent companies. Neither retrieval sort determines final display order.
`2N + 10`, not a flat `2N` — qualification below removes some candidates
(adjacent-vertical noise, stale/duplicate entries), so retrieve enough
headroom to still land on N genuine, well-tiered peers. Use additional funding-ranked queries only where useful; do not let missing funding hide relevant public or private peers.


### Required scope and resilient retrieval
- Call `list_filters` first, then `get_filter_values` for every chosen dropdown-backed filter. The examples above are illustrative; use returned values verbatim (including operating status and ownership). If a user requests a sector within the anchor's market, resolve that sector explicitly. Use `industry_search` to compare anchor/product taxonomy and validate ListGen codes through filter values.
- Default geography is Global. For a country or named group of countries, resolve `location.hq.country` values. For a supported region, resolve `location.hq.region` or the supported more precise geographic filter from the live catalogue. Resolve the corresponding country membership for post-filter validation; for arbitrary regions (e.g. DACH), use an explicit country list. Treat geography as HQ unless the user explicitly requests a different basis; then use a supported filter or verified company-location evidence. Never silently broaden to Global, substitute a different region, or apply the anchor's HQ to the peers. The anchor itself is exempt from peer geography.
- Paginate using small pages (25 initially, shrink for transfer issues); save each raw page before processing the next. Track query ID, offset, returned and saved record counts. Check warnings for dropped filters, and fix/retry rather than trusting broader results. Advance only after counts reconcile; deduplicate by UUID and canonical entity identity across pages. Begin with max(2N+10,30) unique candidates where available. If fewer than N qualify, search additional relevant codes and pages within the same constraints; narrow the query before exceeding ListGen's reachable 500-result depth. If genuine exhaustion or scope scarcity prevents N, record why. Do not require scanning every possible match in the entire database once the target and major-player check are satisfied.
- Apply the same eligibility checks to every manually added candidate; do not add a famous competitor outside the requested geography/sector. Prefer a qualified operating acquired brand over an irrelevant independent firm; never pad.
- Treat every required call as mandatory irrespective of credits. Save raw results incrementally and record section outcomes (see data contract). Use small concurrent batches only when supported; split large multi-section responses and retry transient errors. A real permission denial, confirmed absence or persistent failure is an explicit outcome, not a reason to skip other companies. A hard tool limit can interrupt any run; keep a clearly labeled partial checkpoint instead of misrepresenting completion.

## 5. Mandatory qualification and direct/adjacent tiering
An industry code is retrieval, not proof of relevance — a broad code
returns adjacent-vertical noise (suppliers, tooling vendors, companies
that share a tag but not a workflow) ranked right next to genuine peers.
Taking the top-N unconditionally is the same "retrieval pool as final
answer" mistake diagnosed elsewhere in the akta.pro dashboard suite.

For each retrieved candidate, excluding the anchor itself:
1. Compare ListGen's own `product_category`/`name`/`website` against the
   anchor's actual business (`category`, `product_desc`, `bm_desc` already
   extracted for the anchor).
2. Classify into exactly one of:
   - **`direct`** — competes on the same core workflow as the anchor; a
     buyer evaluating the anchor would plausibly also evaluate this
     company.
   - **`adjacent`** — real overlap, but a different primary workflow or
     buying motion (e.g. a backend-as-a-service platform relative to a
     frontend-deployment anchor).
   - **`excluded`** — shares the industry code but isn't a meaningful
     alternative (a component supplier, a hyperscaler, a company that no
     longer operates independently in a comparable form).
3. If category/name alone can't decide, pull light enrichment
   (`company_data(sections=["firmographic","location"])` — the same call
   every finalist gets anyway, just run earlier for the undecided ones).
4. Report: `Retrieved R → Direct D → Adjacent A → Excluded E → Unclear U`,
   require `R = D + A + E + U`.

**Narrow to exactly N** from the `direct` + `adjacent` pool, preserving a
reasonable direct-first balance (don't let adjacent candidates crowd out
genuine direct ones just because they ranked higher on funding) — direct
peers should make up the clear majority of the final N wherever the
qualified pool supports it. If fewer than N genuinely qualify across both
tiers, use the smaller set and say so explicitly rather than padding with
`excluded`/`unclear` candidates.

**Missed-major-player check (mandatory):** after narrowing to N, check
whether any company that is unambiguously a top-tier, well-known direct
competitor of the anchor is absent — whether never retrieved, wrongly
excluded, or narrowed out despite outranking an included peer on
prominence. If so, add it in place of the weakest-fitting company (never
exceed N). Resolve it via `company_search` like any other peer — never
fabricate a UUID or firmographic data. Log the addition as `added:
<company> (reason)`.

**Reconciliation (mandatory, one line):** `Retrieved R → Direct D →
Adjacent A → Excluded E → Unclear U → Qualified (D+A) → Added X → Final N`.

### Relevance order, not funding order
`build_top_companies.py` renders peers in the exact order they appear in
`peer_set.json`'s `peers` array, grouped by tier (all `direct` peers, then
all `adjacent` peers) — it does **not** re-sort by funding. Funding is a
retrieval-stage signal only (§4's a funding sort may supplement relevance-based discovery); it plays no role in how the final
table is ordered. This matters because the page's own methodology text
says peers are "ordered by workflow proximity" — the table has to
actually be built that way for that sentence to be true.

**When writing `peer_set.json`, order each tier's peers most-similar-to-
the-anchor first**, using the same qualification judgment from steps 1–3
above (closer product/workflow overlap = earlier in the list). Funding is
a legitimate **tie-breaker** only — when two peers are judged equally
similar to the anchor, the more substantially funded one may go first.
Don't default to sorting the whole tier by funding for convenience; that
silently regresses this section's fix. If you're unsure of the relative
ordering of two peers, a rough-but-considered call is better than an
unexamined funding sort — the acceptable failure mode here is imprecise
ordering, not a wrong metric driving the order entirely.

## 6. Enrichment of the final anchor + N peers
For anchor and every included peer, in parallel:
```text
akta.pro:company_data(company: "<uuid>", sections: [
  "firmographic", "business_model", "location", "product_offering",
  "customer_profile", "industry"
])
```
Separately for every anchor and peer (no balance or subscription pre-check; attempt and record actual access errors):
```text
akta.pro:company_data(company: "<uuid>", sections: ["funding_detail"])
```
Verified 403 or missing → `funding_total_usd: null`, `funding_stage_label: null` —
the page renders an explicit "Undisclosed" state, never a fabricated
figure. Unlike `company-intelligence-dashboard`'s locked-light peer
enrichment, peers here get the SAME enrichment depth as the anchor — this
skill's whole output is a peer comparison table, so every row needs full
firmographics, not just firmographic+location.

## 7. Extraction (Claude's only two content-writing roles here)
`company_data` returns markdown. Read once per company, extract the
compact record defined in `references/data-schema.md`. No invented
facts; missing fields stay `null`/empty and render as an explicit
empty state (see data-schema.md).

**Business-model tag extraction.** `business_model` markdown describes
GTM motion and revenue model in prose. Extract into two short
controlled-vocabulary tag lists — `bm_motion_tags` (how they sell:
e.g. "PLG Self-Serve", "Enterprise Field Sales", "Channel/Partner-Led",
"Outbound Sales") and `bm_revenue_tags` (how they charge: e.g. "Usage
Based", "Subscription Recurring", "Transaction/Take Rate", "License"). A
company may carry multiple tags in either list. **Use the same tag
string for the same concept across every company in the run** — the
build script counts tag frequency verbatim to compute the dominant-motion
stat and takeaway; "PLG Self-Serve" and "PLG" counted separately would
silently split what should be one number.

**Website/logo extraction.** From `firmographic` (and any explicit akta.pro
logo field returned with it), capture `website_url` and `logo_url` when available.
Use the akta.pro values verbatim. Do not manufacture a Clearbit URL. The renderer
uses the website favicon and then initials if `logo_url` is missing or fails.

**Customer extraction.** `customer_profile` is the only source for named
customers — never infer a logo from a case-study mention in `news` or
`strategic_signal`. If the section lists real named customers, extract
them verbatim (no paraphrasing a company name). If it describes a
customer segment without naming accounts, use that description in
`customer_segment_desc` and leave `customers` empty — the page renders
this as an honest segment description, not a fabricated logo list.

## 8. CTA prompts must be dynamic (known bug class — don't reintroduce it)
The 3 "Try these prompts" suggestions in the connect modal are generated
by the build script from `meta.coverage_short_for_prompt`,
`meta.category_plural_for_prompt`, the run's `data_as_of` year, and the
computed dominant business-model motion — never hardcoded. A prior
sibling skill in this suite shipped with these prompts hardcoded to its
original reference example, so every generated page suggested the same
off-topic prompts regardless of which company or sector it was actually
about. Passing accurate, anchor-specific values for those two `meta`
fields is what prevents a repeat of that bug — don't shortcut them with
generic placeholder text.

## 9. Operating-status staleness exception
If a peer candidate would otherwise qualify and AKTA lists it
`"operating"`, a quick web check for bankruptcy/wind-down/acquisition is
warranted (this field can lag real-world status). Apply this to whichever
candidates make the final N — no need to check the full retrieved pool.
