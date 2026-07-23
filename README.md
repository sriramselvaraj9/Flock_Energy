# Urja Meter Ops — Clean API Service & Operational Dashboard

This project is a clean, documented, production-ready API proxy service and interactive operations control center built in front of the legacy **Urja Meter Ops** portal.

It features a high-performance **local SQLite caching layer** which enables sub-millisecond catalog searches, multi-dimensional filtering, geo-spatial proximity lookup, and full grid hierarchy reconstruction, while lazy-loading and caching telemetry consumption graphs to avoid overloading the legacy portal.

---

## Key Artifacts & Protocols
- 📘 **Protocol Analysis**: [PROTOCOL.md](file:///c:/Nxt/Flock%20Energy/PROTOCOL.md) — Under-the-hood analysis of the legacy portal (routing, auth, CSRF, and HMAC bulk signatures).
- 📜 **OpenAPI Schema**: [openapi.json](file:///c:/Nxt/Flock%20Energy/openapi.json) — Complete OpenAPI 3.x schema of our clean proxy API.
- 💭 **Self Reflection**: [REFLECTION.md](file:///c:/Nxt/Flock%20Energy/REFLECTION.md) — Technical self-criticism, assumptions, difficulties, and engineering lessons.

---

## 🏗️ Architecture & Component Design

The service is built on a decoupled architecture using **Python 3.13**, **FastAPI**, and **SQLite**:

```mermaid
graph TD
    Client[Client / Web Browser] -->|REST API & Dashboard| API[FastAPI Server: main.py]
    API -->|SQL Queries| DB[(SQLite Cache: urja_cache.db)]
    API -->|On-Demand Consumption| PC[Portal Client: portal_client.py]
    PC -->|Live Telemetry / Auth| Legacy[Legacy Urja Ops Portal]
    Sync[Sync Engine: sync.py] -->|Bulk Export / Signatures| Legacy
    Sync -->|Bulk Inserts| DB
```

### Core Components
1. **API Gateway ([main.py](file:///c:/Nxt/Flock%20Energy/main.py))**: Handles routing, Pydantic data validations, caching controls, and background tasks.
2. **Legacy Portal Client ([portal_client.py](file:///c:/Nxt/Flock%20Energy/portal_client.py))**: Manages session cookies, logs in automatically on session expiration, generates HMAC signatures for export endpoints, and fetches live JSON data.
3. **Database Manager ([database.py](file:///c:/Nxt/Flock%20Energy/database.py))**: Manages database schemas, handles atomic transactions, registers a custom Python function in SQLite for **Haversine Geo-Proximity** calculation, and constructs the **Network Hierarchy tree**.
4. **Sync Engine ([sync.py](file:///c:/Nxt/Flock%20Energy/sync.py))**: Authenticates, gets the signing secret, calculates the signature, and pulls DTs and bulk meter datasets at startup or in the background.
5. **Operational Control Dashboard ([dashboard/index.html](file:///c:/Nxt/Flock%20Energy/dashboard/index.html))**: A sleek, dark-themed operations dashboard serving metrics visualizations, coordinate indicators, expandable tree navigation, and live consumption chart telemetry.

---

## ⚡ Setup & Execution Guide

### Prerequisites
- Python 3.13 or newer installed.

### 1. Install Dependencies
Open a terminal in the project directory and run:
```bash
pip install -r requirements.txt
```

### 2. Run the API Service & Dashboard
Start the local development server:
```bash
uvicorn main:app --reload
```
Once started:
- **Operations Dashboard**: Access at `http://127.0.0.1:8000/` (automatically serves the UI).
- **Interactive Swagger Docs**: Access at `http://127.0.0.1:8000/docs` to test endpoints.
- **Redoc Documentation**: Access at `http://127.0.0.1:8000/redoc`.

> [!NOTE]
> On server startup, the app checks if `urja_cache.db` is empty. If it is, it automatically runs an initial synchronization process to download the full catalog from the legacy portal. No manual sync is required!

### 3. Run Automated Tests
Execute the Pytest test suite to verify client authentication, database schemas, spatial calculations, and FastAPI endpoints:
```bash
python -m pytest -v
```

---

## 📡 REST API Documentation

All endpoints are prefix-routed under `/api/v1`.

### 1. Meters
- `GET /api/v1/meters`: Retrieve a list of meters.
  - Query parameters:
    - `q`: Search by meter ID or serial number.
    - `make`: Filter by manufacturer (e.g. `HPL`, `Genus`).
    - `phase`: Filter by phase type (`single`, `three`).
    - `status`: Filter by installation status (`Installed`, `Decommissioned`, `Damaged`).
    - `dt_code`: Filter by transformer code (e.g. `DT-001`).
    - `near_lat`, `near_lng`, `radius_km`: Spatial distance filtering (find meters within `radius_km` of coordinates).
    - `page`, `page_size`: Pagination parameters.
- `GET /api/v1/meters/{id}`: Detailed nameplate, coordinates, and hierarchical mapping of a single meter.
- `GET /api/v1/meters/{id}/readings`: Telemetry readings for a meter. Checks local cache first; on miss, fetches live data from the portal and caches it for a configurable TTL (default 5 minutes).

### 2. Transformers
- `GET /api/v1/transformers`: List and paginate Distribution Transformers (DTs).
- `GET /api/v1/transformers/{code}`: Details of a specific transformer and a list of all connected meters.

### 3. Grid Topology Hierarchy
- `GET /api/v1/network/hierarchy`: Reconstructs and returns the full multi-tier grid structure:
  `Zone` ➔ `Circle` ➔ `Division` ➔ `Subdivision` ➔ `Substation` ➔ `Feeder` ➔ `Transformer (DT)` ➔ `Connected Meters`.

---

## 🛠️ Design Decisions & Trade-Offs

### SQLite Caching for Catalog Metadata
- **Trade-off**: Memory/Disk storage vs Portal network overhead.
- **Decision**: Because the inventory (403 meters, 40 DTs) is small, caching it locally in SQLite was a highly optimal decision. It reduces API response times to **< 5ms**, allows advanced relational querying and spatial distance search that the portal cannot do, and prevents hammering the legacy portal's endpoints.
- **Scalability Note**: For a real deployment with 1,000,000 meters, this approach would struggle during initial sync. We would change this to run incremental updates using timestamp cursor offsets, and implement a spatial index (such as SQLite's R-Tree extension) for geo queries.

### On-Demand Telemetry Caching
- **Trade-off**: Freshness vs Sync speed.
- **Decision**: Daily consumption records are larger (~300+ entries per meter). Rather than downloading all 135,000+ entries at boot, we lazy-load them when an operator requests details for a specific meter, caching them in SQLite with a 5-minute TTL. This preserves the responsiveness of the main catalog sync while ensuring telemetric accuracy.

### Auto-Reauthentication
- **Trade-off**: Authentication state stability.
- **Decision**: The portal client automatically tracks session redirects or 401s, re-authenticating with the portal in the background when the session expires, making it robust for long-running deployments.
