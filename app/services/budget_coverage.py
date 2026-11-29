"""Deterministic greedy maximum coverage for a bounded row budget."""

from array import array
from collections.abc import Callable, Iterable

from app.models.data_classes import (
    CoverageResultDto,
    FilterValue,
    GroupReduction,
    MatchInfoDto,
    Row,
)
from app.repositories.calculation_repo import (
    append_calculations_to_single_row,
    apply_value_filters,
    is_valid_row,
)
from app.services.twelve_correct_guarantee import (
    _decode_row,
    _make_layout,
    _neighbor_ids,
)


def _candidate_filter(
    coupon: list[MatchInfoDto],
    filter_value: FilterValue | None,
    group_reductions: Iterable[GroupReduction] | None,
) -> Callable[[tuple[str, ...]], bool] | None:
    groups = tuple(group_reductions or ())
    requires_value_calculation = False

    if filter_value is not None:
        negative_market = any(min(m.Odds1, m.OddsX, m.Odds2) < 0 for m in coupon)
        negative_people = any(min(m.FolkOdds1, m.FolkOddsX, m.FolkOdds2) < 0 for m in coupon)
        negative_kvot = any(min(m.Kvot1, m.KvotX, m.Kvot2) < 0 for m in coupon)
        requires_value_calculation = any(
            value is not None
            for value in (
                filter_value.Market.MaxOdds,
                filter_value.People.MaxOdds,
                filter_value.Kvot.MaxKvot,
            )
        ) or (
            filter_value.Market.MinOdds is not None
            and (filter_value.Market.MinOdds > 0 or negative_market)
        ) or (
            filter_value.People.MinOdds is not None
            and (filter_value.People.MinOdds > 0 or negative_people)
        ) or (
            filter_value.Kvot.MinKvot is not None
            and (filter_value.Kvot.MinKvot > 0 or negative_kvot)
        )

    if not groups and not requires_value_calculation:
        return None

    def is_candidate(signs: tuple[str, ...]) -> bool:
        if groups and not all(is_valid_row(signs, group) for group in groups):
            return False
        if not requires_value_calculation:
            return True
        return bool(
            apply_value_filters(
                [append_calculations_to_single_row(signs, coupon)], filter_value
            )
        )

    return is_candidate


def build_filtered_outcome_mask(
    base_row: list[str],
    coupon: list[MatchInfoDto],
    filter_value: FilterValue | None,
    group_reductions: Iterable[GroupReduction] | None,
) -> bytearray | None:
    """Return the post-filter outcome set; None represents the full system."""
    domains, weights, row_count = _make_layout(base_row)
    predicate = _candidate_filter(coupon, filter_value, group_reductions)
    if predicate is None:
        return None

    outcomes = bytearray(row_count)
    for row_id in range(row_count):
        if predicate(_decode_row(row_id, domains, weights)):
            outcomes[row_id] = 1
    return outcomes


def reduce_with_budget(
    base_row: list[str],
    coupon: list[MatchInfoDto],
    filter_value: FilterValue | None,
    group_reductions: Iterable[GroupReduction] | None,
    max_rows: int,
) -> tuple[list[Row], bytearray | None]:
    """Greedily maximize newly covered filtered outcomes within max_rows."""
    if max_rows <= 0:
        raise ValueError("Maximum number of rows must be a positive integer.")

    domains, weights, row_count = _make_layout(base_row)
    outcomes = build_filtered_outcome_mask(
        base_row, coupon, filter_value, group_reductions
    )
    candidates = bytearray(row_count)
    if outcomes is None:
        candidates[:] = b"\x01" * row_count
    else:
        candidates[:] = outcomes

    candidate_count = sum(candidates)
    if not candidate_count:
        return [], outcomes

    # Without filters every candidate has the same radius-one score. Otherwise
    # initialize scores from only the outcomes that survived the filters.
    max_score = 1 + sum(len(domain) - 1 for domain in domains)
    scores = bytearray(row_count)
    if outcomes is None:
        for row_id, allowed in enumerate(candidates):
            if allowed:
                scores[row_id] = max_score
    else:
        for outcome_id, is_outcome in enumerate(outcomes):
            if not is_outcome:
                continue
            for candidate_id in _neighbor_ids(outcome_id, domains, weights):
                if candidates[candidate_id]:
                    scores[candidate_id] += 1
    previous = array("i", [-1]) * row_count
    following = array("i", [-1]) * row_count
    heads = [-1] * (max_score + 1)
    tails = [-1] * (max_score + 1)

    def add(row_id: int, score: int) -> None:
        tail = tails[score]
        previous[row_id] = tail
        following[row_id] = -1
        if tail < 0:
            heads[score] = row_id
        else:
            following[tail] = row_id
        tails[score] = row_id

    def remove(row_id: int, score: int) -> None:
        before, after = previous[row_id], following[row_id]
        if before < 0:
            heads[score] = after
        else:
            following[before] = after
        if after < 0:
            tails[score] = before
        else:
            previous[after] = before
        previous[row_id] = following[row_id] = -1

    for row_id, allowed in enumerate(candidates):
        if allowed:
            score = scores[row_id]
            if score:
                add(row_id, score)

    uncovered = outcomes.copy() if outcomes is not None else bytearray(b"\x01") * row_count
    uncovered_count = candidate_count
    selected_ids: list[int] = []
    highest_score = max_score

    while uncovered_count and len(selected_ids) < max_rows:
        while highest_score and heads[highest_score] < 0:
            highest_score -= 1
        if not highest_score:
            break

        chosen = heads[highest_score]
        remove(chosen, highest_score)
        candidates[chosen] = 0
        selected_ids.append(chosen)

        for outcome_id in _neighbor_ids(chosen, domains, weights):
            if not uncovered[outcome_id]:
                continue
            uncovered[outcome_id] = 0
            uncovered_count -= 1
            for candidate_id in _neighbor_ids(outcome_id, domains, weights):
                if not candidates[candidate_id]:
                    continue
                old_score = scores[candidate_id]
                remove(candidate_id, old_score)
                new_score = old_score - 1
                scores[candidate_id] = new_score
                if new_score:
                    add(candidate_id, new_score)
                else:
                    candidates[candidate_id] = 0

    selected = [
        append_calculations_to_single_row(
            _decode_row(row_id, domains, weights), coupon
        )
        for row_id in selected_ids
    ]
    return selected, outcomes


