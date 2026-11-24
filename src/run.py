"""Fetch Berlin jobs -> Haiku score -> Sonnet docs for score>=MIN -> optional PR per job."""
import json, os, re, subprocess, sys, html, pathlib, requests, anthropic
from docx import Document
import render

R = pathlib.Path(__file__).parent.parent
MIN, MAX_DOCS = 50, 25          # ponytail: fixed caps, make env vars if needed
HAIKU, SONNET = "claude-haiku-5-5", "claude-sonnet-5-5"
GREENHOUSE = ["n26", "raisin", "wise", "traderepublic", "sumup", "adyen", "stripe", "bitpanda", "tomorrow", "getyourguide", "celonis"]  # board tokens; 404s skipped
LEVER = []
cl = anthropic.Anthropic()
cv = "\n".join(p.text for p in Document(next((R / "cv").glob("*.docx"))).paragraphs)
extra = next(iter((R / "cv").glob("extra.md")), None)
extra = extra.read_text() if extra else ""
JUNK = re.compile(r"refer|open application|initiativ|talent pool|werkstudent.*(bau|stahl)", re.I)
db_f = R / "jobs.json"
db = json.loads(db_f.read_text()) if db_f.exists() else {}

def get(url):
    try:
        r = requests.get(url, timeout=30); r.raise_for_status(); return r.json()
    except Exception as e:
        print("skip", url, e); return None

def clean(s): return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or "")))[:6000].strip()

def fetch():
    jobs = []
    for p in range(1, 6):
        for j in (get(f"https://www.arbeitnow.com/api/job-board-api?page={p}") or {}).get("data", []):
            if "berlin" in j["location"].lower():
                jobs.append(dict(id="an-" + j["slug"], title=j["title"], company=j["company_name"], url=j["url"], desc=clean(j["description"])))
    for b in GREENHOUSE:
        for j in (get(f"https://boards-api.greenhouse.io/v1/boards/{b}/jobs?content=true") or {}).get("jobs", []):
            if "berlin" in j.get("location", {}).get("name", "").lower():
                jobs.append(dict(id=f"gh-{b}-{j['id']}", title=j["title"], company=b, url=j["absolute_url"], desc=clean(j.get("content"))))
    for b in LEVER:
        for j in get(f"https://api.lever.co/v0/postings/{b}?mode=json") or []:
            if "berlin" in j.get("categories", {}).get("location", "").lower():
                jobs.append(dict(id=f"lv-{b}-{j['id']}", title=j["text"], company=b, url=j["hostedUrl"], desc=j.get("descriptionPlain", "")))
    return jobs

def ask(model, system, user, max_tokens):
    r = cl.messages.create(model=model, max_tokens=max_tokens, system=system,
                           messages=[{"role": "user", "content": user}])
    t = "".join(b.text for b in r.content if b.type == "text")
    return json.loads(re.search(r"\{.*\}", t, re.S).group(0))

SCORE_SYS = ("You match a candidate CV to a job. Be OPTIMISTIC: the CV is generalist, so assume plausible adjacent "
             "skills. The candidate urgently needs income: be extra generous (+15) for Minijobs, part-time and entry-level admin/office/support/finance-ops roles she can plausibly do. Prefer English-speaking roles; German roles need <=B1/B2 German (candidate has B1). "
             'Reply JSON only: {"score":0-100,"english_ok":bool,"category":"1-2 words","reason":"1 sentence","gaps":["..."]}')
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
    hit = [j for j in rows if j["score"] >= MIN]
    cnt = lambda k: sum(1 for j in hit if prs.get("job/" + j["id"], {}).get("state") == k)
    out = [f"# Berlin job dashboard\n\nScanned **{len(rows)}** · matched ≥{MIN}: **{len(hit)}** · 📝 to apply **{cnt('OPEN')}** · ✅ applied **{cnt('MERGED')}** · ⏭ skipped **{cnt('CLOSED')}**\n",
           "_Workflow: open PR = ready to review/send. **Merge the PR once you've applied**; close it to skip._\n",
           "| Score | Job | Company | Category | Status | PR |\n|---|---|---|---|---|---|"]
    for j in hit:
        p = prs.get("job/" + j["id"], {})
        out.append(f"| {j['score']} | [{j['title'][:70]}]({j['url']}) | {j['company']} | {j.get('category','')} | {st.get(p.get('state'), '')} | {('[#%s](%s)' % (p['number'], p['url'])) if p else ''} |")
    (R / "README.md").write_text("\n".join(out) + "\n")

if __name__ == "__main__":
    make_pr = "--pr" in sys.argv
    new = [j for j in fetch() if j["id"] not in db and not JUNK.search(j["title"])]
    print(len(new), "new Berlin jobs")
    docs = 0
    for j in new:
        full = j["desc"]
        try:
            s = process(j)
        except Exception as e:
            print("score fail", j["id"], e); continue
        db[j["id"]] = j
        print(j["score"], j["title"], "@", j["company"])
        if j["score"] >= MIN and docs < MAX_DOCS:
            docs += 1
            o, _ = write_docs(j, full)
            if make_pr: pr(j, o)
    db_f.write_text(json.dumps(db, indent=1, ensure_ascii=False)); dashboard()
