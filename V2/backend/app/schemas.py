"""Pydantic schemas and provenance definitions for TARVYOM V2."""

from enum import Enum
from pydantic import BaseModel, Field


class DataProvenance(str, Enum):
    """Explicit scientific provenance categories for all V2 outputs."""

    OBSERVED = "Observed"
    REANALYSIS = "Reanalysis"
    SATELLITE_DERIVED = "Satellite-derived"
    MODELLED = "Modelled"
    SIMULATED = "Simulated"
    FORECAST = "Forecast"


class HealthResponse(BaseModel):
    """Health check response schema."""

    status: str = Field(..., description="Service health status.")
    service: str = Field(..., description="Service identifier.")
    version: str = Field(..., description="API semantic version.")
    environment: str = Field(..., description="Deployment environment.")


class PlatformMetaResponse(BaseModel):
    """Platform metadata and scientific integrity contract."""

    product: str
    tagline: str
    version: str
    modes: list[str]
    provenance_categories: list[DataProvenance]
    planned_integrations: list[str]
