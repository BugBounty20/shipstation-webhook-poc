import logging

import httpx

from exceptions import OrderFetchError, UpstreamTimeoutError, UpstreamUnavailableError
from models.responses import Order
from services.interfaces import OrderRepository

logger = logging.getLogger(__name__)


class ShipStationOrderRepository(OrderRepository):
    """
    Concrete implementation of OrderRepository using ShipStation V2 API.
    Single responsibility: fetch and deserialise orders.
    """

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def get_by_id(self, order_id: str) -> Order:
        logger.info("Fetching order order_id=%s", order_id)
        try:
            response = await self._client.get(f"/orders/{order_id}")
        except httpx.TimeoutException:
            raise UpstreamTimeoutError(operation=f"fetch order {order_id}")
        except httpx.ConnectError:
            raise UpstreamUnavailableError(operation=f"fetch order {order_id}")

        if response.status_code != 200:
            logger.warning(
                "Order fetch failed order_id=%s status=%s body=%s",
                order_id,
                response.status_code,
                response.text[:300],
            )
            raise OrderFetchError(
                order_id=order_id,
                status_code=response.status_code,
            )

        return Order.model_validate(response.json())
