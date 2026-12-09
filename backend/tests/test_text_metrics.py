import pytest

from app.text_metrics import cer, edit_distance, normalize, score, wer


def test_normalize_drops_case_and_punctuation():
    assert normalize('"Hello,   World!"') == "hello world"
    assert normalize("甚至出现交易几乎停滞的情况。") == "甚至出现交易几乎停滞的情况"
    assert normalize("lain-lain") == "lain lain"


def test_edit_distance_basic_cases():
    assert edit_distance([], []) == 0
    assert edit_distance(list("abc"), list("abc")) == 0
    assert edit_distance(list("abc"), list("abd")) == 1  # substitution
    assert edit_distance(list("abc"), list("ab")) == 1   # deletion
    assert edit_distance(list("abc"), list("abxc")) == 1  # insertion
    assert edit_distance(list("kitten"), list("sitting")) == 3


def test_wer_counts_words():
    r = wer("the cat sat on the mat", "the cat sit on mat")
    assert (r.errors, r.total) == (2, 6)
    assert r.rate == pytest.approx(2 / 6)


def test_wer_ignores_punctuation_and_case():
    assert wer("Hello, world.", "hello world").errors == 0


def test_cer_for_chinese():
    r = cer("甚至出现交易几乎停滞的情况。", "甚至出现交易几乎停止的情况")
    assert (r.errors, r.total) == (1, 13)


def test_score_picks_metric_by_language():
    assert score("a b", "a b", "zh")[0] == "CER"
    assert score("a b", "a b", "en")[0] == "WER"
    assert score("a b", "a b", "id")[0] == "WER"


def test_empty_reference_does_not_divide_by_zero():
    assert wer("", "something").rate == 0.0
