"""NASA POWER public hourly meteorological API client with local caching.

Official NASA POWER v2.10.5 hourly sources:
- T2M, RH2M, PRECTOTCORR, WS10M, PS: MERRA-2 Reanalysis
- ALLSKY_SFC_SW_DWN: CERES SYN1deg Satellite-derived (units: Wh/m^2)
"""

from __future__ import annotations

import hashlib
import json
import math
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from app.schemas import DataProvenance
from app.weather.schemas import HourlyWeatherRecord, WeatherQueryResponse, WeatherSourceId

NASA_POWER_BASE_URL = "https://power.larc.nasa.gov/api/temporal/hourly/point"
NASA_POWER_PARAMS = ("T2M", "RH2M", "PRECTOTCORR", "WS10M", "PS", "ALLSKY_SFC_SW_DWN")
DEFAULT_FILL_VALUE = -999.0

CACHE_DIR = Path(__file__).resolve().parents[2] / ".cache" / "nasa_power"


class WeatherSourceError(RuntimeError):
    """Raised when an external or local weather source cannot be retrieved or parsed."""


def _clean_numeric(value: Any, fill_value: float = DEFAULT_FILL_VALUE) -> float | None:
    """Convert NASA POWER numeric values, treating fill values (e.g. -999) and non-finite numbers as None."""
    if value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num) or num <= fill_value + 1e-6:
        return None
    return num


def _format_power_timestamp(key: str) -> str:
    """Convert YYYYMMDDHH (UTC) to ISO-8601 UTC string."""
    if len(key) != 10 or not key.isdigit():
        raise WeatherSourceError(f"Unexpected NASA POWER timestamp key: {key!r}")
    return f"{key[0:4]}-{key[4:6]}-{key[6:8]}T{key[8:10]}:00:00Z"


def parse_nasa_power_payload(
    payload: dict[str, Any],
    latitude_deg: float,
    longitude_deg: float,
    start_date: str,
    end_date: str,
    cached: bool,
) -> WeatherQueryResponse:
    """Parse a NASA POWER hourly JSON payload into typed HourlyWeatherRecord entries."""
    try:
        param_map = payload["properties"]["parameter"]
    except (KeyError, TypeError) as exc:
        raise WeatherSourceError("NASA POWER response is missing properties.parameter.") from exc

    header = payload.get("header", {})
    fill_val = float(header.get("fill_value", DEFAULT_FILL_VALUE))

    t2m = param_map.get("T2M", {})
    rh2m = param_map.get("RH2M", {})
    prec = param_map.get("PRECTOTCORR", {})
    ws10m = param_map.get("WS10M", {})
    ps = param_map.get("PS", {})
    sw_dwn = param_map.get("ALLSKY_SFC_SW_DWN", {})

    all_keys = sorted(
        set(t2m.keys())
        | set(rh2m.keys())
        | set(prec.keys())
        | set(ws10m.keys())
        | set(ps.keys())
        | set(sw_dwn.keys())
    )
    if not all_keys:
        raise WeatherSourceError("NASA POWER returned zero hourly records for the requested range.")

    records: list[HourlyWeatherRecord] = []
    missing_count = 0

    for key in all_keys:
        temp_c = _clean_numeric(t2m.get(key), fill_val)
        rh_pct = _clean_numeric(rh2m.get(key), fill_val)
        rain_mm_h = _clean_numeric(prec.get(key), fill_val)
        wind_ms = _clean_numeric(ws10m.get(key), fill_val)
        ps_kpa = _clean_numeric(ps.get(key), fill_val)
        ps_pa = round(ps_kpa * 1000.0, 2) if ps_kpa is not None else None
        sw_wh = _clean_numeric(sw_dwn.get(key), fill_val)

        for val in (temp_c, rh_pct, rain_mm_h, wind_ms, ps_pa, sw_wh):
            if val is None:
                missing_count += 1

        records.append(
            HourlyWeatherRecord(
                timestamp_utc=_format_power_timestamp(key),
                temperature_c=temp_c,
                relative_humidity_pct=rh_pct,
                precipitation_mm_h=rain_mm_h,
                wind_speed_m_s=wind_ms,
                surface_pressure_pa=ps_pa,
                solar_irradiance_wh_m2=sw_wh,
            )
        )

    return WeatherQueryResponse(
        source=WeatherSourceId.NASA_POWER,
        provenance=DataProvenance.REANALYSIS,
        variable_provenance={
            "temperature_c": DataProvenance.REANALYSIS,
            "relative_humidity_pct": DataProvenance.REANALYSIS,
            "precipitation_mm_h": DataProvenance.REANALYSIS,
            "wind_speed_m_s": DataProvenance.REANALYSIS,
            "surface_pressure_pa": DataProvenance.REANALYSIS,
            "solar_irradiance_wh_m2": DataProvenance.SATELLITE_DERIVED,
        },
        latitude_deg=latitude_deg,
        longitude_deg=longitude_deg,
        start_date=start_date,
        end_date=end_date,
        record_count=len(records),
        missing_value_count=missing_count,
        cached=cached,
        variables_units={
            "temperature_c": "degC (T2M, MERRA-2)",
            "relative_humidity_pct": "% (RH2M, MERRA-2)",
            "precipitation_mm_h": "mm/hour (PRECTOTCORR, MERRA-2)",
            "wind_speed_m_s": "m/s (WS10M, MERRA-2)",
            "surface_pressure_pa": "Pa (PS kPa * 1000, MERRA-2)",
            "solar_irradiance_wh_m2": "Wh/m^2 (ALLSKY_SFC_SW_DWN, CERES SYN1deg)",
        },
        records=records,
        notes=[
            "Meteorological variables (T2M, RH2M, PRECTOTCORR, WS10M, PS) are MERRA-2 Reanalysis; ALLSKY_SFC_SW_DWN is CERES SYN1deg Satellite-derived (Wh/m^2).",
            "Missing fill values (-999.0) are preserved as null and never imputed.",
            "NASA POWER does not provide cloud liquid water path (LWP); optical cloud attenuation cannot be computed from NASA POWER alone.",
        ],
    )


