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
- **Resume:** Re-running `--month YYYY-MM` skips download when `retrieval_manifest.json` records `completed` and both raw ZIP and processed CSV exist.

---

## 4. Output Schema (`processed/era5_bengaluru_YYYY-MM_hourly.csv`)

Matches the 22-column project schema (`timestamp_utc` in `YYYY-MM-DDTHH:MM:SSZ`, `station_name`, `grid_latitude_deg`, `grid_longitude_deg`, 8 ERA5 variables + derived `era5_relative_humidity_pct`, and 9 `*_invalid` flags).
