# Kido: Job Pilot

Finds jobs, reads each ad, writes a tailored resume and cover letter, checks them, and waits for your approval. An automatic mode can send emailed applications without asking.

**This repo is public and holds code only.** Your profile, applications and approvals live in a private dashboard (a Claude artifact with its own database).

## How it works

| Step | Done by |
|---|---|
| Search, read ads, score fit, write | Claude on a schedule, following [`SKILL.md`](.claude/skills/jobpilot/SKILL.md) |
| Build Word and PDF files | `jobpilot/render.py` |
| Fact and ATS checks | `jobpilot/checks.py` |
| Decide whether something may be sent | `jobpilot/policy.py` |
| Approve, skip, ask for changes, switch modes | `dashboard/index.html` |

## Modes

- **Approval (default).** Nothing is sent until you approve it. If the application changes after you approve, it needs approval again.
- **Automatic.** Sends by itself only if the ad gives an email address, all required checks pass, the fit is at least 75, no question is waiting for you and fewer than 5 have gone out that day.

In both modes, applications made through SEEK or an employer's website are prepared for you to submit. SEEK ads can be pasted into the dashboard, or picked up from SEEK job alert emails.

## What the checks do and don't prove

They confirm that every bullet cites a line in your profile, that no new figures, acronyms, skills, titles or dates appear, and that both files read back cleanly as plain, single-column text with the ad's keywords. They can't judge meaning, and no tool can guarantee how a particular employer's ATS will rank you. Read an application before you approve it.

## Develop

```bash
pip install -r requirements.txt && python3 -m pytest
```

Needs LibreOffice and `pdftotext` (poppler) to build PDFs.
