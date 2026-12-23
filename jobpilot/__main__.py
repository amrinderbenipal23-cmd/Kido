"""python -m jobpilot build PKG MASTER OUT | decide JOB SETTINGS SENT_TODAY TODAY | id COMPANY TITLE"""
import argparse
import base64
import json
import re
import sys
from pathlib import Path

from . import checks, policy, render


def _load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _resume_text(r):
    lines = [r.get("headline", ""), "", "SUMMARY", r["summary"], "", "KEY SKILLS"]
    lines += [f"{g['group']}: {', '.join(g['items'])}" for g in r["skills"]] + ["", "WORK EXPERIENCE"]
    for job in r["experience"]:
        lines += [f"{job['role']}, {job['company']}", job["dates"], *(f"- {b['text']}" for b in job["bullets"]), ""]
    for key in ("education", "certifications"):
        lines += [key.upper(), *(f"- {i}" for i in r.get(key, [])), ""]
    return "\n".join(lines).strip()


def build(pkg_path, master_path, out):
    pkg, master = _load(pkg_path), Path(master_path).read_text(encoding="utf-8")
    job, contact = pkg["job"], pkg["contact"]
    jid = policy.job_id(job["company"], job["title"])
    out = Path(out) / jid
    out.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^A-Za-z0-9]+", "_", f"{contact['name']} {job['company']}").strip("_")
    resume, cover = out / f"{stem}_Resume.docx", out / f"{stem}_Cover_Letter.docx"
    render.resume_docx(pkg["resume"], contact, resume)
    render.cover_docx(pkg["cover"], contact, cover)
    files = [resume, render.to_pdf(resume), cover, render.to_pdf(cover)]
    results = [*checks.fact_checks(pkg, master), *checks.ats_checks(pkg, contact, resume, files[1]), *checks.cover_checks(pkg)]
    ok = all(c["ok"] or not c["blocking"] for c in results)
    record = {
        **{k: job.get(k) for k in ("title", "company", "location", "url", "source", "posted", "closes", "pay", "type", "description", "apply")},
        "status": "ready" if ok else "failed_checks",
        "fit": pkg["fit"], "keywords": pkg["keywords"], "checks": results, "questions": pkg.get("questions", []),
        "resumeText": _resume_text(pkg["resume"]),
        "coverText": "\n\n".join([pkg["cover"]["greeting"], *pkg["cover"]["paragraphs"], "Kind regards,\n" + contact["name"]]),
        "packageHash": policy.package_hash(pkg),
    }
    (out / "job.json").write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
    for f, kind in zip(files, ("resume-docx", "resume-pdf", "cover-docx", "cover-pdf")):
        data = {"job": jid, "kind": kind, "filename": f.name, "packageHash": record["packageHash"],
                "b64": base64.b64encode(f.read_bytes()).decode()}
        (out / f"file-{kind}.json").write_text(json.dumps(data), encoding="utf-8")
    print(f"{'READY' if ok else 'FAILED'} {jid}")
    for c in results:
        print(f"  {'ok  ' if c['ok'] else 'FAIL' if c['blocking'] else 'warn'} {c['label']}" + (f" ({c['detail']})" if c["detail"] else ""))
    return 0 if ok else 1


def main():
    p = argparse.ArgumentParser(prog="jobpilot", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, args in (("build", ("pkg", "master", "out")), ("decide", ("job", "settings", "sent_today", "today")), ("id", ("company", "title"))):
        s = sub.add_parser(name)
        for a in args:
            s.add_argument(a, type=int if a == "sent_today" else str)
    a = p.parse_args()
    if a.cmd == "build":
        return build(a.pkg, a.master, a.out)
    if a.cmd == "id":
        print(policy.job_id(a.company, a.title))
        return 0
    action, reason = policy.decide(_load(a.job), _load(a.settings), a.sent_today, a.today)
    print(json.dumps({"action": action, "reason": reason}))
    return 0


sys.exit(main())
