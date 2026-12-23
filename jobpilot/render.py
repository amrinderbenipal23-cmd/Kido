"""Render a tailored resume and cover letter as single-column, ATS-readable DOCX and PDF."""
import subprocess
import tempfile
from pathlib import Path

from docx import Document
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.shared import Cm, Pt

FONT = "Arial"


def _document(size=10.5):
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.left_margin = section.right_margin = Cm(2)
    section.top_margin = section.bottom_margin = Cm(1.8)
    for name in ("Normal", "Heading 1", "Heading 2", "Title", "List Bullet"):
        style = doc.styles[name]
        style.font.name = FONT
        fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
        for attr in list(fonts.attrib):
            if "Theme" in attr:  # theme fonts silently override the named font
                del fonts.attrib[attr]
        style.font.size = Pt(size)
        style.font.color.rgb = None
        style.paragraph_format.space_after = Pt(3)
    doc.styles["Title"].font.size = Pt(18)
    doc.styles["Title"].font.bold = True
    for border in doc.styles["Title"].element.xpath(".//w:pBdr"):
        border.getparent().remove(border)
    doc.styles["Heading 1"].font.size = Pt(12.5)
    doc.styles["Heading 1"].paragraph_format.space_before = Pt(11)
    doc.styles["Heading 2"].paragraph_format.space_before = Pt(7)
    return doc


def _contact_line(contact):
    keys = ("location", "phone", "email", "linkedin")
    return " | ".join(contact[k] for k in keys if contact.get(k))


def resume_docx(resume, contact, path):
    doc = _document()
    doc.core_properties.title = f"{contact['name']} - Resume"
    doc.core_properties.author = contact["name"]
    doc.add_paragraph(contact["name"], style="Title")
    if resume.get("headline"):
        doc.add_paragraph().add_run(resume["headline"]).bold = True
    doc.add_paragraph(_contact_line(contact))
    doc.add_heading("Summary", 1)
    doc.add_paragraph(resume["summary"])
    doc.add_heading("Key Skills", 1)
    for group in resume["skills"]:
        p = doc.add_paragraph()
        p.add_run(group["group"] + ": ").bold = True
        p.add_run(", ".join(group["items"]))
    doc.add_heading("Work Experience", 1)
    for job in resume["experience"]:
        heading = doc.add_heading(f"{job['role']}, {job['company']}", 2)
        heading.paragraph_format.tab_stops.add_tab_stop(Cm(17), WD_TAB_ALIGNMENT.RIGHT)
        line = doc.add_paragraph(job["dates"] + (f" | {job['location']}" if job.get("location") else ""))
        line.paragraph_format.keep_with_next = True
        for bullet in job["bullets"]:
            doc.add_paragraph(bullet["text"], style="List Bullet")
    for title, key in (("Education", "education"), ("Certifications", "certifications")):
        if resume.get(key):
            doc.add_heading(title, 1)
            for item in resume[key]:
                doc.add_paragraph(item, style="List Bullet")
    doc.add_heading("References", 1)
    doc.add_paragraph("Available upon request")
    doc.save(path)


def cover_docx(cover, contact, path):
    doc = _document(11)
    doc.core_properties.title = f"{contact['name']} - Cover Letter"
    doc.core_properties.author = contact["name"]
    doc.add_paragraph(contact["name"], style="Title")
    doc.add_paragraph(_contact_line(contact))
    for text in [cover["date"], cover["greeting"], *cover["paragraphs"], "Kind regards,", contact["name"]]:
        doc.add_paragraph(text).paragraph_format.space_after = Pt(9)
    doc.save(path)


def to_pdf(docx_path):
    docx_path = Path(docx_path)
    with tempfile.TemporaryDirectory() as home:  # own profile, so parallel runs don't clash
        subprocess.run(
            ["soffice", f"-env:UserInstallation=file://{home}", "--headless", "--convert-to", "pdf",
             "--outdir", str(docx_path.parent), str(docx_path)],
            check=True, capture_output=True, timeout=180)
    pdf = docx_path.with_suffix(".pdf")
    if not pdf.exists():
        raise RuntimeError(f"PDF conversion produced no file for {docx_path}")
    return pdf
