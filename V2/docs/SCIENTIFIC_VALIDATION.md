# TARVYOM V2 — Scientific Validation Report (`V2/docs/SCIENTIFIC_VALIDATION.md`)

This document records the Milestone 4.1 scientific validation of TARVYOM V2's weather data ingestion, optical cloud attenuation model, RF rain attenuation model, and weather-assisted simulator integration.

---

## 1. NASA POWER Hourly API Validation (`V2/backend/app/weather/nasa_power.py`)

Verified directly against `https://power.larc.nasa.gov/api/temporal/hourly/point` (API `v2.10.5`, `time_standard: UTC`, `fill_value: -999.0`):

| Parameter | Official Long Name | Official Unit | Stored Field & Unit | Source Product | Provenance |
|---|---|---|---|---|---|
| `T2M` | Temperature at 2 Meters | `C` | `temperature_c` (°C) | MERRA-2 | `Reanalysis` |
| `RH2M` | Relative Humidity at 2 Meters | `%` | `relative_humidity_pct` (%) | MERRA-2 | `Reanalysis` |
| `PRECTOTCORR` | Precipitation Corrected | `mm/hour` | `precipitation_mm_h` (mm/h) | MERRA-2 | `Reanalysis` |
| `WS10M` | Wind Speed at 10 Meters | `m/s` | `wind_speed_m_s` (m/s) | MERRA-2 | `Reanalysis` |
| `PS` | Surface Pressure | `kPa` | `surface_pressure_pa` (Pa, `kPa * 1000`) | MERRA-2 | `Reanalysis` |
| `ALLSKY_SFC_SW_DWN` | All Sky Surface Shortwave Downward Irradiance | `Wh/m^2` | `solar_irradiance_wh_m2` (Wh/m²) | CERES SYN1deg | `Satellite-derived` |

**Correction implemented:** Previously all NASA POWER variables were grouped under `Reanalysis` and `ALLSKY_SFC_SW_DWN` was labelled `W/m^2`. Now `variable_provenance` explicitly distinguishes `Reanalysis` (MERRA-2) from `Satellite-derived` (CERES SYN1deg), and uses the official `Wh/m^2` unit. Fill values (`-999.0`) are preserved as `null` and never imputed.

---

## 2. ERA5 1550 nm Optical Cloud Attenuation Validation (`V2/backend/app/propagation/optical.py`)

### Verified Equations & Units
- **Input:** ERA5 `total_column_cloud_liquid_water` ($\text{LWP}$ in $\text{kg/m}^2$), elevation angle $\theta \in (0^\circ, 90^\circ]$.
- **Optical depth (geometric-optics limit, $Q_{\text{ext}} = 2.0$, $\rho_w = 1000\text{ kg/m}^3$, $r_{\text{eff}} = 10\ \mu\text{m}$):**
  $$\tau_{\text{cloud}} = \frac{3\,Q_{\text{ext}}\,\text{LWP}}{4\,\rho_w\,r_{\text{eff}}}$$
- **Vertical & slant attenuation:**
  $$A_{\text{vertical}}\text{ (dB)} = \frac{10}{\ln 10}\,\tau_{\text{cloud}} \approx 4.342945\,\tau_{\text{cloud}}, \qquad A_{\text{slant}}\text{ (dB)} = \frac{A_{\text{vertical}}}{\sin\theta}$$

### Sensitivity Experiment (Zenith $\theta = 90^\circ$, 1550 nm)

| LWP ($\text{kg/m}^2$) | $r_{\text{eff}}$ ($\mu\text{m}$) | $\tau_{\text{cloud}}$ | $A_{\text{vertical}}$ (dB) | $\tau > 5$ (Multiple-Scattering Regime) |
|---:|---:|---:|---:|---|
| 0.001 | 5 | 0.300 | 1.3029 | No |
| 0.001 | 10 | 0.150 | 0.6514 | No |
| 0.001 | 15 | 0.100 | 0.4343 | No |
| 0.001 | 20 | 0.075 | 0.3257 | No |
| 0.010 | 5 | 3.000 | 13.0288 | No |
| 0.010 | 10 | 1.500 | 6.5144 | No |
| 0.010 | 15 | 1.000 | 4.3429 | No |
| 0.010 | 20 | 0.750 | 3.2572 | No |
| 0.050 | 5 | 15.000 | 65.1442 | **Yes** |
| 0.050 | 10 | 7.500 | 32.5721 | **Yes** |
| 0.050 | 15 | 5.000 | 21.7147 | No (boundary) |
| 0.050 | 20 | 3.750 | 16.2860 | No |
| 0.100 | 5 | 30.000 | 130.2883 | **Yes** |
| 0.100 | 10 | 15.000 | 65.1442 | **Yes** |
| 0.250 | 10 | 37.500 | 162.8604 | **Yes** |

### Physical Interpretation & Limitations
- **Very high attenuation values (e.g., >100 dB):** Not arbitrarily capped. When $\tau_{\text{cloud}} > 5$, single-scattering Beer-Lambert attenuation overestimates loss because multiple forward scattering inside optically thick clouds contributes received photons.
- **Spatial averaging:** ERA5 grid-mean LWP ($0.25^\circ \times 0.25^\circ$) averages broken cloud fields over ~28 km and does not equal narrow-beam line-of-sight LWP.
- **Excluded effects:** Ice-cloud extinction, aerosols, fog, rain, atmospheric turbulence scintillation, and pointing jitter are not included.

---

## 3. RF Propagation Validation (`V2/backend/app/propagation/rf_itu.py`)

