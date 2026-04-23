from abc import ABC, abstractmethod

from models.responses import Order, Rate


class OrderRepository(ABC):
    """Interface for fetching orders — swap implementation without touching routes."""

    @abstractmethod
    async def get_by_id(self, order_id: str) -> Order: ...


class RateService(ABC):
    """Interface for fetching shipping rates."""

    @abstractmethod
    async def get_cheapest_ups_ground(
        self,
        order: Order,
        weight_oz: float,
    ) -> Rate: ...
