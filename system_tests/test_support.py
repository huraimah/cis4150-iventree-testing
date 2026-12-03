"""Tests for system-test endpoint configuration."""

from system_tests.support import api_endpoint, system_config


def test_system_config_allows_separate_api_endpoint(monkeypatch):
    settings = {
        "INVENTREE_SYSTEM_BASE_URL": "http://localhost:5173",
        "INVENTREE_SYSTEM_API_BASE_URL": "http://localhost:8000",
        "INVENTREE_SYSTEM_USERNAME": "test-user",
        "INVENTREE_SYSTEM_PASSWORD": "test-password",
        "INVENTREE_SYSTEM_PART_ID": "28",
        "INVENTREE_SYSTEM_SOURCE_LOCATION_ID": "8",
        "INVENTREE_SYSTEM_DESTINATION_LOCATION_ID": "1",
        "INVENTREE_SYSTEM_STRUCTURAL_LOCATION_ID": "13",
    }
    for name, value in settings.items():
        monkeypatch.setenv(name, value)

    config = system_config()

    assert config.base_url == "http://localhost:5173"
    assert config.api_base_url == "http://localhost:8000"
    assert api_endpoint(config, "stock/") == "http://localhost:8000/api/stock/"

    monkeypatch.delenv("INVENTREE_SYSTEM_API_BASE_URL")
    assert system_config().api_base_url == config.base_url
