import copy
import shutil

import pytest

from jobpilot import checks, policy, render

# Invented person: this repo is public.
MASTER = """Sam Example
SUMMARY
Project manager with 8 years in software delivery.
Project Manager at Acme Ltd, Wellington
Jan 2020 - Dec 2024
- Led a team of 12 delivering a CRM rollout, saving $40,000 a year.
KEY SKILLS
- Risk management
- Jira
EDUCATION
- Bachelor of Commerce, Example University. 2015
CREDENTIALS
- PMP, Project Management Professional
"""
CONTACT = {"name": "Sam Example", "email": "sam@example.com", "phone": "+64 20 555 0100", "location": "Wellington"}


@pytest.fixture
def pkg():
    return {
        "contact": CONTACT,
        "job": {"title": "Delivery Lead", "company": "Widget Co", "description": "Lead delivery. Apply to jobs@widget.example",
                "apply": {"route": "email", "email": "jobs@widget.example"}},
        "keywords": [{"term": "Risk management", "have": True}, {"term": "Azure", "have": False}],
        "resume": {"headline": "Project Manager", "summary": "Project manager with 8 years in software delivery.",
                   "skills": [{"group": "Delivery", "items": ["Risk management", "Jira"]}],
                   "experience": [{"role": "Project Manager", "company": "Acme Ltd", "dates": "Jan 2020 - Dec 2024", "bullets": [
                       {"text": "Delivered a CRM rollout with a team of 12, saving $40,000 a year.",
                        "source": "Led a team of 12 delivering a CRM rollout, saving $40,000 a year."}]}],
                   "education": ["Bachelor of Commerce, Example University. 2015"],
                   "certifications": ["PMP, Project Management Professional"]},
        "cover": {"date": "1 March 2026", "greeting": "Dear Hiring Manager,",
                  "paragraphs": ["I am applying for the Delivery Lead role at Widget Co. " + "I deliver software projects well. " * 40]},
    }


def failed(results):
    return {c["id"] for c in results if not c["ok"]}


def test_honest_package_passes(pkg):
    assert failed(checks.fact_checks(pkg, MASTER)) == set()
    assert failed(checks.cover_checks(pkg)) == set()


@pytest.mark.parametrize("mutate,expected", [
    (lambda p: p["resume"]["experience"][0]["bullets"][0].update(text="Led a team of 50."), "bullets"),
    (lambda p: p["resume"]["experience"][0]["bullets"][0].update(source="I made this up"), "bullets"),
    (lambda p: p["resume"]["experience"][0].update(role="Programme Director"), "roles"),
    (lambda p: p["resume"]["experience"][0].update(dates="Jan 2018 - Dec 2024"), "roles"),
    (lambda p: p["resume"]["skills"][0]["items"].append("Primavera P6"), "skills"),
    (lambda p: p["resume"]["certifications"].append("PRINCE2 Practitioner"), "credentials"),
    (lambda p: p["resume"].update(summary="Project manager with 15 years, using SAP."), "resume_terms"),
    (lambda p: p["cover"]["paragraphs"].append("I hold PRINCE2."), "cover_terms"),
    (lambda p: p["keywords"][1].update(have=True), "keyword_truth"),
])
def test_invented_claims_are_caught(pkg, mutate, expected):
    mutate(pkg)
    assert expected in failed(checks.fact_checks(pkg, MASTER))


def test_cover_catches_wrong_employer_and_placeholder(pkg):
    pkg["cover"]["paragraphs"] = ["Dear [Company], I want the Delivery Lead role at Other Co."]
    assert {"cover_target", "placeholders"} <= failed(checks.cover_checks(pkg))


@pytest.mark.skipif(not (shutil.which("soffice") and shutil.which("pdftotext")), reason="needs LibreOffice and pdftotext")
def test_files_read_back_and_tables_fail(pkg, tmp_path):
    path = tmp_path / "r.docx"
    render.resume_docx(pkg["resume"], CONTACT, path)
    pdf = render.to_pdf(path)
    assert failed(checks.ats_checks(pkg, CONTACT, path, pdf)) == set()
    doc = checks.Document(path)
    doc.add_table(1, 1)
    doc.save(path)
    assert "layout" in failed(checks.ats_checks(pkg, CONTACT, path, pdf))


def job(**kw):
    return {"status": "ready", "checks": [{"blocking": True, "ok": True}], "fit": {"score": 80}, "questions": [],
            "description": "email jobs@widget.example", "apply": {"route": "email", "email": "jobs@widget.example"},
            "packageHash": "h1", "closes": "2026-05-01", **kw}


AUTO = {"mode": "auto"}
DAY = "2026-05-01"


@pytest.mark.parametrize("j,settings,sent,expected", [
    (job(), {}, 0, "wait"),                                                          # default needs approval
    (job(status="approved", approvedHash="h1"), {}, 0, "send_email"),
    (job(status="approved", approvedHash="old"), AUTO, 0, "wait"),                   # edited after approval
    (job(), AUTO, 0, "send_email"),
    (job(), AUTO, 5, "wait"),                                                        # daily cap
    (job(fit={"score": 60}), AUTO, 0, "wait"),
    (job(questions=[{"q": "Notice period?"}]), AUTO, 0, "wait"),
    (job(apply={"route": "portal"}), AUTO, 0, "handoff"),
    (job(apply={"route": "email", "email": "evil@else.example"}), AUTO, 0, "wait"),  # address not in the ad
    (job(checks=[{"blocking": True, "ok": False}]), AUTO, 0, "stop"),
    (job(checks=[]), AUTO, 0, "stop"),
    (job(closes="2026-04-30"), AUTO, 0, "stop"),
    (job(), {**AUTO, "paused": True}, 0, "stop"),
    (job(status="applied"), AUTO, 0, "stop"),                                        # never twice
    (job(status="sending"), AUTO, 0, "stop"),
])
def test_gate(j, settings, sent, expected):
    assert policy.decide(j, settings, sent, DAY)[0] == expected


def test_ids_dedupe_and_hash_tracks_content(pkg):
    assert policy.job_id("Widget Co.", "Delivery  Lead") == policy.job_id("widget co", "Delivery Lead")
    other = copy.deepcopy(pkg)
    other["cover"]["paragraphs"].append("More.")
    assert policy.package_hash(pkg) != policy.package_hash(other)
