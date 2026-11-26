"""Text extraction from PDF and DOCX files, with cleanup."""

import re
import unicodedata
import zipfile
from dataclasses import dataclass
from pathlib import Path

import docx
from docx.opc.exceptions import PackageNotFoundError
from docx.table import Table
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from .errors import MissingFileError, NoTextError, UnreadableFileError, UnsupportedFileError
from .textutil import BULLET, is_heading

SUPPORTED = (".pdf", ".docx")

# control chars except \n, plus zero-width and bidi marks (common in Hebrew documents)
_INVISIBLE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f­​-‏‪-‮⁦-⁩﻿]")
_HYPHEN_BREAK = re.compile(r"(?<=[a-z])- *\n *(?=[a-z])")
_SPACES = re.compile(r"[ \t ]+")
_PAGE_NUMBER = re.compile(r"(?i)(page\s+)?\d{1,4}(\s*(of|/)\s*\d{1,4})?|[-–]\s*\d{1,4}\s*[-–]")
_SENTENCE_END = (".", "!", "?", ":")


@dataclass(frozen=True)
class Document:
    text: str   # paragraphs separated by a blank line
    title: str


def load_document(path: Path) -> Document:
    """Validate the file, extract its text and clean it."""
    if not path.is_file():
        raise MissingFileError(f"file not found: {path}")

    ext = path.suffix.lower()
    if ext not in SUPPORTED:
        raise UnsupportedFileError(f"unsupported file type '{ext or path.name}' (supported: .pdf, .docx)")

    try:
        if ext == ".pdf":
            blocks, title = _read_pdf(path)
        else:
            blocks, title = _read_docx(path)
    except OSError as e:
        raise UnreadableFileError(f"cannot read {path} ({e.strerror or type(e).__name__})") from None

    text = "\n\n".join(b for b in blocks if b)
    if not text.strip():
        raise NoTextError(f"no extractable text in {path.name} (scanned PDFs need OCR, which is not supported)")
    return Document(text=text, title=(title or "").strip() or path.stem)


def clean_lines(raw: str) -> list[str]:
    """Normalize unicode, drop invisible chars, rejoin hyphenated words, drop page numbers.
    Blank lines are kept as '' so paragraph breaks survive."""
    text = unicodedata.normalize("NFKC", raw).replace("\r\n", "\n").replace("\r", "\n")
    text = _HYPHEN_BREAK.sub("", _INVISIBLE.sub("", text))
    lines = []
    for line in text.split("\n"):
        line = _SPACES.sub(" ", line).strip()
        if line and _PAGE_NUMBER.fullmatch(line):
            continue
        lines.append(line)
    return lines


def _read_pdf(path: Path) -> tuple[list[str], str]:
    with path.open("rb") as f:
        if b"%PDF-" not in f.read(1024):
            raise UnsupportedFileError(f"{path.name} is not a valid PDF file")
    try:
        reader = PdfReader(path)
        if reader.is_encrypted and not reader.decrypt(""):
            raise UnsupportedFileError(f"{path.name} is password-protected")
        raw = "\n".join(page.extract_text() or "" for page in reader.pages)
        title = reader.metadata.title if reader.metadata else ""
    except (PdfReadError, ValueError) as e:
        raise UnsupportedFileError(f"{path.name} is not a valid PDF file ({e})") from None
    return reflow(clean_lines(raw)), title


def reflow(lines: list[str]) -> list[str]:
    """Rebuild paragraphs from PDF lines: a paragraph ends at a blank line, a heading,
    a bullet, or a short line that ends a sentence."""
    widths = sorted(len(line) for line in lines if line)
    full_width = widths[int(len(widths) * 0.9)] if widths else 0
    blocks: list[str] = []
    current: list[str] = []

    def flush():
        if current:
            blocks.append(" ".join(current))
            current.clear()

    for line in lines:
        if not line:
            flush()
            continue
        continues = bool(current) and not current[-1].endswith(_SENTENCE_END)
        if not continues and (is_heading(line) or BULLET.match(line)):
            flush()
            current.append(line)
            if is_heading(line):
                flush()
            continue
        current.append(line)
        if line.endswith(_SENTENCE_END) and len(line) < 0.85 * full_width:
            flush()
    flush()
    return blocks


def _read_docx(path: Path) -> tuple[list[str], str]:
    if not zipfile.is_zipfile(path):
        raise UnsupportedFileError(f"{path.name} is not a valid DOCX file")
    try:
        document = docx.Document(str(path))
    except (PackageNotFoundError, KeyError, ValueError, zipfile.BadZipFile) as e:
        raise UnsupportedFileError(f"{path.name} is not a valid DOCX file ({e})") from None

    blocks = []
    for item in document.iter_inner_content():
        if isinstance(item, Table):
            for row in item.rows:
                cells, seen = [], []
                for cell in row.cells:
                    if any(cell._tc is tc for tc in seen):   # a merged cell is returned once per grid column
                        continue
                    seen.append(cell._tc)
                    value = " ".join(line for line in clean_lines(cell.text) if line)
                    if value:
                        cells.append(value)
                blocks.append(" | ".join(cells))
        else:
            blocks.append(" ".join(line for line in clean_lines(item.text) if line))
    return blocks, document.core_properties.title
