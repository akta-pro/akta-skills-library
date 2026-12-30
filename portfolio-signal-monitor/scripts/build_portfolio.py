#!/usr/bin/env python3
"""
portfolio-signal-monitor build step. Deterministic dedup, sentiment
passthrough, impact scoring, and JSON shaping — Claude never reads the raw
article corpus. This script does NOT touch the template and does NOT merge
Claude-authored content; that happens in render_portfolio.py, after Claude's
bounded synthesis step (Phase 5) reads the candidate_pack_<slug>.json files
this script produces.

Inputs (in --dir, default "."):
  portfolio.json                 config: title, window_days, window_start,
                                  window_end, requested_company_count, companies[]
                                  each company: name, slug, uuid, domain,
                                  industry, stage
  data/raw_news_<slug>.json      verbatim news_signals response
                                  (full_enrichment=true)
  data/firmographics_<slug>.json normalized company_data/company_data_concise
                                  output (Phase 1b, optional per company —
                                  {} if absent, never fabricated)

Outputs:
  data/dashboard_data.json       {meta, companies, signals, news} for
                                  render_portfolio.py — companies[] here
                                  carries NO impactAnalysis; render merges
                                  that in from candidate_pack synthesis output
  data/candidate_pack_<slug>.json  bounded negative/positive evidence pack
                                  per company for Phase 5 Claude synthesis —
                                  never the full article list

Usage:
  python3 build_portfolio.py --dir .
"""
import argparse, collections, datetime, hashlib, json, os, re, sys
from urllib.parse import urlsplit, urlencode

LOGO_PALETTE = ["#C56A2D", "#6D4ACF", "#2F9A59", "#3C78B5", "#8351B3",
                "#EDAE36", "#C64034", "#0B7868", "#71513D", "#455F73"]

IMPACT_HI = 0.90
IMPACT_MD = 0.65
DEFAULT_NEWS_CAP = 200
DEFAULT_SOCIAL_CAP = 15
DEFAULT_SOCIAL_THRESHOLD = 5
FETCH_STATES = {"ok", "partial", "restricted", "error"}

# Matches the template's own client-side GENERIC_TYPES constant (assets/
# portfolio_dashboard.html) — kept in sync deliberately so the Python
# candidate pack and the dashboard's live in-browser insight ranking exclude
# the same low-signal newsType. Update both together if the template changes.
GENERIC_TYPES = {"Product & Category"}
CANDIDATE_NEGATIVE_CAP = 8
CANDIDATE_POSITIVE_CAP = 5
IMPACT_RANK = {"High": 2, "Medium": 1, "Low": 0}



def parse_ymd(value, field_name):
    if not value:
        return None
    try:
        return datetime.date.fromisoformat(str(value)[:10])
    except ValueError:
        raise SystemExit("invalid %s; expected YYYY-MM-DD: %r" % (field_name, value))


def resolve_window(cfg):
    """Return (window_days, start_date, end_date) with one canonical inclusive window.

    `window_days` defaults to 30 only when omitted. Explicit start/end dates are
    authoritative and must reconcile to the same inclusive day count. This makes
    the build a second line of defense even when upstream raw files were reused.
    """
    raw_days = cfg.get("window_days", 30)
    try:
        window_days = int(raw_days)
    except (TypeError, ValueError):
        raise SystemExit("window_days must be a positive integer")
    if window_days <= 0:
        raise SystemExit("window_days must be a positive integer")

    start = parse_ymd(cfg.get("window_start"), "window_start")
    end = parse_ymd(cfg.get("window_end"), "window_end")
    if end is None:
        end = datetime.datetime.now(datetime.timezone.utc).date()
    if start is None:
        start = end - datetime.timedelta(days=window_days - 1)
    if start > end:
        raise SystemExit("window_start must be on or before window_end")

    inclusive_days = (end - start).days + 1
    if inclusive_days != window_days:
        raise SystemExit(
            "window_days (%d) does not match inclusive window_start/window_end (%d days)"
            % (window_days, inclusive_days)
        )
    return window_days, start, end


