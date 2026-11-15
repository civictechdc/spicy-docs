"""Independent examples for text observations, without downstream review policy."""

import pytest

from spicy_docs.extraction.quality import (
    MAX_COMPARE_CHARS,
    MAX_COMPARE_TOKENS,
    MAX_TOKEN_PRODUCT,
    compare_intermediate,
    text_corruption_measures,
)


def test_deleted_repetition_keeps_multiplicity_and_original_ranges():
    assert compare_intermediate("Grant 5; Grant 5;", "Grant 5;") == {
        "status": "measured",
        "intermediate_tokens": 6,
        "output_tokens": 3,
        "ordered_retained_token_fraction": 0.5,
        "removed_content_tokens": 2,
        "removed_symbol_tokens": 1,
        "inserted_tokens": 0,
        "intermediate_nonspace_chars": 14,
        "output_nonspace_chars": 7,
        "changes": [
            {
                "operation": "delete",
                "intermediate_char_range": [9, 17],
                "output_char_range": [8, 8],
                "intermediate_slice": "Grant 5;",
                "output_slice": "",
                "removed_content_tokens": 2,
                "removed_symbol_tokens": 1,
            }
        ],
    }


def test_reordering_is_visible_even_when_both_token_bags_are_equal():
    result = compare_intermediate("alpha beta gamma", "gamma alpha beta")
    assert result["ordered_retained_token_fraction"] == 2 / 3
    assert result["removed_content_tokens"] == result["inserted_tokens"] == 1
    assert result["changes"] == [
        {
            "operation": "insert",
            "intermediate_char_range": [0, 0],
            "output_char_range": [0, 5],
            "intermediate_slice": "",
            "output_slice": "gamma",
            "removed_content_tokens": 0,
            "removed_symbol_tokens": 0,
        },
        {
            "operation": "delete",
            "intermediate_char_range": [11, 16],
            "output_char_range": [16, 16],
            "intermediate_slice": "gamma",
            "output_slice": "",
            "removed_content_tokens": 1,
            "removed_symbol_tokens": 0,
        },
    ]


def test_changed_signs_and_decimal_digits_remain_separate_observations():
    before, after = "Budget −12.50", "Budget +15.20"
    result = compare_intermediate(before, after)
    assert result["ordered_retained_token_fraction"] == 2 / 5
    assert result["removed_content_tokens"] == 2
    assert result["removed_symbol_tokens"] == 1
    assert result["inserted_tokens"] == 3
    assert [(c["intermediate_slice"], c["output_slice"]) for c in result["changes"]] == [
        ("−12", "+15"),
        ("50", "20"),
    ]
    for change in result["changes"]:
        start, end = change["intermediate_char_range"]
        assert before[start:end] == change["intermediate_slice"]
        start, end = change["output_char_range"]
        assert after[start:end] == change["output_slice"]


def test_unicode_normalization_does_not_move_reported_character_ranges():
    result = compare_intermediate("cafe\u0301 ₹12 − 4", "café ₹12 − 5")
    assert result["ordered_retained_token_fraction"] == 4 / 5
    assert result["intermediate_nonspace_chars"] == 10
    assert result["output_nonspace_chars"] == 9
    assert result["changes"] == [
        {
            "operation": "replace",
            "intermediate_char_range": [12, 13],
            "output_char_range": [11, 12],
            "intermediate_slice": "4",
            "output_slice": "5",
            "removed_content_tokens": 1,
            "removed_symbol_tokens": 0,
        }
    ]


def test_whitespace_case_quote_shapes_and_equivalent_unicode_preserve_tokens():
    before = "你好 κόσμος ᎣᏏᏲ\n‘Straße’ “café”"
    after = "你好\tκόσμος\nᎣᏏᏲ 'STRASSE' \"cafe\u0301\""
    result = compare_intermediate(before, after)
    assert result["changes"] == []
    assert result["ordered_retained_token_fraction"] == 1
    assert result["removed_content_tokens"] == result["removed_symbol_tokens"] == result["inserted_tokens"] == 0


@pytest.mark.parametrize(
    ("before", "status"),
    [
        (None, "missing_intermediate"),
        ("", "empty_intermediate_no_cleanup_inference"),
        ("\f\n\t\u0085", "empty_intermediate_no_cleanup_inference"),
    ],
)
def test_unavailable_intermediate_has_no_cleanup_inference_even_with_large_output(before, status):
    assert compare_intermediate(before, "x" * (MAX_COMPARE_CHARS + 1)) == {"status": status, "changes": []}


def test_character_budget_counts_unicode_characters_and_accepts_the_limit():
    assert MAX_COMPARE_CHARS == 64 << 10
    text = "é" * MAX_COMPARE_CHARS
    result = compare_intermediate(text, text)
    assert result["status"] == "measured"
    assert result["intermediate_nonspace_chars"] == MAX_COMPARE_CHARS
    assert result["changes"] == []
    for before, after in [(text + "é", "a"), ("a", text + "é")]:
        assert compare_intermediate(before, after) == {"status": "unassessed_character_budget", "changes": []}


