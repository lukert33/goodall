"""Five numbers that describe a document, and a category for its file type.

The document_fidelity layer (ADR 0026) adapts DELEGATE-52 (Laban, Schnabel and
Neville, arXiv 2604.15597). Its Appendix G.1 describes each document by five
characteristics, which the paper then relates to how much of a document
survives delegation. This module computes them so the layer can ask the same
question of real documents. The layer's database may hold only numbers and
fixed-list values (ADR 0019), so these functions return only those, never
the text.

Definitions follow Appendix G.1 (read 2026-11-30). Where the paper is silent
or this module departs from it:

- The paper does not publish its function-word list or its tokenizer. The
  list below is a short fixed English list of determiners, prepositions,
  pronouns, conjunctions and auxiliary verbs, written for this module. Scores
  will not match the paper's exactly.
- "Words" are runs of letters and digits, with an apostrophe allowed inside a
  run, lowercased. "Tokens" for the numeric fraction are whitespace-separated,
  as the paper says.
- The paper gives no length normalization for the type-token ratio, so none
  is applied. The ratio therefore falls as a document grows; compare
  documents of similar length with care.
- Repetitiveness counts 5-gram positions (over words) whose 5-gram occurs
  more than once, divided by all 5-gram positions.
- The paper's five domain categories are mapped from file extension here, by
  this module's own table; the paper lists domains, not extensions.

Empty text, or text with too few words, gives 0.0 for the measures that need
words, never an exception.

Who calls it: goodall.analysis.analysis_layers.document_fidelity.delegated_edits
(rule f), which computes the characteristics of each edit's before-state
and the category of the edited file's name, and writes only the numbers
and the category.
"""

import re
from dataclasses import dataclass
from pathlib import PurePath

TYPICAL_PROSE_FUNCTION_WORD_SHARE = 0.45
NGRAM_LENGTH = 5

FUNCTION_WORDS = frozenset(
    {
        # determiners
        "a", "an", "the", "this", "that", "these", "those", "some", "any",
        "each", "every", "no", "all", "both", "either", "neither", "another",
        "such", "much", "many", "more", "most", "few", "other",
        # prepositions
        "of", "in", "on", "at", "by", "for", "with", "about", "against",
        "between", "into", "through", "during", "before", "after", "above",
        "below", "to", "from", "up", "down", "over", "under", "again",
        "within", "without", "upon", "among", "across", "behind", "beyond",
        # pronouns
        "i", "me", "my", "mine", "we", "us", "our", "ours", "you", "your",
        "yours", "he", "him", "his", "she", "her", "hers", "it", "its",
        "they", "them", "their", "theirs", "who", "whom", "whose", "which",
        "what", "myself", "yourself", "himself", "herself", "itself",
        "themselves", "ourselves", "one",
        # conjunctions
        "and", "or", "but", "nor", "so", "yet", "if", "because", "while",
        "although", "though", "unless", "until", "since", "than", "whether",
        "as", "when", "where",
        # auxiliary verbs
        "is", "am", "are", "was", "were", "be", "been", "being", "have",
        "has", "had", "having", "do", "does", "did", "doing", "will",
        "would", "shall", "should", "can", "could", "may", "might", "must",
        "not",
    }
)  # fmt: skip

FILE_CATEGORIES = (
    "science_and_engineering",
    "code_and_configuration",
    "creative_and_media",
    "structured_records",
    "everyday",
    "unknown",
)
"""The paper's five domain categories in snake_case, plus the fallback."""

