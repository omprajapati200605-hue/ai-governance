import re
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

_PDF_OUTPUT_REQUEST = re.compile(
    r"\b(?:generate|create|make|produce|export|download|save|render|prepare)\b"
    r"[\s\S]{0,240}?\bpdf\b|"
    r"\bconvert\b[\s\S]{0,120}?\b(?:to|into|as)\s+(?:a\s+)?pdf\b|"
    r"\b(?:i\s+)?(?:want|need)\s+(?:a\s+)?pdf\b|"
    r"\b(?:give|provide)\s+me\s+(?:a\s+)?pdf\b",
    re.IGNORECASE,
)
_NEGATED_PDF_REQUEST = re.compile(
    r"\b(?:do\s+not|don't|never|no\s+need\s+to)\s+"
    r"(?:generate|create|make|produce|export|download|save|render)\b"
    r"[\s\S]{0,120}?\bpdf\b",
    re.IGNORECASE,
)


def requests_pdf(prompt: str) -> bool:
    if _NEGATED_PDF_REQUEST.search(prompt):
        return False
    return bool(_PDF_OUTPUT_REQUEST.search(prompt))


def generate_pdf(text: str) -> bytes:
    if not text.strip():
        raise ValueError("There is no AI response to export.")

    buffer = BytesIO()
    styles = getSampleStyleSheet()
    styles.add(
        ParagraphStyle(
            name="ReportHeading",
            parent=styles["Heading2"],
            spaceBefore=10,
            spaceAfter=5,
        )
    )
    styles.add(
        ParagraphStyle(
            name="ReportBody",
            parent=styles["BodyText"],
            leading=15,
            spaceAfter=7,
        )
    )
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=20 * mm,
        leftMargin=20 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
        title="AI-generated report",
        author="Company AI Governance Platform",
    )
    story = [
        Paragraph("AI-generated report", styles["Title"]),
        Spacer(1, 8 * mm),
    ]
    paragraph_lines: list[str] = []

    def flush_paragraph() -> None:
        if paragraph_lines:
            story.append(
                Paragraph(
                    escape(" ".join(paragraph_lines)),
                    styles["ReportBody"],
                )
            )
            paragraph_lines.clear()

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            flush_paragraph()
            continue

        heading = re.match(r"^#{1,3}\s+(.+)$", line)
        if heading:
            flush_paragraph()
            story.append(
                Paragraph(escape(heading.group(1)), styles["ReportHeading"])
            )
            continue

        bullet = re.match(r"^(?:[-*]\s+|\d+[.)]\s+)(.+)$", line)
        if bullet:
            flush_paragraph()
            story.append(
                Paragraph(
                    "- " + escape(bullet.group(1)),
                    styles["ReportBody"],
                )
            )
            continue

        paragraph_lines.append(line)

    flush_paragraph()
    document.build(story)
    return buffer.getvalue()