def fetch_nasa_power_hourly(
    latitude_deg: float,
    longitude_deg: float,
    start_date: str,
    end_date: str,
    cache_dir: Path = CACHE_DIR,
) -> WeatherQueryResponse:
    """Fetch NASA POWER hourly data with disk caching."""
    start_compact = start_date.replace("-", "")
    end_compact = end_date.replace("-", "")
    cache_key = hashlib.sha256(
        f"{latitude_deg:.4f}_{longitude_deg:.4f}_{start_compact}_{end_compact}".encode("utf-8")
    ).hexdigest()[:16]
    cache_path = cache_dir / f"power_{cache_key}.json"

    if cache_path.exists():
        try:
            payload = json.loads(cache_path.read_text(encoding="utf-8"))
            return parse_nasa_power_payload(
                payload, latitude_deg, longitude_deg, start_date, end_date, cached=True
            )
        except Exception:
            pass

    query = urllib.parse.urlencode(
        {
            "parameters": ",".join(NASA_POWER_PARAMS),
            "community": "RE",
            "longitude": f"{longitude_deg:.4f}",
            "latitude": f"{latitude_deg:.4f}",
            "start": start_compact,
            "end": end_compact,
            "format": "JSON",
            "time-standard": "UTC",
        }
    )
    url = f"{NASA_POWER_BASE_URL}?{query}"
    req = urllib.request.Request(url, headers={"User-Agent": "TARVYOM-V2/2.0"})

    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            if resp.status != 200:
                raise WeatherSourceError(f"NASA POWER API returned HTTP {resp.status}.")
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise WeatherSourceError(f"NASA POWER HTTP error {exc.code}: {exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise WeatherSourceError(f"Unable to reach NASA POWER API: {exc.reason}") from exc
    except TimeoutError as exc:
        raise WeatherSourceError("NASA POWER API request timed out.") from exc

    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(payload), encoding="utf-8")

    return parse_nasa_power_payload(
        payload, latitude_deg, longitude_deg, start_date, end_date, cached=False
    )
