import logging

import httpx

from exceptions import (
    NoRatesFoundError,
    RateFetchError,
    UpstreamTimeoutError,
    UpstreamUnavailableError,
)
from models.responses import Order, Rate
from services.interfaces import RateService

logger = logging.getLogger(__name__)


class ShipStationRateService(RateService):
    """
    Concrete implementation of RateService using ShipStation V2 API.
    Single responsibility: fetch rates and return the cheapest one.
    """

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def get_cheapest_ups_ground(
        self,
        order: Order,
        weight_oz: float,
    ) -> Rate:
        payload = self._build_payload(order, weight_oz)
        logger.info(
            "Fetching UPS Ground rates order_id=%s zip=%s weight_oz=%.2f",
            order.order_id,
            order.ship_to.postal_code,
            weight_oz,
        )

        try:
            response = await self._client.post("/rates/estimate", json=payload)
        except httpx.TimeoutException:
            raise UpstreamTimeoutError(operation="fetch rates")
        except httpx.ConnectError:
            raise UpstreamUnavailableError(operation="fetch rates")

        if response.status_code != 200:
            logger.warning(
                "Rate fetch failed status=%s body=%s",
                response.status_code,
                response.text[:300],
            )
            raise RateFetchError(
                detail=f"HTTP {response.status_code}: {response.text[:200]}"
            )

        raw_rates: list[dict] = response.json()
        if not raw_rates:
            raise NoRatesFoundError(
                zip_code=order.ship_to.postal_code,
                weight_oz=weight_oz,
            )

        rates = [Rate.model_validate(r) for r in raw_rates]
        cheapest = min(rates, key=lambda r: r.total_cost)

        logger.info(
            "Cheapest rate order_id=%s service=%s cost=%.2f",
            order.order_id,
            cheapest.service_name,
            cheapest.total_cost,
        )
        return cheapest

    @staticmethod
    def _build_payload(order: Order, weight_oz: float) -> dict:
        return {
            "carrierCode": "ups",
            "serviceCode": "ups_ground",
            "packageCode": "package",
            "toState": order.ship_to.state,
            "toCountry": order.ship_to.country,
            "toPostalCode": order.ship_to.postal_code,
            "toCity": order.ship_to.city,
            "weight": {
                "value": weight_oz,
                "units": "ounces",
            },
            "residential": True,
        }
