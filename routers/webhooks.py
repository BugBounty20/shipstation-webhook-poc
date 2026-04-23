import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse

from core.dependencies import HttpClientDep, SettingsDep
from exceptions import (
    ErrorCode,
    NoRatesFoundError,
    OrderFetchError,
    ShipStationError,
    UpstreamTimeoutError,
    UpstreamUnavailableError,
)
from models.requests import WebhookPayload
from models.responses import ErrorDetail, ErrorResponse, WebhookResponse
from services.shipstation import ShipStationOrderRepository
from services.rates import ShipStationRateService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/webhooks", tags=["Webhooks"])


def _error_status(code: ErrorCode) -> int:
    """Map domain error codes to appropriate HTTP status codes."""
    return {
        ErrorCode.ORDER_NOT_FOUND: status.HTTP_404_NOT_FOUND,
        ErrorCode.ORDER_FETCH_FAILED: status.HTTP_502_BAD_GATEWAY,
        ErrorCode.RATE_FETCH_FAILED: status.HTTP_502_BAD_GATEWAY,
        ErrorCode.NO_RATES_FOUND: status.HTTP_422_UNPROCESSABLE_ENTITY,
        ErrorCode.UPSTREAM_TIMEOUT: status.HTTP_504_GATEWAY_TIMEOUT,
        ErrorCode.UPSTREAM_UNAVAILABLE: status.HTTP_503_SERVICE_UNAVAILABLE,
    }.get(code, status.HTTP_500_INTERNAL_SERVER_ERROR)


@router.post(
    "/order-notify",
    response_model=WebhookResponse,
    responses={
        404: {"model": ErrorResponse, "description": "Order not found"},
        422: {"model": ErrorResponse, "description": "No rates available"},
        502: {"model": ErrorResponse, "description": "ShipStation API error"},
        503: {"model": ErrorResponse, "description": "ShipStation unavailable"},
        504: {"model": ErrorResponse, "description": "ShipStation timed out"},
    },
    summary="Handle ShipStation ORDER_NOTIFY webhook",
    description=(
        "Receives an ORDER_NOTIFY webhook, fetches the full order from "
        "ShipStation V2, and returns the cheapest UPS Ground rate if the "
        "total order weight exceeds the configured threshold."
    ),
)
async def order_notify(
    payload: WebhookPayload,
    client: HttpClientDep,
    settings: SettingsDep,
) -> WebhookResponse | JSONResponse:
    order_id = payload.order_id
    logger.info("ORDER_NOTIFY received order_id=%s", order_id)

    order_repo = ShipStationOrderRepository(client)
    rate_service = ShipStationRateService(client)

    try:
        order = await order_repo.get_by_id(order_id)
        total_weight_oz = order.total_weight_oz

        if total_weight_oz <= settings.weight_threshold_oz:
            logger.info(
                "Order %s weight %.2f oz is under threshold %.2f oz — skipping rate check",
                order_id,
                total_weight_oz,
                settings.weight_threshold_oz,
            )
            return WebhookResponse(
                order_id=order_id,
                total_weight_oz=total_weight_oz,
                checked_rates=False,
                cheapest_rate=None,
                message=(
                    f"Order weight {total_weight_oz:.1f} oz is under the "
                    f"{settings.weight_threshold_oz:.0f} oz threshold. "
                    "No rate check performed."
                ),
            )

        cheapest = await rate_service.get_cheapest_ups_ground(order, total_weight_oz)

        return WebhookResponse(
            order_id=order_id,
            total_weight_oz=total_weight_oz,
            checked_rates=True,
            cheapest_rate=cheapest,
            message=f"Cheapest UPS Ground rate: ${cheapest.total_cost:.2f} via {cheapest.service_name}",
        )

    except ShipStationError as exc:
        logger.error(
            "ShipStation error order_id=%s code=%s message=%s",
            order_id,
            exc.code,
            exc.message,
        )
        return JSONResponse(
            status_code=_error_status(exc.code),
            content=ErrorResponse(
                error=ErrorDetail(code=exc.code, message=exc.message)
            ).model_dump(),
        )

    except Exception as exc:
        logger.exception("Unexpected error processing order_id=%s", order_id)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=ErrorResponse(
                error=ErrorDetail(
                    code="INTERNAL_ERROR",
                    message="An unexpected error occurred. Please try again.",
                )
            ).model_dump(),
        )