@pytest.mark.parametrize("before_longer", [True, False])
def test_token_budget_bounds_each_side_and_accepts_the_limit(before_longer):
    assert MAX_COMPARE_TOKENS == 2048
    limit = "a " * MAX_COMPARE_TOKENS
    before, after = (limit, "a") if before_longer else ("a", limit)
    assert compare_intermediate(before, after)["status"] == "measured"
    over_limit = "a " * (MAX_COMPARE_TOKENS + 1)
    before, after = (over_limit, "a") if before_longer else ("a", over_limit)
    assert compare_intermediate(before, after) == {
        "status": "unassessed_token_budget",
        "changes": [],
        "intermediate_tokens": MAX_COMPARE_TOKENS + 1 if before_longer else 1,
        "output_tokens": 1 if before_longer else MAX_COMPARE_TOKENS + 1,
    }


def test_product_budget_bounds_repeated_alignment_and_accepts_the_limit():
    assert MAX_TOKEN_PRODUCT == 1_000_000
    limit = "a " * 1000
    result = compare_intermediate(limit, limit)
    assert result["status"] == "measured"
    assert result["ordered_retained_token_fraction"] == 1
    assert compare_intermediate(limit, limit + "a") == {
        "status": "unassessed_token_budget",
        "changes": [],
        "intermediate_tokens": 1000,
        "output_tokens": 1001,
    }


def test_corruption_measurements_preserve_exact_counts_and_unknown_fidelity():
    assert text_corruption_measures("A b café 3 中 \ufffd\x00\ue000\U000f0000\U00100000") == {
        "status": "measured",
        "unicode_characters": 18,
        "alphanumeric_characters": 8,
        "replacement_characters": 1,
        "nonwhitespace_control_characters": 1,
        "private_use_characters": 3,
        "latin_word_tokens": 3,
        "latin_single_letter_tokens": 2,
        "latin_single_letter_fraction": 2 / 3,
        "longest_latin_single_letter_run": 2,
        "source_fidelity": "unknown_text_only",
    }


@pytest.mark.parametrize("text", ["", "Ꭳ Ꮟ Ᏺ 日 本 語", "Ａ ᵃ Ⅳ 𝔄"])
def test_missing_latin_observations_are_not_zero_fraction_or_a_source_verdict(text):
    result = text_corruption_measures(text)
    assert result["latin_word_tokens"] == result["latin_single_letter_tokens"] == 0
    assert result["latin_single_letter_fraction"] is None
    assert result["longest_latin_single_letter_run"] == 0
    assert result["source_fidelity"] == "unknown_text_only"


def test_latin_token_boundaries_preserve_mixed_script_digit_and_underscore_exclusions():
    result = text_corruption_measures("A_ B2 3C abcΔ Δabc A\u0301 é ſ")
    assert result["latin_word_tokens"] == result["latin_single_letter_tokens"] == 3
    assert result["latin_single_letter_fraction"] == 1
    assert result["longest_latin_single_letter_run"] == 2


def test_single_letter_runs_cross_unicode_whitespace_but_stop_at_punctuation():
    result = text_corruption_measures("A\tB\nC\u0085D\u00a0E\u2028F\u2029G\u3000H,I J-K L")
    assert result["latin_word_tokens"] == result["latin_single_letter_tokens"] == 12
    assert result["longest_latin_single_letter_run"] == 8
    assert result["nonwhitespace_control_characters"] == 0


def test_control_and_private_use_ranges_exclude_whitespace_and_adjacent_characters():
    controls = "\x00\x08\x0e\x1b\x7f\x84\x86\x9f"
    whitespace = "\t\n\v\f\r\x1c\x1d\x1e\x1f\x85"
    private = "\ue000\uf8ff\U000f0000\U000ffffd\U00100000\U0010fffd"
    adjacent = "\udfff\uf900\U000effff\U000ffffe\U000fffff\U0010fffe"
    result = text_corruption_measures(controls + whitespace + private + adjacent)
    assert result["nonwhitespace_control_characters"] == len(controls)
    assert result["private_use_characters"] == len(private)


def test_corruption_measurements_do_not_inherit_comparison_budgets_or_certify_fluent_text():
    text = "Plausible figures 15.20. " * 4000
    assert len(text) > MAX_COMPARE_CHARS
    result = text_corruption_measures(text)
    assert result["unicode_characters"] == len(text)
    assert result["latin_word_tokens"] == 8000
    assert result["replacement_characters"] == 0
    assert result["nonwhitespace_control_characters"] == 0
    assert result["private_use_characters"] == 0
    assert result["source_fidelity"] == "unknown_text_only"
