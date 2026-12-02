"""Pytest API tests for stock requirements REQ-S01 through REQ-S15."""

import pytest
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse

from audit.models import AuditLogEntry
from company.models import Company
from common.models import InvenTreeSetting
from stock.models import StockItem, StockLocation
from stock.status_codes import StockHistoryCode

pytestmark = [pytest.mark.django_db, pytest.mark.integration]


def post_adjustment(
    client,
    context,
    endpoint,
    item,
    quantity,
    *,
    expected_status=201,
    line=None,
    **payload_fields,
):
    """Post one stock adjustment and assert its HTTP status."""
    adjustment = {"pk": item.pk, "quantity": quantity}
    adjustment.update(line or {})
    payload = {"items": [adjustment], **payload_fields}

    if endpoint == "api-stock-transfer":
        payload.setdefault("location", context.destination.pk)

    response = client.post(reverse(endpoint), payload, format="json")
    assert response.status_code == expected_status, response.data
    return response


def audit_entries(item):
    """Return audit entries for a stock item."""
    return AuditLogEntry.objects.filter(
        content_type=ContentType.objects.get_for_model(StockItem),
        object_pk=str(item.pk),
    )


@pytest.mark.req_s01
def test_req_s01_negative_quantity_is_rejected_without_state_change(stock_context):
    """Negative quantities are rejected at every adjustment endpoint."""
    for endpoint in (
        "api-stock-count",
        "api-stock-add",
        "api-stock-remove",
        "api-stock-transfer",
    ):
        item = stock_context.make_item()
        post_adjustment(
            stock_context.api_client,
            stock_context,
            endpoint,
            item,
            -1,
            expected_status=400,
        )
        item.refresh_from_db()
        assert item.quantity == 10
        assert item.location == stock_context.source


@pytest.mark.req_s02
def test_req_s02_zero_add_remove_are_noops_and_transfer_is_rejected(stock_context):
    """Zero is a no-op for add/remove, and invalid for transfer."""
    for endpoint in ("api-stock-add", "api-stock-remove"):
        item = stock_context.make_item()
        post_adjustment(
            stock_context.api_client, stock_context, endpoint, item, 0
        )
        item.refresh_from_db()
        assert item.quantity == 10

    item = stock_context.make_item()
    post_adjustment(
        stock_context.api_client,
        stock_context,
        "api-stock-transfer",
        item,
        0,
        expected_status=400,
    )
    item.refresh_from_db()
    assert item.quantity == 10
    assert item.location == stock_context.source


@pytest.mark.req_s03
def test_req_s03_partial_transfer_splits_source_and_destination_quantities(
    stock_context,
):
    """A partial transfer creates a destination child and leaves the remainder."""
    item = stock_context.make_item(quantity=10)

    post_adjustment(
        stock_context.api_client,
        stock_context,
        "api-stock-transfer",
        item,
        4,
    )

    item.refresh_from_db()
    child = StockItem.objects.get(parent=item, location=stock_context.destination)
    assert item.quantity == 6
    assert child.quantity == 4


@pytest.mark.req_s05
def test_req_s05_out_of_stock_transfer_requires_setting(stock_context):
    """The setting and in-stock state independently affect transfer permission."""
    customer = Company.objects.create(name="REQ-S05 Customer", is_customer=True)
    assigned_item = stock_context.make_item(customer=customer)
    InvenTreeSetting.set_setting(
        "STOCK_ALLOW_OUT_OF_STOCK_TRANSFER", False, stock_context.user
    )

    post_adjustment(
        stock_context.api_client,
        stock_context,
        "api-stock-transfer",
        assigned_item,
        10,
        expected_status=400,
    )
    assigned_item.refresh_from_db()
    assert assigned_item.location == stock_context.source
    assert assigned_item.quantity == 10

    available_item = stock_context.make_item()
    post_adjustment(
        stock_context.api_client,
        stock_context,
        "api-stock-transfer",
        available_item,
        10,
    )
    available_item.refresh_from_db()
    assert available_item.location == stock_context.destination

    InvenTreeSetting.set_setting(
        "STOCK_ALLOW_OUT_OF_STOCK_TRANSFER", True, stock_context.user
    )
    post_adjustment(
        stock_context.api_client,
        stock_context,
        "api-stock-transfer",
        assigned_item,
        10,
    )
    assigned_item.refresh_from_db()
    assert assigned_item.location == stock_context.destination


@pytest.mark.req_s06
def test_req_s06_serialized_item_transfer_keeps_identity_and_quantity(stock_context):
    """Serialized stock may move, but its quantity and identity remain unchanged."""
    part = stock_context.make_part("REQ-S06 serialized part", trackable=True)
    item = stock_context.make_item(
        part=part, quantity=1, serial="REQ-S06-API-001"
    )
    item_id = item.pk
    item_count = StockItem.objects.count()

    post_adjustment(
        stock_context.api_client,
        stock_context,
        "api-stock-transfer",
        item,
        1,
    )

    item.refresh_from_db()
    assert item.pk == item_id
    assert item.quantity == 1
    assert item.location == stock_context.destination
    assert StockItem.objects.count() == item_count


