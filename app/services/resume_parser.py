"""Reads PDF / DOCX / TXT files and splits resume text into sections."""
import logging
import re

import docx
import pdfplumber
from docx.table import Table
from docx.text.paragraph import Paragraph

logger = logging.getLogger(__name__)

MAX_PDF_PAGES = 12
BULLET_CHARS = "•-*–·▪●◦►➢✓"


class ResumeParseError(Exception):
    """Raised with a message that is safe to show to the user."""


# ---------------------------------------------------------------------------
# Reading files
# ---------------------------------------------------------------------------
def _read_pdf(path):
    pages = []
    try:
        with pdfplumber.open(path) as pdf:
            total = len(pdf.pages)
            for page in pdf.pages[:MAX_PDF_PAGES]:
                pages.append(page.extract_text() or "")
    except Exception as exc:
        logger.warning("PDF read failed: %s", exc)
        raise ResumeParseError(
            "This PDF could not be read. It may be corrupted or password protected.") from exc
    return "\n".join(pages), total


def _paragraph_text(paragraph):
    text = paragraph.text.strip()
    if not text:
        return ""
    # Word stores bullets as formatting, not text, so add the bullet back
    ppr = paragraph._p.pPr
    style_name = (paragraph.style.name or "").lower() if paragraph.style is not None else ""
    if (ppr is not None and ppr.numPr is not None) or style_name.startswith("list"):
        return "• " + text
    return text


def _read_docx(path):
    try:
        document = docx.Document(path)
        lines, has_tables = [], False
        # Walk the body in order so tables stay in the right place
        for child in document.element.body.iterchildren():
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "p":
                lines.append(_paragraph_text(Paragraph(child, document)))
            elif tag == "tbl":
                has_tables = True
                for row in Table(child, document).rows:
                    seen = set()
                    for cell in row.cells:
                        if cell._tc in seen:  # merged cells repeat
                            continue
                        seen.add(cell._tc)
                        lines.extend(_paragraph_text(p) for p in cell.paragraphs)
    except Exception as exc:
        logger.warning("DOCX read failed: %s", exc)
        raise ResumeParseError("This DOCX file could not be read. It may be corrupted.") from exc
    return "\n".join(lines), has_tables


def _read_txt(path):
    with open(path, "r", encoding="utf-8", errors="ignore") as handle:
        return handle.read()


def clean_text(raw):
    text = raw.replace("\x00", "").replace("\xa0", " ").replace("\r\n", "\n").replace("\r", "\n")
    for char in "●◦▪■►➢":
        text = text.replace(char, "•")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# ---------------------------------------------------------------------------
# Public functions
# ---------------------------------------------------------------------------
def extract_plain_text(path, extension):
    """Text of a job description file (txt, pdf or docx)."""
    if extension == "pdf":
        raw, _ = _read_pdf(path)
    elif extension == "docx":
        raw, _ = _read_docx(path)
    elif extension == "txt":
        raw = _read_txt(path)
    else:
        raise ResumeParseError("Unsupported file type.")
    text = clean_text(raw)
    if len(text.split()) < 8:
        raise ResumeParseError("Not enough readable text was found in the job description file.")
    return text


def parse_resume_file(path, extension):
    """Return text, page count, table flag and detected sections of a resume."""
    pages, has_tables = None, False
    if extension == "pdf":
        raw, pages = _read_pdf(path)
    elif extension == "docx":
        raw, has_tables = _read_docx(path)
    else:
        raise ResumeParseError("Unsupported file type.")

    text = clean_text(raw)
    words = len(text.split())
    if words < 30:
        raise ResumeParseError(
            "Very little text could be extracted. If this is a scanned or image-only PDF, "
            "export a text-based PDF or upload a DOCX instead.")

    return {
        "text": text,
        "pages": pages,
        "has_tables": has_tables,
        "word_count": words,
        "sections": detect_sections(text),
    }


# ---------------------------------------------------------------------------
# Section detection
# ---------------------------------------------------------------------------
SECTION_ALIASES = {
    "summary": ["summary", "professional summary", "career summary", "profile",
                "professional profile", "objective", "career objective", "about me", "about"],
    "experience": ["experience", "work experience", "professional experience", "employment history",
                   "work history", "employment", "internships", "internship",
                   "internship experience", "career history"],
    "education": ["education", "academic background", "academic qualifications",
                  "educational qualifications", "qualifications", "academics",
                  "education and training"],
    "skills": ["skills", "technical skills", "key skills", "core competencies", "skills summary",
               "technologies", "tech stack", "areas of expertise", "skills and tools"],
    "projects": ["projects", "personal projects", "academic projects", "key projects",
                 "selected projects"],
    "certifications": ["certifications", "certificates", "licenses", "courses", "training",
                       "certifications and courses"],
    "achievements": ["achievements", "awards", "honors", "accomplishments", "awards and honors"],
}
_ALIAS_TO_SECTION = {alias: name for name, aliases in SECTION_ALIASES.items() for alias in aliases}


def _normalize_heading(line):
    line = line.lower().replace("&", " and ")
    line = re.sub(r"[^a-z\s]", " ", line)
    return re.sub(r"\s+", " ", line).strip()


def detect_sections(text):
    """Return {section_name: text_of_that_section} for the headings found."""
    buckets, current = {}, None
    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            continue
        is_bullet = line[0] in BULLET_CHARS

        if not is_bullet and len(line) <= 45:
            section = _ALIAS_TO_SECTION.get(_normalize_heading(line))
            if section:
                current = section
                buckets.setdefault(section, [])
                continue

        if not is_bullet and ":" in line:  # "Skills: Python, Java"
            head, _, rest = line.partition(":")
            section = _ALIAS_TO_SECTION.get(_normalize_heading(head))
            if section and rest.strip():
                current = section
                buckets.setdefault(section, []).append(rest.strip())
                continue

        if current:
            buckets[current].append(line)

    joined = {name: "\n".join(lines).strip() for name, lines in buckets.items()}
    return {name: body for name, body in joined.items() if body}