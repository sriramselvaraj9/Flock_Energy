import pytest
from fastapi.testclient import TestClient
from main import app, db

@pytest.fixture
def client():
    # Since our database has been synced in main.py startup lifespan, we have data.
    # We can test with the actual running test client.
    with TestClient(app) as c:
        yield c

def test_api_health(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert "legacy_portal_connected" in data
    assert "last_sync_time" in data

def test_api_meters_list(client):
    response = client.get("/api/v1/meters?page=1&page_size=5")
    assert response.status_code == 200
    data = response.json()
    assert "total" in data
    assert "data" in data
    assert len(data["data"]) <= 5
    if data["data"]:
        meter = data["data"][0]
        assert "meterId" in meter
        assert "serialNo" in meter

def test_api_single_meter_detail(client):
    # Retrieve a valid meter ID from catalog
    list_resp = client.get("/api/v1/meters?page=1&page_size=1")
    meters = list_resp.json()["data"]
    if not meters:
        pytest.skip("No meters found in cache database to test details.")
        
    target_id = meters[0]["meterId"]
    detail_resp = client.get(f"/api/v1/meters/{target_id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["meterId"] == target_id
    assert "serialNo" in detail
    assert "make" in detail

def test_api_invalid_meter_detail(client):
    response = client.get("/api/v1/meters/NON_EXISTENT_METER_ID_123")
    assert response.status_code == 404
    assert response.json()["detail"] == "Meter with ID NON_EXISTENT_METER_ID_123 not found."

def test_api_transformers(client):
    response = client.get("/api/v1/transformers?page=1&page_size=5")
    assert response.status_code == 200
    data = response.json()
    assert "total" in data
    assert "data" in data
    assert len(data["data"]) <= 5

def test_api_network_hierarchy(client):
    response = client.get("/api/v1/network/hierarchy")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)
    if data:
        # Check first zone node
        zone = data[0]
        assert "code" in zone
        assert "name" in zone
        assert "circles" in zone

def test_api_spatial_search_validation(client):
    # missing radius
    response = client.get("/api/v1/meters?near_lat=26.9389&near_lng=75.8309")
    assert response.status_code == 400
    assert "must all be provided" in response.json()["detail"]
