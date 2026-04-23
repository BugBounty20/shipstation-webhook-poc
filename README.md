# ShipStation ORDER_NOTIFY — Screening Answer

Upwork application for the ShipStation automation engine project.

## What this repo contains

| File                                                       | Purpose                                                      |
| ---------------------------------------------------------- | ------------------------------------------------------------ |
| `shipstation_screening.py`                                 | Standalone answer to the screening question — fully runnable |
| `main.py` / `routers/` / `services/` / `models/` / `core/` | Full FastAPI application (production structure)              |

---

## Screening question — quick summary

The function `handle_order_notify` in `shipstation_screening.py`:

1. Parses the `resource_url` from the ORDER_NOTIFY webhook payload to extract the order ID
2. Fetches the full order from the ShipStation REST API
3. Sums item weights — skips the rate call if total is ≤ 16 oz
4. Requests UPS Ground rates from `/rates/estimate` for the order's destination ZIP
5. Returns the cheapest rate (ship cost + other cost), or `None` if under threshold

---

## Run the POC locally

**Requirements**

```
pip install httpx python-dotenv
```

**`.env` file**

```
SHIPSTATION_API_KEY=your_api_key
UPS_CARRIER_ID=se-xxxxxxx
FROM_POSTAL_CODE=78701
```

> **Auth note:** The free-tier ShipStation account issues a single `API-Key` header (V2).
> The V1 Basic auth pattern (`base64(key:secret)`) is included in `_build_auth_header()`
> as commented code — ready to activate with production credentials on day one.

**Run**

```bash
python shipstation_screening.py
```

**Expected output**

```
PATH A — weight UNDER 16 oz threshold (no rate check)
  Total weight: 2.00 oz  (threshold: 16 oz)
  Under threshold — no rate check needed
  Result: None  ✓ (None expected)

PATH B — weight OVER 16 oz threshold (live UPS Ground rate call)
  Total weight: 20.00 oz  (threshold: 16 oz)
  HTTP Request: POST https://api.shipstation.com/v2/rates/estimate "HTTP/1.1 200 OK"
  Cheapest  service=UPS® Ground  total=$9.19

  ✓ Cheapest UPS Ground rate found:

  Service   : UPS® Ground
  Carrier   : se-5378882
  Ship cost : $9.19
  Other     : $0.00
  Total     : $9.19
```

---

## Full FastAPI application

The repo contains a production-structured FastAPI application built alongside this POC,
demonstrating how the screening function would sit inside a real service:

- `main.py` — FastAPI application entrypoint
- `routers/webhooks.py` — FastAPI route handling the ORDER_NOTIFY webhook
- `services/shipstation.py` — `ShipStationOrderRepository` (fetch & deserialise orders)
- `services/rates.py` — `ShipStationRateService` (rate estimation)
- `services/interfaces.py` — Abstract base classes / service interfaces
- `models/requests.py` and `models/responses.py` — Pydantic request and response models
- `exceptions.py` — Domain exception hierarchy mapped to HTTP/JSON response codes
- `core/` — Shared `AsyncClient` and dependency wiring used by the FastAPI app
