#!/usr/bin/env python3
"""
company-brief build step. Turns the compact raw files in raw/*.json (one per akta
tool) into data/dashboard_data.json. Every value on the page is either a field the
tool returned or a count/ratio computed here. There is no synthesis layer: no
generated prose, no LLM-written tags. A section whose data is missing is simply
absent from the output, and the page does not render it.

Inputs  (--dir/raw):  company.json headcount.json traffic.json reviews.json
                       social.json jobs.json news.json     (all optional except company)
Output  (--dir/data): dashboard_data.json, build_report.json
"""
import argparse, collections, datetime, json, os, re, sys, math
from pathlib import Path
from coverage import validate_coverage, methodology

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

# ---------- news type code -> category (akta news_types taxonomy) ----------
CAT_COLORS = {
    "Product & technology": "#17676a", "Partnerships": "#2f7d57", "Operations & expansion": "#3c6aa3",
    "Funding & capital": "#a8741a", "People & talent": "#7b5ea7", "Legal & risk": "#b24a3f",
    "Market & industry": "#8b8f84", "Recognition & commentary": "#c47f9c", "Other": "#b9b5a8",
}
CODE_CAT = {"SD01": "Product & technology", "SD06": "Product & technology", "SD07": "Product & technology",
            "SD08": "Product & technology", "SD09": "Product & technology", "SD02": "Partnerships",
            "SD03": "Operations & expansion", "SD04": "Operations & expansion", "SD05": "Market & industry",
            "SD10": "Market & industry", "SD11": "Recognition & commentary", "OT01": "Other"}
PREFIX_CAT = {"II": "Product & technology", "CM": "Funding & capital", "WT": "People & talent",
              "RC": "Legal & risk", "RK": "Legal & risk", "LG": "Recognition & commentary",
              "MM": "Market & industry", "MD": "Market & industry", "FR": "Market & industry"}

HIGH, MED = 0.85, 0.6  # newsworthiness thresholds for High / Medium impact


def category(code):
    return CODE_CAT.get(code) or PREFIX_CAT.get((code or "")[:2]) or "Other"


def impact(score):
    return "High" if score >= HIGH else "Medium" if score >= MED else "Low"


# ---------- helpers ----------
def load(raw, name):
    p = os.path.join(raw, name)
    if not os.path.exists(p):
        return None
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception as e:
        raise ValueError(f"Invalid raw file {name}: {e}") from e


def has(v):
    if isinstance(v,str): return bool(v.strip()) and v.strip().lower() not in {"—","–","n/a","not available","unavailable","not stated","not disclosed","null","undefined"}
    return v is not None and v != [] and v != {}

def clean(v):
    if isinstance(v,dict): return {k:x for k,y in v.items() if has(x:=clean(y))}
    if isinstance(v,list): return [clean(x) for x in v]  # preserve positional tuples
    return v if has(v) else None

def number(v):
    if isinstance(v,bool) or v is None: return None
    try:
        n=float(str(v).replace(',','')); return n if math.isfinite(n) else None
    except (TypeError,ValueError): return None

def source_url(v): return isinstance(v,str) and v.startswith(('https://','http://'))

def sourced_research(raw):
    r=raw or {}; out={"series":[],"facts":[]}
    for x in r.get('series',[]):
        if not (x.get('title') and x.get('unit') and source_url(x.get('url'))):continue
        if len(x.get('labels',[]))!=len(x.get('values',[])):raise ValueError('Research series labels and values do not match')
        pts=[(str(l),number(v)) for l,v in zip(x['labels'],x['values']) if has(l) and number(v) is not None]
        if pts:out['series'].append({**x,'labels':[l for l,v in pts],'values':[v for l,v in pts]})
    out['facts']=[x for x in r.get('facts',[]) if has(x.get('value')) and x.get('label') and source_url(x.get('url'))]
    return out if any(out.values()) else None