@pytest.mark.req_s07
def test_req_s07_full_transfer_moves_same_item_without_creating_another(
    stock_context,
):
    """A full-quantity transfer relocates the existing database row."""
    item = stock_context.make_item()
    item_id = item.pk
    item_count = StockItem.objects.count()

    post_adjustment(
        stock_context.api_client,
        stock_context,
        "api-stock-transfer",
        item,
        10,
    )

    item.refresh_from_db()
    assert item.pk == item_id
    assert item.location == stock_context.destination
    assert item.quantity == 10
    assert StockItem.objects.count() == item_count


@pytest.mark.req_s08
def test_req_s08_nonnumeric_quantity_is_rejected_without_state_change(stock_context):
    """Non-numeric adjustment values are rejected and do not mutate stock."""
    for endpoint in (
        "api-stock-count",
        "api-stock-add",
        "api-stock-remove",
        "api-stock-transfer",
    ):
        item = stock_context.make_item()
        post_adjustment(
            stock_context.api_client,
            stock_context,
            endpoint,
            item,
            "not-a-number",
            expected_status=400,
        )
        item.refresh_from_db()
        assert item.quantity == 10
        assert item.location == stock_context.source


@pytest.mark.req_s10
def test_req_s10_over_remove_clamps_and_over_transfer_moves_existing_item(
    stock_context,
):
    """Over-removal is clamped; over-transfer relocates only the existing item."""
    item = stock_context.make_item(quantity=4)
    post_adjustment(
        stock_context.api_client,
        stock_context,
        "api-stock-remove",
        item,
        9,
    )

    item.refresh_from_db()
    assert item.quantity == 0
    removal = audit_entries(item).filter(
        event_type=StockHistoryCode.STOCK_REMOVE
    ).latest("pk")
    assert removal.additional_data["deltas"]["removed"] == 4.0

    transfer_item = stock_context.make_item(quantity=4)
    item_count = StockItem.objects.count()
    post_adjustment(
        stock_context.api_client,
        stock_context,
        "api-stock-transfer",
        transfer_item,
        9,
    )

    transfer_item.refresh_from_db()
    assert transfer_item.location == stock_context.destination
    assert transfer_item.quantity == 4
    assert StockItem.objects.count() == item_count


@pytest.mark.req_s11
def test_req_s11_structural_destination_is_rejected(stock_context):
    """A structural location cannot receive stock through the transfer API."""
    structural = StockLocation.objects.create(
        name="REQ-S11 structural location", structural=True
    )
    item = stock_context.make_item()

    post_adjustment(
        stock_context.api_client,
        stock_context,
        "api-stock-transfer",
        item,
        5,
        expected_status=400,
        location=structural.pk,
    )

    item.refresh_from_db()
    assert item.location == stock_context.source


@pytest.mark.req_s13
def test_req_s13_each_successful_adjustment_records_one_event(stock_context):
    """Count, add, remove, and full transfer append their matching audit events."""
    cases = (
        ("api-stock-count", StockHistoryCode.STOCK_COUNT, 9),
        ("api-stock-add", StockHistoryCode.STOCK_ADD, 1),
        ("api-stock-remove", StockHistoryCode.STOCK_REMOVE, 1),
        ("api-stock-transfer", StockHistoryCode.STOCK_MOVE, 10),
    )
    for endpoint, event_type, quantity in cases:
        item = stock_context.make_item()
        before = audit_entries(item).count()

        post_adjustment(
            stock_context.api_client,
            stock_context,
            endpoint,
            item,
            quantity,
        )

        entries = audit_entries(item)
        assert entries.count() == before + 1
        entry = entries.latest("pk")
        assert entry.event_type == event_type
        deltas = (entry.additional_data or {}).get("deltas", {})
        assert entry.changes_dict or deltas


@pytest.mark.req_s14
def test_req_s14_overlong_batch_and_packaging_are_rejected(stock_context):
    """The API rejects values beyond the field limits and accepts boundary lengths."""
    item = stock_context.make_item()
    post_adjustment(
        stock_context.api_client,
        stock_context,
        "api-stock-add",
        item,
        1,
        expected_status=400,
        line={"batch": "B" * 101},
    )

    item = stock_context.make_item()
    post_adjustment(
        stock_context.api_client,
        stock_context,
        "api-stock-transfer",
        item,
        1,
        expected_status=400,
        line={"packaging": "P" * 51},
    )

    item = stock_context.make_item()
    post_adjustment(
        stock_context.api_client,
        stock_context,
        "api-stock-add",
        item,
        1,
        line={"batch": "B" * 100},
    )
    item.refresh_from_db()
    assert item.batch == "B" * 100

    item = stock_context.make_item()
    post_adjustment(
        stock_context.api_client,
        stock_context,
        "api-stock-transfer",
        item,
        10,
        line={"packaging": "P" * 50},
    )
    item.refresh_from_db()
    assert item.packaging == "P" * 50


@pytest.mark.req_s15
@pytest.mark.parametrize(
    "endpoint",
    (
        "api-stock-count",
        "api-stock-add",
        "api-stock-remove",
        "api-stock-transfer",
    ),
)
def test_req_s15_user_without_stock_add_cannot_adjust_stock(stock_context, endpoint):
    """Adjustment endpoints reject a user without the required stock role."""
    item = stock_context.make_item(quantity=5)
    client, _ = stock_context.make_api_client(
        roles=("stock.view", "stock_location.view", "part.view")
    )

    post_adjustment(
        client,
        stock_context,
        endpoint,
        item,
        1,
        expected_status=403,
    )

    item.refresh_from_db()
    assert item.quantity == 5
