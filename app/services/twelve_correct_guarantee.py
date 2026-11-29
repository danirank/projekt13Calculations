"""Memory-efficient deterministic radius-one greedy set cover."""

from array import array
from collections.abc import Callable, Iterable

from app.models.data_classes import FilterValue, GroupReduction, MatchInfoDto, Row
from app.repositories.calculation_repo import (
    append_calculations_to_single_row,
    apply_value_filters,
    is_valid_row,
)


def _make_layout(base_row: list[str]):
    domains = tuple(tuple(dict.fromkeys(signs)) for signs in base_row)
    if any(not domain for domain in domains):
        raise ValueError("Twelve-correct guarantee cannot cover an empty system.")

    weights = [1] * len(domains)
    row_count = 1
    for index in range(len(domains) - 1, -1, -1):
        weights[index] = row_count
        row_count *= len(domains[index])
    return domains, tuple(weights), row_count


def _decode_row(row_id: int, domains: tuple[tuple[str, ...], ...], weights: tuple[int, ...]):
    return tuple(
        domain[(row_id // weight) % len(domain)]
        for domain, weight in zip(domains, weights)
    )


def _neighbor_ids(
    row_id: int,
    domains: tuple[tuple[str, ...], ...],
    weights: tuple[int, ...],
):
    """Yield mixed-radix IDs for the row and all valid one-sign changes."""
    yield row_id
    for index, domain in enumerate(domains):
        weight = weights[index]
        digit = (row_id // weight) % len(domain)
        for replacement in range(len(domain)):
            if replacement != digit:
                yield row_id + (replacement - digit) * weight


def _select_ids(
    base_row: list[str],
    candidate_predicate: Callable[[tuple[str, ...]], bool] | None,
) -> tuple[tuple[tuple[str, ...], ...], tuple[int, ...], array]:
    """Select candidate IDs using O(N) compact memory and local edge updates."""
    domains, weights, row_count = _make_layout(base_row)
    maximum_coverage = 1 + sum(len(domain) - 1 for domain in domains)
    allowed = bytearray(row_count)

    if candidate_predicate is None:
        allowed[:] = b"\x01" * row_count
    else:
        for row_id in range(row_count):
            if candidate_predicate(_decode_row(row_id, domains, weights)):
                allowed[row_id] = 1

    targets = allowed.copy()
    target_count = sum(targets)
    if target_count == 0:
        raise ValueError("Existing filters left no outcome rows for the guarantee.")

    counts = bytearray(row_count)
    # Intrusive per-coverage bucket lists use fixed-width arrays. Candidates move
    # between buckets as nearby original rows become covered; each row moves at
    # most once per neighbor edge. Insertion order supplies deterministic ties.
    previous = array("i", [-1]) * row_count
    following = array("i", [-1]) * row_count
    heads = [-1] * (maximum_coverage + 1)
    tails = [-1] * (maximum_coverage + 1)

    def add_to_bucket(row_id: int, score: int) -> None:
        tail = tails[score]
        previous[row_id] = tail
        following[row_id] = -1
        if tail < 0:
            heads[score] = row_id
        else:
            following[tail] = row_id
        tails[score] = row_id

    def remove_from_bucket(row_id: int, score: int) -> None:
        before = previous[row_id]
        after = following[row_id]
        if before < 0:
            heads[score] = after
        else:
            following[before] = after
        if after < 0:
            tails[score] = before
        else:
            previous[after] = before
        previous[row_id] = -1
        following[row_id] = -1

    if candidate_predicate is None:
        # With no filters the full Cartesian system is both targets and candidates,
        # so every row has the same radius-one coverage degree.
        for candidate_id, is_allowed in enumerate(allowed):
            if is_allowed:
                counts[candidate_id] = maximum_coverage
    else:
        # Count only neighboring outcomes that survived the existing reductions.
        for original_id, is_target in enumerate(targets):
            if not is_target:
                continue
            for candidate_id in _neighbor_ids(original_id, domains, weights):
                if allowed[candidate_id]:
                    counts[candidate_id] += 1

    highest_score = 0
    for candidate_id, is_allowed in enumerate(allowed):
        if is_allowed:
            score = counts[candidate_id]
            add_to_bucket(candidate_id, score)
            highest_score = max(highest_score, score)

    uncovered = targets.copy()
    uncovered_count = target_count
    retained_ids = array("i")

    while uncovered_count:
        while highest_score > 0 and heads[highest_score] < 0:
            highest_score -= 1
        if highest_score == 0:
            raise ValueError("Twelve-correct guarantee could not cover filtered outcomes.")

        chosen = heads[highest_score]
        remove_from_bucket(chosen, highest_score)
        allowed[chosen] = 0
        retained_ids.append(chosen)

        # A selected row covers its own point and all valid one-sign neighbors.
        for original_id in _neighbor_ids(chosen, domains, weights):
            if not uncovered[original_id]:
                continue
            uncovered[original_id] = 0
            uncovered_count -= 1

            # The radius-one relation is symmetric. Update only candidates that
            # covered this newly covered original row.
            for affected_id in _neighbor_ids(original_id, domains, weights):
                if not allowed[affected_id]:
                    continue
                old_score = counts[affected_id]
                remove_from_bucket(affected_id, old_score)
                new_score = old_score - 1
                counts[affected_id] = new_score
                if new_score:
                    add_to_bucket(affected_id, new_score)
                else:
                    allowed[affected_id] = 0

    # Independently reconstruct coverage from retained rows, then inspect every
    # filtered target. This visits at most degree*retained rows, not degree*N.
    verified_coverage = bytearray(row_count)
    for retained_id in retained_ids:
        for original_id in _neighbor_ids(retained_id, domains, weights):
            verified_coverage[original_id] = 1
    if any(target and not verified_coverage[index] for index, target in enumerate(targets)):
        raise ValueError("Twelve-correct guarantee verification failed.")

    return domains, weights, retained_ids


def select_guaranteed_rows(
    base_row: list[str],
    coupon: list[MatchInfoDto],
    filter_value: FilterValue | None,
    group_reductions: Iterable[GroupReduction] | None,
) -> list[Row]:
    """Filter candidates while streaming, then materialize only retained rows."""
    groups = tuple(group_reductions or ())
    candidate_predicate: Callable[[tuple[str, ...]], bool] | None

    # The standard UI defaults use zero minimums and no maximums. Such value
    # bounds cannot exclude ordinary nonnegative odds, so avoid building a Row
    # object for every mathematical row in that common case.
    requires_value_calculation = False
    if filter_value is not None:
        negative_market_values = any(
            min(match.Odds1, match.OddsX, match.Odds2) < 0 for match in coupon
        )
        negative_people_values = any(
            min(match.FolkOdds1, match.FolkOddsX, match.FolkOdds2) < 0
            for match in coupon
        )
        negative_kvot_values = any(
            min(match.Kvot1, match.KvotX, match.Kvot2) < 0 for match in coupon
        )
        requires_value_calculation = any(
            value is not None
            for value in (
                filter_value.Market.MaxOdds,
                filter_value.People.MaxOdds,
                filter_value.Kvot.MaxKvot,
            )
        ) or (
            filter_value.Market.MinOdds is not None
            and (filter_value.Market.MinOdds > 0 or negative_market_values)
        ) or (
            filter_value.People.MinOdds is not None
            and (filter_value.People.MinOdds > 0 or negative_people_values)
        ) or (
            filter_value.Kvot.MinKvot is not None
            and (filter_value.Kvot.MinKvot > 0 or negative_kvot_values)
        )

    if not groups and not requires_value_calculation:
        candidate_predicate = None
    else:
        def candidate_predicate(signs: tuple[str, ...]) -> bool:
            if groups and not all(is_valid_row(signs, group) for group in groups):
                return False
            if not requires_value_calculation:
                return True
            row = append_calculations_to_single_row(signs, coupon)
            return bool(apply_value_filters([row], filter_value))

    domains, weights, retained_ids = _select_ids(base_row, candidate_predicate)
    return [
        append_calculations_to_single_row(
            _decode_row(row_id, domains, weights), coupon
        )
        for row_id in retained_ids
    ]


def reduce_with_twelve_correct_guarantee(
    base_row: list[str], candidates: list[Row]
) -> list[Row]:
    """Compatibility helper for direct candidate lists and focused unit tests."""
    allowed_rows = {tuple(row.signs) for row in candidates}
    domains, weights, retained_ids = _select_ids(
        base_row,
        lambda signs: signs in allowed_rows,
    )
    rows_by_signs = {tuple(row.signs): row for row in candidates}
    return [
        rows_by_signs[_decode_row(row_id, domains, weights)]
        for row_id in retained_ids
    ]
