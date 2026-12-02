# ERA5 weather acquisition

## Scope

This stage acquires historical ERA5 reanalysis data for Bengaluru only. ERA5 is
historical reanalysis, not real-time weather observation and not measured
satellite-link attenuation.

- Station: Bengaluru
- Reference latitude: 12.97 deg N
- Reference longitude: 77.59 deg E
- Dataset: `reanalysis-era5-single-levels`
- Temporal resolution: hourly
- Initial test period: 2025-06-01 through 2025-06-07 UTC
- Initial bounding box: +0.25 deg latitude/longitude around the reference point

The initial request is intentionally small. Multiple calendar years are blocked
until a test download succeeds. After verification, set
`allow_multi_year_downloads` to `true` or pass `--allow-multiple-years` and
extend the configured date range.

## CDS setup

Create a Copernicus CDS account and accept the Terms of Use for the ERA5
hourly single-level dataset. Create `$HOME/.cdsapirc` with:

```text
url: https://cds.climate.copernicus.eu/api
key: <PERSONAL-ACCESS-TOKEN>
```

On Windows, `$HOME` is normally `C:\Users\<name>`. Do not commit this file.
Alternatively, set both `CDSAPI_URL` and `CDSAPI_KEY` in the process
environment. Never put a credential in JSON configuration or source code.

Install the declared dependencies only after project approval:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Commands

Check credential presence without printing secrets:

```powershell
python .\python\retrieve_era5.py credentials
```

Preview resumable monthly requests:

```powershell
python .\python\retrieve_era5.py plan --config .\config\era5_bengaluru.json
```

Download the small test period:

```powershell
python .\python\retrieve_era5.py download --config .\config\era5_bengaluru.json
```

Existing non-empty `.nc` files are skipped. A partially downloaded file is
written with a `.partial.nc` suffix and removed if retrieval fails.

Process downloaded files:

```powershell
python .\python\retrieve_era5.py process --config .\config\era5_bengaluru.json
```

Run offline tests:

```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```

## Variables

The pipeline requests all eight candidate variables only when supported by the
`reanalysis-era5-single-levels` NetCDF response:

| ERA5 dataset name | NetCDF short name | Raw unit | Processed column/unit |
|---|---|---|---|
| `total_cloud_cover` | `tcc` | fraction (normally 0--1) | fraction; no dB conversion |
| `total_precipitation` | `tp` | m per hourly accumulation | mm per hour |
| `total_column_cloud_liquid_water` | `tclw` | kg m-2 | kg m-2 |
| `total_column_cloud_ice_water` | `tciw` | kg m-2 | kg m-2 |
| `2m_temperature` | `t2m` | K | degC |
| `2m_dewpoint_temperature` | `d2m` | K | degC |
| `surface_pressure` | `sp` | Pa | Pa |
| `total_column_water_vapour` | `tcwv` | kg m-2 | kg m-2 |

## Unit conversions

- Temperature and dewpoint: `degC = K - 273.15`.
- Precipitation: `mm/hour = m/hour * 1000`; ERA5 is an hourly accumulated
  reanalysis quantity, not a measured peak rain rate.
- Relative humidity is derived with:
  `100 * exp(17.67*Td/(Td+243.5) - 17.67*T/(T+243.5))`,
  where `T` and `Td` are in degC. It is an approximation over liquid water.
- Surface pressure is retained in Pa.
- Cloud-cover fraction is retained as fraction and is never converted to dB.
- Cloud liquid water, cloud ice water and water vapour remain in kg m-2.

## Preprocessing and metadata

The pipeline:

1. validates timestamps in UTC;
2. rejects conflicting duplicate timestamps and removes identical duplicates;
3. validates latitude and longitude and requires a one-point ERA5 grid;
4. selects the nearest 0.25-degree grid point;
5. preserves original units in a separate raw-units table;
6. flags missing and invalid values and does not impute them;
7. reports hourly gaps against a continuous UTC `1-hour` index; and
8. writes `bengaluru_era5_metadata.json`.

Outputs are written under `data/weather/processed/`:

- `bengaluru_era5_hourly_raw_units.csv`
- `bengaluru_era5_hourly.csv`
- `bengaluru_era5_metadata.json`

Raw downloaded `.nc` files remain under `data/weather/raw/`; both raw and
processed directories are gitignored. Metadata contains requested and selected
coordinates, grid distance, date range, source, variables, units, missing counts,
invalid counts, dropped rows, continuity, and processing version.

## Limitations

- No real data is available until CDS credentials and a successful retrieval
  exist.
- ERA5 is not real-time and may be revised or updated during ERA5T release.
- ERA5 uses a regular 0.25-degree grid. The nearest-point selection is not an
  exact observation at the Bengaluru coordinates.
- The downloaded small test fixture is synthetic and has no scientific weather
  meaning. It is only for unit tests.
