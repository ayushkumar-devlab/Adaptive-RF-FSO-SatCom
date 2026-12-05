# TARVYOM V2 — Weather Sources & Atmospheric Propagation Models

## 1. Environmental Data Sources

### NASA POWER (Connected Live)
- **Endpoint**: `https://power.larc.nasa.gov/api/temporal/hourly/point` (public REST API, no key required).
- **Provenance**: `Reanalysis` (MERRA-2 / GEOS-IT hourly reanalysis-derived).
- **Variables**:
  - `T2M` (°C) — 2-meter air temperature
  - `RH2M` (%) — 2-meter relative humidity
  - `PRECTOTCORR` (mm/h) — bias-corrected total precipitation
  - `WS10M` (m/s) — 10-meter wind speed
  - `PS` (kPa → converted to Pa) — surface pressure
  - `ALLSKY_SFC_SW_DWN` (W/m²) — all-sky surface shortwave downward irradiance
- **Missing data**: `-999` fill values are converted to `null` and never imputed.

### ERA5 Reanalysis Pilot (Local Read-Only)
- **Source**: `data/weather/processed/bengaluru_era5_hourly.csv` (168 hourly rows, Bengaluru `12.97°N, 77.59°E`, `2025-06-01` to `2025-06-07` UTC).
- **Provenance**: `Reanalysis`.
- **Variables**: `total_cloud_cover`, `total_column_cloud_liquid_water` (LWP, kg/m²), `total_column_cloud_ice_water` (kg/m²), `total_precipitation` (mm/h), `total_column_water_vapour` (kg/m²), `2m_temperature` (°C), `relative_humidity` (%), `surface_pressure` (Pa).
- **Important limitation**: Only the 7-day Bengaluru pilot is available locally; the expanded 2024–2025 ERA5 dataset has **not** been downloaded.

### NASA MODIS Cloud Products (Assessed, Not Connected)
- **Products**: `MOD06_L2` / `MYD06_L2` (Cloud Fraction, Cloud Optical Thickness, Cloud Effective Particle Radius, Cloud Phase) and `MOD35_L2` (Cloud Mask).
- **Provenance**: `Satellite-derived`.
- **Resolution**: 1 km (optical properties / cloud mask) and 5 km (cloud fraction); 1–2 daytime overpasses per day (Terra/Aqua).
- **Access & Limitations**: Requires NASA Earthdata Login bearer token and LAADS DAAC HDF-EOS4 retrieval; optical thickness/radius are daytime-only and not continuous hourly series. Documented as a future integration, not a Milestone 4 blocker.

---

## 2. Optical Attenuation Model (`V2/backend/app/propagation/optical.py`)

- **Provenance**: `Modelled` (first-order 1550 nm liquid-cloud optical-depth estimate, **not** measured optical attenuation).
- **Equations**:
  - $\tau_{\text{cloud}} = \frac{3\,Q_{\text{ext}}\,\text{LWP}}{4\,\rho_{\text{water}}\,r_{\text{eff}}}$ with $Q_{\text{ext}} = 2.0$, $\rho_{\text{water}} = 1000\text{ kg/m}^3$, $r_{\text{eff}} = 10\ \mu\text{m}$.
  - $A_{\text{vertical,dB}} = 4.343\,\tau_{\text{cloud}}$
  - $A_{\text{slant,dB}} = A_{\text{vertical,dB}} / \sin(\theta)$ for elevation $\theta \in (0^\circ, 90^\circ]$.
- **Limitations**: Assumes a plane-parallel, horizontally uniform liquid-water cloud layer; does not include ice extinction, aerosols, fog, rain, turbulence, or pointing losses.

---

## 3. RF Weather Attenuation Model (`V2/backend/app/propagation/rf_itu.py`)

- **Provenance**: `Modelled` (strictly separated from optical attenuation).
- **Equations (ITU-R P.838-3 + simplified P.839-4 slant path)**:
  - Specific rain attenuation: $\gamma_R = k\,R^\alpha$ (dB/km), where $k, \alpha$ are log-interpolated from ITU-R P.838-3 coefficients (`1–50 GHz`, `H`/`V`/`C` polarization).
  - Approximate rain height: $h_R = h_0(\text{lat}) + 0.36\text{ km}$.
  - Slant path: $L_s = \max(0, (h_R - h_s) / \sin\theta)$ (km), $A_{\text{rain}} = \gamma_R \cdot L_s$ (dB).
- **Limitations**: Hourly reanalysis precipitation smooths convective peak rain rates; uses geometric slant path $L_s$ without ITU-R P.618 horizontal path reduction factor. When precipitation is `None`, RF rain attenuation is returned as `None` (never invented).