- **Recommendation verified:** **ITU-R P.838-3** specific rain attenuation $\gamma_R = k\,R^\alpha$ ($\text{dB/km}$), where $R$ is rain rate in $\text{mm/h}$, with tabulated $k_H, \alpha_H, k_V, \alpha_V$ across `1–50 GHz` (log-log interpolation for $k$, linear-log for $\alpha$, circular polarization via $k = (k_H+k_V)/2$ and $\alpha = (k_H\alpha_H + k_V\alpha_V)/(2k)$).
- **Slant-path limitation:** Uses a simplified geometric path $L_s = \max(0, (h_R - h_s)/\sin\theta)$ with approximate ITU-R P.839-4 rain height $h_R$. **Does not implement the complete ITU-R P.618 Earth-space rain attenuation procedure** (which requires 0.01% exceedance rain rate $R_{0.01}$, horizontal path reduction $r_{0.01}$, vertical adjustment $v_{0.01}$, and statistical exceedance scaling).
- **Missing precipitation:** Returns `None` when `rain_rate_mm_h` is `None`; never invents RF attenuation.

---

## 4. Weather-Simulator Integration (`V2/backend/app/routes_weather.py`)

- **Correction implemented:** Missing precipitation or missing cloud LWP previously fell back silently to `0.0 dB`. Now, unless an explicit `rf_fallback_attenuation_db` or `fso_fallback_cloud_attenuation_db` is supplied, the affected link is marked `available=False` so missing data never silently becomes `0.0 dB` attenuation.
- **Verified scenarios:** Clear, cloudy, rainy, missing LWP, missing precipitation, both links unavailable, RF-favoured, and FSO-favoured conditions are all covered by regression tests in `V2/backend/tests/test_weather_and_propagation.py`.

---

## 5. Outstanding Validation Questions

1. **Temporal smoothing of hourly rain:** How should 1-hour reanalysis precipitation (`mm/h`) be converted to instantaneous 1-minute rain-rate distributions ($R_{0.01}$) before implementing full ITU-R P.618?
2. **MODIS sub-grid validation:** Can daytime `MOD06_L2` optical thickness and effective radius be used to bound ERA5 LWP spatial-averaging bias over Bengaluru?
3. **Gaseous & scintillation RF losses:** Should ITU-R P.676 (oxygen/water-vapour attenuation) be added alongside P.838-3 / P.618 before calibrating link budgets?

---

## 6. Milestone 4.2 Final Scientific Integrity Audit

### Findings & Corrections
- **Failed sensitivity command investigation:** The Milestone 4.1 command failed with exit code `1` due to PowerShell interpreting unescaped `|` characters inside double quotes; the immediately following command succeeded and evaluated all 20 LWP × droplet-radius combinations. All 20 results are recorded and mathematically verified in `V2/docs/OPTICAL_SENSITIVITY_RESULTS.md`.
- **UI missing-LWP default corrected:** In `V2/frontend/src/pages/WeatherPage.tsx`, `manualFsoFallbackDb` previously defaulted to `"0"`, which caused NASA POWER queries (where LWP is unavailable) to send `0 dB` fallback cloud attenuation. It now defaults to `""` (`null`), so missing LWP marks FSO as `Unavailable` until a user explicitly enters a manual fallback. Unavailable link SNR now renders as `"Unavailable"` instead of `"—"`.
- **Optical warning verified:** `tau_cloud > 5.0` triggers `multiple_scattering_regime: true` as a validity boundary notice (not a physical correction), and attenuation is never arbitrarily capped.
- **Provenance & units verified:** NASA POWER `ALLSKY_SFC_SW_DWN` is `Wh/m^2` (`Satellite-derived`, CERES SYN1deg), while `T2M` (°C), `RH2M` (%), `PRECTOTCORR` (mm/h), `WS10M` (m/s), and `PS` (Pa) are `Reanalysis` (MERRA-2). Timestamps are UTC ISO-8601 and `-999.0` fill values map to `null`.

### Exact Reproducibility Commands
From `D:\SATCom_Project`:
```powershell
# Run all V2 backend tests
.\.venv\Scripts\pytest.exe V2\backend\tests -v

# Reproduce optical sensitivity matrix
.\.venv\Scripts\python.exe -c "import sys; sys.path.insert(0, 'V2/backend'); from app.propagation.optical import run_optical_sensitivity_experiment; [print(r) for r in run_optical_sensitivity_experiment()]"

# Build V2 frontend
cd V2\frontend; npm.cmd run build
```

---

## 7. Milestone 5A — ITU-R P.676-13 Gaseous Attenuation & P.618-14 Readiness

- **Gaseous attenuation implemented** (`V2/backend/app/propagation/rf_gaseous_p676.py`): ITU-R P.676-13 Annex 2 approximate instantaneous slant-path method (`1–54 GHz`, `5°–90°` elevation) returning separate oxygen ($A_o$), water-vapour ($A_w$), and total gaseous attenuation ($A_{\text{gas}}$) in dB, using ITU-R P.453-14 to derive surface water-vapour density ($\text{g/m}^3$) from $T$ and $\text{RH}$.
- **P.618-14 readiness contract** (`V2/backend/app/propagation/rf_p618_readiness.py`): Exposes `P618StatisticalRainRequest` and marks statistical rain attenuation `unavailable_missing_climatology` when $R_{0.01}$ or target exceedance $p$ is absent. See `V2/docs/RF_PROPAGATION_MODELS.md`.
