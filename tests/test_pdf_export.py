from io import BytesIO

from pypdf import PdfReader

from app.pdf_export import generate_pdf, requests_pdf


def test_generate_pdf_renders_headings_paragraphs_and_bullets():
    pdf = generate_pdf(
        "# Executive Summary\n\n"
        "The quarterly campaign met its goals.\n\n"
        "- Expand the best-performing channel."
    )

    text = "\n".join(
        page.extract_text() or ""
        for page in PdfReader(BytesIO(pdf)).pages
    )
    assert pdf.startswith(b"%PDF")
    assert "Executive Summary" in text
    assert "quarterly campaign met its goals" in text
    assert "Expand the best-performing channel." in text


def test_pdf_request_is_detected_from_prompt_text():
    assert requests_pdf("Generate a PDF report for the quarterly results.")
    assert requests_pdf("Please convert this update into a PDF.")
    assert not requests_pdf("Explain how PDF files are generated.")
    assert not requests_pdf("Do not generate a PDF; return text only.")
