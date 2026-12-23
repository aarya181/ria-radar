#!/usr/bin/env python3
"""New RIA Radar, steps 3-5: 02_candidates.csv -> 03_enriched, 04_scored, 05_ranked_with_drafts (+ report.html).

    python rank_and_draft.py            # uses ANTHROPIC_API_KEY if set, else rule-based fallbacks
    python rank_and_draft.py --no-web   # skip website fetches

Without an API key: custodian/niche come from keyword matching and drafts come from a fixed template
that only states facts present in the data. With a key, Claude extracts site fields and writes drafts.
Emails are never guessed. We only record an address the firm itself publishes on its own website
(with the page it was found on); otherwise email / email_source stay blank for you to fill by hand.
"""
import argparse
import csv
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
CUSTODIANS = ["Schwab", "Fidelity", "Pershing", "Altruist", "TD Ameritrade", "Apex", "Interactive Brokers",
              "Raymond James", "Orion", "Ascensus", "Gemini", "Vanguard"]
NICHES = {
    "physicians / medical": r"physician|doctor|medical professional|dentist",
    "business owners": r"business owner|entrepreneur|small business",
    "retirees / retirement income": r"retire(e|ment)",
    "women": r"\bwomen\b|widow",
    "tech / equity compensation": r"equity compensation|stock option|tech(nology)? (employee|professional)",
    "military / federal": r"military|veteran|federal employee",
    "fee-only / fiduciary": r"fee-only|fiduciary",
}


def load_config(path):
    return json.load(open(path))


def read_csv(path):
    return list(csv.DictReader(open(path, encoding="utf-8")))


def write_csv(path, rows, fields):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def num(s):
    try:
        return int(float(s))
    except (TypeError, ValueError):
        return None


def pretty(s, acr=False):
    """Title-case a SEC-style name without mangling LLC / LP / INC / CRD-style acronyms.
    acr=True also keeps short all-caps tokens (UBS, LPL, RBC) as they are."""
    def word(m):
        w = m.group(0)
        return w if acr and w.isupper() and len(re.sub(r"[^A-Za-z]", "", w)) <= 4 else w.capitalize()
    t = re.sub(r"[A-Za-z][A-Za-z'.]*", word, s or "")
    return re.sub(r"\b(Llc|Llp|Lp|Lllp|Pllc|Usa|Pc|Cfp|Ria|Cpa)\b", lambda m: m.group(0).upper(), t)


def month_year(s):
    """'2026-10-03' -> 'Oct 2026'."""
    try:
        return date.fromisoformat(s[:7] + "-01").strftime("%b %Y")
    except ValueError:
        return s


def truthy(s):
    return str(s).lower() in ("true", "1", "y", "yes")


# ----------------------------------------------------------------------------- pre-score (picks who to enrich)
def prescore(r):
    s = 0
    s += 3 if truthy(r.get("breakaway")) else 0
    s += 2 if r.get("website") else 0
    s += 1 if r.get("founder_name") else 0
    s += 1 if not truthy(r.get("maybe_not_new")) else 0
    return s


# ----------------------------------------------------------------------------- enrichment
def fetch_text(url, timeout=5, limit=200_000):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; pravar-radar)"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if "html" not in (resp.headers.get("Content-Type") or "html"):
                return ""
            raw = resp.read(limit).decode("utf-8", "ignore")
    except Exception:
        return ""
    raw = re.sub(r"(?is)<(script|style|noscript).*?</\1>", " ", raw)
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", raw))).strip()


def site_text(website):
    if not website:
        return ""
    base = website if re.match(r"https?://", website, re.I) else "http://" + website
    chunks = [fetch_text(base)]
    for path in ("/about", "/about-us", "/our-team", "/team"):
        t = fetch_text(urllib.parse.urljoin(base, path))
        if t:
            chunks.append(t)
            break
    return " ".join(c for c in chunks if c)[:12000]


EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
GENERIC = {"info", "contact", "hello", "office", "admin", "support", "service", "services", "team", "inquiries", "enquiries", "sales", "mail", "help"}
BAD_TLD = {"png", "jpg", "jpeg", "gif", "svg", "webp", "css", "js"}


