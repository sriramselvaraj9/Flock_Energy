# Legacy Portal Protocol Analysis: Urja Meter Ops

This document details the internal protocol, routing mechanisms, and API endpoints of the legacy **Urja Meter Ops** portal (`https://urja-ops.flockenergy.tech`), as discovered during reverse-engineering.

---

## 1. Authentication & Session Management

The legacy portal utilizes **Better Auth** for session management:
- **Login Endpoint**: `/login` (POST)
- **Authentication Credentials**: Expects form parameters `email` and `password`.
- **Session Token**: On successful login, the server sets a secure cookie named `__Secure-better-auth.session_token`.
- **Auth Checking**: SvelteKit handles routing. If a user tries to access a protected page (e.g. `/meters` or `/transformers`) without a valid session token, the server returns a `302 Redirect` to `/login` or a JSON redirect response:
  ```json
  {"type":"redirect","status":303,"location":"/meters"}
  ```

### SvelteKit CSRF Protection
SvelteKit enforces built-in CSRF checks for form POST actions. When making programmatic requests to the `/login` form action, standard browser headers must be provided:
- **`Origin`**: Must be set to `https://urja-ops.flockenergy.tech`
- **`Referer`**: Must be set to `https://urja-ops.flockenergy.tech/login`
Failing to supply these headers results in a `403 Forbidden` with the body `Cross-site POST form submissions are forbidden`.

---

## 2. Page Routing & State Delivery

The portal uses SvelteKit's layout-based client-side routing. The primary page routes are:
- `/` — Redirects to `/login` (unauthenticated) or `/meters` (authenticated).
- `/login` — Form for authentication.
- `/meters` — Lists smart meters.
- `/meters/[id]` — Individual meter details explorer.
- `/transformers` — Lists distribution transformers.

When these pages are requested directly from the browser (e.g. a page refresh), SvelteKit embeds the preloaded route data (the result of the server-side `load` function) inside the HTML source as a JSON-like array within a `<script>` tag:
```javascript
kit.start(app, element, {
    node_ids: [0, 2, 5],
    data: [null, {type: "data", data: {user: {...}}}, {type: "data", data: {meterId: "J100000", detail: {...}, hierarchy: {...}}}],
    ...
});
```

When navigating client-side, the SvelteKit router requests the page data dynamically by fetching `/[route]/__data.json` (e.g. `/meters/J100000/__data.json`). The server responds with SvelteKit's custom serialization format (`devalue`).

---

## 3. Internal REST & RPC Endpoints

Behind the pages, the SvelteKit frontend fetches data from several internal backend APIs. All of these require a valid `__Secure-better-auth.session_token` cookie.

### A. Meter Search API
- **Endpoint**: `/portal/meters/search`
- **Method**: `GET`
- **Query Params**:
  - `q`: Search query string (filters by meter ID or serial number).
  - `page`: Page index (1-based).
- **MIME Type**: `application/json`
- **Response Structure**:
  ```json
  {
    "data": [
      {
        "meterId": "J100000",
        "serialNo": "SE33962",
        "make": "HPL",
        "phaseType": "single",
        "installStatus": "Decommissioned",
        "dtCode": "DT-001"
      }
    ],
    "total": 403
  }
  ```

### B. Meter Coordinates (Geo) API
- **Endpoint**: `/portal/meters/{meter_id}/geo`
- **Method**: `GET`
- **Response Structure**:
  ```json
  {
    "data": {
      "latitude": "26.938961002479868",
      "longitude": "75.83095696146852"
    }
  }
  ```

### C. Meter Telemetry / Energy Readings API
- **Endpoint**: `/portal/meters/{meter_id}/energy`
- **Method**: `GET`
- **Response Structure**: Returns recent consumption readings (typically 300+ records in 30-minute intervals).
  ```json
  {
    "data": [
      {
        "timestamp": "23/06/2026 23:30",
        "kwh": "48438.74",
        "kvah": "52313.84",
        "voltR": "226"
      }
    ]
  }
  ```

### D. Distribution Transformers (DT) API
- **Endpoint**: `/portal/dts`
- **Method**: `GET`
- **Query Params**:
  - `page`: Page index (1-based, 20 items per page).
- **Response Structure**:
  ```json
  {
    "data": [
      {
        "code": "DT-001",
        "name": "Malviya Nagar DT 1",
        "feederCode": "F-001",
        "capacityKva": 100
      }
    ],
    "total": 40
  }
  ```

---

## 4. Bulk Data Export (HMAC Signed)

The legacy portal includes a hidden bulk data export endpoint that downloads the complete nameplate, coordinate, and hierarchical topology of *all 403 meters at once*.

### Step 1: Obtain the Signing Secret
The client makes a GET request to `/portal/keys` to retrieve the current HMAC signing key:
```json
{
  "data": {
    "signingSecret": "I3dZPPf5CgTp7JyGNMI8i6z8LFR7TmSR"
  }
}
```

### Step 2: Sign the Request
The client computes an HMAC-SHA256 signature. The signature is generated over a newline-separated string formatting the request details and a current unix timestamp:
```
GET
/portal/export
page=1
1784801057
```
**String Pattern**: `{method}\n{path}\n{query_string}\n{timestamp_seconds}`

The HMAC-SHA256 signature is calculated using the `signingSecret` as the key and is formatted as a 64-character hexadecimal string.

### Step 3: Fetch Export Data
The client requests the export endpoint:
- **Endpoint**: `/portal/export?page=1`
- **Method**: `GET`
- **Headers**:
  - `x-timestamp`: `{timestamp_seconds}`
  - `x-signature`: `{hexadecimal_signature}`
- **Response**: A complete array of all meters in the database with coordinates, nameplates, and their full grid hierarchies:
  ```json
  {
    "data": [
      {
        "meterId": "J100000",
        "serialNo": "SE33962",
        "make": "HPL",
        "phaseType": "single",
        "installStatus": "Decommissioned",
        "installType": "Whole Current",
        "build": "legacy",
        "dtCode": "DT-001",
        "hierarchy": {
          "zone": { "name": "Jaipur Zone 1", "code": "Z-01" },
          "circle": { "name": "Circle 1", "code": "C-01" },
          "division": { "name": "Division 1", "code": "D-01" },
          "subdivision": { "name": "Subdivision 1", "code": "SD-01" },
          "substation": { "name": "Substation 1", "code": "SS-01" },
          "feeder": { "name": "Feeder 1", "code": "F-001" },
          "dt": { "name": "Malviya Nagar DT 1", "code": "DT-001" }
        },
        "geo": {
          "lat": 26.938961002479868,
          "lng": 75.83095696146852
        }
      }
    ],
    "total": 403
  }
  ```
