import pytest

from docindex.chunking import MAX_CHUNK_CHARS, fixed_spans, sentence_spans, split_text
from docindex.textutil import is_heading


def make_text(sections=6, sentences=12):
    parts = []
    for i in range(sections):
        parts.append(f"Section {i}")
        parts.append(" ".join(f"Sentence {j} of section {i} is about topic {i}." for j in range(sentences)))
    return "\n\n".join(parts)


# fixed

def test_fixed_covers_text_with_bounded_overlap():
    text = make_text()
    spans = fixed_spans(text, 300, 45)
    assert spans[0][0] == 0 and spans[-1][1] == len(text)
    for (s1, e1), (s2, e2) in zip(spans, spans[1:]):
        assert e1 - s1 <= 300
        assert s2 <= e1, "gap between chunks"
        assert 45 - 12 <= e1 - s2 <= 45   # overlap, minus the snap to a word start


def test_fixed_never_cuts_words():
    text = make_text()
    for s, e in fixed_spans(text, 250, 40):
        assert s == 0 or text[s - 1].isspace()
        assert e == len(text) or text[e].isspace()


def test_fixed_hard_cuts_a_word_longer_than_the_chunk():
    text = "start " + "x" * 450 + " end"
    spans = fixed_spans(text, 100, 10)
    assert all(e - s <= 100 for s, e in spans)
    assert spans[-1][1] == len(text)


def test_short_text_is_one_chunk():
    assert [c.text for c in split_text("Just one line.", "fixed")] == ["Just one line."]


@pytest.mark.parametrize("size, overlap", [(100, 100), (100, 150), (100, -1), (0, 0)])
def test_invalid_sizes_are_rejected(size, overlap):
    with pytest.raises(ValueError):
        split_text("some text", "fixed", size, overlap)


def test_unknown_strategy_is_rejected():
    with pytest.raises(ValueError):
        split_text("some text", "semantic")


# sentence

def test_sentence_splitter_keeps_abbreviations_decimals_and_initials():
    text = "Use a tool, e.g. the CLI. Version 3.5 is required. Dr. Levi and J. Smith approved it! Is it done? Yes."
    assert [text[s:e] for s, e in sentence_spans(text, 0, len(text))] == [
        "Use a tool, e.g. the CLI.",
        "Version 3.5 is required.",
        "Dr. Levi and J. Smith approved it!",
        "Is it done?",
        "Yes.",
    ]


def test_urls_and_emails_do_not_end_a_sentence():
    text = "Open clouddesk.example.com/login or write to help@clouddesk.example.com now. Then retry."
    assert len(sentence_spans(text, 0, len(text))) == 2


def test_hebrew_sentences_without_capital_letters():
    text = "אחרי חמישה ניסיונות החשבון ננעל. הקישור תקף ל-30 דקות. אפשר לנסות שוב."
    assert len(sentence_spans(text, 0, len(text))) == 3


def test_sentence_chunks_keep_every_sentence_whole():
    text = make_text()
    chunks = split_text(text, "sentence", 300)
    sentences = [f"Sentence {j} of section {i} is about topic {i}." for i in range(6) for j in range(12)]
    for sentence in sentences:
        assert sum(sentence in c.text for c in chunks) == 1
    assert all(len(c.text) <= 300 for c in chunks)


def test_a_heading_starts_a_new_sentence_chunk():
    chunks = split_text(make_text(), "sentence", 2000)
    assert [c.text.split("\n")[0] for c in chunks] == [f"Section {i}" for i in range(6)]


# paragraph

def test_paragraph_attaches_heading_and_merges_short_paragraphs():
    text = "Login issues\n\nShort one.\n\n" + "A longer paragraph about signing in. " * 8
    chunks = split_text(text, "paragraph")
    assert len(chunks) == 1
    assert chunks[0].text.startswith("Login issues\n\nShort one.")


def test_paragraph_splits_an_oversize_paragraph_on_sentences():
    text = " ".join(f"This is sentence number {i} in a very long paragraph." for i in range(60))
    chunks = split_text(text, "paragraph", 300)
    assert len(chunks) > 1
    assert all(len(c.text) <= 300 and c.text.endswith(".") for c in chunks)


@pytest.mark.parametrize("strategy", ["sentence", "paragraph"])
def test_non_overlapping_strategies_lose_no_text(strategy):
    text = make_text()
    chunks = split_text(text, strategy, 400)
    assert " ".join(c.text for c in chunks).split() == text.split()


@pytest.mark.parametrize("strategy", ["fixed", "sentence", "paragraph"])
def test_no_chunk_exceeds_the_model_limit(strategy):
    text = ("word" * 30 + " ") * 500   # 15k chars, no punctuation, no paragraph breaks
    assert all(len(c.text) <= MAX_CHUNK_CHARS for c in split_text(text, strategy))


@pytest.mark.parametrize("strategy", ["fixed", "sentence", "paragraph"])
def test_chunking_is_deterministic(strategy):
    text = make_text()
    assert split_text(text, strategy) == split_text(text, strategy)


# heading context

def test_chunk_gets_nearest_heading_as_embedding_context():
    text = make_text()
    chunks = split_text(text, "fixed", 300, 45)
    # a chunk that lies wholly inside section 2, without its heading line
    mid = next(c for c in chunks if "section 2" in c.text and "section 1" not in c.text and "Section 2" not in c.text)
    assert mid.heading == "Section 2"
    assert mid.embed_text.startswith("Section 2: ")
    first = chunks[0]
    assert first.text.startswith("Section 0") and first.embed_text == first.text


@pytest.mark.parametrize("line, expected", [
    ("1. Login issues", True),
    ("Billing", True),
    ("בעיות התחברות", True),
    ("This is a full sentence.", False),
    ("• Clear the cache", False),
    ("Login issue | Identity | 1 hour", False),
    ("A heading that is far too long to be a heading because it keeps going on", False),
    ("2026", False),
])
def test_is_heading(line, expected):
    assert is_heading(line) is expected


@pytest.mark.parametrize("strategy", ["sentence", "paragraph"])
def test_a_sentence_longer_than_the_chunk_is_cut_on_words(strategy):
    text = "Intro sentence. " + "A very long sentence " * 300 + "ends here. Last one."
    chunks = split_text(text, strategy, 300)
    assert all(len(c.text) <= 300 for c in chunks)
    assert " ".join(c.text for c in chunks).split() == text.split()   # no word cut or lost
