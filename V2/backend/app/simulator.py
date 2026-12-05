"""RF-FSO hybrid link calculation engine for TARVYOM V2.

All BER values are theoretical coherent BPSK over an AWGN-equivalent channel
under the explicit assumption that uncoded bit rate equals symbol rate (Rb = Rs)
and noise bandwidth equals symbol rate, so Eb/N0 = SNR_linear.
These are simulated/modelled outputs, never measured satellite link performance.
"""

from __future__ import annotations

import math

from scipy.special import erfc, log_ndtr

from app.schemas import DataProvenance
from app.simulator_schemas import (
    LinkChoice,
    LinkMetrics,
    SimulationMode,
    SimulatorAssumptions,
    SimulatorDefaultsResponse,
    SimulatorRequest,
    SimulatorResponse,
    SweepPoint,
)

DEFAULT_ASSUMPTIONS = SimulatorAssumptions(
    modulation="Coherent BPSK (uncoded, 1 bit/symbol)",
    channel_model="AWGN-equivalent channel (theoretical BER)",
    snr_to_ebn0_assumption="Assumes Rb = Rs and noise bandwidth Bn = Rs, so Eb/N0 (dB) = Effective SNR (dB).",
    limitations=[
        "Theoretical BPSK/AWGN BER is a simplified analytical model, not measured hardware BER.",
        "Attenuation values are user-supplied or modelled inputs, not real-time meteorological observations.",
        "Turbulence fading, pointing jitter, and forward error correction (FEC) coding gain are not included.",
    ],
)

SIMULATOR_EQUATIONS = {
    "rf_effective_snr_db": "SNR_RF_eff (dB) = SNR_RF (dB) - A_RF (dB)",
    "fso_effective_snr_db": "SNR_FSO_eff (dB) = SNR_FSO (dB) - A_atm (dB) - A_cloud (dB)",
    "theoretical_ber": "BER = 0.5 * erfc(sqrt(10^(SNR_eff_dB / 10)))",
    "log10_ber": "log10(BER) computed via scipy.special.log_ndtr(-sqrt(2 * gamma)) / ln(10) to avoid IEEE-754 underflow",
}


def compute_bpsk_awgn_ber(snr_db: float) -> tuple[float, float, bool]:
    """Return (theoretical_ber, log10_ber, underflowed) for coherent BPSK over AWGN."""
    gamma = 10.0 ** (snr_db / 10.0)
    z = -math.sqrt(2.0 * gamma)
    log10_ber = float(log_ndtr(z) / math.log(10.0))
    raw_ber = float(0.5 * erfc(math.sqrt(gamma)))
    underflowed = raw_ber == 0.0
    return raw_ber, log10_ber, underflowed


def _evaluate_link(available: bool, nominal_snr_db: float, total_loss_db: float) -> LinkMetrics:
    effective_snr_db = nominal_snr_db - total_loss_db
    ber, log10_ber, underflowed = compute_bpsk_awgn_ber(effective_snr_db)
    return LinkMetrics(
        available=available,
        nominal_snr_db=round(nominal_snr_db, 4),
        total_loss_db=round(total_loss_db, 4),
        effective_snr_db=round(effective_snr_db, 4),
        eb_n0_db=round(effective_snr_db, 4),
        theoretical_ber=ber,
        theoretical_log10_ber=round(log10_ber, 4),
        ber_underflowed=underflowed,
    )


def select_link(
    mode: SimulationMode,
    rf_available: bool,
    rf_eff_db: float,
    fso_available: bool,
    fso_eff_db: float,
    threshold_db: float,
    hysteresis_db: float,
    min_hold_time_s: float,
    current_link: LinkChoice | None,
    hold_elapsed_s: float,
) -> tuple[LinkChoice, bool, str]:
    """Select active link and return (selected_link, switched, decision_reason)."""
    if mode == SimulationMode.RF_ONLY:
        if not rf_available:
            return "NONE", current_link in ("RF", "FSO"), "RF Only mode selected, but the RF link is unavailable (outage)."
        switched = current_link == "FSO"
        return "RF", switched, f"RF Only mode forced RF selection (effective SNR {rf_eff_db:.2f} dB)."

    if mode == SimulationMode.FSO_ONLY:
        if not fso_available:
            return "NONE", current_link in ("RF", "FSO"), "FSO Only mode selected, but the FSO link is unavailable (outage)."
        switched = current_link == "RF"
        return "FSO", switched, f"FSO Only mode forced FSO selection (effective SNR {fso_eff_db:.2f} dB)."

    # HYBRID mode
    if not rf_available and not fso_available:
        return "NONE", current_link in ("RF", "FSO"), "Both RF and FSO links are marked unavailable; link outage."

    if rf_available and not fso_available:
        switched = current_link == "FSO"
        return "RF", switched, f"FSO link is unavailable; Hybrid mode fell back to RF ({rf_eff_db:.2f} dB)."

    if fso_available and not rf_available:
        switched = current_link == "RF"
        return "FSO", switched, f"RF link is unavailable; Hybrid mode fell back to FSO ({fso_eff_db:.2f} dB)."

    # Both links are available
    if current_link in ("RF", "FSO") and hold_elapsed_s < min_hold_time_s:
        return (
            current_link,
            False,
            f"Held {current_link} because elapsed hold time ({hold_elapsed_s:.1f} s) is below the {min_hold_time_s:.1f} s minimum hold time.",
        )

    if current_link == "RF":
        req_threshold = threshold_db + hysteresis_db
        req_rf_beat = rf_eff_db + hysteresis_db
        if fso_eff_db >= req_threshold and fso_eff_db > req_rf_beat:
            return (
                "FSO",
                True,
                f"Switched RF -> FSO: FSO effective SNR ({fso_eff_db:.2f} dB) exceeded both threshold+hysteresis ({req_threshold:.2f} dB) and RF+hysteresis ({req_rf_beat:.2f} dB).",
            )
        return (
            "RF",
            False,
            f"Retained RF ({rf_eff_db:.2f} dB): FSO ({fso_eff_db:.2f} dB) did not clear threshold+hysteresis ({req_threshold:.2f} dB) and RF+hysteresis ({req_rf_beat:.2f} dB).",
        )

    if current_link == "FSO":
        min_threshold = threshold_db - hysteresis_db
        min_rf_floor = rf_eff_db - hysteresis_db
        if fso_eff_db >= min_threshold and fso_eff_db >= min_rf_floor:
            return (
                "FSO",
                False,
                f"Retained FSO ({fso_eff_db:.2f} dB): remained above threshold-hysteresis ({min_threshold:.2f} dB) and RF-hysteresis ({min_rf_floor:.2f} dB).",
            )
        return (
            "RF",
            True,
            f"Switched FSO -> RF: FSO ({fso_eff_db:.2f} dB) dropped below threshold-hysteresis ({min_threshold:.2f} dB) or RF-hysteresis ({min_rf_floor:.2f} dB).",
        )

    # No prior link (initial selection)
    if fso_eff_db >= threshold_db and fso_eff_db > rf_eff_db:
        return "FSO", False, f"Selected FSO ({fso_eff_db:.2f} dB) over RF ({rf_eff_db:.2f} dB) above {threshold_db:.2f} dB threshold."
    return "RF", False, f"Selected RF ({rf_eff_db:.2f} dB) because FSO ({fso_eff_db:.2f} dB) did not exceed both RF and {threshold_db:.2f} dB threshold."