def fetch_html(url, timeout=5, limit=300_000):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; pravar-radar)"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if "html" not in (resp.headers.get("Content-Type") or "html"):
                return ""
            return resp.read(limit).decode("utf-8", "ignore")
    except Exception:
        return ""


def find_emails(website, founder_name=""):
    """Addresses the firm publishes on its own site: [(email, page_url, kind)], best first.
    kind: 'named' (matches the founder), 'personal', or 'generic' (info@ etc). Never guessed."""
    if not website:
        return []
    base = website if re.match(r"https?://", website, re.I) else "http://" + website
    host = urllib.parse.urlparse(base).netloc.lower().removeprefix("www.")
    parts = [p.lower() for p in re.findall(r"[A-Za-z]+", founder_name or "") if len(p) > 1]
    seen, out = set(), []
    for path in ("", "/contact", "/contact-us", "/about", "/about-us", "/team", "/our-team"):
        url = urllib.parse.urljoin(base, path)
        page = fetch_html(url)
        if not page:
            continue
        txt = html.unescape(urllib.parse.unquote(page))
        for e in EMAIL_RE.findall(txt):
            e = e.lower().strip(".")
            dom = e.split("@")[1]
            if e in seen or dom.rsplit(".", 1)[-1] in BAD_TLD:
                continue
            seen.add(e)
            local = e.split("@")[0]
            kind = "generic" if local in GENERIC else ("named" if any(p in local or (len(local) >= 3 and p.startswith(local.split(".")[0])) for p in parts) else "personal")
            if not (dom == host or dom.endswith("." + host) or host.endswith("." + dom)) and kind != "named":
                continue  # an address on someone else's domain (a vendor, a footer) is not the firm's
            out.append((e, url, kind))
    order = {"named": 0, "personal": 1, "generic": 2}
    return sorted(out, key=lambda t: order[t[2]])


