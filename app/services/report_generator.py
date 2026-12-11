"""Builds PDF reports with ReportLab. Each function returns the PDF as bytes."""
import io
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (KeepTogether, Paragraph, Preformatted, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

BRAND = colors.HexColor("#4f46e5")
GREEN = colors.HexColor("#198754")
AMBER = colors.HexColor("#d97706")
RED = colors.HexColor("#dc3545")
GREY = colors.HexColor("#6b7280")
LIGHT = colors.HexColor("#f3f4f6")
BORDER = colors.HexColor("#d1d5db")
SEVERITY_COLORS = {"critical": colors.HexColor("#b02a37"), "high": RED,
                   "medium": AMBER, "low": colors.HexColor("#0891b2")}
PRIORITY_COLORS = {"high": RED, "medium": AMBER, "low": colors.HexColor("#0891b2")}

LANGUAGE_LABELS = {"python": "Python", "java": "Java", "c": "C", "javascript": "JavaScript"}
CONTENT_W = A4[0] - 36 * mm  # page width minus left and right margins

_base = getSampleStyleSheet()
S = {
    "title": ParagraphStyle("RTitle", parent=_base["Title"], fontSize=22, leading=26,
                            textColor=BRAND, alignment=0, spaceAfter=2),
    "sub": ParagraphStyle("RSub", parent=_base["Normal"], fontSize=9, textColor=GREY, spaceAfter=10),
    "h2": ParagraphStyle("RH2", parent=_base["Heading2"], fontSize=13, leading=16,
                         textColor=BRAND, spaceBefore=14, spaceAfter=6),
    "body": ParagraphStyle("RBody", parent=_base["BodyText"], fontSize=9.5, leading=13),
    "small": ParagraphStyle("RSmall", parent=_base["BodyText"], fontSize=8.5, leading=11, textColor=GREY),
    "cell": ParagraphStyle("RCell", parent=_base["BodyText"], fontSize=8.5, leading=11),
    "cellb": ParagraphStyle("RCellB", parent=_base["BodyText"], fontSize=8.5, leading=11,
                            fontName="Helvetica-Bold"),
    "score": ParagraphStyle("RScore", parent=_base["BodyText"], fontSize=22, leading=26,
                            alignment=1, fontName="Helvetica-Bold"),
    "center_small": ParagraphStyle("RCenterSmall", parent=_base["BodyText"], fontSize=8.5,
                                   leading=11, alignment=1, textColor=GREY),
    "bullet": ParagraphStyle("RBullet", parent=_base["BodyText"], fontSize=9.5, leading=13,
                             leftIndent=12, firstLineIndent=-9),
    "code": ParagraphStyle("RCode", fontName="Courier", fontSize=7.5, leading=9.5,
                           textColor=colors.HexColor("#111827")),
}


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def _plain(value):
    """Text limited to characters the built-in PDF fonts can draw."""
    text = "" if value is None else str(value)
    return text.encode("cp1252", "replace").decode("cp1252")


def _t(value):
    """_plain() plus XML escaping, because Paragraph reads <b>, & and < as markup."""
    return escape(_plain(value))


def _p(text, style="body"):
    return Paragraph(_t(text), S[style])


def _hex(color):
    return "#" + color.hexval()[2:]


def _score_color(value, hi=80):
    return GREEN if value >= hi else AMBER if value >= 50 else RED


def _when(moment):
    return moment.strftime("%d %b %Y, %H:%M UTC") if moment else "-"


def _footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(GREY)
    canvas.drawString(18 * mm, 10 * mm, "AI Review Suite - automated analysis, use as guidance")
    canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
    canvas.restoreState()


def _build(story, title):
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=16 * mm, bottomMargin=18 * mm,
                            title=_plain(title), author="AI Review Suite")
    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buffer.getvalue()


