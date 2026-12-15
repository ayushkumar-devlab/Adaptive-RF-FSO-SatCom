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


class DatasetReadinessResponse(BaseModel):
    """Lightweight local ERA5 dataset readiness summary."""

    manifest_accessible: bool = Field(..., description="Whether the local ERA5 retrieval manifest is readable.")
    validated_months: int = Field(..., ge=0, description="Number of completed ERA5 months present on disk.")
    available_hourly_records: int | None = Field(
        None,
        ge=0,
        description="Total hourly records reported by the manifest for available months, or null if unavailable.",
    )
    first_timestamp_utc: str | None = Field(None, description="Earliest available UTC timestamp.")
    last_timestamp_utc: str | None = Field(None, description="Latest available UTC timestamp.")
    readiness_status: str = Field(
        ...,
        description="Overall dataset readiness: ready, empty, degraded, unavailable, or error.",
    )


class HealthResponse(BaseModel):
    """Health check response schema."""

    status: str = Field(..., description="Service health status.")
    service: str = Field(..., description="Service identifier.")
    version: str = Field(..., description="API semantic version.")
    environment: str = Field(..., description="Deployment environment.")
    dataset_readiness: DatasetReadinessResponse = Field(
        ..., description="Local ERA5 dataset availability summary."
    )


class PlatformMetaResponse(BaseModel):
    """Platform metadata and scientific integrity contract."""

    product: str
    tagline: str
    version: str
    modes: list[str]
    provenance_categories: list[DataProvenance]
    planned_integrations: list[str]
