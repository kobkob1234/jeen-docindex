import zipfile
from pathlib import Path

import docx
import pytest

from docindex.errors import MissingFileError, NoTextError, UnreadableFileError, UnsupportedFileError
from docindex.extract import clean_lines, load_document, reflow

DOCS = Path(__file__).resolve().parent.parent / "docs"


def blocks(document):
    return document.text.split("\n\n")


def test_pdf_paragraphs_are_rebuilt_and_title_read():
    document = load_document(DOCS / "example.pdf")
    assert document.title == "CloudDesk Customer Support Guide"
    assert "1. Login issues" in blocks(document)
    # a paragraph wrapped over three lines in the PDF comes back as one block
    assert any(b.startswith("Error ERR-401") and b.endswith("instead of the CloudDesk page.") for b in blocks(document))


def test_docx_reads_headings_paragraphs_and_table_rows():
    document = load_document(DOCS / "support_playbook.docx")
    assert document.title == "Support Team Playbook"
    assert "Escalation" in blocks(document)
    assert "Billing | Billing | 1 business day" in blocks(document)


def test_hebrew_docx_keeps_logical_order():
    document = load_document(DOCS / "hebrew_sample.docx")
    assert "בעיות התחברות" in blocks(document)
    assert "‏" not in document.text


def test_missing_file(tmp_path):
    with pytest.raises(MissingFileError):
        load_document(tmp_path / "nope.pdf")


def test_directory_is_not_a_file(tmp_path):
    with pytest.raises(MissingFileError):
        load_document(tmp_path)


@pytest.mark.parametrize("name", ["notes.txt", "old.doc", "no_extension"])
def test_unsupported_extension(tmp_path, name):
    path = tmp_path / name
    path.write_text("hello")
    with pytest.raises(UnsupportedFileError):
        load_document(path)


def test_text_file_renamed_to_pdf(tmp_path):
    path = tmp_path / "fake.pdf"
    path.write_text("just text, not a pdf")
    with pytest.raises(UnsupportedFileError, match="not a valid PDF"):
        load_document(path)


def test_truncated_pdf(tmp_path):
    path = tmp_path / "broken.pdf"
    path.write_bytes((DOCS / "example.pdf").read_bytes()[:400])
    with pytest.raises((UnsupportedFileError, NoTextError)):
        load_document(path)


@pytest.mark.parametrize("content", [b"not a zip", None])
def test_invalid_docx(tmp_path, content):
    path = tmp_path / "broken.docx"
    if content is None:   # a zip, but not a Word document
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("hello.txt", "hi")
    else:
        path.write_bytes(content)
    with pytest.raises(UnsupportedFileError, match="not a valid DOCX"):
        load_document(path)


def test_scanned_pdf_has_no_text():
    with pytest.raises(NoTextError):
        load_document(DOCS / "scanned_no_text.pdf")


def test_empty_docx(tmp_path):
    path = tmp_path / "empty.docx"
    docx.Document().save(str(path))
    with pytest.raises(NoTextError):
        load_document(path)


def test_clean_lines():
    raw = "authenti-\ncation  works here‏\n\n  12  \nPage 3 of 9\nlast\tline\x00"
    assert clean_lines(raw) == ["authentication works here", "", "last line"]


def test_reflow_joins_wrapped_lines_and_splits_paragraphs():
    lines = [
        "Login issues",
        "If you cannot sign in, check that Caps Lock is off and that the email is",
        "correct.",
        "After five failed attempts the account is locked for fifteen minutes and",
        "then unlocks by itself.",
        "• Clear the cookies.",
    ]
    assert reflow(lines) == [
        "Login issues",
        "If you cannot sign in, check that Caps Lock is off and that the email is correct.",
        "After five failed attempts the account is locked for fifteen minutes and then unlocks by itself.",
        "• Clear the cookies.",
    ]


def test_unreadable_file(tmp_path):
    path = tmp_path / "locked.pdf"
    path.write_bytes((DOCS / "example.pdf").read_bytes())
    path.chmod(0)
    try:
        with pytest.raises(UnreadableFileError, match="cannot read"):
            load_document(path)
    finally:
        path.chmod(0o644)