def simulate_link(request: SimulatorRequest) -> SimulatorResponse:
    """Run link-quality, theoretical BER, adaptive switching, and sweep calculations."""
    rf_metrics = _evaluate_link(
        available=request.rf_available,
        nominal_snr_db=request.rf_snr_db,
        total_loss_db=request.rf_attenuation_db,
    )
    fso_total_loss = request.fso_atmospheric_loss_db + request.fso_cloud_attenuation_db
    fso_metrics = _evaluate_link(
        available=request.fso_available,
        nominal_snr_db=request.fso_snr_db,
        total_loss_db=fso_total_loss,
    )

    selected_link, switched, reason = select_link(
        mode=request.mode,
        rf_available=request.rf_available,
        rf_eff_db=rf_metrics.effective_snr_db,
        fso_available=request.fso_available,
        fso_eff_db=fso_metrics.effective_snr_db,
        threshold_db=request.switching_threshold_db,
        hysteresis_db=request.hysteresis_margin_db,
        min_hold_time_s=request.min_hold_time_s,
        current_link=request.current_link,
        hold_elapsed_s=request.hold_elapsed_s,
    )

    if selected_link == "RF":
        sel_snr = rf_metrics.effective_snr_db
        sel_ber = rf_metrics.theoretical_ber
        sel_log10 = rf_metrics.theoretical_log10_ber
    elif selected_link == "FSO":
        sel_snr = fso_metrics.effective_snr_db
        sel_ber = fso_metrics.theoretical_ber
        sel_log10 = fso_metrics.theoretical_log10_ber
    else:
        sel_snr = None
        sel_ber = None
        sel_log10 = None

    sweep: list[SweepPoint] = []
    for cloud_db in range(0, 26, 1):
        fso_eff = request.fso_snr_db - request.fso_atmospheric_loss_db - float(cloud_db)
        _, fso_log10, _ = compute_bpsk_awgn_ber(fso_eff)
        sweep_sel, _, _ = select_link(
            mode=request.mode,
            rf_available=request.rf_available,
            rf_eff_db=rf_metrics.effective_snr_db,
            fso_available=request.fso_available,
            fso_eff_db=fso_eff,
            threshold_db=request.switching_threshold_db,
            hysteresis_db=request.hysteresis_margin_db,
            min_hold_time_s=request.min_hold_time_s,
            current_link=request.current_link,
            hold_elapsed_s=request.hold_elapsed_s,
        )
        sweep.append(
            SweepPoint(
                cloud_attenuation_db=float(cloud_db),
                rf_effective_snr_db=rf_metrics.effective_snr_db,
                fso_effective_snr_db=round(fso_eff, 4),
                rf_log10_ber=rf_metrics.theoretical_log10_ber,
                fso_log10_ber=round(fso_log10, 4),
                selected_link=sweep_sel,
            )
        )

    return SimulatorResponse(
        provenance=DataProvenance.SIMULATED,
        mode=request.mode,
        selected_link=selected_link,
        switched=switched,
        decision_reason=reason,
        rf=rf_metrics,
        fso=fso_metrics,
        selected_effective_snr_db=sel_snr,
        selected_theoretical_ber=sel_ber,
        selected_theoretical_log10_ber=sel_log10,
        sweep=sweep,
        assumptions=DEFAULT_ASSUMPTIONS,
    )


def get_simulator_defaults() -> SimulatorDefaultsResponse:
    """Return documented defaults, equations, and assumptions."""
    return SimulatorDefaultsResponse(
        provenance=DataProvenance.MODELLED,
        defaults=SimulatorRequest(),
        equations=SIMULATOR_EQUATIONS,
        assumptions=DEFAULT_ASSUMPTIONS,
    )
