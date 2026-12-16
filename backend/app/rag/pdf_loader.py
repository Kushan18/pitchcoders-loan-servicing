from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pypdf


# ---------------------------------------------------------------------------
# PDF Loader – extracts and normalizes text from policy PDF documents
# ---------------------------------------------------------------------------

_PDF_MOJIBAKE_REPLACEMENTS = (
    ("â\x80\x93", "–"),
    ("â€“", "–"),
    ("â\x80\x94", "—"),
    ("â€”", "—"),
    ("â\x89\xa5", "≥"),
    ("â‰¥", "≥"),
    ("â\x89\xa4", "≤"),
    ("â\x89\u2044", "≤"),
    ("â‰¤", "≤"),
    ("â‰⁄", "≤"),
    ("â\x80\x98", "‘"),
    ("â€˜", "‘"),
    ("â\x80\x99", "’"),
    ("â€™", "’"),
    ("â\x80\x9c", "“"),
    ("â€œ", "“"),
    ("â\x80\x9d", "”"),
    ("â€\x9d", "”"),
)


def normalize_pdf_text(text: str) -> str:
    """Repair common UTF-8-as-WinAnsi mojibake in extracted PDF text without altering meaning."""
    if not isinstance(text, str) or not text:
        return ""
    cleaned = text
    for bad, good in _PDF_MOJIBAKE_REPLACEMENTS:
        if bad in cleaned:
            cleaned = cleaned.replace(bad, good)
    return cleaned

