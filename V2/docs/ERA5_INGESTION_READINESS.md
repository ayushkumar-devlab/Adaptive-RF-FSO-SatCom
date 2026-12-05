# TARVYOM V2 — ERA5 Multi-Month Data Readiness Audit (`V2/docs/ERA5_INGESTION_READINESS.md`)

**Milestone:** 5B.1 (Readiness Audit — No ERA5 data downloaded, V1 untouched)

---

## 1. Existing V2 Weather & Propagation Stack Audit

- **ERA5 Loader (`V2/backend/app/weather/era5_local.py`):** Reads `data/weather/processed/bengaluru_era5_hourly.csv` read-only, parses `timestamp_utc` as UTC, filters by `[start_date, end_date]`, preserves `None` for non-finite values, and tags all fields `Reanalysis`. Currently hardcodes Bengaluru (`12.97°N, 77.59°E`) and the single pilot CSV path.
- **NASA POWER Client (`V2/backend/app/weather/nasa_power.py`):** Live hourly API client with SHA-256 disk caching (`V2/backend/.cache/nasa_power/`), dynamic `-999.0` fill-value handling, and per-variable provenance (`Reanalysis` for MERRA-2 `T2M`, `RH2M`, `PRECTOTCORR`, `WS10M`, `PS`; `Satellite-derived` for CERES SYN1deg `ALLSKY_SFC_SW_DWN` in `Wh/m^2`).
- **RF & Optical Models:**
  - Optical 1550 nm (`optical.py`): Requires ERA5 `cloud_liquid_water_kg_m2` ($\text{kg/m}^2$).
  - RF Rain (`rf_itu.py`, ITU-R P.838-3): Requires `precipitation_mm_h` ($\text{mm/h}$).
  - RF Gaseous (`rf_gaseous_p676.py`, ITU-R P.676-13 Annex 2): Requires `temperature_c` (°C), `surface_pressure_pa` (Pa), and `relative_humidity_pct` (%).

---

## 2. Existing Bengaluru ERA5 Pilot Dataset Inspection

- **Processed CSV:** `data/weather/processed/bengaluru_era5_hourly.csv` (`33,076 bytes`, `168 rows × 22 columns`, `0` missing values, `0` duplicate rows).
- **Raw NetCDF & Archive:**
  - `data/weather/raw/bengaluru_era5_2025-06_download.zip` (`129,971 bytes`)
  - `data/weather/raw/data_stream-oper_stepType-instant.nc` (`97,182 bytes`)
  - `data/weather/raw/data_stream-oper_stepType-accum.nc` (`32,455 bytes`)
- **Time Coverage & Convention:** `2025-06-01T00:00:00Z` to `2025-06-07T23:00:00Z` (168 continuous UTC hours, ISO-8601 `Z` suffix).
- **Grid Selection:** Nearest `0.25° × 0.25°` ERA5 grid point (`13.0°N, 77.5°E`, 10.31 km from Bengaluru `12.97°N, 77.59°E`).
- **Variables & Units:** `era5_total_cloud_cover_fraction` (`0–1`), `era5_total_precipitation_mm` (`mm/h`), `era5_total_column_cloud_liquid_water_kg_m2` (`kg/m^2`), `era5_total_column_cloud_ice_water_kg_m2` (`kg/m^2`), `era5_temperature_2m_degC` (`degC`), `era5_dewpoint_temperature_2m_degC` (`degC`), `era5_surface_pressure_Pa` (`Pa`), `era5_total_column_water_vapour_kg_m2` (`kg/m^2`), `era5_relative_humidity_pct` (`%`, Magnus approximation), plus 9 `*_invalid` boolean flags (all `False`).
- **Loader Compatibility:** Fully compatible with `V2/backend/app/weather/era5_local.py` for `2025-06-01`..`2025-06-07`.

---

## 3. CDS Credentials & Environment Check

- **CDS Config Path:** `D:\CDS_Config\.cdsapirc`
  - `os.path.exists`: `True`
  - `os.access(..., os.R_OK)` inside sandboxed Python: `False` (consistent with `PermissionError` recorded in `data/weather/expanded/raw/retrieval_manifest.json` for `2024-01` and `2024-02`).
  - **Action required before retrieval:** Set `CDSAPI_URL` and `CDSAPI_KEY` via environment variables or grant read permission to the runtime user for `D:\CDS_Config\.cdsapirc` when running outside the sandbox. Never commit or log credentials.
- **Python Environment (`.venv`):**
  - `cdsapi`: installed
  - `xarray`: `2025.6.1`
  - `netCDF4`: `1.7.4`
  - `h5netcdf`: not installed (not required when using `netCDF4`)

---

## 4. 2024–2025 ERA5 Multi-Month Ingestion Plan (V2-Only)

### Target Storage Root (Strictly Inside V2)
`V2/backend/data/era5/bengaluru/` (gitignored raw/processed files, separate from V1 `data/weather/`):
- `raw/YYYY-MM/era5_bengaluru_YYYY-MM.zip`
- `raw/YYYY-MM/instant.nc`, `raw/YYYY-MM/accum.nc`
- `processed/bengaluru_era5_2024_2025_hourly.csv` + `metadata.json`
- `retrieval_manifest.json` (tracks `completed_months`, `failed_months`, SHA-256 checksums, and timestamps)

