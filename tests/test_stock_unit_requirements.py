"""Pytest model tests for stock requirements."""

import pytest
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError

from audit.models import AuditLogEntry
from build.models import Build
from company.models import Company, SupplierPart
from stock.models import StockItem, StockLocation
from stock.status_codes import StockStatus

pytestmark = [pytest.mark.django_db, pytest.mark.unit]


@pytest.mark.req_s01
def test_req_s01_negative_stock_adjustments_leave_quantity_unchanged(stock_context):
    """Negative model-level adjustments are rejected without changing stock."""
    item = stock_context.make_item()

    assert item.add_stock(-1, stock_context.user) is False
    assert item.take_stock(-1, stock_context.user) is False
    assert item.move(
        stock_context.destination,
        "Negative quantity test",
        stock_context.user,
        quantity=-1,
    ) is False

    item.refresh_from_db()
    assert item.quantity == 10
    assert item.location == stock_context.source


@pytest.mark.req_s02
def test_req_s02_zero_add_and_remove_are_noops(stock_context):
    """Zero-quantity model adjustments do not change quantity or create events."""
    item = stock_context.make_item()
    content_type = ContentType.objects.get_for_model(StockItem)
    events = AuditLogEntry.objects.filter(
        content_type=content_type, object_pk=str(item.pk)
    )
    events_before = events.count()

    assert item.add_stock(0, stock_context.user) is False
    assert item.take_stock(0, stock_context.user) is False

    item.refresh_from_db()
    assert item.quantity == 10
    assert events.count() == events_before


@pytest.mark.req_s03
def test_req_s03_partial_split_preserves_source_and_child_quantities(stock_context):
    """A partial model split leaves the remainder and creates the requested child."""
    item = stock_context.make_item()

    child = item.splitStock(4, stock_context.destination, stock_context.user)

    assert child is not None
    item.refresh_from_db()
    assert item.quantity == 6
    assert child.quantity == 4
    assert child.parent_id == item.pk
    assert child.location == stock_context.destination


@pytest.mark.req_s07
def test_req_s07_full_move_preserves_item_identity(stock_context):
    """A full-quantity model move relocates the existing row."""
    item = stock_context.make_item()
    original_id = item.pk
    original_count = StockItem.objects.count()

    assert item.move(stock_context.destination, "Full move", stock_context.user) is True

    item.refresh_from_db()
    assert item.pk == original_id
    assert item.location == stock_context.destination
    assert item.quantity == 10
    assert StockItem.objects.count() == original_count


@pytest.mark.req_s10
def test_req_s10_over_removal_clamps_to_available_quantity(stock_context):
    """Removing more than available stock depletes it without underflow."""
    item = stock_context.make_item(quantity=4)

    assert item.take_stock(9, stock_context.user) is True

    item.refresh_from_db()
    assert item.quantity == 0


@pytest.mark.req_s10
def test_req_s10_update_quantity_never_persists_negative_stock(stock_context):
    """The internal quantity updater clamps negative values to zero."""
    item = stock_context.make_item(quantity=4)

    assert item.updateQuantity(-1) is True

    item.refresh_from_db()
    assert item.quantity == 0


@pytest.mark.req_s11
def test_req_s11_model_rejects_structural_destination(stock_context):
    """Saving a move into a structural location is rejected by model validation."""
    structural = StockLocation.objects.create(
        name="REQ-S11 model structural location", structural=True
    )
    item = stock_context.make_item()

    with pytest.raises(ValidationError):
        item.move(structural, "Structural destination test", stock_context.user)

    item.refresh_from_db()
    assert item.location == stock_context.source
    assert item.quantity == 10


@pytest.mark.req_s04
def test_req_s04_full_quantity_split_is_refused(stock_context):
    """A direct full-quantity split returns no child and creates no stock item."""
    item = stock_context.make_item()
    item_count = StockItem.objects.count()

    child = item.splitStock(
        item.quantity, stock_context.destination, stock_context.user
    )

    assert child is None
    assert StockItem.objects.count() == item_count
    item.refresh_from_db()
    assert item.quantity == 10


@pytest.mark.req_s06
def test_req_s06_serialized_item_cannot_be_added_removed_or_split(stock_context):
    """Serialized stock remains at quantity one under non-transfer adjustments."""
    part = stock_context.make_part("Serialized unit part", trackable=True)
    item = stock_context.make_item(
        part=part, quantity=1, serial="REQ-S06-UNIT-001"
    )

    assert item.add_stock(1, stock_context.user) is False
    assert item.take_stock(1, stock_context.user) is False
    assert (
        item.splitStock(1, stock_context.destination, stock_context.user) is None
    )

    item.refresh_from_db()
    assert item.quantity == 1


@pytest.mark.req_s09
def test_req_s09_in_production_split_requires_explicit_opt_in(stock_context):
    """Direct split is rejected by default and succeeds with production opt-in."""
    part = stock_context.make_part("Production unit part")
    build = Build.objects.create(
        reference="BO-9009",
        part=part,
        title="Requirement S09 build",
        quantity=1,
    )
    item = stock_context.make_item(part=part, build=build, is_building=True)

    with pytest.raises(ValidationError):
        item.splitStock(2, stock_context.destination, stock_context.user)

    child = item.splitStock(
        2,
        stock_context.destination,
        stock_context.user,
        allow_production=True,
    )

    assert child is not None
    item.refresh_from_db()
    assert item.quantity == 8
    assert child.quantity == 2

    non_production_item = stock_context.make_item(part=part)
    non_production_child = non_production_item.splitStock(
        2, stock_context.destination, stock_context.user
    )
    assert non_production_child is not None
    non_production_item.refresh_from_db()
    assert non_production_item.quantity == 8


@pytest.mark.req_s12
def test_req_s12_incompatible_items_cannot_merge(stock_context):
    """Part, status, supplier, serialization, production, and assignment block merging."""
    part = stock_context.part
    item = stock_context.make_item()

    different_part = stock_context.make_item(
        part=stock_context.make_part("Different merge part")
    )
    assert item.can_merge(other=different_part) is False

    different_status = stock_context.make_item(status=StockStatus.DAMAGED.value)
    assert item.can_merge(other=different_status) is False

    supplier_a = Company.objects.create(name="REQ-S12 Supplier A", is_supplier=True)
    supplier_b = Company.objects.create(name="REQ-S12 Supplier B", is_supplier=True)
    supplier_part_a = SupplierPart.objects.create(
        part=part, supplier=supplier_a, SKU="REQ-S12-A"
    )
    supplier_part_b = SupplierPart.objects.create(
        part=part, supplier=supplier_b, SKU="REQ-S12-B"
    )
    supplied_item_a = stock_context.make_item(supplier_part=supplier_part_a)
    supplied_item_b = stock_context.make_item(supplier_part=supplier_part_b)
    assert supplied_item_a.can_merge(other=supplied_item_b) is False

    serialized_part = stock_context.make_part(
        "Serialized merge part", trackable=True
    )
    serialized_item = stock_context.make_item(
        part=serialized_part, quantity=1, serial="REQ-S12-UNIT-001"
    )
    assert serialized_item.can_merge() is False

    build = Build.objects.create(
        reference="BO-9012",
        part=part,
        title="Requirement S12 build",
        quantity=1,
    )
    in_production_item = stock_context.make_item(part=part, build=build, is_building=True)
    assert in_production_item.can_merge() is False

    customer = Company.objects.create(name="REQ-S12 Customer", is_customer=True)
    assigned_item = stock_context.make_item(customer=customer)
    assert assigned_item.can_merge() is False
