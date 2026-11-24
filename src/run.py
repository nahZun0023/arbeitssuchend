"""Fetch Berlin jobs -> Haiku score -> Sonnet docs for score>=MIN -> optional PR per job."""
import json, os, re, subprocess, sys, html, pathlib, requests, anthropic
from docx import Document

R = pathlib.Path(__file__).parent.parent
MIN, MAX_DOCS = 50, 10          # ponytail: fixed caps, make env vars if needed
HAIKU, SONNET = "claude-haiku-5-5", "claude-sonnet-5-5"
GREENHOUSE = ["n26", "raisin", "wise", "traderepublic", "sumup", "adyen", "stripe", "bitpanda", "tomorrow", "taxfix", "getyourguide", "celonis"]  # board tokens; 404s skipped
LEVER = []
cl = anthropic.Anthropic()
cv = "\n".join(p.text for p in Document(next((R / "cv").glob("*.docx"))).paragraphs)
db_f = R / "jobs.json"
db = json.loads(db_f.read_text()) if db_f.exists() else {}

def get(url):
    try:
        r = requests.get(url, timeout=30); r.raise_for_status(); return r.json()
    except Exception as e:
        print("skip", url, e); return None

def clean(s): return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()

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
             "skills. Prefer English-speaking roles; German roles need <=B1/B2 German (candidate has B1). "
             'Reply JSON only: {"score":0-100,"english_ok":bool,"reason":"1 sentence","gaps":["..."]}')
DOC_SYS = ("Write a tailored application for the candidate. Be optimistic: bridge gaps using the job description and "
           "plausible adjacent skills, but NEVER invent employers, degrees, certificates, dates or numbers. "
           "Write in English, or German (simple, B1-friendly) if the posting is German. Reply JSON only: "
           '{"language":"en|de","cv_markdown":"...","cover_letter":"...","email_to":"address from posting or empty",'
           '"email_subject":"...","email_body":"...","verify":["each claim you added that is not in the CV"]}')

def process(j):
    s = ask(HAIKU, SCORE_SYS, f"CV:\n{cv}\n\nJOB: {j['title']} @ {j['company']}\n{j['desc'][:2500]}", 2000)
    j.update(score=s["score"], reason=s["reason"], english_ok=s["english_ok"], gaps=s["gaps"], desc=None)
    return s

def write_docs(j, full):
    d = ask(SONNET, DOC_SYS, f"CV:\n{cv}\n\nJOB: {j['title']} @ {j['company']} ({j['url']})\n{full[:6000]}", 12000)
    o = R / "out" / j["id"]; o.mkdir(parents=True, exist_ok=True)
    (o / "cv.md").write_text(d["cv_markdown"]); (o / "cover_letter.md").write_text(d["cover_letter"])
    (o / "email.md").write_text(f"To: {d['email_to'] or '(see ' + j['url'] + ')'}\nSubject: {d['email_subject']}\n\n{d['email_body']}")
    (o / "VERIFY.md").write_text("# Verify before sending\n" + "\n".join(f"- [ ] {v}" for v in d["verify"]))
    return o, d

def pr(j, o):
    sh = lambda *a: subprocess.run(a, cwd=R, check=True)
    b = "job/" + j["id"]
    sh("git", "checkout", "-q", "-B", b, "main"); sh("git", "add", str(o))
    sh("git", "commit", "-q", "-m", f"{j['title']} @ {j['company']} ({j['score']})")
    sh("git", "push", "-q", "-f", "origin", b)
    body = f"**Score {j['score']}** — {j['reason']}\n\n{j['url']}\n\nGaps: {', '.join(j['gaps'])}\n\nSee VERIFY.md before sending."
    subprocess.run(["gh", "pr", "create", "-B", "main", "-H", b, "-t", f"[{j['score']}] {j['title']} @ {j['company']}", "-b", body], cwd=R)
    sh("git", "checkout", "-q", "main")

def dashboard():
    rows = sorted(db.values(), key=lambda j: -j["score"])
    tr = "".join(f"<tr><td>{j['score']}</td><td><a href='{j['url']}'>{html.escape(j['title'])}</a></td><td>{html.escape(j['company'])}</td><td>{html.escape(j['reason'])}</td></tr>" for j in rows)
    (R / "docs").mkdir(exist_ok=True)
    (R / "docs" / "index.html").write_text(f"<!doctype html><meta charset=utf-8><title>Jobs</title><style>body{{font:14px sans-serif;margin:2em}}td{{padding:4px 8px;border-bottom:1px solid #ddd}}</style><table>{tr}</table>")

if __name__ == "__main__":
    make_pr = "--pr" in sys.argv
    new = [j for j in fetch() if j["id"] not in db]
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
