"""Word and character error rate for comparing transcripts with references.

WER = (substitutions + deletions + insertions) / words in the reference.
Chinese has no spaces between words, so it is scored per character (CER).
"""
import re
import unicodedata
from dataclasses import dataclass


@dataclass
class ErrorRate:
    errors: int
    total: int  # words (WER) or characters (CER) in the reference

    @property
    def rate(self) -> float:
        return self.errors / self.total if self.total else 0.0


def normalize(text: str) -> str:
    """Lowercase, drop punctuation and extra spaces, so only the words count."""
    text = unicodedata.normalize("NFKC", text).lower()
    # Keep letters, digits and spaces; anything in a punctuation/symbol category goes.
    text = "".join(" " if unicodedata.category(ch)[0] in "PS" else ch for ch in text)
    return re.sub(r"\s+", " ", text).strip()


def edit_distance(ref: list[str], hyp: list[str]) -> int:
    """Levenshtein distance between two token lists, one row at a time."""
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i] + [0] * len(hyp)
        for j, h in enumerate(hyp, 1):
            cur[j] = min(
                prev[j] + 1,             # deletion
                cur[j - 1] + 1,          # insertion
                prev[j - 1] + (r != h),  # substitution (or match)
            )
        prev = cur
    return prev[-1]


def wer(reference: str, hypothesis: str) -> ErrorRate:
    ref = normalize(reference).split()
    hyp = normalize(hypothesis).split()
    return ErrorRate(edit_distance(ref, hyp), len(ref))


def cer(reference: str, hypothesis: str) -> ErrorRate:
    ref = list(normalize(reference).replace(" ", ""))
    hyp = list(normalize(hypothesis).replace(" ", ""))
    return ErrorRate(edit_distance(ref, hyp), len(ref))


def score(reference: str, hypothesis: str, language: str) -> tuple[str, ErrorRate]:
    """CER for Chinese, WER for everything else."""
    if language == "zh":
        return "CER", cer(reference, hypothesis)
    return "WER", wer(reference, hypothesis)
