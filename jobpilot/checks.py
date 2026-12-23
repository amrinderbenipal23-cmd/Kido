"""Deterministic checks. Each returns {id, label, ok, blocking, detail}.

The writer (Claude) proposes; these checks decide. A blocking failure means the
application can't be approved or sent.
"""
import re
import subprocess

from docx import Document

HEADINGS = ("Summary", "Key Skills", "Work Experience", "Education")
PLACEHOLDER = re.compile(r"\[[^\]]*\]|\{\{|\bTODO\b|\bTBC\b|\bXX+\b|lorem ipsum", re.I)
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
ACRONYM = re.compile(r"\b(?=[A-Za-z0-9/+-]*[A-Z][A-Za-z0-9/+-]*[A-Z0-9])[A-Za-z0-9][A-Za-z0-9/+-]*\b")


def norm(text):
    text = re.sub(r"[\u2010-\u2015]", "-", text).replace("\u2019", "'").replace("\u00a0", " ")
    return re.sub(r"\s+", " ", text).strip().casefold()


def numbers(text):
    return {n.replace(",", "").rstrip(".") for n in NUMBER.findall(text)}


def has_term(term, text):
    return re.search(rf"(?<![a-z0-9]){re.escape(norm(term))}(?![a-z0-9])", norm(text)) is not None


def _check(id, label, problems, detail="", blocking=True):
    return {"id": id, "label": label, "ok": not problems, "blocking": blocking,
            "detail": "; ".join(problems) if problems else detail}


def source_lines(master):
    return {norm(re.sub(r"^\s*[-*\u2022]\s*", "", line)) for line in master.splitlines() if line.strip()}


def fact_checks(pkg, master):
    """Everything claimed must trace to the master profile."""
    resume, cover, job = pkg["resume"], pkg["cover"], pkg["job"]
    lines, whole = source_lines(master), norm(master)
    out = []

    problems = []
    for role in resume["experience"]:
        for field in ("role", "company", "dates"):
            if norm(role[field]) not in whole:
                problems.append(f"{field} not in profile: {role[field]}")
    out.append(_check("roles", "Job titles, employers and dates match your profile", problems,
                      f"{len(resume['experience'])} roles matched"))

    problems, count = [], 0
    for role in resume["experience"]:
        for bullet in role["bullets"]:
            count += 1
            sources = bullet["source"] if isinstance(bullet["source"], list) else [bullet["source"]]
            missing = [s for s in sources if norm(s) not in lines]
            if missing or not sources:
                problems.append(f"no matching profile line for: {bullet['text'][:70]}")
            extra = numbers(bullet["text"]) - numbers(" ".join(sources))
            if extra:
                problems.append(f"figure {', '.join(sorted(extra))} isn't in the source of: {bullet['text'][:60]}")
    out.append(_check("bullets", "Every achievement traces to a line in your profile", problems,
                      f"{count} bullets traced"))

    problems = [i for key in ("education", "certifications") for i in resume.get(key, []) if norm(i) not in lines]
    out.append(_check("credentials", "Education and certifications are word for word", problems))

    problems = [i for g in resume["skills"] for i in g["items"] if not has_term(i, master)]
    out.append(_check("skills", "Every listed skill is in your profile", problems))

    free = " ".join([resume.get("headline", ""), resume["summary"], *(b["text"] for r in resume["experience"] for b in r["bullets"])])
    extra = {a for a in ACRONYM.findall(free) if not has_term(a, master)}
    extra |= numbers(resume["summary"] + resume.get("headline", "")) - numbers(master)
    out.append(_check("resume_terms", "No new names, acronyms or figures in the resume", sorted(extra)))

    letter = " ".join(cover["paragraphs"])
    allowed = " ".join([master, job["description"], job["title"], job["company"], pkg.get("confirmed_facts", "")])
    extra = {a for a in ACRONYM.findall(letter) if not has_term(a, allowed)} | (numbers(letter) - numbers(allowed))
    out.append(_check("cover_terms", "No new names, acronyms or figures in the cover letter", sorted(extra)))

    problems = [k["term"] for k in pkg["keywords"]
                if k["have"] and not any(has_term(t, master) for t in [k["term"], *k.get("evidence", [])])]
    out.append(_check("keyword_truth", "Keywords claimed as yours are backed by your profile", problems))
    return out


