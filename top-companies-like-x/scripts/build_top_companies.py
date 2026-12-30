#!/usr/bin/env python3
"""
build_top_companies.py — deterministic renderer for the "Top N <Company>
Alternatives & Competitors" peer-landscape page.

Python owns every computed number, formatted metric, table row, takeaway,
and schema.org payload. The input JSON supplies source facts plus bounded
editorial strings.

Usage:
    python3 build_top_companies.py \
      --input peer_set.json \
      --template ../assets/top_companies_like.html \
      --out OUT.html
"""

import argparse
import html
import json
import math
import re
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote, urlparse

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
ALLOWED_COMPANY_TYPES = {"private", "public", "acquired"}
FORBIDDEN_CHARS_IN_PROSE = ("$", "%")


# ---------------------------------------------------------------------------
# formatting / URL helpers
# ---------------------------------------------------------------------------

def esc(value):
    return html.escape(str(value), quote=True) if value is not None else ""


def slugify(value):
    value = re.sub(r"[^a-z0-9]+", "-", str(value).lower()).strip("-")
    return re.sub(r"-+", "-", value)


def fmt_date_display(iso_date):
    d = datetime.strptime(iso_date, "%Y-%m-%d").date()
    return f"{MONTHS[d.month - 1]} {d.day}, {d.year}"


def fmt_month_display(iso_month):
    if not iso_month:
        return None
    try:
        d = datetime.strptime(str(iso_month), "%Y-%m")
    except ValueError:
        return str(iso_month)
    return f"{MONTHS[d.month - 1]} {d.year}"


def fmt_usd(value):
    if value is None:
        return None
    value = float(value)
    if value >= 1e9:
        b = value / 1e9
        s = f"{b:.2f}".rstrip("0").rstrip(".")
        if "." not in s and b < 10:
            s = f"{b:.1f}"
        return f"${s}B"
    if value >= 1e6:
        m = value / 1e6
        s = f"{m:.1f}"
        if s.endswith(".0"):
            s = s[:-2]
        return f"${s}M"
    if value >= 1e3:
        return f"${value / 1e3:.0f}K"
    return f"${value:.0f}"


def fmt_usd_total(total, any_unknown):
    display = fmt_usd(total) or "$0"
    return display + ("+" if any_unknown else "")


def normalize_http_url(value):
    """Return an http(s) URL or None. Bare domains are promoted to https."""
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    if "://" not in raw:
        raw = "https://" + raw.lstrip("/")
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or "." not in parsed.hostname or any(c.isspace() for c in raw):
        return None
    return raw


def company_site_url(company):
    return normalize_http_url(company.get("website_url")) or normalize_http_url(company.get("domain"))


def company_hostname(company):
    url = company_site_url(company)
    if url:
        host = urlparse(url).hostname
        if host:
            return host.lower().removeprefix("www.")
    domain = str(company.get("domain") or "").strip().lower()
    return re.sub(r"^www\.", "", domain)


def google_favicon_url(company):
    host = company_hostname(company)
    if not host:
        return ""
    return f"https://www.google.com/s2/favicons?domain={quote(host, safe='')}&sz=128"


# ---------------------------------------------------------------------------
# validation
# ---------------------------------------------------------------------------

def require(condition, message, errors):
    if not condition:
        errors.append(message)


def valid_iso_date(value):
    if not value:
        return False
    try:
        datetime.strptime(str(value), "%Y-%m-%d")
        return True
    except ValueError:
        return False


def valid_iso_month(value):
    if not value:
        return False
    try:
        datetime.strptime(str(value), "%Y-%m")
        return True
    except ValueError:
        return False


def check_prose_field(name, value, errors):
    """Free-text meta fields must not carry computed currency/percentage claims."""
    if value is None:
        return
    if not isinstance(value, str):
        errors.append(f"meta.{name} must be a string")
        return
    if any(ch in value for ch in FORBIDDEN_CHARS_IN_PROSE):
        errors.append(
            f"meta.{name} contains '$' or '%' — computed figures belong in structured fields, not editorial prose"
        )


def validate_company(company, label, errors, require_tier=False):
    require(isinstance(company, dict), f"{label} must be an object", errors)
    if not isinstance(company, dict):
        return
    require(bool(company.get("name")), f"{label}.name is required", errors)
    require(bool(company.get("uuid")) or bool(company_site_url(company)), f"{label} requires a stable UUID or valid website", errors)
    if require_tier:
        require(company.get("tier") in ("direct", "adjacent"), f"{label}.tier must be 'direct' or 'adjacent'", errors)
    company_type = company.get("company_type")
    if company_type is not None:
        require(company_type in ALLOWED_COMPANY_TYPES, f"{label}.company_type must be private, public, or acquired", errors)
    funding = company.get("funding_total_usd")
    if funding is not None:
        require(isinstance(funding, (int, float)) and not isinstance(funding, bool) and math.isfinite(funding) and funding >= 0,
                f"{label}.funding_total_usd must be a non-negative number or null", errors)
    last_month = company.get("funding_last_date")
    if last_month is not None:
        require(valid_iso_month(last_month), f"{label}.funding_last_date must be YYYY-MM or null", errors)
    logo_url = company.get("logo_url")
    if logo_url:
        require(bool(normalize_http_url(logo_url)), f"{label}.logo_url must be an http(s) URL", errors)
    source_url = company.get("funding_source_url")
    if source_url:
        require(bool(normalize_http_url(source_url)), f"{label}.funding_source_url must be an http(s) URL", errors)


