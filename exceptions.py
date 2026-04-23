from enum import Enum


class ErrorCode(str, Enum):
    ORDER_NOT_FOUND = "ORDER_NOT_FOUND"
    ORDER_FETCH_FAILED = "ORDER_FETCH_FAILED"
    RATE_FETCH_FAILED = "RATE_FETCH_FAILED"
    NO_RATES_FOUND = "NO_RATES_FOUND"
    UPSTREAM_TIMEOUT = "UPSTREAM_TIMEOUT"
    UPSTREAM_UNAVAILABLE = "UPSTREAM_UNAVAILABLE"


class ShipStationError(Exception):
    """Base exception for all ShipStation errors."""

    def __init__(self, message: str, code: ErrorCode):
        self.message = message
        self.code = code
        super().__init__(message)


class OrderFetchError(ShipStationError):
    def __init__(self, order_id: str, status_code: int):
        code = (
            ErrorCode.ORDER_NOT_FOUND
            if status_code == 404
            else ErrorCode.ORDER_FETCH_FAILED
        )
        super().__init__(
            message=f"Failed to fetch order '{order_id}' — HTTP {status_code}",
            code=code,
        )


class RateFetchError(ShipStationError):
    def __init__(self, detail: str):
        super().__init__(
            message=f"Rate fetch failed: {detail}",
            code=ErrorCode.RATE_FETCH_FAILED,
        )


class NoRatesFoundError(ShipStationError):
    def __init__(self, zip_code: str, weight_oz: float):
        super().__init__(
            message=f"No UPS Ground rates for ZIP '{zip_code}' at {weight_oz:.1f} oz",
            code=ErrorCode.NO_RATES_FOUND,
        )


class UpstreamTimeoutError(ShipStationError):
    def __init__(self, operation: str):
        super().__init__(
            message=f"ShipStation timed out during: {operation}",
            code=ErrorCode.UPSTREAM_TIMEOUT,
        )


class UpstreamUnavailableError(ShipStationError):
    def __init__(self, operation: str):
        super().__init__(
            message=f"ShipStation unreachable during: {operation}",
            code=ErrorCode.UPSTREAM_UNAVAILABLE,
        )
