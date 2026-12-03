"""Shared helpers for Duaa's black-box tests against a running InvenTree."""

from dataclasses import dataclass, field
from decimal import Decimal
import os
from urllib.parse import urljoin, urlsplit

import pytest
import requests


SYSTEM_VARIABLES = (
    "INVENTREE_SYSTEM_BASE_URL",
    "INVENTREE_SYSTEM_USERNAME",
    "INVENTREE_SYSTEM_PASSWORD",
    "INVENTREE_SYSTEM_PART_ID",
    "INVENTREE_SYSTEM_SOURCE_LOCATION_ID",
    "INVENTREE_SYSTEM_DESTINATION_LOCATION_ID",
    "INVENTREE_SYSTEM_STRUCTURAL_LOCATION_ID",
)


@dataclass(frozen=True)
class SystemConfig:
    base_url: str
    api_base_url: str
    username: str
    password: str = field(repr=False)
    part_id: int
    source_location_id: int
    destination_location_id: int
    structural_location_id: int


def system_config():
    """Read the dedicated test-instance settings, skipping if not configured."""
    missing = [name for name in SYSTEM_VARIABLES if not os.environ.get(name)]
    if missing:
        pytest.skip("Missing system-test settings: " + ", ".join(missing))

    base_url = os.environ["INVENTREE_SYSTEM_BASE_URL"].rstrip("/")
    api_base_url = os.environ.get("INVENTREE_SYSTEM_API_BASE_URL", base_url).rstrip(
        "/"
    )
    for name, value in (
        ("INVENTREE_SYSTEM_BASE_URL", base_url),
        ("INVENTREE_SYSTEM_API_BASE_URL", api_base_url),
    ):
        parsed_url = urlsplit(value)
        if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
            pytest.fail(f"{name} must be an HTTP(S) URL", pytrace=False)

    try:
        identifiers = {
            "part_id": int(os.environ["INVENTREE_SYSTEM_PART_ID"]),
            "source_location_id": int(
                os.environ["INVENTREE_SYSTEM_SOURCE_LOCATION_ID"]
            ),
            "destination_location_id": int(
                os.environ["INVENTREE_SYSTEM_DESTINATION_LOCATION_ID"]
            ),
            "structural_location_id": int(
                os.environ["INVENTREE_SYSTEM_STRUCTURAL_LOCATION_ID"]
            ),
        }
    except ValueError:
        pytest.fail("System-test part and location IDs must be integers", pytrace=False)

    return SystemConfig(
        base_url=base_url,
        api_base_url=api_base_url,
        username=os.environ["INVENTREE_SYSTEM_USERNAME"],
        password=os.environ["INVENTREE_SYSTEM_PASSWORD"],
        **identifiers,
    )


def api_endpoint(config, path):
    """Build an API URL beneath the configured application base URL."""
    return f"{config.api_base_url}/api/{path.lstrip('/')}"


def open_api_session(config):
    """Create an authenticated session for the InvenTree REST API."""
    session = requests.Session()
    session.auth = (config.username, config.password)
    session.headers["Accept"] = "application/json"
    return session


def find_source_stock_item(session, config):
    """Find a non-serialized, positive-quantity item at the test source location."""
    page_url = api_endpoint(config, "stock/")
    page_params = {
        "part": config.part_id,
        "include_variants": "false",
    }

    while page_url:
        response = session.get(page_url, params=page_params, timeout=20)
        assert response.status_code == 200, (
            f"Stock API list returned HTTP {response.status_code}"
        )
        payload = response.json()
        items = payload if isinstance(payload, list) else payload.get("results")
        assert isinstance(items, list), "Stock API response has no item list"

        for item in items:
            if (
                str(item.get("location")) == str(config.source_location_id)
                and not item.get("serial")
                and Decimal(str(item.get("quantity", 0))) > 0
            ):
                return item

        next_page = payload.get("next") if isinstance(payload, dict) else None
        if next_page:
            next_url = urljoin(config.api_base_url + "/", next_page)
            page_origin = urlsplit(next_url)
            configured_origin = urlsplit(config.api_base_url)
            if (
                page_origin.scheme != configured_origin.scheme
                or page_origin.netloc != configured_origin.netloc
            ):
                pytest.fail("Stock API pagination returned an external URL")
            page_url = next_url
            page_params = None
        else:
            page_url = None

    pytest.fail(
        "No positive, non-serialized stock item for the configured part was "
        "found at the configured source location"
    )


def get_stock_item(session, config, item_id):
    """Fetch one stock item and report API failures as test assertions."""
    response = session.get(
        api_endpoint(config, f"stock/{item_id}/"),
        timeout=20,
    )
    assert response.status_code == 200, (
        f"Stock item detail returned HTTP {response.status_code}"
    )
    return response.json()


def stock_quantity(item):
    """Convert the API's numeric quantity representation to Decimal."""
    return Decimal(str(item["quantity"]))