def sourced_insights(raw):
    r=raw or {}; charts=[]
    for x in r.get('charts',[]):
        if x.get('type') not in ('line','bar','doughnut'):continue
        z=sourced_research({'series':[x]})
        if z:charts.extend(z['series'])
    items=[x for x in r.get('items',[]) if x.get('title') and x.get('text') and x.get('tag') and source_url(x.get('url'))]
    return {'charts':charts,'items':items} if charts or items else None


def norm(t):
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()


def money(n):
    if n is None:
        return ""
    a = abs(n)
    f = lambda x, d: ("%.*f" % (d, x)).rstrip("0").rstrip(".")
    if a >= 1e9:
        return "$" + f(n / 1e9, 2) + "B"
    if a >= 1e6:
        return "$" + f(n / 1e6, 1) + "M"
    if a >= 1e3:
        return "$" + f(n / 1e3, 0) + "K"
    return "$" + str(int(n))


def mlabel(d):
    if not d:return ""
    if len(str(d))<7:return str(d)
    try:
        y,m=str(d)[:7].split("-");return f"{MONTHS[int(m)-1]} '{y[2:]}"
    except (ValueError,IndexError):return str(d)


def mdate(d):
    if not d:return ""
    if len(str(d))<7:return str(d)
    try:
        y,m=str(d)[:7].split("-");return f"{MONTHS[int(m)-1]} {y}"
    except (ValueError,IndexError):return str(d)


# ---------- sections ----------
def build_funding(c):
    rounds = c.get("rounds") or []
    if not rounds and not any(has(c.get(k)) for k in ("investors","total_funding","funding_stage","recent_moves","valuation_estimate")):
        return None
    out = []
    seen=set()
    for r in sorted(rounds, key=lambda x: x.get("date") or ""):
        key=(r.get("date"),r.get("round"),number(r.get("amount")))
        if key in seen:continue
        seen.add(key)
        pre,amount=number(r.get("pre")),number(r.get("amount"))
        post = pre + amount if pre is not None and amount is not None and not re.search(r"debt|loan|note|credit|bond",str(r.get("round","")),re.I) else None
        out.append({"date": r.get("date"), "round": r.get("round"), "amount": amount, "pre": pre,
                    "post": post, "investors": r.get("investors"), "lead": r.get("lead") or []})
    return {"rounds": out, "investors": c.get("investors") or [], "total": number(c.get("total_funding")),
            "stage": c.get("funding_stage"), "last_date": c.get("last_funding_date"),
            "valuation_estimate": c.get("valuation_estimate"), "moves": c.get("recent_moves") or []}