REQUIRED_SECTIONS = ("firmographic", "business_model", "location", "product_offering", "customer_profile", "industry", "funding_detail")
REQUIRED_FIELDS = ("name", "uuid", "domain", "website_url", "logo_url", "category", "founded_year", "hq_city", "hq_country", "hq_country_code", "company_type", "employee_range", "operating_status", "legal_name", "ownership_category", "products", "product_desc", "bm_motion_tags", "bm_revenue_tags", "bm_desc", "funding_total_usd", "funding_stage_label", "funding_last_date", "funding_source_url", "customers", "customer_segment_desc")


def validate_run(payload, partial=False):
    errors = []
    run = payload.get("run")
    if not isinstance(run, dict):
        return ["run completion record is required"]
    peers = payload.get("peers", [])
    count = run.get("requested_count")
    valid_count = type(count) is int and count > 0
    require(valid_count, "run.requested_count must be a positive integer", errors)
    if valid_count:
        require(len(peers) <= count, "more peers than requested", errors)
        if len(peers) < count and not partial:
            require(bool(str(run.get("shortfall_reason") or "").strip()), "qualified peer shortfall must have a reason", errors)
    for k in ("discovery_complete", "qualification_complete", "major_player_check"):
        if not partial:
            require(run.get(k) is True, f"run.{k} must be true for a normal build", errors)
    geography = run.get("geography")
    require(isinstance(geography, str) and bool(geography.strip()), "run.geography is required", errors)
    require(isinstance(run.get("sector"), str) and bool(run["sector"].strip()), "run.sector is required", errors)
    countries = run.get("allowed_countries")
    require(isinstance(countries, list) and all(isinstance(c, str) and c.strip() for c in countries), "run.allowed_countries must be a list of resolved country values", errors)
    scope = {c.strip().casefold() for c in countries or [] if isinstance(c, str)}
    ownership = run.get("ownership_types")
    require(isinstance(ownership, list) and all(x in ALLOWED_COMPANY_TYPES for x in ownership), "run.ownership_types must be a list of allowed types", errors)
    regional = isinstance(geography, str) and geography.strip().casefold() != "global"
    basis = run.get("geography_basis", "hq")
    require(basis in ("hq", "operations"), "unsupported geography_basis", errors)
    if regional and basis == "hq":
        require(bool(scope), "non-global HQ scope must have resolved countries", errors)
    pages = run.get("candidate_pages")
    require(isinstance(pages, list) and (partial or bool(pages)), "candidate-page ledger required", errors)
    expected = {}
    for idx, page in enumerate(pages if isinstance(pages, list) else []):
        if not isinstance(page, dict):
            errors.append(f"candidate_pages[{idx}] must be an object"); continue
        q, off, ret, saved = (page.get(k) for k in ("query_id", "offset", "returned", "saved"))
        if not (isinstance(q, str) and q.strip() and all(type(x) is int and x >= 0 for x in (off, ret, saved))):
            errors.append(f"candidate_pages[{idx}] invalid query/offset/counts"); continue
        require(ret == saved, f"candidate_pages[{idx}] transfer mismatch: returned {ret}, saved {saved}", errors)
        require(off == expected.get(q, 0), f"candidate_pages[{idx}] pagination gap or duplicate offset", errors)
        require(expected.get(q) != -1, f"candidate_pages[{idx}] page after empty result", errors)
        expected[q] = off + ret if ret else -1
    seen_ids = set()
    for index, c in enumerate([payload["anchor"]] + peers):
        label = "anchor" if index == 0 else f"peers[{index-1}]"
        uid = c.get("uuid")
        require(isinstance(uid, str) and bool(uid.strip()), f"{label}.uuid required", errors)
        if isinstance(uid, str):
            require(uid not in seen_ids, f"{label} duplicates UUID {uid}", errors); seen_ids.add(uid)
        if index and regional:
            if basis == "hq":
                require(str(c.get("hq_country_code") or "").strip().casefold() in scope, f"{label} is outside or unverified for requested geography", errors)
            else:
                require(bool(str(c.get("geography_evidence") or "").strip()), f"{label} lacks operating-region evidence", errors)
        if index and ownership:
            require(c.get("company_type") in ownership, f"{label} violates requested ownership", errors)
        if not partial:
            for field in REQUIRED_FIELDS:
                require(field in c, f"{label}.{field} missing (use null for verified missing facts)", errors)
        retrieval = c.get("retrieval")
        if not isinstance(retrieval, dict):
            if not partial: errors.append(f"{label}.retrieval missing")
            continue
        for section in REQUIRED_SECTIONS:
            record = retrieval.get(section)
            if not isinstance(record, dict):
                if not partial: errors.append(f"{label}.{section} not attempted or not saved")
                continue
            status = record.get("status")
            if partial and status == "pending": continue
            require(status in ("ok", "empty", "unavailable"), f"{label}.{section} has invalid/incomplete status", errors)
            require(isinstance(record.get("evidence"), str) and bool(record["evidence"].strip()), f"{label}.{section} needs saved evidence", errors)
            if status == "unavailable":
                require(bool(str(record.get("reason") or "").strip()), f"{label}.{section} requires actual error reason", errors)
        for field in ("products", "bm_motion_tags", "bm_revenue_tags", "customers"):
            if field in c:
                require(isinstance(c[field], list) and all(isinstance(x, str) for x in c[field]), f"{label}.{field} must be an array of strings", errors)
    return errors