def select_budget_rows(
    base_row: list[str],
    coupon: list[MatchInfoDto],
    filter_value: FilterValue | None,
    group_reductions: Iterable[GroupReduction] | None,
    max_rows: int,
) -> list[Row]:
    """Compatibility helper returning only the selected budget rows."""
    rows, _ = reduce_with_budget(
        base_row, coupon, filter_value, group_reductions, max_rows
    )
    return rows


def _digit_masks(
    row_count: int,
    domains: tuple[tuple[str, ...], ...],
    weights: tuple[int, ...],
) -> tuple[tuple[int, ...], ...]:
    """Build bit masks for each mixed-radix coordinate value."""
    masks = []
    for domain, weight in zip(domains, weights):
        stride = weight * len(domain)
        dimension_masks = []
        for digit in range(len(domain)):
            pattern = ((1 << weight) - 1) << (digit * weight)
            mask = pattern
            repeated_span = stride
            while repeated_span < row_count:
                mask |= mask << repeated_span
                repeated_span *= 2
            dimension_masks.append(mask & ((1 << row_count) - 1))
        masks.append(tuple(dimension_masks))
    return tuple(masks)


def _neighbor_bitset(
    frontier: int,
    domains: tuple[tuple[str, ...], ...],
    weights: tuple[int, ...],
    masks: tuple[tuple[int, ...], ...],
) -> int:
    """Return the frontier plus all one-coordinate neighbors using big-int ops."""
    expanded = frontier
    for domain, weight, digit_masks in zip(domains, weights, masks):
        for source_digit, source_mask in enumerate(digit_masks):
            selected = frontier & source_mask
            if not selected:
                continue
            for target_digit in range(len(domain)):
                if target_digit == source_digit:
                    continue
                offset = (target_digit - source_digit) * weight
                expanded |= selected << offset if offset > 0 else selected >> -offset
    return expanded


def _mask_to_bitset(outcomes: bytearray | None, row_count: int) -> int:
    if outcomes is None:
        return (1 << row_count) - 1
    packed = bytearray((row_count + 7) // 8)
    for row_id, included in enumerate(outcomes):
        if included:
            packed[row_id >> 3] |= 1 << (row_id & 7)
    return int.from_bytes(packed, "little")


def evaluate_coverage(
    base_row: list[str], rows: list[Row], outcomes: bytearray | None = None
) -> CoverageResultDto:
    """Verify coverage against the outcomes that remain after filtering."""
    domains, weights, row_count = _make_layout(base_row)
    match_count = len(domains)
    row_ids_by_sign = [
        {sign: index for index, sign in enumerate(domain)} for domain in domains
    ]
    selected_ids = []
    for row in rows:
        row_id = sum(
            row_ids_by_sign[index][sign] * weights[index]
            for index, sign in enumerate(row.signs)
        )
        selected_ids.append(row_id)

    full_mask = (1 << row_count) - 1
    outcome_bits = _mask_to_bitset(outcomes, row_count)
    outcome_count = outcome_bits.bit_count()
    frontier = 0
    for row_id in selected_ids:
        frontier |= 1 << row_id
    visited = frontier
    masks = _digit_masks(row_count, domains, weights)
    distance = 0
    coverage_by_distance = {0: (frontier & outcome_bits).bit_count()}
    covered_outcomes = coverage_by_distance[0]
    while frontier and covered_outcomes < outcome_count:
        distance += 1
        frontier = _neighbor_bitset(frontier, domains, weights, masks)
        frontier &= full_mask ^ visited
        if not frontier:
            break
        visited |= frontier
        covered_outcomes = (visited & outcome_bits).bit_count()
        if distance <= 3:
            coverage_by_distance[distance] = covered_outcomes

    fully_evaluated = bool(rows) and outcome_count > 0 and covered_outcomes == outcome_count
    counts = {}
    for correct in range(max(0, match_count - 3), match_count + 1):
        cutoff = match_count - correct
        counts[str(correct)] = (
            outcome_count
            if fully_evaluated and cutoff >= distance
            else coverage_by_distance.get(cutoff, 0)
        )
    distribution: dict[str, float] = {}
    covered_rows: dict[str, int] = {}
    for correct in range(match_count, max(-1, match_count - 4), -1):
        key = str(correct)
        count = counts.get(key, 0)
        covered_rows[key] = count
        distribution[key] = round(count * 100 / outcome_count, 4) if outcome_count else 0.0

    guaranteed = max(match_count - distance, 0) if fully_evaluated else None
    selected_count = len(rows)
    return CoverageResultDto(
        outcome_row_count=outcome_count,
        selected_row_count=selected_count,
        reduction_percentage=round(
            (outcome_count - selected_count) * 100 / outcome_count, 4
        ) if outcome_count else 0.0,
        guaranteed_correct=guaranteed,
        coverage=distribution,
        covered_rows=covered_rows,
    )