def ats_checks(pkg, contact, docx_path, pdf_path):
    """Read the finished files back the way an ATS parser would."""
    doc = Document(docx_path)
    docx_text = "\n".join(p.text for p in doc.paragraphs)
    pdf_text = subprocess.run(["pdftotext", str(pdf_path), "-"], check=True, capture_output=True, text=True).stdout
    out = []

    problems = []
    if doc.tables:
        problems.append("contains tables")
    if doc.element.body.xpath(".//w:drawing | .//w:pict | .//w:txbxContent"):
        problems.append("contains images or text boxes")
    if any(p.text.strip() for s in doc.sections for part in (s.header, s.footer) for p in part.paragraphs):
        problems.append("text in the header or footer")
    if doc.element.body.xpath(".//w:cols[@w:num>1]"):
        problems.append("multiple columns")
    out.append(_check("layout", "Single column with no tables, images or text boxes", problems))

    problems = []
    for label, text in (("DOCX", docx_text), ("PDF", pdf_text)):
        flat = norm(text)
        problems += [f"{label}: {k} unreadable" for k in ("name", "email", "phone") if norm(contact[k]) not in flat]
        problems += [f"{label}: heading '{h}' missing" for h in HEADINGS if norm(h) not in flat]
        for role in pkg["resume"]["experience"]:
            if norm(role["company"]) not in flat or norm(role["dates"]) not in flat:
                problems.append(f"{label}: {role['company']} unreadable")
    out.append(_check("parse", "Contact details, headings and roles read back from both files", problems))

    pages = pdf_text.count("\f")
    out.append(_check("length", "Three pages or fewer", [f"{pages} pages"] if pages > 3 else [], f"{pages} pages"))

    have = [k for k in pkg["keywords"] if k["have"]]
    missed = [k["term"] for k in have if not has_term(k["term"], docx_text)]
    ratio = 1 - len(missed) / len(have) if have else 0
    detail = f"{len(have) - len(missed)} of {len(have)} used" + (f"; not used: {', '.join(missed)}" if missed else "")
    out.append({"id": "keywords", "label": "Uses the ad's keywords that you can back up",
                "ok": ratio >= 0.8, "blocking": True, "detail": detail})
    stuffed = [k["term"] for k in have if len(re.findall(rf"(?<![a-z0-9]){re.escape(norm(k['term']))}(?![a-z0-9])", norm(docx_text))) > 8]
    out.append(_check("stuffing", "No keyword stuffing", stuffed, blocking=False))

    long = [b["text"][:60] for r in pkg["resume"]["experience"] for b in r["bullets"] if len(b["text"].split()) > 38]
    out.append(_check("bullet_length", "Bullets are 38 words or fewer", long, blocking=False))
    return out


def cover_checks(pkg):
    letter, job = " ".join(pkg["cover"]["paragraphs"]), pkg["job"]
    words = len(letter.split())
    out = [_check("cover_length", "Cover letter is 180 to 420 words",
                  [] if 180 <= words <= 420 else [f"{words} words"], f"{words} words", blocking=False)]
    problems = [x for x in (job["company"], job["title"]) if norm(x) not in norm(letter)]
    out.append(_check("cover_target", "Cover letter names the right employer and role", problems))
    everything = " ".join([letter, pkg["cover"]["greeting"], pkg["resume"]["summary"],
                           *(b["text"] for r in pkg["resume"]["experience"] for b in r["bullets"])])
    out.append(_check("placeholders", "No leftover placeholders", PLACEHOLDER.findall(everything)))
    return out