def within_window(record, start_date, end_date):
    published = str(record.get("publishedAt") or "")[:10]
    if not published:
        return False
    try:
        day = datetime.date.fromisoformat(published)
    except ValueError:
        return False
    return start_date <= day <= end_date

def slugify(name):
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    return s or "company"


def logo_text(name):
    words = re.findall(r"[A-Za-z0-9]+", name or "")
    words = [w for w in words if w.lower() not in ("the", "a", "an")] or words
    letters = "".join(w[0] for w in words[:2]).upper()
    return (letters or (name or "?")[:2].upper())[:2]


def norm_headline(h):
    return re.sub(r"[^\w]+", " ", (h or "").casefold(), flags=re.UNICODE).strip()


def sentiment_class(article):
    """Use akta.pro's own sentiment field directly: 'positive', 'negative', 'neutral'."""
    s = str(article.get("sentiment") or "").strip().lower()
    return {"positive": "Positive", "negative": "Negative", "neutral": "Neutral"}.get(s, "Unscored")


def impact_tier(newsworthiness):
    nw = newsworthiness or 0.0
    if nw >= IMPACT_HI:
        return "High"
    if nw >= IMPACT_MD:
        return "Medium"
    return "Low"


def load_firmographics(data_dir, slug):
    """Read Phase 1b's normalized firmographics file. Never fabricates —
    missing file or missing individual fields simply yield fewer bullets."""
    path = os.path.join(data_dir, "firmographics_%s.json" % slug)
    if not os.path.exists(path):
        return {}
    try:
        with open(path) as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def firmographics_bullets(f):
    """Up to 3 short, location-first bullets from the normalized firmographics
    dict. Every part is optional; only fields actually present are used."""
    if not f:
        return []
    bullets = []
    city = (f.get("hq_city") or "").strip()
    region = (f.get("hq_region") or "").strip()
    country = (f.get("hq_country") or "").strip()
    loc = ", ".join(p for p in (city, region) if p)
    if loc and country:
        bullets.append("HQ: %s, %s" % (loc, country))
    elif loc:
        bullets.append("HQ: %s" % loc)
    elif country:
        bullets.append("HQ: %s" % country)
    employees = (f.get("employee_count") or "").strip() if isinstance(f.get("employee_count"), str) else f.get("employee_count")
    if employees:
        bullets.append("%s employees" % employees)
    if len(bullets) < 3:
        founded = (f.get("founded_year") or "").strip() if isinstance(f.get("founded_year"), str) else f.get("founded_year")
        if founded:
            bullets.append("Founded %s" % founded)
    if len(bullets) < 3:
        industry = (f.get("industry") or "").strip()
        if industry:
            bullets.append(industry)
    return bullets[:3]


def favicon_url(domain):
    d = (domain or "").strip()
    if not d:
        return ""
    try:
        parsed = urlsplit(d if "://" in d else "https://" + d)
        host = parsed.hostname
        if parsed.scheme not in {"http", "https"} or not host or parsed.username or parsed.password:
            return ""
        if not re.fullmatch(r"[A-Za-z0-9.-]+", host):
            return ""
        return "https://s2.googleusercontent.com/s2/favicons?" + urlencode({"domain": host, "sz": 128})
    except ValueError:
        return ""


def stable_id(prefix, raw_id, fallback_seed):
    base = str(raw_id) if raw_id is not None else fallback_seed
    h = hashlib.sha1(base.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}-{h}"


def iso_z(dt_str):
    """Normalize a published_at-ish string to YYYY-MM-DDTHH:MM:SSZ."""
    if not dt_str:
        return None
    try:
        value = str(dt_str).strip().replace("Z", "+00:00")
        dt = datetime.datetime.fromisoformat(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError):
        return None


def safe_url(value):
    value = str(value or "").strip()
    try:
        parsed = urlsplit(value)
        return value if parsed.scheme in {"http", "https"} and parsed.hostname else ""
    except ValueError:
        return ""


def linkedin_url(value):
    value = safe_url(value)
    host = urlsplit(value).hostname or ""
    return value if (host == "linkedin.com" or host.endswith(".linkedin.com")) else ""


