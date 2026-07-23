import sqlite3
from contextlib import contextmanager
import math
import time
import os
import logging

logger = logging.getLogger(__name__)

DB_PATH = "urja_cache.db"

def haversine_distance(lat1, lon1, lat2, lon2):
    """Calculate the great-circle distance between two points in kilometers."""
    try:
        if lat1 is None or lon1 is None or lat2 is None or lon2 is None:
            return 999999.0
        # Convert decimal degrees to radians
        lat1, lon1, lat2, lon2 = map(math.radians, [float(lat1), float(lon1), float(lat2), float(lon2)])
        
        # Haversine formula
        dlon = lon2 - lon1
        dlat = lat2 - lat1
        a = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon/2)**2
        c = 2 * math.asin(math.sqrt(a))
        r = 6371.0 # Radius of earth in kilometers
        return c * r
    except Exception:
        return 999999.0

class DatabaseManager:
    def __init__(self, db_path=DB_PATH):
        self.db_path = db_path
        self._init_db()

    @contextmanager
    def get_connection(self):
        """Get database connection and register custom functions."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        # Register custom Haversine distance function in SQLite
        conn.create_function("haversine_distance", 4, haversine_distance)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self):
        """Create database tables if they do not exist."""
        with self.get_connection() as conn:
            # Create meters table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS meters (
                    meter_id TEXT PRIMARY KEY,
                    serial_no TEXT,
                    make TEXT,
                    phase_type TEXT,
                    install_status TEXT,
                    install_type TEXT,
                    build TEXT,
                    dt_code TEXT,
                    lat REAL,
                    lng REAL,
                    zone_name TEXT,
                    zone_code TEXT,
                    circle_name TEXT,
                    circle_code TEXT,
                    division_name TEXT,
                    division_code TEXT,
                    subdivision_name TEXT,
                    subdivision_code TEXT,
                    substation_name TEXT,
                    substation_code TEXT,
                    feeder_name TEXT,
                    feeder_code TEXT,
                    dt_name TEXT,
                    dt_code_hierarchy TEXT
                )
            """)

            # Create transformers table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS transformers (
                    code TEXT PRIMARY KEY,
                    name TEXT,
                    feeder_code TEXT,
                    capacity_kva REAL
                )
            """)

            # Create readings table for caching
            conn.execute("""
                CREATE TABLE IF NOT EXISTS readings (
                    meter_id TEXT,
                    timestamp TEXT,
                    kwh REAL,
                    kvah REAL,
                    volt_r INTEGER,
                    PRIMARY KEY (meter_id, timestamp)
                )
            """)

            # Create readings cache metadata to handle TTL
            conn.execute("""
                CREATE TABLE IF NOT EXISTS readings_cache_meta (
                    meter_id TEXT PRIMARY KEY,
                    last_updated REAL
                )
            """)

            # Create general sync metadata table
            conn.execute("""
                CREATE TABLE IF NOT EXISTS sync_meta (
                    key TEXT PRIMARY KEY,
                    last_sync REAL
                )
            """)
            conn.commit()

    def save_sync_time(self, key="metadata"):
        with self.get_connection() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO sync_meta (key, last_sync) VALUES (?, ?)",
                (key, time.time())
            )
            conn.commit()

    def get_last_sync_time(self, key="metadata"):
        with self.get_connection() as conn:
            row = conn.execute("SELECT last_sync FROM sync_meta WHERE key = ?", (key,)).fetchone()
            return row["last_sync"] if row else 0.0

    def insert_meters_bulk(self, meters_list):
        """Insert or replace meters in bulk."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            for m in meters_list:
                hierarchy = m.get("hierarchy", {})
                geo = m.get("geo", {})
                
                cursor.execute("""
                    INSERT OR REPLACE INTO meters (
                        meter_id, serial_no, make, phase_type, install_status, install_type, build, dt_code,
                        lat, lng,
                        zone_name, zone_code,
                        circle_name, circle_code,
                        division_name, division_code,
                        subdivision_name, subdivision_code,
                        substation_name, substation_code,
                        feeder_name, feeder_code,
                        dt_name, dt_code_hierarchy
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    m.get("meterId"),
                    m.get("serialNo"),
                    m.get("make"),
                    m.get("phaseType"),
                    m.get("installStatus"),
                    m.get("installType"),
                    m.get("build"),
                    m.get("dtCode"),
                    geo.get("lat"),
                    geo.get("lng"),
                    hierarchy.get("zone", {}).get("name"),
                    hierarchy.get("zone", {}).get("code"),
                    hierarchy.get("circle", {}).get("name"),
                    hierarchy.get("circle", {}).get("code"),
                    hierarchy.get("division", {}).get("name"),
                    hierarchy.get("division", {}).get("code"),
                    hierarchy.get("subdivision", {}).get("name"),
                    hierarchy.get("subdivision", {}).get("code"),
                    hierarchy.get("substation", {}).get("name"),
                    hierarchy.get("substation", {}).get("code"),
                    hierarchy.get("feeder", {}).get("name"),
                    hierarchy.get("feeder", {}).get("code"),
                    hierarchy.get("dt", {}).get("name"),
                    hierarchy.get("dt", {}).get("code")
                ))
            conn.commit()

    def insert_transformers_bulk(self, dts_list):
        """Insert or replace transformers in bulk."""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            for d in dts_list:
                cursor.execute("""
                    INSERT OR REPLACE INTO transformers (
                        code, name, feeder_code, capacity_kva
                    ) VALUES (?, ?, ?, ?)
                """, (
                    d.get("code"),
                    d.get("name"),
                    d.get("feederCode"),
                    d.get("capacityKva")
                ))
            conn.commit()

    def get_meter(self, meter_id):
        """Get detailed information of a single meter."""
        with self.get_connection() as conn:
            row = conn.execute("SELECT * FROM meters WHERE meter_id = ?", (meter_id,)).fetchone()
            if row:
                return dict(row)
            return None

    def get_transformer(self, code):
        """Get transformer by its code."""
        with self.get_connection() as conn:
            row = conn.execute("SELECT * FROM transformers WHERE code = ?", (code,)).fetchone()
            if row:
                return dict(row)
            return None

    def get_meters_for_transformer(self, dt_code):
        """Get all meters connected to a given transformer."""
        with self.get_connection() as conn:
            rows = conn.execute("SELECT * FROM meters WHERE dt_code = ?", (dt_code,)).fetchall()
            return [dict(r) for r in rows]

    def query_meters(self, q=None, make=None, phase=None, status=None, dt_code=None,
                     near_lat=None, near_lng=None, radius_km=None, page=1, page_size=20):
        """Query, search, filter, and paginate meters with optional geo-distance search."""
        params = []
        conditions = []

        if q:
            conditions.append("(meter_id LIKE ? OR serial_no LIKE ?)")
            params.append(f"%{q}%")
            params.append(f"%{q}%")
        
        if make:
            conditions.append("make = ?")
            params.append(make)
            
        if phase:
            conditions.append("phase_type = ?")
            params.append(phase)
            
        if status:
            conditions.append("install_status = ?")
            params.append(status)
            
        if dt_code:
            conditions.append("dt_code = ?")
            params.append(dt_code)

        # Base SELECT fields
        select_fields = "*"
        
        # Spatial filtering
        geo_filter_clause = None
        if near_lat is not None and near_lng is not None and radius_km is not None:
            select_fields = f"*, haversine_distance(lat, lng, ?, ?) AS distance"
            params.insert(0, float(near_lat))
            params.insert(1, float(near_lng))
            # Wrap the query in a CTE/subquery to filter by calculated distance alias
            geo_filter_clause = "distance <= ?"
            # Add to parameters that will go into WHERE clause
            # The radius parameter goes at the end of variables but before pagination
            
        where_clause = ""
        if conditions:
            where_clause = "WHERE " + " AND ".join(conditions)

        # Assemble counts and query
        with self.get_connection() as conn:
            if geo_filter_clause:
                # Wrap with a CTE for distance calculations
                sql_count = f"""
                    WITH geo_meters AS (
                        SELECT {select_fields} FROM meters {where_clause}
                    )
                    SELECT COUNT(*) as count FROM geo_meters WHERE {geo_filter_clause}
                """
                count_params = params.copy()
                count_params.append(float(radius_km))
                
                total = conn.execute(sql_count, count_params).fetchone()["count"]

                # Now query with pagination
                offset = (page - 1) * page_size
                sql_query = f"""
                    WITH geo_meters AS (
                        SELECT {select_fields} FROM meters {where_clause}
                    )
                    SELECT * FROM geo_meters WHERE {geo_filter_clause}
                    ORDER BY distance ASC
                    LIMIT ? OFFSET ?
                """
                query_params = params.copy()
                query_params.append(float(radius_km))
                query_params.append(page_size)
                query_params.append(offset)
                
                rows = conn.execute(sql_query, query_params).fetchall()
            else:
                sql_count = f"SELECT COUNT(*) as count FROM meters {where_clause}"
                total = conn.execute(sql_count, params).fetchone()["count"]

                offset = (page - 1) * page_size
                sql_query = f"SELECT {select_fields} FROM meters {where_clause} ORDER BY meter_id ASC LIMIT ? OFFSET ?"
                query_params = params.copy()
                query_params.append(page_size)
                query_params.append(offset)
                
                rows = conn.execute(sql_query, query_params).fetchall()

            return {
                "total": total,
                "data": [dict(r) for r in rows]
            }

    def query_transformers(self, page=1, page_size=20):
        """Query and paginate transformers."""
        offset = (page - 1) * page_size
        with self.get_connection() as conn:
            total = conn.execute("SELECT COUNT(*) as count FROM transformers").fetchone()["count"]
            rows = conn.execute("""
                SELECT * FROM transformers 
                ORDER BY code ASC 
                LIMIT ? OFFSET ?
            """, (page_size, offset)).fetchall()
            return {
                "total": total,
                "data": [dict(r) for r in rows]
            }

    def get_readings_cache(self, meter_id, ttl_seconds=300):
        """Get readings from cache if they are not older than TTL."""
        now = time.time()
        with self.get_connection() as conn:
            # Check last updated
            meta = conn.execute("SELECT last_updated FROM readings_cache_meta WHERE meter_id = ?", (meter_id,)).fetchone()
            if not meta or (now - meta["last_updated"]) > ttl_seconds:
                return None # Cache miss or expired
            
            # Cache hit: fetch readings
            rows = conn.execute("""
                SELECT timestamp, kwh, kvah, volt_r 
                FROM readings 
                WHERE meter_id = ? 
                ORDER BY timestamp DESC
            """, (meter_id,)).fetchall()
            return [dict(r) for r in rows]

    def cache_readings(self, meter_id, readings_list):
        """Cache readings for a meter and update last updated time."""
        now = time.time()
        with self.get_connection() as conn:
            # Clear old readings for this meter
            conn.execute("DELETE FROM readings WHERE meter_id = ?", (meter_id,))
            
            # Insert new readings
            for r in readings_list:
                conn.execute("""
                    INSERT OR REPLACE INTO readings (meter_id, timestamp, kwh, kvah, volt_r)
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    meter_id,
                    r.get("timestamp"),
                    float(r.get("kwh")) if r.get("kwh") and r.get("kwh") != "—" else None,
                    float(r.get("kvah")) if r.get("kvah") and r.get("kvah") != "—" else None,
                    int(r.get("voltR")) if r.get("voltR") and r.get("voltR") != "—" else None
                ))
            
            # Update cache meta
            conn.execute("""
                INSERT OR REPLACE INTO readings_cache_meta (meter_id, last_updated)
                VALUES (?, ?)
            """, (meter_id, now))
            conn.commit()

    def get_network_hierarchy(self):
        """Retrieve network hierarchy nodes to build the full tree."""
        # Query all meters and transformers to structure the hierarchy tree
        with self.get_connection() as conn:
            # Get DT mappings
            dt_rows = conn.execute("SELECT code, name, feeder_code, capacity_kva FROM transformers").fetchall()
            dts = {r["code"]: dict(r) for r in dt_rows}
            
            # Get all meters
            meter_rows = conn.execute("""
                SELECT meter_id, serial_no, dt_code, 
                       zone_name, zone_code, 
                       circle_name, circle_code, 
                       division_name, division_code, 
                       subdivision_name, subdivision_code, 
                       substation_name, substation_code, 
                       feeder_name, feeder_code, 
                       dt_name, dt_code_hierarchy
                FROM meters
            """).fetchall()
            
            # We want to build: Zone -> Circle -> Division -> Subdivision -> Substation -> Feeder -> DT -> Meters
            tree = {}
            for row in meter_rows:
                # Node representations
                z_key = (row["zone_code"], row["zone_name"])
                c_key = (row["circle_code"], row["circle_name"])
                d_key = (row["division_code"], row["division_name"])
                sd_key = (row["subdivision_code"], row["subdivision_name"])
                ss_key = (row["substation_code"], row["substation_name"])
                f_key = (row["feeder_code"], row["feeder_name"])
                dt_key = (row["dt_code"], row["dt_name"])
                
                # Check for None values and replace with defaults
                z_key = z_key if z_key[0] else ("UNKNOWN_ZONE", "Unknown Zone")
                c_key = c_key if c_key[0] else ("UNKNOWN_CIRCLE", "Unknown Circle")
                d_key = d_key if d_key[0] else ("UNKNOWN_DIVISION", "Unknown Division")
                sd_key = sd_key if sd_key[0] else ("UNKNOWN_SUBDIVISION", "Unknown Subdivision")
                ss_key = ss_key if ss_key[0] else ("UNKNOWN_SUBSTATION", "Unknown Substation")
                f_key = f_key if f_key[0] else ("UNKNOWN_FEEDER", "Unknown Feeder")
                dt_key = dt_key if dt_key[0] else ("UNKNOWN_DT", "Unknown DT")

                # Navigate and build tree structure
                # Zone
                if z_key not in tree:
                    tree[z_key] = {}
                zone = tree[z_key]
                
                # Circle
                if c_key not in zone:
                    zone[c_key] = {}
                circle = zone[c_key]
                
                # Division
                if d_key not in circle:
                    circle[d_key] = {}
                division = circle[d_key]
                
                # Subdivision
                if sd_key not in division:
                    division[sd_key] = {}
                subdivision = division[sd_key]
                
                # Substation
                if ss_key not in subdivision:
                    subdivision[ss_key] = {}
                substation = subdivision[ss_key]
                
                # Feeder
                if f_key not in substation:
                    substation[f_key] = {}
                feeder = substation[f_key]
                
                # DT
                if dt_key not in feeder:
                    feeder[dt_key] = []
                feeder[dt_key].append({
                    "meterId": row["meter_id"],
                    "serialNo": row["serial_no"]
                })
                
            # Now, format the structured tree into lists of dicts
            formatted_tree = []
            for (z_code, z_name), circles in tree.items():
                zone_node = {"code": z_code, "name": z_name, "circles": []}
                formatted_tree.append(zone_node)
                
                for (c_code, c_name), divisions in circles.items():
                    circle_node = {"code": c_code, "name": c_name, "divisions": []}
                    zone_node["circles"].append(circle_node)
                    
                    for (d_code, d_name), subdivisions in divisions.items():
                        division_node = {"code": d_code, "name": d_name, "subdivisions": []}
                        circle_node["divisions"].append(division_node)
                        
                        for (sd_code, sd_name), substations in subdivisions.items():
                            subdivision_node = {"code": sd_code, "name": sd_name, "substations": []}
                            division_node["subdivisions"].append(subdivision_node)
                            
                            for (ss_code, ss_name), feeders in substations.items():
                                substation_node = {"code": ss_code, "name": ss_name, "feeders": []}
                                subdivision_node["substations"].append(substation_node)
                                
                                for (f_code, f_name), dt_list in feeders.items():
                                    feeder_node = {"code": f_code, "name": f_name, "transformers": []}
                                    substation_node["feeders"].append(feeder_node)
                                    
                                    for (dt_code, dt_name), meter_list in dt_list.items():
                                        dt_info = dts.get(dt_code, {})
                                        dt_node = {
                                            "code": dt_code,
                                            "name": dt_name,
                                            "capacityKva": dt_info.get("capacity_kva"),
                                            "meters": meter_list
                                        }
                                        feeder_node["transformers"].append(dt_node)
                                        
            return formatted_tree
