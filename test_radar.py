import io, json, os, shutil, tempfile, threading, time, unittest, urllib.error, urllib.parse, urllib.request, xml.etree.ElementTree as ET
from unittest import mock
from datetime import date, timedelta
import fetch_new_rias as F
import rank_and_draft as R
import app as A

SEC = """<Firm><Info FirmCrdNb="9" BusNm="NEW CO" LegalNm="NEW CO LLC"/><MainAddr City="AUSTIN" State="TX" PhNb="1"/>
<Rgstn FirmType="Registered" St="APPROVED" Dt="2026-12-10"/><FormInfo><Part1A>
<Item1><WebAddrs><WebAddr>https://newco.com</WebAddr><WebAddr>https://linkedin.com/in/x</WebAddr>
<WebAddr>https://x.com/newco; https://www.facebook.com/newco</WebAddr><WebAddr>https://box.com/newco</WebAddr></WebAddrs></Item1>
<Item5A TtlEmp="2"/><Item5B Q5B1="1"/><Item5F Q5F2C="0"/><Item5G Q5G1="Y" Q5G2="N"/></Part1A></FormInfo></Firm>"""
STATE = """<Firm><Info FirmCrdNb="8" BusNm="ST CO"/><MainAddr PhNb="2"/><StateRgstn><Rgltrs>
<Rgltr Cd="VA" St="APPROVED" Dt="2026-12-01"/><Rgltr Cd="MD" St="APPROVED" Dt="2026-12-05"/></Rgltrs></StateRgstn>
<FormInfo><Part1A><Item1><WebAddrs/></Item1><Item3C StateCD="VA"/><Item5A TtlEmp="9"/><Item5G Q5G1="N" Q5G2="Y"/></Part1A></FormInfo></Firm>"""
CFG = R.load_config(os.path.join(os.path.dirname(__file__), "config.json"))


class Fetch(unittest.TestCase):
    since = date(2026, 11, 22)

    def test_sec_firm(self):
        r = F.parse_firm(ET.fromstring(SEC), "sec", self.since)
        self.assertEqual((r["crd"], r["regulator"], r["employees"], r["plans"]), ("9", "SEC", 2, True))
        self.assertEqual((r["website"], r["linkedin_url"]), ("https://newco.com", "https://linkedin.com/in/x"))

    def test_socials_keep_every_profile_by_platform(self):
        r = F.parse_firm(ET.fromstring(SEC), "sec", self.since)
        self.assertEqual(r["socials"], "LinkedIn: https://linkedin.com/in/x; X: https://x.com/newco; Facebook: https://www.facebook.com/newco")
        got = [F.social_platform(u) for u in ("https://box.com/a", "x.com/a", "https://mobile.twitter.com/a", "https://notx.com/a",
                                              "https://jo.substack.com", "https://podcasts.apple.com/us/a", "https://apple.com/a", "http://[bad")]
        self.assertEqual(got, ["", "X", "X", "", "Substack", "Apple Podcasts", "", ""])
        self.assertEqual(F.socials_field(["https://www.linkedin.com", "http://youtube.com/@a", "https://www.youtube.com/@a/"]),
                         "YouTube: http://youtube.com/@a")   # bare home page skipped, same profile once

    def test_old_sec_firm_dropped(self):
        self.assertIsNone(F.parse_firm(ET.fromstring(SEC.replace("2026-12-10", "2020-01-01")), "sec", self.since))

    def test_state_uses_earliest_approval(self):
        r = F.parse_firm(ET.fromstring(STATE), "state", self.since)
        self.assertEqual(r["reg_date"], "2026-12-01")

    def test_filter_and_sec_precedence(self):
        a = F.parse_firm(ET.fromstring(SEC), "sec", self.since)
        b = F.parse_firm(ET.fromstring(STATE), "state", self.since)
        self.assertEqual(len(F.apply_filter([a, b], 5)), 1)           # state firm has 9 staff
        dup = dict(b, crd="9")
        self.assertEqual([x["regulator"] for x in F.merge_sec_over_state([a], [dup])], ["SEC"])

    def test_breakaway(self):
        p = {"name": "A B", "designations": "", "start": date(2026, 12, 1),
             "prevs": [("MERRILL LYNCH, PIERCE", date(2026, 9, 1))]}
        self.assertTrue(F.summarize_people([p], "2026-12-10")["breakaway"])
        p["prevs"] = [("MERRILL LYNCH, PIERCE", date(2020, 9, 1))]
        self.assertFalse(F.summarize_people([p], "2026-12-10")["breakaway"])

    def test_large_independent_bds_count_as_breakaway(self):
        for org in ("LPL FINANCIAL LLC", "OSAIC WEALTH, INC.", "CETERA ADVISOR NETWORKS LLC",
                    "COMMONWEALTH EQUITY SERVICES, LLC", "CAMBRIDGE INVESTMENT RESEARCH, INC.",
                    "KESTRA INVESTMENT SERVICES, LLC", "SECURITIES AMERICA, INC.", "MML INVESTORS SERVICES, LLC"):
            self.assertTrue(F.is_large_bd(org), org)
        for org in ("SMALLTOWN CAPITAL LLC", "LINCOLN INVESTMENT PLANNING, LLC", ""):
            self.assertFalse(F.is_large_bd(org), org)
        p = {"name": "A B", "designations": "", "start": date(2026, 12, 1), "prevs": [("LPL FINANCIAL LLC", date(2026, 10, 1))]}
        self.assertTrue(F.summarize_people([p], "2026-12-10")["breakaway"])


