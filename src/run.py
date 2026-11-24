"""Fetch Berlin jobs -> LLM score -> LLM docs for score>=MIN -> optional PR per job."""
import json, os, re, time, xml.etree.ElementTree as ET, subprocess, sys, html, pathlib, requests
from docx import Document
import render

R = pathlib.Path(__file__).parent.parent
MIN, MAX_DOCS = 50, 25          # ponytail: fixed caps, make env vars if needed
HAIKU = SONNET = None  # legacy args of ask(); model chosen by provider below
GREENHOUSE = "n26 raisin traderepublic bitpanda sumup wise adyen stripe grover wooga scout24 freenow mongodb solarisbank moonfare finom gocardless ebury coinbase ledgy complyadvantage fourthline idnow veriff feedzai pawapay alloy blockchain celonis contentful hellofresh".split()
ASHBY = "qonto billie upvest moss pleo mollie trustly airwallex circle swan lunar sardine hawk quantexa getyourguide flink forto babbel enpal parloa langdock knowunity deepl steuerbot doctolib".split()
RECRUITEE = ["bunq", "personio"]
PERSONIO = ["penta", "vivid", "banxware", "clark", "personio", "orderbird", "bonify", "juna"]
LEVER = ["alloy", "researchgate", "spotify"]
WORKABLE = ["viva"]
ADZUNA_Q = ["minijob aushilfe geringfügig", "barista kellner servicekraft café", "nachhilfe tutor lehrkraft", "english englisch", "werkstudent praktikum", "compliance aml kyc geldwäsche sanktionen", "kundenservice customer support"]  # OR-groups (what_or)
# Providers (OpenAI-compatible), tried in order. ponytail: DeepSeek only; add tuples to extend.
PROVIDERS = [p for p in (
    ("deepseek", os.environ.get("DEEPSEEK_API_KEY"), "https://api.deepseek.com/chat/completions",
     os.environ.get("DEEPSEEK_MODEL", "deepseek-flash"), {"thinking": {"type": "disabled"}, "response_format": {"type": "json_object"}}),
) if p[1]]
if not PROVIDERS: sys.exit("set DEEPSEEK_API_KEY")
cv = "\n".join(p.text for p in Document(next((R / "cv").glob("*.docx"))).paragraphs)
extra = next(iter((R / "cv").glob("extra.md")), None)
extra = extra.read_text() if extra else ""
JUNK = re.compile(r"herrscherin|domina|escort|erotik|model.*(18|ab 18)|verdien|am tag|pro tag|schnell geld|heimarbeit|refer|open application|initiativ|talent pool|werkstudent.*(bau|stahl)", re.I)
SKIP = re.compile(r"engineer|developer|devops|\bsre\b|architect|data scien|machine learning|designer|\bcto\b|software|frontend|backend|full.?stack|physic|chemi|mechanic|electric", re.I)
KEEP = re.compile(r"teach|tutor|nachhilfe|trainer|instructor|lehr", re.I)
TOK = [0, 0]
SMALL = {"Minijob", "Cafe", "Tutoring", "Teaching"}
def thr(j): return 40 if j.get("mini") or j.get("category") in SMALL else MIN  # optimistic bar for casual jobs
db_f = R / "jobs.json"
db = json.loads(db_f.read_text()) if db_f.exists() else {}

def get(url):
    for i in range(3):
        try:
            r = requests.get(url, timeout=30)
            if r.status_code == 429: time.sleep(5 * (i + 1)); continue
            r.raise_for_status(); return r.json()
        except Exception as e:
            print("skip", url, e); return None
    print("skip (429)", url)

def clean(s): return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or "")))[:6000].strip()

berlin = lambda x: "berlin" in (x or "").lower()