class PDFLoadResult:
    """Result of loading a single PDF policy document."""

    def __init__(
        self,
        filename: str,
        success: bool,
        text: str = "",
        pages: int = 0,
        errors: Optional[List[str]] = None,
        page_texts: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        self.filename = filename
        self.success = success
        self.text = text
        self.pages = pages
        self.errors = errors or []
        self.page_texts = page_texts or []

    def __repr__(self) -> str:
        status = "OK" if self.success else "FAIL"
        return f"PDFLoadResult(filename={self.filename!r}, status={status}, pages={self.pages}, errors={self.errors})"


def load_policy_pdf(pdf_path: Path) -> PDFLoadResult:
    """Extract text from a single policy PDF document.

    Parameters
    ----------
    pdf_path : Path
        Path to the policy PDF file.

    Returns
    -------
    PDFLoadResult
        Structured result containing extracted text, page count, and any errors.

    Key behaviour:
    - Uses pypdf.PdfReader for text extraction.
    - Iterates page-by-page, concatenating text.
    - Detects empty or unreadable pages and records them in errors.
    - Does NOT crash on invalid/corrupted PDFs – returns a result with
      success=False and an error description.
    """
    if not pdf_path.exists():
        return PDFLoadResult(
            filename=pdf_path.name,
            success=False,
            errors=[f"File not found: {pdf_path}"],
        )

    try:
        reader = pypdf.PdfReader(str(pdf_path))
        num_pages = len(reader.pages)
        extracted_text_parts: List[str] = []
        page_texts: List[Dict[str, Any]] = []
        page_errors: List[str] = []

        for i, page in enumerate(reader.pages, start=1):
            try:
                text = page.extract_text()
                if text and text.strip():
                    cleaned = normalize_pdf_text(text.strip())
                    extracted_text_parts.append(
                        f"[Page {i}]\n{cleaned}"
                    )
                    page_texts.append({"page": i, "text": cleaned})
                else:
                    page_errors.append(f"Empty text on page {i}")
            except Exception as exc:
                # Per-review: do not let one bad page kill the whole PDF
                err_msg = f"Page {i} extraction error: {exc}"
                page_errors.append(err_msg)
                extracted_text_parts.append(
                    f"[Page {i}] EXTRACTION ERROR: {exc}"
                )

        full_text = "\n\n".join(extracted_text_parts) if extracted_text_parts else ""

        return PDFLoadResult(
            filename=pdf_path.name,
            success=True,
            text=full_text,
            pages=num_pages,
            errors=page_errors or None,
            page_texts=page_texts,
        )

    except Exception as exc:
        # Catch corrupted/invalid PDFs gracefully
        return PDFLoadResult(
            filename=pdf_path.name,
            success=False,
            errors=[f"PDF read error: {exc}"],
        )


def load_all_policies(policies_dir: Path) -> Dict[str, PDFLoadResult]:
    """Load all policy PDFs from the policies directory.

    Parameters
    ----------
    policies_dir : Path
        Directory containing policy PDF files (e.g. backend/data/policies/).

    Returns
    -------
    Dict[str, PDFLoadResult]
        Mapping of filename → load result for each PDF found.
    """
    results: Dict[str, PDFLoadResult] = {}

    if not policies_dir.exists():
        return results

    for pdf_file in sorted(policies_dir.glob("*.pdf")):
        result = load_policy_pdf(pdf_file)
        results[result.filename] = result

    return results


# ---------------------------------------------------------------------------
# Chunking utilities
# ---------------------------------------------------------------------------

def _split_into_paragraphs(text: str) -> List[str]:
    """Split text into paragraphs (double-newline separated)."""
    paragraphs: List[str] = []
    current: List[str] = []
    for line in text.split("\n"):
        if line.strip():
            current.append(line.strip())
        else:
            if current:
                paragraphs.append(" ".join(current))
                current = []
    if current:
        paragraphs.append(" ".join(current))
    return paragraphs


# Configuration defaults (can be overridden per-call)
DEFAULT_CHUNK_SIZE = 800
DEFAULT_CHUNK_OVERLAP = 150


def chunk_text(
    text: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> List[Dict[str, Any]]:
    """Chunk raw text into overlapping segments for embedding.

    Each returned chunk is a dict with:
    - "text": the chunk text
    - "char_start": start character offset in the original text
    - "char_end": end character offset in the original text
    - "paragraphs": number of paragraphs included

    Chunking strategy:
    - Start from the beginning of the text.
    - Take up to chunk_size characters.
    - The last chunk may be smaller if the text doesn't divide evenly.
    - Adjacent chunks overlap by chunk_overlap characters (to preserve
      context across boundaries).
    - Paragraph boundaries are respected where possible; if a chunk
      boundary falls inside a paragraph, the text is simply split at
      the character limit.

    Example
    -------
    >>> chunks = chunk_text("First paragraph.\n\nSecond paragraph.\n\nThird paragraph.", chunk_size=50)
    # Returns 2-3 chunks depending on character counts, each with
    # char_start/char_end pointing into the original text.
    """
    if not text or not text.strip():
        return []

    paragraphs = _split_into_paragraphs(text)
    chunks: List[Dict[str, Any]] = []

    # Join all paragraphs with double-newline separator for char counting
    full_text = "\n\n".join(paragraphs)
    text_len = len(full_text)

    if chunk_size <= 0:
        chunk_size = DEFAULT_CHUNK_SIZE
    if chunk_overlap < 0:
        chunk_overlap = 0
    if chunk_overlap >= chunk_size:
        chunk_overlap = chunk_size // 2  # sensible default

    start = 0
    while start < text_len:
        end = min(start + chunk_size, text_len)
        chunk_text = full_text[start:end]

        # If we have overlap with the previous chunk, skip forward
        # appropriately (already handled by the start increment)
        chunks.append(
            {
                "text": chunk_text,
                "char_start": start,
                "char_end": end,
                "paragraphs": len(
                    [p for p in _split_into_paragraphs(chunk_text) if p.strip()]
                ),
            }
        )

        # Move start forward: chunk_size minus overlap
        start += chunk_size - chunk_overlap

        # Prevent infinite loop if overlap >= chunk_size
        if start <= 0:
            start = chunk_size

    return chunks
