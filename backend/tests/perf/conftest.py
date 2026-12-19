"""Perf-suite conftest: skip the per-test TRUNCATE so the module-level dataset
seeded by ``perf_data`` stays available for every measurement."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def clean_state() -> None:  # overrides tests/conftest.py::clean_state
    yield
