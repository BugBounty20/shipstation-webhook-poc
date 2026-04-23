import httpx
from config import Settings


def build_client(settings: Settings) -> httpx.AsyncClient:
    """
    Factory that creates a single shared AsyncClient.
    V2 auth uses a plain API-Key header — no Basic auth, no secret.
    """
    return httpx.AsyncClient(
        base_url=settings.shipstation_base_url,
        headers={
            "API-Key": settings.shipstation_api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        timeout=httpx.Timeout(
            connect=5.0,
            read=settings.http_timeout_seconds,
            write=5.0,
            pool=2.0,
        ),
        limits=httpx.Limits(
            max_connections=settings.http_max_connections,
            max_keepalive_connections=10,
        ),
        follow_redirects=True,
    )
