"""Unit and route tests for TARVYOM V2 backend."""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.main import app, health_check, platform_meta  # noqa: E402
from app.schemas import DataProvenance  # noqa: E402


def test_health_handler_returns_ok() -> None:
    response = health_check()
    assert response.status == "ok"
    assert response.service == "tarvyom-v2-api"
    assert response.version.startswith("2.")


def test_platform_meta_and_provenance() -> None:
    meta = platform_meta()
    assert meta.product == "TARVYOM"
    assert meta.tagline == "Intelligent Links. Beyond Limits."
    assert meta.modes == ["Explorer Mode", "Research Mode"]
    assert set(meta.provenance_categories) == set(DataProvenance)


def test_routes_registered_on_fastapi_app() -> None:
    paths = {route.path for route in app.routes}
    assert "/health" in paths
    assert "/api/v2/meta" in paths
