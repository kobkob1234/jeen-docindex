"""Chunking strategies: fixed-size with overlap, sentence-based and paragraph-based.

Every strategy works on character spans of the cleaned text, so a chunk is always
an exact slice of the document.
"""

import bisect
import re
from dataclasses import dataclass

from .textutil import is_heading

STRATEGIES = ("fixed", "sentence", "paragraph")
DEFAULT_CHUNK_SIZE = 1200   # chars, ~300 tokens for English text
DEFAULT_OVERLAP = 180       # 15% of the chunk size
MIN_PARAGRAPH = 200         # shorter paragraphs are merged with the next one
MAX_CHUNK_CHARS = 8000      # gemini-embedding-001 accepts up to 2048 tokens

_BLOCK = re.compile(r"(?:[^\n]|\n(?![ \t]*\n))+")
_SENTENCE_END = re.compile(r"[.!?…]+[\"'”’)\]]*(?=\s)")
_ABBREVIATIONS = {
    "e.g", "i.e", "al", "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st",
    "vs", "approx", "inc", "ltd", "co", "fig", "dept", "no", "nos", "vol", "p", "pp",
    "a.m", "p.m", "u.s",
}

Span = tuple[int, int]


@dataclass(frozen=True)
class Chunk:
    index: int
    text: str
    heading: str | None   # nearest section heading above the chunk

    @property
    def embed_text(self) -> str:
        """Text sent to the embedding model: the heading gives a chunk its topic."""
        if self.heading and not self.text.startswith(self.heading):
            return f"{self.heading}: {self.text}"
        return self.text


def split_text(text: str, strategy: str, chunk_size: int = DEFAULT_CHUNK_SIZE,
               overlap: int = DEFAULT_OVERLAP) -> list[Chunk]:
    """Split cleaned text into chunks with the given strategy."""
    if chunk_size < 1 or not 0 <= overlap < chunk_size:
        raise ValueError("chunk_size must be positive and 0 <= overlap < chunk_size")

    if strategy == "fixed":
        spans = fixed_spans(text, chunk_size, overlap)
    elif strategy == "sentence":
        spans = sentence_chunk_spans(text, chunk_size)
    elif strategy == "paragraph":
        spans = paragraph_spans(text, chunk_size)
    else:
        raise ValueError(f"unknown strategy: {strategy}")

    headings = [(s, text[s:e]) for s, e in block_spans(text) if is_heading(text[s:e])]
    heading_starts = [s for s, _ in headings]

    chunks = []
    for start, end in _cap(text, spans):
        body = text[start:end].strip()
        if not body:
            continue
        i = bisect.bisect_right(heading_starts, start) - 1
        heading = headings[i][1] if i >= 0 else None
        chunks.append(Chunk(index=len(chunks), text=body, heading=heading))
    return chunks


def fixed_spans(text: str, size: int, overlap: int, start: int = 0, stop: int | None = None) -> list[Span]:
    """Windows of `size` chars; cuts move back to whitespace so words stay whole,
    and the next window starts `overlap` chars earlier (moved forward to a word start)."""
    n = len(text) if stop is None else stop
    start = _skip_space(text, start, n)
    spans = []
    while start < n:
        end = min(start + size, n)
        if end < n and not text[end].isspace():
            cut = _last_space(text, start, end)
            if cut > start:   # else a single word longer than size: hard cut
                end = cut
        spans.append((start, end))
        if end >= n:
            break
        nxt = end - overlap
        while start < nxt < end and not text[nxt - 1].isspace():
            nxt += 1
        nxt = _skip_space(text, nxt, end)
        start = nxt if start < nxt < end else _skip_space(text, end, n)
    return spans


def sentence_spans(text: str, start: int, end: int) -> list[Span]:
    """Sentences inside text[start:end]. Abbreviations, initials and decimals don't end one."""
    spans = []
    s = _skip_space(text, start, end)
    for m in _SENTENCE_END.finditer(text, start, end):
        if m.start() < s or _is_abbreviation(text, s, m.start()):
            continue
        spans.append((s, m.end()))
        s = _skip_space(text, m.end(), end)
    if s < end and text[s:end].strip():
        spans.append((s, end))
    return spans


