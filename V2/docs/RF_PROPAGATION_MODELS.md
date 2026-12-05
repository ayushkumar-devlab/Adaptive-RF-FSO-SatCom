# TARVYOM V2 — RF Propagation Models (`V2/docs/RF_PROPAGATION_MODELS.md`)

## 1. ITU-R P.676-13 Approximate Gaseous Attenuation (`V2/backend/app/propagation/rf_gaseous_p676.py`)

- **Reference:** Recommendation ITU-R P.676-13 (08/2022), Annex 2 (*Approximate estimation of gaseous attenuation*).
- **Scope & Validity:** Restricted to carrier frequencies `1.0–54.0 GHz` (below the 60 GHz oxygen absorption complex) and slant-path elevation angles `5.0°–90.0°`.
- **Distinction from Annex 1:** This is the **Annex 2 approximate instantaneous slant-path method**, not Annex 1 line-by-line spectroscopic integration over vertical radiosonde profiles.
- **Inputs & Units:**
  - `frequency_ghz` (GHz)
  - `elevation_deg` (degrees)
  - `temperature_c` (°C, converted to $T = t + 273.15\text{ K}$)
  - `surface_pressure_pa` (Pa, converted to $p_{\text{tot}} = P / 100\text{ hPa}$)
  - `relative_humidity_pct` (%, `0–100`)
- **Surface Water-Vapour Density Derivation (ITU-R P.453-14):**
  $$e_s(t) = 6.1121 \exp\!\left(\frac{17.502\,t}{t + 240.97}\right)\text{ [hPa]}, \quad e = \frac{\text{RH}}{100}\,e_s(t), \quad \rho = \frac{216.7\,e}{t + 273.15}\text{ [g/m}^3\text{]}$$
  - ERA5 `total_column_water_vapour` ($\text{kg/m}^2$) is **never** treated as surface water-vapour density ($\text{g/m}^3$).
- **Slant Attenuation Outputs:**
  - $A_o = \gamma_o h_o / \sin\theta$ (dB, dry-air oxygen)
  - $A_w = \gamma_w h_w / \sin\theta$ (dB, water vapour)
  - $A_{\text{gas}} = A_o + A_w$ (dB, total gaseous attenuation)
- **Missing Inputs:** If `temperature_c`, `surface_pressure_pa`, or `relative_humidity_pct` is `None`, the function returns `None` (never silently `0 dB`).

### Reproducible Example
```powershell
.\.venv\Scripts\python.exe -c "import sys; sys.path.insert(0, 'V2/backend'); from app.propagation.rf_gaseous_p676 import compute_gaseous_attenuation_p676; print(compute_gaseous_attenuation_p676(20.0, 45.0, 25.0, 101325.0, 75.0))"
```

---

## 2. ITU-R P.838-3 Instantaneous Rain Attenuation (`V2/backend/app/propagation/rf_itu.py`)

- **Reference:** Recommendation ITU-R P.838-3 (*Specific attenuation model for rain for use in prediction methods*).
- **Equation:** $\gamma_R = k\,R^\alpha$ ($\text{dB/km}$) with tabulated $k_H, \alpha_H, k_V, \alpha_V$ across `1–50 GHz` and simplified geometric slant path $L_s = \max(0, (h_R - h_s)/\sin\theta)$ below approximate ITU-R P.839-4 rain height $h_R$.
- **Limitations:** Uses hourly reanalysis precipitation ($\text{mm/h}$), which smooths convective peak rain rates, and does not include ITU-R P.618 horizontal/vertical path reduction factors. Returns `None` when precipitation is missing.

---

## 3. ITU-R P.618-14 Statistical Rain Model Readiness (`V2/backend/app/propagation/rf_p618_readiness.py`)

- **Reference:** Recommendation ITU-R P.618-14 (08/2023), Section 2.2.1.1 (*Long-term rain attenuation statistics*).
- **Implementation Status:** **Readiness contract implemented; statistical exceedance calculation marked `unavailable_missing_climatology`** when $R_{0.01}$ or target exceedance $p$ is not supplied.
- **Required Climatological Inputs (`P618StatisticalRainRequest`):**
  1. `rain_rate_001_mm_h`: $R_{0.01}$ (mm/h, 1-minute integration exceeded 0.01% of an average year from ITU-R P.837-7 or multi-year rain gauge).
  2. `exceedance_percent`: $p \in [0.001, 5.0]$%.
  3. `frequency_ghz`, `polarization`, `latitude_deg`, `longitude_deg`, `station_altitude_km`, `elevation_deg`.
- **Scientific Guardrail:** $R_{0.01}$ is **never** invented, defaulted, or derived from hourly NASA POWER samples or the 7-day ERA5 pilot.