def fetch():
    jobs = []
    for p in range(1, 16):
        time.sleep(1)  # be polite to Arbeitnow
        page = (get(f"https://www.arbeitnow.com/api/job-board-api?page={p}") or {}).get("data", [])
        if not page: break
        for j in page:
            if berlin(j["location"]):
                jobs.append(dict(id="an-" + j["slug"], title=j["title"], company=j["company_name"], url=j["url"], desc=clean(j["description"])))
    for b in GREENHOUSE:  # list without content (lean), details only for Berlin jobs
        for j in (get(f"https://boards-api.greenhouse.io/v1/boards/{b}/jobs") or {}).get("jobs", []):
            if berlin(j.get("location", {}).get("name")):
                d = get(f"https://boards-api.greenhouse.io/v1/boards/{b}/jobs/{j['id']}") or {}
                jobs.append(dict(id=f"gh-{b}-{j['id']}", title=j["title"], company=b, url=j["absolute_url"], desc=clean(d.get("content"))))
    for b in LEVER:
        for j in get(f"https://api.lever.co/v0/postings/{b}?mode=json") or []:
            if berlin(j.get("categories", {}).get("location")):
                jobs.append(dict(id=f"lv-{b}-{j['id']}", title=j["text"], company=b, url=j["hostedUrl"], desc=clean(j.get("descriptionPlain"))))
    for b in ASHBY:
        for j in (get(f"https://api.ashbyhq.com/posting-api/job-board/{b}") or {}).get("jobs", []):
            if berlin(j.get("location")) or berlin(str(j.get("address"))):
                jobs.append(dict(id=f"ab-{b}-{j['id']}", title=j["title"], company=b, url=j["jobUrl"], desc=clean(j.get("descriptionPlain"))))
    for b in RECRUITEE:
        for j in (get(f"https://{b}.recruitee.com/api/offers/") or {}).get("offers", []):
            if berlin(j.get("location")):
                jobs.append(dict(id=f"rc-{b}-{j['id']}", title=j["title"], company=b, url=j["careers_url"], desc=clean(j.get("description"))))
    for b in PERSONIO:
        try: root = ET.fromstring(requests.get(f"https://{b}.jobs.personio.de/xml", timeout=30).content)
        except Exception as ex: print("skip personio", b, ex); continue
        for x in root.iter("position"):
            if berlin(x.findtext("office")):
                d = " ".join(v.text or "" for v in x.iter("value"))
                jobs.append(dict(id=f"pe-{b}-{x.findtext('id')}", title=x.findtext("name"), company=b, url=f"https://{b}.jobs.personio.de/job/{x.findtext('id')}", desc=clean(d)))
    for b in WORKABLE:
        for j in (get(f"https://apply.workable.com/api/v1/widget/accounts/{b}?details=true") or {}).get("jobs", []):
            if berlin(j.get("city")):
                jobs.append(dict(id=f"wk-{b}-{j['shortcode']}", title=j["title"], company=b, url=j["url"], desc=clean(j.get("description"))))
    aid, akey = os.environ.get("ADZUNA_APP_ID"), os.environ.get("ADZUNA_APP_KEY")
    for q in ADZUNA_Q if aid and akey else []:  # free key: developer.adzuna.com (aggregates many German boards)
        for pg in (1, 2):
            for j in (get(f"https://api.adzuna.com/v1/api/jobs/de/search/{pg}?app_id={aid}&app_key={akey}&where=Berlin&distance=15&results_per_page=50&max_days_old=14&what_or={requests.utils.quote(q)}") or {}).get("results", []):
                jobs.append(dict(id=f"az-{j['id']}", title=clean(j["title"]), company=(j.get("company") or {}).get("display_name", ""), url=j["redirect_url"], desc=clean(j.get("description"))))
    return list({j["id"]: j for j in jobs}.values())