class Download(unittest.TestCase):
    old = ["IA_FIRM_SEC_Feed_12_22_2026.xml.gz", "IA_FIRM_STATE_Feed_12_22_2026.xml.gz", "IA_INDVL_Feed_12_22_2026.xml.zip"]

    def run_ensure(self, manifest):
        d = tempfile.mkdtemp()
        for n in self.old:
            open(os.path.join(d, n), "w").close()
        got = []
        net = (lambda *a, **k: io.BytesIO(json.dumps({"files": manifest}).encode())) if manifest is not None else mock.Mock(side_effect=OSError("offline"))
        with mock.patch.object(F.urllib.request, "urlopen", net), mock.patch.object(F, "http_get", lambda url, dest, c: got.append(os.path.basename(dest))), \
                mock.patch("sys.stderr", io.StringIO()) as err:
            files = F.ensure_files(d, "")
        return {k: os.path.basename(v) for k, v in files.items()}, got, err.getvalue()

    def test_downloads_only_newer_feeds(self):
        files, got, _ = self.run_ensure([{"name": "IA_FIRM_SEC_Feed_01_02_2027.xml.gz"}, {"name": "IA_FIRM_STATE_Feed_12_22_2026.xml.gz"},
                                         {"name": "IA_INDVL_Feed_12_20_2026.xml.zip"}])
        self.assertEqual(got, ["IA_FIRM_SEC_Feed_01_02_2027.xml.gz"])     # newer across the year end; older/equal kept
        self.assertEqual(files, {"sec": "IA_FIRM_SEC_Feed_01_02_2027.xml.gz", "state": self.old[1], "indvl": self.old[2]})

    def test_offline_uses_local_files(self):
        files, got, err = self.run_ensure(None)
        self.assertEqual((got, sorted(files.values())), ([], sorted(self.old)))
        self.assertIn("warning", err)


class Score(unittest.TestCase):
    base = {"reg_date": date.today().isoformat(), "employees": "2", "aum": "0", "breakaway": "False",
            "website": "x.com", "founder_name": "A B", "maybe_not_new": "False", "custodian": ""}

    def test_breakaway_ranks_higher_and_scores_in_range(self):
        rows = score_rows([dict(self.base, crd="1", name="a", breakaway="True", prior_firm="UBS"),
                           dict(self.base, crd="2", name="b")])
        self.assertEqual(rows[0]["crd"], "1")
        self.assertTrue(all(0 <= r["score"] <= 100 for r in rows))
        self.assertIn("Left UBS", rows[0]["why_they_fit"])

    def test_maybe_not_new_penalised(self):
        rows = score_rows([dict(self.base, crd="1", name="a", maybe_not_new="True"), dict(self.base, crd="2", name="b")])
        self.assertEqual(rows[0]["crd"], "2")

    def test_newer_firm_ranks_higher_within_30_days(self):
        today = date.today()
        rows = score_rows([dict(self.base, crd="1", name="a", reg_date=(today - timedelta(days=25)).isoformat()),
                           dict(self.base, crd="2", name="b", reg_date=(today - timedelta(days=3)).isoformat())])
        self.assertEqual(rows[0]["crd"], "2")
        self.assertGreater(rows[0]["score"], rows[1]["score"])

    def test_age_points_never_rise_with_age(self):
        today = date.today()
        pts = [R.age_points((today - timedelta(days=d)).isoformat(), 25, today) for d in range(0, 1200, 5)]
        self.assertEqual(pts, sorted(pts, reverse=True))
        self.assertEqual(pts[0], 25)
        self.assertEqual(pts[-1], 0)

    def test_maybe_not_new_never_beats_its_own_age(self):
        old = (date.today() - timedelta(days=60)).isoformat()
        parts, _ = R.score_row(dict(self.base, reg_date=old, maybe_not_new="True"), CFG, date.today())
        self.assertEqual(parts["firm_age"], R.age_points(old, CFG["weights"]["firm_age"], date.today()))

    def test_aum_dropped_when_most_firms_have_none(self):
        rows = score_rows([dict(self.base, crd="1", name="a"), dict(self.base, crd="2", name="b"),
                           dict(self.base, crd="3", name="c", aum="100000000")])
        for r in rows:
            self.assertNotIn("aum_band", json.loads(r["score_parts"]))
            self.assertTrue(0 <= r["score"] <= 100)

    def test_aum_kept_when_most_firms_report_it(self):
        rows = score_rows([dict(self.base, crd="1", name="a", aum="5000000000"),
                           dict(self.base, crd="2", name="b", aum="100000000"),
                           dict(self.base, crd="3", name="c")])
        self.assertEqual(rows[0]["crd"], "2")   # inside the target band
        self.assertIn("aum_band", json.loads(rows[0]["score_parts"]))

    def test_reason_never_claims_band_for_unknown_aum(self):
        rows = score_rows([dict(self.base, crd="1", name="a", aum="100000000"),
                           dict(self.base, crd="2", name="b", aum="100000000"),
                           dict(self.base, crd="3", name="c", website="", founder_name="", employees="9")])
        unknown = next(r for r in rows if r["crd"] == "3")
        self.assertIn("aum_band", json.loads(unknown["score_parts"]))
        self.assertNotIn("AUM", unknown["why_they_fit"])

    def test_template_draft_is_short_and_truthful(self):
        s, b = R.draft_template(dict(self.base, name="X CAPITAL LLC", breakaway="True", prior_firm="UBS"), CFG)
        self.assertLess(len(b.split()), 90)
        self.assertIn("X Capital LLC", b)


