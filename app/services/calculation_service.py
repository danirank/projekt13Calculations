from app.models.data_classes import (
    CouponDataDto,
    CoverageReductionConfigDto,
    FilterValue,
    MatchInfoDto,
    ReduceResponseDto,
    ReductionFilterDto,
)
from app.repositories.calculation_repo import (
    append_calculations_to_all_rows,
    calculate_sign_representations,
    filter_value_and_row_reductions,
    calc_favorite_odds,
    calc_people_odds,
    calc_value_of_favorite,
)
from app.services.budget_coverage import (
    build_filtered_outcome_mask,
    evaluate_coverage,
    reduce_with_budget,
)
from app.services.twelve_correct_guarantee import select_guaranteed_rows


def reduce_service(
    base_row: list[str],
    coupon: list[MatchInfoDto],
    filter_value: FilterValue | None,
    reduce_filter: ReductionFilterDto | None,
    twelve_correct_guarantee: bool = False,
    coverage_reduction: CoverageReductionConfigDto | None = None,
) -> ReduceResponseDto:

    if coverage_reduction is not None and coverage_reduction.enabled:
        group_reductions = reduce_filter.groups if reduce_filter is not None else None
        if coverage_reduction.mode == "budget":
            if coverage_reduction.max_rows is None:
                raise ValueError("A positive maximum row count is required for budget mode.")
            rows, outcome_mask = reduce_with_budget(
                base_row,
                coupon,
                filter_value,
                group_reductions,
                coverage_reduction.max_rows,
            )
        else:
            rows = select_guaranteed_rows(
                base_row,
                coupon,
                filter_value,
                group_reductions,
            )
            outcome_mask = build_filtered_outcome_mask(
                base_row, coupon, filter_value, group_reductions
            )
        coverage_result = evaluate_coverage(base_row, rows, outcome_mask)
        return ReduceResponseDto(
            rows=rows,
            sign_representations=calculate_sign_representations(rows, len(base_row)),
            coverage_result=coverage_result,
        )

    if twelve_correct_guarantee:
        group_reductions = reduce_filter.groups if reduce_filter is not None else None
        rows = select_guaranteed_rows(
            base_row,
            coupon,
            filter_value,
            group_reductions,
        )
        outcome_mask = build_filtered_outcome_mask(
            base_row, coupon, filter_value, group_reductions
        )
        return ReduceResponseDto(
            rows=rows,
            sign_representations=calculate_sign_representations(rows, len(base_row)),
            coverage_result=evaluate_coverage(base_row, rows, outcome_mask),
        )

    add_value_to_all_rows = append_calculations_to_all_rows(base_row, coupon)

    rows = filter_value_and_row_reductions(
        add_value_to_all_rows, filter_value, reduce_filter
    )
    return ReduceResponseDto(
        rows=rows,
        sign_representations=calculate_sign_representations(rows, len(base_row)),
    )


def init_coupon_data(coupon: list[MatchInfoDto]) -> CouponDataDto:
    return CouponDataDto(
        favorite=calc_favorite_odds(coupon),
        people=calc_people_odds(coupon),
        value=calc_value_of_favorite(coupon),
    )
