from itertools import product

import pytest

from app.models.data_classes import Row
from app.services.twelve_correct_guarantee import reduce_with_twelve_correct_guarantee


def _rows(sign_tuples):
    return [Row(signs=list(signs), kvot=1, people_odds=1, market_odds=1) for signs in sign_tuples]


def _assert_exhaustively_covered(base_row, retained):
    retained_signs = [row.signs for row in retained]
    for original in product(*(tuple(dict.fromkeys(signs)) for signs in base_row)):
        assert any(
            sum(left != right for left, right in zip(original, candidate)) <= 1
            for candidate in retained_signs
        ), original


def test_single_row_system_retains_its_only_row():
    retained = reduce_with_twelve_correct_guarantee(["X"], _rows([("X",)]))
    assert [row.signs for row in retained] == [["X"]]
    _assert_exhaustively_covered(["X"], retained)


def test_double_selection_system_is_exhaustively_covered():
    base = ["1X", "X2", "12"]
    retained = reduce_with_twelve_correct_guarantee(base, _rows(product(*base)))
    _assert_exhaustively_covered(base, retained)


def test_triple_selection_system_is_exhaustively_covered():
    base = ["1X2", "1X2"]
    retained = reduce_with_twelve_correct_guarantee(base, _rows(product(*base)))
    _assert_exhaustively_covered(base, retained)


def test_mixed_selections_are_exhaustively_covered():
    base = ["1", "1X", "X2", "1X2"]
    retained = reduce_with_twelve_correct_guarantee(base, _rows(product(*base)))
    _assert_exhaustively_covered(base, retained)


def test_ten_fixed_predictions_and_three_triples():
    base = ["1"] * 10 + ["1X2"] * 3
    retained = reduce_with_twelve_correct_guarantee(base, _rows(product(*base)))
    assert len(retained) <= 27
    _assert_exhaustively_covered(base, retained)


def test_results_are_deterministic_across_runs():
    base = ["1X2"] * 3
    candidates = _rows(product(*base))
    first = [row.signs for row in reduce_with_twelve_correct_guarantee(base, candidates)]
    second = [row.signs for row in reduce_with_twelve_correct_guarantee(base, candidates)]
    assert first == second


def test_duplicate_candidates_do_not_change_selection():
    base = ["1X", "1X"]
    candidates = _rows(product(*base))
    unique = reduce_with_twelve_correct_guarantee(base, candidates)
    duplicated = reduce_with_twelve_correct_guarantee(base, candidates + candidates)
    assert [row.signs for row in unique] == [row.signs for row in duplicated]


def test_restrictive_candidate_set_returns_explicit_error():
    with pytest.raises(ValueError, match="impossible"):
        reduce_with_twelve_correct_guarantee(["1X", "1X"], _rows([("1", "1")]))


def test_every_original_row_is_independently_verified():
    base = ["1X2", "1X2", "1X2"]
    retained = reduce_with_twelve_correct_guarantee(base, _rows(product(*base)))
    _assert_exhaustively_covered(base, retained)

