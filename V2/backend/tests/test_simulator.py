"""Unit and route tests for TARVYOM V2 RF-FSO simulator."""

from __future__ import annotations

import math
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app  # noqa: E402
from app.routes_simulator import read_simulator_defaults, run_simulation  # noqa: E402
from app.schemas import DataProvenance  # noqa: E402
from app.simulator import compute_bpsk_awgn_ber, simulate_link  # noqa: E402
from app.simulator_schemas import SimulationMode, SimulatorRequest  # noqa: E402


def test_effective_snr_and_bpsk_ber_equations() -> None:
    req = SimulatorRequest(
        mode=SimulationMode.HYBRID,
        rf_snr_db=12.0,
        rf_attenuation_db=2.0,
        fso_snr_db=25.0,
        fso_atmospheric_loss_db=3.0,
        fso_cloud_attenuation_db=2.0,
    )
    res = simulate_link(req)
    assert res.provenance == DataProvenance.SIMULATED
    assert res.rf.effective_snr_db == pytest.approx(10.0)
    assert res.fso.effective_snr_db == pytest.approx(20.0)
    # 10 dB BPSK over AWGN theoretical BER ~ 3.8721e-6
    ber_10, log10_10, underflowed = compute_bpsk_awgn_ber(10.0)
    assert not underflowed
    assert ber_10 == pytest.approx(3.872108e-6, rel=1e-4)
    assert log10_10 == pytest.approx(math.log10(ber_10), abs=1e-6)


def test_rf_only_and_fso_only_modes() -> None:
    rf_only = simulate_link(
        SimulatorRequest(
            mode=SimulationMode.RF_ONLY,
            rf_snr_db=10.0,
            rf_attenuation_db=1.0,
            fso_snr_db=40.0,
            fso_atmospheric_loss_db=1.0,
            fso_cloud_attenuation_db=1.0,
        )
    )
    assert rf_only.selected_link == "RF"

    fso_only = simulate_link(
        SimulatorRequest(
            mode=SimulationMode.FSO_ONLY,
            rf_snr_db=30.0,
            rf_attenuation_db=0.0,
            fso_snr_db=12.0,
            fso_atmospheric_loss_db=4.0,
            fso_cloud_attenuation_db=4.0,
        )
    )
    assert fso_only.selected_link == "FSO"


def test_hybrid_hysteresis_prevents_ping_pong() -> None:
    # RF eff = 12 dB; FSO eff = 13 dB; threshold = 10 dB; hysteresis = 2 dB
    # Currently on RF: FSO must exceed RF + 2 dB (14 dB) to switch, so 13 dB holds RF.
    hold_rf = simulate_link(
        SimulatorRequest(
            mode=SimulationMode.HYBRID,
            rf_snr_db=14.0,
            rf_attenuation_db=2.0,
            fso_snr_db=18.0,
            fso_atmospheric_loss_db=3.0,
            fso_cloud_attenuation_db=2.0,
            switching_threshold_db=10.0,
            hysteresis_margin_db=2.0,
            current_link="RF",
            hold_elapsed_s=10.0,
            min_hold_time_s=5.0,
        )
    )
    assert hold_rf.selected_link == "RF"
    assert not hold_rf.switched

    # Same SNRs but currently on FSO: FSO stays above RF - 2 dB (10 dB) and threshold - 2 dB (8 dB)
    hold_fso = simulate_link(
        SimulatorRequest(
            mode=SimulationMode.HYBRID,
            rf_snr_db=14.0,
            rf_attenuation_db=2.0,
            fso_snr_db=18.0,
            fso_atmospheric_loss_db=3.0,
            fso_cloud_attenuation_db=2.0,
            switching_threshold_db=10.0,
            hysteresis_margin_db=2.0,
            current_link="FSO",
            hold_elapsed_s=10.0,
            min_hold_time_s=5.0,
        )
    )
    assert hold_fso.selected_link == "FSO"
    assert not hold_fso.switched


def test_min_hold_time_prevents_early_switch() -> None:
    res = simulate_link(
        SimulatorRequest(
            mode=SimulationMode.HYBRID,
            rf_snr_db=10.0,
            rf_attenuation_db=2.0,
            fso_snr_db=30.0,
            fso_atmospheric_loss_db=2.0,
            fso_cloud_attenuation_db=2.0,
            current_link="RF",
            min_hold_time_s=10.0,
            hold_elapsed_s=3.0,
        )
    )
    assert res.selected_link == "RF"
    assert not res.switched
    assert "minimum hold time" in res.decision_reason.lower()


def test_unavailable_link_handling() -> None:
    fso_down = simulate_link(
        SimulatorRequest(mode=SimulationMode.HYBRID, rf_available=True, fso_available=False)
    )
    assert fso_down.selected_link == "RF"

    rf_down = simulate_link(
        SimulatorRequest(mode=SimulationMode.HYBRID, rf_available=False, fso_available=True)
    )
    assert rf_down.selected_link == "FSO"

    both_down = simulate_link(
        SimulatorRequest(mode=SimulationMode.HYBRID, rf_available=False, fso_available=False)
    )
    assert both_down.selected_link == "NONE"
    assert both_down.selected_effective_snr_db is None
    assert both_down.selected_theoretical_ber is None

    fso_only_down = simulate_link(
        SimulatorRequest(mode=SimulationMode.FSO_ONLY, fso_available=False, rf_available=True)
    )
    assert fso_only_down.selected_link == "NONE"


def test_invalid_inputs_rejected_by_pydantic() -> None:
    with pytest.raises(ValidationError):
        SimulatorRequest(rf_attenuation_db=-1.0)
    with pytest.raises(ValidationError):
        SimulatorRequest(fso_cloud_attenuation_db=600.0)


def test_simulator_routes_and_defaults() -> None:
    paths = {route.path for route in app.routes}
    assert "/api/v2/simulator/defaults" in paths
    assert "/api/v2/simulator/simulate" in paths

    defaults_resp = read_simulator_defaults()
    assert defaults_resp.provenance == DataProvenance.MODELLED
    assert "theoretical_ber" in defaults_resp.equations

    sim_resp = run_simulation(SimulatorRequest())
    assert len(sim_resp.sweep) == 26
