from itertools import product

import pytest

from app.models.data_classes import (
    CoverageReductionConfigDto,
    GroupReduction,
    ReductionFilterDto,
    SignPick,
)
from app.services.budget_coverage import (
    build_filtered_outcome_mask,
    evaluate_coverage,
    select_budget_rows,
)
from app.services.calculation_service import reduce_service


def _exhaustive_counts(base_row, selected):
    originals = list(product(*(tuple(dict.fromkeys(signs)) for signs in base_row)))
    distances = [
        min(
            (sum(a != b for a, b in zip(original, row.signs)) for row in selected),
            default=None,
        )
        for original in originals
    ]
    return {
        str(correct): sum(
            distance is not None and distance <= len(base_row) - correct
            for distance in distances
        )
        for correct in range(len(base_row), max(-1, len(base_row) - 4), -1)
    }, distances


def test_budget_never_exceeds_limit_and_greedily_covers_filtered_outcomes():
    base = ["1X2"] * 3
    selected = select_budget_rows(base, [], None, None, 1)
    result = evaluate_coverage(base, selected)

    assert len(selected) == 1
    assert result.selected_row_count <= 1
    assert result.outcome_row_count == 27
    assert result.covered_rows == {"3": 1, "2": 7, "1": 19, "0": 27}
    assert result.coverage["2"] == pytest.approx(7 / 27 * 100)
    assert result.guaranteed_correct == 0


def test_budget_stops_when_full_coverage_is_reached_before_the_limit():
    base = ["1X", "1X"]
    selected = select_budget_rows(base, [], None, None, 20)
    result = evaluate_coverage(base, selected)

    assert len(selected) < 20
    assert result.covered_rows["0"] == 4
    assert result.guaranteed_correct == 1


def test_budget_reports_partial_coverage_when_limit_is_too_small():
    base = ["1X"] * 3
    selected = select_budget_rows(base, [], None, None, 1)
    result = evaluate_coverage(base, selected)

    assert len(selected) == 1
    assert result.covered_rows["2"] < result.outcome_row_count
    assert result.guaranteed_correct == 0


def test_empty_filtered_candidate_set_has_zero_coverage_and_no_guarantee():
    base = ["1X", "1X"]
    impossible = GroupReduction(
        picks=[SignPick(match_no=1, sign="2")], min_hits=1
    )
    selected = select_budget_rows(base, [], None, [impossible], 5)
    outcome_mask = build_filtered_outcome_mask(base, [], None, [impossible])
    result = evaluate_coverage(base, selected, outcome_mask)

    assert selected == []
    assert result.selected_row_count == 0
    assert result.outcome_row_count == 0
    assert result.covered_rows == {"2": 0, "1": 0, "0": 0}
    assert result.guaranteed_correct is None


def test_existing_group_reductions_limit_candidates_not_coverage_universe():
    base = ["1X", "1X"]
    group = GroupReduction(
        picks=[SignPick(match_no=1, sign="1"), SignPick(match_no=2, sign="1")],
        min_hits=2,
        max_hits=2,
    )
    selected = select_budget_rows(base, [], None, [group], 1)
    outcome_mask = build_filtered_outcome_mask(base, [], None, [group])
    result = evaluate_coverage(base, selected, outcome_mask)

    assert [row.signs for row in selected] == [["1", "1"]]
    assert result.outcome_row_count == 1
    assert result.covered_rows["2"] == 1
    assert result.coverage["2"] == 100.0


def test_duplicate_signs_and_candidates_do_not_inflate_counts():
    base = ["11X", "1X"]
    selected = select_budget_rows(base, [], None, None, 10)
    result = evaluate_coverage(base, selected)

    assert result.outcome_row_count == 4
    assert result.selected_row_count <= 4
    assert result.covered_rows["0"] == 4


def test_budget_results_are_deterministic():
    base = ["1X2"] * 4
    first = select_budget_rows(base, [], None, None, 4)
    second = select_budget_rows(base, [], None, None, 4)
    assert [row.signs for row in first] == [row.signs for row in second]


def test_coverage_distribution_matches_independent_exhaustive_distances():
    base = ["1X2", "1X", "X2", "12"]
    selected = select_budget_rows(base, [], None, None, 2)
    expected_counts, distances = _exhaustive_counts(base, selected)
    result = evaluate_coverage(base, selected)

    assert result.covered_rows == expected_counts
    assert result.guaranteed_correct == len(base) - max(distances)
    values = [result.coverage[str(correct)] for correct in range(len(base), len(base) - 4, -1)]
    assert values == sorted(values)
    assert all(0 <= percentage <= 100 for percentage in values)


def test_invalid_budget_limits_are_rejected():
    with pytest.raises(ValueError):
        select_budget_rows(["1X"], [], None, None, 0)
    with pytest.raises(ValueError):
        CoverageReductionConfigDto(mode="budget")
    with pytest.raises(ValueError):
        CoverageReductionConfigDto(mode="budget", max_rows=0)


def test_budget_mode_is_wired_to_the_reduction_response():
    result = reduce_service(
        ["1X", "1X"],
        [],
        None,
        None,
        coverage_reduction=CoverageReductionConfigDto(mode="budget", max_rows=1),
    )

    assert len(result.rows) == 1
    assert result.coverage_result is not None
    assert result.coverage_result.outcome_row_count == 4
    assert result.coverage_result.selected_row_count == 1
    assert result.coverage_result.coverage["2"] == 25.0


def test_guarantee_mode_reports_full_12_correct_coverage_of_filtered_set():
    base = ["1X", "1X"]
    group = GroupReduction(
        picks=[SignPick(match_no=1, sign="1"), SignPick(match_no=2, sign="1")],
        min_hits=2,
        max_hits=2,
    )
    result = reduce_service(
        base,
        [],
        None,
        ReductionFilterDto(groups=[group]),
        coverage_reduction=CoverageReductionConfigDto(mode="guarantee"),
    )

    assert [row.signs for row in result.rows] == [["1", "1"]]
    assert result.coverage_result is not None
    assert result.coverage_result.outcome_row_count == 1
    assert result.coverage_result.coverage["1"] == 100.0
    assert result.coverage_result.guaranteed_correct == 2
