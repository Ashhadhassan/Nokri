"""
Resume document parser for PDF, DOCX and plain text.

Everything works on in-memory bytes, so uploads never touch disk (no temp-file
races, no path traversal through client-supplied filenames).
"""

import io
import re
import unicodedata
from pathlib import Path
from typing import Optional, Union

import docx
import pdfplumber

from backend.src.nlp.skill_extractor import extract_skills_from_text
from backend.src.schema import ParsedResume

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}

_PDF_MAGIC = b"%PDF"
_ZIP_MAGIC = b"PK\x03\x04"  # .docx is a zip container
_OLE_MAGIC = b"\xd0\xcf\x11\xe0"  # legacy .doc

_YEARS_RE = re.compile(
    r"(\d{1,2}(?:\.\d)?)\s*\+?\s*(?:years?|yrs?)(?:\s+of)?\s+(?:\w+\s+){0,3}?experience",
    re.IGNORECASE,
)


class UnsupportedDocumentError(ValueError):
    """Raised for file types the parser can't read."""


def extract_text_from_pdf(data: bytes) -> str:
    parts = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            extracted = page.extract_text()
            if extracted:
                parts.append(extracted)
    return "\n".join(parts)


def extract_text_from_docx(data: bytes) -> str:
    document = docx.Document(io.BytesIO(data))
    parts = [p.text for p in document.paragraphs if p.text]
    for table in document.tables:
        for row in table.rows:
            parts.extend(cell.text for cell in row.cells if cell.text)
    return "\n".join(parts)


def clean_extracted_text(text: str) -> str:
    """Normalise Unicode (keeping accents and non-Latin scripts) and collapse whitespace."""
    if not isinstance(text, str):
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(ch if (ch.isprintable() or ch in "\n\t") else " " for ch in text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def estimate_experience_years(text: str) -> Optional[float]:
    """Largest '<N> years of experience' claim in the text, if any."""
    values = [float(m.group(1)) for m in _YEARS_RE.finditer(text)]
    values = [v for v in values if 0 < v <= 50]
    return max(values) if values else None


def _detect_kind(data: bytes, filename: str) -> str:
    ext = Path(filename or "").suffix.lower()
    if data.startswith(_PDF_MAGIC):
        return ".pdf"
    if data.startswith(_OLE_MAGIC) or ext == ".doc":
        raise UnsupportedDocumentError("Legacy .doc files are not supported. Save the file as .docx or PDF.")
    if data.startswith(_ZIP_MAGIC):
        if ext not in ("", ".docx"):
            raise UnsupportedDocumentError(f"Unsupported file type: {ext}")
        return ".docx"
    if ext in ("", ".txt", ".md"):
        return ".txt"
    raise UnsupportedDocumentError(
        f"Unsupported file type: {ext or 'unknown'}. Use PDF, DOCX or TXT."
    )


def parse_resume_bytes(data: bytes, filename: str = "upload", resume_id: Optional[str] = None) -> ParsedResume:
    """Parse an uploaded document held in memory."""
    kind = _detect_kind(data, filename)
    if kind == ".pdf":
        raw = extract_text_from_pdf(data)
    elif kind == ".docx":
        raw = extract_text_from_docx(data)
    else:
        raw = data.decode("utf-8", errors="ignore")

    cleaned = clean_extracted_text(raw)
    return ParsedResume(
        resume_id=resume_id or Path(filename).stem or "upload",
        category="Uploaded",
        raw_text=cleaned,
        skills=extract_skills_from_text(cleaned),
        experience_years=estimate_experience_years(cleaned),
    )


def parse_resume_file(file_path: Union[str, Path]) -> ParsedResume:
    """Parse a resume stored on disk (used by scripts and tests)."""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Resume file not found: {path}")
    return parse_resume_bytes(path.read_bytes(), filename=path.name, resume_id=path.stem)


def parse_resume_text(text: str, resume_id: str = "custom") -> ParsedResume:
    cleaned = clean_extracted_text(text)
    return ParsedResume(
        resume_id=resume_id,
        category="Pasted",
        raw_text=cleaned,
        skills=extract_skills_from_text(cleaned),
        experience_years=estimate_experience_years(cleaned),
    )