def validate_payload(payload, partial=False):
    errors = []
    require(isinstance(payload, dict), "input must be a JSON object", errors)
    if not isinstance(payload, dict):
        return errors

    anchor = payload.get("anchor")
    peers = payload.get("peers")
    meta = payload.get("meta")
    validate_company(anchor, "anchor", errors, require_tier=False)
    require(isinstance(peers, list) and len(peers) >= 1, "peers must contain at least 1 company", errors)
    require(isinstance(meta, dict), "meta must be an object", errors)

    if isinstance(peers, list):
        for i, peer in enumerate(peers):
            validate_company(peer, f"peers[{i}]", errors, require_tier=True)

        seen = set()
        anchor_key = company_hostname(anchor or {}) or str((anchor or {}).get("name") or "").strip().lower()
        for i, peer in enumerate(peers):
            if not isinstance(peer, dict):
                continue
            key = company_hostname(peer) or str(peer.get("name") or "").strip().lower()
            require(bool(key), f"peers[{i}] has no stable identity", errors)
            if key:
                require(key != anchor_key, f"peers[{i}] duplicates the anchor company", errors)
                require(key not in seen, f"peers[{i}] duplicates another peer ({key})", errors)
                seen.add(key)

    if isinstance(meta, dict):
        required_meta = (
            "data_as_of", "coverage_short", "coverage_short_for_prompt",
            "category_plural_for_prompt", "eyebrow_text", "subtitle_text",
            "industry_prose_paragraphs", "exclusions_text", "category_coverage_items",
            "direct_tier_desc", "adjacent_tier_desc",
        )
        for key in required_meta:
            require(key in meta, f"meta.{key} is required", errors)
        require(valid_iso_date(meta.get("data_as_of")), "meta.data_as_of must be YYYY-MM-DD", errors)
        for key in ("date_published", "date_modified"):
            if meta.get(key) is not None:
                require(valid_iso_date(meta.get(key)), f"meta.{key} must be YYYY-MM-DD or null", errors)
        for key in ("coverage_short", "coverage_short_for_prompt", "category_plural_for_prompt",
                    "eyebrow_text", "subtitle_text", "exclusions_text",
                    "direct_tier_desc", "adjacent_tier_desc"):
            require(isinstance(meta.get(key), str) and bool(meta.get(key).strip()), f"meta.{key} must be a non-empty string", errors)
        require(isinstance(meta.get("industry_prose_paragraphs"), list) and len(meta.get("industry_prose_paragraphs") or []) >= 1,
                "meta.industry_prose_paragraphs must contain at least one paragraph", errors)
        require(isinstance(meta.get("category_coverage_items"), list) and len(meta.get("category_coverage_items") or []) >= 1,
                "meta.category_coverage_items must contain at least one item", errors)

        for field in ("eyebrow_text", "subtitle_text", "exclusions_text", "direct_tier_desc", "adjacent_tier_desc"):
            check_prose_field(field, meta.get(field), errors)
        for paragraph in meta.get("industry_prose_paragraphs") or []:
            check_prose_field("industry_prose_paragraphs", paragraph, errors)

        canonical = meta.get("canonical_url")
        if canonical:
            require(bool(normalize_http_url(canonical)), "meta.canonical_url must be an http(s) URL", errors)
        og_image = meta.get("og_image_url")
        if og_image:
            require(bool(normalize_http_url(og_image)), "meta.og_image_url must be an http(s) URL", errors)

    if not errors:
        errors.extend(validate_run(payload, partial=partial))
    return errors


# ---------------------------------------------------------------------------
# row rendering
# ---------------------------------------------------------------------------

def render_product_chips(products):
    products = [p for p in (products or []) if p]
    if not products:
        return '<span class="demo-sub">Not available</span>'
    return "".join(f'<span class="chip chip-prod">{esc(p)}</span>' for p in products[:6])


def render_bm_chips(motion_tags, revenue_tags):
    motion_tags = [t for t in (motion_tags or []) if t]
    revenue_tags = [t for t in (revenue_tags or []) if t]
    if not motion_tags and not revenue_tags:
        return '<span class="demo-sub">Not available</span>'
    out = "".join(f'<span class="chip chip-bm">{esc(t)}</span>' for t in motion_tags)
    out += "".join(f'<span class="chip chip-rev">{esc(t)}</span>' for t in revenue_tags)
    return out


def render_customers(customers, segment_desc):
    customers = [c for c in (customers or []) if c]
    if not customers:
        text = segment_desc or "No publicly disclosed customer logos"
        return f'<div class="customer-list">{esc(text)}</div>'
    shown = customers[:5]
    extra = len(customers) - len(shown)
    out = f'<div class="customer-list">{esc(" · ".join(shown))}'
    if extra > 0:
        out += f'<span class="customer-more">+{extra} more publicly named</span>'
    out += "</div>"
    return out


