"""Duaa's system-level stock checks using the live InvenTree REST API."""

import pytest

from system_tests.support import (
    api_endpoint,
    find_source_stock_item,
    get_stock_item,
    open_api_session,
    stock_quantity,
    system_config,
)

pytestmark = [pytest.mark.system]


@pytest.fixture
def live_stock():
    """Provide an authenticated client and a dedicated source stock item."""
    config = system_config()
    session = open_api_session(config)
    try:
        item = find_source_stock_item(session, config)
        yield config, session, item
    finally:
        session.close()


@pytest.mark.req_s02
def test_system_req_s02_zero_add_does_not_change_stock(live_stock):
    """A zero-quantity add over HTTP leaves the existing stock quantity intact."""
    config, session, item = live_stock
    before = get_stock_item(session, config, item["pk"])

    response = session.post(
        api_endpoint(config, "stock/add/"),
        json={"items": [{"pk": item["pk"], "quantity": 0}]},
        timeout=20,
    )

    assert response.status_code == 201, (
        f"Zero-quantity add returned HTTP {response.status_code}"
    )
    after = get_stock_item(session, config, item["pk"])
    assert stock_quantity(after) == stock_quantity(before)


@pytest.mark.req_s02
def test_system_req_s02_zero_transfer_is_rejected_without_state_change(live_stock):
    """A zero-quantity transfer is rejected and leaves the item in place."""
    config, session, item = live_stock
    before = get_stock_item(session, config, item["pk"])

    response = session.post(
        api_endpoint(config, "stock/transfer/"),
        json={
            "items": [{"pk": item["pk"], "quantity": 0}],
            "location": config.destination_location_id,
        },
        timeout=20,
    )

    assert response.status_code == 400, (
        f"Zero-quantity transfer returned HTTP {response.status_code}"
    )
    after = get_stock_item(session, config, item["pk"])
    assert after["location"] == before["location"]
    assert stock_quantity(after) == stock_quantity(before)


@pytest.mark.req_s11
def test_system_req_s11_structural_destination_is_rejected(live_stock):
    """A transfer to a structural location is rejected without moving stock."""
    config, session, item = live_stock
    before = get_stock_item(session, config, item["pk"])

    response = session.post(
        api_endpoint(config, "stock/transfer/"),
        json={
            "items": [{"pk": item["pk"], "quantity": 1}],
            "location": config.structural_location_id,
        },
        timeout=20,
    )

    assert response.status_code == 400, (
        f"Structural-location transfer returned HTTP {response.status_code}"
    )
    after = get_stock_item(session, config, item["pk"])
    assert after["location"] == before["location"]
    assert stock_quantity(after) == stock_quantity(before)
