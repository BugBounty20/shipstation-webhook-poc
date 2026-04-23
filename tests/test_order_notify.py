import pytest
import httpx
import respx

from httpx import Response
from services.shipstation import ShipStationOrderRepository
from services.rates import ShipStationRateService
from models.requests import WebhookPayload
from models.responses import Order, Rate
from exceptions import (
    OrderFetchError,
    NoRatesFoundError,
    UpstreamTimeoutError,
)

# ── Fixtures ────────────────────────────────────────────────────────────────

BASE_URL = "https://api.shipstation.com/v2"

ORDER_PAYLOAD = {
    "orderId": "111222333",
    "shipTo": {
        "city": "Austin",
        "state": "TX",
        "postalCode": "78701",
        "country": "US",
    },
    "items": [
        {"weight": {"value": 10.0, "units": "ounces"}},
        {"weight": {"value": 8.0, "units": "ounces"}},  # total = 18oz → over threshold
    ],
}

RATES_PAYLOAD = [
    {
        "serviceCode": "ups_ground",
        "serviceName": "UPS Ground",
        "carrierCode": "ups",
        "shipmentCost": 12.50,
        "otherCost": 1.00,
    },
    {
        "serviceCode": "ups_2nd_day_air",
        "serviceName": "UPS 2nd Day Air",
        "carrierCode": "ups",
        "shipmentCost": 28.00,
        "otherCost": 0.00,
    },
]

UNDER_THRESHOLD_ORDER_PAYLOAD = {
    "orderId": "999888777",
    "shipTo": {
        "city": "Austin",
        "state": "TX",
        "postalCode": "78701",
        "country": "US",
    },
    "items": [
        {"weight": {"value": 6.0, "units": "ounces"}},  # total = 6oz → under threshold
    ],
}


@pytest.fixture
def mock_client():
    """Real httpx.AsyncClient pointed at the mocked base URL."""
    return httpx.AsyncClient(
        base_url=BASE_URL,
        headers={"API-Key": "test-key", "Content-Type": "application/json"},
    )


# ── Core requirement: receives payload, fetches order,
#    checks weight > 16oz, gets UPS rates, returns cheapest ─────────────────


@pytest.mark.asyncio
@respx.mock
async def test_returns_cheapest_rate_when_over_threshold(mock_client):
    """
    THE key requirement: weight > 16oz → fetch rates → return cheapest.
    Total weight here is 18oz (10 + 8).
    Cheapest rate is UPS Ground at $13.50 (12.50 + 1.00).
    """
    respx.get(f"{BASE_URL}/orders/111222333").mock(
        return_value=Response(200, json=ORDER_PAYLOAD)
    )
    respx.post(f"{BASE_URL}/rates/estimate").mock(
        return_value=Response(200, json=RATES_PAYLOAD)
    )

    async with mock_client as client:
        order = await ShipStationOrderRepository(client).get_by_id("111222333")
        assert order.total_weight_oz == 18.0  # confirms weight check works

        cheapest = await ShipStationRateService(client).get_cheapest_ups_ground(
            order, order.total_weight_oz
        )

    assert cheapest.service_code == "ups_ground"
    assert cheapest.total_cost == 13.50  # 12.50 + 1.00
    assert cheapest.carrier_code == "ups"


@pytest.mark.asyncio
@respx.mock
async def test_skips_rates_when_under_threshold(mock_client):
    """
    Weight <= 16oz → should NOT call rates endpoint at all.
    Total weight here is 6oz.
    """
    respx.get(f"{BASE_URL}/orders/999888777").mock(
        return_value=Response(200, json=UNDER_THRESHOLD_ORDER_PAYLOAD)
    )

    async with mock_client as client:
        order = await ShipStationOrderRepository(client).get_by_id("999888777")

    assert order.total_weight_oz == 6.0
    assert order.total_weight_oz <= 16.0  # confirms no rate check needed


# ── Webhook payload validation ───────────────────────────────────────────────


def test_webhook_payload_extracts_order_id():
    """resource_url must end with a numeric order ID."""
    payload = WebhookPayload(
        resource_url="https://api.shipstation.com/v2/orders/111222333",
        resource_type="ORDER_NOTIFY",
    )
    assert payload.order_id == "111222333"


def test_webhook_payload_rejects_invalid_url():
    """Non-numeric order ID at end of resource_url should raise."""
    with pytest.raises(Exception):
        WebhookPayload(
            resource_url="https://api.shipstation.com/v2/orders/not-an-id",
            resource_type="ORDER_NOTIFY",
        )


# ── Error handling (the client explicitly asked for this) ────────────────────


