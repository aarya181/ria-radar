#!/usr/bin/env python3
"""Local UI for New RIA Radar (Pravar Chalk · Glass v2).  python app.py -> http://127.0.0.1:8765

Standard library only. Binds to localhost, no login.
"""
import csv
import json
import os
import re
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "out")
CFG = os.path.join(HERE, "config.json")
PORT = int(os.environ.get("PORT", 8765))
job = {"name": "", "running": False, "log": "", "step": "", "finished": False, "error": "", "failed_step": ""}
last_days = [None]
lock = threading.Lock()
EMAIL = re.compile(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")   # also keeps the User-Agent header clean
FETCH_JOBS = ("fetch", "all_fast")
FACTORS = [("firm_age", "Firm age"), ("team_size", "Team size"), ("breakaway", "Breakaway"),
           ("aum_band", "AUM band"), ("custodian", "Custodian"), ("contactable", "Contactable")]


# ----------------------------------------------------------------------------- data
def step_label(c):
    if c[0] == "fetch_new_rias.py":
        return "fetch"
    return "score" if "--no-web" in c else "enrich"


def run_job(name, cmds):
    def go():
        for c in cmds:
            with lock:
                job["step"] = step_label(c)
                job["log"] += "$ python %s\n" % " ".join(c)
            with subprocess.Popen([sys.executable] + c, cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as p:
                for line in p.stdout:
                    if line.startswith("  enriched"):
                        line = line.rstrip() + "\n"
                    with lock:
                        job["log"] += line
            if p.returncode:   # a failed fetch must not feed stale files into scoring
                with lock:
                    job["error"], job["failed_step"] = "%s failed (exit %d)" % (c[0], p.returncode), step_label(c)
                    job["log"] += "-- %s --\n" % job["error"]
                break
        with lock:
            job["running"], job["step"] = False, ""
            if not job["error"]:
                job["finished"] = True
                job["log"] += "-- finished --\n"
    with lock:
        if job["running"]:
            return False
        job.update(name=name, running=True, log="", step="", finished=False, error="", failed_step="")
    threading.Thread(target=go, daemon=True).start()
    return True


def read_csv(name):
    p = os.path.join(OUT, name)
    try:
        return list(csv.DictReader(open(p, encoding="utf-8"))) if os.path.exists(p) else []
    except (OSError, csv.Error):
        return []


def save_rows(rs):
    fields = list(rs[0].keys())
    for r in rs:
        for k in r:
            if k not in fields:
                fields.append(k)
    with open(os.path.join(OUT, "05_ranked_with_drafts.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rs:
            w.writerow({k: r.get(k, "") for k in fields})


def stats():
    cand, enr, rk = read_csv("02_candidates.csv"), read_csv("03_enriched.csv"), read_csv("05_ranked_with_drafts.csv")
    raws = [f for f in (os.listdir(OUT) if os.path.isdir(OUT) else []) if f.startswith("01_raw") and f.endswith(".csv")]
    p = os.path.join(OUT, "05_ranked_with_drafts.csv")
    last = (lambda t: "%s %d, %d:%02d %s" % (time.strftime("%b", t), t.tm_mday, t.tm_hour % 12 or 12, t.tm_min, "AM" if t.tm_hour < 12 else "PM"))(time.localtime(os.path.getmtime(p))) if os.path.exists(p) else ""
    return {"fetch": len(cand), "raw": sum(len(read_csv(f)) for f in raws) if raws else 0,
            "ranked": len(rk), "drafts": sum(1 for r in rk if r.get("draft_body")),
            "sites": sum(1 for r in enr if r.get("website") or r.get("niche")), "last": last}


def jdump(o):
    return json.dumps(o).replace("</", "<\\/")


# ----------------------------------------------------------------------------- design system
# Pravar Chalk · Glass v2. Every colour is a token (R1); layout follows the Main / Run / Settings boards.
CSS = r"""
:root,:root[data-theme=light]{
--ground:#fafbfd;--card:#fff;--ink:#09090b;--muted:#3f3f46;--faint:#6b6b76;--hair:#e4e5ea;--sunken:#eef0f5;--edge:#8a8d99;
--accent:#1b5c36;--hov:#185130;--accentText:#1b5c36;--quiet:#d6e8d8;--warnInk:#7b5e26;--focus:#1b5c36;
--danger:#b85147;--ring:0 0 0 1px rgba(16,18,27,.06),0 12px 28px -10px rgba(16,18,27,.1);--float:0 0 0 1px rgba(16,18,27,.07),0 14px 28px -12px rgba(16,18,27,.22);
--shell:#0f1714;--rAct:#1f2b27;--rMut:#a7b4af;--rTile:#1d2723;
--bloomA:#297345;--bloomB:#b5fa59;--bloomC:#fff;--oA:.07;--oB:.07;--oC:.6;
--hero:radial-gradient(120% 140% at 0% 0%,#e6f1ea 0%,rgba(230,241,234,0) 60%),radial-gradient(90% 120% at 100% 100%,#eef6f1 0%,rgba(238,246,241,0) 60%),rgba(255,255,255,.72);
--heroSh:0 0 0 1px rgba(41,115,69,.14),inset 0 1px 0 rgba(255,255,255,.7),0 1px 2px rgba(16,18,27,.05),0 12px 28px -10px rgba(16,18,27,.12);
--dot:rgba(41,115,69,.10);--hInk:#09090b;--hSoft:#3f3f46;--hLabel:#297345;--track:rgba(41,115,69,.22);--node:#fff;--nodeRing:#8a8d99;--done:#1b5c36;--onDone:#fff;--pglow:rgba(61,154,107,.4)}
:root[data-theme=dark]{
--ground:#0c0d10;--card:#15161a;--ink:#fafafa;--muted:#d4d4d8;--faint:#a1a1aa;--hair:rgba(255,255,255,.08);--sunken:#1d1e24;--edge:#646772;
--accent:#237045;--hov:#1f633d;--accentText:#4fb07f;--quiet:#1b2e24;--warnInk:#c9a052;--focus:#4fb07f;
--danger:#d06b60;--ring:0 0 0 1px rgba(255,255,255,.08),0 12px 28px -10px rgba(0,0,0,.5);--float:0 0 0 1px rgba(255,255,255,.1),0 14px 32px -10px rgba(0,0,0,.6);
--shell:#0a0b0d;--rAct:#1a1c20;--rMut:#9b9ca3;--rTile:#16171a;
--bloomA:#237045;--bloomB:#b5fa59;--bloomC:#237045;--oA:.1;--oB:.04;--oC:.05;
--hero:#0b2a1a;--heroSh:0 0 0 1px rgba(206,231,112,.15),0 12px 28px -10px rgba(0,0,0,.5);
--dot:rgba(255,255,255,.08);--hInk:#fff;--hSoft:rgba(255,255,255,.72);--hLabel:#cee770;--track:rgba(206,231,112,.22);--node:#0b2a1a;--nodeRing:rgba(255,255,255,.5);--done:#b5fa59;--onDone:#0f1714;--pglow:rgba(181,250,89,.35)}
*{box-sizing:border-box}
html{color-scheme:light}html[data-theme=dark]{color-scheme:dark}
body{margin:0;background:var(--ground);color:var(--ink);font:400 14px/20px Geist,Inter,system-ui,sans-serif;-webkit-font-smoothing:antialiased}
h1,h2,h3,p,dl,dd,ol{margin:0}ol{padding:0;list-style:none}
button,input,select,textarea{font:inherit;color:inherit}
a{color:var(--accentText);text-decoration:none}
:focus-visible{outline:2px solid var(--focus);outline-offset:2px}
.i{flex:none;display:block}
.fig{font-family:Urbanist,Geist,sans-serif;font-weight:300;font-variant-numeric:tabular-nums;letter-spacing:-.02em}
.hide{display:none!important}[hidden]{display:none!important}
.bloom{position:fixed;width:520px;height:520px;border-radius:50%;filter:blur(140px);pointer-events:none;z-index:0}
.bloom.a{left:352px;top:-160px;background:var(--bloomA);opacity:var(--oA)}
.bloom.b{right:-80px;top:120px;background:var(--bloomB);opacity:var(--oB)}
.bloom.c{left:40%;bottom:-260px;background:var(--bloomC);opacity:var(--oC)}
/* rail */
.rail{position:fixed;left:0;top:0;bottom:0;width:232px;background:var(--shell);padding:18px 14px;display:flex;flex-direction:column;gap:22px;z-index:5}
.brand{display:flex;align-items:center;gap:10px;height:36px;padding:0 6px;color:#fff;font:600 16px/20px Geist,sans-serif}
.tile{width:32px;height:32px;border-radius:8px;background:var(--rTile);display:grid;place-items:center;flex:none}
.rail nav{display:flex;flex-direction:column;gap:2px}
.nav{position:relative;display:flex;align-items:center;gap:12px;width:100%;height:36px;padding:0 10px;border:0;border-radius:6px;background:transparent;color:var(--rMut);font:500 14px/20px Geist,sans-serif;text-decoration:none;cursor:pointer;text-align:left}
.nav:hover,.nav[aria-current=page]{background:var(--rAct);color:#fff}
.nav .bar{display:none;position:absolute;left:-14px;top:9px;bottom:9px;width:3px;border-radius:0 3px 3px 0;background:#b5fa59}
.nav[aria-current=page] .bar{display:block}
.rail .foot{margin-top:auto;padding-top:12px;box-shadow:inset 0 1px 0 var(--rAct)}
.rail :focus-visible{outline-color:#cee770}
.main{margin-left:232px;min-height:100vh;padding:32px;position:relative;z-index:1}
.main.fl{display:flex;flex-wrap:wrap;align-items:flex-start;gap:24px}
.col{max-width:960px;margin:0 auto;display:flex;flex-direction:column;gap:20px}
.ph{display:flex;align-items:center;gap:16px;flex-wrap:wrap}.ph>div:first-child{flex:1;min-width:0}
h1{font:600 24px/32px Geist,sans-serif;letter-spacing:-.02em}
.sub{margin-top:4px;color:var(--muted)}.sub .f{color:var(--faint)}
/* buttons */
.bs{display:inline-flex;align-items:center;gap:8px;height:36px;padding:0 12px;border-radius:8px;border:0;background:var(--card);box-shadow:inset 0 0 0 1px var(--edge);color:var(--ink);font:500 14px/20px Geist,sans-serif;cursor:pointer}
.bs:hover,.sec:hover{box-shadow:inset 0 0 0 1px var(--faint)}
.bp,.bq,.sec{height:44px;padding:0 18px;border:0;border-radius:8px;display:inline-flex;align-items:center;gap:8px;font:500 14px/20px Geist,sans-serif;cursor:pointer;white-space:nowrap}
.bp{background:var(--accent);color:#fff}.bp:hover{background:var(--hov)}
.sec{background:var(--card);box-shadow:inset 0 0 0 1px var(--edge);color:var(--ink)}
.bq{padding:0 14px;background:transparent;color:var(--muted)}.bq:hover{background:var(--sunken);color:var(--ink)}
.bp[disabled],.bq[disabled]{opacity:.6;cursor:default}
.ib{width:36px;height:36px;border:0;border-radius:8px;background:transparent;color:var(--muted);display:grid;place-items:center;cursor:pointer;flex:none}
.ib:hover{background:var(--sunken);color:var(--ink)}
/* toolbar + tabs */
.bar2{display:flex;align-items:center;gap:12px 16px;flex-wrap:wrap-reverse;justify-content:space-between}
.sbox{order:2;display:flex;align-items:center;gap:8px;width:220px;max-width:100%;height:36px;padding:0 12px;border-radius:8px;background:var(--card);box-shadow:inset 0 0 0 1px var(--edge);color:var(--faint)}
.sbox input{flex:1;min-width:0;height:34px;border:0;outline:0;padding:0;background:transparent;color:var(--ink)}
.sbox input::placeholder{color:var(--faint)}
.tabs{order:1;display:flex;gap:6px;flex-wrap:wrap}
.tab{height:36px;padding:0 12px;border:0;border-radius:8px;display:inline-flex;align-items:center;gap:6px;background:var(--card);color:var(--ink);font:500 14px/20px Geist,sans-serif;cursor:pointer;box-shadow:inset 0 0 0 1px var(--edge)}
.tab[aria-pressed=true]{font-weight:600;box-shadow:inset 0 0 0 1px var(--muted)}
.tab:hover{box-shadow:inset 0 0 0 1px var(--faint)}
.tab em{font:500 13px/20px Geist,sans-serif;font-style:normal;color:var(--faint)}
/* rows */
.list{display:flex;flex-direction:column;gap:2px}
.lrow{position:relative;display:grid;grid-template-columns:24px minmax(0,1fr) auto 48px 116px;column-gap:16px;align-items:center;width:calc(100% + 24px);min-height:72px;margin:0 -12px;padding:12px;border-radius:8px;text-align:left;cursor:pointer;transition:background-color .2s,box-shadow .2s}
.lrow:hover,.lrow[aria-selected=true]{background:var(--card);box-shadow:var(--ring)}
.lrow.sk{opacity:.55}
.lrow>i{position:absolute;left:0;top:0;bottom:0;width:3px;border-radius:3px 0 0 3px;background:var(--accent);opacity:0}
.lrow[aria-selected=true]>i{opacity:1}
.lrow .rk{color:var(--faint)}
.lrow .nm{min-width:0}
.lrow .nm b{display:block;font:500 15px/22px Geist,sans-serif;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.lrow .nm span{display:block;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.lrow .hm{display:flex;gap:6px;justify-content:flex-end}
.lrow .sc{font-size:26px;line-height:32px;text-align:right}
.cp{height:24px;padding:0 8px;border-radius:6px;background:var(--sunken);color:var(--muted);font:500 12px/24px Geist,sans-serif;white-space:nowrap}
.cp.w{color:var(--warnInk)}.cp.ok{background:var(--quiet);color:var(--accentText)}button.cp{border:0;cursor:pointer}
.tag{display:inline-flex;align-items:center;gap:4px;height:24px;padding:0 8px;border-radius:6px;font:500 12px/16px Geist,sans-serif;white-space:nowrap}
.tag.contacted{background:var(--quiet);color:var(--accentText)}
.tag.ready{background:var(--card);color:var(--ink);box-shadow:inset 0 0 0 1px var(--edge)}
.tag.draft{background:var(--sunken);color:var(--muted)}
.tag.skip,.tag.none{padding:0;color:var(--faint)}
.empty{display:flex;flex-direction:column;align-items:center;gap:12px;padding:56px 24px;text-align:center;background:var(--card);border-radius:16px;box-shadow:var(--ring)}
.empty .tile{width:48px;height:48px;border-radius:12px;background:var(--quiet);color:var(--accentText)}
.empty h2{font:600 22px/30px Geist,sans-serif}
/* side panel */
.lst{flex:999 1 520px;min-width:0;display:flex;flex-direction:column;gap:20px}
.panel{flex:0 1 440px;min-width:0;background:var(--card);border-radius:16px;box-shadow:var(--ring);display:flex;flex-direction:column}
.ptop{display:flex;align-items:center;gap:2px;padding:10px 12px;box-shadow:inset 0 -1px 0 var(--hair)}
.pcount{min-width:56px;text-align:center;font:500 13px/20px Geist,sans-serif;color:var(--faint);font-variant-numeric:tabular-nums}
.vsep{width:1px;height:20px;margin:0 4px;background:var(--hair)}
.pbody{padding:20px 24px;display:flex;flex-direction:column;gap:16px}
.phd{display:flex;gap:16px;align-items:flex-start}.phd>div:first-child{flex:1;min-width:0}
.phd h2{font:600 20px/28px Geist,sans-serif;letter-spacing:-.01em;text-wrap:balance}
.place{margin-top:4px;display:flex;align-items:center;gap:12px;flex-wrap:wrap;color:var(--faint)}
.big{flex:none;text-align:right}.big .fig{display:block;font-size:44px;line-height:44px}.big span:last-child{font:500 12px/16px Geist,sans-serif;color:var(--faint)}
.lead{display:flex;align-items:center;gap:8px;font:500 15px/22px Geist,sans-serif}
.lead .ic{width:28px;height:28px;border-radius:8px;background:var(--quiet);color:var(--accentText);display:grid;place-items:center;flex:none}
.facts{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));border-radius:12px;box-shadow:inset 0 0 0 1px var(--hair)}
.facts div{padding:10px 14px}.facts div+div{box-shadow:inset 1px 0 0 var(--hair)}
.facts dt{font:500 12px/16px Geist,sans-serif;color:var(--faint)}.facts dd{margin-top:2px;font:500 15px/22px Geist,sans-serif}
.brk{border-radius:12px;box-shadow:inset 0 0 0 1px var(--hair)}
.sg{display:flex;align-items:center;gap:14px;width:100%;min-height:48px;padding:0 14px;border:0;border-radius:12px;background:transparent;cursor:pointer;text-align:left}
.sg:hover{background:var(--sunken)}
.sg b{font:500 14px/20px Geist,sans-serif;white-space:nowrap}
.seg{flex:1;min-width:60px;display:flex;gap:2px;height:8px}.seg i{min-width:0;border-radius:2px;background:var(--accentText)}.seg i.lost{background:var(--hair)}
.sg .i{color:var(--faint)}.sg[aria-expanded=true] .i{transform:rotate(180deg)}
.bl{display:flex;flex-direction:column;padding:0 14px 10px}
.bl .pr{display:grid;grid-template-columns:10px minmax(0,1fr) auto;gap:10px;align-items:center;min-height:32px;box-shadow:inset 0 1px 0 var(--hair)}
.bl .pr i{width:10px;height:10px;border-radius:3px;background:var(--accentText)}
.bl .pr span{color:var(--muted)}.bl .pr em{font-style:normal;white-space:nowrap;text-align:right;font-variant-numeric:tabular-nums}
.bl p{margin:6px 0 0;font-size:13px;line-height:18px;color:var(--faint)}
.fnd{display:flex;align-items:center;gap:12px}
.av{width:36px;height:36px;border-radius:50%;flex:none;display:grid;place-items:center;background:var(--sunken);color:var(--muted);font:500 13px/20px Geist,sans-serif}
.fnd>div{flex:1;min-width:0}.fnd .ph2{font-size:13px;color:var(--faint);font-variant-numeric:tabular-nums}
.mail{margin:0 16px;padding:0 0 12px;border-radius:12px;background:var(--sunken)}
.mh{display:flex;align-items:center;gap:4px;height:44px;padding:0 6px 0 14px}.mh h3{font:600 14px/20px Geist,sans-serif}
.mh .ib.s{width:28px;height:28px;color:var(--faint)}
.mbox{margin:0 8px;border-radius:8px;background:var(--card);box-shadow:0 0 0 1px var(--hair)}
.mbox label{display:flex;align-items:center;gap:12px;min-height:44px;padding:0 14px;box-shadow:inset 0 -1px 0 var(--hair)}
.mbox label span{flex:none;width:56px;color:var(--faint);font:500 13px/20px Geist,sans-serif}
.mbox input{flex:1;min-width:0;height:42px;border:0;outline-offset:-2px;padding:0;background:transparent;color:var(--ink);font:400 14px/20px Geist,sans-serif}
.mbox input.sj{font-weight:500}
.mbox textarea{display:block;width:100%;padding:12px 14px;border:0;border-radius:0 0 8px 8px;outline-offset:-2px;background:transparent;color:var(--ink);font:400 14px/22px Geist,sans-serif;resize:vertical}
.warn{margin:10px 14px 0;display:flex;align-items:center;gap:8px;font:500 13px/20px Geist,sans-serif;color:var(--warnInk)}.warn span{flex:1}
.fres{margin:0 14px 8px;display:flex;flex-wrap:wrap;gap:6px;align-items:center}.fres:empty{display:none}.fres .nt{font-size:13px;line-height:20px;color:var(--faint)}
.mbox .fe{width:32px;height:32px;margin-right:-8px}
.menu{position:absolute;right:12px;top:52px;z-index:6;min-width:200px;padding:6px;border-radius:12px;background:var(--card);box-shadow:var(--float);display:flex;flex-direction:column}
.menu a{display:flex;align-items:center;gap:8px;height:36px;padding:0 10px;border-radius:8px;color:var(--ink);font-weight:500}.menu a:hover{background:var(--sunken)}.menu a span{color:var(--faint);font-weight:400}
.panel{position:relative}
.pfoot{margin-top:auto;padding:16px 24px;display:flex;align-items:center;gap:8px;flex-wrap:wrap}.sp{flex:1}
/* run */
.dotl{width:8px;height:8px;border-radius:50%;flex:none;display:inline-block;background:transparent;box-shadow:inset 0 0 0 1.5px var(--faint)}
.dotl.bad{background:var(--danger);box-shadow:none}.dotl.on{background:var(--done);box-shadow:none}.dotl.live{background:var(--done);box-shadow:none}
.hero{position:relative;background:var(--hero);border-radius:16px;box-shadow:var(--heroSh);padding:28px 32px 32px;overflow:hidden}
.hero .dots{position:absolute;inset:0;background:radial-gradient(circle,var(--dot) 1px,transparent 1.4px) 0 0/12px 12px;pointer-events:none}
.hin{position:relative;display:flex;flex-direction:column;gap:28px}
.hrow{display:flex;align-items:flex-end;gap:16px 24px;flex-wrap:wrap}.hrow>div{flex:1;min-width:0}
.hl{display:flex;align-items:center;gap:8px;font:500 13px/20px Geist,sans-serif;color:var(--hLabel)}
.hrow h2{margin-top:8px;display:flex;align-items:center;gap:10px;flex-wrap:wrap;font:600 20px/28px Geist,sans-serif;letter-spacing:-.01em;color:var(--hInk)}
.hrow h2 input{width:64px;height:36px;padding:0 10px;border:0;border-radius:8px;background:var(--card);color:var(--ink);box-shadow:inset 0 0 0 1px var(--edge);font:500 16px/20px Geist,sans-serif;font-variant-numeric:tabular-nums}
.lime{height:44px;padding:0 20px;border:0;border-radius:8px;display:inline-flex;align-items:center;gap:8px;background:#b5fa59;color:#0f1714;box-shadow:0 1px 0 rgba(255,255,255,.4) inset,0 6px 16px -6px rgba(41,115,69,.45);font:600 14px/20px Geist,sans-serif;cursor:pointer}
.lime:hover:not(:disabled){background:#a6ec48}
.lime:disabled{background:var(--sunken);color:var(--faint);box-shadow:none;cursor:default}
.cem{margin-top:16px;display:flex;flex-direction:column;gap:6px}.cem label{font:500 12px/16px Geist,sans-serif;color:var(--hLabel)}
.cem input{width:280px;max-width:100%;height:44px;padding:0 14px;border:0;border-radius:8px;background:var(--card);color:var(--ink);box-shadow:inset 0 0 0 1px var(--edge);font:400 14px/20px Geist,sans-serif}
.cem p{font-size:13px;line-height:18px;color:var(--hSoft)}
.trkw{position:relative}.trk{position:absolute;left:14px;top:13px;height:2px}
.trk.a{right:33%;background:var(--track)}.trk.b{background:var(--done);width:0}
.stages{position:relative;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:24px}
.stages li{display:flex;flex-direction:column;gap:14px;min-width:0}
.node{width:28px;height:28px;border-radius:50%;display:grid;place-items:center;background:var(--node);box-shadow:inset 0 0 0 1.5px var(--nodeRing);color:var(--hInk);font:600 13px/20px Geist,sans-serif}
.node.done{background:var(--done);color:var(--onDone);box-shadow:none}
.node.bad{box-shadow:inset 0 0 0 2px var(--danger)}.stages .wd.bad{color:var(--danger)}.node.live{box-shadow:inset 0 0 0 2px var(--done)}
.stages b{font:600 16px/24px Geist,sans-serif;color:var(--hInk)}
.stages .wd{font:500 12px/16px Geist,sans-serif;color:var(--hSoft)}
.stages .nm{display:flex;align-items:baseline;gap:8px}
.stages .fg{display:flex;align-items:baseline;gap:8px;margin-top:6px}.stages .fg .fig{font-size:40px;line-height:44px;color:var(--hInk);font-weight:300}.stages .fg span:last-child{color:var(--hSoft)}
.stages p{margin-top:4px;color:var(--hSoft)}
.sl{align-self:flex-start;height:32px;padding:0;border:0;background:transparent;color:var(--hLabel);font:500 13px/20px Geist,sans-serif;cursor:pointer}
.sl:hover:not(:disabled){text-decoration:underline}.sl:disabled{color:var(--hSoft);cursor:default}
.pcard{background:var(--card);border-radius:16px;box-shadow:var(--ring);padding:20px 24px;display:flex;flex-direction:column;gap:12px}
.pcard h2{font:600 16px/24px Geist,sans-serif}
.pcard .lh{display:flex;align-items:center;gap:8px}.pcard .lh span{color:var(--faint)}
.log{margin:0;padding:16px;max-height:300px;overflow:auto;border-radius:8px;background:var(--sunken);color:var(--muted);font:400 13px/20px Geist,sans-serif;font-variant-numeric:tabular-nums;white-space:pre-wrap}
@media (prefers-reduced-motion:no-preference){.live{animation:pulse 1.2s cubic-bezier(.2,.8,.2,1) infinite}@keyframes pulse{50%{box-shadow:0 0 0 6px var(--pglow)}}}
/* settings */
.card{background:var(--card);border-radius:16px;box-shadow:var(--ring);padding:24px 28px;display:flex;flex-direction:column}
.card h2{font:600 18px/24px Geist,sans-serif}
.card.g{gap:20px}
.cols{display:flex;gap:28px;flex-wrap:wrap;align-items:flex-start}
.cols>.l{flex:1 1 300px;min-width:0;display:flex;flex-direction:column;gap:16px}
.cols>.r{flex:1.2 1 360px;min-width:0;display:flex;flex-direction:column;gap:6px}
.fl2{display:flex;flex-direction:column;gap:6px;font:500 12px/16px Geist,sans-serif;color:var(--muted)}
.fl2 input,.fl2 textarea{padding:0 14px;border:0;border-radius:8px;background:var(--card);box-shadow:inset 0 0 0 1px var(--edge);font:400 14px/20px Geist,sans-serif;color:var(--ink)}
.fl2 input{height:44px}.fl2 textarea{padding:12px 14px;resize:vertical}
.fl2 small{font:400 13px/18px Geist,sans-serif;color:var(--faint)}
.pv{border-radius:12px;box-shadow:inset 0 0 0 1px var(--hair);overflow:hidden}
.pv .s{display:flex;gap:12px;padding:10px 16px;box-shadow:inset 0 -1px 0 var(--hair)}.pv .s span:first-child{width:56px;color:var(--faint)}
.pv .b{padding:14px 16px;display:flex;flex-direction:column;gap:10px;line-height:22px}
.pv mark{padding:1px 6px;border-radius:4px;background:var(--quiet);color:var(--accentText)}.pv mark.e{background:transparent;color:var(--faint);box-shadow:inset 0 0 0 1px var(--edge)}
.tot{display:flex;align-items:center;gap:16px;padding-bottom:16px}.tot h2{flex:1}
.tot .fig{font-size:24px;line-height:28px;font-weight:400}.tot>span:nth-child(3){color:var(--faint)}
.tbar{width:96px;height:6px;border-radius:3px;background:var(--sunken);overflow:hidden}.tbar i{display:block;height:100%;background:var(--accentText)}
.ar{display:flex;align-items:center;gap:16px;min-height:64px;padding:10px 0;box-shadow:inset 0 1px 0 var(--hair)}
.ar>span:first-child{flex:1;min-width:0}.ar b{display:block;font-weight:500}.ar small{display:block;font-size:13px;line-height:18px;color:var(--faint)}
.num{display:inline-flex;align-items:center;gap:4px;height:40px;padding:0 12px;border-radius:8px;box-shadow:inset 0 0 0 1px var(--edge);color:var(--faint)}
.num input{width:32px;border:0;padding:0;background:transparent;color:var(--ink);text-align:right;font-variant-numeric:tabular-nums}
.num.m input{width:44px}
.cc{display:flex;flex-wrap:wrap;justify-content:flex-end;align-items:center;gap:6px;max-width:100%}
.cc .c{display:inline-flex;align-items:center;gap:2px;height:32px;padding:0 2px 0 10px;border-radius:6px;background:var(--sunken)}
.cc .c .ib{width:28px;height:28px;border-radius:6px;color:var(--faint)}
.cc input{width:72px;height:32px;padding:0 10px;border:0;border-radius:6px;box-shadow:inset 0 0 0 1px var(--edge);background:transparent;color:var(--ink)}
.toast{position:fixed;left:50%;bottom:24px;z-index:30;display:flex;align-items:center;gap:10px;height:44px;padding:0 16px;border-radius:12px;background:var(--card);box-shadow:var(--float);font-weight:500;transform:translate(-50%,16px);opacity:0;pointer-events:none;transition:opacity .22s,transform .22s}
.toast.on{transform:translate(-50%,0);opacity:1}.toast .i{color:var(--accentText)}.toast.err .i{color:var(--danger)}
@media (max-width:760px){
.rail{position:static;width:auto;flex-direction:row;padding:18px 14px}.rail .lb,.rail .foot{display:none}.rail nav{flex-direction:row}.nav .bar{display:none!important}.nav{width:auto}
.main{margin-left:0;padding:20px 16px}.lrow{grid-template-columns:24px minmax(0,1fr) 48px}.lrow .hm{display:none}
.stages{grid-template-columns:1fr}.trkw .trk{display:none}.hero{padding:24px 20px}}
"""

_I = {
    "list": '<path d="M4 6h16M4 12h16M4 18h10"/>',
    "play": '<path d="M8 5l11 7-11 7z"/>',
    "sliders": '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4-4"/>',
    "moon": '<path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6 7 7M17 17l1.4 1.4M5.6 18.4 7 17M17 7l1.4-1.4"/>',
    "download": '<path d="M12 4v11M7.5 10.5 12 15l4.5-4.5M5 19h14"/>',
    "check": '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    "globe": '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.5 2.5 3.5 5.5 3.5 8.5s-1 6-3.5 8.5c-2.5-2.5-3.5-5.5-3.5-8.5s1-6 3.5-8.5z"/>',
    "swap": '<path d="M4 8h13M13 4l4 4-4 4M20 16H7M11 12l-4 4 4 4"/>',
    "copy": '<rect x="8.5" y="8.5" width="11" height="11" rx="2.5"/><path d="M15.5 8.5v-1a2 2 0 0 0-2-2h-6a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2h1"/>',
    "x": '<path d="M6 6l12 12M18 6 6 18"/>',
    "link": '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
    "chev": '<path d="m9 6 6 6-6 6"/>',
    "prev": '<path d="m15 6-6 6 6 6"/>',
    "down": '<path d="m7 10 5 5 5-5"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8v.01"/>',
    "alert": '<circle cx="12" cy="12" r="9"/><path d="M12 8v5M12 16v.01"/>',
    "target": '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3.5"/><path d="M12 12l5.5-5.5"/>',
    "arrow": '<path d="M5 12h14M13 6l6 6-6 6"/>',
    "linkedin": '<path fill="currentColor" stroke="none" d="M20.447 20.452h-3.554v-5.569c0-1.328-.027-3.037-1.852-3.037-1.853 0-2.136 1.445-2.136 2.939v5.667H9.351V9h3.414v1.561h.046c.477-.9 1.637-1.85 3.37-1.85 3.601 0 4.267 2.37 4.267 5.455v6.286zM5.337 7.433a2.064 2.064 0 1 1 0-4.128 2.064 2.064 0 0 1 0 4.128zm1.782 13.019H3.555V9h3.564v11.452zM22.225 0H1.771C.792 0 0 .774 0 1.729v20.542C0 23.227.792 24 1.771 24h20.451C23.2 24 24 23.227 24 22.271V1.729C24 .774 23.2 0 22.222 0h.003z"/>',
    "user": '<circle cx="12" cy="8.5" r="3.5"/><path d="M5 20a7 7 0 0 1 14 0"/>',
    "phone": '<path d="M6.5 4h3l1.5 4-2 1.5a10 10 0 0 0 5.5 5.5l1.5-2 4 1.5v3a2 2 0 0 1-2 2A15 15 0 0 1 4.5 6a2 2 0 0 1 2-2z"/>',
    "pin": '<path d="M12 21s6.5-5.5 6.5-11a6.5 6.5 0 0 0-13 0C5.5 15.5 12 21 12 21z"/><circle cx="12" cy="10" r="2.3"/>',
    "cal": '<rect x="4" y="5.5" width="16" height="14.5" rx="3"/><path d="M4 10h16M8.5 3.5v4M15.5 3.5v4"/>',
    "people": '<circle cx="9" cy="8.5" r="3.5"/><path d="M3 19.5a6 6 0 0 1 12 0"/><path d="M16 5.5a3.5 3.5 0 0 1 0 6.5M18 15a6 6 0 0 1 3 4.5"/>',
    "coin": '<circle cx="12" cy="12" r="8.5"/><path d="M14.5 9.5c-.5-1-1.5-1.5-2.5-1.5-1.4 0-2.5.8-2.5 2s1.1 1.7 2.5 2 2.5.8 2.5 2-1.1 2-2.5 2c-1.1 0-2-.5-2.5-1.5M12 6.5V8M12 16v1.5"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "mail": '<rect x="3.5" y="5.5" width="17" height="13" rx="3"/><path d="m4 8 8 5.5L20 8"/>',
    "bolt": '<path d="M13 3 5 13.5h6L10 21l8-10.5h-6z"/>',
    "bars": '<path d="M5 20V10M12 20V4M19 20v-7"/>',
    "panel": '<rect x="4" y="5" width="16" height="14" rx="2"/><path d="M9 5v14"/>',
    "building": '<path d="M4 20V9l8-5 8 5v11"/><path d="M9 20v-6h6v6"/>',
    "scale": '<path d="M12 4v16M6 20h12M5 8h14M5 8l-2.5 6a3 3 0 0 0 5 0zM19 8l-2.5 6a3 3 0 0 0 5 0z"/>',
    "LinkedIn": '<path d="M16 8a6 6 0 0 1 6 6v7h-4v-7a2 2 0 0 0-4 0v7h-4v-7a6 6 0 0 1 6-6z"/><rect x="2" y="9" width="4" height="12"/><circle cx="4" cy="4" r="2"/>',
    "Facebook": '<path d="M18 2h-3a5 5 0 0 0-5 5v3H7v4h3v8h4v-8h3l1-4h-4V7a1 1 0 0 1 1-1h3z"/>',
    "X": '<path d="M4 4l11.7 16H20L8.3 4z"/><path d="M4 20l6.8-6.8M13.2 10.8 20 4"/>',
    "Instagram": '<rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><path d="M17.5 6.5h.01"/>',
    "YouTube": '<path d="M2.5 17a24 24 0 0 1 0-10 2 2 0 0 1 1.4-1.4 50 50 0 0 1 16.2 0A2 2 0 0 1 21.5 7a24 24 0 0 1 0 10 2 2 0 0 1-1.4 1.4 50 50 0 0 1-16.2 0A2 2 0 0 1 2.5 17"/><path d="m10 15 5-3-5-3z"/>',
    "TikTok": '<path d="M21 7.9V12a10 10 0 0 1-5-2v4.5a6.5 6.5 0 1 1-8-6.3v4.3a2.5 2.5 0 1 0 4 2V3h4.1A6 6 0 0 0 21 7.9z"/>',
}


def svg(n, s=16, sw="1.5"):
    return ('<svg class="i" width="%d" height="%d" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="%s" '
            'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">%s</svg>' % (s, s, sw, _I[n]))


BASE_JS = r"""
const I=window.__I__;
const ic=(n,s,w)=>`<svg class="i" width="${s||16}" height="${s||16}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="${w||1.5}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${I[n]}</svg>`;
const $=id=>document.getElementById(id);
const esc=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const safeUrl=u=>{u=String(u||'').trim();if(!u)return '';if(!/^https?:\/\//i.test(u)){if(/^[a-z][a-z0-9+.-]*:/i.test(u))return '';u='http://'+u}return u};
const toast=(m,bad)=>{const t=$('toast');t.innerHTML=ic(bad?'info':'check')+esc(m);t.classList.toggle('err',!!bad);t.classList.add('on');clearTimeout(t._h);t._h=setTimeout(()=>t.classList.remove('on'),2200)};
(function(){const k='radar-theme',r=document.documentElement;
 const lab=()=>{const d=r.dataset.theme==='dark';$('themeIc').innerHTML=ic(d?'sun':'moon',17);$('themeLb').textContent=d?'Light theme':'Dark theme'};
 const set=t=>{r.dataset.theme=t;try{localStorage.setItem(k,t)}catch(e){}lab()};
 let t=new URLSearchParams(location.search).get('theme');try{t=t||localStorage.getItem(k)}catch(e){}
 r.dataset.theme=t||(matchMedia('(prefers-color-scheme:dark)').matches?'dark':'light');lab();
 $('theme').addEventListener('click',()=>set(r.dataset.theme==='dark'?'light':'dark'))})();
"""

LIST_JS = r"""
const D=window.__DATA__;let rows=D.rows,sel=-1,f='all',q='',open=false;
const flt={all:r=>1,breakaway:r=>r.breakaway==='True',sec:r=>r.regulator==='SEC',state:r=>(r.regulator||'').startsWith('STATE'),todo:r=>!r.status||r.status==='new'};
const TABS=[['all','All'],['breakaway','Breakaway'],['sec','SEC'],['state','State'],['todo','To contact']];
const OP=[1,.82,.64,.48,.34,.22];
const ORDER=[['firm_age','Firm age'],['team_size','Team size'],['breakaway','Breakaway'],['aum_band','AUM band'],['contactable','Contactable'],['custodian','Custodian']];
const NUMW=['none','one','two','three','four','five','six'];
const dropped=(()=>{const ps=rows.map(r=>{try{return JSON.parse(r.score_parts||'{}')}catch(e){return{}}});return ORDER.filter(([k])=>(D.weights[k]||0)>0&&ps.every(p=>p[k]==null)).map(x=>x[0])})();
const droppedNote=dropped.length?`No firm has ${dropped.map(k=>({aum_band:'AUM',custodian:'custodian'}[k]||k.replace('_',' '))).join(' or ')} data, so the other ${NUMW[ORDER.length-dropped.length]} are scaled to 100.`:'';
const TAGS={contacted:['Contacted',true],skip:['Skipped'],ready:['Ready to send'],draft:['Draft ready'],none:['No draft']};
const tagKey=r=>r.status==='contacted'?'contacted':r.status==='skip'?'skip':(r.draft_body&&r.email)?'ready':r.draft_body?'draft':'none';
const tagH=r=>{const k=tagKey(r),t=TAGS[k];return `<span class="tag ${k}">${t[1]?ic('check',12,2):''}${t[0]}</span>`};
const MON=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
const dparse=s=>{const m=/^(\d{4})-(\d\d)-(\d\d)/.exec(s||'');return m?new Date(+m[1],+m[2]-1,+m[3]):null};
const dfmt=s=>{const d=dparse(s);if(!d)return s||'—';return MON[d.getMonth()]+' '+d.getDate()+(d.getFullYear()!==new Date().getFullYear()?', '+d.getFullYear():'')};
const money=n=>{n=+n;if(!(n>0))return '';if(n>=1e9)return '$'+(n/1e9).toFixed(n>=1e10?0:1).replace(/\.0$/,'')+'B';if(n>=1e6)return '$'+(n/1e6).toFixed(n>=1e7?0:1).replace(/\.0$/,'')+'M';return '$'+Math.round(n/1e3)+'K'};
const cap=s=>s?s[0].toUpperCase()+s.slice(1):s;
function why(r){return cap((r.why_they_fit||'').replace(/registered (\d{4}-\d\d-\d\d)/,(m,d)=>{const x=dparse(d);if(!x)return m;const n=Math.round((new Date().setHours(0,0,0,0)-x)/864e5);return n<=0?'registered today':'registered '+n+' day'+(n===1?'':'s')+' ago'}).replace(/; /g,' · '))}
function lead(r){const m=(r.why_they_fit||'').split('; ').find(s=>/^left /i.test(s));if(m)return ['swap',cap(m)];
 if(r.breakaway==='True'&&r.prior_firm)return ['swap','Left '+r.prior_firm];return ['target',cap((r.why_they_fit||'').split('; ')[0])||'No standout signal yet']}
function view(){return rows.filter(r=>flt[f](r)&&(!q||(r.name+' '+r.founder_name+' '+r.city+' '+r.state).toLowerCase().includes(q)))}
function tabs(){$('tabs').innerHTML=TABS.map(([k,l])=>`<button type="button" class="tab" data-f="${k}" aria-pressed="${k===f}">${l}<em>${rows.filter(flt[k]).length}</em></button>`).join('')}
function head(){const c=rows.filter(r=>r.status==='contacted').length;$('sumln').innerHTML=`${rows.filter(r=>r.draft_body).length} drafts ready · ${c} contacted`+(D.days?`<span class="f"> · registered in the last ${D.days} days</span>`:'')}
function render(){const v=view();
 $('rows').innerHTML=v.length?v.map(r=>{const i=rows.indexOf(r),isS=(r.regulator||'').startsWith('STATE');
  return `<div class="lrow${r.status==='skip'?' sk':''}" role="button" tabindex="0" data-i="${i}" aria-selected="${i===sel}"><i></i><span class="rk">${esc(r.rank)}</span>
  <span class="nm"><b>${esc(r.name)}</b><span>${esc(why(r))}</span></span><span class="hm">${r.breakaway==='True'?'<span class="cp ok" title="Founder left a large broker-dealer">Breakaway</span>':''}<span class="cp" title="${isS?'Registered with a state regulator':'Registered with the SEC'}">${isS?'State':'SEC'}</span>${r.maybe_not_new==='True'?'<span class="cp w" title="CRD number looks older than the registration date">Older</span>':''}</span>
  <span class="fig sc">${esc(r.score)}</span><span class="hm">${tagH(r)}</span></div>`}).join(''):`<div class="empty">${ic('search',24)}<p>No firms match</p></div>`}
function paintTag(r){const t=$('ptag');if(t)t.innerHTML=tagH(r)}
function save(r,patch,quiet){const fd=new URLSearchParams({crd:r.crd,subject:$('su').value,body:$('bo').value,email:$('em').value.trim(),email_source:$('es').value.trim(),status:r.status||'new'});
 for(const k in patch)fd.set(k,patch[k]);
 return fetch('/save',{method:'POST',body:fd}).then(res=>{if(!res.ok){toast('Save failed');return false}
  r.draft_subject=fd.get('subject');r.draft_body=fd.get('body');r.email=fd.get('email');r.email_source=fd.get('email_source');r.status=fd.get('status');if(!quiet)toast('Saved');tabs();head();render();paintTag(r);return true})}
function step(d){const v=view(),r=rows[sel],k=v.indexOf(r);if(!v.length)return;const n=v[((k<0?(d>0?-1:0):k)+d+v.length)%v.length];open_(rows.indexOf(n))}
function open_(i){sel=i;history.replaceState(null,'','#'+rows[i].crd);const r=rows[i],v=view(),pos=v.indexOf(r),p=(()=>{try{return JSON.parse(r.score_parts||'{}')}catch(e){return{}}})(),w=D.weights;
 const site=safeUrl(r.website),li=safeUrl(r.linkedin_search),ld=lead(r),n=+r.employees,soc=(r.socials||'').split(';').map(x=>x.trim()).filter(Boolean).map(x=>{const k=x.indexOf(':');return [x.slice(0,k).trim(),safeUrl(x.slice(k+1))]}).filter(x=>x[0]&&x[1]);
 const items=ORDER.map(([k,l],j)=>({l,op:OP[j],has:p[k]!=null,pts:+p[k]||0,w:w[k]||0})).filter(x=>x.has||x.w>0);
 const sumW=items.filter(x=>x.has).reduce((a,x)=>a+x.w,0),sumP=items.reduce((a,x)=>a+x.pts,0);
 const parts=items.length?`<div class="brk"><button type="button" class="sg" id="pt" aria-expanded="${open}"><b>Score breakdown</b><span class="seg" aria-hidden="true">${items.filter(x=>x.pts>0).map(x=>`<i style="flex:${x.pts} 1 0;opacity:${x.op}"></i>`).join('')}<i class="lost" style="flex:${Math.max(0,sumW-sumP)} 1 0"></i></span>${ic('down',16,1.75)}</button>
  <div class="bl" id="pl"${open?'':' hidden'}>${items.map(x=>`<div class="pr"><i style="opacity:${x.op}"></i><span>${x.l}</span><em style="color:${x.has&&x.pts?'var(--ink)':'var(--faint)'}">${x.has?x.pts+' of '+x.w:'No data yet'}</em></div>`).join('')}${droppedNote?`<p>${droppedNote}</p>`:''}</div></div>`:'';
 const ini=(r.founder_name||'').split(' ').filter(Boolean).map(s=>s[0]).slice(0,2).join('')||'?';
 const nx=r.status==='contacted';
 const pn=$('panel');
 pn.hidden=false;pn.innerHTML=`<div class="ptop"><button type="button" class="ib" id="pv" aria-label="Previous firm">${ic('prev')}</button><span class="pcount">${pos<0?'–':pos+1} of ${v.length}</span><button type="button" class="ib" id="pn" aria-label="Next firm">${ic('chev')}</button><span class="sp"></span>
  ${soc.length?`<button type="button" class="ib" id="so" aria-label="Socials" title="Socials" aria-expanded="false">${ic('link')}</button><div class="menu" id="somenu" hidden>${soc.map(x=>`<a href="${esc(x[1])}" target="_blank" rel="noopener" title="${esc(x[1])}">${ic(I[x[0]]?x[0]:'link')}${esc(x[0])}</a>`).join('')}</div>`:''}${site?`<a class="ib" href="${esc(site)}" target="_blank" rel="noopener" aria-label="Website" title="Website">${ic('globe')}</a>`:''}${li?`<a class="ib" href="${esc(li)}" target="_blank" rel="noopener" aria-label="Search on LinkedIn" title="Search on LinkedIn">${ic('linkedin')}</a>`:''}<i class="vsep"></i><button type="button" class="ib" id="x" aria-label="Close">${ic('x')}</button></div>
  <div class="pbody"><div class="phd"><div><h2>${esc(r.name)}</h2><p class="place">${esc([r.city,r.state].filter(Boolean).join(', '))} · ${(r.regulator||'').startsWith('STATE')?'State':'SEC'}-registered<span id="ptag">${tagH(r)}</span></p></div>
  <div class="big"><span class="fig">${esc(r.score)}</span><span>out of 100</span></div></div>
  <p class="lead"><span class="ic">${ic(ld[0])}</span>${esc(ld[1])}</p>
  <dl class="facts"><div><dt>Team</dt><dd>${n>0?n+(n===1?' person':' people'):'—'}</dd></div><div><dt>AUM</dt><dd style="color:${+r.aum>0?'var(--ink)':'var(--faint)'}">${+r.aum>0?money(r.aum):'None yet'}</dd></div><div><dt>Registered</dt><dd>${esc(dfmt(r.reg_date))}</dd></div></dl>
  ${parts}
  <div class="fnd"><span class="av">${esc(ini)}</span><div><div style="font-weight:500;color:${r.founder_name?'var(--ink)':'var(--faint)'}">${esc(r.founder_name||'Founder not in the feed')}</div><div class="ph2">${esc(r.phone)}</div></div>${r.maybe_not_new==='True'?'<span class="cp w" title="CRD number looks older than the registration date">Older</span>':''}</div></div>
  <div class="mail"><div class="mh"><h3>First email</h3><button type="button" class="ib s" aria-label="Before sending" title="Check each fact. Add your postal address and an opt-out line before sending.">${ic('info')}</button><span class="sp"></span><button type="button" class="ib" id="copy" aria-label="Copy email" title="Copy email">${ic('copy')}</button></div>
  <div class="fres" id="fr"></div>
  <div class="mbox"><label><span>To</span><input id="em" type="email" placeholder="Address from their site" value="${esc(r.email)}"><button type="button" class="ib fe" id="fe" title="Find on the firm's site" aria-label="Find email on the firm's site">${ic('search')}</button></label><label><span>Found at</span><input id="es" type="url" placeholder="Page link" value="${esc(r.email_source)}"></label>
  <label><span>Subject</span><input id="su" class="sj" type="text" value="${esc(r.draft_subject)}"></label><textarea id="bo" aria-label="Email" rows="8" placeholder="${r.draft_body?'':'No draft outside the top '+D.draftN}">${esc(r.draft_body)}</textarea></div>
  ${D.pravarEmpty?`<p class="warn">${ic('alert')}<span>Pravar line is a placeholder</span><a href="/settings">Add it</a></p>`:''}</div>
  <div class="pfoot"><button type="button" class="bq" id="left">${r.status==='skip'||nx?'Mark as new':'Skip'}</button><span class="sp"></span><button type="button" class="sec" id="sv">Save</button><button type="button" class="bp" id="main">${nx?'Next firm':'Mark contacted'}${ic('chev')}</button></div>`;
 $('so')&&($('so').onclick=e=>{e.stopPropagation();const m=$('somenu');m.hidden=!m.hidden;$('so').setAttribute('aria-expanded',!m.hidden)});
 $('fe').onclick=async()=>{const b=$('fe');b.disabled=true;try{const j=await (await fetch('/find_email',{method:'POST',body:new URLSearchParams({crd:r.crd})})).json();
  $('fr').innerHTML=j.found&&j.found.length?j.found.map(x=>`<button type="button" class="cp ${x.kind==='generic'?'':'ok'}" data-e="${esc(x.email)}" data-s="${esc(x.source)}" title="${esc(x.source)}">${esc(x.email)}</button>`).join(''):`<span class="nt">${j.site?'None published on their site':'No website on file'}</span>`;
  }catch(e){toast('Lookup failed',1)}b.disabled=false};
 $('fr').onclick=e=>{const c=e.target.closest('[data-e]');if(c){$('em').value=c.dataset.e;$('es').value=c.dataset.s;r.email=c.dataset.e;paintTag(r);render()}};
 $('x').onclick=close_;$('pv').onclick=()=>step(-1);$('pn').onclick=()=>step(1);
 $('pt')&&($('pt').onclick=()=>{open=!open;$('pt').setAttribute('aria-expanded',open);$('pl').hidden=!open});
 $('em').oninput=e=>{r.email=e.target.value.trim();paintTag(r);render()};
 $('sv').onclick=()=>save(r,{});
 $('left').onclick=async()=>{const adv=r.status!=='skip'&&r.status!=='contacted';const v2=view(),k=v2.indexOf(r);if(await save(r,{status:adv?'skip':'new'},true)){toast('Saved');if(adv&&v2.length>1)open_(rows.indexOf(v2[(k+1)%v2.length]));else open_(i)}};
 $('main').onclick=async()=>{const v2=view(),k=v2.indexOf(r);if(await save(r,{status:'contacted'},true)){toast(nx?'Saved':'Marked contacted');if(v2.length>1)open_(rows.indexOf(v2[(k+1)%v2.length]));else open_(i)}};
 $('copy').onclick=async()=>{try{await navigator.clipboard.writeText('Subject: '+$('su').value+'\n\n'+$('bo').value);toast('Copied')}catch(e){toast('Copy blocked')}};
 render();const b=pn.getBoundingClientRect();if(b.top>innerHeight*.8||b.top<0)pn.scrollIntoView({block:'start'})}
function close_(){if(sel<0)return;const i=sel;sel=-1;history.replaceState(null,'',location.pathname);$('panel').hidden=true;render();const el=document.querySelector(`.lrow[data-i="${i}"]`);if(el)el.focus()}
$('rows').addEventListener('click',e=>{const t=e.target.closest('.lrow[data-i]');if(t)open_(+t.dataset.i)});
$('rows').addEventListener('keydown',e=>{const t=e.target.closest('.lrow[data-i]');if(!t)return;
 if(e.key==='Enter'||e.key===' '){e.preventDefault();open_(+t.dataset.i)}else if(e.key==='ArrowDown'&&t.nextElementSibling){e.preventDefault();t.nextElementSibling.focus()}else if(e.key==='ArrowUp'&&t.previousElementSibling){e.preventDefault();t.previousElementSibling.focus()}});
document.addEventListener('click',e=>{const m=$('somenu');if(m&&!m.hidden&&!e.target.closest('#somenu')){m.hidden=true;$('so').setAttribute('aria-expanded','false')}});
document.addEventListener('keydown',e=>{if(e.key==='Escape'){const m=$('somenu');if(m&&!m.hidden){m.hidden=true;return}close_()}if(e.key==='/'&&!/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)){e.preventDefault();$('q').focus()}});
$('q').oninput=e=>{q=e.target.value.toLowerCase().trim();render()};
$('tabs').addEventListener('click',e=>{const b=e.target.closest('.tab');if(b){f=b.dataset.f;tabs();render()}});
tabs();head();render();
const h0=location.hash.slice(1);if(h0){const i=rows.findIndex(r=>r.crd===h0);if(i>=0)open_(i)}
"""

RUN_JS = r"""
const D=window.__DATA__;
const PLANS={all_fast:['fetch','score'],fetch:['fetch'],rank_fast:['score'],rank_web:['enrich']};
const KEYS=['fetch','score','enrich'],NAMES=['Fetch','Score','Enrich'];
let was=false,S=D.stats;
function paint(j){const run=j.running,bad=!run&&!!j.error,plan=PLANS[j.name]||[],cur=run?(j.step||plan[0]):'';
 const done=run?plan.slice(0,Math.max(0,plan.indexOf(cur))):(j.finished?plan:bad?plan.slice(0,Math.max(0,plan.indexOf(j.failed_step))):[]);
 const lastDone=done.length?Math.max(...done.map(k=>KEYS.indexOf(k))):-1;
 $('fill').style.width=lastDone>=1?'67%':lastDone===0?'33%':'0%';
 S=j.stats||S;
 const fig=[S.fetch,S.drafts,S.sites],unit=['candidates','drafts','sites read'],
  desc=[S.raw?`Of ${S.raw} new firms in the SEC and state feeds`:'',`${S.ranked} firms ranked`,'Adds custodian and niche, about 4 min'];
 KEYS.forEach((k,n)=>{const isRun=k===cur,isDone=done.includes(k),isBad=bad&&k===j.failed_step;
  const nd=$('n'+n);nd.className='node'+(isDone?' done':isBad?' bad':isRun?' live':'');nd.innerHTML=isDone?'✓':n+1;
  const w=$('w'+n);w.className='wd'+(isBad?' bad':'');w.textContent=isBad?'Failed':isRun?'Running':isDone?'Done':run?'Waiting':n===2?'Not in Fetch and score':'';
  $('f'+n).textContent=fig[n];$('u'+n).textContent=unit[n];$('d'+n).textContent=desc[n];$('d'+n).hidden=!desc[n]});
 $('hd').className='dotl'+(run?' live':bad?' bad':j.finished?' on':'');
 $('hl').textContent=run?'Running · '+NAMES[Math.max(0,KEYS.indexOf(cur))]:bad?'Failed · '+j.error:j.finished?`Finished · ${S.ranked} firms ranked, ${S.drafts} drafts`:'Idle · '+(S.last?'last run '+S.last:'nothing run yet');
 $('allt').textContent=run?'Running…':'Fetch and score';
 $('all').disabled=run;$('days').disabled=run;$('contact').disabled=run;document.querySelectorAll('.sl').forEach(x=>x.disabled=run);
 $('lognote').textContent=run?'live':''}
async function poll(){try{const j=await (await fetch('/api/job')).json();const log=$('log');const stick=log.scrollTop+log.clientHeight>=log.scrollHeight-20;
 log.textContent=j.log||'Nothing run yet.';if(stick)log.scrollTop=log.scrollHeight;paint(j);
 if(was&&!j.running)toast(j.error||'Finished',!!j.error);was=j.running}catch(e){}}
const C=$('contact'),note=()=>$('cnote').hidden=!!C.value.trim();
try{C.value=localStorage.getItem('radar-contact')||''}catch(e){}note();
C.oninput=()=>{note();try{localStorage.setItem('radar-contact',C.value.trim())}catch(e){}};
async function start(job){const contact=C.value.trim();
 if(D.fetchJobs.includes(job)&&(!contact||!C.checkValidity())){toast(contact?'Contact email looks wrong':'Add a contact email to fetch',1);C.focus();return}
 const r=await fetch('/start',{method:'POST',body:new URLSearchParams({job,days:$('days').value||'30',contact})});
 if(!r.ok)toast((await r.json().catch(()=>({}))).error||'Could not start',1);poll()}
$('all').onclick=()=>start('all_fast');
document.querySelectorAll('.sl[data-job]').forEach(b=>b.onclick=()=>start(b.dataset.job));
poll();setInterval(poll,1000);
"""

SET_JS = r"""
const D=window.__DATA__;let cu=D.custodians.slice();
const wi=[...document.querySelectorAll('input[data-w]')];
const clamp=i=>Math.max(0,Math.min(100,parseInt(i.value,10)||0));
function paint(){const t=wi.reduce((a,i)=>a+clamp(i),0);$('tot').textContent=t;$('tot').style.color=t===100?'var(--ink)':'var(--warnInk)';
 $('tbar').style.width=Math.min(100,t)+'%';$('tbar').style.background=t===100?'var(--accentText)':'var(--warnInk)';
 $('saveln').textContent=t===100?'Changes apply on the next Score run.':t<100?`${100-t} points unassigned. Scores will top out at ${t}.`:`${t-100} points over. Scores can pass 100.`}
wi.forEach(i=>i.addEventListener('input',paint));paint();
function pv(){const s=$('sn').value.trim(),l=$('ol').value.trim(),m=$('mk');m.textContent=l||'Your line about Pravar appears here';m.className=l?'':'e';$('sig').textContent=s||'Ayon'}
$('sn').oninput=$('ol').oninput=pv;pv();
function chips(){const c=$('chips');c.querySelectorAll('.c').forEach(x=>x.remove());const a=$('addc');
 cu.forEach((n,k)=>{const s=document.createElement('span');s.className='c';s.innerHTML=esc(n)+`<button type="button" class="ib" aria-label="Remove ${esc(n)}">${ic('x',12,2)}</button>`;
  s.querySelector('button').onclick=()=>{cu.splice(k,1);chips()};c.insertBefore(s,a)});$('cust').value=cu.join(', ')}
function addc(){const a=$('addc'),v=a.value.replace(/,/g,' ').trim();if(v&&!cu.some(x=>x.toLowerCase()===v.toLowerCase())){cu.push(v);chips()}a.value=''}
$('addc').addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();addc()}});$('addc').addEventListener('blur',addc);
$('sf').addEventListener('submit',()=>{addc()});chips();
if(D.saved)toast('Saved');
"""


def page(title, active, body, script="", data=None, cls=""):
    nav = "".join('<a class="nav" href="%s" %s><span class="bar"></span>%s<span class="lb">%s</span></a>'
                  % (h, 'aria-current="page"' if k == active else "", svg(i, 17), t)
                  for k, h, i, t in (("list", "/", "list", "Ranked"), ("run", "/run", "play", "Run"), ("settings", "/settings", "sliders", "Settings")))
    head = ('<!doctype html><html lang=en data-theme=light><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">'
            '<title>%s · RIA Radar</title><link rel=preconnect href="https://fonts.googleapis.com"><link rel=preconnect href="https://fonts.gstatic.com" crossorigin>'
            '<link rel=stylesheet href="https://fonts.googleapis.com/css2?family=Geist:wght@400;500;600&family=Urbanist:wght@300;400&display=swap"><style>%s</style>'
            "<script>try{var t=new URLSearchParams(location.search).get('theme')||localStorage.getItem('radar-theme');"
            "document.documentElement.dataset.theme=t||(matchMedia('(prefers-color-scheme:dark)').matches?'dark':'light')}catch(e){}</script>" % (title, CSS))
    shell = ('<div class="bloom a"></div><div class="bloom b"></div><div class="bloom c"></div>'
             '<aside class="rail"><div class="brand"><span class="tile">%s</span><span class="lb">RIA Radar</span></div><nav>%s</nav>'
             '<div class="foot"><button class="nav" id="theme" type="button"><span id="themeIc" style="display:contents">%s</span><span class="lb" id="themeLb">Dark theme</span></button></div></aside>'
             '<main class="main %s">%s</main><div class="toast" id="toast" role="status"></div>'
             % (svg("target", 18, "1.75").replace("currentColor", "#b5fa59"), nav, svg("moon", 17), cls, body))
    d = "<script>window.__DATA__=%s</script>" % jdump(data) if data is not None else ""
    return (head + "<body>" + shell + d + "<script>window.__I__=" + jdump(_I) + "</script><script>" + BASE_JS + script + "</script>").encode()


# ----------------------------------------------------------------------------- views
def view_list():
    rs = read_csv("05_ranked_with_drafts.csv")
    if not rs:
        body = ('<div class="empty" style="flex:1"><span class="tile">%s</span><h2>No results yet</h2>'
                '<a class="bp" href="/run">%s Run</a></div>' % (svg("target", 24), svg("play")))
        return page("Ranked", "list", body, cls="fl")
    cfg = json.load(open(CFG))
    body = ('<section class="lst"><div class="ph"><div><h1><span id="cnt">%d</span> new firms</h1><p class="sub" id="sumln"></p></div>'
            '<a class="bs" href="/export">%s Export CSV</a></div>'
            '<div class="bar2"><label class="sbox">%s<input id="q" type="search" aria-label="Search" placeholder="Firm, founder or city"></label>'
            '<div class="tabs" id="tabs" role="group" aria-label="Show"></div></div><div class="list" id="rows"></div></section>'
            '<aside class="panel" id="panel" aria-label="Firm" hidden></aside>' % (len(rs), svg("download"), svg("search")))
    data = {"rows": rs, "weights": cfg["weights"], "draftN": cfg["draft_top_n"], "days": last_days[0],
            "pravarEmpty": not (cfg.get("pravar_one_liner") or "").strip()}
    return page("Ranked", "list", body, LIST_JS, data, "fl")


def view_run():
    st = stats()
    steps = [("fetch", "Fetch", "candidates", "Run fetch only", st["fetch"]), ("rank_fast", "Score", "drafts", "Run score only", st["drafts"]),
             ("rank_web", "Enrich", "sites read", "Run enrich", st["sites"])]
    li = "".join('<li><span class="node" id="n%d">%d</span><div><div class="nm"><b>%s</b><span class="wd" id="w%d"></span></div>'
                 '<div class="fg"><span class="fig" id="f%d">%d</span><span id="u%d">%s</span></div><p id="d%d" hidden></p></div>'
                 '<button type="button" class="sl" data-job="%s">%s</button></li>' % (i, i + 1, n, i, i, v, i, u, i, j, c)
                 for i, (j, n, u, c, v) in enumerate(steps))
    body = ('<div class="col"><div><h1>Run</h1><p class="sub" style="display:flex;align-items:center;gap:8px"><i class="dotl" id="hd"></i><span id="hl">Idle</span></p></div>'
            '<section class="hero" aria-label="Pipeline"><i class="dots" aria-hidden="true"></i><div class="hin"><div class="hrow"><div>'
            '<p class="hl">%s Pipeline</p><h2>Find firms registered in the last<input id="days" aria-label="Days" type="number" min="1" max="365" value="%s">days</h2>'
            '<div class="cem"><label for="contact">Contact email for SEC downloads</label><input id="contact" type="email" autocomplete="email" placeholder="you@company.com"><p id="cnote">The SEC asks for one. It stays in this browser.</p></div></div>'
            '<button type="button" class="lime" id="all"><span id="allt">Fetch and score</span>%s</button></div>'
            '<div class="trkw"><i class="trk a" aria-hidden="true"></i><i class="trk b" id="fill" aria-hidden="true"></i><ol class="stages">%s</ol></div></div></section>'
            '<section class="pcard"><div class="lh"><h2>Log</h2><span id="lognote"></span></div><pre class="log" id="log" role="log" aria-live="polite">Nothing run yet.</pre></section></div>'
            % (svg("target", 16, "1.75"), last_days[0] or 30, svg("arrow", 16, "1.75"), li))
    return page("Run", "run", body, RUN_JS, {"stats": st, "fetchJobs": FETCH_JOBS})


def view_settings(saved=False):
    c = json.load(open(CFG))
    hints = {"firm_age": "newer scores higher", "team_size": "1 to 5 people", "breakaway": "left a big broker-dealer",
             "aum_band": "inside your target", "custodian": "uses one you prefer", "contactable": "website and founder name"}
    e = lambda s: str(s).replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")
    mm = lambda v: ("%g" % (v / 1e6))
    w = "".join('<label class="ar"><span><b>%s</b><small>%s</small></span><span class="num"><input type="number" min="0" max="100" name="w_%s" data-w="%s" value="%s" aria-label="%s points">pts</span></label>'
                % (n, hints[k], k, k, c["weights"][k], n) for k, n in FACTORS)
    a = c["aum_band"]
    body = ('<form method="post" action="/settings" class="col" id="sf"><div class="ph"><div><h1>Settings</h1><p class="sub" id="saveln"></p></div><button class="bp" type="submit">Save</button></div>'
            '<section class="card g"><h2>Your emails</h2><div class="cols"><div class="l">'
            '<label class="fl2">Signed by<input id="sn" type="text" name="sender_name" value="%s"></label>'
            '<label class="fl2">One line about Pravar<textarea id="ol" name="pravar_one_liner" rows="4" placeholder="One true sentence a new adviser would care about">%s</textarea><small>Goes into every draft, word for word.</small></label></div>'
            '<div class="r"><span class="fl2" style="gap:0">Preview</span><div class="pv"><div class="s"><span>Subject</span><span style="font-weight:500">Congrats on Maple &amp; Main Financial</span></div>'
            '<div class="b"><p>Hi Victor,</p><p>I noticed you moved from UBS to start Maple &amp; Main Financial.</p><p><mark id="mk"></mark></p><p>Would you be open to a 20-minute call next week?</p>'
            '<p><span id="sig"></span><br><span style="color:var(--faint)">Co-founder, Pravar</span></p></div></div></div></div></section>'
            '<section class="card"><div class="tot"><h2>How firms are scored</h2><span class="fig" id="tot"></span><span>of 100</span><span class="tbar" aria-hidden="true"><i id="tbar"></i></span></div>%s</section>'
            '<section class="card"><h2 style="padding-bottom:16px">Who counts as a fit</h2>'
            '<div class="ar"><span><b>Target AUM</b><small>Firms with no AUM yet get partial points</small></span>'
            '<span class="num">$<input style="width:44px" type="number" step="any" min="0" name="aum_min_m" value="%s" aria-label="Minimum AUM in millions">M</span><span style="color:var(--faint)">to</span>'
            '<span class="num">$<input style="width:44px" type="number" step="any" min="0" name="aum_max_m" value="%s" aria-label="Maximum AUM in millions">M</span></div>'
            '<div class="ar" style="flex-wrap:wrap"><span style="flex:1 1 200px"><b>Preferred custodians</b><small>Type a name, then Enter</small></span>'
            '<span class="cc" id="chips"><input type="text" id="addc" placeholder="Add" aria-label="Add custodian"></span><input type="hidden" name="custodians" id="cust"></div></section></form>'
            % (e(c["sender_name"]), e(c["pravar_one_liner"]), w, mm(a["target_min"]), mm(a["target_max"])))
    return page("Settings", "settings", body, SET_JS, {"custodians": c["preferred_custodians"], "saved": bool(saved)})


# ----------------------------------------------------------------------------- server
class H(BaseHTTPRequestHandler):
    def send(self, body, code=200, ctype="text/html; charset=utf-8", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/":
            self.send(view_list())
        elif u.path == "/run":
            self.send(view_run())
        elif u.path == "/settings":
            self.send(view_settings("saved" in u.query))
        elif u.path == "/api/job":
            with lock:
                j = dict(job)
            j["stats"] = stats()
            self.send(json.dumps(j).encode(), ctype="application/json", extra={"Cache-Control": "no-store"})
        elif u.path == "/export":
            f = os.path.join(OUT, "05_ranked_with_drafts.csv")
            self.send(open(f, "rb").read() if os.path.exists(f) else b"", ctype="text/csv",
                      extra={"Content-Disposition": "attachment; filename=ranked_with_drafts.csv"})
        else:
            self.send(b"not found", 404, "text/plain")

    def do_POST(self):
        # Any page the person visits could post here; browsers always send Origin on cross-site POSTs.
        port = self.server.server_address[1]
        if self.headers.get("Origin") not in (None, "http://127.0.0.1:%d" % port, "http://localhost:%d" % port):
            self.send(b"cross-origin request refused", 403, "text/plain")
            return
        n = int(self.headers.get("Content-Length") or 0)
        f = {k: v[0] for k, v in parse_qs(self.rfile.read(n).decode(), keep_blank_values=True).items()}
        p = urlparse(self.path).path
        if p == "/start":
            days = f.get("days", "30") if f.get("days", "30").isdigit() else "30"
            contact = f.get("contact", "").strip()
            if f.get("job") in FETCH_JOBS and not EMAIL.fullmatch(contact):
                self.send(jdump({"error": "Add a valid contact email to fetch" if contact else "Add a contact email to fetch"}).encode(),
                          400, "application/json")
                return
            fetch = ["fetch_new_rias.py", "--days", days, "--contact=" + contact]   # "=" so a leading "-" can't read as a flag
            fast, web = ["rank_and_draft.py", "--no-web"], ["rank_and_draft.py"]
            cmds = {"fetch": [fetch], "rank_fast": [fast], "rank_web": [web], "all_fast": [fetch, fast]}.get(f.get("job"))
            ok = bool(cmds) and run_job(f["job"], cmds)
            if ok and fetch in cmds:
                last_days[0] = int(days)
            self.send(jdump({} if ok else {"error": "Already running" if cmds else "Unknown job"}).encode(), 200 if ok else 409, "application/json")
        elif p == "/find_email":
            import rank_and_draft as rd
            row = next((r for r in read_csv("05_ranked_with_drafts.csv") if r["crd"] == f.get("crd")), None)
            if not row:
                self.send(b"{}", 404, "application/json")
                return
            found = rd.find_emails(row.get("website", ""), row.get("founder_name", ""))
            self.send(jdump({"found": [{"email": e, "source": u, "kind": k} for e, u, k in found[:6]],
                             "site": bool(row.get("website"))}).encode(), 200, "application/json")
        elif p == "/save":
            rs, hit = read_csv("05_ranked_with_drafts.csv"), False
            for r in rs:
                if r["crd"] == f.get("crd"):
                    hit = True
                    for k, col in (("subject", "draft_subject"), ("body", "draft_body"), ("email", "email"),
                                   ("email_source", "email_source"), ("status", "status")):
                        if k in f:
                            # rank_and_draft keeps an edited draft on re-runs. Forms send textarea newlines as \r\n.
                            if col.startswith("draft_") and f[k].replace("\r\n", "\n") != r.get(col, "").replace("\r\n", "\n"):
                                r["draft_edited"] = "True"
                            r[col] = f[k]
            if hit:
                save_rows(rs)
            self.send(b"{}", 200 if hit else 404, "application/json")
        elif p == "/settings":
            c = json.load(open(CFG))
            c["sender_name"] = f.get("sender_name", "").strip() or c["sender_name"]   # drafts are signed, so never blank
            c["pravar_one_liner"] = f.get("pravar_one_liner", "").strip()
            c["preferred_custodians"] = [x.strip() for x in f.get("custodians", "").split(",") if x.strip()]
            try:
                for k, _ in FACTORS:
                    c["weights"][k] = max(0, min(100, int(f["w_" + k])))
                if "aum_min_m" in f:
                    lo, hi = int(round(float(f["aum_min_m"]) * 1_000_000)), int(round(float(f["aum_max_m"]) * 1_000_000))
                else:
                    lo, hi = int(f["aum_min"]), int(f["aum_max"])
                c["aum_band"]["target_min"], c["aum_band"]["target_max"] = lo, hi
            except (ValueError, KeyError, OverflowError):
                self.send(b"Weights and AUM must be whole numbers.", 400, "text/plain")
                return
            json.dump(c, open(CFG, "w"), indent=2)
            self.send(b"", 303, extra={"Location": "/settings?saved=1"})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print("New RIA Radar at http://127.0.0.1:%d" % PORT)
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
