"""ITU-R P.618-14 statistical rain attenuation readiness & input contract.

Reference:
  Recommendation ITU-R P.618-14 (08/2023): Propagation data and prediction
  methods required for the design of Earth-space telecommunication systems.

IMPORTANT:
  Statistical Earth-space rain attenuation (A_p exceeded for p% of an average
  year) requires long-term climatological 0.01%-exceedance 1-minute rain rate
  R0.01 (mm/h) from ITU-R P.837-7 or local multi-year rain-gauge statistics.
  It MUST NOT be invented or derived from hourly reanalysis or the 7-day ERA5 pilot.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class P618StatisticalRainRequest(BaseModel):
    """Exact input contract required for ITU-R P.618-14 Section 2.2.1.1."""

    rain_rate_001_mm_h: float | None = Field(
        default=None,
        gt=0.0,
        description="Point rainfall rate exceeded for 0.01% of an average year (R0.01, mm/h, 1-min integration).",
    )
    exceedance_percent: float | None = Field(
        default=None,
        ge=0.001,
        le=5.0,
        description="Target annual exceedance percentage p (0.001% to 5%).",
    )
    frequency_ghz: float = Field(..., ge=1.0, le=55.0)
    polarization: Literal["H", "V", "C"] = "C"
    latitude_deg: float = Field(..., ge=-90.0, le=90.0)
    longitude_deg: float = Field(..., ge=-180.0, le=180.0)
    station_altitude_km: float = Field(default=0.0, ge=-0.5, le=6.0)
    elevation_deg: float = Field(..., ge=5.0, le=90.0)


class P618ReadinessResponse(BaseModel):
    recommendation: str
    status: Literal["unavailable_missing_climatology", "ready_not_yet_implemented"]
    missing_inputs: list[str]
    required_parameters: dict[str, str]
    notes: list[str]


def evaluate_p618_readiness(req: P618StatisticalRainRequest | None = None) -> P618ReadinessResponse:
    """Report ITU-R P.618-14 readiness and any missing climatological inputs."""
    missing: list[str] = []
    if req is None or req.rain_rate_001_mm_h is None:
        missing.append("rain_rate_001_mm_h (R0.01 in mm/h, 1-min integration)")
    if req is None or req.exceedance_percent is None:
        missing.append("exceedance_percent (p in 0.001%..5%)")

    return P618ReadinessResponse(
        recommendation="ITU-R P.618-14 (Section 2.2.1.1 Statistical Earth-Space Rain Attenuation)",
        status="unavailable_missing_climatology" if missing else "ready_not_yet_implemented",
        missing_inputs=missing,
        required_parameters={
            "rain_rate_001_mm_h": "R0.01 (mm/h, 1-minute integration from ITU-R P.837-7 or multi-year gauge)",
            "exceedance_percent": "p (% of average year, 0.001% to 5%)",
            "frequency_ghz": "Carrier frequency (GHz, 1 to 55 GHz)",
            "polarization": "H, V, or C (for P.838-3 k and alpha)",
            "latitude_deg": "Earth-station latitude (deg, for P.839-4 rain height h_R and exceedance scaling)",
            "longitude_deg": "Earth-station longitude (deg, for P.837-7 / P.839-4 spatial lookup)",
            "station_altitude_km": "Earth-station height above mean sea level h_s (km)",
            "elevation_deg": "Slant-path elevation angle theta (deg, 5 to 90)",
        },
        notes=[
            "Statistical P.618-14 exceedance attenuation is NOT derived from hourly NASA POWER or 7-day ERA5 pilot samples.",
            "R0.01 is never invented or defaulted when climatological data is absent.",
            "Instantaneous weather-driven rain attenuation in TARVYOM V2 uses ITU-R P.838-3 + geometric slant path and is labelled separately.",
        ],
    )
