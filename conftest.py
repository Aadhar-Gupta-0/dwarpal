"""Isolate tests from the persistent demo database."""
import pytest


@pytest.fixture(autouse=True)
def isolated_database(tmp_path, monkeypatch):
    monkeypatch.setenv("DWARPAL_DB_PATH", str(tmp_path / "dwarpal.db"))
    monkeypatch.setenv("DWARPAL_MEMORY_PATH", str(tmp_path / "incidents.json"))