def build_overview(c, funding, headcount, jobs, reviews):
    kp = []
    if c.get("founded"):
        kp.append({"v": str(c["founded"]), "l": "Founded", "s": (c.get("hq") or {}).get("city", "")})
    if funding:
        vals = [r for r in funding["rounds"] if r.get("post")]
        if vals:
            last = vals[-1]
            prev = vals[-2] if len(vals) > 1 else None
            kp.append({"v": money(last["post"]), "l": f"Post-money valuation ({mdate(last['date'])})",
                       "s": f"Prior: {money(prev['post'])} ({mdate(prev['date'])})" if prev else ""})
        if funding.get("total"):
            kp.append({"v": money(funding["total"]), "l": "Disclosed total funding", "s": f"{len(funding['rounds'])} rounds", "mut": True})
    if headcount and headcount.get("total"):
        kp.append({"v": f"{headcount['total']:,}", "l": "Employees on LinkedIn", "s": headcount.get("asof_label", "")})
    elif c.get("headcount_range"):
        kp.append({"v": c["headcount_range"], "l": "Employee band"})
    if c.get("revenue_estimate"):
        kp.append({"v": c["revenue_estimate"], "l": "Estimated revenue", "s": "estimate", "mut": True})
    if c.get("products"):
        kp.append({"v": str(len(c["products"])), "l": "Products and platforms"})
    if reviews and reviews.get("overall") is not None:
        kp.append({"v": f"{reviews['overall']:.1f} / 5", "l": reviews["provider"]+" rating", "s": f"{reviews['n_sample']} recent reviews", "mut": True})
    if jobs and jobs.get("total_open"):
        kp.append({"v": f"{jobs['total_open']:,}", "l": "Open roles", "s": "provider count"})

    hq = c.get("hq") or {}
    snap = [("Legal name", c.get("legal")), ("Headquarters", ", ".join(x for x in [hq.get("city"), hq.get("country")] if x)),
            ("Company type", c.get("type")), ("Status", c.get("status")), ("Ownership", c.get("ownership")),
            ("Employee band", c.get("headcount_range")), ("Website", c.get("website")),
            ("Valuation estimate", c.get("valuation_estimate"))]
    snap = [[k, v] for k, v in snap if has(v)]
    b = c.get("business_model") or {}
    business = {k: v for k, v in {
        "gtm_motion": b.get("gtm_motion"), "gtm_type": b.get("gtm_type"), "offering_type": b.get("offering_type"),
        "revenue_model": b.get("revenue_model"), "distribution": b.get("distribution_channels"),
        "marketing": b.get("marketing_channels"), "pricing": b.get("pricing"), "costs": b.get("cost_components"),
    }.items() if has(v)}
    ov = {"kpis": kp, "snapshot": snap, "business": business, "segments": c.get("customer_segments") or [],
          "select_customers": c.get("select_customers") or [], "scale": c.get("scale_indicators") or [],
          "offices": c.get("offices") or [], "history": c.get("history")}
    return ov if any(has(v) for v in ov.values()) else None


def build_leadership(c):
    out = []
    for m in c.get("management") or []:
        name, role, cat, overview, edu, prev, li = (list(m) + [""] * 7)[:7]
        if not name:continue
        out.append({"name": name, "role": role, "category": cat, "overview": overview, "education": edu,
                    "previous": prev, "linkedin": li})
    return out or None


def build_headcount(h):
    if not h or not any(has(h.get(k)) for k in ("monthly","total_employees","growth","by_function")):
        return None
    series = sorted([x for x in h.get("monthly",[]) if x[0] and number(x[1]) is not None], key=lambda x: x[0])
    labels = [mlabel(d) for d, _ in series]
    growth = [{"months": int(number(m)), "pct": number(p)} for m, p in (h.get("growth") or []) if number(m) is not None and number(p) is not None]
    fn = [[name,number(v)] for name,v in (h.get("by_function") or []) if has(name) and number(v) is not None]
    return {"total": int(number(h.get("total_employees"))) if number(h.get("total_employees")) is not None else None, "asof_label": mdate(h["date"]) if h.get("date") else "",
            "dates": [d for d, _ in series], "labels": labels, "values": [number(v) for _, v in series], "growth": growth, "functions": fn,
            "username": h.get("linkedin_username")}


def build_traffic(t):
    if not t or not any(has(t.get(k)) for k in ("monthly","visits","bounce","ppv","time","sources")):
        return None
    t=dict(t)
    for k in ("visits","bounce","ppv","time"): t[k]=number(t.get(k))
    m = sorted((k,number(v)) for k,v in (t.get("monthly") or {}).items() if number(v) is not None)
    src_names = {"search_organic": "Organic search", "direct": "Direct", "referrals": "Referrals",
                 "social_organic": "Organic social", "gen_ai": "Gen AI", "mail": "Email", "search_paid": "Paid search",
                 "social_paid": "Paid social", "affiliate": "Affiliate", "display_ads": "Display ads"}
    sources = sorted(((src_names.get(k, k), round(number(v) * 100, 1)) for k, v in (t.get("sources") or {}).items() if number(v) is not None and number(v)>0), key=lambda x: -x[1])
    return {"labels": [mlabel(d) for d, _ in m], "values": [v for _, v in m], "visits": t.get("visits"),
            "month_label": mdate(t["month"]) if t.get("month") else "", "bounce": round(t["bounce"] * 100) if t.get("bounce") is not None else None,
            "ppv": round(t["ppv"], 2) if t.get("ppv") is not None else None,
            "time": round(t["time"]) if t.get("time") is not None else None, "sources": sources}