def render_funding_cell(company, is_anchor, max_funding):
    total = company.get("funding_total_usd")
    stage_label = company.get("funding_stage_label")
    company_type = company.get("company_type")
    last_month = fmt_month_display(company.get("funding_last_date"))
    source_url = normalize_http_url(company.get("funding_source_url"))

    if is_anchor:
        stage_class = "ok"
    elif company_type in ("public", "acquired"):
        stage_class = "acq"
    else:
        stage_class = "stage"

    parts = []
    if total is not None:
        display = fmt_usd(total)
        if source_url:
            parts.append(
                f'<div class="metric-value"><a href="{esc(source_url)}" target="_blank" rel="noopener">'
                f'{esc(display)} &#8599;</a></div>'
            )
        else:
            parts.append(f'<div class="metric-value">{esc(display)}</div>')
    else:
        parts.append('<div class="metric-value no-data">Undisclosed</div>')

    if not stage_label and company_type in ("public", "acquired"):
        stage_label = company_type.title()
    if stage_label:
        parts.append(f'<span class="chip chip-{stage_class}">{esc(stage_label)}</span>')

    if total is not None and total > 0 and max_funding:
        pct = max(2.0, min(100.0, round(total / max_funding * 100, 1)))
        parts.append(f'<div class="bar-track"><div class="bar-fill" style="width:{pct}%"></div></div>')

    if last_month:
        parts.append(f'<div class="fund-meta">Last &middot; {esc(last_month)}</div>')

    return "\n              ".join(parts)


def render_row(company, rank, is_anchor, max_funding):
    slug = company.get("slug") or slugify(company["name"])
    name = company["name"]
    initial = name[0].upper() if name else "?"
    site_url = company_site_url(company)
    logo_url = normalize_http_url(company.get("logo_url"))
    favicon_url = google_favicon_url(company)
    img_src = logo_url or favicon_url
    fallback = favicon_url if logo_url and favicon_url and logo_url != favicon_url else ""

    row_classes = ' class="anchor-row"' if is_anchor else ""
    row_id = f"row-{slug}"

    if is_anchor:
        tier_chip = '<span class="chip chip-anchor">Anchor company</span>'
        logo_wrap_class = " logo-anchor"
    else:
        tier = company.get("tier")
        if tier == "direct":
            tier_chip = '<span class="chip chip-direct">Direct peer</span>'
        else:
            tier_chip = '<span class="chip chip-adj">Adjacent peer</span>'
        logo_wrap_class = ""

    demo_bits = []
    if company.get("founded_year"):
        demo_bits.append(f'<span class="demo-year">{esc(company["founded_year"])}</span>')
    city = esc(company.get("hq_city")) if company.get("hq_city") else None
    country = esc(company.get("hq_country")) if company.get("hq_country") else None
    location = "&nbsp;&middot;&nbsp;".join(x for x in (city, country) if x)
    demo_line = ""
    if demo_bits or location:
        demo_line = (
            '<div class="company-demo">'
            + (demo_bits[0] if demo_bits else "")
            + (f" &middot; {location}" if location and demo_bits else location)
            + "</div>"
        )

    extra_demo = []
    if company.get("employee_range"):
        extra_demo.append(esc(company["employee_range"]) + " employees")
    if company.get("company_type"):
        extra_demo.append(esc(company["company_type"].title()))
    if company.get("operating_status") and str(company["operating_status"]).lower() != "operating":
        extra_demo.append(esc(company["operating_status"]))
    if extra_demo:
        demo_line += '<div class="company-demo">' + ' &middot; '.join(extra_demo) + '</div>'
    company_name_html = (f'<a class="company-link" href="{esc(site_url)}" target="_blank" rel="nofollow noopener">{esc(name)}<span class="link-arrow">&#8599;</span></a>' if site_url else f'<span class="company-link">{esc(name)}</span>')
    products_html = render_product_chips(company.get("products"))
    product_desc = company.get("product_desc") or "Not available in current akta.pro data"
    bm_html = render_bm_chips(company.get("bm_motion_tags"), company.get("bm_revenue_tags"))
    bm_desc = company.get("bm_desc") or "Not available in current akta.pro data"
    funding_html = render_funding_cell(company, is_anchor, max_funding)
    customers_html = render_customers(company.get("customers"), company.get("customer_segment_desc"))

    if img_src:
        img_html = (
            f'<img src="{esc(img_src)}" alt="{esc(name)} logo" width="30" height="24" loading="lazy" '
            f'data-fallback="{esc(fallback)}" '
            "onerror=\"if(!this.dataset.triedFallback&&this.dataset.fallback){this.dataset.triedFallback=1;this.src=this.dataset.fallback;}else{this.style.display='none';this.nextElementSibling.style.display='grid';}\">"
        )
    else:
        img_html = ""

    return f"""          <!-- {rank} {esc(name)} -->
          <tr id="{esc(row_id)}" data-company="{esc(name)}"{row_classes}>
            <td class="col-rank">{rank}</td>
            <th scope="row" class="col-company">
              <div class="company-cell">
                <div class="logo-wrap{logo_wrap_class}" aria-hidden="true">{img_html}<span class="logo-fallback" style="{'display:grid' if not img_src else ''}">{esc(initial)}</span></div>
                <div>
                  {company_name_html}
                  <div class="company-meta">{tier_chip}</div>
                  {demo_line}
                </div>
              </div>
            </th>
            <td class="col-category">{esc(company.get("category") or "—")}</td>
            <td class="col-products"><div class="chip-row">{products_html}</div><div class="prod-desc">{esc(product_desc)}</div></td>
            <td class="col-bm"><div class="chip-row">{bm_html}</div>
              <div class="bm-desc">{esc(bm_desc)}</div>
            </td>
            <td class="col-funding">
              {funding_html}
            </td>
            <td class="col-customers">{customers_html}</td>
          </tr>"""


