import pytest
from portal_client import PortalClient

def test_client_init():
    client = PortalClient()
    assert client.base_url == "https://urja-ops.flockenergy.tech"
    assert client.username == "operator@urja.local"
    assert not client.is_authenticated

def test_client_login_success():
    client = PortalClient()
    # Attempt login with valid credentials
    success = client.login()
    assert success
    assert client.is_authenticated
    assert "__Secure-better-auth.session_token" in client.session.cookies.get_dict()

def test_client_signing_secret():
    client = PortalClient()
    client.login()
    secret = client.get_signing_secret()
    assert secret is not None
    assert len(secret) > 10

def test_client_bulk_export():
    client = PortalClient()
    client.login()
    export = client.get_bulk_meters()
    assert "data" in export
    assert "total" in export
    assert export["total"] == 403
    assert len(export["data"]) == 403