SUB_LABELS = {"compensation_and_benefits": "Compensation and benefits", "culture_and_values": "Culture and values",
              "diversity_and_inclusion": "Diversity and inclusion", "senior_management": "Senior management",
              "work_life_balance": "Work-life balance", "career_opportunities": "Career opportunities"}


def build_reviews(r):
    if not r or not any(has(r.get(k)) for k in ("overall","other","ratings","reviews")):
        return None
    ratings = [(d,int(v)) for d,x in (r.get("ratings") or []) if (v:=number(x)) is not None and 1<=v<=5 and v.is_integer() and d]
    dist = collections.Counter(x[1] for x in ratings)
    by_month = collections.defaultdict(list)
    for d, s in ratings:
        by_month[d[:7]].append(s)
    monthly = [{"label": mlabel(k), "avg": round(sum(v) / len(v), 2), "n": len(v)} for k, v in sorted(by_month.items())]
    o = r.get("other") or {}
    subs = [[SUB_LABELS[k], number(v)] for k, v in o.items() if k in SUB_LABELS and number(v) is not None]
    pct = lambda v: round(number(v) * 100) if number(v) is not None else None
    revs = []
    seen=set()
    for x in r.get("reviews") or []:
        key=x.get("id") or x.get("url") or (x.get("date"),x.get("title"),x.get("pros"),x.get("cons"))
        if key in seen or not any(has(x.get(k)) for k in ("title","rating","pros","cons")):continue
        seen.add(key)
        revs.append({"rating": number(x.get("rating")), "date": x.get("date"), "title": x.get("title"), "role": x.get("role"), "loc": x.get("loc"),
                     "current": x.get("current"), "years": x.get("years"), "pros": x.get("pros"), "cons": x.get("cons"),
                     "helpful": x.get("helpful"), "url": x.get("url") or (f"https://www.glassdoor.com/Reviews/Employee-Review--RVW{x['id']}.htm" if x.get("id") and (r.get("provider") or "glassdoor").lower()=="glassdoor" else None)})
    return {"provider": (r.get("provider") or "glassdoor").title(), "overall": number(r.get("overall")), "n_sample": len(ratings),
            "dist": {str(s): dist.get(s, 0) for s in (5, 4, 3, 2, 1)}, "monthly": monthly, "subs": subs,
            "recommend": pct(o.get("recommend")), "outlook": pct(o.get("business_outlook")), "ceo": pct(o.get("ceo")),
            "reviews": revs}


# ---------- jobs ----------
FN_COLORS = {"Hardware & systems engineering": "#3c6aa3", "Manufacturing & production": "#a8741a", "Corporate & G&A": "#8b8f84",
             "Mission & field operations": "#2f7d57", "Software & autonomy": "#7b5ea7", "IT & enterprise systems": "#17676a",
             "Growth & business development": "#c47f9c", "Security": "#b24a3f"}
