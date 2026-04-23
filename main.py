import logging
import logging.config

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from config import get_settings
from core.dependencies import lifespan
from models.responses import ErrorDetail, ErrorResponse
from routers.webhooks import router as webhooks_router

settings = get_settings()

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)

app = FastAPI(
    title="ShipStation Webhook Service",
    version="1.0.0",
    description="Handles ShipStation ORDER_NOTIFY webhooks and returns cheapest UPS Ground rates.",
    lifespan=lifespan,
)
app.state.settings = settings
app.include_router(webhooks_router)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Return clean 422s for malformed incoming payloads."""
    errors = [
        f"{' → '.join(str(l) for l in e['loc'])}: {e['msg']}" for e in exc.errors()
    ]
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content=ErrorResponse(
            error=ErrorDetail(
                code="VALIDATION_ERROR",
                message="; ".join(errors),
            )
        ).model_dump(),
    )


@app.get("/health", tags=["Health"], summary="Liveness check")
async def health() -> dict:
    return {"status": "ok"}