def claude(prompt, cfg, max_tokens=700):
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return None
    body = json.dumps({"model": cfg["llm_model"], "max_tokens": max_tokens,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request("https://api.anthropic.com/v1/messages", data=body, headers={
        "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    try:
        out = json.load(urllib.request.urlopen(req, timeout=60))
        return out["content"][0]["text"]
    except Exception as e:
        print("  LLM call failed: %s" % e, file=sys.stderr)
        return None


def extract_with_rules(text):
    found = [c for c in CUSTODIANS if re.search(re.escape(c), text, re.I)]
    niche = [n for n, pat in NICHES.items() if re.search(pat, text, re.I)]
    return {"custodian": ", ".join(found[:2]), "niche": ", ".join(niche[:2]), "tech": ""}


def extract_with_llm(text, row, cfg):
    p = ("From this RIA website text, return ONLY JSON with keys founder_names (list), prior_firm (string or ''), "
         "services (string), niche (string, who they serve), custodian (string or ''), tech (string, software they "
         "mention or ''). Use only what the text states; use '' if absent.\nFirm: %s\n\nTEXT:\n%s" % (row["name"], text))
    out = claude(p, cfg)
    if not out:
        return None
    m = re.search(r"\{.*\}", out, re.S)
    try:
        d = json.loads(m.group(0))
    except Exception:
        return None
    return {"custodian": str(d.get("custodian") or ""), "niche": str(d.get("niche") or d.get("services") or ""),
            "tech": str(d.get("tech") or ""), "founder_names": d.get("founder_names") or []}


def enrich(rows, cfg, use_web):
    ranked = sorted(rows, key=prescore, reverse=True)
    top = {r["crd"] for r in ranked[: cfg["enrich_top_n"]]}
    for r in rows:
        r.update(custodian="", niche="", tech="", enriched=False, email="", email_source="", email_kind="")
        q = urllib.parse.quote_plus("%s %s" % (r.get("founder_name") or "", r["name"]))
        r["linkedin_search"] = r.get("linkedin_url") or ("https://www.linkedin.com/search/results/people/?keywords=" + q)
        if not (use_web and r["crd"] in top and r.get("website")):
            continue
        found = find_emails(r["website"], r.get("founder_name", ""))
        if found:
            r["email"], r["email_source"], r["email_kind"] = found[0]
        text = site_text(r["website"])
        if not text:
            continue
        data = extract_with_llm(text, r, cfg) or extract_with_rules(text)
        if data.get("founder_names") and not r.get("founder_name"):
            r["founder_name"] = str(data["founder_names"][0])
        r.update({k: data.get(k, "") for k in ("custodian", "niche", "tech")})
        r["enriched"] = True
        print("  enriched %s" % r["name"], file=sys.stderr)
    return rows


# ----------------------------------------------------------------------------- scoring
# Share of the firm_age weight by days since registration. Counted in days, not months: with a 30-day
# window every firm was "0 months old" and got full points, so age didn't rank anyone. Newest first.
AGE_STEPS = [(7, 1.0), (14, 0.8), (30, 0.6), (90, 0.4), (365, 0.3), (730, 0.2), (1095, 0.1)]


def age_points(reg_date, weight, today):
    days = (today - date.fromisoformat(reg_date)).days
    return next((round(weight * share) for limit, share in AGE_STEPS if days <= limit), 0)


def known_aum(r):
    return (num(r.get("aum")) or 0) > 0


def score_row(r, cfg, today, use_custodian=True, use_aum=True):
    """Return (parts: {factor: points}, max_points: {factor: weight}). Weights are the maximums."""
    w = cfg["weights"]
    parts = {}
    parts["firm_age"] = age_points(r["reg_date"], w["firm_age"], today)
    if truthy(r.get("maybe_not_new")):
        # Probably an older firm that changed regulator: never more than the cap, never more than its own date earns.
        parts["firm_age"] = min(parts["firm_age"], cfg["maybe_not_new_age_points"])
    n = num(r.get("employees")) or 0
    parts["team_size"] = w["team_size"] if 1 <= n <= 3 else round(w["team_size"] * 0.6) if 4 <= n <= 5 else 0
    parts["breakaway"] = w["breakaway"] if truthy(r.get("breakaway")) else 0
    if use_aum:
        aum = num(r.get("aum")) or 0
        b = cfg["aum_band"]
        if aum <= 0:
            parts["aum_band"] = b["unknown_points"]
        elif b["target_min"] <= aum <= b["target_max"]:
            parts["aum_band"] = w["aum_band"]
        elif b["target_min"] / b["near_factor"] <= aum <= b["target_max"] * b["near_factor"]:
            parts["aum_band"] = round(w["aum_band"] * 0.47)
        else:
            parts["aum_band"] = 0
    if use_custodian:
        cust = (r.get("custodian") or "").lower()
        parts["custodian"] = w["custodian"] if any(c.lower() in cust for c in cfg["preferred_custodians"]) else 0
    has_site, has_name = bool(r.get("website")), bool(r.get("founder_name"))
    parts["contactable"] = w["contactable"] if has_site and has_name else round(w["contactable"] / 2) if has_site or has_name else 0
    maxes = {k: w[k] for k in parts}
    return parts, maxes


def reason(r, parts):
    bits = {
        "firm_age": "registered %s%s" % (r["reg_date"], " (CRD looks older: may have switched regulator)" if truthy(r.get("maybe_not_new")) else ""),
        "team_size": "%s-person firm" % r.get("employees"),
        "breakaway": "Left %s%s" % (pretty(r.get("prior_firm"), True) or "a large broker-dealer",
                                    " in " + month_year(r["prior_firm_end"]) if r.get("prior_firm_end") else ""),
        "aum_band": "AUM in target band",
        "custodian": "uses %s" % r.get("custodian"),
        "contactable": "website and founder name found",
    }
    prio = ["breakaway", "custodian", "aum_band", "contactable", "team_size", "firm_age"]   # tie-break: most specific first
    # Unknown AUM still earns partial points, but "AUM in target band" would be untrue for it.
    shown = [k for k in parts if parts[k] > 0 and not (k == "aum_band" and not known_aum(r))]
    top = sorted(shown, key=lambda k: (-parts[k], prio.index(k)))[:2]
    return "; ".join(bits[k] for k in top)


def score(rows, cfg):
    today = date.today()
    use_cust = any(r.get("custodian") for r in rows)
    # Most new firms report no AUM yet. If too few do, every firm gets the same "unknown" points, so AUM
    # can't rank anyone: drop it like custodian and let the factors that differ decide.
    min_share = cfg.get("aum_min_known_share", 0.5)
    use_aum = bool(rows) and sum(known_aum(r) for r in rows) >= min_share * len(rows)
    scored = []
    for r in rows:
        parts, maxes = score_row(r, cfg, today, use_cust, use_aum)
        total = sum(parts.values()) * 100.0 / sum(maxes.values())   # renormalize if a factor was dropped
        r["score"] = round(total)
        r["why_they_fit"] = reason(r, parts)
        r["score_parts"] = json.dumps(parts)
        scored.append(r)
    scored.sort(key=lambda r: (-r["score"], r["crd"]))
    for i, r in enumerate(scored, 1):
        r["rank"] = i
    if not use_cust:
        print("note: no custodian data found, custodian weight dropped and others rescaled to 100", file=sys.stderr)
    if not use_aum:
        print("note: AUM known for fewer than %d%% of firms, AUM weight dropped and others rescaled to 100"
              % round(min_share * 100), file=sys.stderr)
    return scored


# ----------------------------------------------------------------------------- drafting
def first_name(full):
    return (full or "").split(" ")[0].title() if full else ""


def observation(r):
    """One specific, source-backed observation about the firm."""
    if truthy(r.get("breakaway")) and r.get("prior_firm"):
        return "you moved from %s to start %s." % (pretty(r["prior_firm"], True), pretty(r["name"]))
    return "%s only registered on %s." % (pretty(r["name"]), r["reg_date"])


def draft_template(r, cfg):
    fn = first_name(r.get("founder_name")) or "there"
    obs = observation(r)
    one = cfg["pravar_one_liner"] or "[ADD PRAVAR ONE-LINER IN config.json]"
    subject = "Congrats on %s" % pretty(r["name"])
    body = ("Hi %s,\n\nI noticed %s\n\n%s\n\nWould you be open to a 20-minute call next week?\n\n%s\nCo-founder, Pravar"
            % (fn, obs, one, cfg["sender_name"]))
    return subject, body


def draft_llm(r, cfg):
    one = cfg["pravar_one_liner"] or "[ADD PRAVAR ONE-LINER]"
    prompt = f"""You are writing a first cold email from {cfg['sender_name']}, co-founder of Pravar, to {r.get('founder_name') or 'the founder'} at {r['name']}.

Facts about the firm (use only these, never invent):
- Registered with {r['regulator']}: {r['reg_date']}
- Team size: {r.get('employees')}
- AUM: {r.get('aum') or 'not reported'}
- Prior firm: {r.get('prior_firm') or 'unknown'}
- Custodian: {r.get('custodian') or 'unknown'}
- Niche / services: {r.get('niche') or 'unknown'}

Write a plain-text email under 90 words:
- Open with one specific, true observation about their firm (new launch, breakaway, niche).
- One sentence on what Pravar does for small, new RIAs: {one}
- Ask for a 20-minute call next week.
- Warm, peer-to-peer tone. No buzzwords, no exclamation marks.
Return: subject line, then body."""
    out = claude(prompt, cfg)
    if not out:
        return None
    lines = out.strip().splitlines()
    subj = re.sub(r"^\**subject:?\**\s*", "", lines[0], flags=re.I).strip()
    return subj, "\n".join(lines[1:]).strip()


def draft(rows, cfg):
    for r in rows:
        r["draft_subject"], r["draft_body"] = "", ""
    for r in rows[: cfg["draft_top_n"]]:
        s, b = draft_llm(r, cfg) or draft_template(r, cfg)
        r["draft_subject"], r["draft_body"] = s, b
    return rows


def carry_over(rows, prev):
    """Keep what a person typed in the UI (email, status, edited drafts) from the previous 05, by CRD."""
    old = {r["crd"]: r for r in prev}
    for r in rows:
        p = old.get(r["crd"])
        if not p:
            continue
        r["status"] = p.get("status", "")
        if p.get("email"):  # never overwrite an address with a blank one
            r.update({k: p.get(k, "") for k in ("email", "email_source", "email_kind")})
        if truthy(p.get("draft_edited")):
            r.update(draft_subject=p.get("draft_subject", ""), draft_body=p.get("draft_body", ""), draft_edited=True)
    return rows


# ----------------------------------------------------------------------------- output
OUT_FIELDS = ["rank", "name", "crd", "city", "state", "reg_date", "regulator", "employees", "aum", "founder_name",
              "linkedin_search", "phone", "website", "socials", "email", "email_source", "email_kind", "custodian", "score", "why_they_fit",
              "draft_subject", "draft_body", "breakaway", "prior_firm", "maybe_not_new", "score_parts", "niche",
              "status", "draft_edited"]


def render_html(rows, cfg):
    e = html.escape
    out = ["<!doctype html><meta charset=utf-8><title>New RIA Radar</title><style>"
           "body{font:15px system-ui;max-width:980px;margin:2rem auto;padding:0 1rem;color:#1a1a1a}"
           "details{border:1px solid #ddd;border-radius:8px;margin:.5rem 0;padding:.6rem .9rem}"
           "summary{cursor:pointer;display:flex;gap:.8rem;align-items:baseline}.s{font-weight:700;min-width:2.2rem}"
           ".m{color:#666;font-size:13px}pre{white-space:pre-wrap;background:#f6f6f6;padding:.8rem;border-radius:6px}"
           ".b{background:#e8f3ec;color:#1f6b3b;font-size:12px;padding:1px 7px;border-radius:9px}</style>",
           "<h1>New RIA Radar</h1><p class=m>%d firms ranked. Drafts are suggestions: check every fact, add the CAN-SPAM "
           "footer (postal address, opt-out) and send by hand.</p>" % len(rows)]
    for r in rows:
        loc = ", ".join(x for x in (r["city"], r["state"]) if x)
        badge = " <span class=b>breakaway</span>" if truthy(r.get("breakaway")) else ""
        out.append("<details><summary><span class=s>%s</span><b>%s</b>%s<span class=m>%s &middot; %s &middot; %s staff &middot; %s</span></summary>"
                   % (r["score"], e(pretty(r["name"])), badge, e(loc), e(r["reg_date"]), e(str(r["employees"])), e(r["why_they_fit"])))
        out.append("<p class=m>Founder: %s &middot; Phone: %s &middot; <a href='%s'>Website</a> &middot; <a href='%s'>LinkedIn</a> &middot; CRD %s</p>"
                   % (e(r.get("founder_name") or "unknown"), e(r["phone"]), e(r.get("website") or "#"), e(r["linkedin_search"]), e(r["crd"])))
        if r["draft_body"]:
            out.append("<pre><b>%s</b>\n\n%s</pre>" % (e(r["draft_subject"]), e(r["draft_body"])))
        out.append("</details>")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=os.path.join(HERE, "config.json"))
    ap.add_argument("--out-dir", default=os.path.join(HERE, "data", "out"))
    ap.add_argument("--no-web", action="store_true")
    a = ap.parse_args(argv)
    cfg = load_config(a.config)
    if not cfg["pravar_one_liner"]:
        print("warning: pravar_one_liner is empty in config.json; drafts will contain a placeholder", file=sys.stderr)

    rows = read_csv(os.path.join(a.out_dir, "02_candidates.csv"))
    rows = enrich(rows, cfg, not a.no_web)
    write_csv(os.path.join(a.out_dir, "03_enriched.csv"), rows, list(rows[0].keys()) if rows else [])
    print("03_enriched: %d rows, %d enriched" % (len(rows), sum(1 for r in rows if r["enriched"])))
    rows = score(rows, cfg)
    write_csv(os.path.join(a.out_dir, "04_scored.csv"), rows, list(rows[0].keys()) if rows else [])
    rows = draft(rows, cfg)
    out5 = os.path.join(a.out_dir, "05_ranked_with_drafts.csv")
    rows = carry_over(rows, read_csv(out5) if os.path.exists(out5) else [])
    write_csv(out5, rows, OUT_FIELDS)
    with open(os.path.join(a.out_dir, "report.html"), "w", encoding="utf-8") as f:
        f.write(render_html(rows, cfg))
    print("05: %d drafts. Open %s" % (sum(1 for r in rows if r["draft_body"]), os.path.join(a.out_dir, "report.html")))
    return rows


if __name__ == "__main__":
    main()
