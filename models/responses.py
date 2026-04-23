from typing import Optional
from pydantic import BaseModel, Field


class ShipTo(BaseModel):
    city: str
    state: str
    postal_code: str = Field(alias="postalCode")
    country: str

    model_config = {"populate_by_name": True}


class ItemWeight(BaseModel):
    value: float
    units: str


class OrderItem(BaseModel):
    weight: Optional[ItemWeight] = None


class Order(BaseModel):
    order_id: str = Field(alias="orderId")
    ship_to: ShipTo = Field(alias="shipTo")
    items: list[OrderItem] = []

    model_config = {"populate_by_name": True}

    @property
    def total_weight_oz(self) -> float:
        return sum(item.weight.value for item in self.items if item.weight)


class Rate(BaseModel):
    service_code: str = Field(alias="serviceCode")
    service_name: str = Field(alias="serviceName")
    carrier_code: str = Field(alias="carrierCode")
    shipment_cost: float = Field(alias="shipmentCost")
    other_cost: float = Field(alias="otherCost", default=0.0)

    model_config = {"populate_by_name": True}

    @property
    def total_cost(self) -> float:
        return self.shipment_cost + self.other_cost


class ErrorDetail(BaseModel):
    code: str
    message: str


class WebhookResponse(BaseModel):
    order_id: str
    total_weight_oz: float
    checked_rates: bool
    cheapest_rate: Optional[Rate] = None
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail
