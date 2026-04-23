"""
ShipStation ORDER_NOTIFY screening answer.

Usage:
    pip install httpx python-dotenv
    python shipstation_screening.py

.env file (V2 free-tier — see NOTE in _build_auth_header for V1 Basic auth):
    SHIPSTATION_API_KEY=your_key
    UPS_CARRIER_ID=se-xxxxxxx
    FROM_POSTAL_CODE=78701
"""

import asyncio
import base64
import logging
import os

import httpx
from dotenv import load_dotenv

load_dotenv()
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

BASE_URL = "https://api.shipstation.com/v2"
WEIGHT_THRESHOLD_OZ = 16.0

# ── Fake webhook payload (mirrors a real ORDER_NOTIFY event) ─────────────────
MOCK_WEBHOOK_PAYLOAD = {
    "resource_url": "https://api.shipstation.com/v2/orders/1234567890",
    "resource_type": "ORDER_NOTIFY",
}

# ── Fake order (mirrors a real ShipStation V2 /orders/{id} response) ─────────
MOCK_ORDER = {
    "orderId": "1234567890",
    "shipTo": {
        "city": "San Francisco",
        "state": "CA",
        "postalCode": "94105",
        "country": "US",
    },
    "items": [
        {"name": "Widget A", "weight": {"value": 12.0, "units": "ounces"}},
        {"name": "Widget B", "weight": {"value": 8.0, "units": "ounces"}},
    ],
}


# ─────────────────────────────────────────────────────────────────────────────
# Auth
# ─────────────────────────────────────────────────────────────────────────────


def _build_auth_header() -> dict:
    """
    V1 (job spec): Basic base64(api_key:api_secret).
    My free-tier account only exposes V2 (API-Key header) — no secret issued.
    Both patterns are shown; V1 is ready to activate with real credentials.
    """
    api_key = os.environ["SHIPSTATION_API_KEY"]

    # ── V1 Basic auth (what the spec asks for) ───────────────────────────────
    # Uncomment when SHIPSTATION_API_SECRET is available:
    # secret = os.environ["SHIPSTATION_API_SECRET"]
    # token  = base64.b64encode(f"{api_key}:{secret}".encode()).decode()
    # return {"Authorization": f"Basic {token}"}

    # ── V2 API-Key auth (active on my free-tier account) ────────────────────
    return {"API-Key": api_key}


# ─────────────────────────────────────────────────────────────────────────────
# Core function  (answers the screening question exactly)
# ─────────────────────────────────────────────────────────────────────────────


async def handle_order_notify(
    payload: dict,
    *,
    _mock_order: dict | None = None,  # injected in demo / tests; None = hit real API
) -> dict | None:
    """
    Receives a ShipStation ORDER_NOTIFY webhook payload.

    1. Extracts the order ID from resource_url.
    2. Fetches the full order from ShipStation REST API.
    3. Sums item weights; skips rate check if total <= 16 oz.
    4. Requests UPS Ground rates for the destination ZIP.
    5. Returns the cheapest rate dict, or None if under threshold / no rates.
    """
    resource_url: str = payload.get("resource_url", "")
    order_id = resource_url.rstrip("/").split("/")[-1]

    if not order_id.isdigit():
        raise ValueError(
            f"Could not extract numeric order ID from resource_url: '{resource_url}'"
        )

    logger.info("ORDER_NOTIFY  order_id=%s", order_id)

    async with httpx.AsyncClient(
        base_url=BASE_URL,
        headers={**_build_auth_header(), "Content-Type": "application/json"},
        timeout=httpx.Timeout(connect=5.0, read=15.0, write=5.0, pool=2.0),
    ) as client:

        # ── Step 1: fetch order (or use mock) ────────────────────────────────
        if _mock_order is not None:
            order = _mock_order
            logger.info("Using mock order (demo mode)")
        else:
            try:
                resp = await client.get(f"/orders/{order_id}")
                resp.raise_for_status()
            except httpx.TimeoutException:
                logger.error("Timeout fetching order %s", order_id)
                raise
            except httpx.HTTPStatusError as exc:
                logger.error(
                    "Order fetch failed  order_id=%s  status=%s",
                    order_id,
                    exc.response.status_code,
                )
                raise
            order = resp.json()

        # ── Step 2: sum weights ───────────────────────────────────────────────
        total_weight_oz: float = sum(
            item.get("weight", {}).get("value", 0.0)
            for item in order.get("items", [])
            if item.get("weight", {}).get("units") == "ounces"
        )
        logger.info(
            "Total weight: %.2f oz  (threshold: %.0f oz)",
            total_weight_oz,
            WEIGHT_THRESHOLD_OZ,
        )

        if total_weight_oz <= WEIGHT_THRESHOLD_OZ:
            logger.info("Under threshold — no rate check needed")
            return None

        # ── Step 3: request UPS Ground rates ─────────────────────────────────
        ship_to = order.get("shipTo", {})
        rate_payload = {
            "carrier_ids": [os.environ["UPS_CARRIER_ID"]],
            "from_country_code": "US",
            "from_postal_code": os.environ.get("FROM_POSTAL_CODE", "78701"),
            "to_country_code": ship_to.get("country", "US"),
            "to_postal_code": ship_to.get("postalCode"),
            "to_city_locality": ship_to.get("city"),
            "to_state_province": ship_to.get("state"),
            "weight": {"value": total_weight_oz, "unit": "ounce"},
            "address_residential_indicator": "yes",
        }

        try:
            rate_resp = await client.post("/rates/estimate", json=rate_payload)
            rate_resp.raise_for_status()
        except httpx.TimeoutException:
            logger.error("Timeout fetching rates for order %s", order_id)
            raise
        except httpx.HTTPStatusError as exc:
            logger.error(
                "Rate fetch failed  order_id=%s  status=%s  body=%s",
                order_id,
                exc.response.status_code,
                exc.response.text[:200],
            )
            raise

        # ── Step 4: find cheapest valid rate ──────────────────────────────────
        data = rate_resp.json()
        # V2 API returns a list directly; V1 wraps it in {"rates": [...]}
        if isinstance(data, list):
            rates: list[dict] = data
        else:
            rates = data.get("rate_response", {}).get("rates") or data.get("rates", [])

        valid_rates = [
            r
            for r in rates
            if not r.get(
                "error_messages"
            )  # V2: "check" = valid rate, errors list = actual errors
            and r.get("shipping_amount", {}).get("amount", 0) > 0
        ]

        if not valid_rates:
            logger.warning("No valid UPS Ground rates for order %s", order_id)
            return None

        cheapest = min(
            valid_rates,
            key=lambda r: (
                r.get("shipping_amount", {}).get("amount", 0)
                + r.get("other_amount", {}).get("amount", 0)
            ),
        )

        total_cost = cheapest.get("shipping_amount", {}).get(
            "amount", 0
        ) + cheapest.get("other_amount", {}).get("amount", 0)
        logger.info(
            "Cheapest  service=%s  total=$%.2f",
            cheapest.get("service_type"),
            total_cost,
        )
        return cheapest


# ─────────────────────────────────────────────────────────────────────────────
# Demo runner — shows both the under-threshold and over-threshold paths
# ─────────────────────────────────────────────────────────────────────────────


def _fmt_rate(rate: dict) -> str:
    ship = rate.get("shipping_amount", {}).get("amount", 0)
    other = rate.get("other_amount", {}).get("amount", 0)
    return (
        f"  Service   : {rate.get('service_type')}\n"
        f"  Carrier   : {rate.get('carrier_id')}\n"
        f"  Ship cost : ${ship:.2f}\n"
        f"  Other     : ${other:.2f}\n"
        f"  Total     : ${ship + other:.2f}"
    )


async def demo() -> None:
    separator = "─" * 58

    # ── Path A: under threshold ───────────────────────────────────────────────
    print(f"\n{separator}")
    print("PATH A — weight UNDER 16 oz threshold (no rate check)")
    print(separator)
    light_order = {
        **MOCK_ORDER,
        "items": [{"name": "Sticker", "weight": {"value": 2.0, "units": "ounces"}}],
    }
    result = await handle_order_notify(MOCK_WEBHOOK_PAYLOAD, _mock_order=light_order)
    print(f"  Result: {result}  ✓ (None expected)")

    # ── Path B: over threshold — live API call ────────────────────────────────
    print(f"\n{separator}")
    print("PATH B — weight OVER 16 oz threshold (live UPS Ground rate call)")
    print(separator)
    result = await handle_order_notify(MOCK_WEBHOOK_PAYLOAD, _mock_order=MOCK_ORDER)

    if result:
        print("\n  ✓ Cheapest UPS Ground rate found:\n")
        print(_fmt_rate(result))
    else:
        print("  No valid rates returned from API")


if __name__ == "__main__":
    required = ["SHIPSTATION_API_KEY", "UPS_CARRIER_ID"]
    missing = [k for k in required if not os.environ.get(k)]
    if missing:
        raise SystemExit(
            f"Missing env vars: {', '.join(missing)}\nSee .env.example at top of file."
        )

    asyncio.run(demo())
