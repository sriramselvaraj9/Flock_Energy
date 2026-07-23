import os
import logging
from typing import Optional, List
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, BackgroundTasks, Depends
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from database import DatabaseManager
from portal_client import PortalClient
from sync import run_sync

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("api")

# Database & Client Singletons
db = DatabaseManager()
portal = PortalClient()

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Start up logic: verify legacy portal connectivity and populate cache if empty."""
    logger.info("Initializing Urja Meter Ops API Service...")
    
    # Check if cache is empty
    last_sync = db.get_last_sync_time()
    if last_sync == 0.0:
        logger.info("SQLite cache database is empty. Triggering initial sync on startup...")
        # Run sync synchronously on startup so the app is immediately usable
        success = run_sync(db, portal)
        if not success:
            logger.error("Initial sync on startup failed. The API will serve empty data until a successful sync.")
    else:
        logger.info(f"Loaded database cache. Last sync was at timestamp {last_sync}")
        # Test connection in background
        if not portal.test_connection():
            logger.warning("Could not reach legacy portal at startup. Serving data from local cache.")
            
    yield
    logger.info("Shutting down Urja Meter Ops API Service...")

app = FastAPI(
    title="Urja Meter Ops API",
    description="A clean, cached API proxy service over the legacy Urja Meter Ops portal, including network hierarchy reconstruction and custom querying.",
    version="1.0.0",
    lifespan=lifespan
)

# --- Pydantic Schemas ---

class StatusResponse(BaseModel):
    status: str
    legacy_portal_connected: bool
    last_sync_time: float

class MeterDetail(BaseModel):
    meterId: str
    serialNo: str
    make: str
    phaseType: str
    installStatus: str
    installType: Optional[str]
    build: Optional[str]
    dtCode: Optional[str]
    lat: Optional[float]
    lng: Optional[float]
    zoneName: Optional[str] = Field(None, alias="zone_name")
    circleName: Optional[str] = Field(None, alias="circle_name")
    divisionName: Optional[str] = Field(None, alias="division_name")
    subdivisionName: Optional[str] = Field(None, alias="subdivision_name")
    substationName: Optional[str] = Field(None, alias="substation_name")
    feederName: Optional[str] = Field(None, alias="feeder_name")
    dtName: Optional[str] = Field(None, alias="dt_name")

    class Config:
        populate_by_name = True

class ReadingSchema(BaseModel):
    timestamp: str
    kwh: Optional[float]
    kvah: Optional[float]
    voltR: Optional[int] = Field(None, alias="volt_r")

    class Config:
        populate_by_name = True

class MeterListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    data: List[MeterDetail]

class TransformerDetail(BaseModel):
    code: str
    name: str
    feederCode: str = Field(None, alias="feeder_code")
    capacityKva: float = Field(None, alias="capacity_kva")

    class Config:
        populate_by_name = True

class TransformerListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    data: List[TransformerDetail]

class TransformerWithMeters(BaseModel):
    transformer: TransformerDetail
    meters: List[MeterDetail]

# --- API Routes ---

@app.get("/api/v1/health", response_model=StatusResponse, tags=["System"])
def health_check():
    """Verify legacy portal connectivity and local cache status."""
    connected = portal.test_connection()
    last_sync = db.get_last_sync_time()
    return {
        "status": "healthy",
        "legacy_portal_connected": connected,
        "last_sync_time": last_sync
    }

@app.post("/api/v1/sync", tags=["System"])
def trigger_sync(background_tasks: BackgroundTasks):
    """Force run a sync in the background to update metadata."""
    background_tasks.add_task(run_sync, db, portal)
    return {"message": "Sync triggered in background."}

@app.get("/api/v1/meters", response_model=MeterListResponse, tags=["Meters"])
def get_meters(
    q: Optional[str] = Query(None, description="Search by meter ID or serial number"),
    make: Optional[str] = Query(None, description="Filter by make/manufacturer"),
    phase: Optional[str] = Query(None, description="Filter by phase type (single/three)"),
    status: Optional[str] = Query(None, description="Filter by installation status"),
    dt_code: Optional[str] = Query(None, alias="dt_code", description="Filter by DT code"),
    near_lat: Optional[float] = Query(None, alias="near_lat", description="GPS Latitude for distance filtering"),
    near_lng: Optional[float] = Query(None, alias="near_lng", description="GPS Longitude for distance filtering"),
    radius_km: Optional[float] = Query(None, alias="radius_km", description="Search radius in kilometers"),
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, alias="page_size", description="Items per page")
):
    """
    List, search, and filter meters. 
    Supports spatial search if `near_lat`, `near_lng`, and `radius_km` are provided.
    """
    # Validate spatial parameters
    if (near_lat is not None or near_lng is not None or radius_km is not None) and not (near_lat is not None and near_lng is not None and radius_km is not None):
        raise HTTPException(status_code=400, detail="For spatial search, near_lat, near_lng, and radius_km must all be provided.")

    result = db.query_meters(
        q=q, make=make, phase=phase, status=status, dt_code=dt_code,
        near_lat=near_lat, near_lng=near_lng, radius_km=radius_km,
        page=page, page_size=page_size
    )
    
    # Map model output to Pydantic alias formats
    mapped_data = []
    for m in result["data"]:
        mapped_data.append(MeterDetail(
            meterId=m["meter_id"],
            serialNo=m["serial_no"],
            make=m["make"],
            phaseType=m["phase_type"],
            installStatus=m["install_status"],
            installType=m["install_type"],
            build=m["build"],
            dtCode=m["dt_code"],
            lat=m["lat"],
            lng=m["lng"],
            zone_name=m["zone_name"],
            circle_name=m["circle_name"],
            division_name=m["division_name"],
            subdivision_name=m["subdivision_name"],
            substation_name=m["substation_name"],
            feeder_name=m["feeder_name"],
            dt_name=m["dt_name"]
        ))

    return {
        "total": result["total"],
        "page": page,
        "page_size": page_size,
        "data": mapped_data
    }

@app.get("/api/v1/meters/{id}", response_model=MeterDetail, tags=["Meters"])
def get_meter_by_id(id: str):
    """Retrieve detailed nameplate and hierarchy info for a single meter."""
    m = db.get_meter(id)
    if not m:
        raise HTTPException(status_code=404, detail=f"Meter with ID {id} not found.")
        
    return MeterDetail(
        meterId=m["meter_id"],
        serialNo=m["serial_no"],
        make=m["make"],
        phaseType=m["phase_type"],
        installStatus=m["install_status"],
        installType=m["install_type"],
        build=m["build"],
        dtCode=m["dt_code"],
        lat=m["lat"],
        lng=m["lng"],
        zone_name=m["zone_name"],
        circle_name=m["circle_name"],
        division_name=m["division_name"],
        subdivision_name=m["subdivision_name"],
        substation_name=m["substation_name"],
        feeder_name=m["feeder_name"],
        dt_name=m["dt_name"]
    )

@app.get("/api/v1/meters/{id}/readings", response_model=List[ReadingSchema], tags=["Meters"])
def get_meter_readings(id: str, ttl: int = Query(300, description="Cache TTL in seconds (default 5 minutes)")):
    """
    Get consumption history for a meter.
    First checks the local SQLite cache database. On a cache miss or expired TTL, 
    it fetches live readings from the legacy portal and populates the cache.
    """
    # Verify meter exists in catalog
    m = db.get_meter(id)
    if not m:
        raise HTTPException(status_code=404, detail=f"Meter with ID {id} not found.")

    # Try cache
    readings = db.get_readings_cache(id, ttl_seconds=ttl)
    if readings is not None:
        logger.info(f"Serving energy readings for meter {id} from cache.")
        return [ReadingSchema(
            timestamp=r["timestamp"],
            kwh=r["kwh"],
            kvah=r["kvah"],
            volt_r=r["volt_r"]
        ) for r in readings]

    # Cache miss: fetch from portal
    logger.info(f"Cache miss/expire for meter {id}. Fetching live readings from portal...")
    try:
        live_readings = portal.get_meter_energy(id)
        # Cache live data
        db.cache_readings(id, live_readings)
        
        # Re-fetch from cache to get uniform format
        readings = db.get_readings_cache(id, ttl_seconds=ttl)
        return [ReadingSchema(
            timestamp=r["timestamp"],
            kwh=r["kwh"],
            kvah=r["kvah"],
            volt_r=r["volt_r"]
        ) for r in readings]
    except Exception as e:
        logger.error(f"Error fetching live readings for meter {id}: {e}")
        # Fallback to expired cache if available rather than erroring out
        expired_readings = db.get_readings_cache(id, ttl_seconds=9999999)
        if expired_readings:
            logger.warning(f"Serving expired cache readings for meter {id} as fallback.")
            return [ReadingSchema(
                timestamp=r["timestamp"],
                kwh=r["kwh"],
                kvah=r["kvah"],
                volt_r=r["volt_r"]
            ) for r in expired_readings]
        raise HTTPException(status_code=502, detail="Failed to fetch consumption data from legacy portal.")

@app.get("/api/v1/transformers", response_model=TransformerListResponse, tags=["Transformers"])
def get_transformers(
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, alias="page_size", description="Items per page")
):
    """List and paginate Distribution Transformers (DTs)."""
    result = db.query_transformers(page=page, page_size=page_size)
    mapped_data = [
        TransformerDetail(
            code=t["code"],
            name=t["name"],
            feeder_code=t["feeder_code"],
            capacity_kva=t["capacity_kva"]
        ) for t in result["data"]
    ]
    return {
        "total": result["total"],
        "page": page,
        "page_size": page_size,
        "data": mapped_data
    }

@app.get("/api/v1/transformers/{code}", response_model=TransformerWithMeters, tags=["Transformers"])
def get_transformer_by_code(code: str):
    """Retrieve details of a specific transformer and list all meters connected to it."""
    t = db.get_transformer(code)
    if not t:
        raise HTTPException(status_code=404, detail=f"Transformer with code {code} not found.")

    meters = db.get_meters_for_transformer(code)
    mapped_meters = [
        MeterDetail(
            meterId=m["meter_id"],
            serialNo=m["serial_no"],
            make=m["make"],
            phaseType=m["phase_type"],
            installStatus=m["install_status"],
            installType=m["install_type"],
            build=m["build"],
            dtCode=m["dt_code"],
            lat=m["lat"],
            lng=m["lng"],
            zone_name=m["zone_name"],
            circle_name=m["circle_name"],
            division_name=m["division_name"],
            subdivision_name=m["subdivision_name"],
            substation_name=m["substation_name"],
            feeder_name=m["feeder_name"],
            dt_name=m["dt_name"]
        ) for m in meters
    ]

    return {
        "transformer": TransformerDetail(
            code=t["code"],
            name=t["name"],
            feeder_code=t["feeder_code"],
            capacity_kva=t["capacity_kva"]
        ),
        "meters": mapped_meters
    }

@app.get("/api/v1/network/hierarchy", tags=["Network Hierarchy"])
def get_network_hierarchy():
    """
    Get the complete network hierarchy tree.
    Reconstructs the multi-tiered grid tree structure: 
    Zone -> Circle -> Division -> Subdivision -> Sub Station -> Feeder -> DT -> Meters.
    """
    try:
        return db.get_network_hierarchy()
    except Exception as e:
        logger.exception("Failed to build network hierarchy tree.")
        raise HTTPException(status_code=500, detail="Error generating network hierarchy.")

# --- Serve Modern Dashboard Client ---

@app.get("/", response_class=HTMLResponse, tags=["Dashboard"])
def get_dashboard():
    """Serve the single-page modern web client dashboard."""
    # We will build and write the HTML directly or read it from dashboard/index.html
    html_path = os.path.join(os.path.dirname(__file__), "dashboard", "index.html")
    if os.path.exists(html_path):
        with open(html_path, "r", encoding="utf-8") as f:
            return HTMLResponse(content=f.read(), status_code=200)
    
    # Fallback placeholder if dashboard file not found
    return HTMLResponse(content="<h1>Urja Meter Ops Dashboard</h1><p>Dashboard file not found. API endpoints are fully active.</p>", status_code=404)
