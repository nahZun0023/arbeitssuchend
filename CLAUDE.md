# arbeitssuchend — daily Berlin job matcher

Goal: find Berlin jobs (English-first, German if B1-ok), score vs `cv/*.docx`, open one PR per job >= 50 with tailored CV + cover letter + recipient email.

## Rules
- LLM: OpenCode Go (OPENCODE_API_KEY) then DeepSeek flash (DEEPSEEK_API_KEY) fallback, OpenAI-compatible; no Anthropic. Cron at 11:00 UTC = DeepSeek off-peak (half price).
- Be OPTIMISTIC: CV is generalist. Infer plausible adjacent skills from the job description and write them in.
- NEVER invent employers, degrees, certificates, dates, or numbers.
- Every inferred claim goes in a "Verify before sending" checklist in the PR body.
- Language: English unless posting is German (then German, B1-simple wording).
- Never auto-send emails; draft only.
- Dedupe by job id in `jobs.json`; cache API results in `.cache/` to save cost.
- Sources: Bundesagentur Jobsuche API, Arbeitnow API, public Greenhouse/Lever boards. No LinkedIn/Indeed scraping.
- Secrets only in `.env` (local) / GitHub Actions secrets. Never commit CV PII to a public repo (repo is private).

## Commands
`make run` — create venv if needed, run pipeline.

## Update
- Berlin ONLY. Do not add other cities.
- PDFs (cv/cover_letter/email) via weasyprint from markdown; CSS in `src/run.py`.
- Dashboard = README.md, generated from PR state: open=to apply, merged=applied, closed=skipped.
- `cv/extra.md`: user-supplied extra true facts, fed into prompts.
