import pytest

from agents_mentor.ingestion.pipeline import clean_text, split_text


def test_clean_text_joins_hyphenated_and_lines():
    assert clean_text("auten-\nticación  segura\nes clave") == "autenticación segura es clave"


def test_split_respects_size_and_overlap():
    text = ". ".join(f"Esta es la oración número {i} sobre IAM y autenticación" for i in range(40)) + "."
    chunks = split_text(text, size=300, overlap=60)
    assert len(chunks) > 1
    assert all(len(c) <= 360 for c in chunks)
    # el solapamiento hace que el inicio del chunk n+1 aparezca en el chunk n
    assert chunks[1].split()[0] in chunks[0]


def test_split_hard_cuts_giant_sentence():
    chunks = split_text("a" * 2500, size=1000, overlap=100)
    assert len(chunks) >= 3


def test_overlap_must_be_smaller_than_size():
    with pytest.raises(ValueError):
        split_text("texto " * 50, size=100, overlap=100)