FN_RULES = [  # first match wins; keyword based, deterministic
    ("Security", r"security|vulnerab|cyber"),
    ("IT & enterprise systems", r"\bit\b|enterprise technology|business tools|foundry|systems engineering technician|production support technician"),
    ("Software & autonomy", r"software|autonomy integration"),
    ("Mission & field operations", r"mission operations|asv operator|commissioning|diesel|instructor|emergency|fleet"),
    ("Growth & business development", r"growth|business development|sales\b"),
    ("Corporate & G&A", r"financ|fp&a|accountant|people|recruit|sourcer|legal|contracts|workplace|executive assistant|ehs|interior|project management|documentation|compliance|product designer|manager of"),
    ("Hardware & systems engineering", r"electrical|mechanical|hardware|ewis|harness|optomechanical|perception|naval architect|marine (engineer|design|build)|structural|build engineer|outfit|r&d|cad|design engineer|marine design"),
    ("Manufacturing & production", r"weld|composite|production|material|buyer|supply chain|logistics|inventory|quality|inspect|metrology|shipyard|fabricat|schedul|manufactur|supplier|product support|expedit"),
]
LEVELS = {"0-2": "Entry (0–2 yrs)", "2-5": "Mid (2–5 yrs)", "5-10": "Senior (5–10 yrs)", "10+": "Lead (10+ yrs)"}
TYPES = {"FULL_TIME": "Full-time", "INTERN": "Intern", "CONTRACTOR": "Contract", "VOLUNTEER": "Volunteer / unpaid", "PART_TIME": "Part-time"}


def fn_of(title):
    t = title.lower()
    for name, rx in FN_RULES:
        if re.search(rx, t):
            return name
    return "Other"


def short_loc(l):
    parts = [p.strip() for p in (l or "").split(",") if p.strip()]
    if not parts:
        return ""
    if len(parts) > 2:
        parts = [parts[0], parts[-1]]
    return ", ".join(parts).replace("United Kingdom", "UK")


def build_jobs(j):
    if not j or not j.get("jobs"):
        return None
    seen, rows = set(), []
    for x in j["jobs"]:
        key=x.get("url") or (norm(x.get("title")),norm(x.get("location")),x.get("posted"))
        if key in seen or not x.get("title"):
            continue
        seen.add(key)
        rows.append({"title": x["title"], "fn": fn_of(x["title"]), "loc": short_loc(x.get("location")),
                     "level": LEVELS.get(x.get("level"), x.get("level") or ""), "type": TYPES.get(x.get("type"), x.get("type") or ""),
                     "posted": (x.get("posted") or "")[:10], "url": x.get("url"), "skills": x.get("skills") or [], "description": x.get("description"), "compensation": x.get("compensation"), "provider": x.get("provider")})
    skills = collections.Counter(s for r in rows for s in r["skills"])
    return {"total_open": j.get("total_open") or len(rows), "sample": len(rows), "rows": rows,
            "fn_colors": FN_COLORS, "top_skills": skills.most_common(14)}


# ---------- news ----------
def build_news(n):
    if not n or not n.get("articles"):
        return None
    seen, rows = set(), []
    for a in sorted(n["articles"], key=lambda x: x["date"], reverse=True):
        if not a.get("title") or not a.get("date"):continue
        keys = {"t:" + norm(a["title"])}
        if a.get("url"):keys.add("u:" + a["url"].lower().rstrip("/"))
        if keys & seen:
            continue
        seen |= keys
        rows.append({"date": a["date"], "title": a["title"], "publisher": a.get("publisher"), "sentiment": str(a.get("sentiment") or "").title() if str(a.get("sentiment") or "").lower() in ("positive","negative","neutral") else None,
                     "category": a.get("category") if a.get("category") in CAT_COLORS else category(a.get("code")), "impact": impact(number(a.get("score"))) if number(a.get("score")) is not None else None,
                     "url": a.get("url"), "summary": a.get("summary") or "", "id":a.get("id"), "source_type":a.get("source_type"), "original_title":a.get("original_title")})
    return {"rows": rows, "colors": CAT_COLORS, "total_in_window": n.get("total_in_window"),
            "window_start": n.get("window_start")} if rows else None


# ---------- LinkedIn ----------
def build_linkedin(s, h, c):
    if not s or not s.get("posts"):
        return None
    seen, posts = set(), []
    for p in sorted(s["posts"], key=lambda x: x["date"], reverse=True):
        if not p.get("text") or not p.get("date"):continue
        k = norm(p["text"]) or str(p.get("id") or p.get("url"))
        if k in seen:
            continue
        seen.add(k)
        posts.append({"date": p["date"], "text": p["text"], "reactions": number(p.get("reactions")), "reposts": number(p.get("reposts")), "comments": number(p.get("comments")),
                      "reshared": p.get("reshared"), "category": p.get("category") or "Other", "url": p.get("url")})
    profiles = [x for x in (c.get("social_profiles") or []) if x.get("url")]
    return {"posts": posts, "available": s.get("total_available"), "profiles": profiles,
            "employees": (h or {}).get("total")} if posts else None