def sentence_chunk_spans(text: str, size: int) -> list[Span]:
    """Pack whole sentences up to `size` chars; a heading starts a new chunk."""
    units = []
    for s, e in block_spans(text):
        if is_heading(text[s:e]):
            units.append((s, e, True))
        else:
            units.extend((a, b, False) for a, b in sentence_spans(text, s, e))
    return _pack(_fit(text, units, size), size)


def paragraph_spans(text: str, size: int) -> list[Span]:
    """One paragraph per chunk. A heading joins the paragraph after it, short paragraphs
    join the next one, and a group over 2 x size is split on sentences (and a sentence
    over size on words)."""
    groups: list[list[Span]] = []
    current: list[Span] = []
    body_len = 0
    for s, e in block_spans(text):
        heading = is_heading(text[s:e])
        if heading and body_len:
            groups.append(current)
            current, body_len = [], 0
        current.append((s, e))
        if not heading:
            body_len += e - s
        if body_len >= MIN_PARAGRAPH:
            groups.append(current)
            current, body_len = [], 0
    if current:
        if body_len or not groups:
            groups.append(current)
        else:   # trailing headings only
            groups[-1].extend(current)

    spans = []
    for group in groups:
        start, end = group[0][0], group[-1][1]
        if end - start <= 2 * size:
            spans.append((start, end))
            continue
        units = []
        for s, e in group:
            if is_heading(text[s:e]):
                units.append((s, e, True))
            else:
                units.extend((a, b, False) for a, b in sentence_spans(text, s, e))
        spans.extend(_pack(_fit(text, units, size), size))
    return spans


def block_spans(text: str) -> list[Span]:
    """Paragraph blocks: text between blank lines."""
    spans = []
    for m in _BLOCK.finditer(text):
        s, e = m.span()
        while s < e and text[s].isspace():
            s += 1
        while e > s and text[e - 1].isspace():
            e -= 1
        if s < e:
            spans.append((s, e))
    return spans


def _fit(text: str, units: list[tuple[int, int, bool]], size: int) -> list[tuple[int, int, bool]]:
    """Cut a sentence longer than `size` into word-boundary windows, so no unit exceeds it."""
    out = []
    for s, e, heading in units:
        if e - s > size:
            out.extend((a, b, heading) for a, b in fixed_spans(text, size, 0, start=s, stop=e))
        else:
            out.append((s, e, heading))
    return out


def _pack(units: list[tuple[int, int, bool]], size: int) -> list[Span]:
    """Greedy packing of (start, end, is_heading) units into spans of at most `size` chars.
    A heading starts a new span."""
    spans = []
    cur_start = cur_end = None
    has_body = False
    for s, e, heading in units:
        if cur_start is not None and (e - cur_start > size or (heading and has_body)):
            spans.append((cur_start, cur_end))
            cur_start, has_body = None, False
        if cur_start is None:
            cur_start = s
        cur_end = e
        has_body = has_body or not heading
    if cur_start is not None:
        spans.append((cur_start, cur_end))
    return spans


def _cap(text: str, spans: list[Span]) -> list[Span]:
    """Split anything over the model input limit (e.g. a huge table without punctuation)."""
    out = []
    for s, e in spans:
        if e - s > MAX_CHUNK_CHARS:
            out.extend(fixed_spans(text, MAX_CHUNK_CHARS, 0, start=s, stop=e))
        else:
            out.append((s, e))
    return out


def _is_abbreviation(text: str, sentence_start: int, dot: int) -> bool:
    word_start = dot
    while word_start > sentence_start and not text[word_start - 1].isspace():
        word_start -= 1
    word = text[word_start:dot].lstrip("(\"'“‘").lower()
    if len(word) == 1 and word.isalpha() and text[dot] == ".":
        return True   # initial, e.g. "J. Smith"
    return text[dot] == "." and word in _ABBREVIATIONS


def _skip_space(text: str, i: int, end: int) -> int:
    while i < end and text[i].isspace():
        i += 1
    return i


def _last_space(text: str, start: int, end: int) -> int:
    for i in range(end, start, -1):
        if text[i - 1].isspace():
            return i - 1
    return start
