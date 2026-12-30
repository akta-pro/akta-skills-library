# Company logos from akta MCP

## Fetch and normalize

1. Resolve the exact company with `company_search`; use its UUID for both enrichment calls. Keep the existing concise call for the company profile.
2. Save its unaltered tool response in `data/company_concise_<slug>.json`, inside `{"status":"ok","response":<actual response>}`. Record an actual `partial`, `restricted`, or `error` outcome when appropriate, with a brief `detail`; never label an MCP error as success.
3. Check `firmographic.logo_url` in that response. MCP may wrap the provider JSON in `structuredContent` or a JSON text content block. If a valid absolute HTTP(S) logo URL is absent, call `company_data(company=uuid, sections=["firmographic"])`. Save the same envelope format in `data/company_firmographic_<slug>.json`. This tool can return Markdown; retain it exactly. A successful response without a logo is missing data, not a plan restriction.
4. Normalize with the supplied script. Omit `--firmographic` only if concise already contains a valid logo:

```bash
python3 scripts/normalize_firmographics.py \
  --company ACTUAL_UUID \
  --concise data/company_concise_example.json \
  --firmographic data/company_firmographic_example.json \
  --output data/firmographics_example.json
```

The script preserves available location, headcount band, founded year and industry. It maps only the resolved company's own `firmographic.logo_url`, or the explicit `Logo URL` field within its Firmographic Markdown section. It never treats a website, social profile, product image or unrelated company's logo as the company logo. A supplied mismatching UUID or malformed response is an error to correct. The fallback call is mandatory when concise has no usable logo; a genuine failed fallback is recorded and does not stop the dashboard.

## Output and rendering

`firmographic.logo_url` → `firmographics_<slug>.json.logo_url` → `companies[].logoUrl` → the existing `companyLogo()` helper.

The normalized file also records:

- `logo_status`: `available`, `missing`, `invalid`, `restricted` or `error`.
- `logo_source`: `company_data_concise.firmographic.logo_url`, `company_data.firmographic.logo_url`, or an empty string.
- `logo_detail`: a short explanation of the actual result.

Use the exact returned URL, retaining its path and query string. Reject unsafe schemes and credential-bearing URLs. Do not guess a logo service address, API endpoint, UUID or new tool name. Do not make account-balance checks or infer paid access from an absent field. If the currently exposed MCP tools omit the field, report that observation and keep the fallback; a skill cannot make a connector return a missing field.

Use the logo in the Portfolio Monitor company row and the selected-company strip in PortCo Deep Dive. Keep the existing layout, company colors and header brand. Preserve the text-only All Signals table and the Deep Dive table without a company column.

Render in this order: akta logo URL → existing favicon fallback for the verified company domain → company initials. Keep source logos and favicons distinct in the data. Use `object-fit: contain` so wide logos remain visible. If a remote image fails, advance to the next fallback once; never retry in a loop or hide the company. Logos are external images, not embedded image bytes. The HTML's logic/charts work offline and the fallback becomes initials.

## Checks after changing this workflow

Run `python3 scripts/test_logos.py` for normalization and failure cases, `node scripts/test_logo_ui.js` for template logic, and `python3 scripts/test_portfolio.py` for pipeline regression checks. Add `--browser` to the portfolio test only when Playwright and a working browser are available; report an unavailable browser honestly. Verify a real logo field when available, missing fields, invalid URLs, failed images, both image fallbacks, and Monitor/Deep Dive placement. Label synthetic logo fixtures as tests; never present them as a successful live akta logo retrieval.
