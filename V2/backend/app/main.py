"""TARVYOM Version 2 FastAPI application."""

from __future__ import annotations

from dataclasses import asdict
import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.routes_simulator import router as simulator_router
from app.routes_weather import router as weather_router
from app.schemas import DataProvenance, DatasetReadinessResponse, HealthResponse, PlatformMetaResponse
from app.weather.era5_dataset_loader import get_era5_dataset_readiness

ENVIRONMENT = os.getenv("ENVIRONMENT", "development").strip().lower()
IS_PRODUCTION = ENVIRONMENT == "production"

app = FastAPI(
    title="TARVYOM V2 API",
    description="Independent Version 2 backend for adaptive RF-FSO satellite communication.",
    version="2.0.0-alpha.1",
    docs_url=None if IS_PRODUCTION else "/docs",
    redoc_url=None if IS_PRODUCTION else "/redoc",
    openapi_url=None if IS_PRODUCTION else "/openapi.json",
)

_default_origins = [
    "http://localhost:5174",
    "http://127.0.0.1:5174",
]
_env_origins = [
    origin.strip()
    for origin in os.getenv("ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
]
allowed_origins = list(dict.fromkeys([*_default_origins, *_env_origins]))

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)

app.include_router(simulator_router)
app.include_router(weather_router)


@app.get("/health", response_model=HealthResponse, tags=["System"])
def health_check() -> HealthResponse:
    """Return service health status and local ERA5 dataset readiness."""
    readiness = get_era5_dataset_readiness()
    return HealthResponse(
        status="ok",
        service="tarvyom-v2-api",
        version=app.version,
        environment=ENVIRONMENT,
        dataset_readiness=DatasetReadinessResponse(**asdict(readiness)),
    )


@app.get("/api/v2/meta", response_model=PlatformMetaResponse, tags=["System"])
def platform_meta() -> PlatformMetaResponse:
    """Return TARVYOM V2 product metadata and provenance taxonomy."""
    return PlatformMetaResponse(
        product="TARVYOM",
        tagline="Intelligent Links. Beyond Limits.",
        version=app.version,
        modes=["Explorer Mode", "Research Mode"],
        provenance_categories=list(DataProvenance),
        planned_integrations=[
            "ERA5 reanalysis",
            "NASA POWER meteorological data",
            "NASA MODIS cloud products",
            "ITU-R propagation models",
        ],
    )
