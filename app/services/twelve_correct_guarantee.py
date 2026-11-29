"""Optional deterministic radius-one set-cover reduction."""

from itertools import product

from app.models.data_classes import Row


def _neighboring_rows(row: tuple[str, ...], domains: tuple[tuple[str, ...], ...]):
    """Yield the row itself and rows differing in one position, in domain order."""
    yield row
    for index, domain in enumerate(domains):
        for sign in domain:
            if sign != row[index]:
                yield row[:index] + (sign,) + row[index + 1 :]


def reduce_with_twelve_correct_guarantee(
    base_row: list[str], candidates: list[Row]
) -> list[Row]:
    """Greedily cover every original row with a candidate at Hamming distance <= 1.

    Coverage uses Python integer bitsets. For N original rows and C unique candidates,
    construction visits at most N*(1+2*M) neighbors (M matches); greedy selection
    performs at most C big-integer intersections per selected row. Space is
    O(C*N) bits plus O(N*M) for enumerated source rows.
    """
    domains = tuple(tuple(dict.fromkeys(signs)) for signs in base_row)
    original_rows = list(product(*domains))
    if not original_rows:
        raise ValueError("Twelve-correct guarantee cannot cover an empty system.")

    candidate_rows = list(dict.fromkeys(tuple(row.signs) for row in candidates))
    if any(len(row) != len(domains) for row in candidate_rows):
        raise ValueError("Candidate rows must have the same match count as the original system.")
    candidate_indices = {row: index for index, row in enumerate(candidate_rows)}
    coverage = [0] * len(candidate_rows)

    for original_index, original in enumerate(original_rows):
        bit = 1 << original_index
        for neighbor in _neighboring_rows(original, domains):
            candidate_index = candidate_indices.get(neighbor)
            if candidate_index is not None:
                coverage[candidate_index] |= bit

    uncovered = (1 << len(original_rows)) - 1
    selected: list[int] = []
    while uncovered:
        best_index = -1
        best_count = 0
        for index, covered in enumerate(coverage):
            count = (covered & uncovered).bit_count()
            if count > best_count:
                best_index, best_count = index, count
        if best_index < 0:
            raise ValueError(
                "Twelve-correct guarantee is impossible with the rows allowed by existing reductions."
            )
        selected.append(best_index)
        uncovered &= ~coverage[best_index]

    retained_keys = {candidate_rows[index] for index in selected}
    # Independent verification directly checks each original row against retained candidates.
    retained_index = {row for row in retained_keys}
    for original in original_rows:
        if not any(neighbor in retained_index for neighbor in _neighboring_rows(original, domains)):
            raise ValueError("Twelve-correct guarantee verification failed.")

    rows_by_key = {tuple(row.signs): row for row in candidates}
    return [rows_by_key[candidate_rows[index]] for index in selected]
