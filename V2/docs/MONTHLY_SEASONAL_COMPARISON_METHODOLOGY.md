# TARVYOM V2 — Monthly & Seasonal RF–FSO Comparative Analysis Methodology

## 1. Scope & Data Provenance

This module (`V2/backend/app/weather/era5_comparative_analysis.py`, `GET /api/v2/weather/era5/comparative-analysis`) reuses `load_era5_multimonth_dataset()` and `analyze_era5_historical_links()` over locally validated **ECMWF ERA5 single-level hourly reanalysis** (`Bengaluru` grid point `13.0°N, 77.5°E`).

- **ERA5 inputs:** `Reanalysis` (not direct ground-station or satellite observations).
- **Attenuation & Effective SNR:** `Modelled` (ITU-R P.838-3 rain + ITU-R P.676-13 Annex 2 gaseous for RF; 1550 nm liquid-cloud LWP model for FSO).
- **BER:** `Modelled` theoretical uncoded coherent BPSK/AWGN.
- **Zero synthetic dependency:** Does not use V1's synthetic dataset or `.joblib` model.

---

## 2. Indian Meteorological Seasonal Definitions & Partial Coverage

Seasons are grouped per calendar year using IMD-aligned definitions:
- **Winter:** January–February (`01, 02`)
- **Pre-monsoon:** March–May (`03, 04, 05`)
- **Southwest monsoon:** June–September (`06, 07, 08, 09`)
- **Post-monsoon:** October–December (`10, 11, 12`)

### Partial-Period Rules
- Only seasons with at least one validated month are evaluated; empty seasons (such as `Post-monsoon 2024` when only Jan–Jul 2024 is validated) are listed in `unavailable_seasons` without fabricated data.
- Any season missing one or more expected months (such as `Southwest monsoon 2024` with only `2024-06` and `2024-07`) is explicitly marked `is_partial = true` with `included_months`, `missing_months`, and `coverage_label`.
- Partial seasons must **never** be interpreted as complete seasonal climatology or compared as equal temporal coverage.

---

## 3. Valid-Hour Denominators & Missing-Data Handling

- Missing ERA5 inputs (or rows flagged `*_invalid`) leave the corresponding link output as `None` (never `0 dB`).
- Confirmed outages count only hours where effective SNR is evaluated (`is not None`) and strictly below `outage_threshold_db`.
- Monthly and seasonal summaries report `*_valid_hours`, `*_missing_hours`, `*_outage_hours`, and `*_outage_pct = 100 * outage_hours / valid_hours` (`None` if `valid_hours == 0`).

---

## 4. Arithmetic-Mean BER Methodology

Monthly and seasonal BER summaries (`*_arithmetic_mean_log10_ber`) compute the logarithm of the arithmetic mean bit-error probability over valid evaluated hours:

$$\log_{10}(\overline{\text{BER}}) = \log_{10}\!\left(\frac{1}{N_{\text{valid}}}\sum_{i=1}^{N_{\text{valid}}} \text{BER}_i\right)$$

implemented in log space using `scipy.special.logsumexp` over hourly $\log_{10}(\text{BER}_i)$ values to prevent IEEE-754 underflow. Missing hours are excluded from $N_{\text{valid}}$, and `None` is returned when $N_{\text{valid}} == 0$.

---

## 5. Weather-Conditioned Correlation & Exploratory Regime Thresholds

- Pearson correlation $r$ is computed between valid pairs of ERA5 weather variables (`total_precipitation`, `total_column_cloud_liquid_water`, `total_cloud_cover`, `2m_temperature`, `relative_humidity`) and modelled link metrics, reporting both `valid_pairs` and `excluded_pairs`.
- **Correlation does not establish causation**, and FSO cloud attenuation is never inferred from `total_cloud_cover` alone.

### Exploratory Weather-Regime Bins
The regime summary table groups hours using **exploratory analysis thresholds** (not universal meteorological standards):

- **Cloud Liquid Water Path (LWP, $\text{kg/m}^2$):** `< 0.01`, `0.01–0.05`, and `> 0.05 kg/m²`.
  Under the simplified 1550 nm vertical optical-depth approximation ($\tau = \frac{3 Q_{\text{ext}} \text{LWP}}{4 \rho_w r_{\text{eff}}}$ with $Q_{\text{ext}} = 2$, $\rho_w = 1000\text{ kg/m}^3$, and $r_{\text{eff}} = 10\,\mu\text{m}$):
  - $\text{LWP} = 0.01\text{ kg/m}^2 \Rightarrow \tau \approx 1.5$ (approximate thin-cloud regime under model assumptions).
  - $\text{LWP} = 0.05\text{ kg/m}^2 \Rightarrow \tau \approx 7.5$ (approximate optically thick / multiple-scattering regime under model assumptions).
- **Precipitation ($\text{mm/h}$):** `0` (dry), `0–2` (light), and `> 2 mm/h` (higher hourly grid-mean precipitation-rate group). ERA5 precipitation is a reanalysis-derived hourly proxy, not a direct rain-gauge measurement.

### Excluded Physical Effects
- Optical turbulence/scintillation, pointing/tracking errors, FEC coding gain, hardware impairments, ice clouds, aerosols, fog, and ITU-R P.618-14 statistical exceedance ($R_{0.01}$ unavailable).