# ---------------------------------------------------------------------------
# summaries / stats
# ---------------------------------------------------------------------------

def tag_frequency(peers, field):
    counts = {}
    for peer in peers:
        for tag in peer.get(field, []) or []:
            if tag:
                counts[tag] = counts.get(tag, 0) + 1
    return counts


def build_stats_and_takeaways(anchor, peers, meta, data_as_of_iso):
    total = len(peers)
    direct_n = sum(1 for peer in peers if peer.get("tier") == "direct")
    adjacent_n = total - direct_n

    known_fundings = [peer["funding_total_usd"] for peer in peers if peer.get("funding_total_usd") is not None]
    any_unknown = len(known_fundings) < total
    if known_fundings:
        total_funding = sum(known_fundings)
        total_funding_display = fmt_usd_total(total_funding, any_unknown)
    else:
        total_funding = None
        total_funding_display = "Undisclosed"

    motion_counts = tag_frequency(peers, "bm_motion_tags")
    dominant_motion, dominant_n = (None, 0)
    if motion_counts:
        dominant_motion, dominant_n = max(motion_counts.items(), key=lambda kv: (kv[1], kv[0]))
    dominant_pct = round(dominant_n / total * 100) if total else 0

    data_as_of = datetime.strptime(data_as_of_iso, "%Y-%m-%d").date()
    recency_year = data_as_of.year - 1
    cutoff = date(recency_year, 1, 1)
    recent_n = 0
    for peer in peers:
        month = peer.get("funding_last_date")
        if not month or not valid_iso_month(month):
            continue
        if datetime.strptime(month, "%Y-%m").date() >= cutoff:
            recent_n += 1

    anchor_name = anchor["name"]
    coverage_short = meta["coverage_short"]
    direct_tier_desc = meta["direct_tier_desc"]
    adjacent_tier_desc = meta["adjacent_tier_desc"]

    funding_sub = (
        "Disclosed across peers in the set" + (" (partial — some undisclosed)" if any_unknown else "")
        if known_fundings else
        "No disclosed peer funding totals in the current dataset"
    )
    stats = [
        {"label": "Peers tracked", "value": str(total), "mint": True,
         "sub": f"Direct + adjacent competitors to {anchor_name}"},
        {"label": "Direct competitors", "value": str(direct_n), "mint": False,
         "sub": f"Closest {anchor_name} alternatives by workflow overlap"},
        {"label": "Total peer funding", "value": total_funding_display, "mint": False,
         "sub": funding_sub},
    ]
    if dominant_motion:
        stats.append({
            "label": f"{dominant_motion} adoption",
            "value": f"{dominant_pct}%",
            "mint": True,
            "sub": f"{dominant_n} of {total} peers include this GTM motion",
        })
    else:
        stats.append({
            "label": "Recent funding activity",
            "value": f"{recent_n}/{total}",
            "mint": True,
            "sub": f"Peers with a recorded funding event from {recency_year} onward",
        })

    takeaways = []
    if dominant_motion:
        takeaways.append(
            f'<li><b>Most common GTM motion: {esc(dominant_motion)}</b> &mdash; '
            f'<span class="n">{dominant_n} of {total}</span> peers carry this tag in akta.pro. '
            f'Companies may carry multiple GTM-motion tags, so this is a frequency measure rather than an exclusive category.</li>'
        )
    else:
        takeaways.append(
            f'<li><b>No dominant GTM motion is inferred</b> &mdash; the current peer records do not contain a '
            f'consistent motion tag across the <span class="n">{total}</span> peers, so the page leaves that comparison unforced.</li>'
        )

    takeaways.append(
        f'<li><b>The peer set separates direct and adjacent overlap</b> &mdash; '
        f'<span class="n">{direct_n} of {total}</span> peers are classified as direct competitors across '
        f'{esc(coverage_short)}; the remaining {adjacent_n} are adjacent alternatives in {esc(adjacent_tier_desc)}. '
        f'Direct peers are defined around {esc(direct_tier_desc)}.</li>'
    )

    if known_fundings:
        anchor_context = ""
        anchor_total = anchor.get("funding_total_usd")
        anchor_stage = anchor.get("funding_stage_label")
        anchor_last = fmt_month_display(anchor.get("funding_last_date"))
        if anchor_total is not None and anchor_stage and anchor_last:
            anchor_context = (
                f' {esc(anchor_name)}\'s latest recorded funding entry is {esc(anchor_stage)}, '
                f'{esc(fmt_usd(anchor_total))}, {esc(anchor_last)}.'
            )
        takeaways.append(
            f'<li><b>Recent financing records</b> &mdash; <span class="n">{recent_n} of {total}</span> peers '
            f'have a recorded funding event from {recency_year} onward; disclosed peer funding totals sum to '
            f'{esc(total_funding_display)}.{anchor_context}</li>'
        )
    else:
        takeaways.append(
            f'<li><b>Funding disclosure is incomplete</b> &mdash; no peer funding total is available in the current '
            f'akta.pro records for this set. Missing values are rendered as “Undisclosed” rather than estimated.</li>'
        )

    return stats, takeaways, {
        "direct_n": direct_n,
        "adjacent_n": adjacent_n,
        "total_funding": total_funding,
        "total_funding_display": total_funding_display,
        "any_unknown": any_unknown,
    }