# ---------- extra sections (technology, assessment, trust, why-customers-buy, signals, M&A) ----------
def build_extra(x):
    """Pass-through of returned text. Empty blocks are dropped so the page can skip them."""
    x = x or {}
    out = {}
    t = x.get("technology") or {}
    if t and any(has(v) for v in t.values()):
        out["technology"] = t
    w = x.get("why") or {}
    if w and any(has(v) for v in w.values()):
        out["why"] = w
    sg = x.get("signals") or {}
    if sg and (sg.get("expansion") or sg.get("leadership_changes")):
        out["signals"] = sg
    a = x.get("assessment") or {}
    if a and any(has(v) for v in a.values()):
        out["assessment"] = a
    tr = x.get("trust") or {}
    if tr and any(tr.get(k) for k in ("compliance", "regulatory", "awards", "ip")):
        out["trust"] = tr
    seen, mna = set(), []
    for m in sorted(x.get("mna") or [], key=lambda m: m.get("date", ""), reverse=True):
        k = (norm(m.get("target")), m.get("date"))   # same deal can be listed twice under different ids
        if k in seen:
            continue
        seen.add(k)
        mna.append(m)
    out["mna"] = mna or None
    return out


def months_between(a, b):
    ya, ma = int(a[:4]), int(a[5:7]); yb, mb = int(b[:4]), int(b[5:7])
    return (yb - ya) * 12 + (mb - ma)


