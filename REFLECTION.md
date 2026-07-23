# Project Reflection: Urja Meter Ops API

Here is a reflection on the design decisions, difficulties, mistakes, and architectural trade-offs encountered while building this service.

---

### 1. What assumptions did you make?
- **Metadata Volatility**: We assumed that the electrical network topology (zones, substations, feeders, and transformers) and the meter catalog metadata (serial numbers, makes, phases) change infrequently (on the scale of hours or days, not seconds). This justified syncing and indexing metadata in bulk to an SQLite cache database, rather than querying the legacy portal on every single request.
- **Consumption Data Freshness**: We assumed that operations teams require relatively fresh consumption data when looking up specific meters. To balance load on the legacy portal with data freshness, we set a 5-minute cache TTL for individual meter energy readings.
- **Spatial Coordinates**: We assumed the latitude and longitude fields provided in the geo endpoints were standard WGS84 decimal degrees, which allowed us to register and run a standard mathematical Haversine distance formula in SQLite.

---

### 2. Which part was the most difficult, and how did you get unstuck?
- **The Difficulty**: Decoupling the legacy SvelteKit frontend routing to map out correct POST endpoints was the trickiest part. When we initially posted to the portal's base URL (`/`), it rejected our request with `405 Method Not Allowed` or `403 Forbidden` due to CSRF check failures.
- **How We Got Unstuck**: We downloaded SvelteKit's client-side javascript chunks (such as `node_7.js` and `app.js`) and parsed their minified routes. This revealed that the sign-in form was bound to the `/login` route, and that SvelteKit intercepts form submissions to append `x-sveltekit-action: true` and check origin headers. Correcting the POST destination to `/login` and supplying explicit browser-like `Origin`/`Referer` headers successfully completed the authentication handshake.

---

### 3. If you had another day, what would you improve?
- **Active Session Keeper**: The client currently re-logs in on-demand if it hits a 401/403 or redirect. With more time, we would implement a background worker thread that pings the portal every 10 minutes to verify cookie viability and keep the session active preemptively.
- **Advanced Query Indexes**: We would add database indexes on columns frequently used in WHERE queries (such as `make`, `phase_type`, `install_status`, and `dt_code`) to ensure sub-millisecond query performance at higher data scales.
- **Visual E2E Testing**: We would write frontend visual tests using Playwright/Cypress for the interactive dashboard client to verify search filters, hierarchy tree rendering, and Chart.js animations.

---

### 4. What mistake did you make while solving this?
- **Initial POST routing**: We spent 15 minutes trying to POST to the base domain `https://urja-ops.flockenergy.tech/` (expecting standard HTML form submission redirects) instead of targeting `/login` directly. SvelteKit's routing system returns a strict 405 for POSTs to layouts that do not define default actions.
- **Hierarchy Mapping Key Error**: When structuring the multi-tiered grid tree dictionary in `database.py`, a copy-paste error led us to retrieve the substation node using the subdivision key (`substation = subdivision[sd_key]`), which resulted in a `KeyError`. We caught this immediately when running our Pytest integration tests and corrected it to `substation = subdivision[ss_key]`.

---

### 5. If you were reviewing your own submission, what would you criticise?
- **Startup Blocking Sync**: If the database is completely empty at startup, the FastAPI app blocks the main thread to run `run_sync` before serving traffic. While this ensures that client requests do not encounter empty tables, in a production container orchestrator (e.g. Kubernetes), this long startup time could cause readiness probe failures. A better pattern would be running the initial sync in a detached worker or init container, or serving a degraded state while syncing in the background.
- **Global Mutables**: The database manager and client singletons are initialized globally. While this is simple and effective for a single-file FastAPI server, it makes unit testing harder as tests can pollute the global states. A proper dependency injection framework (FastAPI's `Depends`) with a mocked client would be cleaner.
