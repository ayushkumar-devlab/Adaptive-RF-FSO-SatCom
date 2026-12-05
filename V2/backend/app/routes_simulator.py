"""Versioned FastAPI routes for TARVYOM V2 simulator."""

from __future__ import annotations

from fastapi import APIRouter

from app.simulator import get_simulator_defaults, simulate_link
from app.simulator_schemas import (
    SimulatorDefaultsResponse,
    SimulatorRequest,
    SimulatorResponse,
)

router = APIRouter(prefix="/api/v2/simulator", tags=["Simulator"])


@router.get("/defaults", response_model=SimulatorDefaultsResponse)
def read_simulator_defaults() -> SimulatorDefaultsResponse:
    """Return documented default simulator parameters, equations, and assumptions."""
    return get_simulator_defaults()


@router.post("/simulate", response_model=SimulatorResponse)
def run_simulation(payload: SimulatorRequest) -> SimulatorResponse:
    """Evaluate RF/FSO effective link quality, theoretical BER, and switching decision."""
    return simulate_link(payload)
