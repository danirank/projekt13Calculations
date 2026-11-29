import json
import logging

import azure.functions as func
from pydantic import BaseModel, Field, ValidationError

from app.models.data_classes import (
    CoverageReductionConfigDto,
    FilterValue,
    MatchInfoDto,
    ReductionFilterDto,
)
from app.services.calculation_service import init_coupon_data, reduce_service
from app.services.svenska_spel_normalizer import normalize_draws


app = func.FunctionApp(http_auth_level=func.AuthLevel.ANONYMOUS)


class ReduceRequest(BaseModel):
    base_row: list[str] = Field(min_length=1)
    coupon: list[MatchInfoDto] = Field(min_length=1)
    filter_value: FilterValue = Field(default_factory=FilterValue)
    reduce_filter: ReductionFilterDto | None = None
    twelve_correct_guarantee: bool = False
    coverage_reduction: CoverageReductionConfigDto | None = None


class InitCouponDataRequest(BaseModel):
    coupon: list[MatchInfoDto] = Field(min_length=1)


def _json_response(value, status_code: int = 200) -> func.HttpResponse:
    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json", by_alias=True)
    return func.HttpResponse(
        json.dumps(value), status_code=status_code, mimetype="application/json"
    )


def _validation_response(error: ValidationError) -> func.HttpResponse:
    details = [
        {key: item[key] for key in ("loc", "msg", "type")}
        for item in error.errors(include_url=False)
    ]
    return _json_response({"detail": details}, 422)


@app.route(route="health", methods=["GET"], auth_level=func.AuthLevel.ANONYMOUS)
def health(req: func.HttpRequest) -> func.HttpResponse:
    return func.HttpResponse(
        json.dumps({"status": "Api running successfully"}),
        status_code=200,
        mimetype="application/json"
    )


@app.route(route="reduce", methods=["POST"])
def reduce(req: func.HttpRequest) -> func.HttpResponse:
    try:
        payload = ReduceRequest.model_validate(req.get_json())
        result = reduce_service(
            payload.base_row,
            payload.coupon,
            payload.filter_value,
            payload.reduce_filter,
            payload.twelve_correct_guarantee,
            payload.coverage_reduction,
        )
        response_payload = result.model_dump(mode="json", by_alias=True)
        if result.coverage_result is None:
            response_payload.pop("coverage_result", None)
        return _json_response(response_payload)
    except ValidationError as error:
        return _validation_response(error)
    except ValueError as error:
        return _json_response({"detail": str(error)}, 400)


@app.route(route="data", methods=["POST"])
def data(req: func.HttpRequest) -> func.HttpResponse:
    try:
        payload = InitCouponDataRequest.model_validate(req.get_json())
        return _json_response(init_coupon_data(payload.coupon))
    except ValidationError as error:
        return _validation_response(error)
    except ValueError as error:
        return _json_response({"detail": str(error)}, 400)


@app.route(route="normalize-draw", methods=["POST"])
def normalize_draw(req: func.HttpRequest) -> func.HttpResponse:
    tip_type = req.params.get("tipType")
    if tip_type is None:
        return _json_response({"detail": "Missing query parameter: tipType"}, 400)
    try:
        result = normalize_draws(req.get_json(), tip_type)
        return _json_response(result)
    except LookupError as error:
        return _json_response({"detail": str(error)}, 404)
    except ValidationError as error:
        return _validation_response(error)
    except ValueError as error:
        return _json_response({"detail": str(error)}, 400)


logging.getLogger("azure.functions").setLevel(logging.INFO)