class Rerun(unittest.TestCase):
    def test_rank_rerun_keeps_manual_work(self):
        d = tempfile.mkdtemp()
        cand = [dict(Score.base, crd=c, name="F%s LLC" % c, regulator="SEC", city="", state="TX", phone="", linkedin_url="",
                     prior_firm="", prior_firm_end="") for c in ("1", "2")]
        R.write_csv(os.path.join(d, "02_candidates.csv"), cand, list(cand[0]))
        rank = lambda: R.main(["--out-dir", d, "--no-web"])
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": ""}), mock.patch("sys.stdout", io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
            rank()
            p5 = os.path.join(d, "05_ranked_with_drafts.csv")
            rows = R.read_csv(p5)
            for r in rows:
                r.update(email="a@" + r["crd"], email_source="src", status="contacted")
            rows[0].update(draft_subject="My subject", draft_body="My body", draft_edited="True")
            R.write_csv(p5, rows, list(rows[0]))
            rank()
        new = {r["crd"]: r for r in R.read_csv(p5)}
        a, b = new[rows[0]["crd"]], new[rows[1]["crd"]]
        self.assertEqual((a["email"], a["email_source"], a["status"]), ("a@" + a["crd"], "src", "contacted"))
        self.assertEqual((a["draft_subject"], a["draft_body"]), ("My subject", "My body"))
        self.assertEqual(b["status"], "contacted")
        self.assertEqual(b["draft_subject"], rows[1]["draft_subject"])   # unedited draft is regenerated

    def test_socials_reach_the_ui_data(self):
        d = tempfile.mkdtemp()
        cand = [dict(Score.base, crd="1", name="F LLC", regulator="SEC", city="", state="TX", phone="", linkedin_url="",
                     prior_firm="", prior_firm_end="", socials="X: https://x.com/f")]
        R.write_csv(os.path.join(d, "02_candidates.csv"), cand, list(cand[0]))
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": ""}), mock.patch("sys.stdout", io.StringIO()), mock.patch("sys.stderr", io.StringIO()):
            R.main(["--out-dir", d, "--no-web"])
        for n in ("03_enriched.csv", "04_scored.csv", "05_ranked_with_drafts.csv"):
            self.assertEqual(R.read_csv(os.path.join(d, n))[0]["socials"], "X: https://x.com/f", n)
        with mock.patch.object(A, "OUT", d):
            self.assertIn(b'"socials": "X: https://x.com/f"', A.view_list())


