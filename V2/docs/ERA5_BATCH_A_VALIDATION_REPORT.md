# ERA5 Batch A Dataset Validation Report (`V2/docs/ERA5_BATCH_A_VALIDATION_REPORT.md`)

## 1. Executive Summary

Batch A of the TARVYOM V2 Bengaluru ERA5 hourly ingestion (`2024-01` through `2024-06`, 6 months) is complete and verified against the local processed CSVs and `V2/backend/data/era5/bengaluru/retrieval_manifest.json`. All **4,368 hourly UTC records** (including leap-year February 2024 with 29 days / 696 hours) passed continuity, schema, duplicate, missing-value, and invalid-flag checks with **0 errors**.

---

## 2. Dataset Coverage & Monthly Validation Table

| Month | Expected Rows | Actual Rows | First UTC Timestamp | Last UTC Timestamp | Hourly Continuous | Dupes / Missing / Invalid | Raw ZIP (Bytes) | Processed CSV (Bytes) | Manifest Status |
|---|---:|---:|---|---|---|---|---:|---:|---|
| `2024-01` | 744 | 744 | `2024-01-01T00:00:00Z` | `2024-01-31T23:00:00Z` | Yes | 0 / 0 / 0 | 247,494 | 172,317 | `completed` |
| `2024-02` | 696 | 696 | `2024-02-01T00:00:00Z` | `2024-02-29T23:00:00Z` | Yes | 0 / 0 / 0 | 238,965 | 155,001 | `completed` |
| `2024-03` | 744 | 744 | `2024-03-01T00:00:00Z` | `2024-03-31T23:00:00Z` | Yes | 0 / 0 / 0 | 244,182 | 165,434 | `completed` |
| `2024-04` | 720 | 720 | `2024-04-01T00:00:00Z` | `2024-04-30T23:00:00Z` | Yes | 0 / 0 / 0 | 244,376 | 163,852 | `completed` |
| `2024-05` | 744 | 744 | `2024-05-01T00:00:00Z` | `2024-05-31T23:00:00Z` | Yes | 0 / 0 / 0 | 252,896 | 178,327 | `completed` |
| `2024-06` | 720 | 720 | `2024-06-01T00:00:00Z` | `2024-06-30T23:00:00Z` | Yes | 0 / 0 / 0 | 250,322 | 175,596 | `completed` |
| **Total** | **4,368** | **4,368** | `2024-01-01T00:00:00Z` | `2024-06-30T23:00:00Z` | **Yes** | **0 / 0 / 0** | **1,478,235** | **1,010,527** | **6 / 6 completed** |

---

## 3. Temporal Continuity, Schema & Data-Quality Checks

- **Cross-month continuity:** Concatenated UTC timestamps across all 6 months form an unbroken 1-hour series (`CROSS_CONT = True`, `CROSS_DUPES = 0`).
- **Missing & invalid values:** `0` missing (`NaN`) cells and `0` `True` entries across all 9 `*_invalid` quality-flag columns.
- **Columns (22):**
  `timestamp_utc`, `station_name`, `grid_latitude_deg`, `grid_longitude_deg`, `era5_total_cloud_cover_fraction`, `era5_total_cloud_cover_fraction_invalid`, `era5_total_precipitation_mm`, `era5_total_precipitation_mm_invalid`, `era5_total_column_cloud_liquid_water_kg_m2`, `era5_total_column_cloud_liquid_water_kg_m2_invalid`, `era5_total_column_cloud_ice_water_kg_m2`, `era5_total_column_cloud_ice_water_kg_m2_invalid`, `era5_temperature_2m_degC`, `era5_temperature_2m_degC_invalid`, `era5_dewpoint_temperature_2m_degC`, `era5_dewpoint_temperature_2m_degC_invalid`, `era5_surface_pressure_Pa`, `era5_surface_pressure_Pa_invalid`, `era5_total_column_water_vapour_kg_m2`, `era5_total_column_water_vapour_kg_m2_invalid`, `era5_relative_humidity_pct`, `era5_relative_humidity_invalid`.

---

## 4. Provenance, Grid Coordinates & Scientific Distinctions

- **Dataset & Provenance:** ECMWF `reanalysis-era5-single-levels` (**Reanalysis** — historical gridded atmospheric reanalysis, **not** direct satellite observation or measured RF/FSO link performance).
- **Spatial Resolution & Bengaluru Grid Point:** `0.25° × 0.25°` regular grid; nearest grid point selected is **`13.0°N, 77.5°E`** (10.31 km from Bengaluru `12.97°N, 77.59°E`).
- **Strict Category Separation:**
  - **Reanalysis:** ERA5 hourly meteorology (`tclw`, `tp`, `t2m`, `d2m`, `sp`, `tcc`, `tciw`, `tcwv`).
  - **Satellite-derived:** Remote-sensing products such as CERES SYN1deg irradiance or NASA MODIS cloud retrievals.
  - **Modelled:** Atmospheric attenuation derived from ERA5 variables (e.g., 1550 nm LWP optical depth, ITU-R P.838-3 rain attenuation, ITU-R P.676-13 Annex 2 gaseous attenuation).
  - **Simulated:** Link-selection and theoretical coherent BPSK/AWGN BER outputs.

---

## 5. Limitations, Reproducibility & File Locations

- **Limitations:** Batch A covers 6 months (`2024-01`–`2024-06`) only; `0.25°` grid-mean LWP and hourly accumulated precipitation smooth sub-grid cloud heterogeneity and convective rain peaks. It does not establish ITU-R P.618 statistical exceedance.
- **Local Gitignored Paths:**
  - Manifest: `V2/backend/data/era5/bengaluru/retrieval_manifest.json`
  - Raw archives: `V2/backend/data/era5/bengaluru/raw/YYYY-MM/era5_bengaluru_YYYY-MM.zip`
  - Processed CSVs: `V2/backend/data/era5/bengaluru/processed/era5_bengaluru_YYYY-MM_hourly.csv`
- **V1 Pilot Preserved:** `data/weather/processed/bengaluru_era5_hourly.csv` (`33,076 bytes`, 168 rows) remains untouched.
- **Reproduction:**
  ```powershell
  .\.venv\Scripts\pytest.exe V2\backend\tests -v
  ```
