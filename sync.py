import sys
import logging
import math
from database import DatabaseManager
from portal_client import PortalClient

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("sync")

def run_sync(db: DatabaseManager, client: PortalClient):
    """Sync meters and DTs from the legacy portal to the SQLite database cache."""
    logger.info("Starting synchronization process...")
    
    # 1. Login
    if not client.login():
        logger.error("Failed to authenticate with legacy portal. Sync aborted.")
        return False
        
    try:
        # 2. Sync Distribution Transformers (DTs)
        logger.info("Fetching Distribution Transformers...")
        page = 1
        all_dts = []
        
        # Initial request to get totals
        first_page = client.get_dts(page=page)
        total_dts = first_page.get("total", 0)
        all_dts.extend(first_page.get("data", []))
        
        # Paginate for the rest
        page_size = 20 # SvelteKit code showed page size is 20
        total_pages = math.ceil(total_dts / page_size)
        logger.info(f"Total DTs: {total_dts}, pages to fetch: {total_pages}")
        
        for p in range(2, total_pages + 1):
            logger.info(f"Fetching DT page {p}/{total_pages}...")
            page_data = client.get_dts(page=p)
            all_dts.extend(page_data.get("data", []))
            
        # Write DTs to cache
        logger.info(f"Saving {len(all_dts)} transformers to database...")
        db.insert_transformers_bulk(all_dts)
        logger.info("Transformers sync complete.")

        # 3. Sync Meters in Bulk
        logger.info("Fetching bulk meters export (HMAC signed)...")
        export_data = client.get_bulk_meters()
        meters_list = export_data.get("data", [])
        total_meters = export_data.get("total", 0)
        
        logger.info(f"Export returned {len(meters_list)} meters (total reported: {total_meters}).")
        
        # Write meters to cache
        logger.info(f"Saving {len(meters_list)} meters to database...")
        db.insert_meters_bulk(meters_list)
        logger.info("Meters sync complete.")
        
        # Save sync metadata
        db.save_sync_time()
        logger.info("Sync metadata updated. Synchronization successful!")
        return True
        
    except Exception as e:
        logger.exception(f"An error occurred during sync: {e}")
        return False

if __name__ == "__main__":
    db = DatabaseManager()
    client = PortalClient()
    success = run_sync(db, client)
    sys.exit(0 if success else 1)