### Minimum Required Variables
1. `total_column_cloud_liquid_water` (`tclw`, `kg/m^2`) — FSO 1550 nm cloud optical depth
2. `total_precipitation` (`tp`, `m` → `mm/h`) — RF P.838-3 instantaneous rain attenuation
3. `2m_temperature` (`t2m`, `K` → `degC`) — RF P.676-13 gaseous attenuation & RH derivation
4. `2m_dewpoint_temperature` (`d2m`, `K` → `degC`) — Relative humidity derivation
5. `surface_pressure` (`sp`, `Pa`) — RF P.676-13 gaseous attenuation
6. `total_cloud_cover` (`tcc`, `0–1`) — Diagnostic cloud context (not an attenuation multiplier)
7. *(Optional context)* `total_column_cloud_ice_water` (`tciw`, `kg/m^2`), `total_column_water_vapour` (`tcwv`, `kg/m^2` — never used as surface density)

### Chunking, Validation, Caching & Resume Strategy
- **Monthly chunks:** 24 monthly requests (`2024-01` through `2025-12`) on a `±0.25°` bounding box around `(12.97°N, 77.59°E)`.
- **Atomic writes & resume:** Download to `.partial.zip`, validate ZIP + open both split NetCDF streams (`instant` + `accum`) with `xarray`/`netCDF4` before marking a month `completed` in `retrieval_manifest.json`. Existing validated months are skipped on rerun.
- **Retry & timeout:** Exponential backoff (e.g., 3 retries, 60 s request timeout + CDS queue polling) for transient HTTP 429/5xx errors.
- **Data integrity:** Validate monotonic UTC hourly timestamps (`17,544` expected hours across 2024 leap year `8,784` h + 2025 `8,760` h), reject conflicting duplicate timestamps, drop identical duplicates, flag invalid/missing values without imputation, and log gap counts.

---

## 5. Estimated Download Size & Storage Requirements (2024–2025, 24 Months)

Extrapolated from the observed 7-day (168-hour) Bengaluru pilot (`129,971 B` raw ZIP, `129,637 B` unpacked `.nc`, `33,076 B` processed CSV):
- **Raw monthly ZIPs (24 months):** ~`558 KB/month` × 24 ≈ **~13.4 MB**
- **Unpacked NetCDF streams (24 months):** **~13.4 MB**
- **Processed 24-month CSV (`17,544` rows × 22 cols):** **~3.5 MB**
- **Total local disk footprint (raw + unpacked + processed + manifest):** **~31 MB** (well under 50 MB).

---

## 6. Seasonal Analysis & Data Source Distinction

- **Seasonal RF-only vs FSO-only vs Hybrid comparison:** Group hourly evaluations by meteorological season (e.g., Winter DJF, Pre-Monsoon MAM, Monsoon JJAS, Post-Monsoon ON) to quantify seasonal outage hours, link-switching frequency, and modelled attenuation distributions. All outputs must remain tagged `Modelled` / `Simulated` and **never** be presented as measured link availability or ITU-R P.618 statistical exceedance.
- **Strict source separation:**
  - **ERA5 Reanalysis:** ECMWF `0.25°` hourly gridded reanalysis (provides `tclw`/LWP, `tp`, `t2m`, `d2m`, `sp`).
  - **NASA POWER MERRA-2 Reanalysis:** `0.5° × 0.625°` hourly surface meteorology (`T2M`, `RH2M`, `PRECTOTCORR`, `WS10M`, `PS`; lacks LWP).
  - **CERES SYN1deg (`ALLSKY_SFC_SW_DWN`):** `Satellite-derived` solar irradiance (`Wh/m^2`), distinct from both ERA5 and MERRA-2 reanalysis.

---

## 7. Phased Implementation Plan

1. **Phase 1 (Credential & Access Verification — COMPLETED for `2024-01`):**
   - Verified `D:\CDS_Config\.cdsapirc` readability outside sandbox and completed the single-month `2024-01` validation download into `V2/backend/data/era5/bengaluru/`.
   - **Actual `2024-01` sizes:** `era5_bengaluru_2024-01.zip` (`247,494 bytes`), `data_stream-oper_stepType-instant.nc` (`170,840 bytes`), `data_stream-oper_stepType-accum.nc` (`76,295 bytes`), `era5_bengaluru_2024-01_hourly.csv` (`172,317 bytes`).
   - **Validation outcome:** `744 / 744` continuous UTC hours (`2024-01-01T00:00:00Z` to `2024-01-31T23:00:00Z`), `0` missing values, `0` duplicates, `0` invalid flags, nearest grid point `13.0°N, 77.5°E`, compatible with `era5_local.py`. No other months downloaded.
2. **Phase 2 (Resumable Multi-Month Retriever & Processor):** Implement `V2/backend/app/weather/era5_ingestor.py` with monthly chunking, `.partial` atomic writes, split-stream NetCDF validation, and `retrieval_manifest.json` resume state, plus unit tests using mocked NetCDF/ZIP fixtures.
3. **Phase 3 (V2 API & Seasonal Explorer):** Extend `era5_local.py` (or add a seasonal endpoint `/api/v2/weather/seasonal-summary`) to serve validated 2024–2025 seasonal RF/FSO/Hybrid summaries with explicit `Reanalysis` + `Modelled` + `Simulated` provenance tags.