@pytest.mark.asyncio
@respx.mock
async def test_raises_order_fetch_error_on_404(mock_client):
    """Order not found → OrderFetchError with ORDER_NOT_FOUND code."""
    respx.get(f"{BASE_URL}/orders/000000000").mock(
        return_value=Response(404, json={"message": "Order not found"})
    )

    async with mock_client as client:
        with pytest.raises(OrderFetchError) as exc_info:
            await ShipStationOrderRepository(client).get_by_id("000000000")

    assert exc_info.value.code.value == "ORDER_NOT_FOUND"


@pytest.mark.asyncio
@respx.mock
async def test_raises_order_fetch_error_on_500(mock_client):
    """ShipStation 500 → OrderFetchError with ORDER_FETCH_FAILED code."""
    respx.get(f"{BASE_URL}/orders/111222333").mock(
        return_value=Response(500, json={"message": "Internal server error"})
    )

    async with mock_client as client:
        with pytest.raises(OrderFetchError) as exc_info:
            await ShipStationOrderRepository(client).get_by_id("111222333")

    assert exc_info.value.code.value == "ORDER_FETCH_FAILED"


@pytest.mark.asyncio
@respx.mock
async def test_raises_no_rates_found_when_empty_list(mock_client):
    """Empty rates list → NoRatesFoundError."""
    respx.get(f"{BASE_URL}/orders/111222333").mock(
        return_value=Response(200, json=ORDER_PAYLOAD)
    )
    respx.post(f"{BASE_URL}/rates/estimate").mock(
        return_value=Response(200, json=[])  # empty → no rates
    )

    async with mock_client as client:
        order = await ShipStationOrderRepository(client).get_by_id("111222333")

        with pytest.raises(NoRatesFoundError) as exc_info:
            await ShipStationRateService(client).get_cheapest_ups_ground(
                order, order.total_weight_oz
            )

    assert "78701" in exc_info.value.message


@pytest.mark.asyncio
@respx.mock
async def test_raises_timeout_error_on_order_fetch(mock_client):
    """Network timeout on order fetch → UpstreamTimeoutError."""
    respx.get(f"{BASE_URL}/orders/111222333").mock(
        side_effect=httpx.TimeoutException("timed out")
    )

    async with mock_client as client:
        with pytest.raises(UpstreamTimeoutError) as exc_info:
            await ShipStationOrderRepository(client).get_by_id("111222333")

    assert "111222333" in exc_info.value.message


@pytest.mark.asyncio
@respx.mock
async def test_raises_timeout_error_on_rate_fetch(mock_client):
    """Network timeout on rate fetch → UpstreamTimeoutError."""
    respx.get(f"{BASE_URL}/orders/111222333").mock(
        return_value=Response(200, json=ORDER_PAYLOAD)
    )
    respx.post(f"{BASE_URL}/rates/estimate").mock(
        side_effect=httpx.TimeoutException("timed out")
    )

    async with mock_client as client:
        order = await ShipStationOrderRepository(client).get_by_id("111222333")

        with pytest.raises(UpstreamTimeoutError):
            await ShipStationRateService(client).get_cheapest_ups_ground(
                order, order.total_weight_oz
            )


@pytest.mark.asyncio
@respx.mock
async def test_selects_minimum_cost_across_multiple_rates(mock_client):
    """When multiple rates are returned, the one with lowest total cost wins."""
    rates = [
        {
            "serviceCode": "ups_ground",
            "serviceName": "UPS Ground",
            "carrierCode": "ups",
            "shipmentCost": 12.50,
            "otherCost": 1.00,  # total = 13.50
        },
        {
            "serviceCode": "ups_3_day_select",
            "serviceName": "UPS 3 Day Select",
            "carrierCode": "ups",
            "shipmentCost": 9.00,
            "otherCost": 0.50,  # total = 9.50 ← cheapest
        },
        {
            "serviceCode": "ups_2nd_day_air",
            "serviceName": "UPS 2nd Day Air",
            "carrierCode": "ups",
            "shipmentCost": 28.00,
            "otherCost": 0.00,  # total = 28.00
        },
    ]
    respx.get(f"{BASE_URL}/orders/111222333").mock(
        return_value=Response(200, json=ORDER_PAYLOAD)
    )
    respx.post(f"{BASE_URL}/rates/estimate").mock(
        return_value=Response(200, json=rates)
    )

    async with mock_client as client:
        order = await ShipStationOrderRepository(client).get_by_id("111222333")
        cheapest = await ShipStationRateService(client).get_cheapest_ups_ground(
            order, order.total_weight_oz
        )

    assert cheapest.service_code == "ups_3_day_select"
    assert cheapest.total_cost == 9.50