# The paper assigns domains to categories, not extensions. Each extension here
# goes to the category of the DELEGATE-52 domain it most plausibly belongs to.
EXTENSION_CATEGORIES = {
    # Science & Engineering (circuits, molecules, crystals, proofs, weather)
    ".pdb": "science_and_engineering",
    ".mol": "science_and_engineering",
    ".sdf": "science_and_engineering",
    ".xyz": "science_and_engineering",
    ".cif": "science_and_engineering",
    ".lean": "science_and_engineering",
    ".fasta": "science_and_engineering",
    ".spice": "science_and_engineering",
    ".cir": "science_and_engineering",
    ".nc": "science_and_engineering",
    # Code & Configuration
    ".py": "code_and_configuration",
    ".js": "code_and_configuration",
    ".ts": "code_and_configuration",
    ".sh": "code_and_configuration",
    ".sql": "code_and_configuration",
    ".json": "code_and_configuration",
    ".yml": "code_and_configuration",
    ".yaml": "code_and_configuration",
    ".toml": "code_and_configuration",
    ".ini": "code_and_configuration",
    ".cfg": "code_and_configuration",
    ".mk": "code_and_configuration",
    ".tf": "code_and_configuration",
    ".dot": "code_and_configuration",
    ".zone": "code_and_configuration",
    ".dockerfile": "code_and_configuration",
    # Creative & Media
    ".tex": "creative_and_media",
    ".srt": "creative_and_media",
    ".vtt": "creative_and_media",
    ".svg": "creative_and_media",
    ".mid": "creative_and_media",
    ".abc": "creative_and_media",
    ".ly": "creative_and_media",
    ".obj": "creative_and_media",
    ".fountain": "creative_and_media",
    ".m3u": "creative_and_media",
    ".pls": "creative_and_media",
    # Structured Records
    ".csv": "structured_records",
    ".tsv": "structured_records",
    ".xml": "structured_records",
    ".bib": "structured_records",
    ".eml": "structured_records",
    ".ged": "structured_records",
    ".gpx": "structured_records",
    ".geojson": "structured_records",
    ".ics": "structured_records",
    ".adi": "structured_records",
    ".ledger": "structured_records",
    ".xlsx": "structured_records",
    # Everyday
    ".md": "everyday",
    ".txt": "everyday",
    ".rst": "everyday",
    ".pgn": "everyday",
    ".html": "everyday",
    ".htm": "everyday",
}


@dataclass
class DocumentCharacteristics:
    """The five Appendix G.1 characteristics of one document, all floats.

    naturalness: share of function words among words, divided by 0.45, so
        typical prose is about 1.0 and code or data is near 0.0. It can
        exceed 1.0.
    numeric_fraction: share of whitespace-separated tokens containing a digit.
    vocabulary_richness: type-token ratio, distinct lowercased words over
        all words, with no length normalization.
    repetitiveness: share of word 5-gram positions whose 5-gram occurs more
        than once.
    structural_density: share of characters that are neither alphabetic nor
        whitespace (digits and punctuation count as structure).
    """

    naturalness: float
    numeric_fraction: float
    vocabulary_richness: float
    repetitiveness: float
    structural_density: float


WORD_PATTERN = re.compile(r"[^\W_]+(?:'[^\W_]+)*")


def characteristics_of(text: str) -> DocumentCharacteristics:
    """Compute the five characteristics of `text`.

    Text with no words gives 0.0 for the word-based measures; text with no
    whitespace-separated tokens gives 0.0 numeric_fraction; text with no
    characters gives 0.0 structural_density. Fewer than five words gives
    repetitiveness 0.0, since there is no 5-gram.
    """
    words = WORD_PATTERN.findall(text.lower())

    naturalness = 0.0
    vocabulary_richness = 0.0
    if words:
        function_word_count = 0
        for word in words:
            if word in FUNCTION_WORDS:
                function_word_count += 1
        function_word_share = function_word_count / len(words)
        naturalness = function_word_share / TYPICAL_PROSE_FUNCTION_WORD_SHARE
        vocabulary_richness = len(set(words)) / len(words)

    numeric_fraction = 0.0
    tokens = text.split()
    if tokens:
        numeric_token_count = 0
        for token in tokens:
            for character in token:
                if character.isdigit():
                    numeric_token_count += 1
                    break
        numeric_fraction = numeric_token_count / len(tokens)

    repetitiveness = 0.0
    ngram_count = len(words) - NGRAM_LENGTH + 1
    if ngram_count > 0:
        occurrences: dict[tuple[str, ...], int] = {}
        for start in range(ngram_count):
            ngram = tuple(words[start : start + NGRAM_LENGTH])
            occurrences[ngram] = occurrences.get(ngram, 0) + 1
        repeated_positions = 0
        for count in occurrences.values():
            if count > 1:
                repeated_positions += count
        repetitiveness = repeated_positions / ngram_count

    structural_density = 0.0
    if text:
        structural_count = 0
        for character in text:
            if not character.isalpha() and not character.isspace():
                structural_count += 1
        structural_density = structural_count / len(text)

    return DocumentCharacteristics(
        naturalness=naturalness,
        numeric_fraction=numeric_fraction,
        vocabulary_richness=vocabulary_richness,
        repetitiveness=repetitiveness,
        structural_density=structural_density,
    )


def file_category(file_name: str) -> str:
    """Return the paper's domain category for a file name, by extension.

    The match ignores case. A name with no extension, or an extension not in
    the table, gives "unknown". Always a member of FILE_CATEGORIES.
    """
    extension = PurePath(file_name).suffix.lower()
    return EXTENSION_CATEGORIES.get(extension, "unknown")