def _score_boxes(items, hi=80):
    count = len(items)
    values = [Paragraph(f'<font color="{_hex(_score_color(v, hi))}">{int(v)}</font>', S["score"])
              for _, v in items]
    labels = [Paragraph(_t(label), S["center_small"]) for label, _ in items]
    table = Table([values, labels], colWidths=[CONTENT_W / count] * count)
    table.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, BORDER),
        ("INNERGRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("TOPPADDING", (0, 0), (-1, 0), 8), ("BOTTOMPADDING", (0, 0), (-1, 0), 2),
        ("TOPPADDING", (0, 1), (-1, 1), 0), ("BOTTOMPADDING", (0, 1), (-1, 1), 8),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    return table


def _kv_table(rows):
    data = [[Paragraph(_t(k), S["cellb"]), Paragraph(_t(v), S["cell"])] for k, v in rows]
    table = Table(data, colWidths=[40 * mm, CONTENT_W - 40 * mm])
    table.setStyle(TableStyle([
        ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.white, LIGHT]),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return table


def _bullets(items):
    return [Paragraph("\u2022 " + _t(item), S["bullet"]) for item in items]


def _code_block(code, max_lines=250, width=100):
    """Monospace block. Long lines are cut into pieces and the block is split in chunks
    so it can run across pages."""
    if not (code or "").strip():
        return _p("(empty)", "small")
    lines = []
    for raw in _plain(code).expandtabs(4).split("\n"):
        lines.extend([raw[i:i + width] for i in range(0, len(raw), width)] or [""])
    truncated = len(lines) > max_lines
    lines = lines[:max_lines]

    rows = [[Preformatted("\n".join(lines[i:i + 30]), S["code"])] for i in range(0, len(lines), 30)]
    table = Table(rows, colWidths=[CONTENT_W])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), LIGHT),
        ("BOX", (0, 0), (-1, -1), 0.5, BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    if truncated:
        return KeepTogether([table, _p(f"... only the first {max_lines} lines are shown.", "small")])
    return table


# ---------------------------------------------------------------------------
# Code review report
# ---------------------------------------------------------------------------
def _issue_block(issue):
    severity = str(issue.get("severity", "low")).lower()
    color = SEVERITY_COLORS.get(severity, GREY)
    heading = (f'<font color="{_hex(color)}"><b>{_t(severity.upper())}</b></font>&nbsp;&nbsp;'
               f'<b>{_t(issue.get("title", "Issue"))}</b>')
    meta = str(issue.get("type", ""))
    if issue.get("line"):
        meta += f" | line {issue['line']}"
    if issue.get("source") == "ai":
        meta += " | AI"

    parts = [Paragraph(heading, S["body"]), _p(meta, "small")]
    if issue.get("description"):
        parts.append(_p(issue["description"]))
    if issue.get("suggestion"):
        parts.append(Paragraph(f'<b>Fix:</b> {_t(issue["suggestion"])}', S["body"]))
    parts.append(Spacer(1, 7))
    return KeepTogether(parts)


def build_code_review_pdf(review, user):
    result = review.get_full_result()
    scores = result.get("scores", {})
    issues = result.get("issues", [])
    by_severity = result.get("counts", {}).get("by_severity", {})
    language = LANGUAGE_LABELS.get(review.programming_language, review.programming_language)

    story = [
        _p("Code Review Report", "title"),
        _p(f"Prepared for {user.username}", "sub"),
        _kv_table([
            ("Review ID", review.review_id),
            ("Language", language),
            ("Submitted", _when(review.created_at)),
            ("Analysis mode", "Rules + AI" if result.get("mode") == "rules+ai" else "Rules"),
            ("Security risk", result.get("security_risk", "-")),
        ]),
        Spacer(1, 10),
        _score_boxes([
            ("Overall quality", scores.get("overall", review.quality_score or 0)),
            ("Security", scores.get("security", 0)),
            ("Performance", scores.get("performance", 0)),
            ("Maintainability", scores.get("maintainability", 0)),
        ]),
        _p("Summary", "h2"),
        _p(result.get("summary") or "No summary available."),
        Spacer(1, 6),
        _p("Issues by severity: " + ", ".join(
            f"{name.capitalize()} {by_severity.get(name, 0)}"
            for name in ("critical", "high", "medium", "low")), "small"),
        _p(f"Issues ({len(issues)})", "h2"),
    ]

    if issues:
        story.extend(_issue_block(issue) for issue in issues)
    else:
        story.append(_p("No issues were found."))

    tips = result.get("performance_suggestions", [])
    if tips:
        story.append(_p("Performance suggestions", "h2"))
        story.extend(_bullets(tips))

    fixes = result.get("applied_fixes", [])
    if fixes:
        story.append(_p("Changes made in the improved code", "h2"))
        story.extend(_bullets(fixes))

    story += [_p("Improved code", "h2"),
              _code_block(result.get("improved_code") or review.improved_code),
              _p("Submitted code", "h2"),
              _code_block(review.submitted_code)]

    return _build(story, f"Code Review Report #{review.review_id}")


# ---------------------------------------------------------------------------
# Resume analysis report
# ---------------------------------------------------------------------------
def _skill_paragraph(label, items):
    names = ", ".join(_t(item) for item in items) if items else "None"
    return Paragraph(f"<b>{_t(label)} ({len(items)}):</b> {names}", S["body"])


def _ats_table(checks):
    def head(text):
        return Paragraph(f'<font color="white"><b>{text}</b></font>', S["cell"])

    result_color = {"pass": ("Pass", GREEN), "partial": ("Partial", AMBER), "fail": ("Fail", RED)}
    data = [[head("Check"), head("Points"), head("Result"), head("How to improve")]]
    for check in checks:
        text, color = result_color.get(check.get("status"), ("-", GREY))
        data.append([
            Paragraph(_t(check.get("label", "")), S["cellb"]),
            Paragraph(f'{check.get("points", 0)} / {check.get("max", 0)}', S["cell"]),
            Paragraph(f'<font color="{_hex(color)}"><b>{text}</b></font>', S["cell"]),
            Paragraph(_t(check.get("tip", "")), S["cell"]),
        ])
    table = Table(data, colWidths=[46 * mm, 20 * mm, 20 * mm, CONTENT_W - 86 * mm], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BRAND),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return table


def build_resume_pdf(analysis, user):
    result = analysis.get_full_result()
    skills = result.get("skills", {})
    matched = skills.get("matched", {})
    missing = skills.get("missing", {})
    extra = skills.get("extra", {})
    experience = result.get("experience", {})
    education = result.get("education", {})

    story = [
        _p("Resume Analysis Report", "title"),
        _p(f"Prepared for {user.username}", "sub"),
        _kv_table([
            ("Analysis ID", analysis.analysis_id),
            ("Resume file", analysis.resume_name),
            ("Analyzed", _when(analysis.created_at)),
            ("Matching engine", "Sentence Transformers" if result.get("engine") == "sentence-transformers"
             else "Keyword (TF-IDF)"),
            ("Overall rating", result.get("label", "-")),
        ]),
        Spacer(1, 10),
        _score_boxes([
            ("Overall resume score", result.get("resume_score", 0)),
            ("Job compatibility", result.get("match_score", analysis.match_score or 0)),
            ("ATS compatibility", result.get("ats_score", analysis.ats_score or 0)),
        ], hi=75),
    ]

    components = result.get("components", {})
    if components:
        story.append(_p("Score breakdown", "h2"))
        story.append(_kv_table([(name, f"{value} / 100") for name, value in components.items()]))

    story.append(_p("Skills", "h2"))
    story.append(_skill_paragraph("Matched skills", matched.get("technical", []) + matched.get("soft", [])))
    story.append(Spacer(1, 4))
    story.append(_skill_paragraph("Missing skills", missing.get("technical", []) + missing.get("soft", [])))
    similar = skills.get("similar", [])
    if similar:
        story.append(Spacer(1, 4))
        story.append(Paragraph(
            "<b>Related skills you already have:</b> " +
            ", ".join(f'{_t(p["required"])} (you have {_t(p["have"])})' for p in similar), S["body"]))
    story.append(Spacer(1, 4))
    story.append(_skill_paragraph("Other skills on your resume", extra.get("technical", []) + extra.get("soft", [])))
    keywords = result.get("keywords_missing", [])
    if keywords:
        story.append(Spacer(1, 4))
        story.append(_skill_paragraph("Important job terms not found", keywords))

    story.append(_p("Experience analysis", "h2"))
    story.append(_p(experience.get("message", "Not available.")))
    required = experience.get("years_required")
    story.append(_p(f"Years found: {experience.get('years_found', 0)} | "
                    f"Required: {str(required) + '+' if required else 'not stated'}", "small"))

    story.append(_p("Education analysis", "h2"))
    story.append(_p(education.get("message", "Not available.")))
    story.append(_p(f"Highest degree: {education.get('highest_degree') or 'not detected'} | "
                    f"Required: {education.get('required_degree') or 'not stated'}", "small"))

    checks = result.get("ats", {}).get("checks", [])
    if checks:
        story.append(_p("ATS compatibility checklist", "h2"))
        story.append(_ats_table(checks))

    suggestions = result.get("suggestions", [])
    story.append(_p("Improvement suggestions", "h2"))
    if suggestions:
        for number, item in enumerate(suggestions, 1):
            priority = str(item.get("priority", "low")).lower()
            color = PRIORITY_COLORS.get(priority, GREY)
            story.append(KeepTogether([
                Paragraph(f'{number}. <font color="{_hex(color)}"><b>{_t(priority.upper())}</b></font> '
                          f'<b>{_t(item.get("category", ""))}:</b> {_t(item.get("text", ""))}', S["body"]),
                Spacer(1, 5)]))
    else:
        story.append(_p("No changes needed for this job."))

    story.append(_p("Job description used", "h2"))
    excerpt = (analysis.job_description or "")[:1500]
    if len(analysis.job_description or "") > 1500:
        excerpt += " ..."
    story.append(_p(excerpt, "small"))

    return _build(story, f"Resume Analysis Report #{analysis.analysis_id}")