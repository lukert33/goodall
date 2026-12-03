"""Hand-checkable tests for the DELEGATE-52 document characteristics."""

import pytest

from goodall.analysis.analysis_layers.document_fidelity.characteristics import (
    FILE_CATEGORIES,
    characteristics_of,
    file_category,
)


def test_prose_naturalness_is_function_word_share_over_forty_five_percent() -> None:
    # Five words, three of them function words (the, and, the): 0.6 / 0.45.
    result = characteristics_of("the cat and the dog")
    assert result.naturalness == pytest.approx(0.6 / 0.45)
    assert result.numeric_fraction == 0.0
    assert result.vocabulary_richness == pytest.approx(4 / 5)


def test_csv_of_numbers_is_fully_numeric_and_not_natural() -> None:
    result = characteristics_of("1,2,3\n4,5,6\n")
    assert result.numeric_fraction == 1.0
    assert result.naturalness == 0.0
    # 12 characters: 2 newlines, 10 digits and commas, no letters.
    assert result.structural_density == pytest.approx(10 / 12)


def test_heavily_repeated_list_is_fully_repetitive() -> None:
    result = characteristics_of("a b c d e " * 3)
    assert result.repetitiveness == 1.0
    assert result.vocabulary_richness == pytest.approx(5 / 15)


def test_text_without_repeats_has_zero_repetitiveness() -> None:
    assert characteristics_of("one two three four five six").repetitiveness == 0.0


def test_text_shorter_than_five_words_has_zero_repetitiveness() -> None:
    assert characteristics_of("one two three").repetitiveness == 0.0


def test_markdown_headings_raise_structural_density() -> None:
    # 9 characters, three of them "#".
    result = characteristics_of("# A\n## B\n")
    assert result.structural_density == pytest.approx(3 / 9)


def test_empty_text_gives_zeros() -> None:
    result = characteristics_of("")
    assert result.naturalness == 0.0
    assert result.numeric_fraction == 0.0
    assert result.vocabulary_richness == 0.0
    assert result.repetitiveness == 0.0
    assert result.structural_density == 0.0


def test_file_category_maps_extensions_case_insensitively() -> None:
    assert file_category("script.py") == "code_and_configuration"
    assert file_category("NOTES.MD") == "everyday"
    assert file_category("data.csv") == "structured_records"
    assert file_category("song.mid") == "creative_and_media"
    assert file_category("mol.pdb") == "science_and_engineering"


def test_file_category_falls_back_to_unknown() -> None:
    assert file_category("Makefile.weird") == "unknown"
    assert file_category("noextension") == "unknown"
    assert "unknown" in FILE_CATEGORIES
