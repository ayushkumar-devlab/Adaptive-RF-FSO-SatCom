# TARVYOM V2 — ERA5 Ingestion Guide (`V2/docs/ERA5_INGESTION_GUIDE.md`)

## 1. Overview

`V2/backend/app/weather/era5_ingestor.py` retrieves monthly `reanalysis-era5-single-levels` hourly data for Bengaluru (`12.97°N, 77.59°E`, nearest `0.25°` grid point `13.0°N, 77.5°E`) into `V2/backend/data/era5/bengaluru/`.

The V1 June 2025 pilot (`data/weather/processed/bengaluru_era5_hourly.csv`) is never modified or overwritten.

---

## 2. Credentials Setup

Set `CDSAPI_URL` and `CDSAPI_KEY` in the environment, or place them in `D:\CDS_Config\.cdsapirc` (or `CDSAPI_RC`). Never commit or log credentials.

---

## 3. Running a Single-Month Ingestion

From `D:\SATCom_Project\V2\backend`:

```powershell
..\..\.venv\Scripts\python.exe -m app.weather.era5_ingestor --month 2024-01
```

### Behaviour
- **Atomic downloads:** Downloads to `raw/YYYY-MM/era5_bengaluru_YYYY-MM.partial.zip`, validates ZIP integrity and split-stream NetCDFs (`instant` + `accum`), then promotes to `era5_bengaluru_YYYY-MM.zip`.
- **Retries & timeouts:** Up to 3 attempts with exponential backoff (`timeout=120 s`).
- **Validation:** Checks all 8 required ERA5 variables, monotonic UTC timestamps, conflicting duplicates (rejected), identical duplicates (deduplicated), and invalid values (flagged in `*_invalid` columns without imputation).
- **Resume & Expired Results:** Re-running `--month YYYY-MM` skips download when `retrieval_manifest.json` records `completed` and both raw ZIP and processed CSV exist. Active `pending_months` job IDs are reattached without duplicate submission; if CDS specifically reports HTTP 404 `"results expired"` on download, the expired job ID is recorded under `expired_jobs`, cleared from `pending_months`, and a single fresh CDS request is submitted for that month.

---

## 4. Output Schema (`processed/era5_bengaluru_YYYY-MM_hourly.csv`)

Matches the 22-column project schema (`timestamp_utc` in `YYYY-MM-DDTHH:MM:SSZ`, `station_name`, `grid_latitude_deg`, `grid_longitude_deg`, 8 ERA5 variables + derived `era5_relative_humidity_pct`, and 9 `*_invalid` flags).

---

## 5. Multi-Month Dataset Loader (`era5_dataset_loader.py`)

`V2/backend/app/weather/era5_dataset_loader.py` discovers completed and validated monthly CSVs from `retrieval_manifest.json` without modifying any raw ZIPs, NetCDFs, processed CSVs, or the manifest itself. The V1 June 2025 pilot loader (`load_era5_pilot_hourly` in `era5_local.py`) remains separate and unchanged.

### Provenance & Units
- **Provenance:** `Reanalysis` (ECMWF ERA5 single-level hourly reanalysis; not direct weather station or optical link measurements).
- **Units:** `era5_2m_temperature_c` (°C), `era5_2m_dewpoint_c` (°C), `era5_surface_pressure_hpa` (hPa), `era5_relative_humidity_pct` (%), `era5_total_cloud_cover_frac` (0–1), `era5_total_column_liquid_water_kg_m2` (kg/m²), `era5_total_column_ice_water_kg_m2` (kg/m²), `era5_total_column_water_vapour_kg_m2` (kg/m²), `era5_total_precipitation_mm_h` (mm/h). Missing or flagged values are never silently replaced with zero.

### Usage Example

```python
from app.weather.era5_dataset_loader import load_era5_multimonth_dataset

# Load all completed & validated months for 2024 (strict=True raises on missing months)
result = load_era5_multimonth_dataset(year=2024)
print(result.metadata.loaded_months, result.metadata.row_count)
df = result.dataframe

# Load a specific month range, allowing incomplete/pending months to be reported explicitly
partial = load_era5_multimonth_dataset(
    start_month="2024-01",
    end_month="2024-12",
    strict=False,
)
print("Loaded:", partial.metadata.loaded_months)
print("Missing:", partial.metadata.missing_months)
print("Status:", partial.metadata.validation_status)
```

---

## 6. Health Endpoint Dataset Readiness (`GET /health`)

`GET /health` includes a `dataset_readiness` object derived from `retrieval_manifest.json` via `get_era5_dataset_readiness()` without reading large CSV files, making external network calls, or exposing local filesystem paths:

- `manifest_accessible`: `bool` (`true` when `retrieval_manifest.json` is readable and valid)
- `validated_months`: `int` (completed months whose processed CSV exists on disk)
- `available_hourly_records`: `int | null` (sum of manifest `row_count` across available months)
- `first_timestamp_utc` / `last_timestamp_utc`: earliest and latest UTC timestamps across available months
- `readiness_status`: `ready`, `empty`, `degraded`, `unavailable`, or `error`

