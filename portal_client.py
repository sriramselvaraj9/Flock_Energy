import requests
import time
import hmac
import hashlib
import logging

logger = logging.getLogger(__name__)

class PortalClient:
    def __init__(self, base_url="https://urja-ops.flockenergy.tech", username="operator@urja.local", password="urja-ops-2026"):
        self.base_url = base_url.rstrip("/")
        self.username = username
        self.password = password
        self.session = requests.Session()
        # Set headers to look like a browser and prevent CSRF / anti-scraping checks
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Origin": self.base_url,
            "Referer": f"{self.base_url}/login"
        })
        self.is_authenticated = False

    def login(self):
        """Authenticate with the legacy portal and retrieve the session token cookie."""
        login_url = f"{self.base_url}/login"
        try:
            # SvelteKit session check
            self.session.get(login_url)
            payload = {
                "email": self.username,
                "password": self.password
            }
            # Submit login form
            r_post = self.session.post(login_url, data=payload, allow_redirects=False)
            
            # Better Auth sets cookie on successful login
            cookies = self.session.cookies.get_dict()
            if "__Secure-better-auth.session_token" in cookies or r_post.status_code == 200:
                self.is_authenticated = True
                logger.info("Successfully authenticated with the legacy portal.")
                return True
            else:
                logger.error(f"Login failed: status code {r_post.status_code}, body: {r_post.text}")
                return False
        except Exception as e:
            logger.error(f"Error during authentication: {e}")
            return False

    def _request_with_retry(self, method, url, **kwargs):
        """Internal helper to make requests and re-authenticate if session expires."""
        if not self.is_authenticated:
            self.login()

        # Check if headers are passed, if not, create them
        headers = kwargs.get("headers", {})
        
        # Make the request
        try:
            r = self.session.request(method, url, **kwargs)
            
            # SvelteKit redirects to /login if the session is expired or invalid
            # We check if we got redirected to /login, or if response shows a redirect JSON or 401/403
            is_redirect_to_login = False
            if r.status_code == 302 and "Location" in r.headers and "/login" in r.headers["Location"]:
                is_redirect_to_login = True
            elif r.status_code == 200 and '{"type":"redirect"' in r.text and '"location":"/login"' in r.text:
                is_redirect_to_login = True
            elif r.status_code in (401, 403):
                is_redirect_to_login = True

            if is_redirect_to_login:
                logger.warning("Session expired or invalid. Attempting to re-authenticate...")
                self.is_authenticated = False
                if self.login():
                    # Retry once with new session
                    logger.info("Re-authenticated successfully. Retrying request...")
                    # If signature headers were present, they need to be regenerated with new timestamp!
                    # For retry safety, let's re-run the full flow in calling methods if needed,
                    # but for standard requests, this retry is sufficient.
                    return self.session.request(method, url, **kwargs)
            return r
        except Exception as e:
            logger.error(f"Request failed: {e}")
            raise e

    def get_signing_secret(self):
        """Fetch the current signing secret from /portal/keys."""
        r = self._request_with_retry("GET", f"{self.base_url}/portal/keys")
        if r.status_code != 200:
            raise Exception(f"Failed to fetch signing secret: {r.status_code} - {r.text}")
        return r.json()["data"]["signingSecret"]

    def get_bulk_meters(self):
        """Fetch the full meter dataset using the HMAC-signed bulk export endpoint."""
        secret = self.get_signing_secret()
        timestamp = str(int(time.time()))
        path = "/portal/export"
        query = "page=1"
        method = "GET"
        
        # Calculate signature
        signing_string = f"{method}\n{path}\n{query}\n{timestamp}"
        signature = hmac.new(
            secret.encode("utf-8"),
            signing_string.encode("utf-8"),
            hashlib.sha256
        ).hexdigest()

        headers = {
            "x-timestamp": timestamp,
            "x-signature": signature
        }
        
        url = f"{self.base_url}{path}?{query}"
        # We don't use _request_with_retry directly here because if it retries after a session expiry,
        # the timestamp inside the signature will be slightly stale (or the request will be rejected).
        # So we handle re-auth explicitly.
        if not self.is_authenticated:
            self.login()
            
        r = self.session.get(url, headers=headers)
        
        # Check if redirect or session error occurs
        is_session_expired = (
            (r.status_code == 302 and "Location" in r.headers and "/login" in r.headers["Location"]) or
            (r.status_code == 200 and '{"type":"redirect"' in r.text and '"location":"/login"' in r.text) or
            (r.status_code in (401, 403))
        )
        
        if is_session_expired:
            logger.warning("Session expired during export. Re-authenticating and resigning...")
            self.login()
            secret = self.get_signing_secret()
            timestamp = str(int(time.time()))
            signing_string = f"{method}\n{path}\n{query}\n{timestamp}"
            signature = hmac.new(
                secret.encode("utf-8"),
                signing_string.encode("utf-8"),
                hashlib.sha256
            ).hexdigest()
            headers = {
                "x-timestamp": timestamp,
                "x-signature": signature
            }
            r = self.session.get(url, headers=headers)
            
        if r.status_code != 200:
            raise Exception(f"Failed to fetch bulk export: {r.status_code} - {r.text}")
            
        return r.json()

    def get_dts(self, page=1):
        """Fetch a page of distribution transformers from /portal/dts."""
        r = self._request_with_retry("GET", f"{self.base_url}/portal/dts?page={page}")
        if r.status_code != 200:
            raise Exception(f"Failed to fetch DTs page {page}: {r.status_code} - {r.text}")
        return r.json()

    def get_meter_energy(self, meter_id):
        """Fetch consumption readings for a meter from /portal/meters/{id}/energy."""
        r = self._request_with_retry("GET", f"{self.base_url}/portal/meters/{meter_id}/energy")
        if r.status_code != 200:
            raise Exception(f"Failed to fetch energy readings for {meter_id}: {r.status_code} - {r.text}")
        return r.json().get("data", [])
        
    def test_connection(self):
        """Perform a simple check to verify connection to the portal."""
        try:
            r = self.session.get(f"{self.base_url}/login")
            return r.status_code == 200
        except Exception:
            return False