def numeric(value, default=0.0):
    try:
        import math
        n = float(value)
        return n if math.isfinite(n) else default
    except (TypeError, ValueError):
        return default


def get_tags(article):
    raw = article.get("tags") or []
    out = []
    for t in raw:
        if isinstance(t, str):
            out.append(t)
        elif isinstance(t, dict):
            out.append(t.get("label") or t.get("name") or t.get("value") or "")
    return [t for t in out if t]


def primary_news_type(article):
    raw = article.get("tags") or []
    for t in raw:
        if isinstance(t, dict) and t.get("is_primary"):
            return t.get("label") or t.get("name") or t.get("value") or "Uncategorized"
    tags = get_tags(article)
    return tags[0] if tags else "Uncategorized"


def is_primary_for_company(article, uuid):
    mentions = article.get("company_mentions") or []
    for m in mentions:
        if str(m.get("uuid")) == str(uuid) and m.get("is_primary"):
            return True
    return False


def primary_count(article):
    mentions = article.get("company_mentions") or []
    return sum(1 for m in mentions if m.get("is_primary"))


def build_news_records(raw_articles, uuid, slug, scope="mentions"):
    """Apply primary-subject verification; trust a documented primary-only API filter
    only when the response omits mention metadata."""
    out = []
    for art in raw_articles:
        if not isinstance(art, dict):
            continue
        if art.get("company_mentions") or scope != "primary":
            if not is_primary_for_company(art, uuid):
                continue
        published = iso_z(art.get("published_at") or art.get("published_date"))
        if not published:
            continue
        title = re.sub(r"\s+", " ", (art.get("title") or "")).strip()
        if not title:
            continue
        newsworthiness = numeric(art.get("newsworthiness_score"), None)
        sentiment = art.get("sentiment_score")
        record = {
            "id": stable_id("n", None, slug + "|" + str(art.get("id")) + "|" + title + published),
            "sourceRecordId": str(art.get("id") or ""),
            "groupId": str(art.get("group_id") or ""),
            "companyId": slug,
            "publishedAt": published,
            "dateOnly": len(str(art.get("published_at") or art.get("published_date") or "").strip()) == 10,
            "headline": title,
            "publisher": str(art.get("source_name") or art.get("publisher") or "Source not provided"),
            "url": safe_url(art.get("url")),
            "sourceKind": "news",
            "sourceType": art.get("source_type") or "Company",
            "newsType": primary_news_type(art),
            "category": primary_news_type(art),
            "sentiment": {"Positive": 1, "Negative": -1, "Neutral": 0}.get(sentiment_class(art)),
            "sentimentClass": sentiment_class(art),
            "sentimentScoreRaw": numeric(sentiment, None),
            "impact": impact_tier(newsworthiness) if newsworthiness is not None else "Unscored",
            "summary": art.get("ai_summary") or "",
            "tags": get_tags(art),
            "articleType": art.get("article_type") or "News",
            "isBreaking": bool(art.get("is_breaking", False)),
            "isOpinion": bool(art.get("is_opinion", False)),
            "isPressRelease": bool(art.get("is_press_release", False)),
            "newsworthiness": newsworthiness,
            "originalLanguage": art.get("original_language") or "EN",
            "rank": newsworthiness if newsworthiness is not None else 0.0,
            "suppressFromInsights": False,
            "primaryCount": primary_count(art) or 1,
        }
        out.append(record)
    return out


def dedup(records, cap=None):
    """Sort by newsworthiness DESC, publishedAt DESC; drop groupId and
    normalized-headline duplicates; respect an optional configured cap."""
    records = sorted(records, key=lambda r: (r["newsworthiness"] or 0, r["publishedAt"]), reverse=True)
    kept, seen_group, seen_headline = [], set(), set()
    for r in records:
        gid = r["groupId"]
        if gid and gid in seen_group:
            continue
        nh = norm_headline(r["headline"]) or r["headline"].casefold()
        if nh in seen_headline:
            continue
        if gid:
            seen_group.add(gid)
        seen_headline.add(nh)
        kept.append(r)
        if cap is not None and len(kept) >= cap:
            break
    return kept


