"""Tests for app.py's HTTP component-table endpoint.

Components
----------
- how: How is the HTTP app checked?
- how_parent: iacs_interface_tests
"""
import pytest
from fastapi.testclient import TestClient

from app import app
from emc2p.utils import get_id


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_view_requirement_priority(client):
    """Test that we can call the API to view the requirements
    component for the active registry.
    """

    # Make the call to the API
    resp = client.get("/api/view/requirement_priority")
    assert resp.status_code == 200
    data = resp.json()

    # Check that the foundational requirement for iacs is in the requirements view
    filepath = "iacs/iacs_manifest/iacs.yaml"
    path = "iacs.be_a_powerful_tool_for_solutions_architecture"
    test_entity_id = get_id(filepath, path)
    for record in data:

        if record["entity_id"] != test_entity_id:
            continue

        assert record["requirement_priority.type"] == "functional"
        assert record["requirement_priority.value"] == 0.5


def test_view_multiple_component_types(client):
    """Test that slash-separated component types are inner-joined by entity_id."""
    resp = client.get("/api/view/description/requirement_priority")
    assert resp.status_code == 200
    data = resp.json()

    assert len(data) > 0
    record = data[0]
    assert "description.value" in record
    assert "requirement_priority.value" in record


def test_view_specific_field(client):
    """Test that individual dotted fields can be requested via the API."""
    resp = client.get("/api/view/requirement_priority.value")
    assert resp.status_code == 200
    data = resp.json()

    filepath = "iacs/iacs_manifest/iacs.yaml"
    path = "iacs.be_a_powerful_tool_for_solutions_architecture"
    test_entity_id = get_id(filepath, path)
    for record in data:

        if record["entity_id"] != test_entity_id:
            continue

        assert record["requirement_priority.value"] == 0.5
        assert "requirement_priority.type" not in record