class App(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        shutil.copy(os.path.join(os.path.dirname(__file__), "config.json"), os.path.join(d, "config.json"))
        for k, v in (("OUT", d), ("CFG", os.path.join(d, "config.json"))):
            p = mock.patch.object(A, k, v)
            p.start()
            self.addCleanup(p.stop)
        self.srv = A.ThreadingHTTPServer(("127.0.0.1", 0), A.H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def post(self, path, data, headers=None):
        url = "http://127.0.0.1:%d%s" % (self.srv.server_address[1], path)
        req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), headers=headers or {})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read()

    def test_fetch_starts_without_contact_email(self):
        got = []
        with mock.patch.object(A, "run_job", lambda n, c: got.append(c) or True):
            self.assertEqual(self.post("/start", {"job": "fetch", "days": "7"})[0], 200)
            # an old page that still sends a contact must not get it onto the command line
            self.assertEqual(self.post("/start", {"job": "all_fast", "contact": "a@b.co\r\nX: y"})[0], 200)
        fetch7, fetch30 = ["fetch_new_rias.py", "--days", "7"], ["fetch_new_rias.py", "--days", "30"]
        self.assertEqual(got, [[fetch7], [fetch30, ["rank_and_draft.py", "--no-web"]]])
        with urllib.request.urlopen("http://127.0.0.1:%d/run" % self.srv.server_address[1]) as r:
            self.assertNotIn(b'id="contact"', r.read())
        self.assertEqual((F.user_agent(""), F.user_agent("me@x.co")), ("pravar-new-ria-radar", "pravar-new-ria-radar (me@x.co)"))

    def wait_job(self):
        for _ in range(200):
            with A.lock:
                if not A.job["running"]:
                    return dict(A.job)
            time.sleep(0.02)
        self.fail("job still running")

    def test_run_job_stops_on_failure(self):
        self.assertTrue(A.run_job("t", [["-c", "import sys; sys.exit(3)"], ["-c", "print('second')"]]))
        j = self.wait_job()
        self.assertEqual(j["error"], "-c failed (exit 3)")
        self.assertNotIn("second", j["log"])
        self.assertNotIn("-- finished --", j["log"])
        self.assertTrue(A.run_job("t", [["-c", "print('ok')"]]))
        j = self.wait_job()
        self.assertEqual(j["error"], "")
        self.assertIn("-- finished --", j["log"])


    def test_blank_fields_clear_but_sender_stays(self):
        R.write_csv(os.path.join(A.OUT, "05_ranked_with_drafts.csv"),
                    [{"crd": "1", "draft_subject": "S", "draft_body": "B", "email": "a@b.co", "email_source": "x"}], R.OUT_FIELDS)
        code, _ = self.post("/save", {"crd": "1", "subject": "S", "body": "B", "email": "", "email_source": "", "status": "skip"})
        r = A.read_csv("05_ranked_with_drafts.csv")[0]
        self.assertEqual((code, r["email"], r["email_source"], r["status"], r["draft_edited"]), (200, "", "", "skip", ""))
        self.post("/save", {"crd": "1", "subject": "S", "body": ""})
        r = A.read_csv("05_ranked_with_drafts.csv")[0]
        self.assertEqual((r["draft_body"], r["draft_edited"]), ("", "True"))
        sender = json.load(open(A.CFG))["sender_name"]
        form = {"sender_name": " ", "pravar_one_liner": "", "custodians": "", "aum_min": "1", "aum_max": "2"}
        form.update({"w_" + k: "10" for k, _ in A.FACTORS})
        self.assertEqual(self.post("/settings", form)[0], 200)   # urllib follows the 303
        c = json.load(open(A.CFG))
        self.assertEqual((c["sender_name"], c["pravar_one_liner"], c["preferred_custodians"]), (sender, "", []))


    def test_cross_origin_post_refused(self):
        with mock.patch.object(A, "run_job", lambda n, c: True):
            own = "http://localhost:%d" % self.srv.server_address[1]
            for origin, code in (("http://evil.example", 403), ("null", 403), (own + "0", 403), (own, 200), (None, 200)):
                self.assertEqual(self.post("/start", {"job": "rank_fast"}, {"Origin": origin} if origin else {})[0], code, origin)


def score_rows(rows):
    for r in rows:
        r.setdefault("prior_firm", ""), r.setdefault("prior_firm_end", "")
    return R.score(rows, CFG)


if __name__ == "__main__":
    unittest.main()


class FindEmailsTest(unittest.TestCase):
    def test_only_published_addresses_on_the_firms_own_domain(self):
        import rank_and_draft as m
        pages = {"http://acme.com": '<a href="mailto:jo.smith@acme.com">x</a> info@acme.com cdn@vendor.io logo@2x.png'}
        orig, m.fetch_html = m.fetch_html, lambda u, **k: pages.get(u, "")
        try:
            got = m.find_emails("acme.com", "Josephine Smith")
        finally:
            m.fetch_html = orig
        self.assertEqual([(e, k) for e, _, k in got], [("jo.smith@acme.com", "named"), ("info@acme.com", "generic")])