CANDIDATE_FIELDS = ("id", "companyId", "headline", "summary", "publisher",
                    "publishedAt", "newsType", "sentimentClass", "impact",
                    "newsworthiness", "url", "sourceKind")


def _candidate_rank_key(r):
    return (r["newsworthiness"] or 0, IMPACT_RANK.get(r["impact"], 0), r["publishedAt"])


def build_candidate_pack(news_for_company, slug):
    """Deterministic selection for Phase 5 Claude synthesis. Sole-primary
    articles (primaryCount == 1) are preferred; shared-primary articles
    (primaryCount == 2) are used only as backfill once sole-primary
    candidates are exhausted. GENERIC_TYPES is excluded from all curated
    candidates, matching the template's client-side insight ranking."""
    def select(pool, cap):
        sole = sorted([r for r in pool if r["primaryCount"] == 1], key=_candidate_rank_key, reverse=True)
        shared = sorted([r for r in pool if r["primaryCount"] != 1], key=_candidate_rank_key, reverse=True)
        picked = (sole + shared)[:cap]
        return [{k: r[k] for k in CANDIDATE_FIELDS} for r in picked]

    negative_pool = [r for r in news_for_company
                      if r["sentimentClass"] == "Negative" and r["newsType"] not in GENERIC_TYPES]
    positive_pool = [r for r in news_for_company if r["sentimentClass"] == "Positive" and r["newsType"] not in GENERIC_TYPES]

    return {
        "companyId": slug,
        "negative": select(negative_pool, CANDIDATE_NEGATIVE_CAP),
        "positive": select(positive_pool, CANDIDATE_POSITIVE_CAP),
        "developments": select([r for r in news_for_company if r["sentimentClass"] in {"Neutral", "Unscored"} and r["newsType"] not in GENERIC_TYPES], 5),
    }


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path, value):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)


def positive_int(cfg, key, default):
    value = cfg.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise SystemExit(f"{key} must be a positive integer")
    return value


def fetch_envelope(path, cap):
    if not os.path.isfile(path):
        raise SystemExit(f"Missing required retrieval result: {path}. Run the call or record its actual failure.")
    raw = read_json(path)
    if not isinstance(raw, dict) or raw.get("status") not in FETCH_STATES or not isinstance(raw.get("data"), list):
        raise SystemExit(f"Invalid retrieval envelope: {path}")
    if len(raw["data"]) > cap:
        raise SystemExit(f"Retrieval cap exceeded: {path} ({len(raw['data'])} > {cap})")
    if raw["status"] in {"restricted", "error"} and raw["data"]:
        raise SystemExit(f"Use partial status when usable records exist: {path}")
    return raw


def load_news(data_dir, spec, start, end, cap):
    slug = spec["slug"]
    raw = fetch_envelope(os.path.join(data_dir, f"raw_news_{slug}.json"), cap)
    scope = raw.get("scope")
    if scope not in {"primary", "mentions"}:
        raise SystemExit(f"Specify actual news retrieval scope for {slug}")
    arts = raw["data"]
    # A successful envelope cannot silently lose records in transfer. The
    # provider total describes the same grouped query; reconcile before filtering.
    reported = raw.get("total")
    if raw["status"] == "ok" and isinstance(reported, int) and not isinstance(reported, bool) and reported >= 0:
        expected = min(cap, reported)
        if len(arts) != expected:
            raise SystemExit(f"Incomplete saved news for {slug}: expected {expected}, saved {len(arts)}. Resume paginated retrieval; do not label success.")
    ids = [str(art.get("id")) for art in arts if isinstance(art, dict) and art.get("id") is not None]
    if len(set(ids)) != len(ids):
        raise SystemExit(f"Duplicate raw article IDs for {slug}: reconcile page offsets before building.")
    manifest = raw.get("pages")
    if not isinstance(manifest, list):
        raise SystemExit(f"Missing page manifest for {slug}; persist the actual offsets and returned counts, or [] for no records.")
    offset = 0
    for page in manifest:
        if not isinstance(page, dict) or page.get("offset") != offset or isinstance(page.get("count"), bool) or not isinstance(page.get("count"), int) or page["count"] <= 0:
            raise SystemExit(f"Non-contiguous page manifest for {slug}")
        offset += page["count"]
    if offset != len(arts):
        raise SystemExit(f"Page manifest does not match saved records for {slug}")
    records = build_news_records(arts, spec["uuid"], slug, scope)
    records = dedup([r for r in records if within_window(r, start, end)], cap)
    total = raw.get("total")
    total = total if isinstance(total, int) and not isinstance(total, bool) and total >= 0 else None
    return raw, records, total


