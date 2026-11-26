"""Extraction de texte depuis un CV PDF (PyMuPDF). Pas d'OCR en v1."""

from __future__ import annotations

from pathlib import Path

MIN_CHARS_FOR_TEXT_PDF = 120


def extract_text(pdf_path: str | Path) -> dict:
    """Retourne le texte, un flag scanné, et des métadonnées de pages."""
    import pymupdf as fitz

    path = Path(pdf_path)
    if not path.is_file():
        raise FileNotFoundError(f"PDF introuvable : {path}")

    doc = fitz.open(path)
    try:
        pages: list[str] = []
        for page in doc:
            pages.append(page.get_text("text") or "")
        text = "\n".join(pages).strip()
        page_count = doc.page_count
    finally:
        doc.close()

    char_count = len(text)
    scanned = char_count < MIN_CHARS_FOR_TEXT_PDF
    return {
        "path": str(path.resolve()),
        "filename": path.name,
        "text": text,
        "char_count": char_count,
        "page_count": page_count,
        "scanned": scanned,
    }
