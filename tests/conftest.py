"""Shared pytest fixtures for the stock requirement tests."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from rest_framework.test import APIClient

from company.models import Company
from part.models import Part
from stock.models import StockItem, StockLocation
from users.models import RuleSet


DEFAULT_ROLES = (
    "stock.add",
    "stock.change",
    "stock.view",
    "stock_location.add",
    "stock_location.change",
    "stock_location.view",
    "part.view",
)


@pytest.fixture
def stock_context(db):
    """Create isolated parts, locations, a user, and helpers for one test."""
    suffix = uuid4().hex[:10]
    part = Part.objects.create(
        name=f"Requirement part {suffix}",
        description="Part created for pytest stock requirement tests",
        component=True,
    )
    source = StockLocation.objects.create(name=f"Requirement source {suffix}")
    destination = StockLocation.objects.create(name=f"Requirement destination {suffix}")

    def make_part(name, **kwargs):
        return Part.objects.create(
            name=f"{name} {uuid4().hex[:8]}",
            description=f"Requirement-test part: {name}",
            component=True,
            **kwargs,
        )

    def make_item(quantity=10, **kwargs):
        return StockItem.objects.create(
            part=kwargs.pop("part", part),
            location=kwargs.pop("location", source),
            quantity=quantity,
            delete_on_deplete=False,
            **kwargs,
        )

    def make_api_client(roles=DEFAULT_ROLES):
        user_model = get_user_model()
        username = f"reqtest-{uuid4().hex}"
        user = user_model.objects.create_user(
            username=username,
            email=f"{username}@example.invalid",
            password=uuid4().hex,
            is_staff=True,
        )
        group = Group.objects.create(name=f"reqtest-{uuid4().hex}")
        user.groups.add(group)

        for role in roles:
            ruleset_name, permission = role.split(".", maxsplit=1)
            ruleset, _ = RuleSet.objects.get_or_create(
                group=group, name=ruleset_name
            )
            setattr(ruleset, f"can_{permission}", True)
            ruleset.save()

        client = APIClient()
        client.force_authenticate(user=user)
        return client, user

    api_client, user = make_api_client()

    return SimpleNamespace(
        part=part,
        source=source,
        destination=destination,
        user=user,
        api_client=api_client,
        make_part=make_part,
        make_item=make_item,
        make_api_client=make_api_client,
    )