def ask(_model, system, user, max_tokens):
    err = None
    for name, key, url, model, extra in PROVIDERS:
        try:
            r = requests.post(url, timeout=240, headers={"Authorization": f"Bearer {key}", "User-Agent": "arbeitssuchend/1.0"},
                              json={"model": model, "max_tokens": max_tokens, **extra,
                                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
            r.raise_for_status(); d = r.json(); t = d["choices"][0]["message"]["content"]
            u = d.get("usage", {}); TOK[0] += u.get("prompt_tokens", 0); TOK[1] += u.get("completion_tokens", 0)
            return json.JSONDecoder(strict=False).raw_decode(t[t.index("{"):])[0]
        except Exception as e:
            err = e; print(f"{name} failed: {str(e)[:120]}")
    raise err

SCORE_SYS = ("You match a candidate CV to a job. Be OPTIMISTIC: the CV is generalist, so assume plausible adjacent "
             "skills. The candidate urgently needs income: be extra generous (+15) for Minijobs, part-time and entry-level admin/office/support/finance-ops roles she can plausibly do. ALSO score high (65+) for casual small jobs: cafe/barista/service/Aushilfe, English-speaking roles, tutoring English or Bengali, teaching/tutoring coding or Excel/SQL basics, and student-type helper jobs; use category names like Cafe, Tutoring, Teaching. Prefer English-speaking roles; German roles need <=B1/B2 German (candidate has B1). "
             'Reply JSON only: {"score":0-100,"english_ok":bool,"category":"1-2 words","reason":"max 15 words","gaps":["max 3, max 6 words each"]}')
DOC_SYS = ("Write a tailored application for the candidate. Be optimistic: bridge gaps using the job description and "
           "plausible adjacent skills, but NEVER invent employers, degrees, certificates, dates or numbers. Keep the CV to ONE page "
           "(max 4 bullets per role, reorder/reword to match the job; put the most relevant first). Write everything in English, or German "
           "(simple, B1-friendly) if the posting is German. Reply JSON only: "
           '{"cv":{"name":"","contact":["email","phone","linkedin","Berlin, Germany"],"summary":"2-3 lines",'
           '"experience":[{"title":"","org":"","place":"","dates":"","bullets":[""]}],'
           '"education":[{"title":"","org":"","place":"","dates":"","detail":""}],'
           '"skills":[{"label":"","items":"comma separated"}],"languages":["English (C2)"]},'
           '"cover_letter":{"recipient":"company name","subject":"","salutation":"","paragraphs":["3-4 short paragraphs"],"closing":""},'
           '"email_to":"address from posting or empty","email_subject":"","email_body":"short, paragraphs separated by blank line",'
           '"verify":["each claim you added that is not in the CV"]}')

MINI = re.compile(r"mini-?job|geringf(ü|ue)gig|450.?€|538.?€|556.?€|603.?€|520.?€", re.I)
def process(j):
    s = ask(HAIKU, SCORE_SYS, f"CV:\n{cv}\n\nEXTRA TRUE FACTS (also usable):\n{extra}\n\nJOB: {j['title']} @ {j['company']}\n{j['desc'][:2500]}", 2000)
    mini = bool(MINI.search(j["title"] + " " + (j["desc"] or "")[:3000]))
    j.update(mini=mini, score=s["score"], reason=s["reason"], english_ok=s["english_ok"], category="Minijob" if mini else s.get("category", ""), gaps=s["gaps"], desc=None)
    return s

def write_docs(j, full):
    d = ask(SONNET, DOC_SYS, f"CV:\n{cv}\n\nEXTRA TRUE FACTS (also usable):\n{extra}\n\nJOB: {j['title']} @ {j['company']} ({j['url']})\n{full}", 12000)
    o = R / "out" / j["id"]; o.mkdir(parents=True, exist_ok=True)
    render.pdf(render.cv(d["cv"]), o / "CV.pdf", fit=True)
    render.pdf(render.letter(d["cv"], d["cover_letter"]), o / "Cover_Letter.pdf")
    render.pdf(render.email(d["email_to"] or j["url"], d["email_subject"], d["email_body"]), o / "Email.pdf")
    (o / "VERIFY.md").write_text("# Verify before sending\n" + "\n".join(f"- [ ] {v}" for v in d["verify"]))
    return o, d

def pr(j, o):
    sh = lambda *a: subprocess.run(a, cwd=R, check=True)
    b = "job/" + j["id"]
    sh("git", "checkout", "-q", "-B", b, "main"); sh("git", "add", str(o))
    sh("git", "commit", "-q", "-m", f"{j['title']} @ {j['company']} ({j['score']})")
    sh("git", "push", "-q", "-f", "origin", b)
    body = f"**Score {j['score']}** — {j['reason']}\n\n{j['url']}\n\nGaps: {', '.join(j['gaps'])}\n\nFiles: CV.pdf, Cover_Letter.pdf, Email.pdf (built in Actions). See VERIFY.md before sending."
    subprocess.run(["gh", "pr", "create", "-B", "main", "-H", b, "-t", f"[{j['score']}] {j['title']} @ {j['company']}", "-b", body], cwd=R)
    sh("git", "checkout", "-q", "main")

def dashboard():
    try:
        prs = {p["headRefName"]: p for p in sorted(json.loads(subprocess.run(["gh", "pr", "list", "--state", "all", "--limit", "500", "--json", "headRefName,state,number,url"], cwd=R, capture_output=True, text=True, check=True).stdout), key=lambda p: ["CLOSED", "MERGED", "OPEN"].index(p["state"]))}
    except Exception: prs = {}
    st = {"OPEN": "📝 to apply", "MERGED": "✅ applied", "CLOSED": "⏭ skipped"}
    rows = sorted(db.values(), key=lambda j: -j["score"])
    hit = [j for j in rows if j["score"] >= thr(j)]
    cnt = lambda k: sum(1 for j in hit if prs.get("job/" + j["id"], {}).get("state") == k)
    out = [f"# Berlin job dashboard\n\nScanned **{len(rows)}** · matched: **{len(hit)}** · 📝 to apply **{cnt('OPEN')}** · ✅ applied **{cnt('MERGED')}** · ⏭ skipped **{cnt('CLOSED')}**\n",
           "_Workflow: open PR = ready to review/send. **Merge the PR once you've applied**; close it to skip._\n",
           "| Score | Job | Company | Category | Status | PR |\n|---|---|---|---|---|---|"]
    for j in hit:
        p = prs.get("job/" + j["id"], {})
        out.append(f"| {j['score']} | [{j['title'][:70]}]({j['url']}) | {j['company']} | {j.get('category','')} | {st.get(p.get('state'), '')} | {('[#%s](%s)' % (p['number'], p['url'])) if p else ''} |")
    (R / "README.md").write_text("\n".join(out) + "\n")

if __name__ == "__main__":
    make_pr = "--pr" in sys.argv
    new = [j for j in fetch() if j["id"] not in db and not JUNK.search(j["title"]) and (KEEP.search(j["title"]) or not SKIP.search(j["title"]))]
    print(len(new), "new Berlin jobs")
    try:
        scored = []
        for j in new:
            full = j["desc"]
            try: process(j)
            except Exception as e: print("score fail", j["id"], e); continue
            print(j["score"], j["title"], "@", j["company"])
            scored.append((j, full))
        docs = 0  # best matches first; rest (and failures) are not saved -> retried next run
        for j, full in sorted(scored, key=lambda x: -(x[0]["score"] - thr(x[0]))):
            if j["score"] >= thr(j):
                if docs >= MAX_DOCS: continue
                try:
                    o, _ = write_docs(j, full)
                    if make_pr: pr(j, o)
                except Exception as e: print("docs fail", j["id"], e); continue
                docs += 1
            db[j["id"]] = j
    finally:
        db_f.write_text(json.dumps(db, indent=1, ensure_ascii=False)); dashboard()
    print(f"tokens in={TOK[0]} out={TOK[1]}")
