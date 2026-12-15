# TARVYOM (Version 2)

**Intelligent Links. Beyond Limits.**

TARVYOM (*Tarang* + *Vyom*) is an independent Version 2 interactive hybrid RF–FSO satellite communication platform in `D:\SATCom_Project\V2`.

---

## 1. V1 Isolation & June 2025 Pilot Separation

- **V1 remains completely separate and untouched** (existing deployment: `https://adaptive-satcom.vercel.app/`).
- All V2 code, tests, data ingestion, and documentation live exclusively inside `D:\SATCom_Project\V2\`.
- V2 does **not** use V1's historical synthetic dataset (`data/hybrid_link_dataset.csv`) or V1's trained `.joblib` model for scientific validation or real-world performance claims.
- The V1 June 2025 Bengaluru ERA5 pilot (`data/weather/processed/bengaluru_era5_hourly.csv`, accessed read-only via `app/weather/era5_local.py`) remains separate from V2's multi-month ERA5 archive in `V2/backend/data/era5/bengaluru/`.

---

## 2. Product Modes & Simulation Capabilities

TARVYOM provides two user experiences in the frontend (`V2/frontend/src/App.tsx`, `SimulatorPage.tsx`, `WeatherPage.tsx`):

- **Explorer Mode**: Simplified controls, interactive weather-assisted link exploration, RF vs. FSO comparison, and plain-language switching explanations.
- **Research Mode**: Full link-budget controls, switching thresholds, hysteresis margin, minimum hold-time logic, theoretical BPSK/AWGN BER, and atmospheric attenuation breakdowns.

### Communication Modes (`app/simulator.py`)
- **RF Only**: Evaluates the RF link with modelled atmospheric losses.
- **FSO Only**: Evaluates the free-space optical link with modelled cloud attenuation.
- **Hybrid RF–FSO**: Adaptive switching between RF and FSO using effective SNR, hysteresis margin, and minimum hold time, while never treating an unavailable link as zero-loss.

---

## 3. Architecture

```text
V2/
├── backend/                          # Independent FastAPI service (Python, Pydantic, NumPy, Pandas, SciPy)
│   ├── app/
│   │   ├── main.py                   # FastAPI app, CORS, /health (with dataset_readiness), /api/v2/meta
│   │   ├── schemas.py                # HealthResponse, DatasetReadinessResponse, DataProvenance
│   │   ├── simulator.py              # RF/FSO effective SNR, theoretical BPSK BER & hybrid switching engine
│   │   ├── simulator_schemas.py      # Simulator request/response Pydantic models
│   │   ├── routes_simulator.py       # /api/v2/simulator/defaults, /api/v2/simulator/simulate
│   │   ├── routes_weather.py         # /api/v2/weather/* endpoints (sources, hourly, simulate-hour, p618)
│   │   ├── propagation/
│   │   │   ├── optical.py            # Liquid-cloud optical depth & geometric-optics attenuation
│   │   │   ├── rf_itu.py             # ITU-R P.838-3 instantaneous rain specific attenuation
│   │   │   ├── rf_gaseous_p676.py    # ITU-R P.676-13 Annex 2 gaseous O2 + H2O attenuation
│   │   │   └── rf_p618_readiness.py  # ITU-R P.618-14 statistical rain input readiness check
│   │   └── weather/
│   │       ├── era5_ingestor.py      # Resumable monthly Copernicus CDS ERA5 ingestion & validation
│   │       ├── era5_dataset_loader.py# Manifest-driven multi-month ERA5 loader & readiness check
│   │       ├── era5_local.py         # Read-only loader for the separate June 2025 V1 pilot CSV
│   │       ├── nasa_power.py         # NASA POWER hourly client (MERRA-2 + CERES provenance)
│   │       ├── modis_info.py         # Weather source metadata & MODIS capability documentation
│   │       └── schemas.py            # Weather & attenuation summary schemas
│   └── tests/                        # Unit & API handler tests (pytest)
├── docs/                             # SETUP.md, DEPLOYMENT.md, ERA5_INGESTION_GUIDE.md, SCIENTIFIC_VALIDATION.md, RF_PROPAGATION_MODELS.md, etc.
├── frontend/                         # React + TypeScript + Vite + Tailwind CSS + Plotly + Lucide
│   └── src/
│       ├── App.tsx                   # Navigation & TARVYOM platform shell
│       ├── pages/SimulatorPage.tsx   # RF-only / FSO-only / Hybrid simulator (Explorer & Research)
│       ├── pages/WeatherPage.tsx     # Weather Intelligence & weather-assisted simulation
│       └── components/               # OrbitalGraphic, SimulatorCharts, WeatherTrendChart
└── README.md
```

---

## 4. API Endpoints & Health Readiness

- **`GET /health`**: Returns service status (`status`, `service`, `version`, `environment`) and `dataset_readiness` (via `get_era5_dataset_readiness()`), reporting `manifest_accessible`, `validated_months`, `available_hourly_records`, `first_timestamp_utc`, `last_timestamp_utc`, and `readiness_status` (`ready`, `empty`, `degraded`, `unavailable`, or `error`) without loading large CSVs, making external network calls, or exposing local paths.
- **`GET /api/v2/meta`**: Returns TARVYOM metadata, supported modes, and provenance categories.
- **`GET /api/v2/simulator/defaults`** & **`POST /api/v2/simulator/simulate`**: Simulator defaults and RF/FSO/Hybrid evaluation.
- **`GET /api/v2/weather/sources`**, **`GET /api/v2/weather/hourly`**, **`POST /api/v2/weather/simulate-hour`**: Weather retrieval and weather-assisted RF–FSO simulation.
- **`GET /api/v2/weather/p618-readiness`** & **`POST /api/v2/weather/p618-check`**: ITU-R P.618-14 statistical rain input readiness check.

---

## 5. Weather Intelligence, Data Sources & Provenance

Every output in TARVYOM carries an explicit provenance tag: `Observed`, `Reanalysis`, `Satellite-derived`, `Modelled`, `Simulated`, or `Forecast`.

- **ERA5 (`era5_ingestor.py`, `era5_dataset_loader.py`)**: ECMWF `reanalysis-era5-single-levels` hourly data for Bengaluru (`13.0°N, 77.5°E` grid point). **ERA5 is atmospheric reanalysis, not direct satellite observation or measured link attenuation.**
- **NASA POWER (`nasa_power.py`)**: Per-variable provenance—meteorological fields (`T2M`, `RH2M`, `PRECTOTCORR`, `PS`, `WS10M`) are tagged **`Reanalysis`** (MERRA-2), while `ALLSKY_SFC_SW_DWN` irradiance is tagged **`Satellite-derived`** (CERES).
- **MODIS (`modis_info.py`)**: Documented as an external satellite-derived cloud product source; not yet integrated as a live automated download.

### ERA5 Ingestion & Multi-Month Loader
- **Resumable Ingestion (`app/weather/era5_ingestor.py`)**: Downloads monthly Copernicus CDS ZIPs atomically, validates NetCDF streams and 8 required variables, flags invalid/missing values without zero-imputation, and records state in `retrieval_manifest.json`. See [ERA5_INGESTION_GUIDE.md](docs/ERA5_INGESTION_GUIDE.md).
- **Manifest-Driven Loader (`app/weather/era5_dataset_loader.py`)**: `load_era5_multimonth_dataset()` discovers `completed` months from `retrieval_manifest.json`, verifies UTC continuity and monthly row counts (including leap-year February = 696 hours), and handles missing months explicitly (`strict=True` raises; `strict=False` reports gaps).

---

## 6. Propagation Models & Known Limitations

- **Optical Cloud Attenuation (`app/propagation/optical.py`)**: Computes liquid-cloud optical depth from ERA5 liquid water path using a geometric-optics approximation ($Q_{\text{ext}} \approx 2$). Does **not** include ice clouds, aerosols, fog, turbulence, or multiple-scattering corrections; high optical depths emit a multiple-scattering warning without artificial capping.
- **RF Rain Attenuation (`app/propagation/rf_itu.py`)**: Instantaneous weather-driven ITU-R P.838-3 specific attenuation scaled over an assumed slant-path rain height. Missing precipitation makes rain attenuation unavailable rather than zero.
- **RF Gaseous Attenuation (`app/propagation/rf_gaseous_p676.py`)**: ITU-R P.676-13 Annex 2 approximate instantaneous oxygen + water-vapour attenuation (1–54 GHz implemented; requires surface pressure, temperature, and humidity).
- **ITU-R P.618-14 Statistical Rain (`app/propagation/rf_p618_readiness.py`)**: Readiness check only; full statistical exceedance attenuation remains explicitly unavailable when climatological inputs (e.g., $R_{0.01}$) are not supplied.

---

## 7. Local Development, Testing & Build

Detailed setup steps are in [docs/SETUP.md](docs/SETUP.md).

### Run Backend (port `8001`)
```powershell
Set-Location "D:\SATCom_Project\V2\backend"
..\..\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8001
```

### Run Backend Tests
```powershell
Set-Location "D:\SATCom_Project"
.\.venv\Scripts\pytest.exe V2\backend\tests -v
```

### Run Frontend & Production Build (port `5174`)
```powershell
Set-Location "D:\SATCom_Project\V2\frontend"
npm run dev
npm run build
```
*(On Windows PowerShell if `npm.ps1` is blocked by execution policy, use `npm.cmd run build`.)*