def build_glance(funding, headcount, traffic, news, reviews, jobs, linkedin):
    """Computed facts only: ratios, shares, changes. No sentences."""
    tiles = []
    if funding:
        v = [r for r in funding["rounds"] if r.get("post")]
        if len(v) > 1 and v[-2]["post"]>0 and v[-2].get("date") and v[-1].get("date"):
            a, b = v[-2], v[-1]
            tiles.append({"v": f"{b['post'] / a['post']:.1f}×", "l": f"Valuation step-up, {a['round']} to {b['round']}",
                          "s": f"{months_between(a['date'], b['date'])} months apart"})
    if headcount and headcount.get("growth"):
        g = max(headcount["growth"], key=lambda x: x["months"])
        tiles.append({"v": f"{g['pct']:+.0f}%", "l": f"Headcount growth, {g['months']} months", "s": "LinkedIn"})
    if traffic and len(traffic["values"]) > 1 and traffic["values"][0]:
        ch = (traffic["values"][-1] / traffic["values"][0] - 1) * 100
        tiles.append({"v": f"{ch:+.0f}%", "l": f"Website visits, {traffic['labels'][0]} to {traffic['labels'][-1]}"})
    if news and news["rows"]:
        top = collections.Counter(r["category"] for r in news["rows"]).most_common(1)[0]
        tiles.append({"v": f"{round(100 * top[1] / len(news['rows']))}%", "l": f"News in “{top[0]}”", "s": f"of {len(news['rows'])} stories"})
    if reviews and reviews.get("n_sample"):
        good = reviews["dist"].get("5", 0) + reviews["dist"].get("4", 0)
        tiles.append({"v": f"{round(100 * good / reviews['n_sample'])}%", "l": "Reviews rated 4–5 stars", "s": f"of {reviews['n_sample']} recent"})
    if jobs and jobs.get("rows"):
        top = collections.Counter(r["fn"] for r in jobs["rows"]).most_common(1)[0]
        tiles.append({"v": f"{round(100 * top[1] / len(jobs['rows']))}%", "l": f"Open roles in {top[0].lower()}", "s": f"of {len(jobs['rows'])} analysed"})
    if linkedin and any(p.get("reactions") is not None for p in linkedin.get("posts",[])):
        p = [x for x in linkedin["posts"][:10] if x.get("reactions") is not None]
        if p: tiles.append({"v": f"{round(sum(x['reactions'] for x in p) / len(p)):,}", "l": "Average reactions per LinkedIn post", "s": f"last {len(p)} posts"})
    return {"tiles": tiles} if tiles else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=".")
    ap.add_argument("--partial", action="store_true", help="Explicit checkpoint; disclose incomplete retrieval")
    a = ap.parse_args()
    root = os.path.abspath(a.dir)
    raw, out_dir = os.path.join(root, "raw"), os.path.join(root, "data")
    os.makedirs(out_dir, exist_ok=True)
    c = load(raw, "company.json")
    if c: c=clean(c)
    if not c:
        sys.exit("build failed: raw/company.json is required")

    coverage=validate_coverage(Path(raw),partial=a.partial)
    funding = build_funding(c)
    headcount = build_headcount(load(raw, "headcount.json"))
    jobs = build_jobs(load(raw, "jobs.json"))
    reviews = build_reviews(load(raw, "reviews.json"))
    data = {
        "meta": {"name": c.get("legal") or c.get("name"), "short": c.get("name"), "website": c.get("website"),
                 "tags": [t for t in [c.get("industry"), c.get("type"), (funding or {}).get("stage")] if t],
                 "desc": c.get("desc_short"), "asof": datetime.date.today().isoformat()},
        "overview": build_overview(c, funding, headcount, jobs, reviews),
        "products": [x for x in (c.get("products") or []) if has(x.get("name"))] or None,
        "partnerships": sorted(c.get("partnerships") or [], key=lambda x: ({"Flagship": 0, "Core": 1, "Minor": 2}.get(x.get("tier"), 3), x.get("name") or "")) or None,
        "funding": funding,
        "leadership": build_leadership(c),
        "headcount": headcount,
        "traffic": build_traffic(load(raw, "traffic.json")),
        "reviews": reviews,
        "jobs": jobs,
        "news": build_news(load(raw, "news.json")),
        "linkedin": build_linkedin(load(raw, "social.json"), headcount, c),
    }
    data.update(build_extra(load(raw, "extra.json")))
    data["research"]=sourced_research(load(raw,"research.json"))
    data["insights"]=sourced_insights(load(raw,"insights.json"))
    data["product_reviews"]=[x for x in (load(raw,"product_reviews.json") or {}).get("products",[]) if x.get("name") and any(has(x.get(k)) for k in ("rating","review_count","reviews"))] or None
    data["industry_news"]=build_news(load(raw,"industry_news.json"))
    data["additional"]=[x for x in (load(raw,"additional.json") or {}).get("groups",[]) if x.get("title") and any(has(f.get("value")) for f in x.get("fields",[]))] or None
    data["methodology"]=methodology(coverage,data)
    data["meta"]["partial"]=coverage["partial"]
    data["glance"] = build_glance(funding, headcount, data["traffic"], data["news"], reviews, jobs, data["linkedin"])
    with open(os.path.join(out_dir, "dashboard_data.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, allow_nan=False)
    present = [k for k, v in data.items() if k != "meta" and v]
    ALL = ["overview","products","technology","partnerships","funding","leadership","why","signals","assessment","trust","headcount","traffic","reviews","jobs","news","linkedin","mna","research","insights","product_reviews","industry_news","additional","methodology"]
    absent = [k for k in ALL if not data.get(k)]
    with open(os.path.join(out_dir, "build_report.json"), "w") as f:
        json.dump({"sections_present": present, "sections_absent": absent,"coverage":coverage}, f, indent=1)
    print("sections:", ", ".join(present))
    if absent:
        print("not shown (no data):", ", ".join(absent))


if __name__ == "__main__":
    main()
