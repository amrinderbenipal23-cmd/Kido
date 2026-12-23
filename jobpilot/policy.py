"""The gate between a prepared application and a sent one. Code, so a prompt can't talk past it."""
import hashlib
import json
import re

DEFAULTS = {"mode": "review", "paused": False, "dailyCap": 5, "minFit": 75}
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def job_id(company, title):
    """Stable across sources, so the same ad on two sites is handled once."""
    key = "|".join(re.sub(r"[^a-z0-9]+", " ", x.casefold()).strip() for x in (company, title))
    slug = re.sub(r"[^a-z0-9]+", "-", key).strip("-")[:48].strip("-")
    return f"{slug}-{hashlib.sha256(key.encode()).hexdigest()[:8]}"


def package_hash(pkg):
    """Fingerprint of exactly what would be sent and where."""
    parts = {k: pkg[k] for k in ("resume", "cover", "contact")}
    parts["apply"] = pkg["job"]["apply"]
    parts["role"] = [pkg["job"]["title"], pkg["job"]["company"]]
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def decide(job, settings, sent_today, today):
    """Return (action, reason). action: send_email | handoff | wait | stop.

    `today` and `job["closes"]` are ISO dates in the applicant's own time zone.
    """
    s = {**DEFAULTS, **(settings or {})}
    status = job.get("status")
    if s["paused"]:
        return "stop", "Job Pilot is paused"
    if status not in ("ready", "approved"):
        return "stop", f"status is {status}"
    if job.get("closes") and job["closes"] < today:
        return "stop", "applications have closed"
    if any(c["blocking"] and not c["ok"] for c in job["checks"]) or not job["checks"]:
        return "stop", "a required check failed"

    approved = status == "approved" and job.get("approvedHash") == job["packageHash"]
    if status == "approved" and not approved:
        return "wait", "the application changed after approval"
    if not approved:
        if s["mode"] != "auto":
            return "wait", "waiting for approval"
        if any(not q.get("answer") for q in job.get("questions", [])):
            return "wait", "has a question only the applicant can answer"
        if job["fit"]["score"] < s["minFit"]:
            return "wait", f"fit {job['fit']['score']} is below {s['minFit']}"
    if job["apply"]["route"] != "email":
        return "handoff", "must be submitted on the employer's site"
    if not EMAIL.match(job["apply"].get("email", "")) or job["apply"]["email"].casefold() not in job["description"].casefold():
        return "wait", "the application address isn't in the ad"
    if sent_today >= s["dailyCap"]:
        return "wait", f"daily limit of {s['dailyCap']} reached"
    return "send_email", "approved" if approved else "passed every automatic-mode rule"