def social_candidates(raw, start, end, slug):
    # Input is a bounded normalization of the actual tool response, not an
    # invented set of posts. Retain only explicit LinkedIn platform or URL.
    out, seen = [], set()
    for post in raw["data"]:
        if not isinstance(post, dict):
            continue
        url = linkedin_url(post.get("url"))
        if str(post.get("platform") or "").strip().lower() != "linkedin" and not url:
            continue
        published = iso_z(post.get("published_at"))
        text = str(post.get("text") or "").strip()
        if not text or not published or not within_window({"publishedAt": published}, start, end):
            continue
        ident = stable_id("s", None, slug + "|" + str(post.get("id") or url or (published + text)))
        if ident in seen:
            continue
        seen.add(ident)
        out.append({"id": ident, "sourceRecordId": str(post.get("id") or ""), "publishedAt": published,
                    "text": text, "url": url, "dateOnly": len(str(post.get("published_at") or "").strip()) == 10, "classification": post.get("classification") or "",
                    "isRepost": bool(post.get("is_repost")), "isPaid": bool(post.get("is_paid"))})
    return out


def build_social_records(candidates, selected, news, slug):
    by_id = {r["id"]: r for r in candidates}
    if not isinstance(selected, list):
        raise SystemExit(f"social_signals_{slug}.json must be a list")
    allowed_types = {"Product Launches & Enhancements", "Partnerships & Alliances", "Geographic Expansion",
                     "Research, Development & Innovation", "Technology Adoption & Disruption", "Equity Fund-Raising",
                     "C-Suite Appointments & Departures", "Mergers & Acquisitions", "Customer Wins & Contracts",
                     "Operations", "Policy & Legislative Changes", "Other Company Development"}
    seen = {norm_headline(n["headline"]) for n in news}
    seen_ids, seen_urls = set(), {n["url"] for n in news if n["url"]}
    out = []
    for item in selected:
        if not isinstance(item, dict) or item.get("source_id") not in by_id:
            raise SystemExit(f"Unknown social source_id for {slug}: {item!r}")
        post = by_id[item["source_id"]]
        headline = re.sub(r"\s+", " ", str(item.get("headline") or "")).strip()
        summary = re.sub(r"\s+", " ", str(item.get("summary") or "")).strip()
        if not headline or not summary or len(headline) > 180 or len(summary) > 500:
            raise SystemExit(f"Invalid social headline/summary for {slug}: {post['id']}")
        nh = norm_headline(headline)
        if post["id"] in seen_ids or nh in seen or (post["url"] and post["url"] in seen_urls):
            continue
        seen_ids.add(post["id"]); seen.add(nh)
        if post["url"]:
            seen_urls.add(post["url"])
        category = item.get("news_type") or "Other Company Development"
        if category not in allowed_types:
            category = "Other Company Development"
        out.append({"id": post["id"], "sourceRecordId": post["sourceRecordId"], "groupId": "",
                    "companyId": slug, "publishedAt": post["publishedAt"], "dateOnly": post["dateOnly"], "headline": headline,
                    "publisher": "LinkedIn - company post", "url": post["url"], "sourceKind": "linkedin",
                    "sourceType": "Company", "newsType": category, "category": category, "summary": summary,
                    "sentimentClass": "Unscored", "sentiment": None, "sentimentScoreRaw": None,
                    "newsworthiness": None, "impact": "Unscored", "rank": 0, "primaryCount": 1,
                    "suppressFromInsights": True, "articleType": "Social", "tags": [category]})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=".")
    ap.add_argument("--phase", choices=("plan", "social", "build"), default="build")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    root = os.path.abspath(a.dir)
    data = os.path.join(root, "data")
    os.makedirs(data, exist_ok=True)
    cfg = read_json(os.path.join(root, "portfolio.json"))
    days, start, end = resolve_window(cfg)
    news_cap = positive_int(cfg, "news_limit", DEFAULT_NEWS_CAP)
    social_cap = positive_int(cfg, "social_limit", DEFAULT_SOCIAL_CAP)
    threshold = positive_int(cfg, "social_threshold", DEFAULT_SOCIAL_THRESHOLD)
    specs = cfg["companies"]
    unresolved = cfg.get("unresolved", [])
    requested = cfg.get("requested_company_count", len(specs) + len(unresolved))
    if requested != len(specs) + len(unresolved):
        raise SystemExit("Every requested company must be accounted for in companies or unresolved")
    slugs, uuids = [x["slug"] for x in specs], [x["uuid"] for x in specs]
    if len(set(slugs)) != len(slugs) or len(set(uuids)) != len(uuids) or any(not re.fullmatch(r"[a-z0-9][a-z0-9-]*", s) for s in slugs):
        raise SystemExit("Use unique safe slugs and distinct resolved company UUIDs")
    plan, companies, all_news, excluded = [], [], [], list(unresolved)
    for idx, spec in enumerate(specs):
        slug = spec["slug"]
        raw, news, total = load_news(data, spec, start, end, news_cap)
        recent_news_count = sum(n["newsType"] not in GENERIC_TYPES for n in news)
        needed = recent_news_count < threshold
        plan.append({"slug": slug, "name": spec["name"], "uuid": spec["uuid"], "retainedNews": len(news),
                     "overviewEligibleNews": recent_news_count, "socialRequired": needed, "newsStatus": raw["status"]})
        if a.phase == "plan":
            continue
        social, social_raw, social_count, social_in_window = [], [], 0, 0
        social_status = "not_required"
        if needed:
            soc = fetch_envelope(os.path.join(data, f"raw_social_{slug}.json"), social_cap)
            social_status = soc["status"]
            social_count = len(soc["data"])
            social_raw = social_candidates(soc, start, end, slug)
            social_in_window = len(social_raw)
            if a.phase == "social":
                write_json(os.path.join(data, f"social_pack_{slug}.json"), {"companyId": slug, "companyName": spec["name"],
                    "existingNews": [{"headline": n["headline"], "summary": n["summary"]} for n in news], "posts": social_raw})
                continue
            if social_raw:
                path = os.path.join(data, f"social_signals_{slug}.json")
                if not os.path.isfile(path):
                    raise SystemExit(f"Missing social selection for {slug}; write [] if all posts are immaterial")
                social = build_social_records(social_raw, read_json(path), news, slug)
        if a.phase == "social":
            continue
        combined = sorted(news + social, key=lambda r: (r["publishedAt"], r["id"]), reverse=True)
        firm_path = os.path.join(data, f"firmographics_{slug}.json")
        if not os.path.isfile(firm_path):
            raise SystemExit(f"Missing firmographics result for {slug}; record actual failure explicitly")
        firm = read_json(firm_path)
        if firm.get("status") not in FETCH_STATES:
            raise SystemExit(f"Missing firmographics status for {slug}")
        if firm.get("logo_status") not in {"available", "missing", "invalid", "restricted", "error"}:
            raise SystemExit(f"Missing logo retrieval outcome for {slug}; run normalize_firmographics.py after the required company calls.")
        logo_url = safe_url(firm.get("logo_url"))
        if (firm["logo_status"] == "available") != bool(logo_url):
            raise SystemExit(f"Logo URL and retrieval outcome disagree for {slug}")
        if logo_url and firm.get("logo_source") not in {"company_data_concise.firmographic.logo_url", "company_data.firmographic.logo_url"}:
            raise SystemExit(f"Missing source for the akta logo URL for {slug}")
        coverage = {"newsStatus": raw["status"], "newsScope": raw["scope"], "newsFetched": len(raw["data"]),
                    "newsRetained": len(news), "overviewEligibleNews": recent_news_count, "newsSourceTotal": total, "newsCapped": len(raw["data"]) >= news_cap and (total is None or total > len(raw["data"])),
                    "socialStatus": social_status, "socialFetched": social_count, "socialCapReached": social_count >= social_cap, "linkedinInWindow": social_in_window,
                    "socialRetained": len(social), "socialMissingLinks": sum(not r["url"] for r in social),
                    "firmographicsStatus": firm["status"], "logoStatus": firm["logo_status"]}
        if not combined:
            reason = "No relevant news or LinkedIn signals" if raw["status"] == "ok" and social_status == "ok" else "No usable signals; retrieval incomplete or restricted"
            excluded.append({"name": spec["name"], "reason": reason, "coverage": coverage})
            path = os.path.join(data, f"candidate_pack_{slug}.json")
            if os.path.exists(path): os.remove(path)
            continue
        all_news.extend(combined)
        write_json(os.path.join(data, f"candidate_pack_{slug}.json"), build_candidate_pack(combined, slug))
        counts = collections.Counter(n["sentimentClass"] for n in combined)
        type_counts = collections.Counter(n["newsType"] for n in combined)
        domain = spec.get("domain") or ""
        companies.append({"id": slug, "name": spec["name"], "domain": domain, "logoText": logo_text(spec["name"]),
            "logoColor": LOGO_PALETTE[idx % len(LOGO_PALETTE)], "logoUrl": logo_url, "logoSource": firm.get("logo_source") or "", "faviconUrl": favicon_url(domain),
            "industry": spec.get("industry") or firm.get("industry") or "", "status": "Monitor", "focus": ", ".join(t.lower() for t, _ in type_counts.most_common(3)),
            "stage": spec.get("stage") or "", "firmographics": firmographics_bullets(firm), "sourceTotal": total or 0,
            "loadedCount": len(combined), "sentimentCounts": {k: counts[k] for k in ("Positive", "Negative", "Neutral", "Unscored")}, "coverage": coverage})
    if a.phase in {"plan", "social"}:
        write_json(os.path.join(data, "retrieval_plan.json"), plan)
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return
    all_news.sort(key=lambda r: (r["publishedAt"], r["id"]), reverse=True)
    buckets = collections.defaultdict(list)
    for n in all_news:
        buckets[(n["publishedAt"][:10], n["companyId"], n["newsType"], n["sentimentClass"], n["sourceKind"])].append(n["sentiment"])
    signals = [{"date": day, "companyId": cid, "sourceType": "Company", "sourceKind": kind,
                "newsType": topic, "sentimentClass": sentiment, "avgSentiment": round(sum(v)/len(v), 4) if kind == "news" and sentiment != "Unscored" else None, "count": len(v)}
               for (day, cid, topic, sentiment, kind), v in sorted(buckets.items())]
    dates = [n["publishedAt"] for n in all_news]
    meta = {"title": "Portfolio Signal · " + (cfg.get("title") or "Portfolio"), "generatedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "isDemo": False, "notice": "Primary company news and conditional LinkedIn coverage from akta.pro.",
            "defaultWindowDays": days, "windowStart": start.isoformat(), "windowEnd": end.isoformat(), "requestedCompanyCount": requested,
            "retainedCompanyCount": len(companies), "loadedArticles": len(all_news), "loadedNews": sum(n["sourceKind"] == "news" for n in all_news),
            "loadedSocial": sum(n["sourceKind"] == "linkedin" for n in all_news), "sourceTotalArticles": sum(c["sourceTotal"] for c in companies),
            "earliestArticle": min(dates) if dates else None, "latestArticle": max(dates) if dates else None,
            "newsLimit": news_cap, "socialLimit": social_cap, "socialThreshold": threshold, "excludedCompanies": excluded}
    write_json(os.path.join(data, "dashboard_data.json"), {"meta": meta, "companies": companies, "signals": signals, "news": all_news})
    print(json.dumps({"window": [str(start), str(end)], "companies": len(companies), "news": meta["loadedNews"], "linkedin": meta["loadedSocial"],
                      "excluded": excluded, "coverage": [{"name": c["name"], **c["coverage"]} for c in companies]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
