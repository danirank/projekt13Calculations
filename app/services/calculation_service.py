from app.models.data_classes import (
    CouponDataDto,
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
from app.services.twelve_correct_guarantee import select_guaranteed_rows


def reduce_service(
    base_row: list[str],
    coupon: list[MatchInfoDto],
    filter_value: FilterValue | None,
    reduce_filter: ReductionFilterDto | None,
    twelve_correct_guarantee: bool = False,
) -> ReduceResponseDto:

    if twelve_correct_guarantee:
        rows = select_guaranteed_rows(
            base_row,
            coupon,
            filter_value,
            reduce_filter.groups if reduce_filter is not None else None,
        )
        return ReduceResponseDto(
            rows=rows,
            sign_representations=calculate_sign_representations(rows, len(base_row)),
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
