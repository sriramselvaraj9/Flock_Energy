import pytest
import os
from database import DatabaseManager, haversine_distance

TEST_DB_PATH = "test_urja_cache.db"

@pytest.fixture
def db_manager():
    # Setup test database
    if os.path.exists(TEST_DB_PATH):
        os.remove(TEST_DB_PATH)
    
    db = DatabaseManager(TEST_DB_PATH)
    yield db
    
    # Cleanup test database
    if os.path.exists(TEST_DB_PATH):
        os.remove(TEST_DB_PATH)

def test_haversine_distance():
    # Test distance between Jaipur (26.9124, 75.7873) and Delhi (28.6139, 77.2090)
    # Approx distance is ~238 km
    dist = haversine_distance(26.9124, 75.7873, 28.6139, 77.2090)
    assert 230 <= dist <= 245
    
    # Zero distance
    assert haversine_distance(26.9124, 75.7873, 26.9124, 75.7873) == 0.0

def test_db_setup(db_manager):
    assert os.path.exists(TEST_DB_PATH)

def test_insert_and_query_meters(db_manager):
    mock_meters = [
        {
            "meterId": "M101",
            "serialNo": "SE123",
            "make": "HPL",
            "phaseType": "single",
            "installStatus": "Installed",
            "installType": "WC",
            "build": "legacy",
            "dtCode": "DT-001",
            "geo": {"lat": 26.9389, "lng": 75.8309},
            "hierarchy": {
                "zone": {"name": "Jaipur Zone 1", "code": "Z-01"},
                "circle": {"name": "Circle 1", "code": "C-01"},
                "division": {"name": "Division 1", "code": "D-01"},
                "subdivision": {"name": "Subdivision 1", "code": "SD-01"},
                "substation": {"name": "Substation 1", "code": "SS-01"},
                "feeder": {"name": "Feeder 1", "code": "F-001"},
                "dt": {"name": "Malviya Nagar DT 1", "code": "DT-001"}
            }
        },
        {
            "meterId": "M102",
            "serialNo": "SE456",
            "make": "Genus",
            "phaseType": "three",
            "installStatus": "Decommissioned",
            "installType": "LT",
            "build": "smart",
            "dtCode": "DT-002",
            "geo": {"lat": 26.9500, "lng": 75.8400},
            "hierarchy": {
                "zone": {"name": "Jaipur Zone 1", "code": "Z-01"},
                "circle": {"name": "Circle 1", "code": "C-01"},
                "division": {"name": "Division 1", "code": "D-01"}
            }
        }
    ]
    
    db_manager.insert_meters_bulk(mock_meters)
    
    # Verify detail fetch
    m1 = db_manager.get_meter("M101")
    assert m1 is not None
    assert m1["serial_no"] == "SE123"
    assert m1["make"] == "HPL"
    assert m1["zone_name"] == "Jaipur Zone 1"
    
    # Test query filters
    res = db_manager.query_meters(make="Genus")
    assert res["total"] == 1
    assert res["data"][0]["meter_id"] == "M102"
    
    res_status = db_manager.query_meters(status="Installed")
    assert res_status["total"] == 1
    assert res_status["data"][0]["meter_id"] == "M101"

    # Test search query keyword
    res_search = db_manager.query_meters(q="SE12")
    assert res_search["total"] == 1
    assert res_search["data"][0]["meter_id"] == "M101"

def test_spatial_query(db_manager):
    # Setup meters at specific coordinates
    # Center: 26.9389, 75.8309
    mock_meters = [
        # Very close (~0 km away)
        {
            "meterId": "M-CLOSE",
            "serialNo": "SEC1",
            "make": "HPL",
            "phaseType": "single",
            "installStatus": "Installed",
            "geo": {"lat": 26.9389, "lng": 75.8309}
        },
        # Medium distance (~1.2 km away)
        {
            "meterId": "M-MID",
            "serialNo": "SEC2",
            "make": "HPL",
            "phaseType": "single",
            "installStatus": "Installed",
            "geo": {"lat": 26.9489, "lng": 75.8309}
        },
        # Far away (~5 km away)
        {
            "meterId": "M-FAR",
            "serialNo": "SEC3",
            "make": "HPL",
            "phaseType": "single",
            "installStatus": "Installed",
            "geo": {"lat": 26.9889, "lng": 75.8309}
        }
    ]
    
    db_manager.insert_meters_bulk(mock_meters)
    
    # Query within 2km radius
    res = db_manager.query_meters(near_lat=26.9389, near_lng=75.8309, radius_km=2.0)
    assert res["total"] == 2
    ids = [m["meter_id"] for m in res["data"]]
    assert "M-CLOSE" in ids
    assert "M-MID" in ids
    assert "M-FAR" not in ids
    
    # Closest should be first (sorted by distance)
    assert res["data"][0]["meter_id"] == "M-CLOSE"
