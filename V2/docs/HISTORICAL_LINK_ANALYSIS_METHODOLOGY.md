# TARVYOM V2 — Historical RF–FSO Link Performance Methodology (`V2/docs/HISTORICAL_LINK_ANALYSIS_METHODOLOGY.md`)

## 1. Overview & Provenance

The **Historical Link Performance Explorer** (`GET /api/v2/weather/era5/link-analysis`, implemented in `V2/backend/app/weather/era5_link_analysis.py`) evaluates modelled RF, 1550 nm FSO, and Hybrid satellite-to-ground link performance over locally validated **ECMWF ERA5 single-level hourly reanalysis** (`Bengaluru` grid point `13.0°N, 77.5°E`).

- **Meteorological Inputs:** `Reanalysis` (ERA5; not direct ground-station or satellite observations).
- **Attenuation, Effective SNR & BER:** `Modelled` (not measured link performance).
- **Zero Synthetic Dependency:** Does not use V1's `hybrid_link_dataset.csv`, `.joblib` model, or any ML classifier.

---

## 2. API Endpoint (`GET /api/v2/weather/era5/link-analysis`)

### Query Parameters
- `start_date`, `end_date`: `YYYY-MM-DD` UTC dates (e.g. `2024-01-01` to `2024-07-31`). Returns `404` if any requested month is not completed/validated in `retrieval_manifest.json`; returns `422` for invalid dates or ranges.
- `frequency_ghz`: `1.0–50.0` GHz (intersection of ITU-R P.838-3 and P.676-13 supported ranges).
- `elevation_deg`: `5.0–90.0` degrees.
- `rf_clear_sky_snr_db`: User-supplied RF clear-sky baseline SNR (dB).
- `fso_clear_sky_snr_db`: User-supplied FSO clear-sky baseline SNR (dB).
- `outage_threshold_db`: Threshold (dB) used both for outage-hour counting and Hybrid switching.
- `granularity`: `monthly` (default) or `hourly`.

### Key Response Fields
- Provenance & coverage: `weather_provenance`, `attenuation_provenance`, `ber_provenance`, `available_coverage`, `loaded_months`, `rf_missing_input_hours`, `fso_missing_input_hours`, `total_hybrid_switches`.
- `assumptions`: `ber_model`, `channel_model`, `ber_label`, `precipitation_proxy_note`, `p618_statistical_status`, `excluded_effects`.
- `monthly_summaries`: Monthly mean/max attenuation, mean SNR, arithmetic-mean BER in log10 space (`*_arithmetic_mean_log10_ber`), valid/missing hour counts (`*_valid_hours`, `*_missing_hours`), confirmed outage hours (`*_outage_hours`), outage percentage over valid evaluated hours (`*_outage_pct`), and selected-link hours.
- `hourly_points` (when `granularity=hourly`): Per-hour modelled attenuation, SNR, theoretical BER, `log10(BER)`, `selected_link`, and outage flags.

---

## 3. Physical Models Reused

1. **RF Rain Attenuation (`app/propagation/rf_itu.py`)**: ITU-R P.838-3 specific attenuation $\gamma_R = k R^\alpha$ scaled along the slant path below rain height $L_s$. ERA5 hourly total precipitation ($\text{mm/h}$) is used strictly as a **precipitation-rate proxy**, not measured instantaneous rainfall intensity.
2. **RF Gaseous Attenuation (`app/propagation/rf_gaseous_p676.py`)**: ITU-R P.676-13 Annex 2 approximate oxygen + water-vapour attenuation using surface temperature, pressure, and relative humidity (never total-column water vapour).
3. **FSO Cloud Attenuation (`app/propagation/optical.py`)**: First-order 1550 nm liquid-cloud optical depth $\tau = \frac{3 Q_{\text{ext}} \text{LWP}}{4 \rho_w r_{\text{eff}}}$ ($Q_{\text{ext}} = 2$, $r_{\text{eff}} = 10\,\mu\text{m}$) and $A_{\text{slant}} = \frac{10}{\ln 10}\frac{\tau}{\sin\theta}$. Never derived from total cloud cover alone.
4. **Missing Inputs**: Missing precipitation, temperature/pressure/humidity, or LWP leaves the affected link unavailable (`None`) rather than silently substituting `0 dB`.

---

## 4. Theoretical BER & Hybrid Selection Assumptions

- **Theoretical BER (`compute_bpsk_awgn_ber` in `app/simulator.py`)**: Uncoded coherent BPSK over an AWGN-equivalent channel assuming $R_b = R_s$ ($E_b/N_0 = \text{SNR}_{\text{eff}}$):
  $$\text{BER} = \frac{1}{2}\operatorname{erfc}\left(\sqrt{10^{\text{SNR}_{\text{eff}}/10}}\right)$$
- **Monthly Arithmetic-Mean BER (`_log10_arithmetic_mean_ber`)**: Monthly BER summaries (`rf_arithmetic_mean_log10_ber`, `fso_arithmetic_mean_log10_ber`, `hybrid_arithmetic_mean_log10_ber`) compute $\log_{10}\!\left(\frac{1}{N_{\text{valid}}} \sum_{i=1}^{N_{\text{valid}}} \text{BER}_i\right)$ stably in log space using `scipy.special.logsumexp` over the valid evaluated hourly $\log_{10}(\text{BER}_i)$ samples, avoiding IEEE-754 underflow and excluding missing-input hours from the denominator $N_{\text{valid}}$ (returning `None` when $N_{\text{valid}} = 0$).
- **Confirmed Outages vs. Missing Inputs**: An hour counts toward `*_outage_hours` only when its effective SNR is evaluated and strictly below `outage_threshold_db`. Missing-input hours are tracked separately (`*_missing_hours`), and `*_outage_pct` uses `*_valid_hours` as its denominator.
- **Excluded Effects**: Atmospheric optical turbulence/scintillation, pointing/tracking errors, forward error correction (FEC), hardware impairments, ice-cloud extinction, aerosols, and fog.
- **Hybrid Switching (`select_link` in `app/simulator.py`)**: Prefers FSO when available and above `outage_threshold_db` (with `1.5 dB` hysteresis margin), falls back to RF when FSO degrades or is unavailable, and reports `NONE` only when both links are unavailable.
- **ITU-R P.618-14 Status**: Statistical exceedance availability remains **Unavailable** without climatological inputs such as $R_{0.01}$ and target exceedance probability.
