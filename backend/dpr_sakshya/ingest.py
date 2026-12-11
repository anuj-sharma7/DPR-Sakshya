"""PDF ingestion with PyMuPDF (primary) and pdfplumber (secondary) preserving page provenance."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import pymupdf
import pdfplumber


@dataclass
class ProvenanceValue:
    """Every extracted value carries document, page, raw_text, and confidence."""

    value: Any
    document: str
    page: int
    raw_text: str
    confidence: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "value": self.value,
            "document": self.document,
            "page": self.page,
            "raw_text": self.raw_text,
            "confidence": round(self.confidence, 3),
        }

    def format_evidence(self) -> str:
        snippet = self.raw_text.strip().replace("\n", " ")
        if len(snippet) > 180:
            snippet = snippet[:177] + "..."
        return f'{self.document}, p.{self.page}: "{snippet}"'


@dataclass
class ExtractedTable:
    """A table extracted from a specific PDF page."""

    document: str
    page: int
    headers: list[str]
    rows: list[list[str]]
    extractor: str  # "pymupdf" or "pdfplumber"
    raw_rows: list[str] = field(default_factory=list)


@dataclass
class PageContent:
    """Extracted text and tables for a single PDF page."""

    document: str
    page: int  # 1-indexed
    text: str
    tables: list[ExtractedTable] = field(default_factory=list)


@dataclass
class IngestedDocument:
    """Complete ingested PDF document with page-level provenance."""

    filename: str
    doc_type: str  # "Main Report", "Schedule A-D", "TCS", "Other"
    path: str
    num_pages: int
    pages: list[PageContent] = field(default_factory=list)
    total_chars: int = 0
    is_scanned_no_text: bool = False
    warnings: list[str] = field(default_factory=list)


def _clean_cell(cell: Any) -> str:
    if cell is None:
        return ""
    return " ".join(str(cell).replace("\r", " ").split())


def _extract_tables_pymupdf(page: pymupdf.Page, doc_name: str, page_num: int) -> list[ExtractedTable]:
    tables: list[ExtractedTable] = []
    try:
        finder = page.find_tables()
        for tbl in finder.tables:
            raw = tbl.extract()
            if not raw or len(raw) < 2:
                continue
            cleaned = [[_clean_cell(c) for c in row] for row in raw]
            headers = cleaned[0]
            body = [r for r in cleaned[1:] if any(c for c in r)]
            if not body:
                continue
            raw_rows = [" | ".join(r) for r in body]
            tables.append(
                ExtractedTable(
                    document=doc_name,
                    page=page_num,
                    headers=headers,
                    rows=body,
                    extractor="pymupdf",
                    raw_rows=raw_rows,
                )
            )
    except Exception:
        return []
    return tables


def _extract_tables_pdfplumber(
    plumber_page: Any, doc_name: str, page_num: int
) -> list[ExtractedTable]:
    tables: list[ExtractedTable] = []
    try:
        raw_tables = plumber_page.extract_tables() or []
        for raw in raw_tables:
            if not raw or len(raw) < 2:
                continue
            cleaned = [[_clean_cell(c) for c in row] for row in raw]
            headers = cleaned[0]
            body = [r for r in cleaned[1:] if any(c for c in r)]
            if not body:
                continue
            raw_rows = [" | ".join(r) for r in body]
            tables.append(
                ExtractedTable(
                    document=doc_name,
                    page=page_num,
                    headers=headers,
                    rows=body,
                    extractor="pdfplumber",
                    raw_rows=raw_rows,
                )
            )
    except Exception:
        return []
    return tables


def ingest_pdf(
    file_path: str | Path,
    doc_type: str = "Other",
    display_name: Optional[str] = None,
) -> IngestedDocument:
    """Load a PDF and extract page text and tables with page-level provenance."""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"PDF not found: {path}")

    doc_name = display_name or path.name

    # Validate PDF header
    with open(path, "rb") as f:
        header = f.read(5)
    if header != b"%PDF-":
        raise ValueError(f"Invalid PDF file (missing %PDF- header): {doc_name}")

    pages: list[PageContent] = []
    total_chars = 0
    warnings: list[str] = []

    fitz_doc = pymupdf.open(str(path))
    plumber_doc = None
    try:
        try:
            plumber_doc = pdfplumber.open(str(path))
        except Exception as exc:
            warnings.append(f"pdfplumber secondary extractor unavailable: {exc}")

        for idx in range(len(fitz_doc)):
            page_num = idx + 1
            fitz_page = fitz_doc[idx]
            text = fitz_page.get_text("text") or ""
            total_chars += len(text.strip())

            tables = _extract_tables_pymupdf(fitz_page, doc_name, page_num)
            # Use pdfplumber as secondary extractor when PyMuPDF finds no tables
            if not tables and plumber_doc is not None and idx < len(plumber_doc.pages):
                tables = _extract_tables_pdfplumber(
                    plumber_doc.pages[idx], doc_name, page_num
                )

            pages.append(
                PageContent(
                    document=doc_name,
                    page=page_num,
                    text=text,
                    tables=tables,
                )
            )
    finally:
        fitz_doc.close()
        if plumber_doc is not None:
            plumber_doc.close()

    is_scanned = len(pages) > 0 and total_chars < 20
    if is_scanned:
        warnings.append(
            f"{doc_name} appears to be a scanned PDF with no extractable text layer. "
            "OCR fallback (e.g. Tesseract / PaddleOCR) is required before deterministic extraction."
        )

    return IngestedDocument(
        filename=doc_name,
        doc_type=doc_type,
        path=str(path),
        num_pages=len(pages),
        pages=pages,
        total_chars=total_chars,
        is_scanned_no_text=is_scanned,
        warnings=warnings,
    )
