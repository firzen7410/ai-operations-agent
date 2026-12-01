from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import APIRouter, Depends, FastAPI, Request, status
from fastapi.responses import JSONResponse

from backend.app.api.agent import router as agent_router
from backend.app.api.analytics import router as analytics_router
from backend.app.api.anomalies import router as anomalies_router
from backend.app.api.auth import require_admin, router as auth_router
from backend.app.api.checkout import router as checkout_router
from backend.app.api.forecasts import router as forecasts_router
from backend.app.api.orders import router as orders_router
from backend.app.api.product_images import admin_router as product_images_router
from backend.app.api.products import categories_router, router as products_router
from backend.app.api.reports import router as reports_router
from backend.app.api.sales import router as sales_router
from backend.app.api.shop import router as shop_router
from backend.app.config import Settings
from backend.app.db import build_engine
from backend.app.services.errors import ConflictError, NotFoundError
from backend.app.services.product_publication import ImageStorageError


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = Settings()
    engine = build_engine(settings.database_url)
    app.state.db_engine = engine
    app.state.settings = settings
    try:
        with httpx.Client() as llm_client:
            app.state.llm_client = llm_client
            yield
    finally:
        engine.dispose()


app = FastAPI(title="Daigou-desk", lifespan=lifespan)
admin_router = APIRouter(dependencies=[Depends(require_admin)])
admin_router.include_router(products_router)
admin_router.include_router(categories_router)
admin_router.include_router(product_images_router)
admin_router.include_router(orders_router)
admin_router.include_router(sales_router)
admin_router.include_router(agent_router)
admin_router.include_router(analytics_router)
admin_router.include_router(anomalies_router)
admin_router.include_router(forecasts_router)
admin_router.include_router(reports_router)
app.include_router(admin_router)
app.include_router(auth_router)
app.include_router(shop_router)
app.include_router(checkout_router)


@app.exception_handler(NotFoundError)
def handle_not_found(_request: Request, exc: NotFoundError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)})


@app.exception_handler(ConflictError)
def handle_conflict(_request: Request, exc: ConflictError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": str(exc)})


@app.exception_handler(ImageStorageError)
def handle_image_storage_error(_request: Request, exc: ImageStorageError) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, content={"detail": str(exc)})


@app.get("/health", tags=["System"])
def health() -> dict[str, str]:
    return {"status": "ok"}