def render_stat_blocks(stats):
    out = []
    for stat in stats:
        value_class = "value mint" if stat["mint"] else "value"
        out.append(
            f'    <div class="stat">\n'
            f'      <div class="label">{esc(stat["label"])}</div>\n'
            f'      <div class="{value_class}">{esc(stat["value"])}</div>\n'
            f'      <div class="sub">{esc(stat["sub"])}</div>\n'
            f'    </div>'
        )
    return "\n".join(out)


# ---------------------------------------------------------------------------
# main build
# ---------------------------------------------------------------------------

def build(payload, template_text, partial=False):
    errors = validate_payload(payload, partial=partial)
    if errors:
        raise ValueError("Validation failed:\n" + "\n".join(f"  - {e}" for e in errors))

    anchor = payload["anchor"]
    peers = payload["peers"]
    meta = payload["meta"]

    data_as_of = meta["data_as_of"]
    date_published = meta.get("date_published") or data_as_of
    date_modified = meta.get("date_modified") or data_as_of
    peer_count = len(peers)
    anchor_name = anchor["name"]

    # Stable grouping only: direct first, adjacent second. Within each tier,
    # preserve the relevance order written into peer_set.json.
    ordered_peers = sorted(peers, key=lambda p: 0 if p.get("tier") == "direct" else 1)

    all_funding_values = [
        company["funding_total_usd"]
        for company in [anchor] + peers
        if company.get("funding_total_usd") is not None
    ]
    max_funding = max(all_funding_values) if all_funding_values else None

    rows_html = [render_row(anchor, 1, True, max_funding)]
    for rank, peer in enumerate(ordered_peers, start=2):
        rows_html.append(render_row(peer, rank, False, max_funding))
    table_rows = "\n\n".join(rows_html)

    stats, takeaways, funding_summary = build_stats_and_takeaways(anchor, peers, meta, data_as_of)
    stat_blocks_html = render_stat_blocks(stats)
    takeaways_html = "\n".join(takeaways)

    all_companies = [anchor] + peers
    with_funding = [company for company in all_companies if company.get("funding_total_usd") is not None]
    if with_funding:
        max_company = max(with_funding, key=lambda c: c["funding_total_usd"])
        max_funding_company = max_company["name"]
        max_funding_display = fmt_usd(max_company["funding_total_usd"])
        funding_methodology_html = (
            f'      <li>Funding figures represent total disclosed capital raised. Bar widths are scaled relative '
            f'to the maximum disclosed figure in the set ({esc(max_funding_company)}, {esc(max_funding_display)}). '
            f'Undisclosed values are not imputed.</li>'
        )
    else:
        funding_methodology_html = (
            '      <li>No disclosed funding totals are available for this set in the current akta.pro data, so '
            'funding bars are omitted and values remain “Undisclosed”.</li>'
        )

    date_display = fmt_date_display(data_as_of)
    month_short = date_display.split(" ", 1)[0]
    year_short = data_as_of[:4]
    page_title = f"Top {peer_count} {anchor_name} Alternatives & Competitors ({month_short} {year_short})"
    dataset_name = f"Top {peer_count} {anchor_name} Alternatives and Competitors, {date_display}"
    run = payload["run"]
    geography = run["geography"]
    coverage_short = meta["coverage_short"]
    scope_text = geography if geography.casefold() == "global" else geography + (" (HQ)" if run.get("geography_basis", "hq") == "hq" else " (operations)")
    coverage_display = coverage_short + " · " + scope_text
    subtitle_text = meta["subtitle_text"]
    if partial:
        subtitle_text = "Partial checkpoint — retrieval is unfinished. " + subtitle_text
    if peer_count < run["requested_count"] and not partial:
        subtitle_text += f" {peer_count} of {run['requested_count']} requested peers qualified."
    gaps = [(c['name'], section, rec.get('reason') or 'source unavailable') for c in [anchor] + peers for section, rec in (c.get('retrieval') or {}).items() if isinstance(rec, dict) and rec.get('status') == 'unavailable']
    run_scope_li = f'<li>Peer scope: {esc(scope_text)}; {peer_count} retained of {run["requested_count"]} requested. The anchor is a reference company and is not counted as a peer.'
    if run.get("shortfall_reason") and peer_count < run["requested_count"]:
        run_scope_li += ' ' + esc(run["shortfall_reason"])
    if gaps:
        names = sorted({name for name, _, _ in gaps})
        run_scope_li += f' Some requested data sections were unavailable for {len(names)} {"company" if len(names) == 1 else "companies"}; remaining sections were processed.'
    if partial:
        run_scope_li += ' Retrieval is incomplete; this is a partial checkpoint.'
    run_scope_li += '</li>'
    meta_description = (
        f"Top {peer_count} {anchor_name} alternatives and competitors across {coverage_short} "
        f"({month_short} {year_short}): funding, business model, ownership stage, and key firmographics for each."
    )
    itemlist_description = f"{anchor_name} peer landscape: direct competitors and adjacent platforms in {coverage_short}."
    dataset_description = (
        f"Peer landscape of the top {peer_count} {anchor_name} alternatives and competitors across {coverage_short}, "
        f"with products, business model, funding stage and named customers."
    )

    explicit_canonical = meta.get("canonical_url")
    if explicit_canonical and not partial and not gaps and peer_count == run["requested_count"]:
        canonical_url = normalize_http_url(explicit_canonical)
        robots_content = "index,follow,max-image-preview:large"
    else:
        slug_source = meta.get("canonical_slug") or slugify(f"top-{peer_count}-{anchor_name}-alternatives-competitors")
        canonical_url = f"https://www.akta.pro/insights/{slug_source}"
        robots_content = "noindex,follow"

    anchor_url = company_site_url(anchor)

    keywords = [f"{anchor_name} alternatives", f"{anchor_name} competitors"]
    keywords += [k for k in meta.get("extra_keywords", []) if k]
    top_peer_names = [
        p["name"] for p in sorted(peers, key=lambda p: -(p.get("funding_total_usd") or -1))[:4]
    ]
    keywords += top_peer_names
    deduped_keywords = []
    seen_keywords = set()
    for keyword in keywords:
        k = str(keyword).strip()
        key = k.casefold()
        if k and key not in seen_keywords:
            seen_keywords.add(key)
            deduped_keywords.append(k)
    keywords = deduped_keywords[:10]

    itemlist_elements = []
    for position, company in enumerate(ordered_peers, start=1):
        itemlist_elements.append({
            "@type": "ListItem",
            "position": position,
            "item": {
                "@type": "Organization",
                "name": company["name"],
                "url": company_site_url(company),
            },
        })

    schema_payload = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "Organization",
                "@id": canonical_url + "#publisher",
                "name": "akta.pro",
                "url": "https://akta.pro",
            },
            {
                "@type": "Organization",
                "@id": canonical_url + "#anchor",
                "name": anchor_name,
                "url": anchor_url,
            },
            {
                "@type": "Dataset",
                "@id": canonical_url + "#dataset",
                "name": dataset_name,
                "description": dataset_description,
                "about": {"@id": canonical_url + "#anchor"},
                "keywords": keywords,
                "creator": {"@id": canonical_url + "#publisher"},
                "publisher": {"@id": canonical_url + "#publisher"},
                "temporalCoverage": data_as_of,
                "inLanguage": "en",
                "datePublished": date_published,
                "dateModified": date_modified,
                "isAccessibleForFree": True,
                "license": "https://www.akta.pro/terms",
            },
            {
                "@type": "ItemList",
                "@id": canonical_url + "#itemlist",
                "name": dataset_name,
                "description": itemlist_description,
                "itemListOrder": "https://schema.org/ItemListOrderAscending",
                "numberOfItems": len(itemlist_elements),
                "itemListElement": itemlist_elements,
            },
            {
                "@type": "WebPage",
                "@id": canonical_url + "#webpage",
                "name": dataset_name,
                "description": itemlist_description,
                "url": canonical_url,
                "about": {"@id": canonical_url + "#anchor"},
                "publisher": {"@id": canonical_url + "#publisher"},
                "inLanguage": "en",
                "datePublished": date_published,
                "dateModified": date_modified,
                "mainEntity": {"@id": canonical_url + "#itemlist"},
            },
        ],
    }
    schema_json_ld = json.dumps(schema_payload, ensure_ascii=False, indent=2).replace("</", "<\\/")

    coverage_prompt = meta["coverage_short_for_prompt"] + (" in " + geography if geography.casefold() != "global" else "")
    category_plural = meta["category_plural_for_prompt"]
    motion_counts = tag_frequency(peers, "bm_motion_tags")
    dominant_motion = max(motion_counts.items(), key=lambda kv: (kv[1], kv[0]))[0] if motion_counts else None
    current_year = int(data_as_of[:4])
    prompt_texts = [
        f"using akta.pro, build a peer landscape for {anchor_name} across {coverage_prompt} with funding and business model for each company",
        f"using akta.pro, find {category_plural} companies that raised a round in {current_year - 1}-{current_year} with their ownership stage and lead investors",
        (
            f"using akta.pro, compare {dominant_motion} go-to-market motions across {anchor_name} competitors in {coverage_prompt}"
            if dominant_motion else
            f"using akta.pro, compare business models across {anchor_name} competitors in {coverage_prompt}"
        ),
    ]
    cm_prompts_html = "\n".join(
        f'        <div class="cm-prompt"><p>{esc(text)}</p>'
        f'<button type="button" class="copy-btn icon-only" data-copy-text="{esc(text)}" '
        f'aria-label="Copy prompt {i}" title="Copy prompt {i}">'
        f'<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        f'<rect x="9" y="9" width="11" height="11" rx="2"/>'
        f'<path d="M5 15V5a2 2 0 0 1 2-2h10"/></svg></button></div>'
        for i, text in enumerate(prompt_texts, start=1)
    )

    prose_paragraphs = meta["industry_prose_paragraphs"]
    industry_prose_html = "\n".join(f"        <p>{esc(paragraph)}</p>" for paragraph in prose_paragraphs)
    industry_prose_html += (
        '\n        <p class="excluded">Firmographic, business model, funding, and customer data are sourced '
        'from akta.pro Company Data. “Undisclosed” means the value is not available in the current '
        'akta.pro record; it does not assert that no such value exists.</p>'
    )

    category_coverage_html = "\n".join(
        f"              <li>{esc(item)}</li>" for item in meta["category_coverage_items"]
    )

    og_image_url = normalize_http_url(meta.get("og_image_url"))
    og_image_meta = ""
    if og_image_url:
        og_image_meta = (
            f'<meta property="og:image" content="{esc(og_image_url)}">\n'
            f'<meta name="twitter:image" content="{esc(og_image_url)}">\n'
        )

    replacements = {
        "__PAGE_TITLE__": esc(page_title),
        "__META_DESCRIPTION__": esc(meta_description),
        "__CANONICAL_URL__": esc(canonical_url),
        "__ROBOTS_CONTENT__": esc(robots_content),
        "__ANCHOR_URL__": esc(anchor_url),
        "__DATE_PUBLISHED__": esc(date_published),
        "__DATE_MODIFIED__": esc(date_modified),
        "__OG_IMAGE_META__": og_image_meta,
        "__SCHEMA_JSON_LD__": schema_json_ld,
        "__EYEBROW_TEXT__": esc(meta["eyebrow_text"]),
        "__PEER_COUNT__": str(peer_count),
        "__ANCHOR_NAME__": esc(anchor_name),
        "__SUBTITLE_TEXT__": esc(subtitle_text),
        "__TAKEAWAYS_LI__": takeaways_html,
        "__PUBLISHED_DISPLAY__": esc(date_display),
        "__COVERAGE_TEXT__": esc(coverage_display),
        "__STAT_BLOCKS__": stat_blocks_html,
        "__TABLE_ROWS__": table_rows,
        "__INDUSTRY_PROSE__": industry_prose_html,
        "__DIRECT_COUNT__": str(funding_summary["direct_n"]),
        "__ADJACENT_COUNT__": str(funding_summary["adjacent_n"]),
        "__DIRECT_TIER_DESC__": esc(meta["direct_tier_desc"]),
        "__ADJACENT_TIER_DESC__": esc(meta["adjacent_tier_desc"]),
        "__CATEGORY_COVERAGE_LI__": category_coverage_html,
        "__EXCLUSIONS_TEXT__": esc(meta["exclusions_text"]),
        "__FUNDING_METHODOLOGY_LI__": funding_methodology_html,
        "__RUN_SCOPE_LI__": run_scope_li,
        "__DATA_AS_OF_DISPLAY__": esc(date_display),
        "__COPYRIGHT_YEAR__": esc(data_as_of[:4]),
        "__CM_PROMPTS__": cm_prompts_html,
    }

    output = template_text
    for key, value in replacements.items():
        output = output.replace(key, value)

    remaining = re.findall(r"__[A-Z0-9_]+__", output)
    if remaining:
        raise ValueError(f"Unreplaced placeholders left in output: {sorted(set(remaining))}")

    return output


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="peer_set.json")
    parser.add_argument("--template", required=True, help="assets/top_companies_like.html")
    parser.add_argument("--out", required=True, help="output HTML path")
    parser.add_argument("--partial", action="store_true", help="Render an explicitly incomplete, noindex checkpoint")
    args = parser.parse_args()

    payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    template_text = Path(args.template).read_text(encoding="utf-8")
    html_out = build(payload, template_text, partial=args.partial)
    output_path = Path(args.out)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = output_path.with_suffix(output_path.suffix + ".tmp")
    tmp.write_text(html_out, encoding="utf-8")
    tmp.replace(output_path)

    peers = payload["peers"]
    direct_n = sum(1 for peer in peers if peer.get("tier") == "direct")
    print(f"Built {args.out}")
    print(f"  Anchor: {payload['anchor']['name']}")
    print(f"  Peers: {len(peers)} ({direct_n} direct, {len(peers) - direct_n} adjacent)")
    print(f"  Requested: {payload['run']['requested_count']}; geography: {payload['run']['geography']}")
    for c in [payload['anchor']] + peers:
        for section, rec in (c.get('retrieval') or {}).items():
            if isinstance(rec, dict) and rec.get('status') == 'unavailable':
                print(f"  Unavailable: {c['name']} / {section}: {rec.get('reason')}")
    if args.partial: print("  PARTIAL CHECKPOINT")


if __name__ == "__main__":
    main()
