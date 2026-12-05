"""Pydantic schemas for TARVYOM V2 RF-FSO simulator."""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas import DataProvenance


class SimulationMode(str, Enum):
    RF_ONLY = "RF_ONLY"
    FSO_ONLY = "FSO_ONLY"
    HYBRID = "HYBRID"


LinkChoice = Literal["RF", "FSO", "NONE"]
ActiveLink = Literal["RF", "FSO"]


class SimulatorRequest(BaseModel):
    """User-provided parameters for RF-FSO link simulation."""

    mode: SimulationMode = Field(default=SimulationMode.HYBRID)

    # RF parameters
    rf_snr_db: float = Field(default=14.0, ge=-10.0, le=45.0, description="Nominal RF SNR (dB)")
    rf_attenuation_db: float = Field(default=2.0, ge=0.0, le=100.0, description="RF path/rain attenuation (dB)")
    rf_available: bool = Field(default=True, description="Whether the RF link is available")

    # FSO parameters
    fso_snr_db: float = Field(default=26.0, ge=-10.0, le=60.0, description="Nominal clear-sky FSO SNR (dB)")
    fso_atmospheric_loss_db: float = Field(default=4.0, ge=0.0, le=50.0, description="FSO atmospheric/aerosol loss (dB)")
    fso_cloud_attenuation_db: float = Field(default=3.0, ge=0.0, le=500.0, description="FSO cloud attenuation (dB)")
    fso_available: bool = Field(default=True, description="Whether the FSO link is available")

    # Adaptive switching parameters
    switching_threshold_db: float = Field(default=10.0, ge=-5.0, le=35.0, description="Minimum FSO effective SNR threshold (dB)")
    hysteresis_margin_db: float = Field(default=1.5, ge=0.0, le=15.0, description="Hysteresis margin to prevent ping-pong switching (dB)")
    min_hold_time_s: float = Field(default=5.0, ge=0.0, le=120.0, description="Minimum link hold time before switching (s)")
    current_link: ActiveLink | None = Field(default="RF", description="Currently active link prior to decision")
    hold_elapsed_s: float = Field(default=5.0, ge=0.0, le=3600.0, description="Elapsed time on current link (s)")


class LinkMetrics(BaseModel):
    """Calculated link-quality and theoretical BER metrics."""

    available: bool
    nominal_snr_db: float
    total_loss_db: float
    effective_snr_db: float
    eb_n0_db: float
    theoretical_ber: float
    theoretical_log10_ber: float
    ber_underflowed: bool


class SweepPoint(BaseModel):
    """Single point on the cloud-attenuation sensitivity sweep."""

    cloud_attenuation_db: float
    rf_effective_snr_db: float
    fso_effective_snr_db: float
    rf_log10_ber: float
    fso_log10_ber: float
    selected_link: LinkChoice


class SimulatorAssumptions(BaseModel):
    """Explicitly documented model assumptions and limitations."""

    modulation: str
    channel_model: str
    snr_to_ebn0_assumption: str
    limitations: list[str]


class SimulatorResponse(BaseModel):
    """Structured simulation output with explicit provenance."""

    provenance: DataProvenance = DataProvenance.SIMULATED
    mode: SimulationMode
    selected_link: LinkChoice
    switched: bool
    decision_reason: str
    rf: LinkMetrics
    fso: LinkMetrics
    selected_effective_snr_db: float | None
    selected_theoretical_ber: float | None
    selected_theoretical_log10_ber: float | None
    sweep: list[SweepPoint]
    assumptions: SimulatorAssumptions


class SimulatorDefaultsResponse(BaseModel):
    """Documented default parameters and equations for the simulator."""

    provenance: DataProvenance = DataProvenance.MODELLED
    defaults: SimulatorRequest
    equations: dict[str, str]
    assumptions: SimulatorAssumptions
